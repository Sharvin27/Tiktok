#!/usr/bin/env python3
"""Record the running stack into static JSON so the dashboard can be hosted without a backend.

The hosted demo (Vercel) cannot run Kafka, Spark or ClickHouse. This script captures what the
dashboard would have received from the real pipeline:

  timeline.json   every 2 s for --seconds: overview, trending and model frames plus any new
                  alerts, i.e. what the WebSocket pushed; the demo replays it in a loop
  api/*.json      one file per REST call the pages make (throughput, categories, videos,
                  per-video detail/timeseries/retention, model, calibration, alerts)

Times are stored as recorded; the demo shifts them so the recording ends "now".
Run:  python scripts/record_demo.py --seconds 240 --burst-at 60
Writes services/dashboard/public/demo/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("API_URL", "http://127.0.0.1:8000")
SIM = os.environ.get("SIMULATOR_URL", "http://127.0.0.1:9091")
OUT = os.path.join(os.path.dirname(__file__), "..", "services", "dashboard", "public", "demo")


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return json.loads(r.read())


def slug(path: str) -> str:
    """Must match demoFile() in services/dashboard/lib/api.ts (applied to the decoded path)."""
    return re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") + ".json"


def save(path: str, data=None) -> None:
    """Fetch `path` (decoded form; query values are encoded here) unless data is given, and store it."""
    if data is None:
        base, _, query = path.partition("?")
        enc = urllib.parse.urlencode(urllib.parse.parse_qsl(query), quote_via=urllib.parse.quote)
        try:
            data = get(f"{base}?{enc}" if query else base)
        except urllib.error.HTTPError as e:
            print(f"skip {path}: HTTP {e.code}", flush=True)
            return
    with open(os.path.join(OUT, "api", slug(path)), "w") as f:
        json.dump(data, f, separators=(",", ":"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=240)
    ap.add_argument("--every", type=float, default=2.0)
    ap.add_argument("--burst-at", type=int, default=60, help="seconds in; -1 for no burst")
    ap.add_argument("--videos", type=int, default=60, help="per-video pages to capture")
    args = ap.parse_args()

    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, "api"))

    seen = {a["ts"] + a["message"] for a in get("/api/alerts?limit=20")}
    frames, start, burst = [], time.time(), None
    model_live = None
    while (elapsed := time.time() - start) < args.seconds:
        if burst is None and 0 <= args.burst_at <= elapsed:
            req = urllib.request.Request(f"{SIM}/burst?views_per_sec=150&seconds=90", data=b"", method="POST")
            with urllib.request.urlopen(req, timeout=10) as r:
                burst = json.loads(r.read())
            print("burst", burst, flush=True)
        if model_live is None or len(frames) % 5 == 0:
            model_live = get("/api/model").get("live")
        alerts = [a for a in get("/api/alerts?limit=20") if a["ts"] + a["message"] not in seen]
        seen.update(a["ts"] + a["message"] for a in alerts)
        frames.append({
            "t": round(elapsed, 1),
            "overview": get("/api/overview"),
            "trending": get("/api/trending"),
            "model": model_live,
            "alerts": list(reversed(alerts)),  # oldest first, as they would have arrived
        })
        time.sleep(max(0.0, args.every - (time.time() - start - elapsed)))
    recorded_at = time.time()
    print(f"{len(frames)} frames", flush=True)

    meta = {"started_at": start, "recorded_at": recorded_at, "seconds": args.seconds, "frames": len(frames),
            "burst_video": burst and burst["video_id"]}
    with open(os.path.join(OUT, "timeline.json"), "w") as f:
        json.dump({"meta": meta, "frames": frames}, f, separators=(",", ":"))

    # REST snapshots, taken at the end of the recording.
    save("/api/alerts?limit=20")
    save("/api/throughput?minutes=15")
    for m in (15, 60, 360, 1440):
        save(f"/api/categories?minutes={m}")
        save(f"/api/videos?minutes={m}&limit=50")
        for c in get(f"/api/categories?minutes={m}"):
            save(f"/api/videos?minutes={m}&limit=50&category={c['category']}")
    save("/api/model")
    save("/api/model/calibration?minutes=30")

    ids: list[int] = []
    for f in reversed(frames):
        ids += [t["video_id"] for t in f["trending"]]
    ids += [v["video_id"] for v in get("/api/videos?minutes=60&limit=50")]
    if burst:
        ids.insert(0, burst["video_id"])
    ids = list(dict.fromkeys(i for i in ids if i < 900_000))[: args.videos]
    for vid in ids:
        save(f"/api/videos/{vid}")
        save(f"/api/videos/{vid}/timeseries?minutes=60")
        save(f"/api/videos/{vid}/retention?hours=24")

    total = sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(OUT) for n in ns)
    print(f"wrote {OUT} ({total / 1e6:.1f} MB, {len(ids)} videos)")


if __name__ == "__main__":
    main()
