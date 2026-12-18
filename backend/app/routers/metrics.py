import asyncio
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import Metric, User
from ..schemas import MetricIn
from ..services import pipeline
from ..services.auth import get_api_key_service, get_current_user, resolve_service_for_user
from ..utils import as_utc, decode_access_token, utcnow

router = APIRouter(prefix="/api/metrics", tags=["metrics"])
bearer = HTTPBearer(auto_error=False)


@router.post("", status_code=201)
async def post_metric(
    payload: MetricIn,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    point = payload.model_dump()
    key_ctx = get_api_key_service(db, x_api_key)
    service_id = None
    project_id = None

    if key_ctx:
        svc, project, _key = key_ctx
        service_id = svc.id
        project_id = project.id
        point["service_name"] = svc.name
    elif creds and creds.credentials:
        # bearer-authenticated ingestion (member/admin). service_name must resolve.
        try:
            p = decode_access_token(creds.credentials)
            user = db.get(User, int(p.get("sub")))
        except Exception:
            user = None
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="Invalid bearer token")
        svc_name = payload.service_name
        if not svc_name:
            raise HTTPException(status_code=400, detail="service_name is required when using bearer auth")
        svc, project, role = resolve_service_for_user(db, user, service_name=svc_name)
        if role not in ("admin", "member"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        service_id = svc.id
        project_id = project.id
        point["service_name"] = svc.name
    else:
        raise HTTPException(status_code=401, detail="X-API-Key or bearer token required for ingestion")

    point["timestamp"] = as_utc(payload.timestamp) if payload.timestamp else utcnow()
    result = await asyncio.to_thread(pipeline.ingest, point, service_id=service_id, project_id=project_id)
    metric = result["metric"]
    return {
        "id": metric["id"],
        "requests_per_min": metric["requests_per_min"],
        "anomaly": result["alert"] is not None,
        "metric": metric,
    }


@router.get("/latest")
def latest(
    service_id: Optional[int] = Query(default=None),
    limit: int = 200,
    since: Optional[datetime] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if service_id is None:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 500))
    q = db.query(Metric).filter(Metric.service_id == svc.id)
    if since is not None:
        q = q.filter(Metric.timestamp > as_utc(since))
    rows = q.order_by(Metric.id.desc()).limit(limit).all()
    rows.reverse()
    return [serializers.metric_dict(r) for r in rows]
