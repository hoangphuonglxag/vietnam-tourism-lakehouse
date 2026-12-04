from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _path_from_env(name: str, default: Path) -> Path:
    value = os.getenv(name, "").strip()
    path = Path(value).expanduser() if value else default
    return path if path.is_absolute() else PROJECT_ROOT / path


DATA_ROOT = _path_from_env("TLCN_DATA_ROOT", PROJECT_ROOT / "data")
BRONZE_ROOT = _path_from_env("TLCN_BRONZE_ROOT", DATA_ROOT / "bronze")
HISTORICAL_ROOT = _path_from_env("TLCN_HISTORICAL_ROOT", DATA_ROOT / "historical")
REFERENCE_ROOT = _path_from_env("TLCN_REFERENCE_ROOT", DATA_ROOT / "reference")

# Canonical inputs and legacy CSV outputs. Jobs own these paths so crawlers
# can be replaced without changing Airflow DAG configuration.
PLACES_FILE = REFERENCE_ROOT / "places.csv"
PLACES_CATEGORIES_FILE = REFERENCE_ROOT / "place_categories.csv"
PLACE_TAXONOMY_FILE = REFERENCE_ROOT / "taxonomy.csv"
GOOGLE_MAPS_RATINGS_FILE = HISTORICAL_ROOT / "google_maps_ratings.csv"
GOOGLE_MAPS_REVIEWS_FILE = HISTORICAL_ROOT / "google_maps_reviews.csv"
GOOGLE_MAPS_ERRORS_FILE = HISTORICAL_ROOT / "google_maps_errors.csv"
METRICS_ROOT = BRONZE_ROOT / "_metrics"
RUNS_ROOT = BRONZE_ROOT / "_runs"
PLANS_ROOT = BRONZE_ROOT / "_plans"
YOUTUBE_VIDEOS_FILE = HISTORICAL_ROOT / "youtube_videos.csv"
YOUTUBE_COMMENTS_FILE = HISTORICAL_ROOT / "youtube_comments.csv"
YOUTUBE_CRAWL_LOG_FILE = HISTORICAL_ROOT / "youtube_crawl_log.csv"
YOUTUBE_SEARCH_CANDIDATES_FILE = HISTORICAL_ROOT / "youtube_search_candidates.csv"
YOUTUBE_COMMENTS_CRAWL_LOG_FILE = HISTORICAL_ROOT / "youtube_comments_crawl_log.csv"
TIKTOK_VIDEOS_FILE = HISTORICAL_ROOT / "tiktok_videos.csv"
TIKTOK_COMMENTS_FILE = HISTORICAL_ROOT / "tiktok_comments.csv"
TIKTOK_CRAWL_LOG_FILE = HISTORICAL_ROOT / "tiktok_crawl_log.csv"
TIKTOK_SEARCH_CANDIDATES_FILE = HISTORICAL_ROOT / "tiktok_search_candidates.csv"
TIKTOK_COMMENTS_CRAWL_LOG_FILE = HISTORICAL_ROOT / "tiktok_comments_crawl_log.csv"
WEATHER_GRID_DAILY_FILE = HISTORICAL_ROOT / "weather_grid_daily.csv"
WEATHER_CRAWL_LOG_FILE = HISTORICAL_ROOT / "weather_crawl_log.csv"

def ensure_data_directories() -> None:
    """Create configured data roots at the job boundary."""
    for path in (
        DATA_ROOT,
        BRONZE_ROOT,
        HISTORICAL_ROOT,
        REFERENCE_ROOT,
        METRICS_ROOT,
        RUNS_ROOT,
        PLANS_ROOT,
    ):
        path.mkdir(parents=True, exist_ok=True)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


def env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


