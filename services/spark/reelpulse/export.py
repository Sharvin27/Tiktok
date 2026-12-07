"""Archive one day of events and predictions from ClickHouse to Parquet in the data lake.

ClickHouse keeps 3 days of raw events; the lake keeps them for good, partitioned by date, for
retraining and ad-hoc Spark analysis.

Run:  python -m reelpulse.export --date 2026-12-06
"""
from __future__ import annotations

import argparse
import datetime as dt

import pyarrow.parquet as pq

from . import config, sink

TABLES = {
    "events": "SELECT * FROM events WHERE toDate(ts) = {d:Date}",
    "view_predictions": "SELECT * FROM view_predictions WHERE toDate(ts) = {d:Date}",
    "view_outcomes": "SELECT * FROM view_outcomes WHERE toDate(end_ts) = {d:Date}",
}


def export_day(day: dt.date) -> dict[str, int]:
    ch = sink.client()
    counts = {}
    for table, sql in TABLES.items():
        out_dir = config.LAKE_DIR / f"live_{table}" / f"date={day.isoformat()}"
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / "part-0.parquet"
        rows, writer = 0, None
        with ch.query_arrow_stream(sql, parameters={"d": day}) as stream:
            for batch in stream:
                if writer is None:
                    writer = pq.ParquetWriter(target, batch.schema, compression="zstd")
                writer.write_batch(batch)
                rows += batch.num_rows
        if writer is not None:
            writer.close()
        counts[table] = rows
    return counts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=(dt.date.today() - dt.timedelta(days=1)).isoformat())
    args = ap.parse_args()
    day = dt.date.fromisoformat(args.date)
    counts = export_day(day)
    print(f"exported {day}: {counts}")


if __name__ == "__main__":
    main()
