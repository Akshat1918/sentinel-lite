from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import Alert, HealthSignal, Incident, LogEvent, TraceSpan
from ..services.auth import get_current_user, log_audit, require_project_role, resolve_service_for_user
from ..services.correlation import build_incident_correlation
from ..services.ws_manager import ws_manager
from ..utils import as_utc, utcnow

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.get("")
def list_incidents(
    limit: int = 50,
    status: Optional[str] = None,
    service_id: Optional[int] = Query(default=None),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if service_id is None:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 200))
    q = db.query(Incident).filter(Incident.service_id == svc.id)
    if status:
        q = q.filter(Incident.status == status)
    rows = q.order_by(Incident.id.desc()).limit(limit).all()
    return [serializers.incident_dict(i) for i in rows]


@router.get("/{incident_id}")
def get_incident(incident_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.project_id is None:
        raise HTTPException(status_code=403, detail="Incident is not tenant-scoped")
    require_project_role(db, user, inc.project_id, "viewer")
    alerts = (
        db.query(Alert)
        .filter(Alert.incident_id == incident_id)
        .order_by(Alert.id.desc())
        .limit(100)
        .all()
    )
    latest_alert = alerts[0] if alerts else None
    corr = None
    try:
        corr = inc.correlation_json and __import__("json").loads(inc.correlation_json)
    except Exception:
        corr = None
    if corr is None:
        corr = build_incident_correlation(db, inc, latest_alert=latest_alert)

    # Correlated logs/traces/health signals around incident window + matching trace/request IDs
    start = as_utc(inc.started_at) - timedelta(seconds=180)
    end = as_utc(inc.last_seen_at) + timedelta(seconds=120)
    trace_ids = [a.trace_id for a in alerts if a.trace_id]
    req_ids = [a.request_id for a in alerts if a.request_id]

    log_conds = [(LogEvent.timestamp >= start) & (LogEvent.timestamp <= end)]
    if trace_ids:
        log_conds.append(LogEvent.trace_id.in_(trace_ids))
    if req_ids:
        log_conds.append(LogEvent.request_id.in_(req_ids))
    logs = (
        db.query(LogEvent)
        .filter(LogEvent.service_id == inc.service_id, or_(*log_conds))
        .order_by(LogEvent.id.desc())
        .limit(60)
        .all()
    )

    trace_conds = [(TraceSpan.timestamp >= start) & (TraceSpan.timestamp <= end)]
    if trace_ids:
        trace_conds.append(TraceSpan.trace_id.in_(trace_ids))
    if req_ids:
        trace_conds.append(TraceSpan.request_id.in_(req_ids))
    traces = (
        db.query(TraceSpan)
        .filter(TraceSpan.service_id == inc.service_id, or_(*trace_conds))
        .order_by(TraceSpan.id.desc())
        .limit(60)
        .all()
    )

    health_signals = (
        db.query(HealthSignal)
        .filter(
            HealthSignal.service_id == inc.service_id,
            HealthSignal.timestamp >= start,
            HealthSignal.timestamp <= end,
        )
        .order_by(HealthSignal.id.desc())
        .limit(30)
        .all()
    )

    # Refresh correlation payload dynamically if new logs/traces/signals arrived
    corr = build_incident_correlation(db, inc, latest_alert=latest_alert)

    return {
        "incident": serializers.incident_dict(inc),
        "alerts": [serializers.alert_dict(a) for a in alerts],
        "correlation": corr,
        "logs": [serializers.log_dict(l) for l in logs],
        "traces": [serializers.trace_dict(t) for t in traces],
        "health_signals": [serializers.health_signal_dict(h) for h in health_signals],
    }


@router.post("/{incident_id}/ack")
def ack_incident(incident_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.project_id is None:
        raise HTTPException(status_code=403, detail="Incident is not tenant-scoped")
    _project, _role = require_project_role(db, user, inc.project_id, "member")
    if inc.status == "open":
        inc.status = "ack"
    log_audit(db, org_id=_project.org_id, user_id=user.id, action="incident.ack", target_type="incident", target_id=inc.id, details={"service_id": inc.service_id})
    db.commit()
    db.refresh(inc)
    data = serializers.incident_dict(inc)
    ws_manager.publish({"type": "incident", "data": data})
    return data


@router.post("/{incident_id}/resolve")
def resolve_incident(incident_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.project_id is None:
        raise HTTPException(status_code=403, detail="Incident is not tenant-scoped")
    _project, _role = require_project_role(db, user, inc.project_id, "member")
    inc.status = "resolved"
    inc.resolved_at = utcnow()
    log_audit(db, org_id=_project.org_id, user_id=user.id, action="incident.resolve", target_type="incident", target_id=inc.id, details={"service_id": inc.service_id})
    db.commit()
    db.refresh(inc)
    data = serializers.incident_dict(inc)
    ws_manager.publish({"type": "incident", "data": data})
    return data
