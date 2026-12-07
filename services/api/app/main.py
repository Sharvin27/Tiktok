"""ReelPulse API: read-only REST + a WebSocket that pushes live updates.

Hot numbers (KPIs, trending, live model accuracy) come from Redis, refreshed by the signals
worker every 2-10 s. History and per-video detail come from ClickHouse.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import clickhouse_connect
import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .ratelimit import RateLimiter

log = logging.getLogger("reelpulse.api")

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
MODEL_ROOT = DATA_DIR / "models" / "abandonment"
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
SIMULATOR_URL = os.environ.get("SIMULATOR_URL", "http://simulator:9091")
DEMO_CONTROLS = os.environ.get("DEMO_CONTROLS", "true").lower() == "true"
BURST_COOLDOWN_S = int(os.environ.get("BURST_COOLDOWN_S", "120"))

requests_total = Counter("api_requests_total", "HTTP requests", ["route", "status"])
request_seconds = Histogram("api_request_seconds", "HTTP latency", ["route"],
                            buckets=[.005, .01, .025, .05, .1, .25, .5, 1, 2.5])
ws_clients = Counter("api_ws_connections_total", "WebSocket connections opened")


def ch():
    # A fresh client per request: clickhouse-connect clients are not safe to share across threads.
    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "clickhouse"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ.get("CLICKHOUSE_USER", "reelpulse"),
        password=os.environ.get("CLICKHOUSE_PASSWORD", "reelpulse"),
        database=os.environ.get("CLICKHOUSE_DB", "reelpulse"),
        autogenerate_session_id=False,
        query_limit=0,
    )


def clean(obj):
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else round(obj, 6)
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


async def query(sql: str, params: dict | None = None) -> list[dict]:
    def run():
        res = ch().query(sql, parameters=params or {})
        return [dict(zip(res.column_names, row)) for row in res.result_rows]
    return clean(await asyncio.to_thread(run))


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = aioredis.from_url(REDIS_URL, decode_responses=True)
    app.state.last_burst = 0.0
    yield
    await app.state.redis.aclose()


app = FastAPI(
    title="ReelPulse API",
    version="1.0.0",
    description="Real-time short-video analytics: KPIs, trending, per-video retention, live model accuracy.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
limiter = RateLimiter(rate=float(os.environ.get("RATE_LIMIT_RPS", "20")), burst=60)


@app.middleware("http")
async def observe(request: Request, call_next):
    route = request.scope.get("route")
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    if request.url.path.startswith("/api") and not limiter.allow(ip):
        return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    name = getattr(route, "path", request.url.path) if route else "unmatched"
    request_seconds.labels(name).observe(time.perf_counter() - start)
    requests_total.labels(name, str(response.status_code)).inc()
    return response


async def redis_json(key: str, default=None):
    raw = await app.state.redis.get(key)
    return json.loads(raw) if raw else default


# ---------------------------------------------------------------------------- platform
@app.get("/api/health")
async def health():
    ok = {"redis": False, "clickhouse": False}
    try:
        ok["redis"] = bool(await app.state.redis.ping())
    except Exception:  # noqa: BLE001
        pass
    try:
        ok["clickhouse"] = (await asyncio.to_thread(lambda: ch().command("SELECT 1"))) == 1
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(ok, status_code=200 if all(ok.values()) else 503)


@app.get("/api/overview", summary="Platform KPIs, refreshed every 2 s")
async def overview():
    return await redis_json("rp:overview", {})


@app.get("/api/throughput", summary="Events per second written to ClickHouse, in 5 s buckets")
async def throughput(minutes: int = Query(15, ge=1, le=120)):
    return await query("""
        SELECT toStartOfInterval(ingested_at, INTERVAL 5 SECOND) AS t,
               count() / 5 AS events_per_sec,
               countIf(event_type = 'view_start') / 5 AS views_per_sec,
               quantile(0.95)(dateDiff('millisecond', ts, ingested_at)) AS freshness_p95_ms
        FROM events
        WHERE ts >= now64(3) - INTERVAL {m:UInt32} MINUTE - INTERVAL 1 MINUTE AND video_id < 900000
          AND ingested_at >= now64(3) - INTERVAL {m:UInt32} MINUTE
          AND ingested_at < toStartOfInterval(now64(3), INTERVAL 5 SECOND)
        GROUP BY t ORDER BY t
    """, {"m": minutes})


@app.get("/api/trending", summary="Trending leaderboard, re-ranked every 5 s")
async def trending(limit: int = Query(20, ge=1, le=50)):
    return (await redis_json("rp:trending:data", []))[:limit]


@app.get("/api/categories", summary="Engagement by category over the last N minutes")
async def categories(minutes: int = Query(15, ge=1, le=1440)):
    return await query("""
        SELECT v.category AS category,
               sum(s.views) AS views,
               sum(s.early_exits) / greatest(sum(s.ends), 1) AS early_exit_rate,
               sum(s.watch_ratio_sum) / greatest(sum(s.ends), 1) AS avg_watch_ratio,
               (sum(s.likes) + sum(s.shares) + sum(s.comments) + sum(s.follows)) / greatest(sum(s.views), 1) AS actions_per_view
        FROM video_stats_1m AS s FINAL
        INNER JOIN videos AS v ON v.video_id = s.video_id
        WHERE s.window_start >= now() - INTERVAL {m:UInt32} MINUTE AND s.video_id < 900000
        GROUP BY category
        HAVING views > 0
        ORDER BY views DESC
        LIMIT 20
    """, {"m": minutes})


@app.get("/api/alerts", summary="Recent anomaly alerts")
async def alerts(limit: int = Query(30, ge=1, le=200)):
    return await query("SELECT * FROM alerts ORDER BY ts DESC LIMIT {n:UInt32}", {"n": limit})


# ---------------------------------------------------------------------------- videos
@app.get("/api/videos", summary="Top videos by views in the last N minutes")
async def videos(minutes: int = Query(60, ge=1, le=1440), category: str | None = None,
                 limit: int = Query(30, ge=1, le=100)):
    return await query("""
        SELECT s.video_id AS video_id, any(v.category) AS category, any(v.caption) AS caption,
               any(v.duration_ms) AS duration_ms, sum(s.views) AS views,
               sum(s.early_exits) / greatest(sum(s.ends), 1) AS early_exit_rate,
               sum(s.watch_ratio_sum) / greatest(sum(s.ends), 1) AS avg_watch_ratio
        FROM video_stats_1m AS s FINAL
        LEFT JOIN videos AS v ON v.video_id = s.video_id
        WHERE s.window_start >= now() - INTERVAL {m:UInt32} MINUTE AND s.video_id < 900000
          AND ({c:String} = '' OR v.category = {c:String})
        GROUP BY s.video_id ORDER BY views DESC LIMIT {n:UInt32}
    """, {"m": minutes, "c": category or "", "n": limit})


@app.get("/api/videos/{video_id}", summary="One video: catalog data and last-hour totals")
async def video(video_id: int):
    meta = await query("SELECT * FROM videos FINAL WHERE video_id = {v:UInt32}", {"v": video_id})
    totals = await query("""
        SELECT sum(views) AS views, sum(ends) AS ends, sum(early_exits) AS early_exits,
               sum(completes) AS completes, sum(likes) AS likes, sum(shares) AS shares,
               sum(comments) AS comments, sum(follows) AS follows,
               early_exits / greatest(ends, 1) AS early_exit_rate,
               sum(watch_ratio_sum) / greatest(ends, 1) AS avg_watch_ratio,
               completes / greatest(ends, 1) AS completion_rate
        FROM video_stats_1m FINAL
        WHERE video_id = {v:UInt32} AND window_start >= now() - INTERVAL 60 MINUTE
    """, {"v": video_id})
    model = await query("""
        SELECT avg(p.p_abandon) AS predicted_early_exit,
               avgIf(o.label, o.view_id != '') AS actual_early_exit,
               count() AS scored_views
        FROM view_predictions AS p
        ANY LEFT JOIN (
            SELECT view_id, label FROM view_outcomes
            WHERE video_id = {v:UInt32} AND end_ts >= now64(3) - INTERVAL 75 MINUTE
        ) AS o ON o.view_id = p.view_id
        WHERE p.video_id = {v:UInt32} AND p.ts >= now64(3) - INTERVAL 60 MINUTE
    """, {"v": video_id})
    if not meta and not (totals and totals[0]["views"]):
        raise HTTPException(404, f"video {video_id} not found")
    rank = await app.state.redis.zrevrank("rp:trending", str(video_id))
    return {"video": meta[0] if meta else {"video_id": video_id}, "last_hour": totals[0] if totals else {},
            "model": model[0] if model else {}, "trending_rank": None if rank is None else rank + 1}


@app.get("/api/videos/{video_id}/timeseries", summary="Per-minute views, early exits and watch ratio")
async def video_timeseries(video_id: int, minutes: int = Query(60, ge=5, le=1440)):
    return await query("""
        SELECT window_start AS t, views, ends, early_exits, completes, likes + shares + comments + follows AS actions,
               watch_ratio_sum / greatest(ends, 1) AS avg_watch_ratio
        FROM video_stats_1m FINAL
        WHERE video_id = {v:UInt32} AND window_start >= now() - INTERVAL {m:UInt32} MINUTE
        ORDER BY t
    """, {"v": video_id, "m": minutes})


@app.get("/api/videos/{video_id}/retention", summary="Share of viewers still watching at each point of the video")
async def video_retention(video_id: int, hours: int = Query(24, ge=1, le=72)):
    rows = await query("""
        SELECT toUInt8(floor(least(watch_ms / video_duration_ms, 1) * 20)) AS bucket, count() AS n
        FROM events
        WHERE video_id = {v:UInt32} AND event_type = 'view_end' AND ts >= now64(3) - INTERVAL {h:UInt32} HOUR
        GROUP BY bucket ORDER BY bucket
    """, {"v": video_id, "h": hours})
    counts = {int(r["bucket"]): int(r["n"]) for r in rows}
    total = sum(counts.values())
    if total == 0:
        return {"views": 0, "curve": []}
    curve, remaining = [], total
    for b in range(0, 21):  # viewers still watching at 0%, 5%, ... 100%
        curve.append({"position": b * 5, "share": round(remaining / total, 4)})
        remaining -= counts.get(b, 0)
    return {"views": total, "curve": curve}


# ---------------------------------------------------------------------------- model
def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


@app.get("/api/model", summary="Live model: offline metrics, live accuracy, feature importance")
async def model():
    pointer = _read_json(MODEL_ROOT / "current.json")
    offline = _read_json(MODEL_ROOT / pointer["version"] / "metrics.json") if pointer else None
    runs = []
    if MODEL_ROOT.exists():
        for d in sorted((p for p in MODEL_ROOT.iterdir() if p.is_dir()), reverse=True)[:10]:
            m = _read_json(d / "metrics.json")
            if m:
                cands = m.get("candidates", {})
                runs.append({
                    "version": d.name,
                    "model_type": m.get("model_type", "gbt"),
                    "test_roc_auc": m["test"]["roc_auc"],
                    "gbt_roc_auc": cands.get("gbt", {}).get("test", {}).get("roc_auc", m["test"]["roc_auc"]),
                    "lr_roc_auc": m["baseline_lr"]["roc_auc"],
                    "promoted": m.get("promoted"),
                })
    return clean({"current": pointer, "offline": offline, "live": await redis_json("rp:model:live"), "runs": runs})


@app.get("/api/model/calibration", summary="Predicted vs actual early-exit rate by score decile")
async def calibration(minutes: int = Query(30, ge=5, le=1440)):
    return await query("""
        SELECT least(floor(p.p_abandon * 10), 9) / 10 AS bucket, count() AS n,
               avg(p.p_abandon) AS predicted, avg(o.label) AS actual
        FROM view_predictions AS p
        ANY INNER JOIN (
            SELECT view_id, label FROM view_outcomes WHERE end_ts >= now64(3) - INTERVAL {m:UInt32} MINUTE - INTERVAL 15 MINUTE
        ) AS o ON o.view_id = p.view_id
        WHERE p.ts >= now64(3) - INTERVAL {m:UInt32} MINUTE AND p.video_id < 900000
        GROUP BY bucket HAVING n >= 30 ORDER BY bucket  -- skip near-empty deciles
    """, {"m": minutes})


@app.get("/api/users/{user_id}/recommendations", summary="Top 20 ALS recommendations for a user")
async def recommendations(user_id: int):
    rows = await query("""
        SELECT r.rank AS rank, r.video_id AS video_id, r.score AS score, v.category AS category,
               v.caption AS caption, r.model_version AS model_version
        FROM user_recs AS r FINAL
        LEFT JOIN videos AS v ON v.video_id = r.video_id
        WHERE r.user_id = {u:UInt32}
        ORDER BY r.rank
    """, {"u": user_id})
    if not rows:
        raise HTTPException(404, f"no recommendations for user {user_id}")
    return rows


# ---------------------------------------------------------------------------- demo control
@app.post("/api/demo/burst", summary="Make one video go viral for 90 s (rate limited)")
async def demo_burst(video_id: int | None = None):
    if not DEMO_CONTROLS:
        raise HTTPException(403, "demo controls are off")
    wait = BURST_COOLDOWN_S - (time.time() - app.state.last_burst)
    if wait > 0:
        raise HTTPException(429, f"a spike is already running; try again in {int(wait)} s")
    params = {"views_per_sec": 120, "seconds": 90}
    if video_id is not None:
        params["video_id"] = video_id
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            r = await client.post(f"{SIMULATOR_URL}/burst", params=params)
        except httpx.HTTPError as exc:
            raise HTTPException(503, f"simulator not reachable: {exc}") from exc
    if r.status_code != 200:
        raise HTTPException(r.status_code, r.text)
    app.state.last_burst = time.time()
    return r.json()


# ---------------------------------------------------------------------------- live push
@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()
    ws_clients.inc()
    r: aioredis.Redis = app.state.redis
    pubsub = r.pubsub()
    await pubsub.subscribe("rp:live")
    try:
        for kind, key in (("overview", "rp:overview"), ("trending", "rp:trending:data"), ("model", "rp:model:live")):
            data = await redis_json(key)
            if data is not None:
                await ws.send_text(json.dumps({"type": kind, "data": data}))
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
            if msg is not None:
                await ws.send_text(msg["data"])
            else:
                await ws.send_text(json.dumps({"type": "ping"}))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await pubsub.unsubscribe("rp:live")
        await pubsub.aclose()


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
