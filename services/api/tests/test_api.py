from app.main import clean
from app.ratelimit import RateLimiter


def test_rate_limiter_allows_burst_then_blocks():
    rl = RateLimiter(rate=1, burst=3)
    assert [rl.allow("ip", now=0.0) for _ in range(4)] == [True, True, True, False]


def test_rate_limiter_refills():
    rl = RateLimiter(rate=2, burst=2)
    rl.allow("ip", now=0.0)
    rl.allow("ip", now=0.0)
    assert not rl.allow("ip", now=0.1)
    assert rl.allow("ip", now=1.0)


def test_rate_limiter_is_per_client():
    rl = RateLimiter(rate=1, burst=1)
    assert rl.allow("a", now=0.0)
    assert rl.allow("b", now=0.0)


def test_clean_handles_nan_and_nesting():
    out = clean({"a": float("nan"), "b": [1.23456789, float("inf")], "c": {"d": 2}})
    assert out == {"a": None, "b": [1.234568, None], "c": {"d": 2}}
