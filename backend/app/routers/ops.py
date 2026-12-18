import asyncio
import json
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import HealthSignal, Incident, IncidentFeedback, Service, ServiceDependency, User
from ..schemas import (
    DependencyIn,
    FeedbackIn,
    HealthSignalIn,
    PrometheusIngestIn,
    PrometheusSyncIn,
)
from ..services import pipeline
from ..services.auth import (
    get_api_key_service,
    get_current_user,
    require_project_role,
    resolve_service_for_user,
)
from ..services.correlation import build_incident_correlation
from ..services.k8s import build_scaling_suggestion, discover_k8s_topology
from ..services.topology import build_project_topology, get_project_feedback_stats
from ..services.ws_manager import ws_manager
from ..utils import as_utc, decode_access_token, utcnow

router = APIRouter(prefix="/api", tags=["ops"])
bearer = HTTPBearer(auto_error=False)


def _auth_ingest_context(db: Session, x_api_key: str | None, creds: HTTPAuthorizationCredentials | None, service_name: str | None, service_id: int | None = None):
    key_ctx = get_api_key_service(db, x_api_key)
    if key_ctx:
        svc, project, _ = key_ctx
        return svc, project
    if creds and creds.credentials:
        try:
            p = decode_access_token(creds.credentials)
            user = db.get(User, int(p.get("sub")))
        except Exception:
            user = None
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="Invalid bearer token")
        if service_id is None and not service_name:
            raise HTTPException(status_code=400, detail="service_name is required")
        svc, project, role = resolve_service_for_user(db, user, service_id=service_id, service_name=service_name)
        if role not in ("admin", "member"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return svc, project
    raise HTTPException(status_code=401, detail="X-API-Key or bearer token required")


def _record_health_signal(db: Session, svc: Service, project_id: int, payload: HealthSignalIn) -> dict:
    details = dict(payload.details or {})
    if payload.cluster:
        details.setdefault("cluster", payload.cluster)
    if payload.node_name:
        details.setdefault("node_name", payload.node_name)
    row = HealthSignal(
        timestamp=as_utc(payload.timestamp) if payload.timestamp else utcnow(),
        project_id=project_id,
        service_id=svc.id,
        service_name=svc.name,
        pod_name=payload.pod_name,
        namespace=payload.namespace,
        signal_type=payload.signal_type,
        value=payload.value,
        details_json=json.dumps(details) if details else None,
    )
    db.add(row)
    db.flush()

    # Refresh correlation on active open/ack incident if present
    active_inc = (
        db.query(Incident)
        .filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack")))
        .order_by(Incident.id.desc())
        .first()
    )
    updated_inc_data = None
    if active_inc is not None:
        if payload.pod_name and not active_inc.pod_name:
            active_inc.pod_name = payload.pod_name
        if payload.namespace and not active_inc.namespace:
            active_inc.namespace = payload.namespace
        try:
            corr = build_incident_correlation(db, active_inc)
            active_inc.correlation_json = json.dumps(corr, default=str)
            if corr.get("confidence") is not None:
                active_inc.confidence = corr["confidence"]
        except Exception:
            pass

    db.commit()
    db.refresh(row)
    sig_data = serializers.health_signal_dict(row)
    ws_manager.publish({"type": "health_signal", "data": sig_data})
    if active_inc is not None:
        db.refresh(active_inc)
        updated_inc_data = serializers.incident_dict(active_inc)
        ws_manager.publish({"type": "incident", "data": updated_inc_data})
    return sig_data


@router.get("/projects/{project_id}/dependencies")
def list_dependencies(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    rows = db.query(ServiceDependency).filter(ServiceDependency.project_id == project_id).order_by(ServiceDependency.id.desc()).all()
    names = {s.id: s.name for s in db.query(Service).filter(Service.project_id == project_id).all()}
    return [serializers.dependency_dict(d, names.get(d.source_service_id), names.get(d.target_service_id)) for d in rows]


@router.post("/projects/{project_id}/dependencies", status_code=201)
def create_dependency(project_id: int, payload: DependencyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_role(db, user, project_id, "admin")
    src = db.get(Service, payload.source_service_id)
    tgt = db.get(Service, payload.target_service_id)
    if not src or not tgt or src.project_id != project_id or tgt.project_id != project_id:
        raise HTTPException(status_code=400, detail="Services must belong to project")
    if src.id == tgt.id:
        raise HTTPException(status_code=400, detail="Source and target must differ")
    existing = db.query(ServiceDependency).filter(
        ServiceDependency.project_id == project_id,
        ServiceDependency.source_service_id == src.id,
        ServiceDependency.target_service_id == tgt.id,
    ).first()
    if existing:
        return serializers.dependency_dict(existing, src.name, tgt.name)
    row = ServiceDependency(project_id=project_id, source_service_id=src.id, target_service_id=tgt.id, kind=payload.kind, created_at=utcnow())
    db.add(row)
    db.commit()
    db.refresh(row)
    return serializers.dependency_dict(row, src.name, tgt.name)


@router.delete("/projects/{project_id}/dependencies/{dep_id}")
def delete_dependency(project_id: int, dep_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "admin")
    row = db.get(ServiceDependency, dep_id)
    if not row or row.project_id != project_id:
        raise HTTPException(status_code=404, detail="Dependency not found")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/services/{service_id}/health-signals")
def list_health_signals(service_id: int, limit: int = 50, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 200))
    rows = db.query(HealthSignal).filter(HealthSignal.service_id == svc.id).order_by(HealthSignal.id.desc()).limit(limit).all()
    return [serializers.health_signal_dict(r) for r in rows]


@router.post("/services/{service_id}/health-signals", status_code=201)
def create_health_signal(service_id: int, payload: HealthSignalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    svc, project, role = resolve_service_for_user(db, user, service_id=service_id)
    if role not in ("admin", "member"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return _record_health_signal(db, svc, project.id, payload)


@router.post("/k8s/health-signals", status_code=201)
def ingest_k8s_health_signal(
    payload: HealthSignalIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    svc, project = _auth_ingest_context(db, x_api_key, creds, payload.service_name)
    return _record_health_signal(db, svc, project.id, payload)


@router.post("/incidents/{incident_id}/feedback", status_code=201)
def add_feedback(incident_id: int, payload: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if not inc or not inc.project_id:
        raise HTTPException(status_code=404, detail="Incident not found")
    require_project_role(db, user, inc.project_id, "member")
    row = IncidentFeedback(incident_id=incident_id, user_id=user.id, helpful=payload.helpful, correct_cause=payload.correct_cause, notes=payload.notes, created_at=utcnow())
    db.add(row)
    db.commit()
    db.refresh(row)
    return serializers.feedback_dict(row)


@router.get("/incidents/{incident_id}/feedback")
def list_incident_feedback(incident_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if not inc or not inc.project_id:
        raise HTTPException(status_code=404, detail="Incident not found")
    require_project_role(db, user, inc.project_id, "viewer")
    rows = db.query(IncidentFeedback).filter(IncidentFeedback.incident_id == incident_id).order_by(IncidentFeedback.id.desc()).all()
    return [serializers.feedback_dict(r) for r in rows]


@router.get("/projects/{project_id}/topology")
def project_topology(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    return build_project_topology(db, project_id)


@router.get("/projects/{project_id}/rca/feedback-stats")
def project_feedback_stats(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    return get_project_feedback_stats(db, project_id)


@router.get("/projects/{project_id}/k8s/overview")
def k8s_overview(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    return discover_k8s_topology(db, project_id)


@router.get("/projects/{project_id}/k8s/pods")
def k8s_pods(
    project_id: int,
    namespace: Optional[str] = None,
    status: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_role(db, user, project_id, "viewer")
    topo = discover_k8s_topology(db, project_id)
    pods = topo["pods"]
    if namespace:
        pods = [p for p in pods if p["namespace"] == namespace]
    if status:
        pods = [p for p in pods if p["status"] == status]
    return {"project_id": project_id, "pods": pods, "summary": topo["summary"]}


@router.get("/projects/{project_id}/k8s/scaling")
def k8s_scaling(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    topo = discover_k8s_topology(db, project_id)
    return {
        "project_id": project_id,
        "suggestions": [s["scaling_suggestion"] for s in topo["services"]],
    }


@router.get("/services/{service_id}/scaling-suggestions")
def service_scaling_suggestion(service_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    from ..models import Metric
    recent_metrics = db.query(Metric).filter(Metric.service_id == svc.id).order_by(Metric.id.desc()).limit(60).all()
    recent_signals = db.query(HealthSignal).filter(HealthSignal.service_id == svc.id).order_by(HealthSignal.id.desc()).limit(40).all()
    open_incidents = db.query(Incident).filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack"))).all()
    pod_count = len({m.pod_name for m in recent_metrics if m.pod_name}) or 1
    return build_scaling_suggestion(svc, recent_metrics, recent_signals, open_incidents, pod_count)


@router.post("/k8s/prometheus/ingest", status_code=201)
async def prometheus_ingest(
    payload: PrometheusIngestIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    ingested = []
    for sample in payload.samples:
        svc, project = _auth_ingest_context(db, x_api_key, creds, sample.service_name)
        point = {
            "timestamp": as_utc(sample.timestamp) if sample.timestamp else utcnow(),
            "service_name": svc.name,
            "requests": sample.requests,
            "error_rate_pct": sample.error_rate_pct,
            "latency_ms": sample.latency_ms,
            "cpu_pct": sample.cpu_pct,
            "memory_pct": sample.memory_pct,
            "source": "prometheus",
            "namespace": sample.namespace,
            "pod_name": sample.pod_name,
            "node_name": sample.node_name,
            "cluster": sample.cluster,
        }
        res = await asyncio.to_thread(pipeline.ingest, point, service_id=svc.id, project_id=project.id)
        ingested.append({"id": res["metric"]["id"], "service": svc.name, "anomaly": res["alert"] is not None})
    return {"ingested": len(ingested), "results": ingested}


@router.post("/k8s/prometheus/sync")
async def prometheus_sync(
    payload: PrometheusSyncIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc, project, role = resolve_service_for_user(db, user, service_id=payload.service_id)
    if role not in ("admin", "member"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    base_url = payload.prometheus_url.rstrip("/")
    queries = {
        "cpu": f'avg(rate(container_cpu_usage_seconds_total{{namespace="{payload.namespace}",pod=~"{svc.name}.*"}}[1m])) * 100',
        "mem": f'avg(container_memory_working_set_bytes{{namespace="{payload.namespace}"}}) / 1048576',
        "req": f'sum(rate(http_requests_total{{service="{svc.name}"}}[1m])) * 3',
    }
    values = {}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            for key, q in queries.items():
                resp = await client.get(f"{base_url}/api/v1/query", params={"query": q})
                resp.raise_for_status()
                data = resp.json()
                res = data.get("data", {}).get("result", [])
                if res:
                    values[key] = float(res[0]["value"][1])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to query Prometheus at {base_url}: {exc}")

    point = {
        "timestamp": utcnow(),
        "service_name": svc.name,
        "requests": max(0, int(round(values.get("req", 50)))),
        "error_rate_pct": 0.5,
        "latency_ms": 115.0,
        "cpu_pct": max(0.0, min(100.0, values.get("cpu", 35.0))),
        "memory_pct": max(0.0, min(100.0, values.get("mem", 45.0))),
        "source": "prometheus_sync",
        "namespace": payload.namespace,
        "cluster": payload.cluster,
    }
    res = await asyncio.to_thread(pipeline.ingest, point, service_id=svc.id, project_id=project.id)
    return {"synced": True, "metric": res["metric"], "anomaly": res["alert"] is not None}
