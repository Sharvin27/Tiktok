#!/usr/bin/env python3
"""End-to-end smoke test: send known events through the collector and check every layer.

  1. 5,000 views (10,000 events) plus 20 invalid events go to the collector.
  2. ClickHouse must hold exactly the 10,000 valid events, with no duplicates.
  3. Spark's per-minute rollups must add up to the same views, ends and early exits.
  4. Each view must have a model score joined with its real outcome (when a model is live).
  5. The API must serve the test videos.

Uses only the standard library. Video ids 900000 and up are reserved for this test.
Run:  python scripts/e2e.py [--views 5000] [--require-predictions]
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

COLLECTOR = os.environ.get("COLLECTOR_URL", "http://127.0.0.1:8088")
CLICKHOUSE = os.environ.get("CLICKHOUSE_URL", "http://127.0.0.1:8123")
API = os.environ.get("API_URL", "http://127.0.0.1:8000")
CH_USER = os.environ.get("CLICKHOUSE_USER", "reelpulse")
CH_PASS = os.environ.get("CLICKHOUSE_PASSWORD", "reelpulse")
API_KEY = os.environ.get("COLLECTOR_API_KEY", "dev-key")
# Each run uses its own block of 25 video ids at 900000+, so repeated runs never mix counts.
VIDEO_BASE = 900_000 + random.SystemRandom().randrange(40_000) * 25


def http(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 30) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def ch(sql: str) -> list[dict]:
    auth = base64.b64encode(f"{CH_USER}:{CH_PASS}".encode()).decode()
    url = f"{CLICKHOUSE}/?database=reelpulse&query=" + urllib.parse.quote(sql + " FORMAT JSON")
    status, body = http(url, headers={"Authorization": f"Basic {auth}"})
    if status != 200:
        raise RuntimeError(f"ClickHouse {status}: {body[:300]!r}")
    return json.loads(body)["data"]


def wait(what: str, fn, timeout: float = 180, every: float = 2.0):
    start = time.time()
    last = None
    while time.time() - start < timeout:
        try:
            ok, last = fn()
            if ok:
                return time.time() - start, last
        except Exception as exc:  # noqa: BLE001 - keep polling until timeout
            last = str(exc)
        time.sleep(every)
    raise AssertionError(f"timed out waiting for {what}; last value: {last}")


def make_events(n_views: int, marker: str):
    rng = random.Random(42)
    # Spread over the last ~10 s: recent enough to stay inside the 30 s rollup watermark even
    # while the simulator is pushing the stream's event time forward.
    now = int(time.time() * 1000) - 10_000
    step_ms = max(1, 10_000 // max(n_views, 1))
    events, expected = [], {"views": 0, "ends": 0, "early": 0}
    for i in range(n_views):
        vid = VIDEO_BASE + (i % 25)
        dur = rng.choice([5_000, 8_000, 11_000, 15_000, 40_000])
        watch = int(dur * rng.choice([0.05, 0.1, 0.3, 0.6, 1.0, 1.4]))
        reason = "complete" if watch >= dur else "swipe"
        view_id, ts = str(uuid.uuid4()), now + i * step_ms
        base = {"view_id": view_id, "user_id": rng.randint(0, 7175), "video_id": vid, "video_duration_ms": dur,
                "device": "android", "country": "US", "app_version": marker}
        events.append({**base, "event_id": str(uuid.uuid4()), "event_type": "view_start", "ts": ts})
        events.append({**base, "event_id": str(uuid.uuid4()), "event_type": "view_end", "ts": ts + 2_000,
                       "watch_ms": watch, "end_reason": reason})
        expected["views"] += 1
        expected["ends"] += 1
        expected["early"] += int(watch < 3000 and watch < dur * 0.5)
    return events, expected


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--views", type=int, default=5000)
    ap.add_argument("--require-predictions", action="store_true")
    args = ap.parse_args()
    marker = f"e2e-{uuid.uuid4().hex[:8]}"
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")

    print("waiting for services")
    wait("collector", lambda: (http(f"{COLLECTOR}/readyz")[0] == 200, None))
    wait("clickhouse", lambda: (http(f"{CLICKHOUSE}/ping")[0] == 200, None))
    wait("api", lambda: (http(f"{API}/api/health")[0] == 200, None))

    events, expected = make_events(args.views, marker)
    bad = [{"event_id": "x", "event_type": "click", "ts": 0}] * 20
    payload = events + bad
    print(f"sending {len(events):,} valid + {len(bad)} invalid events (marker {marker})")
    t0 = time.time()
    accepted = rejected = 0
    for i in range(0, len(payload), 500):
        body = gzip.compress(json.dumps(payload[i:i + 500]).encode())
        status, resp = http(f"{COLLECTOR}/v1/events", body, {
            "Content-Type": "application/json", "Content-Encoding": "gzip", "X-API-Key": API_KEY})
        assert status == 202, f"collector returned {status}: {resp[:200]!r}"
        r = json.loads(resp)
        accepted += r["accepted"]
        rejected += r["rejected"]
    send_s = time.time() - t0
    check("collector accepted every valid event", accepted == len(events), f"({accepted:,} in {send_s:.1f}s)")
    check("collector rejected every invalid event", rejected == len(bad), f"({rejected})")
    status, _ = http(f"{COLLECTOR}/v1/events", b"[]", {"X-API-Key": "wrong"})
    check("collector refuses a wrong API key", status == 401)

    q = f"app_version = '{marker}'"
    secs, n = wait("events in ClickHouse", lambda: (
        (lambda c: (c >= len(events), c))(int(ch(f"SELECT count(DISTINCT event_id) AS c FROM events WHERE {q}")[0]["c"]))))
    check("all events reached ClickHouse", n == len(events), f"({n:,} after {secs:.1f}s)")
    dupes = int(ch(f"SELECT count() AS c FROM events FINAL WHERE {q}")[0]["c"])
    check("no duplicate events after dedup", dupes == len(events), f"({dupes:,})")

    def rollup():
        r = ch(f"SELECT sum(views) AS views, sum(ends) AS ends, sum(early_exits) AS early "
               f"FROM video_stats_1m FINAL WHERE video_id >= {VIDEO_BASE} AND video_id < {VIDEO_BASE + 25} "
               f"AND window_start >= now() - INTERVAL 30 MINUTE")[0]
        got = {k: int(r[k] or 0) for k in ("views", "ends", "early")}
        return got == expected, got
    try:
        secs, got = wait("rollups", rollup, timeout=120)
        check("Spark rollups match the raw counts", True, f"({got} after {secs:.1f}s)")
    except AssertionError as e:
        check("Spark rollups match the raw counts", False, f"expected {expected}: {e}")

    model_live = os.path.exists("data/models/abandonment/current.json")
    if model_live or args.require_predictions:
        def preds():
            r = ch(f"SELECT count() AS n, countIf(o.view_id != '') AS labelled, sum(o.label) AS early "
                   f"FROM view_predictions AS p FINAL ANY LEFT JOIN (SELECT view_id, label FROM view_outcomes FINAL "
                   f"WHERE video_id >= {VIDEO_BASE} AND video_id < {VIDEO_BASE + 25}) AS o ON o.view_id = p.view_id "
                   f"WHERE p.video_id >= {VIDEO_BASE} AND p.video_id < {VIDEO_BASE + 25} "
                   f"AND p.ts >= now64(3) - INTERVAL 30 MINUTE")[0]
            got = {k: int(r[k] or 0) for k in ("n", "labelled", "early")}
            return got["labelled"] >= args.views, got
        try:
            secs, got = wait("predictions", preds, timeout=180)
            check("every view scored and joined with its outcome", got["n"] == args.views and got["early"] == expected["early"],
                  f"({got} after {secs:.1f}s)")
        except AssertionError as e:
            check("every view scored and joined with its outcome", False, str(e))
    else:
        print("  [SKIP] predictions (no promoted model)")

    status, body = http(f"{API}/api/videos/{VIDEO_BASE}")
    check("API serves a test video", status == 200 and json.loads(body)["last_hour"]["views"] > 0, f"(HTTP {status})")
    status, body = http(f"{API}/api/videos/{VIDEO_BASE}/retention")
    check("API returns a retention curve", status == 200 and len(json.loads(body)["curve"]) == 21)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
