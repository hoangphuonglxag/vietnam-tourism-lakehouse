{{ config(materialized='table') }}

/*
    GOLD MART 1 - BẢNG FACT MÙA VỤ & KHÍ HẬU 12 THÁNG TỪNG ĐỊA ĐIỂM (gold_fct_place_seasonality)
    Grain : 1 dòng / (place_id, month_of_year 1..12) — 7.155 địa điểm × 12 tháng = 85.860 dòng.
    Mục đích:
      - Gắn đặc trưng vi khí hậu (nhiệt độ, lượng mưa, số ngày mưa, điểm thời tiết du lịch) từ ô lưới
        không gian 0.5° của từng địa điểm cụ thể (tách biệt Đà Lạt vs Phan Thiết, Sa Pa vs Lào Cai, Phú Quốc vs đất liền).
      - Đối chiếu với nhu cầu du lịch thực tế theo 12 tháng (chỉ dùng review có độ chính xác mốc thời gian
        exact/day/week/month để không bị méo mùa vụ do các review cũ dạng "N năm trước").
*/

WITH months AS (

    SELECT UNNEST([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])::BIGINT AS month_of_year

),

primary_category AS (

    SELECT
        place_id,
        category_id         AS primary_category_id,
        category_group      AS primary_category_group,
        category_name       AS primary_category_name
    FROM {{ ref('silver_place_categories') }}
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY place_id
        ORDER BY is_primary DESC NULLS LAST, category_id ASC
    ) = 1

),

places_with_grid AS (

    SELECT
        p.place_id,
        p.place_name,
        p.province_id,
        p.province_name,
        p.latitude,
        p.longitude,
        {{ weather_grid_id('p.latitude', 'p.longitude') }}          AS weather_grid_id,
        pc.primary_category_id,
        pc.primary_category_group,
        pc.primary_category_name
    FROM {{ ref('silver_places') }} AS p
    LEFT JOIN primary_category AS pc
        ON p.place_id = pc.place_id

),

grid_climatology AS (

    SELECT
        weather_grid_id,
        month_of_year,
        MAX(elevation_m)                                            AS elevation_m,
        COUNT(*)                                                    AS years_observed,
        ROUND(AVG(avg_temp_c), 2)                                   AS typical_avg_temp_c,
        ROUND(AVG(avg_temp_max_c), 2)                               AS typical_max_temp_c,
        ROUND(AVG(avg_temp_min_c), 2)                               AS typical_min_temp_c,
        ROUND(AVG(total_precipitation_mm), 1)                       AS typical_precipitation_mm,
        ROUND(AVG(rainy_days_count), 1)                             AS typical_rainy_days,
        ROUND(AVG(heavy_rain_days_count), 1)                        AS typical_heavy_rain_days,
        ROUND(AVG(storm_days_count), 1)                             AS typical_storm_days,
        ROUND(AVG(tourism_weather_score), 1)                        AS typical_weather_score
    FROM {{ ref('silver_weather_grid_monthly') }}
    GROUP BY weather_grid_id, month_of_year

),

place_review_monthly AS (

    SELECT
        place_id,
        EXTRACT(MONTH FROM review_date)::BIGINT                     AS month_of_year,
        COUNT(*)                                                    AS dated_reviews_in_month,
        ROUND(AVG(rating), 2)                                       AS avg_review_rating_in_month
    FROM {{ ref('silver_travel_reviews') }}
    WHERE review_date IS NOT NULL
      AND review_date_precision IN ('exact', 'day', 'week', 'month')
    GROUP BY place_id, EXTRACT(MONTH FROM review_date)::BIGINT

),

place_review_totals AS (

    SELECT
        place_id,
        SUM(dated_reviews_in_month)                                 AS total_dated_reviews_all_months
    FROM place_review_monthly
    GROUP BY place_id

),

