# SentinelLite

Real-time anomaly detection and root-cause analysis for API / server metrics.
Any service can POST one JSON point per tick to `POST /api/metrics`; SentinelLite
stores it, scores it with a statistical detector and an Isolation Forest, groups
alerts into incidents, attaches evidence and a rule-based RCA hypothesis with a
suggested action, and streams everything to a live React dashboard.

**Hackathon MVP scope:** single-user, in-process simulator (`auth-api`), SQLite,
and a scripted evaluation harness. See [Roadmap](#roadmap) for the phase plan.

---

## Quick start

Requirements: Python 3.12 (a `uv`-managed CPython works well), Node 20+, npm.

```bash
# 1) Backend  (http://127.0.0.1:8000)
cd backend
uv venv --python 3.12 .venv        # or: python3.12 -m venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000

# 2) Frontend (http://localhost:5173)
cd ../frontend
npm install
npm run dev
```

> **Troubleshooting:** if `uv` reports `Broken Python installation,
> platform.mac_ver() returned an empty value`, the Homebrew Python it picked is
> broken on this machine. Use the uv-managed interpreter instead:
> `uv venv --python ~/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12 .venv`.
> (The already-created `.venv` in this workspace was built that way and works.)

Open **http://localhost:5173**. The backend autostarts the simulator on
`auth-api` (3s ticks), so charts start moving immediately. The Vite dev server
proxies `/api` and `/ws` to the backend.

Convenience scripts (from the repo root):

```bash
./scripts/run_backend.sh     # starts uvicorn on :8000
./scripts/run_frontend.sh    # starts Vite on :5173
./scripts/reset.sh           # stop backend, delete SQLite DB + WAL files
```

Environment variables: `SENTINEL_DB` (SQLite path), `SENTINEL_AUTOSTART=0`
(disable simulator autostart).

Run tests: `cd backend && .venv/bin/python -m pytest -q` (21 tests).
Live API smoke test (against a running backend): `backend/.venv/bin/python scripts/smoke.py`.

---

## Demo script (≈4 minutes)

1. **Start** backend + frontend. Show the header pills: `WebSocket live`,
   `backend ok`, simulator `running · auth-api`.
2. **Warm-up:** within ~60s the statistical detector is active (20 ticks). After
   ~3 min the Isolation Forest is trained (60 ticks). The simulator card shows
   the hint; wait at least 65s after a fresh DB before injecting the first
   anomaly — the first 19 ticks are intentionally suppressed (cold start).
   (Waiting longer avoids any cooldown overlap and enables the ML detector.
   After a backend restart, pipeline state bootstraps from persisted history, so
   allow ~60s of fresh ticks before injecting as well.)
3. **Inject latency spike** → within 3s an alert appears in the feed, the
   incident opens in the incident list, charts draw a dashed marker, and the
   detail panel shows:
   - likely cause ("slow downstream dependency…"),
   - suggested action ("Check downstream dependencies and database."),
   - evidence: latency_ms value vs baseline mean, % deviation and z-score bar,
   - snapshot at alert time.
   Point out that latency is ~8× baseline while CPU/memory/traffic stay normal.
4. **Inject error burst** → cause `app_error_spike`, action "Check recent deploy
   and error logs." (Space injections ≥60s apart so each scenario gets its own
   alert/incident: there is one alert per service per 60s cooldown; anomalies
   inside a cooldown extend the open incident instead of creating a new alert.
   The detector's baseline excludes anomalous ticks, so a recent scenario does
   not hide the next one.)
5. **Inject traffic surge** → `traffic_surge` (requests z > 2, CPU/latency
   corroborate) → "Scale replicas / enable rate limiting."
6. **Inject CPU spike** → `resource_exhaustion` → "Raise resource limits…".
   Optionally **memory spike** (cause can be `memory_leak` or
   `resource_exhaustion` depending on whether latency also moved) and **traffic
   drop**.
7. **Acknowledge / Resolve** an incident in the detail panel; status chip
   changes and stays in sync over WebSocket.
