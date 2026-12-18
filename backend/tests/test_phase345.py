import random


def _login(client, email="admin@sentinel.local", password="admin123"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()


def _feed(client, api_key, n=30):
    rng = random.Random(11)
    for i in range(n):
        p = {
            "requests": int(rng.gauss(50, 4)),
            "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
            "latency_ms": 900.0 if i >= 25 else max(10.0, rng.gauss(120, 6)),
            "cpu_pct": max(5.0, rng.gauss(42, 3)),
            "memory_pct": max(5.0, rng.gauss(55, 2)),
            "namespace": "default",
            "pod_name": "auth-api-abc123",
            "node_name": "node-1",
            "cluster": "demo-cluster",
            "trace_id": "trace-1" if i >= 25 else None,
            "request_id": "req-1" if i >= 25 else None,
        }
        r = client.post("/api/metrics", json=p, headers={"X-API-Key": api_key})
        assert r.status_code == 201


def test_logs_traces_k8s_context_and_correlation(client, demo_context):
    auth = _login(client)
    h = {"Authorization": f"Bearer {auth['access_token']}"}
    sid = demo_context["service_id"]
    pid = demo_context["project_id"]

    # ingest logs/traces
    lr = client.post("/api/logs", json={
        "service_name": "auth-api", "level": "error", "message": "DB timeout while handling request",
        "trace_id": "trace-1", "request_id": "req-1", "namespace": "default", "pod_name": "auth-api-abc123"
    }, headers=h)
    assert lr.status_code == 201
    tr = client.post("/api/traces", json={
        "service_name": "auth-api", "trace_id": "trace-1", "span_id": "s1", "name": "GET /login",
        "status": "error", "duration_ms": 950, "request_id": "req-1"
    }, headers=h)
    assert tr.status_code == 201

    _feed(client, demo_context["api_key"], n=30)

    alerts = client.get(f"/api/alerts?service_id={sid}", headers=h).json()
    assert len(alerts) >= 1
    a = alerts[0]
    assert a["pod_name"] == "auth-api-abc123"
    assert a["namespace"] == "default"

    detail = client.get(f"/api/incidents/{a['incident_id']}", headers=h).json()
    assert detail["incident"]["pod_name"] == "auth-api-abc123"
    assert "correlation" in detail
    assert detail["correlation"]["pod_context"]["pod_name"] == "auth-api-abc123"
    assert isinstance(detail["logs"], list)
    assert isinstance(detail["traces"], list)

    # k8s overview
    ov = client.get(f"/api/projects/{pid}/k8s/overview", headers=h)
    assert ov.status_code == 200
    assert any(s["service_name"] == "auth-api" for s in ov.json()["services"])


def test_dependencies_health_feedback(client, demo_context):
    auth = _login(client)
    h = {"Authorization": f"Bearer {auth['access_token']}"}
    org_id = demo_context["org_id"]
    pid = demo_context["project_id"]
    sid = demo_context["service_id"]

    # create another service and dependency
    s2 = client.post(f"/api/projects/{pid}/services", json={"name": "db"}, headers=h)
    assert s2.status_code == 201
    s2id = s2.json()["id"]
    dep = client.post(f"/api/projects/{pid}/dependencies", json={"source_service_id": sid, "target_service_id": s2id, "kind": "sql"}, headers=h)
    assert dep.status_code == 201
    deps = client.get(f"/api/projects/{pid}/dependencies", headers=h).json()
    assert len(deps) >= 1

    # health signal
    hs = client.post(f"/api/services/{sid}/health-signals", json={"signal_type": "oom_killed", "pod_name": "auth-api-abc123", "namespace": "default", "value": 1, "details": {"reason": "OOMKilled"}}, headers=h)
    assert hs.status_code == 201
    hs_list = client.get(f"/api/services/{sid}/health-signals", headers=h).json()
    assert len(hs_list) >= 1

    # create incident and feedback
    _feed(client, demo_context["api_key"], n=30)
    alerts = client.get(f"/api/alerts?service_id={sid}", headers=h).json()
    iid = alerts[0]["incident_id"]
    fb = client.post(f"/api/incidents/{iid}/feedback", json={"helpful": True, "correct_cause": True, "notes": "Matched CPU saturation"}, headers=h)
    assert fb.status_code == 201


def test_prometheus_export_ingest_k8s_discovery_and_scaling(client, demo_context):
    auth = _login(client)
    h = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = demo_context["project_id"]
    sid = demo_context["service_id"]
    api_key = demo_context["api_key"]

    # Prometheus / K8s sample ingestion via API key
    pr = client.post(
        "/api/k8s/prometheus/ingest",
        json={
            "samples": [
                {
                    "service_name": "auth-api",
                    "namespace": "production",
                    "pod_name": "auth-api-k8s-pod-1",
                    "node_name": "node-east-1a",
                    "cluster": "eks-prod",
                    "requests": 95,
                    "error_rate_pct": 1.2,
                    "latency_ms": 220.0,
                    "cpu_pct": 88.5,
                    "memory_pct": 64.0,
                }
            ]
        },
        headers={"X-API-Key": api_key},
    )
    assert pr.status_code == 201
    assert pr.json()["ingested"] == 1

    # K8s health signal via API key
    hs = client.post(
        "/api/k8s/health-signals",
        json={
            "signal_type": "cpu_throttling",
            "pod_name": "auth-api-k8s-pod-1",
            "namespace": "production",
            "cluster": "eks-prod",
            "value": 88.5,
            "details": {"throttled_pct": 45},
        },
        headers={"X-API-Key": api_key},
    )
    assert hs.status_code == 201

    # Prometheus scrape endpoint
    prom_res = client.get("/metrics")
    assert prom_res.status_code == 200
    assert "sentinel_up 1" in prom_res.text
    assert 'sentinel_service_cpu_pct{service="auth-api"' in prom_res.text

    # K8s pod discovery & scaling suggestions
    pods_res = client.get(f"/api/projects/{pid}/k8s/pods", headers=h)
    assert pods_res.status_code == 200
    pods_data = pods_res.json()
    assert any(p["pod_name"] == "auth-api-k8s-pod-1" for p in pods_data["pods"])
    assert "production" in pods_data["summary"]["namespaces"]

    scale_res = client.get(f"/api/projects/{pid}/k8s/scaling", headers=h)
    assert scale_res.status_code == 200
    suggestions = scale_res.json()["suggestions"]
    svc_sug = next(s for s in suggestions if s["service_id"] == sid)
    assert svc_sug["action"] in ("scale_out", "increase_memory_and_restart", "stabilize_replicas")
    assert svc_sug["kubectl_command"]


def test_phase4_batch_patterns_and_trace_waterfall(client, demo_context):
    auth = _login(client)
    h = {"Authorization": f"Bearer {auth['access_token']}"}
    sid = demo_context["service_id"]
    api_key = demo_context["api_key"]

    # Batch logs with variable IDs to verify error-pattern clustering
    lb = client.post(
        "/api/logs/batch",
        json={
            "items": [
                {
                    "level": "error",
                    "message": "DB query timeout after 920ms for user 550e8400-e29b-41d4-a716-446655440000",
                    "trace_id": "tr-wf-101",
                    "request_id": "req-wf-1",
                    "pod_name": "auth-api-k8s-pod-1",
                },
                {
                    "level": "error",
                    "message": "DB query timeout after 1050ms for user 123e4567-e89b-12d3-a456-426614174000",
                    "trace_id": "tr-wf-101",
                    "request_id": "req-wf-1",
                    "pod_name": "auth-api-k8s-pod-1",
                },
            ]
        },
        headers={"X-API-Key": api_key},
    )
    assert lb.status_code == 201
    assert lb.json()["ingested"] == 2

    pats = client.get(f"/api/logs/patterns?service_id={sid}", headers=h)
    assert pats.status_code == 200
    assert any(p["count"] >= 2 and "<uuid>" in p["signature"] for p in pats.json())

    # Batch trace spans for waterfall
    tb = client.post(
        "/api/traces/batch",
        json={
            "items": [
                {
                    "trace_id": "tr-wf-101",
                    "span_id": "sp-root",
                    "name": "HTTP POST /v1/auth/verify",
                    "status": "error",
                    "duration_ms": 980.0,
                    "request_id": "req-wf-1",
                    "attributes": {"offset_ms": 0},
                },
                {
                    "trace_id": "tr-wf-101",
                    "span_id": "sp-db",
                    "parent_span_id": "sp-root",
                    "name": "postgres.SELECT users",
                    "status": "error",
                    "duration_ms": 840.0,
                    "request_id": "req-wf-1",
                    "attributes": {"offset_ms": 90},
                },
            ]
        },
        headers={"X-API-Key": api_key},
    )
    assert tb.status_code == 201
    assert tb.json()["ingested"] == 2

    sums = client.get(f"/api/traces/summaries?service_id={sid}&status=error", headers=h)
    assert sums.status_code == 200
    assert any(t["trace_id"] == "tr-wf-101" and t["span_count"] == 2 for t in sums.json())

    wf = client.get("/api/traces/tr-wf-101", headers=h)
    assert wf.status_code == 200
    data = wf.json()
    assert data["span_count"] == 2
    assert data["error_count"] == 2
    assert data["bottleneck_span"]["name"] == "postgres.SELECT users"
    assert data["spans"][1]["depth"] == 1
    assert len(data["logs"]) >= 2

    # Demo telemetry burst endpoint
    burst = client.post("/api/simulate/telemetry-burst", json={"service_id": sid, "type": "cpu_spike"}, headers=h)
    assert burst.status_code == 200
    assert burst.json()["traces"] >= 1


def test_phase5_topology_multihop_causal_rca_and_feedback(client, demo_context):
    auth = _login(client)
    h = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = demo_context["project_id"]
    sid = demo_context["service_id"]

    # Cascade simulation creates 3-tier chain (api-gateway -> auth-api -> user-db) + incidents
    cas = client.post("/api/simulate/cascade", json={"service_id": sid, "seed": 404}, headers=h)
    assert cas.status_code == 200, cas.text
    cas_data = cas.json()
    assert cas_data["chain"] == ["api-gateway", "auth-api", "user-db"]

    # Topology graph includes nodes, edges, causal chains & feedback stats
    topo = client.get(f"/api/projects/{pid}/topology", headers=h)
    assert topo.status_code == 200
    tdata = topo.json()
    node_names = {n["service_name"] for n in tdata["nodes"]}
    assert {"api-gateway", "auth-api", "user-db"}.issubset(node_names)
    assert len(tdata["edges"]) >= 2

    # Check multi-hop blast radius & confidence breakdown on api-gateway incident
    gw_inc_id = cas_data["incidents"].get("api-gateway")
    if gw_inc_id:
        detail = client.get(f"/api/incidents/{gw_inc_id}", headers=h).json()
        corr = detail["correlation"]
        assert "user-db" in corr["blast_radius_services"]
        assert isinstance(corr.get("confidence_breakdown"), list)

    # Check feedback listing + project feedback stats
    db_inc_id = cas_data["incidents"].get("user-db") or cas_data["incidents"].get("auth-api")
    if db_inc_id:
        fb = client.post(
            f"/api/incidents/{db_inc_id}/feedback",
            json={"helpful": True, "correct_cause": True, "notes": "Confirmed root cause"},
            headers=h,
        )
        assert fb.status_code == 201
        fb_list = client.get(f"/api/incidents/{db_inc_id}/feedback", headers=h)
        assert fb_list.status_code == 200 and len(fb_list.json()) >= 1

    stats = client.get(f"/api/projects/{pid}/rca/feedback-stats", headers=h)
    assert stats.status_code == 200
    assert stats.json()["total"] >= 1


