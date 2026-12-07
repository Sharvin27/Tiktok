"""Trending score: volume x momentum x quality x engagement. Pure functions, unit tested.

volume      log(1 + views in the last 5 minutes)            a big video beats a tiny one
momentum    (views/min now + 1) / (expected views/min + 1),  a video speeding up beats one
            capped at 10; expected = its rate over the       that is merely big
            30 minutes before x platform scale
quality     (1 - early-exit rate) x average watch ratio     people keep watching
engagement  1 + 3 x (likes + 3 shares + 2 comments + 4 follows) per view
"""
from __future__ import annotations

import math
from dataclasses import dataclass

WINDOW_MIN = 5
BASELINE_MIN = 30
MOMENTUM_CAP = 10.0


@dataclass
class VideoWindow:
    video_id: int
    views_5m: int
    views_base: int      # views in the 30 minutes before the last 5
    ends_5m: int
    early_5m: int
    watch_ratio_sum_5m: float
    actions_5m: float    # weighted: likes + 3 shares + 2 comments + 4 follows
    ends_base: int = 0   # finished views in the 30 minutes before the last 5
    early_base: int = 0


@dataclass
class Scored:
    video_id: int
    score: float
    views_5m: int
    views_per_min: float
    momentum: float
    early_exit_rate: float
    avg_watch_ratio: float
    engagement: float


def platform_scale(windows: list[VideoWindow]) -> float:
    """Platform views/min now over views/min in the baseline window.

    A video's baseline is multiplied by this, so when the whole platform gets busier (or the
    baseline window is only partly filled) videos are not mistaken for trending."""
    now = sum(w.views_5m for w in windows) / WINDOW_MIN
    base = sum(w.views_base for w in windows) / BASELINE_MIN
    return now / base if base > 0 else 1.0


def expected_rate(w: VideoWindow, scale: float = 1.0) -> float:
    return w.views_base / BASELINE_MIN * scale


def score(w: VideoWindow, prior_early: float = 0.18, prior_wr: float = 0.8, m: float = 10.0,
          scale: float = 1.0) -> Scored:
    rate_now = w.views_5m / WINDOW_MIN
    momentum = min((rate_now + 1.0) / (expected_rate(w, scale) + 1.0), MOMENTUM_CAP)
    # Smooth rates toward platform priors so 2 views with 0 exits don't look perfect.
    early = (w.early_5m + prior_early * m) / (w.ends_5m + m)
    avg_wr = (w.watch_ratio_sum_5m + prior_wr * m) / (w.ends_5m + m)
    quality = (1.0 - early) * min(avg_wr, 2.0)
    engagement = w.actions_5m / max(w.views_5m, 1)
    s = math.log1p(w.views_5m) * momentum * quality * (1.0 + 3.0 * engagement)
    return Scored(
        video_id=w.video_id,
        score=round(s, 4),
        views_5m=w.views_5m,
        views_per_min=round(rate_now, 2),
        momentum=round(momentum, 3),
        early_exit_rate=round(early, 4),
        avg_watch_ratio=round(avg_wr, 3),
        engagement=round(engagement, 4),
    )


def rank(windows: list[VideoWindow], limit: int = 50, min_views: int = 3, scale: float | None = None) -> list[Scored]:
    if scale is None:
        scale = platform_scale(windows)
    scored = [score(w, scale=scale) for w in windows if w.views_5m >= min_views]
    scored.sort(key=lambda s: s.score, reverse=True)
    return scored[:limit]
