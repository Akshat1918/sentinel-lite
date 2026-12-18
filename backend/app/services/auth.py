import json
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..models import ApiKey, AuditLog, Membership, Organization, Project, Service, User
from ..utils import as_utc, decode_access_token, hash_token, utcnow

bearer = HTTPBearer(auto_error=False)
ROLE_RANK = {"viewer": 1, "member": 2, "admin": 3}


def log_audit(db: Session, *, org_id=None, user_id=None, action: str, target_type=None, target_id=None, details=None):
    db.add(
        AuditLog(
            org_id=org_id,
            user_id=user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details_json=json.dumps(details, default=str) if details is not None else None,
            created_at=utcnow(),
        )
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not creds or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    try:
        payload = decode_access_token(creds.credentials)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


def get_optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    if not creds:
        return None
    try:
        return get_current_user(creds, db)
    except HTTPException:
        return None


def get_user_org_role(db: Session, user_id: int, org_id: int) -> str | None:
    m = db.query(Membership).filter(Membership.org_id == org_id, Membership.user_id == user_id).first()
    return m.role if m else None


def require_org_role(db: Session, user: User, org_id: int, min_role: str):
    role = get_user_org_role(db, user.id, org_id)
    if not role or ROLE_RANK.get(role, 0) < ROLE_RANK[min_role]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return role


def get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def get_service_or_404(db: Session, service_id: int) -> Service:
    svc = db.get(Service, service_id)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    return svc


def require_project_role(db: Session, user: User, project_id: int, min_role: str):
    project = get_project_or_404(db, project_id)
    role = require_org_role(db, user, project.org_id, min_role)
    return project, role


def require_service_role(db: Session, user: User, service_id: int, min_role: str):
    svc = get_service_or_404(db, service_id)
    project = get_project_or_404(db, svc.project_id)
    role = require_org_role(db, user, project.org_id, min_role)
    return svc, project, role


def list_accessible_service_ids(db: Session, user: User, project_id: int | None = None):
    q = (
        db.query(Service.id)
        .join(Project, Project.id == Service.project_id)
        .join(Membership, Membership.org_id == Project.org_id)
        .filter(Membership.user_id == user.id)
    )
    if project_id is not None:
        q = q.filter(Service.project_id == project_id)
    return [sid for (sid,) in q.all()]


def resolve_service_for_user(db: Session, user: User, *, service_id: int | None = None, service_name: str | None = None, project_id: int | None = None):
    q = (
        db.query(Service, Project)
        .join(Project, Project.id == Service.project_id)
        .join(Membership, Membership.org_id == Project.org_id)
        .filter(Membership.user_id == user.id)
    )
    if service_id is not None:
        q = q.filter(Service.id == service_id)
    if service_name is not None:
        q = q.filter(Service.name == service_name)
    if project_id is not None:
        q = q.filter(Service.project_id == project_id)
    row = q.first()
    if not row:
        raise HTTPException(status_code=404, detail="Service not found or not accessible")
    svc, project = row
    role = get_user_org_role(db, user.id, project.org_id)
    return svc, project, role


def get_api_key_service(db: Session, x_api_key: str | None) -> tuple[Service, Project, ApiKey] | None:
    if not x_api_key:
        return None
    kh = hash_token(x_api_key)
    row = (
        db.query(ApiKey, Service, Project)
        .join(Service, Service.id == ApiKey.service_id)
        .join(Project, Project.id == Service.project_id)
        .filter(ApiKey.key_hash == kh, ApiKey.revoked_at.is_(None))
        .first()
    )
    if not row:
        raise HTTPException(status_code=401, detail="Invalid API key")
    key, svc, project = row
    key.last_used_at = utcnow()
    db.add(key)
    db.commit()
    return svc, project, key
