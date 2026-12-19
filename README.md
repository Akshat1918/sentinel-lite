# SentinelLite

**Real-time anomaly detection, Kubernetes monitoring, log/trace correlation, and root-cause analysis (RCA) in one lightweight console.**

**Live Demo:** https://sentinel-lite-oo6b.onrender.com/ *(click **Open Interactive Live Demo** to monitor & test simulations, or **Sign up** free to generate custom API keys for your own app)*

Most monitoring tools tell you *that* something broke (`"CPU high"`). **SentinelLite** connects your **metrics, Kubernetes pods, structured logs, distributed traces, and service dependencies** to tell you **what broke, why it happened, what else it affects, and what to do next.**

---

## Screenshots

### Desktop View

| Overview & Live Telemetry | Service Map & Distributed RCA |
|---|---|
| ![Overview Dashboard](docs/screenshots/live-dashboard.png) | ![Service Map and RCA](docs/screenshots/service-map-rca.png) |

| Kubernetes Pods & Scaling | Logs & Trace Waterfall |
|---|---|
| ![Kubernetes Dashboard](docs/screenshots/k8s-dashboard.png) | ![Logs and Trace Waterfall](docs/screenshots/logs-traces-waterfall.png) |

### Mobile View (`390×844` Responsive)

| Overview | Slide-Over Drawer | Service Map & RCA | Kubernetes Pods |
|---|---|---|---|
| <img src="docs/screenshots/mobile-overview.png" width="200" alt="Mobile Overview Dashboard" /> | <img src="docs/screenshots/mobile-drawer.png" width="200" alt="Mobile Navigation Drawer" /> | <img src="docs/screenshots/mobile-topology.png" width="200" alt="Mobile Service Map and RCA" /> | <img src="docs/screenshots/mobile-k8s.png" width="200" alt="Mobile Kubernetes Dashboard" /> |

---

## Key Features

### 1. Real-Time Anomaly Detection & Incident Engine
- **Hybrid detection:** Combines rolling **z-score / EWMA statistical checks** with a self-training **Isolation Forest** ML model.
- **Instant warm-start baselines:** Automatically seeds 25 normal baseline ticks on fresh demo startup (`SENTINEL_AUTOSTART=1`) while excluding anomalous ticks from the rolling baseline so spikes don't mask follow-up failures.
- **Noise reduction:** Groups repeated alerts by `(service, cause_type)` into a single incident with a 60s cooldown, snapshot deduplication, and automatic resolution after 2 minutes of normal traffic.
- **Live streaming & interactive charts:** Streams updates over `WS /ws/live` with polling fallback, inline stat-strip sparklines, synchronized hover crosshairs across all 6 metric charts, selectable chart windows (`30` / `60` / `120` pts), **Pause / Resume** stream controls, and a dual **Alerts | Incidents** feed with search and status/severity filters.
- **Contextual `? Guide` Drawer:** Built-in Operations Guide displaying live service health summaries, per-tab walkthroughs, 1-click demo triggers, and FAQs without requiring external LLM API keys.
- **Responsive Desktop & Mobile UI:** Unified `Org → Project → Service` workspace hierarchy tree switcher, custom pulse brand emblem, account footer card, slide-over mobile navigation drawer with scrollable quick-nav pills, compact `2×3` mobile KPI strip, touch-scrollable topology & tables, and zero horizontal overflow across all tabs.

### 2. Multi-Tenant Auth & RBAC
- **Organizations → Projects → Services** hierarchy with strict tenant isolation.
- **JWT authentication**, password reset tokens, **RBAC** (`admin`, `member`, `viewer`), per-service **API keys** (`X-API-Key`), configurable detection thresholds, and an admin **Audit Log**.

