from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
import requests

from ..config import (
    OPEN_METEO_ARCHIVE_URL,
    WEATHER_GRID_STEP_DEG,
    WEATHER_START_DATE,
)


NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
DAILY_VARIABLES = [
    "temperature_2m_mean",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "rain_sum",
    "precipitation_hours",
    "wind_speed_10m_max",
    "weather_code",
]


class OpenMeteoHourlyLimitError(RuntimeError):
    """Raised when Open-Meteo hits hourly/daily quota so caller can switch to NASA POWER fallback."""


def snap_to_grid(latitude: float, longitude: float, step: float = WEATHER_GRID_STEP_DEG) -> tuple[float, float, str]:
    """Snap coordinates to a regular spatial grid cell (default 0.5 deg ~ 55km)."""
    factor = round(1.0 / step)
    grid_lat = round(float(latitude) * factor) / factor
    grid_lon = round(float(longitude) * factor) / factor
    grid_id = f"{grid_lat:.2f}_{grid_lon:.2f}"
    return grid_lat, grid_lon, grid_id


def extract_unique_grids(
    places: pd.DataFrame,
    step: float = WEATHER_GRID_STEP_DEG,
) -> list[dict[str, Any]]:
    """Aggregate places into unique spatial grid cells covering all valid coordinates."""
    grids: dict[str, dict[str, Any]] = {}
    for _, row in places.iterrows():
        try:
            lat = float(row.get("latitude", ""))
            lon = float(row.get("longitude", ""))
        except (TypeError, ValueError):
            continue
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            continue
        grid_lat, grid_lon, grid_id = snap_to_grid(lat, lon, step=step)
        if grid_id not in grids:
            grids[grid_id] = {
                "weather_grid_id": grid_id,
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
                "sample_province_id": str(row.get("province_id", "")),
                "sample_province_name": str(row.get("province_name", "")),
                "place_count": 1,
            }
        else:
            grids[grid_id]["place_count"] += 1
    return sorted(grids.values(), key=lambda g: g["weather_grid_id"])


