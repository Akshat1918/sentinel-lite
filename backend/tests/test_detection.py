import random

from app.services.decision import evaluate, severity_from
from app.services.features import CORE_METRICS, compute_features, feature_vector
from app.services.rca import classify_cause


def _point(rng, **overrides):
    p = {
        "requests": int(rng.gauss(50, 5)),
        "requests_per_min": 1000.0,
        "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
        "latency_ms": max(10.0, rng.gauss(120, 8)),
        "cpu_pct": max(5.0, rng.gauss(42, 3)),
        "memory_pct": max(5.0, rng.gauss(55, 2)),
    }
    p.update(overrides)
    return p


def test_cold_start_suppresses_z_scores():
    rng = random.Random(1)
    prev = [_point(rng) for _ in range(10)]
    feats = compute_features(prev, _point(rng))
    assert feats["z_active"] is False
    assert feats["z"] == {}
    d = evaluate(feats, if_score=None)
    assert d["alert"] is False and d["warmup"] is True


def test_z_active_after_min_history():
    rng = random.Random(2)
    prev = [_point(rng) for _ in range(19)]
    feats = compute_features(prev, _point(rng))
    assert feats["z_active"] is True
    assert set(feats["z"]) == set(CORE_METRICS)


def test_baseline_excludes_current_point():
    rng = random.Random(3)
    prev = [_point(rng) for _ in range(30)]
    cur = _point(rng, latency_ms=1200.0)
    feats = compute_features(prev, cur)
    # Baseline mean must stay near the normal 120ms, not be dragged up by the spike.
    assert feats["baseline"]["latency_ms"]["mean"] < 160
    assert feats["z"]["latency_ms"] > 5


def test_normal_data_does_not_alert_and_spike_alerts():
    rng = random.Random(4)
    buf = []
    alerts_normal = 0
    for _ in range(120):
        cur = _point(rng)
        d = evaluate(compute_features(buf, cur), if_score=None)
        alerts_normal += int(d["alert"])
        buf.append(cur)
    assert alerts_normal == 0

    spike = _point(rng, latency_ms=1100.0)
    d = evaluate(compute_features(buf, spike), if_score=None)
    assert d["alert"] is True
    assert d["strong_single"] is True
    assert d["flags"]["latency_ms"] > 4.5


def test_single_marginal_z_does_not_alert_but_two_do():
    rng = random.Random(5)
    prev = [_point(rng) for _ in range(40)]
    # One marginal outlier only -> no alert
    cur1 = _point(rng, cpu_pct=45.0)
    d1 = evaluate(compute_features(prev, cur1), if_score=None)
    assert d1["alert"] is False
    # Two metrics above the multi-metric flag threshold -> alert
    cur2 = _point(rng, cpu_pct=60.0, latency_ms=170.0)
    d2 = evaluate(compute_features(prev, cur2), if_score=None)
    assert d2["alert"] is True
    assert d2["multi_metric"] is True


def test_if_flag_requires_corroboration():
    rng = random.Random(6)
    prev = [_point(rng) for _ in range(40)]
    cur = _point(rng, cpu_pct=48.0)
    feats = compute_features(prev, cur)
    d = evaluate(feats, if_score=-0.2)
    # IF anomaly alone with <2 corroborating metrics must not alert.
    assert d["if_flag"] is True
    if d["corroborate"] < 2:
        assert d["alert"] is False


def test_severity_mapping():
    assert severity_from(3, 2.0) == "high"
    assert severity_from(1, 6.5) == "high"
    assert severity_from(2, 3.2) == "medium"
    assert severity_from(1, 3.2) == "low"


def test_feature_vector_shape():
    rng = random.Random(7)
    prev = [_point(rng) for _ in range(30)]
    cur = _point(rng)
    vec = feature_vector(compute_features(prev, cur), cur)
    assert len(vec) == 7 and all(isinstance(v, float) for v in vec)


def test_rca_rules():
    def z(**kw):
        base = {"latency_ms": 0, "error_rate_pct": 0, "cpu_pct": 0, "memory_pct": 0, "requests": 0}
        base.update(kw)
        return base

    assert classify_cause(z(requests=-6))["cause_type"] == "traffic_drop"
    assert classify_cause(z(error_rate_pct=12))["cause_type"] == "app_error_spike"
    assert classify_cause(z(requests=8, cpu_pct=4, latency_ms=2))["cause_type"] == "traffic_surge"
    assert classify_cause(z(memory_pct=6))["cause_type"] == "memory_leak"
    assert classify_cause(z(memory_pct=6, cpu_pct=3.7))["cause_type"] == "memory_leak"
    assert classify_cause(z(cpu_pct=6, latency_ms=4))["cause_type"] == "resource_exhaustion"
    assert classify_cause(z(latency_ms=8))["cause_type"] == "latency_degradation"
    # Borderline noise in another metric must not steal a strong latency signal.
    assert classify_cause(z(latency_ms=91, error_rate_pct=3.9))["cause_type"] == "latency_degradation"
    assert classify_cause(z(cpu_pct=10, latency_ms=10, requests=2.4))["cause_type"] == "resource_exhaustion"
    assert classify_cause(z(cpu_pct=3.4, memory_pct=3.6))["cause_type"] == "generic_anomaly"
    # Every rule returns an action string.
    for kw in ({"requests": -6}, {"error_rate_pct": 12}, {"latency_ms": 8}):
        out = classify_cause(z(**kw))
        assert out["likely_cause"] and out["suggested_action"]
