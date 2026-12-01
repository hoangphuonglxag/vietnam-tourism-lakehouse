"""Lightweight Lakehouse benchmark (Python stdlib only):
Measures Iceberg Parquet storage size, row counts, Trino OLAP latency (Q1-Q5),
Gold vs Silver Multi-Join speedup, and Trino ODBC Bridge overhead.
"""

from __future__ import annotations

import json
import os
import statistics
import time
import urllib.request

TRINO_URL = os.getenv("TRINO_URL", "http://localhost:8083")
BRIDGE_URL = os.getenv("BRIDGE_URL", "http://localhost:8082")
RUNS = int(os.getenv("BENCHMARK_RUNS", "3"))

SILVER_TABLES = [
    "silver_provinces",
    "silver_taxonomy",
    "silver_places",
    "silver_place_categories",
    "silver_travel_reviews",
    "silver_youtube_videos",
    "silver_youtube_video_snapshots",
    "silver_youtube_comments",
    "silver_google_maps_rating_snapshots",
    "silver_place_temporal_coverage",
]

GOLD_TABLES = [
    "gold_fct_place_monthly_growth",
    "gold_fct_place_snapshot_trajectory",
    "gold_obt_place_360_profile",
    "gold_fct_youtube_video_performance",
    "gold_fct_province_tourism_summary",
    "gold_fct_category_tourism_summary",
]

BENCHMARK_QUERIES = {
    "Q1_regional_category": """
        SELECT p.province_name, p.total_places_count, p.province_weighted_avg_rating,
               p.total_youtube_views, p.leading_hotspot_count, p.rising_star_count
        FROM iceberg.gold.gold_fct_province_tourism_summary p
        ORDER BY p.national_tourism_rank LIMIT 10
    """,
    "Q2_place_360_lifecycle": """
        SELECT place_development_stage, COUNT(*) AS places,
               ROUND(AVG(latest_google_rating), 2) AS avg_rating,
               ROUND(AVG(net_sentiment_score), 2) AS avg_sentiment,
               SUM(total_youtube_views) AS total_views
        FROM iceberg.gold.gold_obt_place_360_profile
        GROUP BY place_development_stage
        ORDER BY places DESC
    """,
    "Q3_monthly_seasonality": """
        SELECT primary_category_group, MONTH(activity_month) AS m,
               SUM(new_reviews_count) AS reviews,
               ROUND(SUM(monthly_avg_review_rating * new_reviews_count)
                     / NULLIF(SUM(CASE WHEN monthly_avg_review_rating IS NOT NULL THEN new_reviews_count ELSE 0 END), 0), 2) AS weighted_rating
        FROM iceberg.gold.gold_fct_place_monthly_growth
        WHERE new_reviews_count > 0
        GROUP BY primary_category_group, MONTH(activity_month)
    """,
    "Q4_youtube_top_channels": """
        SELECT channel_name, COUNT(DISTINCT video_id) AS videos,
               SUM(latest_views) AS views,
               ROUND(AVG(avg_daily_views_since_publish), 2) AS avg_daily_views
        FROM iceberg.gold.gold_fct_youtube_video_performance
        WHERE channel_name IS NOT NULL
        GROUP BY channel_name
        ORDER BY views DESC LIMIT 15
    """,
    "Q5_gold_province_rollup": """
        SELECT province_id, province_name, total_places_count,
               province_weighted_avg_rating, total_google_review_count,
               total_crawled_review_count, total_youtube_views
        FROM iceberg.gold.gold_fct_province_tourism_summary
        ORDER BY total_youtube_views DESC
    """,
    "Q5_silver_multijoin_equiv": """
        WITH latest_rating AS (
            SELECT place_id, google_rating, google_review_count,
                   ROW_NUMBER() OVER (PARTITION BY place_id ORDER BY snapshot_date DESC) AS rn
            FROM iceberg.silver.silver_google_maps_rating_snapshots
        ),
        rev AS (
            SELECT place_id, COUNT(*) AS crawled_reviews, AVG(rating) AS avg_rev_rating
            FROM iceberg.silver.silver_travel_reviews
            GROUP BY place_id
        ),
        vid AS (
            SELECT place_id, COALESCE(SUM(views), 0) AS yt_views
            FROM iceberg.silver.silver_youtube_videos
            GROUP BY place_id
        )
        SELECT pr.province_id, pr.province_name,
               COUNT(DISTINCT p.place_id) AS total_places,
               ROUND(AVG(COALESCE(lr.google_rating, rev.avg_rev_rating)), 2) AS avg_rating,
               COALESCE(SUM(lr.google_review_count), 0) AS total_gg_reviews,
               COALESCE(SUM(rev.crawled_reviews), 0) AS total_crawled_reviews,
               COALESCE(SUM(vid.yt_views), 0) AS total_yt_views
        FROM iceberg.silver.silver_provinces pr
        LEFT JOIN iceberg.silver.silver_places p ON pr.province_id = p.province_id
        LEFT JOIN latest_rating lr ON p.place_id = lr.place_id AND lr.rn = 1
        LEFT JOIN rev ON p.place_id = rev.place_id
        LEFT JOIN vid ON p.place_id = vid.place_id
        GROUP BY pr.province_id, pr.province_name
        ORDER BY total_yt_views DESC
    """,
}


