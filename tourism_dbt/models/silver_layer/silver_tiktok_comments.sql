{{ config(materialized='table') }}

WITH valid_records AS (

    -- BƯỚC 1: Lọc bình luận TikTok hợp lệ thuộc các video đã làm sạch trong silver_tiktok_videos
    SELECT
        *,
        COALESCE(
            comment_id,
            'sk_' || MD5(CONCAT_WS('||', video_id, COALESCE(author_hash, ''), COALESCE(comment_text, '')))
        )                               AS comment_key,
        (comment_id IS NULL)            AS is_surrogate_comment_key
    FROM {{ ref('stg_tiktok_comments') }}
    WHERE place_id IS NOT NULL
      AND video_id IS NOT NULL
      AND crawled_at_utc IS NOT NULL
      AND (comment_id IS NOT NULL OR comment_text IS NOT NULL)
      AND COALESCE(bronze_record_status, 'success') = 'success'
      AND video_id IN (SELECT video_id FROM {{ ref('silver_tiktok_videos') }})

),

observation_stats AS (

    -- BƯỚC 2: Thống kê số lần quan sát bình luận
    SELECT
        place_id,
        comment_key,
        COUNT(*)                AS observation_count,
        MIN(crawled_at_utc)     AS first_crawled_at_utc
    FROM valid_records
    GROUP BY place_id, comment_key

),

deduplicated AS (

    -- BƯỚC 3: Khử trùng lặp giữ bản ghi mới nhất
    {{ deduplicate_by_key(
        'valid_records',
        ['place_id', 'comment_key'],
        'crawled_at_utc DESC, bronze_ingested_at_utc DESC NULLS LAST'
    ) }}

),

cleaned AS (

    -- BƯỚC 4: Kiểm tra thời gian tạo bình luận không vượt quá thời điểm crawl
    SELECT
        d.*,
        CASE
            WHEN d.comment_created_at_utc > d.crawled_at_utc + INTERVAL 1 DAY
                THEN NULL
            ELSE d.comment_created_at_utc
        END                                                     AS comment_created_at_utc_checked,
        CASE WHEN d.likes >= 0 THEN d.likes END                 AS likes_checked,
        CASE WHEN d.reply_count >= 0 THEN d.reply_count END     AS reply_count_checked
    FROM deduplicated AS d

),

enriched AS (

    -- BƯỚC 5: Chuẩn hóa thông tin địa điểm theo silver_places (giữ nguyên author_hash ẩn danh)
    SELECT
        c.place_id,
        COALESCE(p.place_name, c.place_name)            AS place_name,
        COALESCE(p.province_id, c.province_id)          AS province_id,
        COALESCE(p.province_name, c.province_name)      AS province_name,
        (p.place_id IS NOT NULL)                        AS is_place_in_dim,

        c.video_id,
        c.video_url,

        c.comment_key,
        c.comment_id,
        c.is_surrogate_comment_key,
        c.author_hash,
        c.comment_text,
        c.likes_checked                                 AS likes,
        COALESCE(c.reply_count_checked, 0)              AS reply_count,

        c.comment_created_at_raw,
        c.comment_created_at_utc_checked                AS comment_created_at_utc,
        CAST(c.comment_created_at_utc_checked AS DATE)  AS comment_created_date,

        c.crawled_at_utc,
        o.first_crawled_at_utc,
        o.observation_count,
        'tiktok'                                        AS source,
        c.bronze_run_id

    FROM cleaned AS c
    INNER JOIN observation_stats AS o
        ON  c.place_id = o.place_id
        AND c.comment_key = o.comment_key
    LEFT JOIN {{ ref('silver_places') }} AS p
        ON c.place_id = p.place_id

)

SELECT *
FROM enriched
