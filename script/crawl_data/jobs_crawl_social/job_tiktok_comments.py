from __future__ import annotations

import signal
import time
from pathlib import Path

import pandas as pd

from ..config import (
    MAX_TIKTOK_COMMENTS_PER_VIDEO,
    TIKTOK_COMMENTS_CRAWL_LOG_FILE,
    TIKTOK_COMMENTS_FILE,
    TIKTOK_VIDEOS_FILE,
    ensure_data_directories,
    env_bool,
    env_int,
)
from ..crawl_social.crawl_tiktok_comments import crawl_tiktok_comments_batch
from ..crawl_social.crawl_tiktok_videos import ApifyQuotaExceededError
from ..metrics.ingestion import RunMetrics
from ..utils.crawl_plan import load_crawl_plan, run_context, successful_item_ids
from ..utils.ingestion_storage import BronzeWriter, CheckpointStore, new_run_id
from ...alerts.discord import crawl_progress


COMMENT_COLUMNS = [
    "place_id", "place_name", "province_id", "province_name", "video_id",
    "video_url", "comment_id", "author_hash", "text", "likes",
    "reply_count", "comment_created_at", "crawled_at_utc",
]

LOG_COLUMNS = [
    "place_id", "place_name", "province_id", "province_name", "video_id",
    "video_url", "status", "comment_count", "error_message", "crawled_at",
]


def _append(rows: list[dict[str, object]], target: Path, columns: list[str]) -> None:
    if rows:
        target.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=columns).to_csv(
            target, mode="a", header=not target.exists(), index=False, encoding="utf-8-sig"
        )


def _select_videos(
    videos: pd.DataFrame,
    decision: dict[str, object] | None,
    successful: set[str],
    force_refresh: bool,
) -> pd.DataFrame:
    if decision is not None:
        target_video_ids = set(map(str, decision.get("item_ids", [])))
        existing_video_ids = set(map(str, decision.get("existing_video_ids", [])))
        target_place_ids = set(map(str, decision.get("place_ids", [])))
        if decision.get("include_new_videos"):
            videos = videos[videos["place_id"].astype(str).isin(target_place_ids)]
            videos = videos[
                videos["video_id"].astype(str).isin(target_video_ids)
                | ~videos["video_id"].astype(str).isin(existing_video_ids)
            ]
        else:
            videos = videos[videos["video_id"].astype(str).isin(target_video_ids)]

    if not force_refresh:
        videos = videos[~videos["video_id"].astype(str).isin(successful)]
    return videos.drop_duplicates(subset=["video_id"], keep="last").reset_index(drop=True)


def _existing_comment_keys(comment_file: Path) -> set[tuple[str, str, str]]:
    if not comment_file.exists():
        return set()
    comments = pd.read_csv(comment_file, dtype=str, encoding="utf-8-sig").fillna("")
    if not {"video_id", "comment_id", "author_hash", "text"}.issubset(comments.columns):
        return set()
    keys: set[tuple[str, str, str]] = set()
    for _, row in comments.iterrows():
        cid = str(row["comment_id"]).strip()
        if cid:
            keys.add((str(row["video_id"]), "__id__", cid))
        else:
            keys.add((str(row["video_id"]), str(row["author_hash"]), str(row["text"])))
    return keys


def _comment_key(record: dict[str, object]) -> tuple[str, str, str]:
    cid = str(record.get("comment_id") or "").strip()
    if cid:
        return (str(record["video_id"]), "__id__", cid)
    return (str(record["video_id"]), str(record.get("author_hash", "")), str(record.get("text", "")))


