import json
import re
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import LogEvent, User
from ..schemas import LogBatchIn, LogIn
from ..services.auth import get_api_key_service, get_current_user, resolve_service_for_user
from ..services.ws_manager import ws_manager
from ..utils import as_utc, decode_access_token, iso, utcnow

router = APIRouter(prefix="/api/logs", tags=["logs"])
bearer = HTTPBearer(auto_error=False)

_RE_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_RE_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_RE_HEX = re.compile(r"\b(?:0x[0-9a-f]+|[0-9a-f]{10,})\b", re.I)
_RE_NUM = re.compile(r"(?<![a-zA-Z0-9_])\d+(?:\.\d+)?")


def normalize_log_pattern(message: str) -> str:
    s = _RE_UUID.sub("<uuid>", message or "")
    s = _RE_IP.sub("<ip>", s)
    s = _RE_HEX.sub("<id>", s)
    s = _RE_NUM.sub("<num>", s)
    return " ".join(s.split())


def _auth_log_ingest(db: Session, x_api_key: str | None, creds: HTTPAuthorizationCredentials | None, service_name: str | None):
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
async def ingest_log(
    payload: LogIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    svc, project = _auth_log_ingest(db, x_api_key, creds, payload.service_name)
    row = LogEvent(
        timestamp=as_utc(payload.timestamp) if payload.timestamp else utcnow(),
        project_id=project.id,
        service_id=svc.id,
        service_name=svc.name,
        level=payload.level.lower(),
        message=payload.message,
        trace_id=payload.trace_id,
        request_id=payload.request_id,
        namespace=payload.namespace,
        pod_name=payload.pod_name,
        attributes_json=None if payload.attributes is None else json.dumps(payload.attributes),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    out = serializers.log_dict(row)
    ws_manager.publish({"type": "log", "data": out})
    return out


@router.post("/batch", status_code=201)
async def ingest_log_batch(
    payload: LogBatchIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    rows = []
    for item in payload.items:
        svc, project = _auth_log_ingest(db, x_api_key, creds, item.service_name)
        row = LogEvent(
            timestamp=as_utc(item.timestamp) if item.timestamp else utcnow(),
            project_id=project.id,
            service_id=svc.id,
            service_name=svc.name,
            level=item.level.lower(),
            message=item.message,
            trace_id=item.trace_id,
            request_id=item.request_id,
            namespace=item.namespace,
            pod_name=item.pod_name,
            attributes_json=None if item.attributes is None else json.dumps(item.attributes),
        )
        db.add(row)
        rows.append(row)
    db.commit()
    out = []
    for r in rows:
        db.refresh(r)
        d = serializers.log_dict(r)
        out.append(d)
    if out:
        ws_manager.publish({"type": "log", "data": out[-1]})
    return {"ingested": len(out), "logs": out}


@router.get("")
def list_logs(
    service_id: int = Query(...),
    limit: int = 100,
    level: Optional[str] = None,
    q: Optional[str] = None,
    trace_id: Optional[str] = None,
    request_id: Optional[str] = None,
    pod_name: Optional[str] = None,
    namespace: Optional[str] = None,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 500))
    query = db.query(LogEvent).filter(LogEvent.service_id == svc.id)
    if level:
        levels = [lv.strip().lower() for lv in level.split(",") if lv.strip()]
        if len(levels) == 1:
            query = query.filter(LogEvent.level == levels[0])
        elif levels:
            query = query.filter(LogEvent.level.in_(levels))
    if trace_id:
        query = query.filter(LogEvent.trace_id == trace_id)
    if request_id:
        query = query.filter(LogEvent.request_id == request_id)
    if pod_name:
        query = query.filter(LogEvent.pod_name == pod_name)
    if namespace:
        query = query.filter(LogEvent.namespace == namespace)
    if since:
        query = query.filter(LogEvent.timestamp >= as_utc(since))
    if until:
        query = query.filter(LogEvent.timestamp <= as_utc(until))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                LogEvent.message.like(like),
                LogEvent.trace_id.like(like),
                LogEvent.request_id.like(like),
                LogEvent.pod_name.like(like),
            )
        )
    rows = query.order_by(LogEvent.id.desc()).limit(limit).all()
    return [serializers.log_dict(r) for r in rows]


@router.get("/patterns")
def log_patterns(
    service_id: int = Query(...),
    hours: int = 24,
    limit: int = 20,
    levels: str = "error,warn",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    cutoff = utcnow() - timedelta(hours=max(1, min(hours, 168)))
    lvl_list = [lv.strip().lower() for lv in levels.split(",") if lv.strip()] or ["error", "warn"]
    rows = (
        db.query(LogEvent)
        .filter(
            LogEvent.service_id == svc.id,
            LogEvent.timestamp >= cutoff,
            LogEvent.level.in_(lvl_list),
        )
        .order_by(LogEvent.id.desc())
        .limit(1000)
        .all()
    )
    groups = {}
    for r in rows:
        sig = normalize_log_pattern(r.message)
        key = (r.level, sig)
        g = groups.get(key)
        if g is None:
            groups[key] = {
                "signature": sig,
                "level": r.level,
                "count": 1,
                "sample_message": r.message,
                "last_seen": iso(r.timestamp),
                "sample_trace_id": r.trace_id,
                "pods": [r.pod_name] if r.pod_name else [],
            }
        else:
            g["count"] += 1
            if not g["sample_trace_id"] and r.trace_id:
                g["sample_trace_id"] = r.trace_id
            if r.pod_name and r.pod_name not in g["pods"]:
                g["pods"].append(r.pod_name)
    out = sorted(groups.values(), key=lambda x: (-x["count"], x["last_seen"]))
    return out[: max(1, min(limit, 50))]
