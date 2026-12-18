"""Server-side metric simulator with injectable anomaly scenarios and K8s/log/trace telemetry."""
import asyncio
import json
import random
from datetime import datetime, timedelta, timezone

from ..config import DEFAULT_SERVICE, SIM_SEED, TICK_SECONDS
from ..db import SessionLocal
from ..models import HealthSignal, LogEvent, Service, TraceSpan
from .. import serializers
from . import pipeline
from .ws_manager import ws_manager

INJECTION_TYPES = [
    "latency_spike",
    "error_burst",
    "traffic_surge",
    "cpu_spike",
    "memory_spike",
    "traffic_drop",
]

DEFAULT_DURATIONS = {
    "latency_spike": 30,
    "error_burst": 30,
    "traffic_surge": 45,
    "cpu_spike": 30,
    "memory_spike": 60,
    "traffic_drop": 30,
}

K8S_PODS = [
    {"pod_name": "auth-api-7d9f6c8b4-xk2p9", "node_name": "ip-10-0-14-82", "namespace": "production", "cluster": "prod-us-east-1"},
    {"pod_name": "auth-api-7d9f6c8b4-m9q4t", "node_name": "ip-10-0-18-105", "namespace": "production", "cluster": "prod-us-east-1"},
]

_SCENARIO_LOGS = {
    "latency_spike": [
        ("error", "Downstream DB pool wait exceeded {lat:.0f}ms on query SELECT users_by_token"),
        ("warn", "Slow downstream RPC to session-store ({lat:.0f}ms > 250ms SLA)"),
    ],
    "error_burst": [
        ("error", "Unhandled JwtSignatureVerificationError: upstream key cache returned 502"),
        ("error", "HTTP 500 POST /v1/auth/token failed: NullPointer in tokenClaimsMapper"),
    ],
    "traffic_surge": [
        ("warn", "Ingress rate limiter queue depth high: {req} req/tick on worker pool"),
        ("error", "Upstream connection pool saturated during traffic spike ({req} req/3s)"),
    ],
    "cpu_spike": [
        ("warn", "Event-loop lag detected ({cpu:.1f}% CPU): bcrypt verification thread saturated"),
        ("error", "Container CPU CFS quota throttled for 420ms in cgroup auth-api"),
    ],
    "memory_spike": [
        ("warn", "Heap utilization reached {mem:.1f}%: long-lived session cache retaining buffers"),
        ("error", "Major GC pause 640ms; container approaching memory limit 512Mi"),
    ],
    "traffic_drop": [
        ("warn", "Ingress endpoint received only {req} requests in 3s window; check LB health"),
        ("error", "Upstream gateway probe failed: 0 active route backends synced"),
    ],
}


def gen_normal(rng):
    return {
        "requests": int(max(20, min(80, rng.gauss(50, 6)))),
        "error_rate_pct": max(0.0, min(100.0, rng.gauss(1.0, 0.25))),
        "latency_ms": max(10.0, rng.gauss(120, 10)),
        "cpu_pct": max(5.0, min(100.0, rng.gauss(42, 4))),
        "memory_pct": max(5.0, min(100.0, rng.gauss(55, 3))),
    }


def apply_injection(p, inj_type, rng, magnitude=None):
    if inj_type == "latency_spike":
        mult = magnitude if magnitude else 8.0
        p["latency_ms"] = p["latency_ms"] * mult
    elif inj_type == "error_burst":
        base = magnitude if magnitude else 12.0
        p["error_rate_pct"] = min(100.0, base + rng.uniform(0, 4))
    elif inj_type == "traffic_surge":
        mult = magnitude if magnitude else 3.5
        p["requests"] = int(p["requests"] * mult)
        p["cpu_pct"] = min(95.0, p["cpu_pct"] + 30.0)
        p["latency_ms"] = p["latency_ms"] * 2.5
    elif inj_type == "cpu_spike":
        p["cpu_pct"] = min(99.0, 88.0 + rng.uniform(0, 8))
        p["latency_ms"] = p["latency_ms"] * 2.0
    elif inj_type == "memory_spike":
        p["memory_pct"] = min(99.0, 86.0 + rng.uniform(0, 8))
    elif inj_type == "traffic_drop":
        p["requests"] = max(1, int(p["requests"] * 0.1))


