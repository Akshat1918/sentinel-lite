"""Feature computation for a single tick.

``prev`` is the chronological baseline history for the service (normal points
only, excluding the current point and excluding ticks the detector flagged as
anomalous). The baseline window EXCLUDES the current point so that a spike is
not diluted by its own value, and excluding flagged ticks keeps a sustained
anomaly (or a recent one) from contaminating the baseline for the next tick /
next scenario.

``recent`` is the raw recent history (including anomalies) and is used only for
EWMA and delta context features.
"""
from ..config import MIN_HISTORY_STATS, WINDOW_LONG, WINDOW_SHORT

# NOTE: z-scores use the per-tick `requests` count (responsive) instead of the
# 60s rolling `requests_per_min` (lagging). requests_per_min is still stored,
# charted and fed to the Isolation Forest.
CORE_METRICS = ["latency_ms", "error_rate_pct", "cpu_pct", "memory_pct", "requests"]
EWMA_ALPHA = 0.25

# Minimum std floor per metric (relative floor of 10% of |mean| is applied on top)
MIN_STD = {
    "latency_ms": 5.0,
    # Error rate swings by ±0.25% in normal operation, so a 0.4% floor keeps
    # ordinary noise below z≈1.5 while real error bursts (12%+) sit above z≈25.
    "error_rate_pct": 0.4,
    "cpu_pct": 2.0,
    "memory_pct": 2.0,
    "requests": 3.0,
}


def _mean_std(values):
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / n
    return mean, var ** 0.5


def _z_block(window, cur):
    z, baseline = {}, {}
    for m in CORE_METRICS:
        vals = [p[m] for p in window]
        mean, std = _mean_std(vals)
        # Floor keeps z finite when a metric is nearly constant (e.g. error rate)
        # and prevents noise from crossing the threshold on tiny fluctuations.
        std_eff = max(std, 0.10 * abs(mean), MIN_STD.get(m, 1e-3))
        z[m] = (cur[m] - mean) / std_eff
        baseline[m] = {"mean": mean, "std": std_eff}
    return z, baseline


def compute_features(prev, cur, recent=None):
    """prev: baseline points (normal only). recent: raw points for ewma/delta."""
    if recent is None:
        recent = prev
    n = len(prev)
    out = {
        "n_history": n,
        "z_active": (n + 1) >= MIN_HISTORY_STATS and n >= 1,
        "z": {},
        "baseline": {},
        "z_long": {},
        "delta": {},
        "ewma": {},
    }
    for m in CORE_METRICS:
        vals = [p[m] for p in recent]
        if vals:
            s = vals[0]
            for v in vals[1:]:
                s = EWMA_ALPHA * v + (1 - EWMA_ALPHA) * s
            out["ewma"][m] = EWMA_ALPHA * cur[m] + (1 - EWMA_ALPHA) * s
            out["delta"][m] = cur[m] - vals[-1]
        else:
            out["ewma"][m] = cur[m]
            out["delta"][m] = 0.0
    if out["z_active"]:
        out["z"], out["baseline"] = _z_block(prev[-WINDOW_SHORT:], cur)
        # 5-minute window is kept for context/evidence only (not used in decisions).
        if n >= WINDOW_LONG // 2:
            out["z_long"], _ = _z_block(prev[-WINDOW_LONG:], cur)
    return out


def feature_vector(feats, cur):
    """Feature vector for the Isolation Forest (7 features)."""
    return [
        float(cur["latency_ms"]),
        float(cur["error_rate_pct"]),
        float(cur["cpu_pct"]),
        float(cur["memory_pct"]),
        float(cur["requests"]),
        float(feats["delta"]["latency_ms"]),
        float(feats["delta"]["error_rate_pct"]),
    ]
