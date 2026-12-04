""" 
{
  "provinces": ["An Giang"],
  "place_ids": ["OSM_node_4346215389"],
  "categories": [],
  "datasets": [
    "google_ratings",
    "google_reviews",
    "youtube_videos",
    "youtube_comments"
  ],
  "dry_run": true,
  "force_refresh": false,
  "freshness_days": {
    "google_ratings": 7,
    "google_reviews": 14,
    "youtube_videos": 7,
    "youtube_comments": 7
  }
}
"""


# {
#   "place_ids": ["OSM_node_4346215389"],
#   "datasets": [
#     "google_ratings",
#     "google_reviews",
#     "youtube_videos",
#     "youtube_comments"
#   ],
#   "dry_run": true,
#   "force_refresh": false,
#   "freshness_days": {
#     "google_ratings": 7,
#     "google_reviews": 14,
#     "youtube_videos": 7,
#     "youtube_comments": 7
#   }
# }
# docker compose exec airflow-scheduler \
#   airflow dags trigger dag_crawl_social_historical_data \
#   --conf '{"place_ids":["OSM_node_4346215389"],"datasets":["google_ratings","google_reviews","youtube_videos","youtube_comments"],"dry_run":true,"force_refresh":false,"freshness_days":{"google_ratings":7,"google_reviews":14,"youtube_videos":7,"youtube_comments":7}}'
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import (
    DEFAULT_FRESHNESS_DAYS,
    GOOGLE_MAPS_RATINGS_FILE,   
    GOOGLE_MAPS_REVIEWS_FILE,
    PLACES_CATEGORIES_FILE,
    PLACES_FILE,
    PLACE_TAXONOMY_FILE,
    PLANS_ROOT,
    PROJECT_ROOT,
    TIKTOK_COMMENTS_CRAWL_LOG_FILE,
    TIKTOK_COMMENTS_FILE,
    TIKTOK_CRAWL_LOG_FILE,
    TIKTOK_VIDEOS_FILE,
    YOUTUBE_COMMENTS_CRAWL_LOG_FILE,
    YOUTUBE_COMMENTS_FILE,
    YOUTUBE_CRAWL_LOG_FILE,
    YOUTUBE_VIDEOS_FILE,
)
from .ingestion_storage import CheckpointStore


_DEFAULT_DATASETS = ("ratings", "reviews", "videos", "comments")
_OPERATIONS = {
    "ratings": "google_ratings",
    "reviews": "google_reviews",
    "videos": "youtube_videos",
    "comments": "youtube_comments",
    "tiktok_videos": "tiktok_videos",
    "tiktok_comments": "tiktok_comments",
}
_AIRFLOW_TASKS = {
    "google_ratings": "crawl_google_maps_ratings",
    "google_reviews": "crawl_google_maps_reviews",
    "youtube_videos": "crawl_youtube_videos",
    "youtube_comments": "crawl_youtube_comments",
    "tiktok_videos": "crawl_tiktok_videos",
    "tiktok_comments": "crawl_tiktok_comments",
}
_OPERATION_STATE = {
    "ratings": "google_maps/ratings",
    "reviews": "google_maps/reviews",
    "videos": "youtube/crawl_log",
    "comments": "youtube/comments_crawl_log",
    "tiktok_videos": "tiktok/crawl_log",
    "tiktok_comments": "tiktok/comments_crawl_log",
}
_OPERATION_HISTORY = {
    "ratings": (GOOGLE_MAPS_RATINGS_FILE, "place_id", "crawled_at", "crawl_status"),
    "reviews": (GOOGLE_MAPS_REVIEWS_FILE, "place_id", "crawled_at_utc", None),
    "videos": (YOUTUBE_CRAWL_LOG_FILE, "place_id", "crawled_at", "status"),
    "comments": (YOUTUBE_COMMENTS_CRAWL_LOG_FILE, "video_id", "crawled_at", "status"),
    "tiktok_videos": (TIKTOK_CRAWL_LOG_FILE, "place_id", "crawled_at", "status"),
    "tiktok_comments": (TIKTOK_COMMENTS_CRAWL_LOG_FILE, "video_id", "crawled_at", "status"),
}
_OPERATION_DATA = {
    "ratings": GOOGLE_MAPS_RATINGS_FILE,
    "reviews": GOOGLE_MAPS_REVIEWS_FILE,
    "videos": YOUTUBE_VIDEOS_FILE,
    "comments": YOUTUBE_COMMENTS_FILE,
    "tiktok_videos": TIKTOK_VIDEOS_FILE,
    "tiktok_comments": TIKTOK_COMMENTS_FILE,
}