def emit_correlated_telemetry(
    service_id: int,
    service_name: str,
    point: dict,
    active_types: list[str],
    rng: random.Random,
    *,
    force_trace: bool = False,
):
    """Write correlated structured logs, multi-span trace waterfall, and K8s health signals."""
    db = SessionLocal()
    try:
        svc = db.get(Service, service_id)
        if not svc:
            return {"logs": 0, "traces": 0, "health_signals": 0}
        project_id = svc.project_id
        ts = point.get("timestamp") or datetime.now(timezone.utc)
        pod_name = point.get("pod_name") or f"{service_name}-7d9f6c8b4-xk2p9"
        namespace = point.get("namespace") or "production"
        cluster = point.get("cluster") or "prod-us-east-1"
        node_name = point.get("node_name") or "ip-10-0-14-82"
        trace_id = point.get("trace_id") or f"tr-{rng.randint(100000, 999999):x}{int(ts.timestamp()) % 10000:04x}"
        req_id = point.get("request_id") or f"req-{rng.randint(10000, 99999)}"

        created_logs = []
        created_spans = []
        created_signals = []

        # Emit correlated logs
        if active_types:
            for inj_t in active_types[:2]:
                templates = _SCENARIO_LOGS.get(inj_t, [])
                if templates:
                    lvl, tmpl = rng.choice(templates)
                    msg = tmpl.format(
                        lat=point.get("latency_ms", 120),
                        req=point.get("requests", 50),
                        cpu=point.get("cpu_pct", 42),
                        mem=point.get("memory_pct", 55),
                    )
                    row = LogEvent(
                        timestamp=ts,
                        project_id=project_id,
                        service_id=service_id,
                        service_name=service_name,
                        level=lvl,
                        message=msg,
                        trace_id=trace_id,
                        request_id=req_id,
                        namespace=namespace,
                        pod_name=pod_name,
                        attributes_json=json.dumps({
                            "scenario": inj_t,
                            "cluster": cluster,
                            "node_name": node_name,
                            "latency_ms": round(float(point.get("latency_ms", 0)), 1),
                        }),
                    )
                    db.add(row)
                    created_logs.append(row)
        elif force_trace or rng.random() < 0.45:
            msg = (
                f"GET /v1/auth/session 200 completed in {point.get('latency_ms', 118):.0f}ms "
                f"({point.get('requests', 50)} req/tick)"
            )
            row = LogEvent(
                timestamp=ts,
                project_id=project_id,
                service_id=service_id,
                service_name=service_name,
                level="info",
                message=msg,
                trace_id=trace_id,
                request_id=req_id,
                namespace=namespace,
                pod_name=pod_name,
                attributes_json=json.dumps({"cluster": cluster, "node_name": node_name, "http_status": 200}),
            )
            db.add(row)
            created_logs.append(row)

        # Emit multi-span waterfall trace on anomalies or periodically on normal ticks
        if active_types or force_trace or rng.random() < 0.35:
            total_dur = max(25.0, float(point.get("latency_ms", 120.0)))
            is_err = bool(set(active_types) & {"error_burst", "traffic_drop"}) or point.get("error_rate_pct", 0) > 5.0
            root_id = f"sp-{rng.randint(1000, 9999)}-1"
            auth_id = f"sp-{rng.randint(1000, 9999)}-2"
            cache_id = f"sp-{rng.randint(1000, 9999)}-3"
            db_id = f"sp-{rng.randint(1000, 9999)}-4"

            cache_dur = round(total_dur * (0.14 if "latency_spike" in active_types else 0.22), 2)
            db_dur = round(total_dur * (0.72 if "latency_spike" in active_types else 0.48), 2)
            auth_dur = round(total_dur * (0.65 if "cpu_spike" in active_types else 0.24), 2)

            spans_spec = [
                (root_id, None, "HTTP POST /v1/auth/verify", "error" if is_err else "ok", round(total_dur, 2), 0.0),
                (auth_id, root_id, "auth.validateJwtToken", "error" if "error_burst" in active_types else "ok", auth_dur, round(total_dur * 0.04, 2)),
                (cache_id, root_id, "redis.GET session_cache", "ok", cache_dur, round(total_dur * 0.08 + auth_dur * 0.25, 2)),
                (db_id, root_id, "postgres.SELECT user_credentials", "error" if is_err else "ok", db_dur, round(max(4.0, total_dur - db_dur - 3.0), 2)),
            ]
            for sid, pid, name, st, dur, offset_ms in spans_spec:
                sp = TraceSpan(
                    timestamp=ts + timedelta(milliseconds=offset_ms),
                    project_id=project_id,
                    service_id=service_id,
                    service_name=service_name,
                    trace_id=trace_id,
                    span_id=sid,
                    parent_span_id=pid,
                    name=name,
                    status=st,
                    duration_ms=dur,
                    request_id=req_id,
                    attributes_json=json.dumps({
                        "offset_ms": offset_ms,
                        "pod_name": pod_name,
                        "namespace": namespace,
                        "cluster": cluster,
                    }),
                )
                db.add(sp)
                created_spans.append(sp)

        # Emit K8s health signals on resource/error stress
        sig_to_emit = None
        if "cpu_spike" in active_types or "traffic_surge" in active_types:
            if rng.random() < 0.5 or force_trace:
                sig_to_emit = ("cpu_throttling", round(point.get("cpu_pct", 90.0), 1), {"quota": "500m", "throttled_pct": 42})
        elif "memory_spike" in active_types:
            if rng.random() < 0.35 or force_trace:
                sig_to_emit = ("oom_killed", 1.0, {"exit_code": 137, "limit": "512Mi", "reason": "OOMKilled"})
        elif "error_burst" in active_types and rng.random() < 0.25:
            sig_to_emit = ("restart", 1.0, {"reason": "CrashLoopBackOff", "container": service_name})

        if sig_to_emit:
            s_type, s_val, s_det = sig_to_emit
            hs = HealthSignal(
                timestamp=ts,
                project_id=project_id,
                service_id=service_id,
                service_name=service_name,
                pod_name=pod_name,
                namespace=namespace,
                signal_type=s_type,
                value=s_val,
                details_json=json.dumps({**s_det, "cluster": cluster, "node_name": node_name}),
            )
            db.add(hs)
            created_signals.append(hs)

        db.commit()
        for r in created_logs:
            db.refresh(r)
            ws_manager.publish({"type": "log", "data": serializers.log_dict(r)})
        if created_spans:
            db.refresh(created_spans[0])
            ws_manager.publish({"type": "trace", "data": serializers.trace_dict(created_spans[0])})
        for h in created_signals:
            db.refresh(h)
            ws_manager.publish({"type": "health_signal", "data": serializers.health_signal_dict(h)})

        return {
            "logs": len(created_logs),
            "traces": len(created_spans),
            "health_signals": len(created_signals),
            "trace_id": trace_id,
        }
    except Exception:
        db.rollback()
        return {"logs": 0, "traces": 0, "health_signals": 0}
    finally:
        db.close()


