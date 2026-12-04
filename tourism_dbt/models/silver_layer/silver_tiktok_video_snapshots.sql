{{ config(materialized='table') }}

/*
    SILVER - TIKTOK VIDEO SNAPSHOTS (chuỗi thời gian tương tác video TikTok theo ngày crawl)
    Grain : 1 dòng / (place_id, video_id, snapshot_date).
    Mục đích: Theo dõi sự tăng trưởng lượt xem, lượt thích, lượt lưu (collects) của từng video TikTok qua các đợt crawl.
*/

WITH valid_records AS (

    SELECT
        *,
        CAST(crawled_at_utc AS DATE) AS snapshot_date
    FROM {{ ref('stg_tiktok_videos') }}
    WHERE place_id IS NOT NULL
      AND video_id IS NOT NULL
      AND crawled_at_utc IS NOT NULL
      AND COALESCE(bronze_record_status, 'success') = 'success'
      AND COALESCE(resolution_status, 'accepted') = 'accepted'

),

deduplicated AS (

    {{ deduplicate_by_key(
        'valid_records',
        ['place_id', 'video_id', 'snapshot_date'],
        'crawled_at_utc DESC, bronze_ingested_at_utc DESC NULLS LAST'
    ) }}

),

cleaned AS (

    SELECT
        place_id,
        place_name,
        province_id,
        province_name,
        video_id,
        caption,
        hashtags,
        author_id,
        author_username,
        author_nickname,
        search_query,
        snapshot_date,
        crawled_at_utc,
        CASE WHEN views >= 0 THEN views END                         AS views,
        CASE WHEN likes >= 0 THEN likes END                         AS likes,
        CASE WHEN comments_count >= 0 THEN comments_count END       AS comments_count,
        CASE WHEN shares >= 0 THEN shares END                       AS shares,
        CASE WHEN collects >= 0 THEN collects END                   AS collects,
        CASE WHEN duration_seconds >= 0 THEN duration_seconds END   AS duration_seconds,
        video_url,
        CASE
            WHEN published_at_utc > crawled_at_utc + INTERVAL 1 DAY THEN NULL
            ELSE published_at_utc
        END                                                         AS published_at_utc,
        bronze_run_id
    FROM deduplicated

),

with_growth AS (

    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY place_id, video_id
            ORDER BY snapshot_date ASC
        )                                                           AS snapshot_seq_num,
        LAG(snapshot_date) OVER (
            PARTITION BY place_id, video_id
            ORDER BY snapshot_date ASC
        )                                                           AS prev_snapshot_date,
        LAG(views) OVER (
            PARTITION BY place_id, video_id
            ORDER BY snapshot_date ASC
        )                                                           AS prev_views,
        LAG(likes) OVER (
            PARTITION BY place_id, video_id
            ORDER BY snapshot_date ASC
        )                                                           AS prev_likes,
        LAG(collects) OVER (
            PARTITION BY place_id, video_id
            ORDER BY snapshot_date ASC
        )                                                           AS prev_collects
    FROM cleaned

),

with_deltas AS (

    SELECT
        *,
        CASE
            WHEN prev_snapshot_date IS NOT NULL
                THEN DATE_DIFF('day', prev_snapshot_date, snapshot_date)
        END                                                         AS days_since_prev_snapshot,
        CASE
            WHEN views IS NOT NULL AND prev_views IS NOT NULL
                THEN views - prev_views
        END                                                         AS views_delta,
        CASE
            WHEN likes IS NOT NULL AND prev_likes IS NOT NULL
                THEN likes - prev_likes
        END                                                         AS likes_delta,
        CASE
            WHEN collects IS NOT NULL AND prev_collects IS NOT NULL
                THEN collects - prev_collects
        END                                                         AS collects_delta,
        CASE
            WHEN views IS NOT NULL
             AND prev_views IS NOT NULL
             AND prev_snapshot_date IS NOT NULL
             AND DATE_DIFF('day', prev_snapshot_date, snapshot_date) > 0
                THEN ROUND(
                    (views - prev_views) * 1.0
                    / DATE_DIFF('day', prev_snapshot_date, snapshot_date),
                    2
                )
        END                                                         AS views_daily_growth
    FROM with_growth

),

enriched AS (

    SELECT
        w.place_id || '|' || w.video_id || '|' || CAST(w.snapshot_date AS VARCHAR)
                                                                    AS video_snapshot_id,
        w.place_id,
        COALESCE(p.place_name, w.place_name)                        AS place_name,
        COALESCE(p.province_id, w.province_id)                      AS province_id,
        COALESCE(p.province_name, w.province_name)                  AS province_name,
        (p.place_id IS NOT NULL)                                    AS is_place_in_dim,

        w.video_id,
        w.caption,
        w.hashtags,
        w.author_id,
        w.author_username,
        w.author_nickname,
        w.search_query,
        w.video_url,

        w.published_at_utc,
        CAST(w.published_at_utc AS DATE)                            AS published_date,
        w.snapshot_date,
        w.crawled_at_utc,

        w.views,
        w.likes,
        w.comments_count,
        w.shares,
        w.collects,
        w.duration_seconds,
        w.snapshot_seq_num,
        w.prev_snapshot_date,
        w.days_since_prev_snapshot,
        w.prev_views,
        w.views_delta,
        w.likes_delta,
        w.collects_delta,
        w.views_daily_growth,
        'tiktok'                                                    AS source,
        w.bronze_run_id

    FROM with_deltas AS w
    LEFT JOIN {{ ref('silver_places') }} AS p
        ON w.place_id = p.place_id

)

SELECT *
FROM enriched
