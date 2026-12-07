"""ClickHouse writes from Spark foreachBatch. One client per streaming query: clients are not
shared across threads, and each query's foreachBatch runs on its own thread."""
from __future__ import annotations

import time

import clickhouse_connect
import pandas as pd

from . import config


def client():
    return clickhouse_connect.get_client(
        host=config.CLICKHOUSE_HOST,
        port=config.CLICKHOUSE_PORT,
        username=config.CLICKHOUSE_USER,
        password=config.CLICKHOUSE_PASSWORD,
        database=config.CLICKHOUSE_DB,
        autogenerate_session_id=False,
        compress="lz4",
    )


def wait_for_clickhouse(timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    while True:
        try:
            client().command("SELECT 1")
            return
        except Exception as exc:  # noqa: BLE001 - retry anything until the deadline
            if time.time() > deadline:
                raise RuntimeError(f"ClickHouse not reachable: {exc}") from exc
            time.sleep(2)


def nullable_uint(series: pd.Series) -> pd.Series:
    """Spark nulls arrive as NaN floats; ClickHouse Nullable(UInt32) wants ints or None."""
    return series.astype("Int64").astype(object).where(series.notna(), None)


def epoch_ms_to_datetime(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, unit="ms")
