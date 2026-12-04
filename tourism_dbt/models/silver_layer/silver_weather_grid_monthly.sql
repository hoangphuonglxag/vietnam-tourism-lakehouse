{{ config(materialized='table') }}

/*
    SILVER - WEATHER SPATIAL GRID MONTHLY (tổng hợp khí hậu tháng theo ô lưới 0.5 độ)
    Grain : 1 dòng / (weather_grid_id, activity_month).
    Mục đích: Phục vụ ghép nối trực tiếp vào từng địa điểm du lịch theo (weather_grid_id, activity_month)
              để đối chiếu mùa vụ, lượng mưa, nhiệt độ và chỉ số thuận lợi thời tiết du lịch.
*/

WITH monthly_agg AS (

    SELECT
        weather_grid_id,
        activity_month,
        MAX(grid_lat)                                                       AS grid_lat,
        MAX(grid_lon)                                                       AS grid_lon,
        MAX(elevation_m)                                                    AS elevation_m,
        MAX(weather_year)                                                   AS weather_year,
        MAX(month_of_year)                                                  AS month_of_year,
        COUNT(*)                                                            AS days_observed,

        ROUND(AVG(temp_mean_c), 2)                                          AS avg_temp_c,
        ROUND(AVG(temp_max_c), 2)                                           AS avg_temp_max_c,
        ROUND(AVG(temp_min_c), 2)                                           AS avg_temp_min_c,
        MAX(temp_max_c)                                                     AS peak_temp_c,
        MIN(temp_min_c)                                                     AS lowest_temp_c,

        ROUND(COALESCE(SUM(precipitation_mm), 0), 2)                        AS total_precipitation_mm,
        ROUND(COALESCE(SUM(rain_mm), 0), 2)                                 AS total_rain_mm,
        ROUND(COALESCE(SUM(precipitation_hours), 0), 1)                     AS total_precipitation_hours,
        ROUND(AVG(wind_speed_max_kmh), 2)                                   AS avg_max_wind_kmh,
        MAX(wind_speed_max_kmh)                                             AS peak_wind_kmh,

        COUNT(*) FILTER (WHERE COALESCE(precipitation_mm, 0) < 1.0)         AS dry_days_count,
        COUNT(*) FILTER (WHERE COALESCE(precipitation_mm, 0) >= 5.0)        AS rainy_days_count,
        COUNT(*) FILTER (WHERE COALESCE(precipitation_mm, 0) >= 25.0)       AS heavy_rain_days_count,
        COUNT(*) FILTER (WHERE daily_weather_condition = 'Storm / Thunderstorm')
                                                                            AS storm_days_count
    FROM {{ ref('silver_weather_grid_daily') }}
    GROUP BY weather_grid_id, activity_month

),

scored AS (

    SELECT
        weather_grid_id || '|' || CAST(activity_month AS VARCHAR)           AS weather_grid_month_id,
        *,
        CASE
            WHEN total_precipitation_mm >= 250 OR heavy_rain_days_count >= 4    THEN 'Heavy Rain / Wet'
            WHEN total_precipitation_mm >= 100 OR rainy_days_count >= 8         THEN 'Rainy / Transition'
            WHEN avg_temp_c IS NOT NULL AND avg_temp_c <= 18.0                  THEN 'Cool / Dry'
            WHEN avg_temp_c IS NOT NULL AND avg_temp_c >= 30.0                  THEN 'Hot / Dry'
            ELSE 'Ideal / Dry'
        END                                                                 AS weather_season_label,

        -- Chỉ số thuận lợi thời tiết du lịch ngoài trời (0..100):
        -- Khởi điểm 100, trừ điểm theo số ngày mưa/mưa to/bão và mức độ nóng/lạnh cực đoan
        ROUND(
            GREATEST(
                0.0,
                LEAST(
                    100.0,
                    100.0
                    - (rainy_days_count * 2.5)
                    - (heavy_rain_days_count * 5.0)
                    - (storm_days_count * 4.0)
                    - (CASE WHEN COALESCE(avg_temp_c, 25.0) > 31.0 THEN (avg_temp_c - 31.0) * 6.0 ELSE 0.0 END)
                    - (CASE WHEN COALESCE(avg_temp_c, 25.0) < 14.0 THEN (14.0 - avg_temp_c) * 4.0 ELSE 0.0 END)
                )
            ),
            1
        )                                                                   AS tourism_weather_score
    FROM monthly_agg

)

SELECT *
FROM scored