### 3. Kubernetes & Scaling
- **Cluster & pod discovery:** Tracks clusters, namespaces, nodes, and pods with live CPU, memory, latency, error rate, and pod status (`healthy`, `degraded`, `critical`).
- **Pod health signals:** Tracks container `restart`, `oom_killed`, `cpu_throttling`, and `pod_down` events.
- **Automated scaling advice:** Generates replica & resource-limit recommendations with copyable `kubectl` commands and HPA v2 YAML manifests.
- **Prometheus ready:** Exposes `GET /metrics` in Prometheus text format and supports `POST /api/k8s/prometheus/ingest` + live PromQL sync.
- **Deployment ready:** Includes Dockerfiles, `docker-compose.yml`, raw Kubernetes/Kustomize manifests (`deploy/k8s/`), and a Helm chart (`deploy/helm/sentinel-lite/`).

### 4. Logs, Error Patterns & Trace Waterfalls
- **Structured log explorer:** Search and filter logs by keyword, level (`error`, `warn`, `info`), pod, or `trace_id`.
- **Auto error clustering:** Normalizes UUIDs, IPs, hex tokens, and numbers to group repeated error messages into patterns.
- **Distributed trace waterfall:** Visualizes nested parent-child spans, highlights **error spans** and the **slowest bottleneck span**, and links correlated logs on the same `trace_id`.

### 5. Service Dependency Map & Distributed RCA
- **Interactive topology graph:** Displays upstream/downstream dependencies (`http`, `sql`, `grpc`, `cache`), dims unrelated nodes on hover to highlight active dependency paths, and updates live as cascades propagate.
- **Multi-hop causal RCA:** Walks upstream dependencies to distinguish origin failures from downstream symptoms and computes transitive **blast radius**.
- **Confidence breakdown & playbooks:** Explains *why* an RCA confidence score was assigned and provides interactive triage checklists + an operator feedback loop.

---

## Quick Start

### Option A — Run Locally (Python 3.12 + Node 20+)

```bash
# 1. Start the backend (http://127.0.0.1:8000)
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000

# 2. Start the frontend (http://localhost:5173) in a new terminal
cd frontend
npm install
npm run dev
```

Or use the helper scripts from the `sentinel-lite/` root:
```bash
./scripts/run_backend.sh
./scripts/run_frontend.sh
```

Open **http://localhost:5173** and click **Open Interactive Live Demo**, **Sign up** for a new workspace, or sign in with the admin credentials configured via `SENTINEL_ADMIN_EMAIL` and `SENTINEL_ADMIN_PASSWORD` environment variables.

---

### Option B — Try the Live Demo (Already Deployed)

No setup required — open the live hosted instance directly:
- **URL:** https://sentinel-lite-oo6b.onrender.com/
- Click **Open Interactive Live Demo** to watch live metrics, run anomaly & cascade simulations, and explore Kubernetes, Logs, Traces, and RCA right away.
- Want custom API keys (`X-API-Key`) for your own service? Click **Sign up** to create your own free workspace.
- *(Hosted on Render Free Tier: if the instance was sleeping after inactivity, the first page load takes ~30–50s to wake up and automatically warm-seeds 25 baseline ticks on startup.)*

---

### Option C — Docker Compose (Backend + Frontend + Prometheus)

```bash
docker compose up --build
```
- Dashboard: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- Prometheus: `http://localhost:9090`

---

### Option D — Kubernetes / Helm

```bash
# Raw manifests (Kustomize)
kubectl apply -k deploy/k8s/

# Or Helm chart
helm upgrade --install sentinel-lite deploy/helm/sentinel-lite \
  --namespace sentinel-lite --create-namespace \
  --set backend.secret.jwtSecret="replace-with-strong-secret" \
  --set backend.secret.adminPassword="replace-with-strong-password"
```

> **Security note:** Before deploying publicly or to production, always override `SENTINEL_SECRET_KEY` / `SENTINEL_JWT_SECRET` and `SENTINEL_ADMIN_PASSWORD`.

<details>
<summary>Self-Host a Fork on Render (Optional — only if deploying your own copy)</summary>

