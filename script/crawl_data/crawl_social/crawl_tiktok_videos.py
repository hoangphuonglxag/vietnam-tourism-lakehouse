from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Iterable

import requests

from ..config import (
    APIFY_API_BASE_URL,
    APIFY_API_TOKEN,
    APIFY_TIKTOK_VIDEO_ACTOR,
    APIFY_TIMEOUT_SECONDS,
    MAX_TIKTOK_VIDEOS_PER_PLACE,
)


class ApifyQuotaExceededError(RuntimeError):
    """Raised when Apify account hits its monthly usage/credit limit."""


def normalize_text(value: object, *, strip_accents: bool = False) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = text.replace("đ", "d") if strip_accents else text
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    if strip_accents:
        text = "".join(
            char
            for char in unicodedata.normalize("NFD", text)
            if unicodedata.category(char) != "Mn"
        )
    return text


def _values(place: dict[str, str], field: str) -> list[str]:
    return [
        item.strip()
        for item in str(place.get(field, "")).split("|")
        if item.strip()
    ]


def generate_tiktok_queries(place: dict[str, str]) -> list[str]:
    """Generate a focused place query (prefer Vietnamese name, avoid generic 'du lịch' drift)."""
    name_vi = str(place.get("name_vi", "")).strip()
    place_name = str(place.get("place_name", "")).strip()
    name = name_vi or place_name
    province = str(place.get("province_name", "")).strip()
    if not name:
        return []
    norm_name = normalize_text(name, strip_accents=True)
    norm_province = normalize_text(province, strip_accents=True)
    if norm_province and norm_province not in norm_name and len(norm_name.split()) <= 4:
        return [f"{name} {province}"]
    return [name]


def _epoch_to_iso(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, str) and ("T" in value or "-" in value):
        return value
    try:
        ts = float(value)
        if ts > 1e12:
            ts = ts / 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return str(value)


def _safe_int(value: Any) -> int:
    try:
        return int(value) if value not in (None, "") else 0
    except (TypeError, ValueError):
        return 0


def _extract_hashtags(item: dict[str, Any]) -> str:
    raw = item.get("hashtags") or []
    tags: list[str] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                name = str(entry.get("name") or entry.get("title") or "").strip()
            else:
                name = str(entry).strip()
            if name and name not in tags:
                tags.append(name)
    return "|".join(tags)