class _SimInstance:
    def __init__(self, service_id, service_name, seed):
        self.service_id = service_id
        self.service_name = service_name
        self.rng = random.Random(seed if seed is not None else SIM_SEED)
        self.active = []
        self.running = False
        self.task = None
        self._tick_idx = 0

    def status(self):
        return {
            "running": self.running,
            "service_id": self.service_id,
            "service_name": self.service_name,
            "tick_seconds": TICK_SECONDS,
            "active_injections": [
                {"type": i["type"], "remaining_s": round(i["remaining"] * TICK_SECONDS, 1)}
                for i in self.active
            ],
            "injection_types": INJECTION_TYPES,
            "default_durations": DEFAULT_DURATIONS,
        }

    def inject(self, inj_type, duration_s=None, magnitude=None):
        if inj_type not in INJECTION_TYPES:
            raise ValueError(f"Unknown injection type: {inj_type}")
        duration = duration_s if duration_s is not None else DEFAULT_DURATIONS[inj_type]
        ticks = max(1, round(duration / TICK_SECONDS))
        self.active.append({"type": inj_type, "remaining": ticks, "magnitude": magnitude})

    def _tick_point(self):
        active_types = [i["type"] for i in self.active]
        p = gen_normal(self.rng)
        for inj in self.active:
            apply_injection(p, inj["type"], self.rng, inj["magnitude"])
        self.active = [
            {**i, "remaining": i["remaining"] - 1} for i in self.active if i["remaining"] - 1 > 0
        ]
        pod_meta = K8S_PODS[self._tick_idx % len(K8S_PODS)]
        pod_name = pod_meta["pod_name"] if self.service_name == DEFAULT_SERVICE else f"{self.service_name}-pod-{(self._tick_idx % 2) + 1}"
        ts = datetime.now(timezone.utc)
        trace_id = f"tr-{self.rng.randint(100000, 999999):x}{self._tick_idx:03x}"
        req_id = f"req-{self.rng.randint(10000, 99999)}"
        self._tick_idx += 1

        p["service_name"] = self.service_name
        p["service_id"] = self.service_id
        p["timestamp"] = ts
        p["source"] = "simulator"
        p["cluster"] = pod_meta["cluster"]
        p["namespace"] = pod_meta["namespace"]
        p["pod_name"] = pod_name
        p["node_name"] = pod_meta["node_name"]
        p["trace_id"] = trace_id
        p["request_id"] = req_id
        return p, active_types

    async def _loop(self):
        while self.running:
            try:
                point, active_types = self._tick_point()
                pipeline.ingest(point, service_id=self.service_id)
                emit_correlated_telemetry(self.service_id, self.service_name, point, active_types, self.rng)
            except Exception as exc:
                print("simulator tick error:", exc)
            await asyncio.sleep(TICK_SECONDS)

    async def start(self):
        await self.stop()
        self.running = True
        self.task = asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
            self.task = None


