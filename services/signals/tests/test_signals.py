import random

from signals.anomaly import Cooldown, EWMADetector, binomial_z, poisson_z
from signals.trending import VideoWindow, rank, score


def window(vid=1, v5=100, base=600, ends=100, early=18, wr=80.0, act=5.0):
    return VideoWindow(vid, v5, base, ends, early, wr, act)


def test_momentum_rewards_acceleration():
    steady = score(window(v5=100, base=600))       # 20/min now vs 20/min before
    rising = score(window(v5=100, base=60))        # 20/min now vs 2/min before
    assert rising.momentum > steady.momentum
    assert rising.score > steady.score


def test_quality_penalises_early_exits():
    good = score(window(early=5))
    bad = score(window(early=70))
    assert good.score > bad.score
    assert bad.early_exit_rate > good.early_exit_rate


def test_small_samples_are_smoothed():
    tiny = score(window(v5=2, base=0, ends=2, early=0, wr=4.0, act=0))
    assert 0.1 < tiny.early_exit_rate < 0.2        # pulled toward the 18% prior, not 0%


def test_momentum_is_capped():
    s = score(window(v5=10_000, base=0))
    assert s.momentum == 10.0


def test_rank_orders_and_filters():
    ws = [window(vid=1, v5=50), window(vid=2, v5=500), window(vid=3, v5=1)]
    out = rank(ws, limit=10, min_views=3)
    assert [s.video_id for s in out] == [2, 1]


def test_ewma_flags_a_spike_after_warmup_only():
    d = EWMADetector(alpha=0.1, threshold=4.0, warmup=30)
    rng = random.Random(0)
    flagged = [d.update(100 + rng.gauss(0, 3)) for _ in range(60)]
    assert all(z is None for z in flagged)
    z = d.update(200)
    assert z is not None and z > 4


def test_ewma_does_not_learn_from_anomalies():
    d = EWMADetector(alpha=0.5, threshold=4.0, warmup=10)
    for _ in range(50):
        d.update(100.0 + (_ % 2))
    mean_before = d.mean
    for _ in range(5):
        d.update(1000.0)
    assert abs(d.mean - mean_before) < 1e-9


def test_ewma_ignores_early_points():
    d = EWMADetector(warmup=30)
    assert d.update(1) is None
    assert d.update(1000) is None


def test_cooldown():
    c = Cooldown(seconds=60)
    assert c.ready("a", 0)
    assert not c.ready("a", 30)
    assert c.ready("a", 61)
    assert c.ready("b", 30)


def test_z_scores():
    assert poisson_z(10, 10) == 0
    assert poisson_z(100, 10) > 6
    assert binomial_z(50, 100, 0.18) > 6
    assert binomial_z(0, 0, 0.18) == 0.0


def test_platform_wide_growth_is_not_momentum():
    # The whole platform got 5x busier; video 2 grew with it, video 3 grew 50x.
    ws = [window(vid=1, v5=500, base=600), window(vid=2, v5=100, base=120), window(vid=3, v5=1000, base=120)]
    from signals.trending import platform_scale
    scale = platform_scale(ws)
    assert scale > 4  # 5x platform growth, inflated by the viral video
    top = rank(ws, scale=scale)
    assert top[0].video_id == 3
    assert {s.video_id: s.momentum for s in top}[2] < 2
