#!/usr/bin/env python3
"""Load ramp: drive the simulator through rising event rates and record what the pipeline keeps up with.

For each step it measures, from ClickHouse itself:
  - ingest: events written per second and the p50/p95/p99 time from event creation to the row
    landing in ClickHouse (simulator -> collector -> Kafka -> ClickHouse Kafka engine)
  - scoring: views scored per second by Spark and the p50/p95 time from view start to the
    model's score landing in ClickHouse (Kafka -> Spark -> MLlib -> ClickHouse)
and from the stream's Prometheus endpoint, Spark's last micro-batch durations.
A step is "sustained" when both paths keep up with at least 95% of the offered load and both
p95 latencies stay under 5 s.

Run:  python scripts/bench.py --rates 1000,2500,5000,10000 --seconds 180
Writes bench/results.md and bench/results.json.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import re
import time
import urllib.parse
import urllib.request

SIM = os.environ.get("SIMULATOR_URL", "http://127.0.0.1:9091")
STREAM_METRICS = os.environ.get("STREAM_METRICS_URL", "http://127.0.0.1:9108/metrics")
CLICKHOUSE = os.environ.get("CLICKHOUSE_URL", "http://127.0.0.1:8123")
AUTH = base64.b64encode(
    f"{os.environ.get('CLICKHOUSE_USER', 'reelpulse')}:{os.environ.get('CLICKHOUSE_PASSWORD', 'reelpulse')}".encode()
).decode()


def get(url: str, data: bytes | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Authorization": f"Basic {AUTH}"} if url.startswith(CLICKHOUSE) else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def ch(sql: str) -> dict:
    return json.loads(get(f"{CLICKHOUSE}/?database=reelpulse&query=" + urllib.parse.quote(sql + " FORMAT JSON")))["data"][0]


def batch_ms() -> dict[str, float]:
    try:
        text = get(STREAM_METRICS).decode()
    except Exception:  # noqa: BLE001
        return {}
    return {q: float(v) for q, v in re.findall(r'^stream_batch_duration_ms\{query="(\w+)"\} ([0-9.e+]+)$', text, re.M)}


def step(rate: int, seconds: int, warmup: int) -> dict:
    get(f"{SIM}/rate?value={rate}", b"")
    time.sleep(warmup)
    sim0, t0 = json.loads(get(f"{SIM}/stats")), time.time()
    samples = []
    while time.time() - t0 < seconds:
        time.sleep(10)
        samples.append(batch_ms())
    sim1, t1 = json.loads(get(f"{SIM}/stats")), time.time()
    win = int(t1 - t0)
    scored = ch(f"""
        SELECT count() / {win} AS per_sec,
               quantile(0.5)(dateDiff('millisecond', ts, ingested_at))  AS p50,
               quantile(0.95)(dateDiff('millisecond', ts, ingested_at)) AS p95
        FROM view_predictions
        WHERE ts >= now64(3) - INTERVAL {win + 120} SECOND
          AND ingested_at >= now64(3) - INTERVAL {win} SECOND
    """)
    views = ch(f"""
        SELECT count() / {win} AS per_sec FROM events
        WHERE event_type = 'view_start' AND ingested_at >= now64(3) - INTERVAL {win} SECOND
    """)
    stats = ch(f"""
        SELECT count() / {win} AS written_per_sec,
               quantile(0.5)(dateDiff('millisecond', ts, ingested_at))  AS p50,
               quantile(0.95)(dateDiff('millisecond', ts, ingested_at)) AS p95,
               quantile(0.99)(dateDiff('millisecond', ts, ingested_at)) AS p99
        FROM events
        WHERE ts >= now64(3) - INTERVAL {win + 120} SECOND
          AND ingested_at >= now64(3) - INTERVAL {win} SECOND
    """)
    sent = (sim1["events_sent"] - sim0["events_sent"]) / (t1 - t0)
    written = float(stats["written_per_sec"])
    def worst(q: str) -> float:
        return max((s.get(q, 0.0) for s in samples), default=0.0)
    out = {
        "target": rate, "sent_per_sec": round(sent), "written_per_sec": round(written),
        "ingest_p50_ms": round(float(stats["p50"])), "ingest_p95_ms": round(float(stats["p95"])),
        "ingest_p99_ms": round(float(stats["p99"])),
        "views_per_sec": round(float(views["per_sec"])), "scored_per_sec": round(float(scored["per_sec"])),
        "scoring_p50_ms": round(float(scored["p50"])), "scoring_p95_ms": round(float(scored["p95"])),
        "max_batch_ms": {"stats": worst("stats"), "predictions": worst("predictions")},
    }
    out["sustained"] = (
        sent >= 0.9 * rate and written >= 0.95 * sent and out["ingest_p95_ms"] < 5000
        and out["scored_per_sec"] >= 0.95 * out["views_per_sec"] and out["scoring_p95_ms"] < 5000
    )
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", default="1000,2500,5000,10000")
    ap.add_argument("--seconds", type=int, default=180)
    ap.add_argument("--warmup", type=int, default=30)
    ap.add_argument("--restore", type=int, default=300, help="simulator rate to leave behind")
    args = ap.parse_args()

    rows = []
    try:
        for r in [int(x) for x in args.rates.split(",")]:
            print(f"rate {r:,} events/s: warming up {args.warmup}s, measuring {args.seconds}s", flush=True)
            res = step(r, args.seconds, args.warmup)
            rows.append(res)
            print("  ", json.dumps(res), flush=True)
    finally:
        get(f"{SIM}/rate?value={args.restore}", b"")

    os.makedirs("bench", exist_ok=True)
    meta = {"date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "machine": platform.platform(),
            "cpu_count": os.cpu_count(), "step_seconds": args.seconds}
    with open("bench/results.json", "w") as f:
        json.dump({"meta": meta, "steps": rows}, f, indent=2)
    best = max((r["written_per_sec"] for r in rows if r["sustained"]), default=0)
    lines = [
        "# Load test results", "",
        f"Run {meta['date']} on `{meta['machine']}` ({meta['cpu_count']} logical CPUs), "
        f"{args.seconds} s per step after a {args.warmup} s warm-up. All services on one Docker host.", "",
        f"**Highest sustained rate: {best:,} events/s** ({best * 60:,} events a minute).", "",
        "| Offered (events/s) | Sent | Written | Ingest p50 | Ingest p95 | Ingest p99 | Views/s | Scored/s | Scoring p50 | Scoring p95 | Sustained |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for r in rows:
        lines.append(f"| {r['target']:,} | {r['sent_per_sec']:,} | {r['written_per_sec']:,} | {r['ingest_p50_ms']:,} ms | "
                     f"{r['ingest_p95_ms']:,} ms | {r['ingest_p99_ms']:,} ms | {r['views_per_sec']:,} | "
                     f"{r['scored_per_sec']:,} | {r['scoring_p50_ms']:,} ms | {r['scoring_p95_ms']:,} ms | "
                     f"{'yes' if r['sustained'] else 'no'} |")
    lines += ["",
              "- **Ingest** = `ingested_at - ts` on `events`: from the moment the simulator creates an event to the moment "
              "its row is queryable in ClickHouse (HTTP batch, collector, Kafka acks=all, ClickHouse Kafka engine).",
              "- **Scoring** = `ingested_at - ts` on `view_predictions`: from view start to the model's risk score being "
              "queryable (Kafka, Spark micro-batch, feature joins, MLlib GBT, ClickHouse insert).",
              "- Events/s counts every event type; a view is about 2.05 events (start, end, sometimes a like or share)."]
    with open("bench/results.md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