def run_trino_sql(base_url: str, sql: str, *, json_wrapped: bool = False) -> tuple[list[list], float]:
    t0 = time.perf_counter()
    if json_wrapped:
        body = json.dumps({"query": sql}).encode("utf-8")
        content_type = "application/json"
    else:
        body = sql.encode("utf-8")
        content_type = "text/plain; charset=utf-8"

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/statement",
        data=body,
        headers={
            "X-Trino-User": "benchmark",
            "X-Trino-Catalog": "iceberg",
            "X-Trino-Schema": "gold",
            "Content-Type": content_type,
        },
        method="POST",
    )
    rows: list[list] = []
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    if "error" in payload:
        raise RuntimeError(payload["error"].get("message", str(payload["error"])))
    if payload.get("data"):
        rows.extend(payload["data"])

    while payload.get("nextUri"):
        next_uri = payload["nextUri"]
        # Ensure subsequent polls stay on the same host/port (bridge or direct Trino)
        if next_uri.startswith("http://") or next_uri.startswith("https://"):
            path = "/" + next_uri.split("/", 3)[3]
            next_uri = f"{base_url.rstrip('/')}{path}"
        with urllib.request.urlopen(next_uri, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(payload["error"].get("message", str(payload["error"])))
        if payload.get("data"):
            rows.extend(payload["data"])

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return rows, elapsed_ms


def measure_iceberg_tables() -> dict:
    summary = {"silver": [], "gold": []}
    for layer, tables in (("silver", SILVER_TABLES), ("gold", GOLD_TABLES)):
        for tbl in tables:
            sql = (
                f'SELECT COUNT(*) AS files, COALESCE(SUM(file_size_in_bytes), 0) AS bytes, '
                f'COALESCE(SUM(record_count), 0) AS rows '
                f'FROM iceberg.{layer}."{tbl}$files"'
            )
            rows, _ = run_trino_sql(TRINO_URL, sql)
            files, size_bytes, rec_count = rows[0]
            summary[layer].append({
                "table": tbl,
                "files": int(files),
                "size_kb": round(int(size_bytes) / 1024, 2),
                "rows": int(rec_count),
            })
    return summary


def benchmark_queries() -> dict:
    results = {}
    for name, sql in BENCHMARK_QUERIES.items():
        direct_times = []
        row_cnt = 0
        for _ in range(RUNS):
            rows, ms = run_trino_sql(TRINO_URL, sql, json_wrapped=False)
            direct_times.append(round(ms, 1))
            row_cnt = len(rows)

        entry = {
            "rows_returned": row_cnt,
            "trino_direct_ms": direct_times,
            "trino_median_ms": round(statistics.median(direct_times), 1),
            "trino_avg_ms": round(statistics.mean(direct_times), 1),
        }

        if name in ("Q1_regional_category", "Q2_place_360_lifecycle", "Q3_monthly_seasonality", "Q4_youtube_top_channels"):
            bridge_times = []
            for _ in range(RUNS):
                _, ms = run_trino_sql(BRIDGE_URL, sql, json_wrapped=True)
                bridge_times.append(round(ms, 1))
            entry["bridge_ms"] = bridge_times
            entry["bridge_median_ms"] = round(statistics.median(bridge_times), 1)
            entry["bridge_overhead_ms"] = round(entry["bridge_median_ms"] - entry["trino_median_ms"], 1)

        results[name] = entry
    return results


def main() -> None:
    print("=== 1. ICEBERG STORAGE & ROW COUNTS ===")
    storage = measure_iceberg_tables()
    for layer in ("silver", "gold"):
        tot_kb = sum(t["size_kb"] for t in storage[layer])
        tot_rows = sum(t["rows"] for t in storage[layer])
        print(f"\n[{layer.upper()}] total_rows={tot_rows:,}, total_parquet_mb={tot_kb/1024:.2f} MB")
        for t in storage[layer]:
            print(f"  {t['table']:<40} rows={t['rows']:>8,} | files={t['files']:>2} | {t['size_kb']:>8.2f} KB")

    print("\n=== 2. TRINO OLAP & ODBC BRIDGE BENCHMARK ===")
    bench = benchmark_queries()
    for name, d in bench.items():
        line = f"  {name:<26} rows={d['rows_returned']:>4} | trino_med={d['trino_median_ms']:>6.1f} ms {d['trino_direct_ms']}"
        if "bridge_median_ms" in d:
            line += f" | bridge_med={d['bridge_median_ms']:>6.1f} ms (overhead {d['bridge_overhead_ms']:+.1f} ms)"
        print(line)

    q5_g = bench["Q5_gold_province_rollup"]["trino_median_ms"]
    q5_s = bench["Q5_silver_multijoin_equiv"]["trino_median_ms"]
    print(f"\nSpeedup Gold vs Silver Multi-Join (Q5): {q5_s / max(q5_g, 0.1):.2f}x ({q5_g:.1f} ms vs {q5_s:.1f} ms)")


if __name__ == "__main__":
    main()