class SimulatorManager:
    def __init__(self):
        self.instances: dict[int, _SimInstance] = {}

    def _get(self, service_id):
        return self.instances.get(int(service_id))

    async def start(self, service_id, service_name=None, seed=None):
        inst = self._get(service_id)
        if inst is None:
            inst = _SimInstance(int(service_id), service_name or DEFAULT_SERVICE, seed)
            self.instances[int(service_id)] = inst
        else:
            if service_name:
                inst.service_name = service_name
            if seed is not None:
                inst.rng = random.Random(seed)
        await inst.start()
        return inst.status()

    async def stop(self, service_id):
        inst = self._get(service_id)
        if inst:
            await inst.stop()
            return inst.status()
        return {"running": False, "service_id": service_id, "service_name": None, "tick_seconds": TICK_SECONDS, "active_injections": [], "injection_types": INJECTION_TYPES, "default_durations": DEFAULT_DURATIONS}

    async def stop_all(self):
        for inst in list(self.instances.values()):
            await inst.stop()

    def inject(self, service_id, inj_type, duration_s=None, magnitude=None):
        inst = self._get(service_id)
        if not inst or not inst.running:
            raise RuntimeError("Simulator is not running. Start it first.")
        inst.inject(inj_type, duration_s=duration_s, magnitude=magnitude)
        return inst.status()

    def emit_demo_burst(self, service_id: int, service_name: str, scenario: str = "latency_spike") -> dict:
        rng = random.Random()
        p = gen_normal(rng)
        apply_injection(p, scenario if scenario in INJECTION_TYPES else "latency_spike", rng)
        pod_meta = K8S_PODS[0]
        p.update({
            "timestamp": datetime.now(timezone.utc),
            "cluster": pod_meta["cluster"],
            "namespace": pod_meta["namespace"],
            "pod_name": pod_meta["pod_name"] if service_name == DEFAULT_SERVICE else f"{service_name}-pod-1",
            "node_name": pod_meta["node_name"],
            "trace_id": f"tr-burst-{rng.randint(10000, 99999)}",
            "request_id": f"req-burst-{rng.randint(1000, 9999)}",
        })
        return emit_correlated_telemetry(service_id, service_name, p, [scenario], rng, force_trace=True)

    def status(self, service_id):
        inst = self._get(service_id)
        if inst:
            return inst.status()
        return {"running": False, "service_id": service_id, "service_name": None, "tick_seconds": TICK_SECONDS, "active_injections": [], "injection_types": INJECTION_TYPES, "default_durations": DEFAULT_DURATIONS}


simulator = SimulatorManager()
