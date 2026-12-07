#!/usr/bin/env bash
# One container runs the scheduler and the webserver (LocalExecutor, Postgres metadata DB).
set -euo pipefail

airflow db migrate
airflow users create \
  --username admin --password "${AIRFLOW_ADMIN_PASSWORD:-admin}" \
  --firstname ReelPulse --lastname Admin --role Admin --email admin@example.com >/dev/null 2>&1 || true

airflow scheduler &
exec airflow webserver --port 8080