8. **Auto-resolve:** stop injecting, wait 2 minutes → open incidents flip to
   `resolved` automatically.
9. **Run evaluation** → results table shows 4/4 windows detected, 0 false
   alerts, cause labels, latency 0s (event-time evaluation).
10. **Kill the backend** while the page is open → frontend retries with backoff,
    then falls back to `polling fallback` after 3 failures. Restart the backend
    → data is still there (SQLite persistence).

### Pitching the "not a toy" angle

- **Any app can feed it:** `POST /api/metrics` is the real ingestion contract
  (validated, 422 on bad input). The simulator is just one producer:
  ```bash
  curl -X POST http://127.0.0.1:8000/api/metrics \
    -H 'Content-Type: application/json' \
    -d '{"service_name":"my-api","requests":50,"error_rate_pct":1.0,"latency_ms":120,"cpu_pct":42,"memory_pct":55}'
  ```
- **Explainable, not a black box:** every alert carries the signed z-scores,
  baseline means, % deviation, and the rule that fired.
- **Honest evaluation:** the harness injects labeled anomalies on a separate
  service (`eval-sim`) and reports recall, false alerts, precision proxy and
  latency. These are simulated labels — responsiveness, not real-world accuracy.

---

## Architecture

```
             POST /api/metrics                            WS /ws/live
 external app ───────────────┐                    ┌────► React dashboard
 (or simulator, 3s ticks)    ▼                    │        ├─ MetricCharts (Recharts)
                        ┌─────────┐   ┌──────────┐ │        ├─ AlertFeed
                        │ FastAPI │──►│ SQLite   │ │        ├─ IncidentDetail
                        │ pipeline│   │ (WAL)    │ │        ├─ SimControls
                        └────┬────┘   └──────────┘ │        └─ EvalCard
                             │                     │
   store metric → derive rpm ─┤                    │
   features (1m z-scores) ────┤                    │
   Isolation Forest (≥60) ────┤                    │
   combined decision ─────────┤                    │
   incident engine ───────────┤                    │
   RCA rules + evidence ──────┘────────────────────┘
```

### Backend layout (`backend/app/`)

| File | Responsibility |
| --- | --- |
| `main.py` | FastAPI app, lifespan (tables, WS loop, simulator autostart), CORS, `/health`, `WS /ws/live` (+20s heartbeat) |
| `config.py` | Window sizes, thresholds, incident timings, sim seed |
| `db.py`, `models.py` | SQLAlchemy + SQLite (WAL); tables `metrics`, `alerts`, `incidents`, `eval_runs` |
| `schemas.py`, `serializers.py` | Pydantic input validation; JSON shaping (UTC ISO timestamps) |
| `routers/metrics.py` | `POST /api/metrics`, `GET /api/metrics/latest` |
| `routers/alerts.py` | `GET /api/alerts`, `POST /api/alerts/{id}/ack` |
| `routers/incidents.py` | `GET /api/incidents`, `GET /api/incidents/{id}`, `POST /api/incidents/{id}/ack|resolve` |
| `routers/simulate.py` | `GET /api/simulate/status`, `POST /api/simulate/start|stop|inject` |
| `routers/eval.py` | `POST /api/eval/run`, `GET /api/eval/runs` |
| `services/features.py` | Baseline mean/std, z-scores, EWMA, deltas, 7-feature vector |
| `services/decision.py` | Statistical + Isolation Forest combination and severity |
| `services/detector_if.py` | Isolation Forest training, scoring, refit on normal points |
| `services/incidents.py` | Cooldown + snapshot-hash dedupe state |
| `services/rca.py` | Rule-based cause classification + evidence ranking |
| `services/pipeline.py` | Thread-safe orchestrator: store → features → detectors → incidents → RCA → broadcast |
| `services/simulator.py` | Seeded 3s simulator with 6 injectable scenarios |
| `services/evaluator.py` | Scripted walk-forward evaluation on `eval-sim` |
| `services/ws_manager.py` | Thread-safe broadcast queue + asyncio fan-out |

