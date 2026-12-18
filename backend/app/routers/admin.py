from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import ApiKey, AuditLog, Membership, Organization, Project, ProjectSettings, Service, User
from ..schemas import ApiKeyCreateIn, MembershipIn, ProjectCreateIn, ProjectSettingsIn, RoleUpdateIn, ServiceCreateIn
from ..services.auth import get_current_user, get_project_or_404, get_service_or_404, log_audit, require_org_role, require_project_role
from ..services.bootstrap import ensure_settings
from ..utils import hash_password, hash_token, new_token, utcnow

router = APIRouter(prefix="/api", tags=["admin"])


@router.get("/orgs")
def list_orgs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Organization, Membership.role)
        .join(Membership, Membership.org_id == Organization.id)
        .filter(Membership.user_id == user.id)
        .order_by(Organization.id.asc())
        .all()
    )
    return [serializers.org_dict(o, role=role) for o, role in rows]


@router.get("/orgs/{org_id}/projects")
def list_projects(org_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "viewer")
    rows = db.query(Project).filter(Project.org_id == org_id).order_by(Project.id.asc()).all()
    return [serializers.project_dict(p) for p in rows]


@router.post("/orgs/{org_id}/projects", status_code=201)
def create_project(org_id: int, payload: ProjectCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "admin")
    name = payload.name.strip()
    exists = db.query(Project).filter(Project.org_id == org_id, Project.name == name).first()
    if exists:
        raise HTTPException(status_code=409, detail="Project name already exists")
    p = Project(org_id=org_id, name=name, created_at=utcnow())
    db.add(p)
    db.flush()
    ensure_settings(db, p.id)
    log_audit(db, org_id=org_id, user_id=user.id, action="project.create", target_type="project", target_id=p.id, details={"name": name})
    db.commit()
    db.refresh(p)
    return serializers.project_dict(p)


