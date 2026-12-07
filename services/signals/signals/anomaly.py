"""Online anomaly detection with an exponentially weighted mean and variance (EWMA z-score).

No training step: the detector learns the normal level as it goes, flags points more than
`threshold` standard deviations away, and only after `warmup` points. Anomalous points are not
folded into the baseline, so a long spike does not teach the detector that the spike is normal.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class EWMADetector:
    alpha: float = 0.1
    threshold: float = 4.0
    warmup: int = 30
    min_std: float = 1e-6
    mean: float = 0.0
    var: float = 0.0
    n: int = 0

    def update(self, x: float) -> float | None:
        """Feed one point. Returns its z-score when it is anomalous, else None."""
        if self.n == 0:
            self.mean, self.var, self.n = x, 0.0, 1
            return None
        std = max(math.sqrt(self.var), self.min_std, abs(self.mean) * 0.02)
        z = (x - self.mean) / std
        anomalous = self.n >= self.warmup and abs(z) >= self.threshold
        if not anomalous:
            diff = x - self.mean
            incr = self.alpha * diff
            self.mean += incr
            self.var = (1 - self.alpha) * (self.var + diff * incr)
        self.n += 1
        return z if anomalous else None


@dataclass
class Cooldown:
    """Stops one ongoing incident from raising an alert every tick."""
    seconds: float
    last: dict = field(default_factory=dict)

    def ready(self, key: str, now: float) -> bool:
        if now - self.last.get(key, -1e18) < self.seconds:
            return False
        self.last[key] = now
        return True


def poisson_z(observed: float, expected: float) -> float:
    """How surprising a count is if it were Poisson around `expected`."""
    return (observed - expected) / math.sqrt(expected + 1.0)


def binomial_z(hits: int, n: int, p: float) -> float:
    if n == 0 or p <= 0 or p >= 1:
        return 0.0
    return (hits - n * p) / math.sqrt(n * p * (1 - p))
