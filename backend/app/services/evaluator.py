"""Scripted evaluation harness.

Runs on an eval service (default eval-sim) using synthetic timestamps.
"""
import json
import random
from datetime import timedelta

from .. import serializers
from ..config import EVAL_SERVICE, TICK_SECONDS
from ..db import SessionLocal
from ..models import EvalRun, Organization, Project, Service
from ..utils import as_utc, iso, utcnow
from . import pipeline
from .bootstrap import ensure_settings
from .simulator import apply_injection, gen_normal

WARMUP_TICKS = 60
GRACE_SECONDS = 10.0
SCENARIO_NAME = "scripted_v1"

TIMELINE = [
    ("normal", WARMUP_TICKS, None),
    ("latency_spike", 10, "latency_spike"),
    ("normal", 20, None),
    ("error_burst", 10, "error_burst"),
    ("normal", 20, None),
    ("traffic_surge", 15, "traffic_surge"),
    ("normal", 25, None),
    ("cpu_spike", 10, "cpu_spike"),
    ("normal", 10, None),
]


def _resolve_eval_service(db, service_id=None, project_id=None):
    if service_id is not None:
        return db.get(Service, int(service_id))
    svc = db.query(Service).filter(Service.name == EVAL_SERVICE).first()
    if svc:
        return svc
    # Create an isolated eval-sim service in an internal Eval Sandbox project so live services stay untouched
    org = db.query(Organization).filter(Organization.name == "Eval Sandbox").first()
    if not org:
        org = Organization(name="Eval Sandbox", created_at=utcnow())
        db.add(org)
        db.flush()
    proj = db.query(Project).filter(Project.org_id == org.id, Project.name == "Eval Sandbox").first()
    if not proj:
        proj = Project(org_id=org.id, name="Eval Sandbox", created_at=utcnow())
        db.add(proj)
        db.flush()
        ensure_settings(db, proj.id)
    svc = Service(project_id=proj.id, name=EVAL_SERVICE, created_at=utcnow())
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return svc


def run_scripted(seed=None, service_id=None, project_id=None):
    seed = 1234 if seed is None else int(seed)
    started = utcnow()
    rng = random.Random(seed)

    db = SessionLocal()
    try:
        svc = _resolve_eval_service(db, service_id=service_id, project_id=project_id)
        if not svc:
            raise RuntimeError("No service available for evaluation")
        eval_service_id = svc.id
        eval_service_name = svc.name
        eval_project_id = svc.project_id
    finally:
        db.close()

    pipeline.clear_service(eval_service_name, service_id=eval_service_id)

    windows = []
    alerts = []
    tick = 0
    for _phase, count, inj in TIMELINE:
        w_start = started + timedelta(seconds=tick * TICK_SECONDS)
        for _ in range(count):
            ts = started + timedelta(seconds=tick * TICK_SECONDS)
            p = gen_normal(rng)
            if inj:
                apply_injection(p, inj, rng)
            p.update({"service_name": eval_service_name, "service_id": eval_service_id, "timestamp": ts, "source": "eval"})
            res = pipeline.ingest(p, service_id=eval_service_id, project_id=eval_project_id)
            if res.get("alert") is not None:
                alerts.append({
                    "event_ts": as_utc(res["alert_event_ts"]),
                    "severity": res["alert"]["severity"],
                    "cause_type": res["alert"]["cause_type"],
                })
            tick += 1
        w_end = started + timedelta(seconds=tick * TICK_SECONDS)
        if inj:
            windows.append({"type": inj, "start": w_start, "end": w_end})

    grace = timedelta(seconds=GRACE_SECONDS)
    flagged = set()
    per_window = []
    detected = 0
    latencies = []

    for w in windows:
        hits = [(i, a) for i, a in enumerate(alerts) if w["start"] <= a["event_ts"] <= w["end"] + grace]
        for i, _a in hits:
            flagged.add(i)
        latency = round((hits[0][1]["event_ts"] - w["start"]).total_seconds(), 1) if hits else None
        if hits:
            detected += 1
            latencies.append(latency)
        per_window.append({
            "type": w["type"],
            "start": iso(w["start"]),
            "end": iso(w["end"]),
            "detected": bool(hits),
            "latency_s": latency,
            "causes": [a["cause_type"] for _i, a in hits],
        })

    total_alerts = len(alerts)
    summary = {
        "windows": len(windows),
        "detected": detected,
        "recall": round(detected / len(windows), 2) if windows else 0.0,
        "precision_proxy": round(len(flagged) / total_alerts, 2) if total_alerts else 0.0,
        "false_alerts": total_alerts - len(flagged),
        "alerts_total": total_alerts,
        "avg_latency_s": round(sum(latencies) / len(latencies), 1) if latencies else None,
    }

    results = {
        "scenario": SCENARIO_NAME,
        "service": eval_service_name,
        "service_id": eval_service_id,
        "seed": seed,
        "tick_seconds": TICK_SECONDS,
        "ticks": tick,
        "duration_s": round(tick * TICK_SECONDS, 1),
        "windows": per_window,
        "summary": summary,
    }

    finished = utcnow()
    db = SessionLocal()
    try:
        run = EvalRun(
            started_at=started,
            finished_at=finished,
            scenario=SCENARIO_NAME,
            project_id=project_id or eval_project_id,
            service_id=eval_service_id,
            results=json.dumps(results),
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return serializers.eval_dict(run)
    finally:
        db.close()