def _call_apify_actor_sync(
    actor_id: str,
    payload: dict[str, Any],
    *,
    api_token: str | None = None,
    timeout: int = APIFY_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    token = (api_token or APIFY_API_TOKEN).strip()
    if not token:
        raise RuntimeError(
            "Missing APIFY_API_TOKEN environment variable. "
            "Set APIFY_API_TOKEN in .env before running TikTok crawlers."
        )
    normalized_actor = actor_id.replace("/", "~")
    url = f"{APIFY_API_BASE_URL}/acts/{normalized_actor}/run-sync-get-dataset-items"
    response = requests.post(
        url,
        params={"token": token, "clean": "true", "format": "json"},
        json=payload,
        timeout=timeout,
    )
    if response.status_code in {402, 403}:
        body = response.text[:500]
        if "limit" in body.lower() or "credit" in body.lower() or response.status_code == 402:
            raise ApifyQuotaExceededError(
                f"Apify quota/credit limit reached (HTTP {response.status_code}): {body}"
            )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def crawl_place_tiktok_videos(
    place: dict[str, str],
    max_videos: int = MAX_TIKTOK_VIDEOS_PER_PLACE,
    *,
    api_token: str | None = None,
    actor_id: str = APIFY_TIKTOK_VIDEO_ACTOR,
    timeout: int = APIFY_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    """Fetch TikTok video metadata for a single place via Apify clockworks/tiktok-scraper."""
    queries = generate_tiktok_queries(place)
    if not queries:
        return []

    query = queries[0]
    payload = {
        "searchQueries": [query],
        "resultsPerPage": max(1, int(max_videos)),
        "searchSection": "/video",
        "shouldDownloadVideos": False,
        "shouldDownloadCovers": False,
        "shouldDownloadSubtitles": False,
        "shouldDownloadSlideshowImages": False,
    }
    raw_items = _call_apify_actor_sync(
        actor_id,
        payload,
        api_token=api_token,
        timeout=timeout,
    )

    crawled_at = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for item in raw_items:
        video_id = str(item.get("id") or item.get("videoId") or "").strip()
        if not video_id or video_id in seen_ids:
            continue
        seen_ids.add(video_id)

        author_meta = item.get("authorMeta") if isinstance(item.get("authorMeta"), dict) else {}
        video_meta = item.get("videoMeta") if isinstance(item.get("videoMeta"), dict) else {}

        author_username = str(
            author_meta.get("name")
            or author_meta.get("uniqueId")
            or item.get("author")
            or ""
        ).strip()
        author_id = str(author_meta.get("id") or "").strip()
        author_nickname = str(author_meta.get("nickName") or author_meta.get("nickname") or "").strip()

        video_url = str(item.get("webVideoUrl") or item.get("url") or "").strip()
        if not video_url and author_username:
            video_url = f"https://www.tiktok.com/@{author_username}/video/{video_id}"

        results.append(
            {
                "place_id": str(place.get("place_id", "")),
                "place_name": str(place.get("place_name", "")),
                "province_id": str(place.get("province_id", "")),
                "province_name": str(place.get("province_name", "")),
                "query": query,
                "video_id": video_id,
                "caption": str(item.get("text") or item.get("desc") or "").strip(),
                "hashtags": _extract_hashtags(item),
                "author_id": author_id,
                "author_username": author_username,
                "author_nickname": author_nickname,
                "views": _safe_int(item.get("playCount")),
                "likes": _safe_int(item.get("diggCount")),
                "comments": _safe_int(item.get("commentCount")),
                "shares": _safe_int(item.get("shareCount")),
                "collects": _safe_int(item.get("collectCount")),
                "duration_seconds": _safe_int(video_meta.get("duration") or item.get("duration")),
                "published_at": _epoch_to_iso(item.get("createTimeISO") or item.get("createTime")),
                "url": video_url,
                "crawled_at": crawled_at,
            }
        )

    return results[:max_videos]


_GENERIC_PLACE_STOPWORDS = {
    "nha",
    "pho",
    "duong",
    "quan",
    "huyen",
    "tinh",
    "thanh",
    "tp",
    "thi",
    "xa",
    "phuong",
    "khu",
    "du",
    "lich",
    "di",
    "tich",
    "su",
    "quoc",
    "gia",
    "sinh",
    "thai",
    "danh",
    "thang",
    "diem",
    "tai",
    "cua",
    "va",
}


def _core_place_tokens(normalized_name: str) -> list[str]:
    tokens = [t for t in normalized_name.split() if len(t) >= 2]
    core = [t for t in tokens if t not in _GENERIC_PLACE_STOPWORDS]
    return core if core else tokens


def resolve_tiktok_video(
    video: dict[str, Any],
    place: dict[str, str],
) -> dict[str, Any]:
    caption = normalize_text(video.get("caption", ""), strip_accents=True)
    hashtags = normalize_text(str(video.get("hashtags", "")).replace("|", " "), strip_accents=True)
    searchable = f"{caption} {hashtags}".strip()
    compact_searchable = searchable.replace(" ", "")

    canonical = normalize_text(place.get("place_name", ""), strip_accents=True)
    aliases = [normalize_text(v, strip_accents=True) for v in _values(place, "aliases")]
    names = [n for n in [canonical, *aliases] if n]

    name_score = 0.0
    for name in names:
        compact_name = name.replace(" ", "")
        if name in searchable or (len(compact_name) >= 5 and compact_name in compact_searchable):
            name_score = 1.0
            break

        core_tokens = _core_place_tokens(name)
        core_phrase = " ".join(core_tokens)
        compact_core = "".join(core_tokens)

        if (len(core_tokens) >= 2 and core_phrase in searchable) or (
            len(compact_core) >= 5 and compact_core in compact_searchable
        ):
            name_score = max(name_score, 0.92)
            continue

        if core_tokens:
            token_hit = sum(1 for t in core_tokens if t in searchable) / len(core_tokens)
            seq_ratio = SequenceMatcher(None, core_phrase, caption[: max(len(core_phrase) * 2, 80)]).ratio()
            name_score = max(name_score, token_hit * 0.85, seq_ratio)

    province = normalize_text(place.get("province_name", ""), strip_accents=True)
    province_compact = province.replace(" ", "")
    location_hit = bool(
        province
        and (
            province in searchable
            or (len(province_compact) >= 4 and province_compact in compact_searchable)
        )
    )
    location_score = 1.0 if location_hit else 0.0

    score = round(min(1.0, name_score * 0.75 + location_score * 0.25), 4)

    if name_score >= 0.70:
        status = "accepted"
        reason = "place_name_and_province_match" if location_hit else "place_name_match"
    elif name_score >= 0.45 and location_hit:
        status = "accepted"
        reason = "partial_name_with_province_match"
    else:
        status = "rejected"
        reason = "low_place_relevance"

    return {
        **video,
        "resolution_score": score,
        "resolution_status": status,
        "resolution_reason": reason,
    }


def resolve_tiktok_candidates(
    records: Iterable[dict[str, Any]],
    place: dict[str, str],
) -> list[dict[str, Any]]:
    return [resolve_tiktok_video(record, place) for record in records]
