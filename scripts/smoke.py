#!/usr/bin/env python3
"""End-to-end API smoke test against a running backend (default http://127.0.0.1:8000).

Covers Phase 2 basics: auth, tenant-scoped reads, API-key ingestion, incident lifecycle, eval.
Run with:
    backend/.venv/bin/python scripts/smoke.py
"""
import json
import random
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def call(method, path, body=None, token=None, api_key=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if api_key:
        headers["X-API-Key"] = api_key
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.status, json.loads(res.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(cond, msg):
    if not cond:
        print(f"  FAIL: {msg}")
        sys.exit(1)
    print(f"  ok: {msg}")


print(f"Smoke test against {BASE}")

status, health = call("GET", "/health")
check(status == 200 and health["status"] == "ok", "GET /health -> ok")

# login demo admin
status, auth = call("POST", "/api/auth/login", {"email": "admin@sentinel.local", "password": "admin123"})
check(status == 200 and auth.get("access_token"), "admin login works")
token = auth["access_token"]

status, me = call("GET", "/api/auth/me", token=token)
check(status == 200 and me["user"]["email"] == "admin@sentinel.local", "GET /api/auth/me works")

status, orgs = call("GET", "/api/orgs", token=token)
check(status == 200 and len(orgs) >= 1, "org list works")
org_id = orgs[0]["id"]
status, projects = call("GET", f"/api/orgs/{org_id}/projects", token=token)
project_id = projects[0]["id"]
status, services = call("GET", f"/api/projects/{project_id}/services", token=token)
svc = next(s for s in services if s["name"] == "auth-api")
service_id = svc["id"]
check(status == 200 and service_id, "project/service discovery works")

# create API key for ingestion
status, key = call("POST", f"/api/projects/{project_id}/services/{service_id}/api-keys", {"name": "smoke-key"}, token=token)
check(status == 201 and key.get("key", "").startswith("sk_"), "API key created")
api_key = key["key"]

rng = random.Random(7)

def point(latency=120.0, **over):
    p = {
        "service_name": "auth-api",
        "requests": int(rng.gauss(50, 4)),
        "error_rate_pct": max(0.0, rng.gauss(1.0, 0.2)),
        "latency_ms": max(10.0, rng.gauss(latency, 6)),
        "cpu_pct": max(5.0, rng.gauss(42, 3)),
        "memory_pct": max(5.0, rng.gauss(55, 2)),
    }
    p.update(over)
    return p

# ingest with API key
for _ in range(25):
    status, res = call("POST", "/api/metrics", point(), api_key=api_key)
    check(status == 201, "POST /api/metrics (api key) -> 201") if _ == 0 else None
    assert res["anomaly"] is False

status, res = call("POST", "/api/metrics", point(latency=1100.0, requests=52, cpu_pct=42.0, memory_pct=55.0), api_key=api_key)
check(status == 201 and res["anomaly"] is True, "latency spike flagged as anomaly")

status, alerts = call("GET", f"/api/alerts?service_id={service_id}", token=token)
check(status == 200 and len(alerts) >= 1, "alerts listed for tenant service")
a = alerts[0]
check(a["cause_type"] == "latency_degradation", f"cause classified as latency_degradation ({a['cause_type']})")
check(a["incident_id"] is not None, "alert linked to incident")

status, detail = call("GET", f"/api/incidents/{a['incident_id']}", token=token)
check(status == 200 and detail["incident"]["status"] in ("open", "ack", "resolved"), "incident detail accessible")

status, inc = call("POST", f"/api/incidents/{a['incident_id']}/ack", token=token)
check(status == 200 and inc["status"] == "ack", "incident ack works")
status, inc = call("POST", f"/api/incidents/{a['incident_id']}/resolve", token=token)
check(status == 200 and inc["status"] == "resolved", "incident resolve works")

# tenant scoping: no token -> unauthorized
status, _ = call("GET", f"/api/alerts?service_id={service_id}")
check(status in (401, 403), "unauthenticated alerts read blocked")

# eval
status, run = call("POST", "/api/eval/run", {"seed": 1234, "service_id": service_id}, token=token)
s = run["results"]["summary"]
check(status == 200 and s["detected"] == s["windows"] == 4, "eval detects 4/4 windows")
check(s["false_alerts"] == 0, "eval reports 0 false alerts")

# cleanup: revoke key
status, revoked = call("POST", f"/api/projects/{project_id}/api-keys/{key['id']}/revoke", token=token)
check(status == 200 and revoked.get("revoked_at"), "API key revoked")

print("Smoke test passed.")
