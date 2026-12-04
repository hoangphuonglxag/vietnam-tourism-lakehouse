from __future__ import annotations

import signal
import time
from pathlib import Path

import pandas as pd

from ..config import (
    MAX_TIKTOK_VIDEOS_PER_PLACE,
    PLACES_CATEGORIES_FILE,
    PLACES_FILE,
    PLACE_TAXONOMY_FILE,
    TIKTOK_CRAWL_LOG_FILE,
    TIKTOK_SEARCH_CANDIDATES_FILE,
    TIKTOK_VIDEOS_FILE,
    ensure_data_directories,
    env_bool,
    env_int,
)
from ..crawl_social.crawl_tiktok_videos import (
    ApifyQuotaExceededError,
    crawl_place_tiktok_videos,
    generate_tiktok_queries,
    resolve_tiktok_candidates,
)
from ..metrics.ingestion import RunMetrics
from ..utils.crawl_plan import load_crawl_plan, run_context
from ..utils.ingestion_storage import BronzeWriter, CheckpointStore, new_run_id
from ...alerts.discord import crawl_progress


VIDEO_COLUMNS = [
    "place_id", "place_name", "province_id", "province_name", "query",
    "video_id", "caption", "hashtags", "author_id", "author_username",
    "author_nickname", "views", "likes", "comments", "shares", "collects",
    "duration_seconds", "published_at", "url", "crawled_at",
]

CANDIDATE_COLUMNS = [
    *VIDEO_COLUMNS,
    "resolution_score", "resolution_status", "resolution_reason",
]

LOG_COLUMNS = [
    "place_id", "place_name", "province_id", "province_name", "query",
    "status", "video_count", "error_message", "crawled_at",
]


def _append(rows: list[dict[str, object]], target: Path, columns: list[str]) -> None:
    if not rows:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=columns).to_csv(
        target, mode="a", header=not target.exists(), index=False, encoding="utf-8-sig"
    )


def _successful_places(log_file: Path) -> set[str]:
    if not log_file.exists():
        return set()
    log = pd.read_csv(log_file, dtype=str, encoding="utf-8-sig")
    if "place_id" not in log or "status" not in log:
        return set()
    return set(log.loc[log["status"].astype(str).str.upper().eq("SUCCESS"), "place_id"].dropna())


def _existing_video_keys(video_file: Path) -> set[tuple[str, str]]:
    if not video_file.exists():
        return set()
    videos = pd.read_csv(video_file, dtype=str, encoding="utf-8-sig")
    if not {"place_id", "video_id"}.issubset(videos.columns):
        return set()
    return set(zip(videos["place_id"].dropna(), videos["video_id"].dropna()))


