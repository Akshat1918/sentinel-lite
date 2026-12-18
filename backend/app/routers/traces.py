import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import Alert, LogEvent, Project, TraceSpan, User
from ..schemas import TraceBatchIn, TraceIn
from ..services.auth import (
    get_api_key_service,
    get_current_user,
    list_accessible_service_ids,
    resolve_service_for_user,
)
from ..services.ws_manager import ws_manager
from ..utils import as_utc, decode_access_token, iso, utcnow

router = APIRouter(prefix="/api/traces", tags=["traces"])
bearer = HTTPBearer(auto_error=False)


def _auth_trace_ingest(db: Session, x_api_key: str | None, creds: HTTPAuthorizationCredentials | None, service_name: str | None):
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
        if not service_name:
            raise HTTPException(status_code=400, detail="service_name is required")
        svc, project, role = resolve_service_for_user(db, user, service_name=service_name)
        if role not in ("admin", "member"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return svc, project
    raise HTTPException(status_code=401, detail="X-API-Key or bearer token required")


@router.post("", status_code=201)
def ingest_trace(
    payload: TraceIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    svc, project = _auth_trace_ingest(db, x_api_key, creds, payload.service_name)
    row = TraceSpan(
        timestamp=as_utc(payload.timestamp) if payload.timestamp else utcnow(),
        project_id=project.id,
        service_id=svc.id,
        service_name=svc.name,
        trace_id=payload.trace_id,
        span_id=payload.span_id,
        parent_span_id=payload.parent_span_id,
        name=payload.name,
        status=payload.status,
        duration_ms=payload.duration_ms,
        request_id=payload.request_id,
        attributes_json=None if payload.attributes is None else json.dumps(payload.attributes),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    out = serializers.trace_dict(row)
    ws_manager.publish({"type": "trace", "data": out})
    return out


@router.post("/batch", status_code=201)
def ingest_trace_batch(
    payload: TraceBatchIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    rows = []
    for item in payload.items:
        svc, project = _auth_trace_ingest(db, x_api_key, creds, item.service_name)
        row = TraceSpan(
            timestamp=as_utc(item.timestamp) if item.timestamp else utcnow(),
            project_id=project.id,
            service_id=svc.id,
            service_name=svc.name,
            trace_id=item.trace_id,
            span_id=item.span_id,
            parent_span_id=item.parent_span_id,
            name=item.name,
            status=item.status,
            duration_ms=item.duration_ms,
            request_id=item.request_id,
            attributes_json=None if item.attributes is None else json.dumps(item.attributes),
        )
        db.add(row)
        rows.append(row)
    db.commit()
    out = []
    for r in rows:
        db.refresh(r)
        out.append(serializers.trace_dict(r))
    if out:
        ws_manager.publish({"type": "trace", "data": out[-1]})
    return {"ingested": len(out), "spans": out}


@router.get("")
def list_traces(
    service_id: int = Query(...),
    limit: int = 100,
    trace_id: Optional[str] = None,
    request_id: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    min_duration_ms: Optional[float] = None,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 500))
    query = db.query(TraceSpan).filter(TraceSpan.service_id == svc.id)
    if trace_id:
        query = query.filter(TraceSpan.trace_id == trace_id)
    if request_id:
        query = query.filter(TraceSpan.request_id == request_id)
    if status:
        query = query.filter(TraceSpan.status == status)
    if min_duration_ms is not None:
        query = query.filter(TraceSpan.duration_ms >= min_duration_ms)
    if since:
        query = query.filter(TraceSpan.timestamp >= as_utc(since))
    if until:
        query = query.filter(TraceSpan.timestamp <= as_utc(until))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                TraceSpan.name.like(like),
                TraceSpan.trace_id.like(like),
                TraceSpan.request_id.like(like),
            )
        )
    rows = query.order_by(TraceSpan.id.desc()).limit(limit).all()
    return [serializers.trace_dict(r) for r in rows]


@router.get("/summaries")
def trace_summaries(
    service_id: int = Query(...),
    limit: int = 40,
    status: Optional[str] = None,
    q: Optional[str] = None,
    min_duration_ms: Optional[float] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    rows = (
        db.query(TraceSpan)
        .filter(TraceSpan.service_id == svc.id)
        .order_by(TraceSpan.id.desc())
        .limit(600)
        .all()
    )
    grouped = {}
    for s in rows:
        g = grouped.get(s.trace_id)
        if g is None:
            grouped[s.trace_id] = {
                "trace_id": s.trace_id,
                "spans": [s],
                "latest_id": s.id,
            }
        else:
            g["spans"].append(s)

    summaries = []
    for g in grouped.values():
        spans = sorted(g["spans"], key=lambda x: (as_utc(x.timestamp), x.id))
        root = next((x for x in spans if not x.parent_span_id), spans[0])
        err_cnt = sum(1 for x in spans if x.status != "ok")
        slowest = max(spans, key=lambda x: float(x.duration_ms or 0.0))
        total_dur = max(float(root.duration_ms or 0.0), float(slowest.duration_ms or 0.0))
        tr_status = "error" if err_cnt > 0 else "ok"
        if status and tr_status != status:
            continue
        if min_duration_ms is not None and total_dur < min_duration_ms:
            continue
        if q:
            ql = q.lower()
            if not (
                ql in g["trace_id"].lower()
                or any(ql in (x.name or "").lower() for x in spans)
                or any(x.request_id and ql in x.request_id.lower() for x in spans)
            ):
                continue
        summaries.append({
            "trace_id": g["trace_id"],
            "root_name": root.name,
            "service_name": root.service_name,
            "timestamp": iso(root.timestamp),
            "duration_ms": round(total_dur, 2),
            "span_count": len(spans),
            "error_count": err_cnt,
            "status": tr_status,
            "request_id": root.request_id,
            "slowest_span_name": slowest.name,
            "slowest_span_ms": round(float(slowest.duration_ms or 0.0), 2),
        })

    summaries.sort(key=lambda x: x["timestamp"], reverse=True)
    return summaries[: max(1, min(limit, 100))]


@router.get("/{trace_id}")
def get_trace_waterfall(
    trace_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_sids = list_accessible_service_ids(db, user)
    if not allowed_sids:
        raise HTTPException(status_code=404, detail="Trace not found")

    spans = (
        db.query(TraceSpan)
        .filter(TraceSpan.trace_id == trace_id, TraceSpan.service_id.in_(allowed_sids))
        .order_by(TraceSpan.timestamp.asc(), TraceSpan.id.asc())
        .all()
    )
    if not spans:
        raise HTTPException(status_code=404, detail="Trace not found")

    # Compute waterfall hierarchy & relative offsets
    by_span_id = {s.span_id: s for s in spans if s.span_id}

    def _depth(span, seen=None):
        seen = seen or set()
        if not span.parent_span_id or span.parent_span_id in seen:
            return 0
        parent = by_span_id.get(span.parent_span_id)
        if not parent:
            return 0
        seen.add(span.span_id or str(span.id))
        return 1 + _depth(parent, seen)

    t0 = min(as_utc(s.timestamp) for s in spans)
    # Build enriched span list
    enriched = []
    max_end_ms = 0.0
    for s in spans:
        d = serializers.trace_dict(s)
        attrs = d.get("attributes") or {}
        if isinstance(attrs, dict) and attrs.get("offset_ms") is not None:
            offset_ms = max(0.0, float(attrs["offset_ms"]))
        else:
            offset_ms = max(0.0, (as_utc(s.timestamp) - t0).total_seconds() * 1000.0)
        dur = max(0.1, float(s.duration_ms or 0.0))
        end_ms = offset_ms + dur
        if end_ms > max_end_ms:
            max_end_ms = end_ms
        d["offset_ms"] = round(offset_ms, 2)
        d["depth"] = _depth(s)
        enriched.append(d)

    total_ms = max(1.0, max_end_ms)
    for d in enriched:
        d["pct_offset"] = round((d["offset_ms"] / total_ms) * 100.0, 2)
        d["pct_duration"] = round(max(1.5, (float(d["duration_ms"] or 0.0) / total_ms) * 100.0), 2)

    child_spans = [x for x in enriched if x.get("parent_span_id")]
    bottleneck = max(child_spans or enriched, key=lambda x: float(x["duration_ms"] or 0.0))
    failing = [x for x in enriched if x["status"] != "ok"]
    req_ids = [s.request_id for s in spans if s.request_id]

    log_q = db.query(LogEvent).filter(LogEvent.service_id.in_(allowed_sids))
    if req_ids:
        log_q = log_q.filter(or_(LogEvent.trace_id == trace_id, LogEvent.request_id.in_(req_ids)))
    else:
        log_q = log_q.filter(LogEvent.trace_id == trace_id)
    logs = log_q.order_by(LogEvent.timestamp.asc(), LogEvent.id.asc()).limit(100).all()

    alerts = (
        db.query(Alert)
        .filter(Alert.trace_id == trace_id, Alert.service_id.in_(allowed_sids))
        .order_by(Alert.id.desc())
        .limit(20)
        .all()
    )

    return {
        "trace_id": trace_id,
        "service_names": sorted({s.service_name for s in spans}),
        "start_time": iso(t0),
        "total_duration_ms": round(total_ms, 2),
        "span_count": len(enriched),
        "error_count": len(failing),
        "bottleneck_span": {
            "span_id": bottleneck.get("span_id"),
            "name": bottleneck.get("name"),
            "service_name": bottleneck.get("service_name"),
            "duration_ms": bottleneck.get("duration_ms"),
            "pct_of_trace": round((float(bottleneck.get("duration_ms") or 0.0) / total_ms) * 100.0, 1),
        },
        "failing_spans": [{"span_id": f.get("span_id"), "name": f.get("name"), "duration_ms": f.get("duration_ms")} for f in failing],
        "spans": enriched,
        "logs": [serializers.log_dict(l) for l in logs],
        "alerts": [serializers.alert_dict(a) for a in alerts],
    }
