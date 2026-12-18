from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import Alert, Incident, Project
from ..services.auth import get_current_user, log_audit, require_project_role, resolve_service_for_user
from ..services.ws_manager import ws_manager

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
def list_alerts(
    limit: int = 50,
    service_id: Optional[int] = Query(default=None),
    severity: Optional[str] = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if service_id is None:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    limit = max(1, min(limit, 200))
    q = db.query(Alert).filter(Alert.service_id == svc.id)
    if severity:
        q = q.filter(Alert.severity == severity)
    rows = q.order_by(Alert.id.desc()).limit(limit).all()
    return [serializers.alert_dict(a) for a in rows]


@router.post("/{alert_id}/ack")
def ack_alert(alert_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    if alert.project_id is None:
        raise HTTPException(status_code=403, detail="Alert is not tenant-scoped")
    project, _role = require_project_role(db, user, alert.project_id, "member")
    alert.acknowledged = True
    # also ack incident if exists
    if alert.incident_id:
        inc = db.get(Incident, alert.incident_id)
        if inc and inc.status == "open":
            inc.status = "ack"
            db.add(inc)
            db.flush()
            ws_manager.publish({"type": "incident", "data": serializers.incident_dict(inc)})
    log_audit(db, org_id=project.org_id, user_id=user.id, action="alert.ack", target_type="alert", target_id=alert.id, details={"incident_id": alert.incident_id})
    db.commit()
    db.refresh(alert)
    return serializers.alert_dict(alert)