@router.get("/projects/{project_id}/services")
def list_services(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    rows = db.query(Service).filter(Service.project_id == project_id).order_by(Service.id.asc()).all()
    return [serializers.service_dict(s) for s in rows]


@router.post("/projects/{project_id}/services", status_code=201)
def create_service(project_id: int, payload: ServiceCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_role(db, user, project_id, "admin")
    name = payload.name.strip()
    exists = db.query(Service).filter(Service.project_id == project_id, Service.name == name).first()
    if exists:
        raise HTTPException(status_code=409, detail="Service name already exists")
    s = Service(project_id=project_id, name=name, created_at=utcnow())
    db.add(s)
    db.flush()
    log_audit(db, org_id=project.org_id, user_id=user.id, action="service.create", target_type="service", target_id=s.id, details={"name": name, "project_id": project_id})
    db.commit()
    db.refresh(s)
    return serializers.service_dict(s)


@router.get("/orgs/{org_id}/members")
def list_members(org_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "viewer")
    rows = (
        db.query(Membership, User)
        .join(User, User.id == Membership.user_id)
        .filter(Membership.org_id == org_id)
        .order_by(Membership.id.asc())
        .all()
    )
    return [serializers.membership_dict(m, u) for m, u in rows]


@router.post("/orgs/{org_id}/members", status_code=201)
def add_member(org_id: int, payload: MembershipIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "admin")
    email = payload.email.lower().strip()
    member_user = db.query(User).filter(User.email == email).first()
    if not member_user:
        member_user = User(
            email=email,
            name=(payload.name or email.split("@")[0]).strip(),
            password_hash=hash_password(new_token(12)),
            is_active=True,
            created_at=utcnow(),
        )
        db.add(member_user)
        db.flush()
    existing = db.query(Membership).filter(Membership.org_id == org_id, Membership.user_id == member_user.id).first()
    if existing:
        raise HTTPException(status_code=409, detail="User is already a member")
    m = Membership(org_id=org_id, user_id=member_user.id, role=payload.role, created_at=utcnow())
    db.add(m)
    log_audit(db, org_id=org_id, user_id=user.id, action="member.add", target_type="membership", target_id=member_user.id, details={"email": email, "role": payload.role})
    db.commit()
    db.refresh(m)
    return serializers.membership_dict(m, member_user)


@router.patch("/orgs/{org_id}/members/{member_user_id}")
def update_member_role(org_id: int, member_user_id: int, payload: RoleUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "admin")
    m = db.query(Membership).filter(Membership.org_id == org_id, Membership.user_id == member_user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    m.role = payload.role
    log_audit(db, org_id=org_id, user_id=user.id, action="member.role_update", target_type="membership", target_id=member_user_id, details={"role": payload.role})
    db.commit()
    u = db.get(User, member_user_id)
    return serializers.membership_dict(m, u)


@router.delete("/orgs/{org_id}/members/{member_user_id}")
def remove_member(org_id: int, member_user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "admin")
    m = db.query(Membership).filter(Membership.org_id == org_id, Membership.user_id == member_user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    db.delete(m)
    log_audit(db, org_id=org_id, user_id=user.id, action="member.remove", target_type="membership", target_id=member_user_id)
    db.commit()
    return {"ok": True}


@router.get("/projects/{project_id}/api-keys")
def list_api_keys(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    rows = (
        db.query(ApiKey, Service.name)
        .join(Service, Service.id == ApiKey.service_id)
        .filter(ApiKey.project_id == project_id)
        .order_by(ApiKey.id.desc())
        .all()
    )
    return [serializers.api_key_dict(k, service_name=sname) for k, sname in rows]


@router.post("/projects/{project_id}/services/{service_id}/api-keys", status_code=201)
def create_api_key(project_id: int, service_id: int, payload: ApiKeyCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_role(db, user, project_id, "admin")
    svc = get_service_or_404(db, service_id)
    if svc.project_id != project_id:
        raise HTTPException(status_code=400, detail="Service does not belong to project")
    plain = "sk_" + new_token(24)
    row = ApiKey(
        project_id=project_id,
        service_id=service_id,
        name=payload.name.strip(),
        key_prefix=plain[:12],
        key_hash=hash_token(plain),
        created_at=utcnow(),
        last_used_at=None,
        revoked_at=None,
        created_by=user.id,
    )
    db.add(row)
    log_audit(db, org_id=project.org_id, user_id=user.id, action="api_key.create", target_type="api_key", target_id=service_id, details={"service_id": service_id, "name": row.name})
    db.commit()
    db.refresh(row)
    return serializers.api_key_dict(row, service_name=svc.name, plain_key=plain)


@router.post("/projects/{project_id}/api-keys/{key_id}/revoke")
def revoke_api_key(project_id: int, key_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_role(db, user, project_id, "admin")
    row = db.get(ApiKey, key_id)
    if not row or row.project_id != project_id:
        raise HTTPException(status_code=404, detail="API key not found")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        log_audit(db, org_id=project.org_id, user_id=user.id, action="api_key.revoke", target_type="api_key", target_id=key_id)
        db.commit()
        db.refresh(row)
    return serializers.api_key_dict(row)


@router.get("/projects/{project_id}/settings")
def get_settings(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_role(db, user, project_id, "viewer")
    s = ensure_settings(db, project_id)
    db.commit()
    return serializers.settings_dict(s)


@router.put("/projects/{project_id}/settings")
def update_settings(project_id: int, payload: ProjectSettingsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_role(db, user, project_id, "admin")
    s = ensure_settings(db, project_id)
    for k, v in payload.model_dump().items():
        setattr(s, k, v)
    s.updated_at = utcnow()
    log_audit(db, org_id=project.org_id, user_id=user.id, action="project.settings_update", target_type="project", target_id=project_id, details=payload.model_dump())
    db.commit()
    db.refresh(s)
    return serializers.settings_dict(s)


@router.get("/orgs/{org_id}/audit")
def list_audit(org_id: int, limit: int = 100, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_role(db, user, org_id, "admin")
    limit = max(1, min(limit, 500))
    rows = (
        db.query(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.user_id)
        .filter(AuditLog.org_id == org_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [serializers.audit_dict(a, user_email=email) for a, email in rows]
