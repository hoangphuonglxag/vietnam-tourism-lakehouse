{{ config(materialized='view') }}

WITH bronze AS (

    SELECT *
    FROM {{ source('bronze', 'tiktok_videos') }}

),

renamed AS (

    SELECT
        -- Thông tin địa điểm
        {{ clean_null('place_id') }}                        AS place_id,
        {{ clean_null('place_name') }}                      AS place_name,
        {{ normalize_province_id('province_id') }}          AS province_id,
        {{ clean_null('province_id') }}                     AS province_id_raw,
        {{ clean_null('province_name') }}                   AS province_name,
        {{ clean_null('query') }}                           AS search_query,

        -- Thông tin video TikTok
        {{ clean_null('video_id') }}                        AS video_id,
        {{ clean_text('caption') }}                         AS caption,
        {{ clean_null('hashtags') }}                        AS hashtags,
        {{ clean_null('author_id') }}                       AS author_id,
        {{ clean_null('author_username') }}                 AS author_username,
        {{ clean_null('author_nickname') }}                 AS author_nickname,
        {{ to_int('views') }}                               AS views,
        {{ to_int('likes') }}                               AS likes,
        {{ to_int('comments') }}                            AS comments_count,
        {{ to_int('shares') }}                              AS shares,
        {{ to_int('collects') }}                            AS collects,
        {{ to_int('duration_seconds') }}                    AS duration_seconds,
        {{ clean_null('url') }}                             AS video_url,

        -- Chất lượng ánh xạ địa điểm từ crawler
        {{ to_double('resolution_score') }}                 AS resolution_score,
        LOWER({{ clean_null('resolution_status') }})        AS resolution_status,
        {{ clean_null('resolution_reason') }}               AS resolution_reason,

        -- Thời gian
        {{ clean_null('published_at') }}                    AS published_at_raw,
        {{ to_utc_timestamp('published_at') }}              AS published_at_utc,
        {{ to_utc_timestamp('crawled_at') }}                AS crawled_at_utc,

        -- Metadata Bronze (lineage)
        {{ clean_null('run_id') }}                          AS bronze_run_id,
        {{ to_utc_timestamp('ingested_at_utc') }}           AS bronze_ingested_at_utc,
        LOWER({{ clean_null('record_status') }})            AS bronze_record_status,
        TRY_CAST(crawl_date AS DATE)                        AS bronze_crawl_date,
        filename                                            AS bronze_file_path

    FROM bronze

)

SELECT *
FROM renamed
