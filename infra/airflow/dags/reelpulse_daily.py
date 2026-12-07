"""Nightly ML pipeline for ReelPulse.

check_lake -> export_live_events -> train_challenger -> report_live_model -> refresh_recommendations

train_challenger trains a new GBT on the latest features, logs it to MLflow, and promotes it
only if it beats both the live model and the logistic-regression baseline on the held-out
period. The streaming job notices the new current.json and hot-swaps the model.
"""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PY = "cd /opt/reelpulse && /opt/rp/bin/python -m"

with DAG(
    dag_id="reelpulse_daily_retrain",
    description="Archive yesterday's events, retrain the abandonment model, refresh recommendations",
    schedule="0 3 * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "reelpulse", "retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["reelpulse", "ml"],
) as dag:
    check_lake = BashOperator(
        task_id="check_lake",
        bash_command="test -f /data/lake/split.json && test -d /data/lake/views && echo 'lake ready'",
    )
    export_live_events = BashOperator(
        task_id="export_live_events",
        bash_command=f"{PY} reelpulse.export --date {{{{ ds }}}}",
        execution_timeout=timedelta(minutes=30),
    )
    train_challenger = BashOperator(
        task_id="train_challenger",
        bash_command=f"{PY} reelpulse.train --sample ${{TRAIN_SAMPLE:-0.15}} --iters 60",
        execution_timeout=timedelta(hours=1),
    )
    report_live_model = BashOperator(
        task_id="report_live_model",
        bash_command="cat /data/models/abandonment/current.json",
    )
    refresh_recommendations = BashOperator(
        task_id="refresh_recommendations",
        bash_command=f"{PY} reelpulse.recs",
        execution_timeout=timedelta(hours=1),
    )

    check_lake >> export_live_events >> train_challenger >> report_live_model >> refresh_recommendations