def default_weather_end_date() -> str:
    """Open-Meteo archive lags ~2-5 days behind real time."""
    return (datetime.now(timezone.utc).date() - timedelta(days=5)).isoformat()


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def fetch_open_meteo_grid_batch(
    grids: list[dict[str, Any]],
    *,
    start_date: str = WEATHER_START_DATE,
    end_date: str | None = None,
    timeout: int = 90,
    max_retries: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch daily historical weather for a batch of spatial grid cells from Open-Meteo."""
    if not grids:
        return {}

    resolved_end_date = end_date or default_weather_end_date()
    params = {
        "latitude": ",".join(f"{g['grid_lat']:.2f}" for g in grids),
        "longitude": ",".join(f"{g['grid_lon']:.2f}" for g in grids),
        "start_date": start_date,
        "end_date": resolved_end_date,
        "daily": ",".join(DAILY_VARIABLES),
        "timezone": "Asia/Bangkok",
    }

    last_error: Exception | None = None
    payload: Any = None
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.get(OPEN_METEO_ARCHIVE_URL, params=params, timeout=timeout)
            if response.status_code == 429:
                body = response.text[:250]
                if "hourly" in body.lower() or "daily" in body.lower():
                    raise OpenMeteoHourlyLimitError(f"Open-Meteo HTTP 429: {body}")
                wait_s = 65 if "minutely" in body.lower() else min(60, 15 * attempt)
                print(
                    f"  [Open-Meteo 429] Attempt {attempt}/{max_retries}: waiting {wait_s}s...",
                    flush=True,
                )
                time.sleep(wait_s)
                last_error = RuntimeError(f"Open-Meteo HTTP 429: {body}")
                continue
            if response.status_code >= 500:
                wait_s = min(60, 5 * (2 ** (attempt - 1)))
                time.sleep(wait_s)
                last_error = RuntimeError(f"Open-Meteo HTTP {response.status_code}: {response.text[:200]}")
                continue
            response.raise_for_status()
            payload = response.json()
            break
        except OpenMeteoHourlyLimitError:
            raise
        except Exception as err:
            last_error = err
            if attempt < max_retries:
                time.sleep(min(30, 3 * attempt))

    if payload is None:
        raise RuntimeError(f"Open-Meteo batch failed after {max_retries} attempts: {last_error}")

    items = payload if isinstance(payload, list) else [payload]
    if len(items) != len(grids):
        raise RuntimeError(
            f"Open-Meteo returned {len(items)} locations for {len(grids)} requested grids"
        )

    crawled_at_utc = datetime.now(timezone.utc).isoformat()
    grouped: dict[str, list[dict[str, Any]]] = {}

    for grid, loc_data in zip(grids, items):
        grid_id = str(grid["weather_grid_id"])
        daily = loc_data.get("daily") or {}
        dates = daily.get("time") or []
        elevation_m = _safe_float(loc_data.get("elevation"))

        t_mean = daily.get("temperature_2m_mean") or []
        t_max = daily.get("temperature_2m_max") or []
        t_min = daily.get("temperature_2m_min") or []
        precip = daily.get("precipitation_sum") or []
        rain = daily.get("rain_sum") or []
        p_hours = daily.get("precipitation_hours") or []
        wind_max = daily.get("wind_speed_10m_max") or []
        w_code = daily.get("weather_code") or []

        rows: list[dict[str, Any]] = []
        for idx, weather_date in enumerate(dates):
            mean_val = _safe_float(t_mean[idx]) if idx < len(t_mean) else None
            precip_val = _safe_float(precip[idx]) if idx < len(precip) else None
            # Skip trailing archive days where ERA5 reanalysis is not yet published
            if mean_val is None and precip_val is None:
                continue
            rows.append(
                {
                    "weather_grid_id": grid_id,
                    "grid_lat": grid["grid_lat"],
                    "grid_lon": grid["grid_lon"],
                    "elevation_m": elevation_m,
                    "weather_date": str(weather_date),
                    "temp_mean_c": mean_val,
                    "temp_max_c": _safe_float(t_max[idx]) if idx < len(t_max) else None,
                    "temp_min_c": _safe_float(t_min[idx]) if idx < len(t_min) else None,
                    "precipitation_mm": max(0.0, precip_val) if precip_val is not None else None,
                    "rain_mm": (
                        max(0.0, _safe_float(rain[idx]))
                        if idx < len(rain) and _safe_float(rain[idx]) is not None
                        else None
                    ),
                    "precipitation_hours": (
                        max(0.0, _safe_float(p_hours[idx]))
                        if idx < len(p_hours) and _safe_float(p_hours[idx]) is not None
                        else None
                    ),
                    "wind_speed_max_kmh": (
                        max(0.0, _safe_float(wind_max[idx]))
                        if idx < len(wind_max) and _safe_float(wind_max[idx]) is not None
                        else None
                    ),
                    "weather_code": _safe_int(w_code[idx]) if idx < len(w_code) else None,
                    "weather_provider": "open_meteo",
                    "crawled_at_utc": crawled_at_utc,
                }
            )
        grouped[grid_id] = rows

    return grouped


def _nasa_clean(value: Any) -> float | None:
    val = _safe_float(value)
    if val is None or val <= -900.0:
        return None
    return val


def _fetch_nasa_power_single_grid(
    grid: dict[str, Any],
    start_date: str,
    end_date: str,
    timeout: int = 60,
    max_retries: int = 3,
) -> tuple[str, list[dict[str, Any]]]:
    grid_id = str(grid["weather_grid_id"])
    params = {
        "parameters": "T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,WS10M_MAX",
        "community": "RE",
        "longitude": f"{grid['grid_lon']:.2f}",
        "latitude": f"{grid['grid_lat']:.2f}",
        "start": start_date.replace("-", ""),
        "end": end_date.replace("-", ""),
        "format": "JSON",
    }
    payload: dict[str, Any] | None = None
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(NASA_POWER_DAILY_URL, params=params, timeout=timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(min(30, 3 * attempt))
                last_err = RuntimeError(f"NASA POWER HTTP {resp.status_code}")
                continue
            resp.raise_for_status()
            payload = resp.json()
            break
        except Exception as err:
            last_err = err
            if attempt < max_retries:
                time.sleep(min(20, 2 * attempt))

    if payload is None:
        raise RuntimeError(f"NASA POWER failed for grid {grid_id}: {last_err}")

    coords = (payload.get("geometry") or {}).get("coordinates") or []
    elevation_m = _safe_float(coords[2]) if len(coords) >= 3 else None
    params_data = (payload.get("properties") or {}).get("parameter") or {}
    t_mean = params_data.get("T2M") or {}
    t_max = params_data.get("T2M_MAX") or {}
    t_min = params_data.get("T2M_MIN") or {}
    precip = params_data.get("PRECTOTCORR") or {}
    wind_ms = params_data.get("WS10M_MAX") or {}

    crawled_at_utc = datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = []
    for yyyymmdd in sorted(t_mean.keys()):
        if len(yyyymmdd) != 8:
            continue
        mean_val = _nasa_clean(t_mean.get(yyyymmdd))
        precip_val = _nasa_clean(precip.get(yyyymmdd))
        if mean_val is None and precip_val is None:
            continue
        wind_val = _nasa_clean(wind_ms.get(yyyymmdd))
        wind_kmh = round(max(0.0, wind_val) * 3.6, 2) if wind_val is not None else None
        p_clean = max(0.0, precip_val) if precip_val is not None else None
        date_iso = f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
        rows.append(
            {
                "weather_grid_id": grid_id,
                "grid_lat": grid["grid_lat"],
                "grid_lon": grid["grid_lon"],
                "elevation_m": elevation_m,
                "weather_date": date_iso,
                "temp_mean_c": mean_val,
                "temp_max_c": _nasa_clean(t_max.get(yyyymmdd)),
                "temp_min_c": _nasa_clean(t_min.get(yyyymmdd)),
                "precipitation_mm": p_clean,
                "rain_mm": p_clean,
                "precipitation_hours": None,
                "wind_speed_max_kmh": wind_kmh,
                "weather_code": None,
                "weather_provider": "nasa_power",
                "crawled_at_utc": crawled_at_utc,
            }
        )
    return grid_id, rows


def fetch_nasa_power_grid_batch(
    grids: list[dict[str, Any]],
    *,
    start_date: str = WEATHER_START_DATE,
    end_date: str | None = None,
    max_workers: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Fallback batch loader using NASA POWER MERRA-2 Daily API (free, no key, no strict hourly cap)."""
    resolved_end_date = end_date or default_weather_end_date()
    grouped: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = [
            pool.submit(_fetch_nasa_power_single_grid, grid, start_date, resolved_end_date)
            for grid in grids
        ]
        for fut in as_completed(futures):
            gid, rows = fut.result()
            grouped[gid] = rows
    return grouped
