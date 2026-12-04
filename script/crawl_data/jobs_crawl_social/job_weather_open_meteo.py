from __future__ import annotations

import os
import signal
import time

import pandas as pd

from ..config import (
    PLACES_FILE,
    WEATHER_BATCH_SIZE,
    WEATHER_CRAWL_LOG_FILE,
    WEATHER_GRID_STEP_DEG,
    WEATHER_START_DATE,
    ensure_data_directories,
    env_bool,
    env_float,
    env_int,
)
from ..crawl_social.crawl_weather_open_meteo import (
    OpenMeteoHourlyLimitError,
    default_weather_end_date,
    extract_unique_grids,
    fetch_nasa_power_grid_batch,
    fetch_open_meteo_grid_batch,
)
from ..metrics.ingestion import RunMetrics
from ..utils.ingestion_storage import BronzeWriter, CheckpointStore, new_run_id


LOG_COLUMNS = [
    "weather_grid_id", "grid_lat", "grid_lon", "sample_province_id",
    "sample_province_name", "place_count", "start_date", "end_date",
    "status", "day_count", "error_message", "crawled_at_utc",
]


def _append_log(rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    WEATHER_CRAWL_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=LOG_COLUMNS).to_csv(
        WEATHER_CRAWL_LOG_FILE,
        mode="a",
        header=not WEATHER_CRAWL_LOG_FILE.exists(),
        index=False,
        encoding="utf-8-sig",
    )


def run() -> None:
    ensure_data_directories()
    run_id = new_run_id("weather")
    metrics = RunMetrics("weather_open_meteo", run_id)
    checkpoint = CheckpointStore("weather/crawl_log", run_id=run_id)

    start_date = os.getenv("WEATHER_START_DATE", WEATHER_START_DATE).strip()
    end_date = os.getenv("WEATHER_END_DATE", "").strip() or default_weather_end_date()
    step = env_float("WEATHER_GRID_STEP_DEG", WEATHER_GRID_STEP_DEG)
    batch_size = max(1, env_int("WEATHER_BATCH_SIZE", WEATHER_BATCH_SIZE))
    delay_seconds = env_float("WEATHER_DELAY_SECONDS", 5.0)
    force_refresh = env_bool("WEATHER_FORCE_REFRESH", False)

    places = pd.read_csv(PLACES_FILE, dtype=str, encoding="utf-8-sig").fillna("")
    if "validation_status" in places.columns:
        places = places[places["validation_status"].str.lower() == "valid"]

    all_grids = extract_unique_grids(places, step=step)
    if force_refresh:
        target_grids = all_grids
    else:
        target_grids = [
            g for g in all_grids if not checkpoint.is_success(str(g["weather_grid_id"]))
        ]

    limit = env_int("WEATHER_MAX_GRIDS", 0)
    if limit > 0:
        target_grids = target_grids[:limit]

    if not target_grids:
        print(f"[INFO] All {len(all_grids)} spatial weather grids are already ingested.")
        metrics.finish("skipped")
        return

    print(
        f"[INFO] Open-Meteo Spatial Grid ingestion: {len(target_grids)}/{len(all_grids)} grids "
        f"(step={step} deg, range={start_date}..{end_date}, batch_size={batch_size})",
        flush=True,
    )

    bronze_weather = BronzeWriter(
        "weather/grid_daily", "open_meteo", run_id=run_id, crawler_version="open-meteo-grid-1"
    )
    bronze_log = BronzeWriter(
        "weather/crawl_log", "open_meteo", run_id=run_id, crawler_version="open-meteo-grid-1"
    )

    def stop_handler(signum: int, frame: object) -> None:
        metrics.finish("stopped")
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, stop_handler)

    total_batches = (len(target_grids) + batch_size - 1) // batch_size
    use_nasa_fallback = env_bool("WEATHER_USE_NASA_POWER", False)
    for batch_idx, start in enumerate(range(0, len(target_grids), batch_size), start=1):
        batch = target_grids[start : start + batch_size]
        now_iso = pd.Timestamp.utcnow().isoformat()
        try:
            if not use_nasa_fallback:
                try:
                    grouped = fetch_open_meteo_grid_batch(
                        batch, start_date=start_date, end_date=end_date
                    )
                except OpenMeteoHourlyLimitError as limit_err:
                    print(
                        f"  [CIRCUIT-BREAKER] {limit_err} -> switching seamlessly to NASA POWER fallback!",
                        flush=True,
                    )
                    use_nasa_fallback = True
                    grouped = fetch_nasa_power_grid_batch(
                        batch, start_date=start_date, end_date=end_date
                    )
            else:
                grouped = fetch_nasa_power_grid_batch(
                    batch, start_date=start_date, end_date=end_date
                )
            batch_weather_rows: list[dict[str, object]] = []
            batch_log_rows: list[dict[str, object]] = []
            for grid in batch:
                gid = str(grid["weather_grid_id"])
                rows = grouped.get(gid, [])
                batch_weather_rows.extend(rows)
                batch_log_rows.append(
                    {
                        **grid,
                        "start_date": start_date,
                        "end_date": end_date,
                        "status": "SUCCESS",
                        "day_count": len(rows),
                        "error_message": "",
                        "crawled_at_utc": now_iso,
                    }
                )

            # Flush to MinIO Bronze FIRST, then record checkpoint & CSV log for durability
            bronze_weather.write(batch_weather_rows)
            bronze_log.write(batch_log_rows)
            _append_log(batch_log_rows)
            for grid in batch:
                checkpoint.mark(str(grid["weather_grid_id"]), "SUCCESS")
                metrics.mark("success")

            print(
                f"[BATCH {batch_idx}/{total_batches}] {len(batch)} grids OK -> +{len(batch_weather_rows):,} daily rows flushed to Bronze",
                flush=True,
            )
        except Exception as err:
            failed_logs: list[dict[str, object]] = []
            for grid in batch:
                gid = str(grid["weather_grid_id"])
                failed_logs.append(
                    {
                        **grid,
                        "start_date": start_date,
                        "end_date": end_date,
                        "status": type(err).__name__,
                        "day_count": 0,
                        "error_message": str(err),
                        "crawled_at_utc": now_iso,
                    }
                )
                checkpoint.mark(gid, "FAILED", error_message=str(err))
                metrics.mark("failed")
            _append_log(failed_logs)
            bronze_log.write(failed_logs)
            print(f"[BATCH {batch_idx}/{total_batches}] FAILED: {err}", flush=True)

        metrics.write()
        if delay_seconds > 0 and batch_idx < total_batches:
            time.sleep(delay_seconds)

    report = metrics.finish()
    failed_count = int(report.get("failed", 0))
    success_count = int(report.get("success", 0))
    if failed_count > 0 and success_count == 0:
        raise RuntimeError(f"Weather ingestion failed completely: {failed_count} failed grids")
    elif failed_count > 0:
        print(f"[WARNING] Weather ingestion finished with {failed_count} failed / {success_count} succeeded grids")


if __name__ == "__main__":
    run()