CORE_TOURISM_TAGS = {
    "attraction",
    "theme_park",
    "museum",
    "gallery",
    "zoo",
    "aquarium",
    "hotel",
    "resort",
    "viewpoint",
    "guest_house",
    "hostel",
    "motel",
}
CORE_NATURAL_TAGS = {"cave_entrance", "beach", "hot_spring"}
CORE_HISTORIC_TAGS = {"castle", "archaeological_site", "ruins"}
CORE_LEISURE_TAGS = {"water_park", "nature_reserve"}


def _normalize(value: object) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    without_marks = without_marks.replace("đ", "d").replace("Đ", "D")
    return re.sub(r"[^a-z0-9]+", " ", without_marks.casefold()).strip()


def _request_values(request: dict[str, Any], field: str, plural_field: str) -> list[str]:
    raw = request.get(plural_field)
    if raw is None:
        raw = request.get(field)
    if raw is None or raw == [] or raw == "":
        return []
    values = raw if isinstance(raw, list) else [raw]
    if any(not isinstance(value, str) for value in values):
        raise ValueError(f"{plural_field} must contain strings")
    cleaned = [value.strip() for value in values if value.strip()]
    if not cleaned:
        return []
    return list(dict.fromkeys(cleaned))


def _reference_version() -> str:
    digest = hashlib.sha256()
    for path in (PLACES_FILE, PLACES_CATEGORIES_FILE, PLACE_TAXONOMY_FILE):
        digest.update(path.name.encode("utf-8"))
        if path.exists():
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        else:
            digest.update(b"missing")
    return digest.hexdigest()


def _requested_datasets(raw: object) -> list[str]:
    if raw is None:
        return list(_DEFAULT_DATASETS)
    if not isinstance(raw, list) or not raw:
        raise ValueError("datasets must be a non-empty list")
    aliases = {
        "google_ratings": "ratings",
        "google_reviews": "reviews",
        "youtube_videos": "videos",
        "youtube_comments": "comments",
        "tiktok_videos": "tiktok_videos",
        "tiktok_comments": "tiktok_comments",
    }
    normalized = []
    for item in raw:
        dataset = aliases.get(str(item).strip().lower(), str(item).strip().lower())
        if dataset not in _OPERATIONS:
            raise ValueError(f"Unsupported dataset in crawl request: {item!r}")
        if dataset not in normalized:
            normalized.append(dataset)
    return [dataset for dataset in _OPERATIONS if dataset in normalized]


