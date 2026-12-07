"""Signals worker: turns ClickHouse rollups into what the dashboard reads every second.

  every 2 s   platform KPIs (throughput, views, early-exit rate, freshness) -> Redis + pub/sub
  every 5 s   trending leaderboard                                       -> Redis + pub/sub
  every 10 s  live model accuracy, and anomaly checks                     -> Redis, ClickHouse alerts
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from pathlib import Path

import clickhouse_connect
import pandas as pd
import redis
from prometheus_client import Counter, Gauge, Histogram, start_http_server

from .anomaly import Cooldown, EWMADetector, binomial_z, poisson_z
from .trending import VideoWindow, expected_rate, platform_scale, rank

SURGE_HISTORY_MIN = 35.0
SWIPE_PRIOR_VIEWS = 50.0  # pseudo-views at the platform rate in each video's swipe-away baseline
ALERT_BUDGET_SECONDS = 30.0  # at most one per-video alert of each kind this often
SURGE_MIN_RATIO = 3.0  # a surge is at least 3x the expected rate, not just statistically unusual
SURGE_BASELINE_FLOOR = 1.0  # views/min: keeps z finite for videos with no history
log = logging.getLogger("reelpulse.signals")

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
CHANNEL = "rp:live"

tick_seconds = Histogram("signals_tick_seconds", "Time per job run", ["job"])
alerts_total = Counter("signals_alerts_total", "Alerts raised", ["kind"])
trending_size = Gauge("signals_trending_videos", "Videos on the leaderboard")
freshness_p95 = Gauge("signals_freshness_p95_ms", "Event time to ClickHouse insert, p95 over the last minute")
throughput = Gauge("signals_events_per_second", "Events written to ClickHouse per second, last 10 s")


def ch_client():
    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "clickhouse"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ.get("CLICKHOUSE_USER", "reelpulse"),
        password=os.environ.get("CLICKHOUSE_PASSWORD", "reelpulse"),
        database=os.environ.get("CLICKHOUSE_DB", "reelpulse"),
        autogenerate_session_id=False,
    )


def clean(v):
    """JSON-safe numbers: ClickHouse returns NaN for empty averages."""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


class Signals:
    def __init__(self) -> None:
        self.ch = ch_client()
        self.r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        self.videos: dict[int, dict] = {}
        self.eps_detector = EWMADetector(alpha=0.05, threshold=5.0, warmup=30)
        self.early_detector = EWMADetector(alpha=0.05, threshold=5.0, warmup=30)
        self.cooldown = Cooldown(seconds=600)
        self.platform_cooldown = Cooldown(seconds=180)
        self.kind_budget = Cooldown(seconds=ALERT_BUDGET_SECONDS)
        self.platform_early = 0.18

    # ------------------------------------------------------------------ bootstrap
    def bootstrap_dims(self) -> None:
        """Load the video catalog into ClickHouse once, and into memory every start."""
        path = DATA_DIR / "lake" / "videos"
        if not path.exists():
            log.warning("no video catalog at %s; run `make data` first", path)
            return
        df = pd.read_parquet(path)
        df["duration_ms"] = df["duration_ms"].clip(lower=0).astype("uint32")
        df["is_ad"] = df["is_ad"].astype("uint8")
        english = DATA_DIR / "lake" / "captions_en.parquet"  # scripts/translate_captions.py
        if english.exists():
            en = pd.read_parquet(english).set_index("video_id")["caption_en"]
            df["caption"] = df["video_id"].map(en).fillna(df["caption"])
            # captions still holding CJK characters mean the table was loaded before translation
            stale = self.ch.command("SELECT count() FROM videos WHERE match(caption, '[一-鿿]')")
            if stale and int(stale) > len(df) // 10:
                self.ch.command("TRUNCATE TABLE videos")
                log.info("replacing %s Chinese captions with machine translations", stale)
        if self.ch.command("SELECT count() FROM videos") == 0:
            self.ch.insert_df("videos", df[["video_id", "author_id", "category_id", "category", "caption",
                                            "duration_ms", "is_ad", "upload_dt"]])
            log.info("loaded %d videos into ClickHouse", len(df))
        self.videos = {
            int(r.video_id): {"category": r.category, "caption": r.caption, "duration_ms": int(r.duration_ms)}
            for r in df.itertuples()
        }

    def publish(self, kind: str, data) -> None:
        self.r.publish(CHANNEL, json.dumps({"type": kind, "data": data}, default=str))

    # ------------------------------------------------------------------ KPIs
    def overview(self) -> dict:
        row = self.ch.query("""
            SELECT
              countIf(ingested_at >= now64(3) - INTERVAL 10 SECOND) / 10                         AS events_per_sec,
              countIf(event_type = 'view_start' AND ts >= now64(3) - INTERVAL 5 MINUTE)          AS views_5m,
              countIf(event_type = 'view_end' AND ts >= now64(3) - INTERVAL 5 MINUTE)            AS ends_5m,
              countIf(event_type = 'view_end' AND ts >= now64(3) - INTERVAL 5 MINUTE
                      AND watch_ms < 3000 AND watch_ms < video_duration_ms * 0.5)               AS early_5m,
              countIf(event_type IN ('like', 'share', 'comment', 'follow')
                      AND ts >= now64(3) - INTERVAL 5 MINUTE)                                   AS actions_5m,
              uniqIf(video_id, ts >= now64(3) - INTERVAL 5 MINUTE)                              AS active_videos,
              uniqIf(user_id, ts >= now64(3) - INTERVAL 5 MINUTE)                               AS active_users,
              quantileIf(0.5)(dateDiff('millisecond', ts, ingested_at),
                              ingested_at >= now64(3) - INTERVAL 60 SECOND)                     AS fresh_p50,
              quantileIf(0.95)(dateDiff('millisecond', ts, ingested_at),
                               ingested_at >= now64(3) - INTERVAL 60 SECOND)                    AS fresh_p95,
              avgIf(least(watch_ms / video_duration_ms, 5), event_type = 'view_end'
                    AND ts >= now64(3) - INTERVAL 5 MINUTE)                                     AS avg_watch_ratio
            FROM events
            WHERE ts >= now64(3) - INTERVAL 6 MINUTE AND video_id < 900000
        """).first_item
        ends = row["ends_5m"] or 0
        out = {k: clean(v) for k, v in row.items()}
        out["early_exit_rate"] = round(row["early_5m"] / ends, 4) if ends else None
        out["events_total"] = self.ch.command("SELECT count() FROM events")
        out["updated_at"] = time.time()
        if out["early_exit_rate"] is not None:
            self.platform_early = out["early_exit_rate"]
        throughput.set(out["events_per_sec"] or 0)
        if out["fresh_p95"] is not None:
            freshness_p95.set(out["fresh_p95"])
        return out

    # ------------------------------------------------------------------ trending
    def trending(self) -> list[dict]:
        rows = self.ch.query("""
            SELECT video_id,
                   sumIf(views, window_start >= now() - INTERVAL 5 MINUTE)            AS v5,
                   sumIf(views, window_start <  now() - INTERVAL 5 MINUTE)            AS vbase,
                   sumIf(ends, window_start >= now() - INTERVAL 5 MINUTE)             AS e5,
                   sumIf(early_exits, window_start >= now() - INTERVAL 5 MINUTE)      AS x5,
                   sumIf(watch_ratio_sum, window_start >= now() - INTERVAL 5 MINUTE)  AS wr5,
                   sumIf(likes + 3 * shares + 2 * comments + 4 * follows,
                         window_start >= now() - INTERVAL 5 MINUTE)                   AS act5,
                   sumIf(ends, window_start <  now() - INTERVAL 5 MINUTE)             AS ebase,
                   sumIf(early_exits, window_start <  now() - INTERVAL 5 MINUTE)      AS xbase
            FROM video_stats_1m FINAL
            WHERE window_start >= now() - INTERVAL 35 MINUTE AND video_id < 900000
            GROUP BY video_id
        """).result_rows
        # Every video, not only active ones, so the platform totals behind the scale are complete.
        windows = [VideoWindow(int(r[0]), int(r[1]), int(r[2]), int(r[3]), int(r[4]), float(r[5]), float(r[6]),
                               int(r[7]), int(r[8])) for r in rows]
        scale = platform_scale(windows)
        top = rank(windows, limit=50, scale=scale)
        out = []
        for i, s in enumerate(top, start=1):
            meta = self.videos.get(s.video_id, {})
            out.append({"rank": i, **s.__dict__, "category": meta.get("category", "Unknown"),
                        "caption": meta.get("caption", ""), "duration_ms": meta.get("duration_ms")})
        pipe = self.r.pipeline()
        pipe.delete("rp:trending:tmp")
        if out:
            pipe.zadd("rp:trending:tmp", {str(s["video_id"]): s["score"] for s in out})
            pipe.rename("rp:trending:tmp", "rp:trending")
        pipe.set("rp:trending:data", json.dumps(out))
        pipe.execute()
        trending_size.set(len(out))
        self.check_video_anomalies([w for w in windows if w.views_5m >= 3], scale)
        return out

    # ------------------------------------------------------------------ anomalies
    def raise_alert(self, kind: str, scope: str, metric: str, value: float, expected: float, z: float,
                    message: str, video_id: int | None = None) -> None:
        now = pd.Timestamp.utcnow().tz_localize(None)
        self.ch.insert(
            "alerts",
            [[now, kind, scope, video_id, metric, float(value), float(expected), float(z), message]],
            column_names=["ts", "kind", "scope", "video_id", "metric", "value", "expected", "zscore", "message"],
        )
        alert = {"ts": now.isoformat() + "Z", "kind": kind, "scope": scope, "video_id": video_id, "metric": metric,
                 "value": round(value, 3), "expected": round(expected, 3), "zscore": round(z, 2), "message": message}
        self.r.lpush("rp:alerts", json.dumps(alert))
        self.r.ltrim("rp:alerts", 0, 99)
        self.publish("alert", alert)
        alerts_total.labels(kind).inc()
        log.info("ALERT %s", message)

    def check_platform_anomalies(self, ov: dict) -> None:
        now = time.time()
        eps = ov.get("events_per_sec")
        if eps is not None:
            z = self.eps_detector.update(float(eps))
            if z is not None and self.platform_cooldown.ready(f"eps:{'up' if z > 0 else 'down'}", now):
                kind = "throughput_spike" if z > 0 else "throughput_drop"
                self.raise_alert(kind, "platform", "events_per_sec", eps, self.eps_detector.mean, z,
                                 f"Platform throughput {'jumped' if z > 0 else 'fell'} to {eps:,.0f} events/s "
                                 f"(normal {self.eps_detector.mean:,.0f}, z = {z:+.1f})")
        er = ov.get("early_exit_rate")
        if er is not None:
            z = self.early_detector.update(float(er))
            if z is not None and z > 0 and self.platform_cooldown.ready("early", now):
                self.raise_alert("swipe_surge", "platform", "early_exit_rate", er, self.early_detector.mean, z,
                                 f"Platform early-exit rate rose to {er:.1%} (normal {self.early_detector.mean:.1%})")

    def history_minutes(self) -> float:
        """How many minutes of rollups exist in the last 2 hours (surge baselines need 35)."""
        row = self.ch.query(
            "SELECT dateDiff('second', min(window_start), max(window_start)) / 60 FROM video_stats_1m "
            "WHERE window_start >= now() - INTERVAL 2 HOUR"
        ).result_rows
        return float(row[0][0] or 0) if row else 0.0

    def check_video_anomalies(self, windows: list[VideoWindow], scale: float = 1.0) -> None:
        now = time.time()
        # The baseline is the 30 minutes before the last 5; without that much history every
        # popular video would look like a surge.
        surge_ready = self.history_minutes() >= SURGE_HISTORY_MIN
        surges, swipes = [], []
        for w in windows:
            rate_now = w.views_5m / 5
            baseline = max(expected_rate(w, scale), SURGE_BASELINE_FLOOR)
            z = poisson_z(rate_now, baseline)
            if surge_ready and rate_now >= 20 and rate_now >= SURGE_MIN_RATIO * baseline and z >= 6:
                surges.append((z, w, rate_now, baseline))
            if w.ends_5m >= 40:
                # Against the video's own recent swipe-away rate (smoothed toward the platform's),
                # so a clip that always loses viewers is not flagged every five minutes.
                p0 = (w.early_base + self.platform_early * SWIPE_PRIOR_VIEWS) / (w.ends_base + SWIPE_PRIOR_VIEWS)
                bz = binomial_z(w.early_5m, w.ends_5m, max(p0, 0.01))
                if bz >= 6:
                    swipes.append((bz, w, w.early_5m / w.ends_5m, p0))

        # Many videos can cross the thresholds at once (thousands are tested every 5 s). Raise
        # only the most extreme one per kind, at most once per ALERT_BUDGET_SECONDS, and never
        # the same video twice within its cooldown.
        for z, w, rate_now, baseline in sorted(surges, key=lambda c: -c[0]):
            if self.cooldown.last.get(f"surge:{w.video_id}", -1e18) > now - self.cooldown.seconds:
                continue
            if self.kind_budget.ready("view_surge", now) and self.cooldown.ready(f"surge:{w.video_id}", now):
                cat = self.videos.get(w.video_id, {}).get("category", "")
                self.raise_alert("view_surge", "video", "views_per_min", rate_now, baseline, z,
                                 f"Video {w.video_id} ({cat}) is surging: {rate_now:,.0f} views/min "
                                 f"vs {baseline:,.1f} expected", video_id=w.video_id)
            break
        for bz, w, rate, p0 in sorted(swipes, key=lambda c: -c[0]):
            if self.cooldown.last.get(f"swipe:{w.video_id}", -1e18) > now - self.cooldown.seconds:
                continue
            if self.kind_budget.ready("swipe_surge", now) and self.cooldown.ready(f"swipe:{w.video_id}", now):
                self.raise_alert("swipe_surge", "video", "early_exit_rate", rate, p0, bz,
                                 f"Video {w.video_id} loses {rate:.0%} of viewers in the first 3 s "
                                 f"(usually {p0:.0%})", video_id=w.video_id)
            break

    # ------------------------------------------------------------------ model
    def model_live(self) -> dict | None:
        res = self.ch.query("""
            SELECT model_version, count() AS n, avg(label) AS positive_rate, avg(p_abandon) AS mean_p,
                   arrayAUC(groupArray(p_abandon), groupArray(label)) AS roc_auc,
                   avg(predicted = label) AS accuracy,
                   sum(predicted AND label) / greatest(sum(predicted), 1) AS precision,
                   sum(predicted AND label) / greatest(sum(label), 1) AS recall
            FROM (
                SELECT p.model_version AS model_version, p.p_abandon AS p_abandon, o.label AS label,
                       p.predicted AS predicted
                FROM view_predictions AS p
                ANY INNER JOIN (
                    SELECT view_id, label FROM view_outcomes WHERE end_ts >= now64(3) - INTERVAL 45 MINUTE
                ) AS o ON o.view_id = p.view_id
                WHERE p.ts >= now64(3) - INTERVAL 30 MINUTE AND p.video_id < 900000
                ORDER BY p.ts DESC
                LIMIT 100000
            )
            GROUP BY model_version
            ORDER BY n DESC
            LIMIT 1
        """)
        if not res.result_rows:
            return None
        row = {k: clean(v) for k, v in res.first_item.items()}
        row["updated_at"] = time.time()
        return row

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        self.bootstrap_dims()
        next_trend = next_model = 0.0
        while True:
            started = time.time()
            try:
                with tick_seconds.labels("overview").time():
                    ov = self.overview()
                    self.r.set("rp:overview", json.dumps(ov))
                    self.publish("overview", ov)
                    self.check_platform_anomalies(ov)
                if started >= next_trend:
                    with tick_seconds.labels("trending").time():
                        self.publish("trending", self.trending())
                    next_trend = started + 5
                if started >= next_model:
                    with tick_seconds.labels("model").time():
                        live = self.model_live()
                        if live:
                            self.r.set("rp:model:live", json.dumps(live))
                            self.publish("model", live)
                    next_model = started + 10
            except Exception:  # keep the worker alive through ClickHouse or Redis blips
                log.exception("signals tick failed")
            time.sleep(max(0.0, 2.0 - (time.time() - started)))


def wait_ready() -> None:
    for _ in range(60):
        try:
            ch_client().command("SELECT 1")
            redis.Redis.from_url(REDIS_URL).ping()
            return
        except Exception as exc:  # noqa: BLE001
            log.info("waiting for ClickHouse and Redis: %s", exc)
            time.sleep(2)
    raise SystemExit("ClickHouse or Redis not reachable")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    start_http_server(int(os.environ.get("METRICS_PORT", "9109")))
    wait_ready()
    Signals().run()


if __name__ == "__main__":
    main()
