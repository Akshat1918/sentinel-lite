import json
import random

from app.services import evaluator


def _feed(client, service, ticks=30, seed=5, headers=None, api_key=None, **overrides):
    rng = random.Random(seed)
    out = []
    for _ in range(ticks):
        point = {
            "service_name": service,
            "requests": int(rng.gauss(50, 4)),
            "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
            "latency_ms": max(10.0, rng.gauss(120, 6)),
            "cpu_pct": max(5.0, rng.gauss(42, 3)),
            "memory_pct": max(5.0, rng.gauss(55, 2)),
        }
        point.update(overrides)
        h = dict(headers or {})
        if api_key:
            h["X-API-Key"] = api_key
        r = client.post("/api/metrics", json=point, headers=h)
        assert r.status_code == 201, r.text
        out.append(r.json())
    return out


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_auth_login_and_me(client, demo_context):
    r = client.post("/api/auth/login", json={"email": "admin@sentinel.local", "password": "admin123"})
    assert r.status_code == 200
    data = r.json()
    assert data["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "admin@sentinel.local"


def test_post_metric_validation(client, demo_context):
    bad = {
        "service_name": demo_context["service_name"],
        "requests": -5,
        "error_rate_pct": 150,
        "latency_ms": -1,
        "cpu_pct": 10,
        "memory_pct": 10,
    }
    assert client.post("/api/metrics", json=bad, headers={"X-API-Key": demo_context["api_key"]}).status_code == 422
    missing = client.post("/api/metrics", json={"service_name": demo_context["service_name"]}, headers={"X-API-Key": demo_context["api_key"]})
    assert missing.status_code == 422
    # missing api key
    assert client.post("/api/metrics", json={
        "service_name": demo_context["service_name"], "requests": 1, "error_rate_pct": 1, "latency_ms": 1, "cpu_pct": 1, "memory_pct": 1
    }).status_code == 401


def test_ingestion_derives_requests_per_min(client, clean_service, demo_context):
    svc = clean_service()
    res = _feed(client, svc, ticks=5, seed=1, api_key=demo_context["api_key"], requests=40)
    assert [r["requests_per_min"] for r in res] == [40.0, 80.0, 120.0, 160.0, 200.0]

    latest = client.get(f"/api/metrics/latest?service_id={demo_context['service_id']}&limit=3", headers=demo_context["headers"]).json()
    assert len(latest) == 3
    assert latest[-1]["id"] == res[-1]["metric"]["id"]
    assert latest[-1]["timestamp"].endswith("Z")


def test_anomaly_creates_alert_and_incident_then_cooldown(client, clean_service, demo_context):
    svc = clean_service()
    h = demo_context["headers"]
    sid = demo_context["service_id"]
    normal = _feed(client, svc, ticks=25, seed=7, api_key=demo_context["api_key"])
    assert all(r["anomaly"] is False for r in normal)

    spike = _feed(client, svc, ticks=1, seed=8, api_key=demo_context["api_key"], latency_ms=1100.0)[0]
    assert spike["anomaly"] is True
    alerts = client.get(f"/api/alerts?service_id={sid}", headers=h).json()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["cause_type"] == "latency_degradation"
    assert a["severity"] in ("medium", "high")
    assert a["incident_id"] is not None
    assert len(a["top_reasons"]) <= 3
    assert a["top_reasons"][0]["metric"] == "latency_ms"
    assert a["likely_cause"] and a["suggested_action"]
    assert "latency_ms" in a["metric_snapshot"]

    detail = client.get(f"/api/incidents/{a['incident_id']}", headers=h).json()
    assert detail["incident"]["status"] == "open"
    assert detail["incident"]["alert_count"] == 1
    assert len(detail["alerts"]) == 1

    spike2 = _feed(client, svc, ticks=1, seed=9, api_key=demo_context["api_key"], latency_ms=1200.0)[0]
    assert len(client.get(f"/api/alerts?service_id={sid}", headers=h).json()) == 1
    assert spike2["anomaly"] is False

    ack = client.post(f"/api/incidents/{a['incident_id']}/ack", headers=h).json()
    assert ack["status"] == "ack"
    res = client.post(f"/api/incidents/{a['incident_id']}/resolve", headers=h).json()
    assert res["status"] == "resolved" and res["resolved_at"] is not None


def test_auto_resolve_after_quiet_period(client, clean_service, demo_context):
    from datetime import timedelta
    from app.services import pipeline
    from app.utils import utcnow

    svc = clean_service()
    sid = demo_context["service_id"]
    h = demo_context["headers"]
    rng = random.Random(21)
    t0 = utcnow() - timedelta(minutes=10)

    def point(i, latency=120.0):
        return {
            "service_name": svc,
            "timestamp": t0 + timedelta(seconds=3 * i),
            "requests": int(rng.gauss(50, 3)),
            "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
            "latency_ms": max(10.0, rng.gauss(latency, 6)),
            "cpu_pct": max(5.0, rng.gauss(42, 3)),
            "memory_pct": max(5.0, rng.gauss(55, 2)),
        }

    i = 0
    for _ in range(25):
        pipeline.ingest(point(i), service_id=sid)
        i += 1
    pipeline.ingest(point(i, latency=1100.0), service_id=sid)
    i += 1
    inc = client.get(f"/api/incidents?service_id={sid}", headers=h).json()
    assert len(inc) == 1 and inc[0]["status"] == "open"

    for _ in range(42):
        pipeline.ingest(point(i), service_id=sid)
        i += 1
    inc = client.get(f"/api/incidents?service_id={sid}", headers=h).json()
    assert inc[0]["status"] == "resolved"
    assert inc[0]["resolved_at"] is not None


def test_simulate_endpoints(client, demo_context):
    h = demo_context["headers"]
    sid = demo_context["service_id"]
    st = client.get(f"/api/simulate/status?service_id={sid}", headers=h).json()
    assert "injection_types" in st and len(st["injection_types"]) == 6

    r = client.post("/api/simulate/start", json={"service_id": sid, "seed": 1}, headers=h)
    assert r.status_code == 200 and r.json()["running"] is True
    bad = client.post("/api/simulate/inject", json={"service_id": sid, "type": "nope"}, headers=h)
    assert bad.status_code == 400
    ok = client.post("/api/simulate/inject", json={"service_id": sid, "type": "cpu_spike", "duration_s": 6}, headers=h)
    assert ok.status_code == 200
    assert any(a["type"] == "cpu_spike" for a in ok.json()["active_injections"])
    r = client.post("/api/simulate/stop", json={"service_id": sid}, headers=h)
    assert r.json()["running"] is False
    assert client.post("/api/simulate/inject", json={"service_id": sid, "type": "cpu_spike"}, headers=h).status_code == 409


def test_eval_harness_detects_all_windows(client, clean_service, demo_context):
    clean_service()
    h = demo_context["headers"]
    sid = demo_context["service_id"]
    r = client.post("/api/eval/run", json={"seed": 1234, "service_id": sid}, headers=h)
    assert r.status_code == 200, r.text
    run = r.json()
    res = run["results"]
    s = res["summary"]
    assert s["windows"] == 4
    assert s["detected"] == 4
    assert s["recall"] == 1.0
    assert s["false_alerts"] == 0
    assert res["duration_s"] == 540.0
    kinds = [w["type"] for w in res["windows"]]
    assert kinds == ["latency_spike", "error_burst", "traffic_surge", "cpu_spike"]

    runs = client.get(f"/api/eval/runs?project_id={demo_context['project_id']}", headers=h).json()
    assert runs and runs[0]["id"] == run["id"]

    # eval data is in the same service now; but alerts endpoint is scoped/authorized.
    # check auth required
    assert client.get(f"/api/alerts?service_id={sid}").status_code in (401, 403)


def test_clean_baseline_prevents_masking_by_prior_scenario(client, clean_service, demo_context):
    import random
    from datetime import timedelta
    from app.services import pipeline
    from app.services.simulator import apply_injection, gen_normal
    from app.utils import utcnow

    svc = clean_service()
    sid = demo_context["service_id"]
    rng = random.Random(31)
    t0 = utcnow() - timedelta(minutes=15)

    def point(i, inj=None):
        p = gen_normal(rng)
        if inj:
            apply_injection(p, inj, rng)
        p.update({"service_name": svc, "timestamp": t0 + timedelta(seconds=3 * i)})
        return p

    i = 0
    for _ in range(40):
        pipeline.ingest(point(i), service_id=sid)
        i += 1

    surge_alert = None
    for _ in range(15):
        r = pipeline.ingest(point(i, "traffic_surge"), service_id=sid)
        i += 1
        if r["alert"] and surge_alert is None:
            surge_alert = r["alert"]
    assert surge_alert is not None and surge_alert["cause_type"] == "traffic_surge"

    for _ in range(5):
        r = pipeline.ingest(point(i), service_id=sid)
        i += 1
        assert r["alert"] is None
    r = pipeline.ingest(point(i, "cpu_spike"), service_id=sid)
    assert r["alert"] is not None, "cpu_spike was masked by the previous traffic_surge"