def _parse_bool(value: object, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off", ""}:
            return False
    raise ValueError(f"{name} must be a boolean")


def _freshness_settings(request: dict[str, Any], datasets: list[str]) -> dict[str, int]:
    override = request.get("freshness_days", {})
    if isinstance(override, int):
        override = {dataset: override for dataset in datasets}
    if not isinstance(override, dict):
        raise ValueError("freshness_days must be an integer or a dataset-to-days object")
    result: dict[str, int] = {}
    for dataset in datasets:
        days = override.get(dataset, DEFAULT_FRESHNESS_DAYS[dataset])
        if isinstance(days, bool) or not isinstance(days, int) or days < 0:
            raise ValueError(f"freshness_days[{dataset!r}] must be a non-negative integer")
        result[dataset] = days
    return result


def _load_category_terms() -> dict[str, str]:
    if not PLACES_CATEGORIES_FILE.exists() or not PLACE_TAXONOMY_FILE.exists():
        return {}
    categories = pd.read_csv(PLACES_CATEGORIES_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    taxonomy = pd.read_csv(PLACE_TAXONOMY_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    if not {"place_id", "category_id"}.issubset(categories.columns):
        return {}
    if not {"category_id", "category", "subcategory", "group"}.issubset(taxonomy.columns):
        return {}
    taxonomy_fields = [
        field for field in ("group", "category", "subcategory", "name_vi", "name_en")
        if field in taxonomy.columns
    ]
    merged = categories[["place_id", "category_id"]].merge(
        taxonomy[["category_id", *taxonomy_fields]],
        on="category_id",
        how="left",
    )
    return {
        str(place_id): "|".join(
            str(value)
            for value in group[taxonomy_fields].to_numpy().ravel()
            if str(value).strip()
        )
        for place_id, group in merged.groupby("place_id", sort=False)
    }


def _known_category_terms() -> set[str]:
    if not PLACE_TAXONOMY_FILE.exists():
        return set()
    taxonomy = pd.read_csv(PLACE_TAXONOMY_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    return {
        _normalize(value)
        for field in ("group", "category", "subcategory", "name_vi", "name_en")
        if field in taxonomy.columns
        for value in taxonomy[field]
        if _normalize(value)
    }


def _load_places_from_minio_or_local() -> pd.DataFrame:
    """Load curated places with priority: MinIO Bronze S3 -> Local Reference File."""
    import os
    s3_uri = os.getenv("TLCN_BRONZE_S3_URI", "s3://lakehouse/bronze").rstrip("/")
    endpoint = os.getenv("S3_ENDPOINT", "http://minio:9000")
    key = os.getenv("MINIO_ROOT_USER", "lakehouse_admin")
    secret = os.getenv("MINIO_ROOT_PASSWORD", "minIO123")
    region = os.getenv("AWS_REGION", "us-east-1")

    # 1. Thử đọc trực tiếp từ MinIO S3 Object Storage (Cloud-Native Bronze)
    try:
        import s3fs
        s3 = s3fs.S3FileSystem(
            key=key,
            secret=secret,
            client_kwargs={"endpoint_url": endpoint, "region_name": region},
        )
        bucket_prefix = s3_uri.removeprefix("s3://") + "/places"
        if s3.exists(bucket_prefix):
            all_files = s3.glob(f"{bucket_prefix}/**/*.jsonl")
            if all_files:
                # Đọc partition mới nhất trên MinIO
                latest_file = sorted(all_files)[-1]
                with s3.open(latest_file, "r", encoding="utf-8") as f:
                    lines = [json.loads(line) for line in f if line.strip()]
                    if lines:
                        df = pd.DataFrame(lines).fillna("")
                        return df
    except Exception:
        pass

    # 2. Fallback sang file local nếu chưa có MinIO hoặc chạy ngoài container
    if PLACES_FILE.exists():
        return pd.read_csv(PLACES_FILE, dtype=str, encoding="utf-8-sig").fillna("")

    raise FileNotFoundError(f"Curated places reference is missing in both MinIO S3 and local path: {PLACES_FILE}")


def _load_places(request: dict[str, Any]) -> pd.DataFrame:
    places = _load_places_from_minio_or_local()
    required = {"place_id", "place_name", "province_id", "province_name"}
    missing = sorted(required - set(places.columns))
    if missing:
        raise ValueError(f"Curated places reference is missing columns: {missing}")

    if "validation_status" in places:
        places = places[places["validation_status"].str.lower() == "valid"]
    if "crawl_eligible" in places:
        places = places[places["crawl_eligible"].astype(str).str.lower().isin({"true", "1", "yes"})]
    else:
        raise ValueError(
            "Missing crawl_eligible column in curated places reference"
        )
    category_source = places.copy()

    provinces = _request_values(request, "province", "provinces")
    if provinces:
        wanted_provinces = {_normalize(value) for value in provinces}
        places = places[
            places["province_id"].map(_normalize).isin(wanted_provinces)
            | places["province_name"].map(_normalize).isin(wanted_provinces)
        ]

    requested_place_ids = _request_values(request, "place_id", "place_ids")
    if requested_place_ids:
        requested = set(requested_place_ids)
        found = set(places["place_id"].astype(str))
        missing = sorted(requested - found)
        if missing:
            raise ValueError(
                "Requested place_ids are missing, outside the selected province/category, "
                f"or not crawl eligible: {missing}"
            )
        places = places[places["place_id"].astype(str).isin(requested)]

    core_only = request.get("core_only")
    if core_only is None:
        core_only = True if not requested_place_ids else False
    elif isinstance(core_only, str):
        core_only = core_only.lower() in {"true", "1", "yes"}
    else:
        core_only = bool(core_only)

    if core_only and not requested_place_ids:
        c_tourism = places["tourism"].fillna("") if "tourism" in places.columns else pd.Series("", index=places.index)
        c_natural = places["natural"].fillna("") if "natural" in places.columns else pd.Series("", index=places.index)
        c_historic = places["historic"].fillna("") if "historic" in places.columns else pd.Series("", index=places.index)
        c_leisure = places["leisure"].fillna("") if "leisure" in places.columns else pd.Series("", index=places.index)

        is_core = (
            c_tourism.isin(CORE_TOURISM_TAGS)
            | c_natural.isin(CORE_NATURAL_TAGS)
            | c_historic.isin(CORE_HISTORIC_TAGS)
            | c_leisure.isin(CORE_LEISURE_TAGS)
        )
        places = places[is_core]

    category = request.get("category")
    if category is not None and (not isinstance(category, str) or not category.strip()):
        raise ValueError("category must be a non-empty string when provided")
    if category:
        wanted_category = _normalize(category)
        category_terms = _load_category_terms()
        known_categories = _known_category_terms()
        direct_tag_fields = ("tourism", "natural", "historic", "leisure")
        direct_tag_exists = any(
            field in category_source.columns
            and category_source[field].map(_normalize).eq(wanted_category).any()
            for field in direct_tag_fields
        )
        if wanted_category not in known_categories and not direct_tag_exists:
            raise ValueError(
                f"Category {category!r} is not present in the taxonomy or place tags"
            )
        taxonomy_match = places["place_id"].map(category_terms).fillna("").map(
            lambda value: wanted_category
            in {_normalize(part) for part in re.split(r"[|;,]", value) if _normalize(part)}
        ) if category_terms else pd.Series(False, index=places.index)
        tag_match = pd.Series(False, index=places.index)
        for field in direct_tag_fields:
            if field in places.columns:
                tag_match |= places[field].map(_normalize).eq(wanted_category)
        places = places[taxonomy_match | tag_match]

    return places.drop_duplicates(subset=["place_id"], keep="first").reset_index(drop=True)


def _rank_top_places_from_gold(places: pd.DataFrame, top_n: int) -> pd.DataFrame:
    """Rank and slice top_n distinct, high-reputation places from Gold by Google review count."""
    if top_n <= 0 or places.empty:
        return places
    duckdb_path = Path(
        os.getenv(
            "DUCKDB_PATH",
            str(PROJECT_ROOT / "data" / "duckdb" / "tourism_lakehouse.duckdb"),
        )
    )
    if not duckdb_path.exists():
        return places.head(top_n).reset_index(drop=True)
    try:
        import duckdb

        con = duckdb.connect(str(duckdb_path), read_only=True)
        try:
            ranked = con.sql(
                """
                WITH eligible AS (
                    SELECT
                        CAST(place_id AS VARCHAR)                   AS place_id,
                        TRIM(COALESCE(name_vi, place_name))         AS display_name,
                        province_id,
                        COALESCE(latest_google_review_count, 0)     AS review_cnt,
                        COALESCE(latest_google_rating, 0)           AS rating_val,
                        COALESCE(total_youtube_views, 0)            AS yt_views
                    FROM main.gold_obt_place_360_profile
                    WHERE COALESCE(latest_google_review_count, 0) >= 50
                      AND LENGTH(TRIM(COALESCE(place_name, ''))) >= 4
                      AND REGEXP_MATCHES(COALESCE(place_name, ''), '[A-Za-zÀ-ỹ]')
                      AND NOT REGEXP_MATCHES(COALESCE(place_name, ''), '[\u4E00-\u9FFF]')
                      AND LOWER(COALESCE(place_name, '')) NOT LIKE '%viewpoint%'
                      AND LOWER(COALESCE(place_name, '')) NOT LIKE 'view of %'
                      AND LOWER(COALESCE(place_name, '')) NOT LIKE 'great %'
                ),
                dedup_by_google_entity AS (
                    SELECT *
                    FROM eligible
                    QUALIFY ROW_NUMBER() OVER (
                        PARTITION BY province_id, review_cnt, rating_val
                        ORDER BY yt_views DESC, LENGTH(display_name) ASC, place_id ASC
                    ) = 1
                ),
                dedup_by_name AS (
                    SELECT *
                    FROM dedup_by_google_entity
                    QUALIFY ROW_NUMBER() OVER (
                        PARTITION BY LOWER(display_name)
                        ORDER BY review_cnt DESC, yt_views DESC, place_id ASC
                    ) = 1
                )
                SELECT place_id
                FROM dedup_by_name
                ORDER BY review_cnt DESC, yt_views DESC, place_id ASC
                """
            ).df()
        finally:
            con.close()
        if ranked.empty:
            return places.head(top_n).reset_index(drop=True)
        ranked_ids = [pid for pid in ranked["place_id"].astype(str).tolist()]
        allowed = set(ranked_ids)
        filtered = places[places["place_id"].astype(str).isin(allowed)].copy()
        if filtered.empty:
            return places.head(top_n).reset_index(drop=True)
        rank_order = {pid: idx for idx, pid in enumerate(ranked_ids)}
        filtered["_gold_rank"] = filtered["place_id"].astype(str).map(rank_order).fillna(10**9)
        filtered = filtered.sort_values("_gold_rank", kind="stable").drop(columns=["_gold_rank"])
        return filtered.head(top_n).reset_index(drop=True)
    except Exception:
        return places.head(top_n).reset_index(drop=True)


def _read_history(
    path: Path,
    key_field: str,
    timestamp_field: str,
    status_field: str | None,
    item_ids: list[str] | None = None,
) -> dict[str, datetime]:
    if not path.exists():
        return {}
    data = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
    if key_field not in data or timestamp_field not in data:
        return {}
    if item_ids is not None:
        data = data[data[key_field].astype(str).isin(set(item_ids))]
        if data.empty:
            return {}
    if status_field and status_field in data:
        data = data[data[status_field].astype(str).str.upper().eq("SUCCESS")]
    timestamps = pd.to_datetime(data[timestamp_field], utc=True, errors="coerce")
    data = data.assign(_timestamp=timestamps).dropna(subset=["_timestamp"])
    if data.empty:
        return {}
    latest = data.groupby(key_field)["_timestamp"].max()
    return {str(key): value.to_pydatetime() for key, value in latest.items()}


def successful_item_ids(dataset: str, item_ids: list[str]) -> set[str]:
    """Return items whose latest persisted status is successful."""
    path, key_field, _, status_field = _OPERATION_HISTORY[dataset]
    latest_status: dict[str, str] = {}
    if status_field and path.exists():
        data = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
        if key_field in data and status_field in data:
            data = data[data[key_field].astype(str).isin(set(item_ids))]
            data = data.drop_duplicates(key_field, keep="last")
            latest_status = {
                str(row[key_field]): str(row[status_field])
                for _, row in data.iterrows()
            }

    checkpoint = CheckpointStore(_OPERATION_STATE[dataset])
    for item_id in item_ids:
        if item_id not in latest_status:
            event = checkpoint.latest_event(item_id)
            if event:
                latest_status[item_id] = str(event.get("status", ""))
    return {
        item_id for item_id, status in latest_status.items()
        if str(status).strip().upper() == "SUCCESS"

    }


def _latest_seen(dataset: str, item_ids: list[str]) -> dict[str, datetime]:
    checkpoint = CheckpointStore(_OPERATION_STATE[dataset])
    path, key_field, timestamp_field, status_field = _OPERATION_HISTORY[dataset]
    history = _read_history(path, key_field, timestamp_field, status_field, item_ids)

    # Reviews and comment outputs can provide recency evidence per item even
    # when the older checkpoint format did not record an updated timestamp.
    data_path = _OPERATION_DATA[dataset]
    data_timestamp = {
        "ratings": "crawled_at",
        "reviews": "crawled_at_utc",
        "videos": "crawled_at",
        "comments": "crawled_at_utc",
        "tiktok_videos": "crawled_at",
        "tiktok_comments": "crawled_at_utc",
    }[dataset]
    data_key = "video_id" if dataset in {"comments", "tiktok_comments"} else "place_id"
    if data_path != path and data_path.exists():
        data_history = _read_history(data_path, data_key, data_timestamp, None, item_ids)
        for key, value in data_history.items():
            if key not in history or value > history[key]:
                history[key] = value

    for item_id in item_ids:
        event = checkpoint.latest_event(item_id)
        if not event or str(event.get("status", "")).upper() not in {"SUCCESS", "EMPTY"}:
            continue
        updated = pd.to_datetime(event.get("updated_at_utc"), utc=True, errors="coerce")
        if not pd.isna(updated):
            value = updated.to_pydatetime()
            if item_id not in history or value > history[item_id]:
                history[item_id] = value
    return history


def _is_fresh(value: datetime | None, interval_days: int, now: datetime) -> bool:
    return bool(
        value
        and interval_days > 0
        and 0 <= (now - value).total_seconds() < interval_days * 86400
    )


def build_crawl_plan(
    request: dict[str, Any] | None = None,
    *,
    run_id: str,
    output_dir: Path = PLANS_ROOT,
) -> Path:
    """Build and persist a deterministic, auditable plan without running crawlers."""
    request = dict(request or {})
    datasets = _requested_datasets(request.get("datasets"))
    freshness = _freshness_settings(request, datasets)
    force_refresh = _parse_bool(
        request.get("force_refresh", request.get("refresh_success", False)),
        "force_refresh",
    )
    dry_run = _parse_bool(request.get("dry_run", False), "dry_run")
    raw_top_n = request.get("top_n", 0)
    top_n = int(raw_top_n) if raw_top_n not in (None, "") else 0
    if top_n < 0:
        raise ValueError("top_n must be a non-negative integer")
    places = _load_places(request)
    if top_n > 0 and not _request_values(request, "place_id", "place_ids"):
        places = _rank_top_places_from_gold(places, top_n)
    place_ids = places["place_id"].astype(str).tolist()
    now = datetime.now(timezone.utc)
    scheduled: list[str] = []
    decisions: dict[str, dict[str, object]] = {}
    video_operation_scheduled = False
    tiktok_video_operation_scheduled = False

    for dataset in datasets:
        if dataset in {"comments", "tiktok_comments"}:
            is_tiktok = dataset == "tiktok_comments"
            data_path = TIKTOK_VIDEOS_FILE if is_tiktok else YOUTUBE_VIDEOS_FILE
            missing_reason = (
                "tiktok_video_snapshot_missing" if is_tiktok else "youtube_video_snapshot_missing"
            )
            if not data_path.exists():
                candidates: list[str] = []
                existing_video_ids: list[str] = []
                reason = missing_reason
            else:
                videos = pd.read_csv(data_path, dtype=str, encoding="utf-8-sig").fillna("")
                if not {"video_id", "place_id"}.issubset(videos.columns):
                    raise ValueError(f"Videos file has an invalid schema: {data_path}")
                videos = videos[videos["place_id"].astype(str).isin(place_ids)]
                candidates = videos["video_id"].astype(str).drop_duplicates().tolist()
                existing_video_ids = list(candidates)
                reason = "no_videos_in_scope"
            if candidates:
                latest = _latest_seen(dataset, candidates)
                successful = successful_item_ids(dataset, candidates)
                item_ids = [
                    item_id for item_id in candidates
                    if force_refresh or (
                        item_id not in successful
                        and not _is_fresh(latest.get(item_id), freshness[dataset], now)
                    )
                ]
                reason = "stale_or_missing_items" if item_ids else (
                    "all_items_successful"
                    if candidates and set(candidates).issubset(successful)
                    else "all_items_fresh"
                )
            else:
                item_ids = []
            parent_scheduled = (
                tiktok_video_operation_scheduled if is_tiktok else video_operation_scheduled
            )
            include_new_videos = parent_scheduled and bool(place_ids)
            should_run = bool(item_ids or include_new_videos)
            operation = _OPERATIONS[dataset]
            decisions[dataset] = {
                "operation": operation,
                "should_run": should_run and not dry_run,
                "would_run": should_run,
                "reason": "dry_run" if dry_run and should_run else reason,
                "item_type": "video",
                "item_ids": item_ids,
                "existing_video_ids": existing_video_ids,
                "place_ids": place_ids if include_new_videos else [],
                "include_new_videos": include_new_videos,
                "freshness_days": freshness[dataset],
            }
        else:
            latest = _latest_seen(dataset, place_ids)
            item_ids = [
                place_id for place_id in place_ids
                if force_refresh
                or not _is_fresh(latest.get(place_id), freshness[dataset], now)
            ]
            should_run = bool(item_ids)
            operation = _OPERATIONS[dataset]

            # Xây dựng items_map để phân tầng hạn mức (Tiered Limits) theo Category:
            # - Tier 1 (attraction, museum, theme_park, historic...): cào sâu 100 reviews
            # - Tier 2 (viewpoint, peak, beach, cave...): cào vừa 30 reviews
            # - Tier 3 (các điểm nhỏ khác / utility / park): cào nhẹ 10 reviews
            items_map: dict[str, dict[str, Any]] = {}
            if dataset == "reviews" and should_run:
                place_categories = _load_category_terms()
                for pid in item_ids:
                    cat_terms = (place_categories.get(pid) or "").lower()
                    if any(term in cat_terms for term in ("attraction", "museum", "theme_park", "monument", "historic", "resort")):
                        limit = 100
                    elif any(term in cat_terms for term in ("viewpoint", "peak", "beach", "cave", "waterfall")):
                        limit = 30
                    else:
                        limit = 15
                    items_map[pid] = {"max_reviews": limit}

            decisions[dataset] = {
                "operation": operation,
                "should_run": should_run and not dry_run,
                "would_run": should_run,
                "reason": "dry_run" if dry_run and should_run else (
                    "stale_or_missing_items" if should_run else "all_items_fresh"
                ),
                "item_type": "place",
                "item_ids": item_ids,
                "place_ids": item_ids,
                "items_map": items_map,
                "freshness_days": freshness[dataset],
            }
            if dataset == "videos":
                video_operation_scheduled = should_run and not dry_run
            elif dataset == "tiktok_videos":
                tiktok_video_operation_scheduled = should_run and not dry_run

        if decisions[dataset]["should_run"]:
            scheduled.append(str(decisions[dataset]["operation"]))

    plan = {
        "plan_version": 1,
        "run_id": run_id,
        "created_at_utc": now.isoformat(),
        "reference_version": _reference_version(),
        "scope": {
            "province": request.get("provinces", request.get("province")),
            "category": request.get("category"),
            "place_count": len(place_ids),
            "place_ids": place_ids,
        },
        "requested_datasets": datasets,
        "force_refresh": force_refresh,
        "dry_run": dry_run,
        "freshness_days": freshness,
        "decisions": decisions,
        "scheduled_operations": scheduled,
        "would_run_operations": [
            decision["operation"]
            for decision in decisions.values()
            if decision["would_run"]
        ],
    }
    
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_id = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:16]
    target = output_dir / f"crawl-plan-{safe_id}.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return target


def load_crawl_plan(path: str | Path | None = None) -> dict[str, Any] | None:
    selected_path = path or os.getenv("TLCN_CRAWL_PLAN_PATH")
    if selected_path is None or not str(selected_path).strip():
        return None
    if str(selected_path).strip().lower() in {"none", "null"}:
        raise ValueError(
            "TLCN_CRAWL_PLAN_PATH contains the literal 'None'/'null'; "
            "verify that build_crawl_plan returned its plan path through XCom"
        )
    target = Path(selected_path)
    if not target.exists():
        raise FileNotFoundError(f"Crawl plan file does not exist: {target}")
    with target.open(encoding="utf-8") as source:
        plan = json.load(source)
    if plan.get("plan_version") not in {1, 2} or not isinstance(plan.get("decisions"), dict):
        raise ValueError(f"Unsupported or malformed crawl plan: {target}")
    return plan


def run_context(plan: dict[str, Any] | None, operation: str) -> dict[str, object]:
    if not plan:
        return {}
    full_scope = plan.get("scope", {})
    scope = {
        key: full_scope.get(key)
        for key in ("province", "category", "place_count")
    }
    return {
        "plan_id": plan.get("run_id", ""),
        "airflow_run_id": plan.get("run_id", ""),
        "dag_id": "tourism_social_ingestion",
        "operation": operation,
        "task_id": _AIRFLOW_TASKS.get(operation, operation),
        "scope": scope,
        "reference_version": plan.get("reference_version", ""),
    }