def _load_places() -> pd.DataFrame:
    places = pd.read_csv(PLACES_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    if "tourism_status" in places.columns:
        places = places[places["tourism_status"].astype(str).str.lower() != "rejected"]
    if not PLACES_CATEGORIES_FILE.exists() or not PLACE_TAXONOMY_FILE.exists():
        places["category_terms"] = ""
        return places

    categories = pd.read_csv(PLACES_CATEGORIES_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    taxonomy = pd.read_csv(PLACE_TAXONOMY_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    categories = categories.merge(
        taxonomy[["category_id", "name_vi", "name_en"]],
        on="category_id",
        how="left",
        suffixes=("", "_taxonomy"),
    )

    def combine(row: pd.DataFrame) -> str:
        values: list[str] = []
        for column in ("subcategory", "category", "name_vi", "name_en"):
            if column in row:
                values.extend(str(value).strip() for value in row[column] if str(value).strip())
        return "|".join(dict.fromkeys(values))

    category_terms = categories.groupby("place_id", sort=False).apply(combine, include_groups=False).rename("category_terms")
    return places.merge(category_terms, on="place_id", how="left").fillna({"category_terms": ""})


def run() -> None:
    ensure_data_directories()
    run_id = new_run_id("tiktok")
    plan = load_crawl_plan()
    context = run_context(plan, "tiktok_videos")
    metrics = RunMetrics("tiktok_videos", run_id, context)
    decision = plan["decisions"].get("tiktok_videos", {}) if plan else {}
    if plan and not decision.get("should_run"):
        metrics.finish("skipped")
        return

    checkpoint = CheckpointStore("tiktok/crawl_log", run_id=run_id, metadata=context)
    places = _load_places()
    successful = _successful_places(TIKTOK_CRAWL_LOG_FILE)
    existing_keys = _existing_video_keys(TIKTOK_VIDEOS_FILE)
    max_videos = env_int("MAX_TIKTOK_VIDEOS_PER_PLACE", MAX_TIKTOK_VIDEOS_PER_PLACE)
    delay_seconds = env_int("TIKTOK_DELAY_SECONDS", 1)
    refresh_success = env_bool("TLCN_REFRESH_SUCCESS", False)

    if plan:
        ordered_ids = [str(pid) for pid in decision.get("place_ids", [])]
        target_set = set(ordered_ids)
        places = places[places["place_id"].astype(str).isin(target_set)].copy()
        rank_map = {pid: idx for idx, pid in enumerate(ordered_ids)}
        places["_plan_order"] = places["place_id"].astype(str).map(rank_map).fillna(10**9)
        places = places.sort_values("_plan_order", kind="stable").drop(columns=["_plan_order"])
    elif not refresh_success:
        places = places[
            ~places["place_id"].astype(str).isin(successful)
            & ~places["place_id"].astype(str).map(checkpoint.is_success)
        ]

    limit = env_int("TIKTOK_MAX_PLACES", 0)
    if limit > 0:
        places = places.head(limit)

    remaining = len(places)
    if places.empty:
        metrics.finish("skipped")
        return

    bronze_videos = BronzeWriter("tiktok/videos", "tiktok", run_id=run_id, crawler_version="tiktok-apify-1")
    bronze_candidates = BronzeWriter("tiktok/search_candidates", "tiktok", run_id=run_id, crawler_version="tiktok-apify-1")
    bronze_log = BronzeWriter("tiktok/crawl_log", "tiktok", run_id=run_id, crawler_version="tiktok-apify-1")

    bronze_video_records: list[dict[str, object]] = []
    bronze_candidate_records: list[dict[str, object]] = []
    bronze_log_records: list[dict[str, object]] = []

    def flush_bronze() -> None:
        if bronze_video_records:
            bronze_videos.write(bronze_video_records)
            bronze_video_records.clear()
        if bronze_candidate_records:
            bronze_candidates.write(bronze_candidate_records)
            bronze_candidate_records.clear()
        if bronze_log_records:
            bronze_log.write(bronze_log_records)
            bronze_log_records.clear()

    def stop_handler(signum: int, frame: object) -> None:
        flush_bronze()
        report = metrics.finish("stopped")
        crawl_progress("tiktok_videos", report, remaining, stopped=True)
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, stop_handler)

    for _, row in places.iterrows():
        place = row.to_dict()
        place_id = str(place.get("place_id", ""))
        if not place_id:
            metrics.mark("skipped")
            remaining -= 1
            continue
        if not plan and not refresh_success and (place_id in successful or checkpoint.is_success(place_id)):
            metrics.mark("skipped")
            remaining -= 1
            continue

        query = " | ".join(generate_tiktok_queries(place))
        try:
            raw_records = crawl_place_tiktok_videos(place, max_videos=max_videos)
            resolved = resolve_tiktok_candidates(raw_records, place)
            _append(resolved, TIKTOK_SEARCH_CANDIDATES_FILE, CANDIDATE_COLUMNS)
            bronze_candidate_records.extend(resolved)

            accepted = [record for record in resolved if record["resolution_status"] == "accepted"]
            new_records = []
            for record in accepted:
                key = (str(record["place_id"]), str(record["video_id"]))
                if key not in existing_keys:
                    existing_keys.add(key)
                    new_records.append(record)

            _append(new_records, TIKTOK_VIDEOS_FILE, VIDEO_COLUMNS)
            bronze_video_records.extend(new_records)

            log_row = {
                **place,
                "query": query,
                "status": "SUCCESS",
                "video_count": len(new_records),
                "error_message": "",
                "crawled_at": pd.Timestamp.utcnow().isoformat(),
            }
            _append([log_row], TIKTOK_CRAWL_LOG_FILE, LOG_COLUMNS)
            bronze_log_records.append(log_row)
            checkpoint.mark(place_id, "SUCCESS")
            metrics.mark("success")
        except ApifyQuotaExceededError as quota_err:
            log_row = {
                **place,
                "query": query,
                "status": "FAILED_RATE_LIMIT",
                "video_count": 0,
                "error_message": str(quota_err),
                "crawled_at": pd.Timestamp.utcnow().isoformat(),
            }
            _append([log_row], TIKTOK_CRAWL_LOG_FILE, LOG_COLUMNS)
            bronze_log_records.append(log_row)
            checkpoint.mark(place_id, "FAILED", error_message=str(quota_err))
            metrics.mark("failed")
            flush_bronze()
            metrics.finish("stopped")
            raise
        except Exception as error:
            log_row = {
                **place,
                "query": query,
                "status": type(error).__name__,
                "video_count": 0,
                "error_message": str(error),
                "crawled_at": pd.Timestamp.utcnow().isoformat(),
            }
            _append([log_row], TIKTOK_CRAWL_LOG_FILE, LOG_COLUMNS)
            bronze_log_records.append(log_row)
            checkpoint.mark(place_id, "FAILED", error_message=str(error))
            metrics.mark("failed")

        remaining -= 1
        report = metrics.write()
        crawl_progress("tiktok_videos", report, remaining)
        if delay_seconds > 0 and remaining > 0:
            time.sleep(delay_seconds)

    flush_bronze()
    report = metrics.finish()
    failed_count = int(report.get("failed", 0))
    success_count = int(report.get("success", 0))
    if failed_count > 0 and success_count == 0:
        raise RuntimeError(
            f"TikTok videos failed completely: {failed_count} failed places and 0 succeeded"
        )
    elif failed_count > 0:
        print(
            f"[WARNING] TikTok videos had {failed_count} failed places out of {report.get('total', 0)} "
            f"({success_count} succeeded)"
        )


if __name__ == "__main__":
    run()
