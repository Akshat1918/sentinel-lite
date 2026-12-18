from app.utils import utcnow


def _login(client, email="admin@sentinel.local", password="admin123"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_signup_login_reset_flow(client):
    # signup creates tenant
    r = client.post("/api/auth/signup", json={"name": "New", "email": "new@example.com", "password": "secret123", "org_name": "New Org"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "new@example.com"

    # reset request/confirm
    req = client.post("/api/auth/password-reset/request", json={"email": "new@example.com"})
    assert req.status_code == 200
    reset_token = req.json()["reset_token"]
    assert reset_token
    conf = client.post("/api/auth/password-reset/confirm", json={"token": reset_token, "new_password": "secret456"})
    assert conf.status_code == 200
    bad = client.post("/api/auth/login", json={"email": "new@example.com", "password": "secret123"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "new@example.com", "password": "secret456"})
    assert ok.status_code == 200


def test_rbac_and_tenant_isolation(client, demo_context):
    admin = demo_context["headers"]
    org_id = demo_context["org_id"]
    project_id = demo_context["project_id"]
    service_id = demo_context["service_id"]

    # create viewer
    r = client.post(f"/api/orgs/{org_id}/members", json={"email": "viewer@example.com", "role": "viewer", "name": "Viewer"}, headers=admin)
    assert r.status_code == 201
    # set password via reset flow
    tok = client.post("/api/auth/password-reset/request", json={"email": "viewer@example.com"}).json()["reset_token"]
    client.post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "viewer123"})
    viewer_login = _login(client, "viewer@example.com", "viewer123")
    vh = {"Authorization": f"Bearer {viewer_login['access_token']}"}

    # viewer can read but cannot control
    assert client.get(f"/api/metrics/latest?service_id={service_id}&limit=1", headers=vh).status_code == 200
    assert client.post("/api/simulate/start", json={"service_id": service_id}, headers=vh).status_code == 403
    assert client.post(f"/api/projects/{project_id}/services/{service_id}/api-keys", json={"name": "x"}, headers=vh).status_code == 403

    # create a second org/project/service via signup; viewer/admin of first org must not see it
    other = client.post("/api/auth/signup", json={"name": "Other", "email": "other@example.com", "password": "other123", "org_name": "Other Org"}).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}
    other_org = client.get("/api/orgs", headers=oh).json()[0]["id"]
    other_project = client.get(f"/api/orgs/{other_org}/projects", headers=oh).json()[0]["id"]
    other_service = client.get(f"/api/projects/{other_project}/services", headers=oh).json()[0]["id"]

    # first-org viewer cannot read other service
    assert client.get(f"/api/metrics/latest?service_id={other_service}&limit=1", headers=vh).status_code == 404
    assert client.get(f"/api/alerts?service_id={other_service}", headers=vh).status_code == 404


def test_api_key_ingestion_and_settings(client, demo_context):
    admin = demo_context["headers"]
    project_id = demo_context["project_id"]
    service_id = demo_context["service_id"]

    # settings update
    s = client.get(f"/api/projects/{project_id}/settings", headers=admin).json()
    s["cooldown_seconds"] = 30
    upd = client.put(f"/api/projects/{project_id}/settings", json=s, headers=admin)
    assert upd.status_code == 200
    assert upd.json()["cooldown_seconds"] == 30

    # create key and ingest
    k = client.post(f"/api/projects/{project_id}/services/{service_id}/api-keys", json={"name": "test-key"}, headers=admin).json()
    assert k["key"].startswith("sk_")
    r = client.post("/api/metrics", json={
        "requests": 50, "error_rate_pct": 1.0, "latency_ms": 120.0, "cpu_pct": 40.0, "memory_pct": 50.0
    }, headers={"X-API-Key": k["key"]})
    assert r.status_code == 201
    # revoke
    rev = client.post(f"/api/projects/{project_id}/api-keys/{k['id']}/revoke", headers=admin)
    assert rev.status_code == 200 and rev.json()["revoked_at"]
    r2 = client.post("/api/metrics", json={
        "requests": 50, "error_rate_pct": 1.0, "latency_ms": 120.0, "cpu_pct": 40.0, "memory_pct": 50.0
    }, headers={"X-API-Key": k["key"]})
    assert r2.status_code == 401


def test_interactive_demo_member_permissions(client, demo_context):
    demo_login = _login(client, "demo@sentinel.local", "demo1234")
    dh = {"Authorization": f"Bearer {demo_login['access_token']}"}
    pid = demo_context["project_id"]
    sid = demo_context["service_id"]

    # Member can read metrics and trigger simulations/bursts
    assert client.get(f"/api/metrics/latest?service_id={sid}&limit=1", headers=dh).status_code == 200
    assert client.post("/api/simulate/telemetry-burst", json={"service_id": sid, "type": "latency_spike"}, headers=dh).status_code == 200

    # Member cannot list/create API keys or edit project settings (admin-only)
    assert client.get(f"/api/projects/{pid}/api-keys", headers=dh).status_code == 403
    assert client.post(f"/api/projects/{pid}/services/{sid}/api-keys", json={"name": "nope"}, headers=dh).status_code == 403

    # Eval with project_id runs on isolated eval-sim without clearing auth-api
    ev = client.post("/api/eval/run", json={"project_id": pid, "seed": 1234}, headers=dh)
    assert ev.status_code == 200
    assert ev.json()["results"]["service"] == "eval-sim"
    assert ev.json()["results"]["summary"]["detected"] == 4

    # Production reset-token protection when SENTINEL_EXPOSE_RESET_TOKEN=0
    import os
    prev = os.environ.get("SENTINEL_EXPOSE_RESET_TOKEN")
    os.environ["SENTINEL_EXPOSE_RESET_TOKEN"] = "0"
    try:
        rr = client.post("/api/auth/password-reset/request", json={"email": "admin@sentinel.local"})
        assert rr.status_code == 200
        assert rr.json()["reset_token"] is None
    finally:
        if prev is None:
            os.environ.pop("SENTINEL_EXPOSE_RESET_TOKEN", None)
        else:
            os.environ["SENTINEL_EXPOSE_RESET_TOKEN"] = prev