place_video_monthly AS (

    SELECT
        place_id,
        EXTRACT(MONTH FROM published_date)::BIGINT                  AS month_of_year,
        COUNT(DISTINCT video_id)                                    AS videos_published_in_month
    FROM {{ ref('silver_youtube_videos') }}
    WHERE published_date IS NOT NULL
    GROUP BY place_id, EXTRACT(MONTH FROM published_date)::BIGINT

),

assembled AS (

    SELECT
        p.place_id || '|' || LPAD(CAST(m.month_of_year AS VARCHAR), 2, '0')
                                                                    AS place_season_month_id,
        p.place_id,
        p.place_name,
        p.province_id,
        p.province_name,
        p.latitude,
        p.longitude,
        p.weather_grid_id,
        p.primary_category_id,
        p.primary_category_group,
        p.primary_category_name,

        m.month_of_year,
        gc.elevation_m,
        COALESCE(gc.years_observed, 0)                              AS weather_years_observed,
        gc.typical_avg_temp_c,
        gc.typical_max_temp_c,
        gc.typical_min_temp_c,
        gc.typical_precipitation_mm,
        gc.typical_rainy_days,
        gc.typical_heavy_rain_days,
        gc.typical_storm_days,
        gc.typical_weather_score,

        CASE
            WHEN gc.typical_precipitation_mm IS NULL                THEN 'Unknown'
            WHEN gc.typical_precipitation_mm >= 250
              OR gc.typical_heavy_rain_days >= 4                    THEN 'Heavy Rain / Wet'
            WHEN gc.typical_precipitation_mm >= 100
              OR gc.typical_rainy_days >= 8                         THEN 'Rainy / Transition'
            WHEN gc.typical_avg_temp_c <= 18.0                      THEN 'Cool / Dry'
            WHEN gc.typical_avg_temp_c >= 30.0                      THEN 'Hot / Dry'
            ELSE 'Ideal / Dry'
        END                                                         AS typical_weather_season,

        COALESCE(gc.typical_weather_score >= 70.0, FALSE)           AS is_ideal_weather_month,

        COALESCE(rm.dated_reviews_in_month, 0)                      AS dated_reviews_in_month,
        rm.avg_review_rating_in_month,
        COALESCE(vm.videos_published_in_month, 0)                   AS videos_published_in_month,
        CASE
            WHEN COALESCE(rt.total_dated_reviews_all_months, 0) > 0
                THEN ROUND(
                    COALESCE(rm.dated_reviews_in_month, 0) * 100.0
                    / rt.total_dated_reviews_all_months,
                    2
                )
        END                                                         AS review_share_of_year_pct

    FROM places_with_grid AS p
    CROSS JOIN months AS m
    LEFT JOIN grid_climatology AS gc
        ON  p.weather_grid_id = gc.weather_grid_id
        AND m.month_of_year = gc.month_of_year
    LEFT JOIN place_review_monthly AS rm
        ON  p.place_id = rm.place_id
        AND m.month_of_year = rm.month_of_year
    LEFT JOIN place_review_totals AS rt
        ON  p.place_id = rt.place_id
    LEFT JOIN place_video_monthly AS vm
        ON  p.place_id = vm.place_id
        AND m.month_of_year = vm.month_of_year

)

SELECT
    *,
    ROW_NUMBER() OVER (
        PARTITION BY place_id
        ORDER BY typical_weather_score DESC NULLS LAST, typical_precipitation_mm ASC NULLS LAST, month_of_year ASC
    )                                                               AS weather_month_rank,
    CASE
        WHEN typical_weather_score IS NULL                          THEN 'No Weather Data'
        WHEN typical_weather_score >= 70.0
         AND COALESCE(review_share_of_year_pct, 0) >= 10.0          THEN 'Peak & Ideal'
        WHEN typical_weather_score >= 70.0                          THEN 'Ideal Weather'
        WHEN COALESCE(review_share_of_year_pct, 0) >= 10.0          THEN 'Peak / Rainy'
        WHEN typical_weather_score < 50.0                           THEN 'Rainy / Off-Peak'
        ELSE 'Moderate'
    END                                                             AS place_season_recommendation
FROM assembled