### Detector design (and where it deliberately differs from the first draft)

- **Baseline (clean):** the baseline is computed over the last 20 **non-anomalous**
  ticks and **excludes the current point**:
  - flagged ticks (any tick where the combined detector fires, including ones
    later suppressed by the cooldown) are not added to the baseline, so a
    sustained anomaly keeps a high z-score and a stable cause label instead of
    diluting itself as it persists;
  - a recent anomaly does not contaminate the baseline for the next scenario —
    in rehearsal, a `cpu_spike` injected 20s after a `traffic_surge` ended was
    previously masked (CPU z≈2.4 because the surge still filled the 20-tick
    window); with the clean baseline it is detected on the first tick with
    `cpu_pct` z>10;
  - a 100-tick (5 min) baseline is also computed for context only.
  *Trade-off:* a permanent level shift keeps alerting (the incident stays open)
  because the baseline never adapts to an anomalous level. That is intentional
  for incident detection here; adaptive/seasonal baselines are roadmap work.
- **Warm-up:** z-scores are suppressed until 20 baseline ticks exist (ticks
  1–19 are silent). Isolation Forest trains once 60 **normal** points have been
  collected and is refit every 100 non-alerting points.
- **Z-score input for traffic:** uses per-tick `requests` (responsive) rather
  than the 60s rolling `requests_per_min` (which lags by up to a minute).
  `requests_per_min` is still stored, charted and fed to the IF.
- **Std floor:** `std_eff = max(std, 10% of |mean|, per-metric minimum)`
  (`latency 5ms`, `error 0.4%`, `cpu 2%`, `memory 2%`, `requests 3`). This keeps
  z finite on near-constant metrics and stops normal jitter from crossing
  thresholds. Real error bursts (12%+) still reach z≈25+; normal error noise
  (±0.25%) stays below z≈1.5. Caveat: low-baseline metrics need a large
  *relative* jump to alert (error rate ≈1% → needs ≈2.3% absolute).
- **Statistical flag:** one metric with `|z| > 5.0`, **or** at least two
  metrics with `|z| > 3.2`. A bare single-metric 3σ rule fired on pure noise
  regularly (5 metrics tested every 3s); the combined rule plus the error floor
  kept the scripted eval at 4/4 windows with 0 false alerts across seeds
  0, 1, 2, 3, 7, 11, 42, 99, 1234, 2026.
- **Combined rule:** `alert = stat_flag OR (if_score < 0 AND ≥2 metrics with |z| > 2.2)`.
- **Severity:** High = ≥3 corroborating metrics (|z| > 2.2) or max |z| > 6;
  Medium = 2 corroborating; Low = otherwise.
- **Incident engine:** one alert per service per 60s cooldown (service-wide
  rather than per-cause, because a sustained anomaly's cause label can drift as
  the baseline adapts); snapshot-hash dedupe; alerts merge into the latest
  open/ack incident with the same `(service, cause_type)` within 5 minutes;
  suppressed ticks extend the latest open incident so it doesn't fragment into
  alert-less incidents. Severity is the max across alerts. Incidents auto-resolve
  after 120s with no anomaly. Status flow: `open → ack → resolved`.
- **Known limitation:** the 60s cooldown can delay an alert if two *different*
  scenarios are injected within 60s of each other (e.g. CPU spike right after
  error burst); the anomaly still extends the open incident. For clean demo
  labels, space injections ≥60s apart. Also, a tick that fires only because of
  the IF path can occasionally have a low severity while its cause label is
  still correct.

### RCA rules (`services/rca.py`)

Rule-based pattern matching on signed z-scores — **not causal inference**.
Each rule requires its driving metric to be at least half as strong as the
largest other signal (`comparable`), so borderline noise in another metric can
neither steal nor block the label. Returns `cause_type`, `likely_cause`,
`suggested_action`; evidence lists the top 3 metrics by |z| with value,
baseline mean, % deviation and z.

