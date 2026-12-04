{{ config(materialized='table') }}

WITH valid_records AS (

    -- BƯỚC 1: Lọc bản ghi hợp lệ từ Bronze/Staging TikTok
    SELECT *
    FROM {{ ref('stg_tiktok_videos') }}
    WHERE place_id IS NOT NULL
      AND video_id IS NOT NULL
      AND crawled_at_utc IS NOT NULL
      AND COALESCE(bronze_record_status, 'success') = 'success'
      AND COALESCE(resolution_status, 'accepted') = 'accepted'

),

observation_stats AS (

    -- BƯỚC 2: Thống kê lịch sử quan sát của từng (place_id, video_id)
    SELECT
        place_id,
        video_id,
        COUNT(*)                AS observation_count,
        MIN(crawled_at_utc)     AS first_crawled_at_utc
    FROM valid_records
    GROUP BY place_id, video_id

),

deduplicated AS (

    -- BƯỚC 3: Khử trùng lặp giữ bản ghi mới nhất
    {{ deduplicate_by_key(
        'valid_records',
        ['place_id', 'video_id'],
        'crawled_at_utc DESC, bronze_ingested_at_utc DESC NULLS LAST'
    ) }}

),

cleaned AS (

    -- BƯỚC 4: Kiểm tra miền giá trị
    SELECT
        d.*,
        CASE
            WHEN d.published_at_utc > d.crawled_at_utc + INTERVAL 1 DAY THEN NULL
            ELSE d.published_at_utc
        END                                                                 AS published_at_utc_checked,
        CASE WHEN d.views >= 0 THEN d.views END                             AS views_checked,
        CASE WHEN d.likes >= 0 THEN d.likes END                             AS likes_checked,
        CASE WHEN d.comments_count >= 0 THEN d.comments_count END           AS comments_count_checked,
        CASE WHEN d.shares >= 0 THEN d.shares END                           AS shares_checked,
        CASE WHEN d.collects >= 0 THEN d.collects END                       AS collects_checked,
        CASE WHEN d.duration_seconds >= 0 THEN d.duration_seconds END       AS duration_seconds_checked
    FROM deduplicated AS d

),

enriched AS (

    -- BƯỚC 5: Chuẩn hóa địa điểm theo silver_places
    SELECT
        c.place_id,
        COALESCE(p.place_name, c.place_name)                                AS place_name,
        COALESCE(p.province_id, c.province_id)                              AS province_id,
        COALESCE(p.province_name, c.province_name)                          AS province_name,
        (p.place_id IS NOT NULL)                                            AS is_place_in_dim,

        c.video_id,
        c.caption,
        c.hashtags,
        c.author_id,
        c.author_username,
        c.author_nickname,
        c.search_query,
        c.views_checked                                                     AS views,
        c.likes_checked                                                     AS likes,
        c.comments_count_checked                                            AS comments_count,
        c.shares_checked                                                    AS shares,
        c.collects_checked                                                  AS collects,
        c.duration_seconds_checked                                          AS duration_seconds,
        c.video_url,
        c.resolution_score,

        c.published_at_raw,
        c.published_at_utc_checked                                          AS published_at_utc,
        CAST(c.published_at_utc_checked AS DATE)                            AS published_date,
        CAST(DATE_TRUNC('month', c.published_at_utc_checked) AS DATE)       AS published_month,

        c.crawled_at_utc,
        o.first_crawled_at_utc,
        o.observation_count,
        'tiktok'                                                            AS source,
        c.bronze_run_id

    FROM cleaned AS c
    INNER JOIN observation_stats AS o
        ON  c.place_id = o.place_id
        AND c.video_id = o.video_id
    LEFT JOIN {{ ref('silver_places') }} AS p
        ON c.place_id = p.place_id

)

SELECT *
FROM enriched
