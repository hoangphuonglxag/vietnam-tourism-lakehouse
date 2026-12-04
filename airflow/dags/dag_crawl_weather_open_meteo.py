from datetime import datetime, timedelta
import sys

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator


PROJECT_DIR = "/opt/airflow/project"
sys.path.insert(0, PROJECT_DIR)

from script.alerts.discord import dag_success, task_failure


with DAG(
    dag_id="dag_crawl_weather_open_meteo",
    description="Ingest Open-Meteo historical daily weather by 0.5-deg Spatial Grid into MinIO Bronze",
    start_date=datetime(2026, 1, 1),
    schedule="0 2 2 * *",
    catchup=False,
    max_active_runs=1,
    tags=["tourism", "weather", "open_meteo", "bronze"],
    on_failure_callback=task_failure,
    on_success_callback=dag_success,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "on_failure_callback": task_failure,
    },
    params={
        "start_date": Param(
            "2020-01-01",
            type="string",
            description="Ngày bắt đầu lấy dữ liệu lịch sử thời tiết (YYYY-MM-DD)",
        ),
        "force_refresh": Param(
            False,
            type="boolean",
            description="True: Tải lại toàn bộ các ô lưới tọa độ; False: Incremental chỉ tải ô lưới mới",
        ),
    },
) as dag:

    crawl_weather_grid = BashOperator(
        task_id="crawl_weather_open_meteo_grid",
        bash_command=f"""
        set -euo pipefail
        cd {PROJECT_DIR}
        export PYTHONPATH={PROJECT_DIR}:${{PYTHONPATH:-}}
        export WEATHER_START_DATE="{{{{ params.start_date }}}}"
        export WEATHER_FORCE_REFRESH="{{{{ params.force_refresh }}}}"
        python -m script.crawl_data.jobs_crawl_social.job_weather_open_meteo
        """,
    )