| Priority | Condition (signed z) | Cause | Suggested action |
| --- | --- | --- | --- |
| 1 | `z_requests < -3` and comparable | `traffic_drop` | Check upstream, load balancer, DNS, recent deploys |
| 2 | `z_error > 3` and comparable | `app_error_spike` | Check recent deploy and error logs |
| 3 | `z_requests > 3`, comparable, and (`z_cpu > 1.5` or `z_latency > 1.5`) | `traffic_surge` | Scale replicas / rate limiting |
| 4 | `z_memory > 4`, `z_memory ≥ z_cpu`, `z_latency < 3`, `|z_requests| < 3` | `memory_leak` | Inspect heap growth / schedule restart |
| 5 | (`z_cpu > 3` or `z_memory > 3`) and `z_latency > 1.5` | `resource_exhaustion` | Raise resource limits / restart leaking pod |
| 6 | `z_latency > 3`, `z_error < z_latency`, `z_cpu ≤ 3`, `z_memory ≤ 3`, `|z_requests| < 3` | `latency_degradation` | Check downstream dependencies and database |
| — | fallback | `generic_anomaly` | Inspect the top deviating metrics |

Sweep check (direct pipeline ingestion, 11 seeds × all 6 injection types, 75s
between scenarios): every scenario mapped to its intended cause with 0 false
alerts in the gaps.

---

## Realtime protocol

`WS /ws/live` pushes JSON frames:

```json
{"type":"metrics","data":{ ...metric dict... }}
{"type":"alert","data":{ ...alert dict with evidence... }}
{"type":"incident","data":{ ...incident dict... }}
{"type":"heartbeat","ts":"..."}
```

Frontend `useLiveStream` reconnects with exponential backoff (1s, 2s, 4s, 8s)
and after 3 failed attempts switches to polling `GET /api/metrics/latest?since=`
/ alerts / incidents every 3s. The UI badge shows `WebSocket live`,
`connecting…`, or `polling fallback`.

---

## Evaluation harness

`POST /api/eval/run` (body `{"seed": 1234}` optional) runs a deterministic
walk-forward scenario on a **separate** service `eval-sim` using synthetic
event timestamps 3s apart; it runs in ~1s because the pipeline is event-time
driven. Current timeline (540s of event time):

| Phase | Duration | Injection |
| --- | --- | --- |
| normal (warm-up) | 180s | — |
| latency_spike | 30s | latency × 8 |
| normal | 60s | — |
| error_burst | 30s | errors ≈ 12–16% |
| normal | 60s | — |
| traffic_surge | 45s | requests × 3.5, CPU +30, latency × 2.5 |
| normal | 75s | — |
| cpu_spike | 30s | CPU ≈ 88–96%, latency × 2 |
| normal | 30s | — |

Metrics reported: window recall, alert latency (first alert inside the window
or within 10s grace, in event time — hence 0.0s when detection is on the first
injected tick), false alerts (alerts outside labeled windows), precision proxy
(alerts inside labeled windows / all alerts), and per-window cause labels.
The run and its results are stored in `eval_runs` and listed by
`GET /api/eval/runs`.

**Latest recorded results (seed 1234, and seeds 0, 1, 2, 3, 7, 11, 42, 99,
2026):** 4/4 windows detected, recall 1.0, false alerts 0, precision proxy 1.0,
avg latency 0.0s, causes: `latency_degradation`, `app_error_spike`,
`traffic_surge`, `resource_exhaustion`.

**Reset rule for the harness:** `eval-sim` rows are wiped at the start of each
run; `auth-api` and other services are untouched. The clean result depends on a
fresh service state so the warm-up is deterministic.

---