def run() -> None:
    ensure_data_directories()
    run_id = new_run_id("tiktok")
    plan = load_crawl_plan()
    context = run_context(plan, "tiktok_comments")
    metrics = RunMetrics("tiktok_comments", run_id, context)
    checkpoint = CheckpointStore(
        "tiktok/comments_crawl_log",
        run_id=run_id,
        metadata=context,
    )
    decision = plan["decisions"].get("tiktok_comments", {}) if plan else {}
    if plan and not decision.get("should_run"):
        metrics.finish("skipped")
        return

    if not TIKTOK_VIDEOS_FILE.exists():
        metrics.finish("skipped")
        return

    videos = pd.read_csv(TIKTOK_VIDEOS_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    if videos.empty or not {"video_id", "url"}.issubset(videos.columns):
        metrics.finish("skipped")
        return

    existing_keys = _existing_comment_keys(TIKTOK_COMMENTS_FILE)
    max_comments = env_int("MAX_TIKTOK_COMMENTS_PER_VIDEO", MAX_TIKTOK_COMMENTS_PER_VIDEO)
    batch_size = max(1, env_int("TIKTOK_COMMENT_BATCH_SIZE", 10))
    delay_seconds = env_int("TIKTOK_DELAY_SECONDS", 1)
    refresh_success = env_bool("TLCN_REFRESH_SUCCESS", False)
    force_refresh = refresh_success or bool(plan and plan.get("force_refresh"))

    candidate_video_ids = videos["video_id"].astype(str).drop_duplicates().tolist()
    successful = successful_item_ids("tiktok_comments", candidate_video_ids)
    videos = _select_videos(videos, decision if plan else None, successful, force_refresh)

    limit = env_int("TIKTOK_COMMENT_VIDEO_LIMIT", 0)
    if limit > 0:
        videos = videos.head(limit)

    remaining = len(videos)
    if videos.empty:
        metrics.finish("skipped")
        return

    bronze_comments = BronzeWriter("tiktok/comments", "tiktok", run_id=run_id, crawler_version="tiktok-comment-apify-1")
    bronze_log = BronzeWriter("tiktok/comments_crawl_log", "tiktok", run_id=run_id, crawler_version="tiktok-comment-apify-1")

    bronze_comment_records: list[dict[str, object]] = []
    bronze_log_records: list[dict[str, object]] = []

    def flush_bronze() -> None:
        if bronze_comment_records:
            bronze_comments.write(bronze_comment_records)
            bronze_comment_records.clear()
        if bronze_log_records:
            bronze_log.write(bronze_log_records)
            bronze_log_records.clear()

    def stop_handler(signum: int, frame: object) -> None:
        flush_bronze()
        report = metrics.finish("stopped")
        crawl_progress("tiktok_comments", report, remaining, stopped=True)
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, stop_handler)

    video_rows = [row.to_dict() for _, row in videos.iterrows()]
    for start in range(0, len(video_rows), batch_size):
        batch = video_rows[start : start + batch_size]
        try:
            grouped = crawl_tiktok_comments_batch(batch, max_comments_per_video=max_comments)
            for video in batch:
                vid = str(video.get("video_id", ""))
                records = grouped.get(vid, [])
                new_records = []
                for record in records:
                    key = _comment_key(record)
                    if key not in existing_keys:
                        existing_keys.add(key)
                        new_records.append(record)
                _append(new_records, TIKTOK_COMMENTS_FILE, COMMENT_COLUMNS)
                bronze_comment_records.extend(new_records)
                log_row = {
                    "place_id": video.get("place_id", ""),
                    "place_name": video.get("place_name", ""),
                    "province_id": video.get("province_id", ""),
                    "province_name": video.get("province_name", ""),
                    "video_id": vid,
                    "video_url": video.get("url", ""),
                    "status": "SUCCESS",
                    "comment_count": len(new_records),
                    "error_message": "",
                    "crawled_at": pd.Timestamp.utcnow().isoformat(),
                }
                _append([log_row], TIKTOK_COMMENTS_CRAWL_LOG_FILE, LOG_COLUMNS)
                bronze_log_records.append(log_row)
                checkpoint.mark(vid, "SUCCESS")
                metrics.mark("success")
                remaining -= 1
        except ApifyQuotaExceededError as quota_err:
            for video in batch:
                vid = str(video.get("video_id", ""))
                log_row = {
                    "place_id": video.get("place_id", ""),
                    "place_name": video.get("place_name", ""),
                    "province_id": video.get("province_id", ""),
                    "province_name": video.get("province_name", ""),
                    "video_id": vid,
                    "video_url": video.get("url", ""),
                    "status": "FAILED_RATE_LIMIT",
                    "comment_count": 0,
                    "error_message": str(quota_err),
                    "crawled_at": pd.Timestamp.utcnow().isoformat(),
                }
                _append([log_row], TIKTOK_COMMENTS_CRAWL_LOG_FILE, LOG_COLUMNS)
                bronze_log_records.append(log_row)
                checkpoint.mark(vid, "FAILED", error_message=str(quota_err))
                metrics.mark("failed")
                remaining -= 1
            flush_bronze()
            metrics.finish("stopped")
            raise
        except Exception as error:
            for video in batch:
                vid = str(video.get("video_id", ""))
                log_row = {
                    "place_id": video.get("place_id", ""),
                    "place_name": video.get("place_name", ""),
                    "province_id": video.get("province_id", ""),
                    "province_name": video.get("province_name", ""),
                    "video_id": vid,
                    "video_url": video.get("url", ""),
                    "status": type(error).__name__,
                    "comment_count": 0,
                    "error_message": str(error),
                    "crawled_at": pd.Timestamp.utcnow().isoformat(),
                }
                _append([log_row], TIKTOK_COMMENTS_CRAWL_LOG_FILE, LOG_COLUMNS)
                bronze_log_records.append(log_row)
                checkpoint.mark(vid, "FAILED", error_message=str(error))
                metrics.mark("failed")
                remaining -= 1

        report = metrics.write()
        crawl_progress("tiktok_comments", report, remaining)
        if delay_seconds > 0 and remaining > 0:
            time.sleep(delay_seconds)

    flush_bronze()
    report = metrics.finish()
    failed_count = int(report.get("failed", 0))
    success_count = int(report.get("success", 0))
    if failed_count > 0 and success_count == 0:
        raise RuntimeError(
            f"TikTok comments failed completely: {failed_count} failed videos and 0 succeeded"
        )
    elif failed_count > 0:
        print(
            f"[WARNING] TikTok comments had {failed_count} failed videos out of {report.get('total', 0)} "
            f"({success_count} succeeded)"
        )


if __name__ == "__main__":
    run()