OVERPASS_URL = os.getenv(
    "OVERPASS_URL",
    "https://overpass-api.de/api/interpreter",
).strip()
PROVINCES_SOURCE_URL = os.getenv(
    "PROVINCES_SOURCE_URL",
    "https://api.github.com/repos/thanglequoc/vietnamese-provinces-database/contents/json/geojson",
).strip()
PROVINCES_RAW_BASE_URL = os.getenv(
    "PROVINCES_RAW_BASE_URL",
    "https://raw.githubusercontent.com/thanglequoc/vietnamese-provinces-database/master/json/geojson",
).strip()
USER_AGENT = os.getenv("TLCN_USER_AGENT", "TLCN-Tourism-Research/1.0").strip()
REQUEST_TIMEOUT_SECONDS = env_int("REQUEST_TIMEOUT_SECONDS", 180)
OVERPASS_TIMEOUT_SECONDS = env_int("OVERPASS_TIMEOUT_SECONDS", 120)
PROVINCE_REQUEST_TIMEOUT_SECONDS = env_int(
    "PROVINCE_REQUEST_TIMEOUT_SECONDS",
    30,
)
MAX_WORKERS = env_int("CRAWL_MAX_WORKERS", 8)
MAX_RETRIES = env_int("CRAWL_MAX_RETRIES", 3)
RETRY_BACKOFF_SECONDS = env_float("CRAWL_RETRY_BACKOFF_SECONDS", 2.0)
REQUEST_JITTER_MIN_SECONDS = env_float("REQUEST_JITTER_MIN_SECONDS", 0.3)
REQUEST_JITTER_MAX_SECONDS = env_float("REQUEST_JITTER_MAX_SECONDS", 1.2)
MAX_REVIEWS_PER_PLACE = env_int("MAX_REVIEWS_PER_PLACE", 100)
MAX_VIDEOS_PER_PLACE = env_int("MAX_VIDEOS_PER_PLACE", 10)
MAX_COMMENTS_PER_VIDEO = env_int("MAX_COMMENTS_PER_VIDEO", 50)
MAX_TIKTOK_VIDEOS_PER_PLACE = env_int("MAX_TIKTOK_VIDEOS_PER_PLACE", 5)
MAX_TIKTOK_COMMENTS_PER_VIDEO = env_int("MAX_TIKTOK_COMMENTS_PER_VIDEO", 20)
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "").strip()
APIFY_API_BASE_URL = os.getenv("APIFY_API_BASE_URL", "https://api.apify.com/v2").strip().rstrip("/")
APIFY_TIKTOK_VIDEO_ACTOR = os.getenv("APIFY_TIKTOK_VIDEO_ACTOR", "clockworks~tiktok-scraper").strip()
APIFY_TIKTOK_COMMENT_ACTOR = os.getenv("APIFY_TIKTOK_COMMENT_ACTOR", "clockworks~tiktok-comments-scraper").strip()
APIFY_TIMEOUT_SECONDS = env_int("APIFY_TIMEOUT_SECONDS", 300)
OPEN_METEO_ARCHIVE_URL = os.getenv("OPEN_METEO_ARCHIVE_URL", "https://archive-api.open-meteo.com/v1/archive").strip()
WEATHER_GRID_STEP_DEG = env_float("WEATHER_GRID_STEP_DEG", 0.5)
WEATHER_START_DATE = os.getenv("WEATHER_START_DATE", "2020-01-01").strip()
WEATHER_BATCH_SIZE = env_int("WEATHER_BATCH_SIZE", 8)
DEFAULT_FRESHNESS_DAYS = {
    "ratings": env_int("TLCN_FRESHNESS_RATINGS_DAYS", 30),
    "reviews": env_int("TLCN_FRESHNESS_REVIEWS_DAYS", 30),
    "videos": env_int("TLCN_FRESHNESS_VIDEOS_DAYS", 30),
    "comments": env_int("TLCN_FRESHNESS_COMMENTS_DAYS", 30),
    "tiktok_videos": env_int("TLCN_FRESHNESS_TIKTOK_VIDEOS_DAYS", 30),
    "tiktok_comments": env_int("TLCN_FRESHNESS_TIKTOK_COMMENTS_DAYS", 30),
}
TEST_MODE = env_bool("TLCN_TEST_MODE", False)
TEST_PROVINCE = os.getenv("TEST_PROVINCE", "Đà Nẵng").strip()
BOUNDARY_REVIEW_DISTANCE_M = env_float("BOUNDARY_REVIEW_DISTANCE_M", 1000.0)






#status
SUCCESS = "SUCCESS"
FAILED_SEARCH = "FAILED_SEARCH"
FAILED_RATE_LIMIT = "FAILED_RATE_LIMIT"
FAILED_DATA = "FAILED_DATA"
FAILED_UNKNOWN = "FAILED_UNKNOWN"




TOURISM_RULE_VERSION = "tourism-eligibility-v1"

DIRECT_TOURISM = {
    "aquarium",
    "hotel",
    "museum",
    "resort",
    "theme_park",
    "viewpoint",
    "zoo",
}

DIRECT_NATURAL = {
    "beach",
    "cave_entrance",
    "waterfall",
}

DIRECT_HISTORIC = {
    "archaeological_site",
    "castle",
    "fort",
    "monument",
    "ruins",
}

CONDITIONAL_TAGS = {
    ("tourism", "attraction"),
    ("tourism", "artwork"),
    ("tourism", "gallery"),
    ("tourism", "arts_centre"),
    ("natural", "cape"),
    ("natural", "peak"),
    ("historic", "building"),
    ("historic", "memorial"),
    ("leisure", "garden"),
    ("leisure", "park"),
}

SUPPORTING_EVIDENCE_FIELDS = (
    "wikidata",
    "wikipedia",
    "website",
    "image",
)

BUSINESS_EXCLUSION_FIELDS = (
    "shop",
    "craft",
    "office",
)

EXCLUDED_AMENITIES = {
    "convenience",
    "copyshop",
}

DIRECT_LEISURE = {
    "water_park",
}

TOURISM_REQUIRED_VALIDATION_STATUS = "valid"

def is_success_status(value: object) -> bool:
    return str(value or "").upper().startswith("SUCCESS")


def classify_error(error: Exception) -> str:
    message = str(error).lower()
    error_name = type(error).__name__.lower()
    if any(token in message or token in error_name for token in ("429", "rate", "too many requests")):
        return FAILED_RATE_LIMIT
    if any(token in message or token in error_name for token in ("csv", "column", "keyerror", "valueerror")):
        return FAILED_DATA
    if any(token in message or token in error_name for token in ("connection", "timeout", "network", "http")):
        return FAILED_SEARCH
    return FAILED_UNKNOWN