## API reference

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | `{"status":"ok"}` |
| POST | `/api/metrics` | Body: `requests` (int ≥0), `error_rate_pct` (0–100), `latency_ms` (≥0), `cpu_pct` (0–100), `memory_pct` (0–100), optional `timestamp` (ISO; default now UTC), `service_name` (default `auth-api`), `source`. Returns 201 with stored metric + `anomaly` flag. |
| GET | `/api/metrics/latest?service=&limit=&since=` | Chronological (oldest→newest) up to `limit` (≤500), `since` filters strictly greater than timestamp. |
| GET | `/api/alerts?limit=&service=&severity=` | Newest first. |
| POST | `/api/alerts/{id}/ack` | Marks alert acknowledged. |
| GET | `/api/incidents?status=&service=&limit=` | Newest first. |
| GET | `/api/incidents/{id}` | Incident + its alerts (newest first). |
| POST | `/api/incidents/{id}/ack` | `open → ack`; broadcasts update. |
| POST | `/api/incidents/{id}/resolve` | Any → `resolved` with timestamp; broadcasts. |
| GET | `/api/simulate/status` | Running state, service, active injections, defaults. |
| POST | `/api/simulate/start` | Body optional `{service_name, seed}`. |
| POST | `/api/simulate/stop` | |
| POST | `/api/simulate/inject` | Body `{type, duration_s?, magnitude?}`; types: `latency_spike`, `error_burst`, `traffic_surge`, `cpu_spike`, `memory_spike`, `traffic_drop`. 400 unknown type, 409 if simulator stopped. |
| POST | `/api/eval/run` | Body optional `{seed}`; runs scripted scenario and returns the stored run. |
| GET | `/api/eval/runs?limit=` | Newest first. |
| WS | `/ws/live` | Live stream (above). |

Time convention: UTC ISO-8601 (`...Z`) in storage and API; the UI formats to
IST (`Asia/Kolkata`) explicitly.

---

## Frontend

React 18 + Vite 6 + Recharts 2.15 (no chart library below 2.13). Dark
"ops console" theme.

- `App.jsx` — state, WebSocket/polling events, layout.
- `components/SimControls.jsx` — start/stop simulator + 6 injection buttons.
- `components/MetricCharts.jsx` — latency, error rate, requests/min (60s
  rolling), CPU + memory; alert markers as dashed reference lines.
- `components/AlertFeed.jsx` — severity, cause, service, time, z-score.
- `components/IncidentDetail.jsx` — status/severity, cause, suggested action,
  top-reason evidence bars, snapshot at alert, ack/resolve.
- `components/EvalCard.jsx` — run evaluation and view summary + per-window table.
- `hooks/useLiveStream.js` — WS with backoff, polling fallback.
- `format.js` — IST time formatting.

---

## Roadmap (planned phases, not part of this MVP build)

- **Phase 2 — Auth & multi-tenant:** signup/login/logout, JWT + password
  hashing, reset flow, Org → Project → Service model, RBAC
  (admin/member/viewer), tenant-scoped queries, per-project API keys, project
  settings (thresholds, alert prefs), audit log.
- **Phase 3 — Kubernetes:** Dockerize, manifests/Helm, Prometheus/K8s metrics,
  service discovery (namespace/service/pod), pod context in incidents, health
  signals (restarts, OOMKilled, throttling), scaling suggestions.
- **Phase 4 — Logs & traces:** log ingestion + error-pattern extraction, trace
  ingestion + span-level latency attribution, correlate logs/traces with
  incidents as extra evidence.
- **Phase 5 — Distributed RCA:** cross-service dependency graph from traces,
  blame propagation / earliest-anomaly attribution across services, service-map
  view, probable-root-cause ranking.

## Known limitations

- Single process; pipeline state (rolling buffers, IF models, cooldowns) is
  in-memory and bootstrapped from DB history on restart (cooldowns reset on
  restart; IF bootstrap uses up to 100 persisted points).
- RCA is rule-based pattern matching, not causal inference, and depends on the
  injected/simulated patterns; real-world metric distributions will need
  recalibration (seasonality, multi-modal baselines, per-service thresholds).
- Evaluation labels come from the simulator, so the 4/4 result measures
  responsiveness and false-alert discipline on simulated data only.
- SQLite + in-process scheduler is fine for a demo, not for multi-node scale.
- No authentication in Phase 1 (planned Phase 2).
