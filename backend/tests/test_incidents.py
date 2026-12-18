from datetime import timedelta

from app.services.features import compute_features
from app.services.incidents import IncidentEngine
from app.utils import utcnow


def test_incident_engine_cooldown_and_dedupe():
    eng = IncidentEngine()
    key = "svc"
    t0 = utcnow()
    assert not eng.in_cooldown(key, t0)
    eng.record_alert(key, t0, "hash-a")
    assert eng.in_cooldown(key, t0 + timedelta(seconds=30))
    assert not eng.in_cooldown(key, t0 + timedelta(seconds=61))
    assert eng.same_snapshot(key, "hash-a")
    assert not eng.same_snapshot(key, "hash-b")
    eng.record_alert(key, t0 + timedelta(seconds=61), "hash-b")
    assert not eng.same_snapshot(key, "hash-a")


def test_incident_engine_clear_service():
    eng = IncidentEngine()
    t0 = utcnow()
    eng.record_alert("svc-a", t0, "h")
    eng.record_alert("svc-b", t0, "h")
    eng.clear_service("svc-a")
    assert not eng.in_cooldown("svc-a", t0 + timedelta(seconds=1))
    assert eng.in_cooldown("svc-b", t0 + timedelta(seconds=1))


def _normal(buf, rng, **overrides):
    import random

    p = {
        "requests": int(rng.gauss(50, 4)),
        "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
        "latency_ms": max(10.0, rng.gauss(120, 7)),
        "cpu_pct": max(5.0, rng.gauss(42, 3)),
        "memory_pct": max(5.0, rng.gauss(55, 2)),
    }
    p.update(overrides)
    return p


def test_z_detects_latency_and_requests():
    import random

    rng = random.Random(11)
    buf = []
    for _ in range(40):
        buf.append(_normal(buf, rng))
    feats = compute_features(buf, _normal(buf, rng, latency_ms=1000.0))
    assert feats["z"]["latency_ms"] > 5
    feats = compute_features(buf, _normal(buf, rng, requests=5))
    assert feats["z"]["requests"] < -5
