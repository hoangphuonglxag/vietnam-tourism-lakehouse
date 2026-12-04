{{ config(materialized='table') }}

/*
    SILVER - WEATHER SPATIAL GRID DAILY (dữ liệu thời tiết ngày theo ô lưới tọa độ 0.5 độ)
    Grain : 1 dòng / (weather_grid_id, weather_date).
    Mục đích: Chuẩn hóa dữ liệu khí tượng Open-Meteo ERA5, khử trùng lặp, kiểm tra miền giá trị
              và phân loại điều kiện thời tiết ngày cho từng ô lưới vi khí hậu.
*/

WITH valid_records AS (

    SELECT *
    FROM {{ ref('stg_weather_grid_daily') }}
    WHERE weather_grid_id IS NOT NULL
      AND weather_date IS NOT NULL
      AND crawled_at_utc IS NOT NULL
      AND COALESCE(bronze_record_status, 'success') = 'success'

),

deduplicated AS (

    {{ deduplicate_by_key(
        'valid_records',
        ['weather_grid_id', 'weather_date'],
        'crawled_at_utc DESC, bronze_ingested_at_utc DESC NULLS LAST'
    ) }}

),

cleaned AS (

    SELECT
        weather_grid_id || '|' || CAST(weather_date AS VARCHAR)         AS weather_grid_day_id,
        weather_grid_id,
        grid_lat,
        grid_lon,
        elevation_m,
        weather_date,
        CAST(DATE_TRUNC('month', weather_date) AS DATE)                 AS activity_month,
        EXTRACT(YEAR FROM weather_date)::BIGINT                         AS weather_year,
        EXTRACT(MONTH FROM weather_date)::BIGINT                        AS month_of_year,

        CASE WHEN temp_mean_c BETWEEN -15 AND 55 THEN temp_mean_c END   AS temp_mean_c,
        CASE WHEN temp_max_c BETWEEN -15 AND 55 THEN temp_max_c END     AS temp_max_c,
        CASE WHEN temp_min_c BETWEEN -15 AND 55 THEN temp_min_c END     AS temp_min_c,
        CASE WHEN precipitation_mm >= 0 THEN precipitation_mm END       AS precipitation_mm,
        CASE WHEN rain_mm >= 0 THEN rain_mm END                         AS rain_mm,
        CASE WHEN precipitation_hours BETWEEN 0 AND 24
            THEN precipitation_hours END                                AS precipitation_hours,
        CASE WHEN wind_speed_max_kmh >= 0 THEN wind_speed_max_kmh END   AS wind_speed_max_kmh,
        weather_code,

        crawled_at_utc,
        'open_meteo'                                                    AS source,
        bronze_run_id
    FROM deduplicated

)

SELECT
    *,
    CASE
        WHEN COALESCE(wind_speed_max_kmh, 0) >= 50
          OR weather_code IN (95, 96, 99)                   THEN 'Storm / Thunderstorm'
        WHEN COALESCE(precipitation_mm, 0) >= 25            THEN 'Heavy Rain'
        WHEN COALESCE(precipitation_mm, 0) >= 5             THEN 'Rainy'
        WHEN COALESCE(precipitation_mm, 0) >= 0.5           THEN 'Light Rain'
        ELSE 'Dry / Clear'
    END                                                     AS daily_weather_condition
FROM cleaned
