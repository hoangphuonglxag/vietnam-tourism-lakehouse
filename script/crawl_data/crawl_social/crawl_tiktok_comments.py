from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

from ..config import (
    APIFY_TIKTOK_COMMENT_ACTOR,
    APIFY_TIMEOUT_SECONDS,
    MAX_TIKTOK_COMMENTS_PER_VIDEO,
)
from .crawl_tiktok_videos import _call_apify_actor_sync, _epoch_to_iso, _safe_int


_VIDEO_ID_RE = re.compile(r"/video/(\d+)")


def _extract_video_id_from_url(url: str) -> str:
    match = _VIDEO_ID_RE.search(str(url or ""))
    return match.group(1) if match else ""


def _hash_author(username: str) -> str:
    cleaned = str(username or "").strip().lower()
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def crawl_tiktok_comments_batch(
    videos: list[dict[str, str]],
    max_comments_per_video: int = MAX_TIKTOK_COMMENTS_PER_VIDEO,
    *,
    api_token: str | None = None,
    actor_id: str = APIFY_TIKTOK_COMMENT_ACTOR,
    timeout: int = APIFY_TIMEOUT_SECONDS,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch top TikTok comments for a batch of videos via Apify clockworks/tiktok-comments-scraper."""
    video_by_id: dict[str, dict[str, str]] = {}
    post_urls: list[str] = []

    for video in videos:
        vid = str(video.get("video_id", "")).strip()
        url = str(video.get("url", "")).strip()
        if not vid or not url:
            continue
        if vid not in video_by_id:
            video_by_id[vid] = video
            post_urls.append(url)

    if not post_urls:
        return {}

    payload = {
        "postURLs": post_urls,
        "commentsPerPost": max(1, int(max_comments_per_video)),
        "maxRepliesPerComment": 0,
    }
    raw_items = _call_apify_actor_sync(
        actor_id,
        payload,
        api_token=api_token,
        timeout=timeout,
    )

    grouped: dict[str, list[dict[str, Any]]] = {vid: [] for vid in video_by_id}
    crawled_at_utc = datetime.now(timezone.utc).isoformat()

    for item in raw_items:
        vid = str(
            item.get("awemeId")
            or item.get("videoId")
            or _extract_video_id_from_url(
                item.get("videoWebUrl")
                or item.get("submittedVideoUrl")
                or item.get("input")
                or ""
            )
        ).strip()
        if vid not in video_by_id:
            continue

        video = video_by_id[vid]
        author_username = str(item.get("uniqueId") or item.get("author") or "").strip()
        comment_text = str(item.get("text") or "").strip()
        if not comment_text:
            continue

        grouped[vid].append(
            {
                "place_id": str(video.get("place_id", "")),
                "place_name": str(video.get("place_name", "")),
                "province_id": str(video.get("province_id", "")),
                "province_name": str(video.get("province_name", "")),
                "video_id": vid,
                "video_url": str(video.get("url", "")),
                "comment_id": str(item.get("cid") or item.get("commentId") or "").strip(),
                "author_hash": _hash_author(author_username),
                "text": comment_text,
                "likes": _safe_int(item.get("diggCount") if item.get("diggCount") is not None else item.get("likes")),
                "reply_count": _safe_int(item.get("replyCommentTotal")),
                "comment_created_at": _epoch_to_iso(item.get("createTimeISO") or item.get("createTime")),
                "crawled_at_utc": crawled_at_utc,
            }
        )

    return grouped
