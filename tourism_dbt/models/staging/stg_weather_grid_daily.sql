{{ config(materialized='view') }}

WITH bronze AS (

    SELECT *
    FROM {{ source('bronze', 'weather_grid_daily') }}

),

renamed AS (

    SELECT
        -- Khóa không gian & thời gian
        {{ clean_null('weather_grid_id') }}                 AS weather_grid_id,
        {{ to_double('grid_lat') }}                         AS grid_lat,
        {{ to_double('grid_lon') }}                         AS grid_lon,
        {{ to_double('elevation_m') }}                      AS elevation_m,
        TRY_CAST({{ clean_null('weather_date') }} AS DATE)  AS weather_date,

        -- Chỉ số khí tượng ngày
        {{ to_double('temp_mean_c') }}                      AS temp_mean_c,
        {{ to_double('temp_max_c') }}                       AS temp_max_c,
        {{ to_double('temp_min_c') }}                       AS temp_min_c,
        {{ to_double('precipitation_mm') }}                 AS precipitation_mm,
        {{ to_double('rain_mm') }}                          AS rain_mm,
        {{ to_double('precipitation_hours') }}              AS precipitation_hours,
        {{ to_double('wind_speed_max_kmh') }}               AS wind_speed_max_kmh,
        {{ to_int('weather_code') }}                        AS weather_code,

        -- Metadata Bronze (lineage)
        {{ to_utc_timestamp('crawled_at_utc') }}            AS crawled_at_utc,
        {{ clean_null('run_id') }}                          AS bronze_run_id,
        {{ to_utc_timestamp('ingested_at_utc') }}           AS bronze_ingested_at_utc,
        LOWER({{ clean_null('record_status') }})            AS bronze_record_status,
        TRY_CAST(crawl_date AS DATE)                        AS bronze_crawl_date,
        filename                                            AS bronze_file_path

    FROM bronze

)

SELECT *
FROM renamed