1. **Fork** `Akshat1918/sentinel-lite` to your own GitHub account.
2. In [Render Dashboard](https://dashboard.render.com/), choose **New → Blueprint** and connect **your fork** (Render reads `render.yaml` and the root `Dockerfile`).
3. Set `SENTINEL_ADMIN_PASSWORD` in Render's **Environment** settings (`render.yaml` leaves `sync: false` so no password is stored in Git) and click **Apply**.

</details>

---

## Monitor Your Own Application (Real Data)

The built-in simulator runs for easy demos, **but SentinelLite is built for real telemetry**. *(Note: clicking **Open Interactive Live Demo** signs you in with a `member` role for live monitoring and simulations; to generate custom API keys, click **Sign up** to create your own free workspace as `admin`.)*

1. Open **Settings & Admin** in the UI.
2. Create a **Service** (e.g. `checkout-api`) and generate an **API Key** (`sk_...`).
3. Send telemetry from your app or agent using the `X-API-Key` header:

```bash
# 1. Send a metric point (every 3s or your scrape interval)
curl -X POST http://127.0.0.1:8000/api/metrics \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_SERVICE_API_KEY" \
  -d '{
    "requests": 64,
    "error_rate_pct": 0.8,
    "latency_ms": 115,
    "cpu_pct": 44,
    "memory_pct": 58,
    "cluster": "eks-prod",
    "namespace": "production",
    "pod_name": "checkout-api-7b9f-xk2p",
    "node_name": "node-1",
    "trace_id": "tr-101"
  }'

# 2. Send a structured log
curl -X POST http://127.0.0.1:8000/api/logs \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_SERVICE_API_KEY" \
  -d '{
    "level": "error",
    "message": "Database pool timeout after 920ms",
    "trace_id": "tr-101",
    "namespace": "production",
    "pod_name": "checkout-api-7b9f-xk2p"
  }'

# 3. Send trace spans
curl -X POST http://127.0.0.1:8000/api/traces/batch \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_SERVICE_API_KEY" \
  -d '{
    "items": [
      {"trace_id": "tr-101", "span_id": "s1", "name": "POST /checkout", "status": "error", "duration_ms": 950},
      {"trace_id": "tr-101", "span_id": "s2", "parent_span_id": "s1", "name": "postgres.INSERT orders", "status": "error", "duration_ms": 880, "attributes": {"offset_ms": 40}}
    ]
  }'

# 4. Send a Kubernetes pod health signal
curl -X POST http://127.0.0.1:8000/api/k8s/health-signals \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_SERVICE_API_KEY" \
  -d '{"signal_type": "cpu_throttling", "pod_name": "checkout-api-7b9f-xk2p", "namespace": "production", "value": 92}'
```

---

## Try the Demo in 2 Minutes

1. **Overview & Incidents:** Click **Open Interactive Live Demo** on the login screen (or sign in) to watch live metrics stream every 3 seconds with inline sparklines, synchronized hover crosshairs, `30 / 60 / 120 pts` views, and **Pause / Resume**.
2. **Simulator & Eval (No Wait Required):** Startup automatically warm-seeds 25 baseline ticks, so open **Simulator & Eval** (or click **`? Guide`** in the header) right away and inject **Latency spike**, **Error burst**, **Traffic surge**, **CPU spike**, or **Memory spike** (space injections ~60s apart for distinct incidents).
3. **Inspect Incident:** Switch or filter in the **Alerts | Incidents** feed and click an item to explore **Diagnosis & Playbook**, **Logs & Traces**, and **K8s & Blast Radius**.
4. **Service Map & RCA:** Hover over nodes to isolate upstream/downstream edges, or click **Simulate Multi-Service Cascade** to watch a 3-tier failure (`api-gateway → auth-api → user-db`) propagate across the dependency graph.
5. **Run Evaluation:** Click **Run evaluation** in **Simulator & Eval** to benchmark detection precision/recall inside an isolated `eval-sim` (**Eval Sandbox**) workspace (`4/4` windows detected, `0` false alerts) without disturbing live `auth-api` metrics.

---

## How Detection & RCA Work

| Component | How it works |
|---|---|
| **Rolling Baseline** | Uses the last 20 **non-anomalous** ticks (`WINDOW_SHORT = 20`) with per-metric std floors so normal noise doesn't cause false alarms and spikes don't mask follow-up failures. |
| **Statistical Flag** | Fires if any single metric exceeds `|z| > 5.0` or at least 2 metrics exceed `|z| > 3.2`. |
| **Isolation Forest** | Trains after 60 normal ticks and refits every 100 clean points; fires when `decision_function < 0` with `≥ 2` corroborating metrics (`|z| > 2.2`). |
| **RCA Classification** | Rule-based pattern matching over signed z-scores (`latency_degradation`, `app_error_spike`, `traffic_surge`, `resource_exhaustion`, `memory_leak`, `traffic_drop`) plus cross-service upstream/downstream graph traversal. |

> **Honesty note:** Cause classification uses explainable rule-based pattern matching + dependency graph heuristics, not statistical causal inference. Evaluation metrics measure responsiveness on simulated scenarios.

---

## Project Structure

```text
sentinel-lite/
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI app, CORS, /health, /metrics, WS /ws/live
│   │   ├── models.py             # SQLAlchemy models (tenants, metrics, alerts, incidents, logs, traces, k8s, deps)
│   │   ├── routers/              # auth, admin, metrics, alerts, incidents, logs, traces, ops, simulate, eval
│   │   └── services/             # pipeline, features, decision, detector_if, rca, correlation, k8s, topology, simulator, evaluator
│   ├── tests/                    # 30 pytest tests
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.jsx               # Brand emblem, workspace tree switcher, mobile drawer, sparklines, tabs & admin
│   │   └── components/           # MetricCharts, AlertFeed, IncidentDetail, ServiceMapPanel, K8sPanel, LogsTracesPanel, SimControls, EvalCard, GuideDrawer, Icons, ToastStack
│   ├── nginx.conf.template
│   └── Dockerfile
├── deploy/
│   ├── k8s/                      # Kubernetes YAML manifests + Kustomization
│   ├── helm/sentinel-lite/       # Helm chart
│   └── prometheus/               # Prometheus scrape config
├── Dockerfile                    # Combined production image (built React UI + FastAPI)
├── render.yaml                   # Render single-service Blueprint spec
├── docker-compose.yml
└── scripts/                      # run_backend.sh, run_frontend.sh, reset.sh, smoke.py
```

---

## Future Roadmap (v2)

SentinelLite is complete as a single-instance showcase and live demo. Potential upgrades for large multi-team production deployments include:
- **Persistent Time-Series Storage & Horizontal Scale:** PostgreSQL / TimescaleDB + Redis pub/sub instead of single-file SQLite.
- **Outbound Incident Notifications:** Slack, Discord, PagerDuty, email, and generic webhooks on open/escalated/resolved incidents.
- **Native OpenTelemetry (OTLP) & Client SDKs:** Direct `/v1/traces`, `/v1/metrics`, `/v1/logs` ingestion and lightweight framework middleware.
- **Data Retention, Rollups & SLOs:** Automated TTL pruning/downsampling, seasonality-aware baselines, and SLO error-budget burn alerts.
- **Enterprise Auth & Exports:** OAuth login (GitHub / Google), ingestion rate limiting, and 1-click Markdown/PDF postmortem exports.

---

## Running Tests

```bash
# Backend unit + integration suite (30 tests)
cd backend && .venv/bin/python -m pytest -v

# Live API smoke test (with backend running on :8000)
backend/.venv/bin/python scripts/smoke.py

# Frontend production build
cd frontend && npm run build
```
