import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import Membership, Organization, PasswordResetToken, Project, Service, User
from ..schemas import LoginIn, PasswordResetConfirmIn, PasswordResetRequestIn, SignupIn
from ..services.auth import get_current_user, log_audit
from ..services.bootstrap import ensure_settings
from ..utils import as_utc, create_access_token, hash_password, hash_token, new_token, reset_expiry, utcnow, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_payload(db: Session, user: User):
    memberships = db.query(Membership).filter(Membership.user_id == user.id).all()
    orgs = []
    for m in memberships:
        org = db.get(Organization, m.org_id)
        if org:
            orgs.append(serializers.org_dict(org, role=m.role))
    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "user": serializers.user_dict(user), "orgs": orgs}


@router.post("/signup")
def signup(payload: SignupIn, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
        created_at=utcnow(),
    )
    db.add(user)
    db.flush()

    org = Organization(name=payload.org_name.strip(), created_at=utcnow())
    db.add(org)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="admin", created_at=utcnow()))
    project = Project(org_id=org.id, name="Default Project", created_at=utcnow())
    db.add(project)
    db.flush()
    ensure_settings(db, project.id)
    db.add(Service(project_id=project.id, name="auth-api", created_at=utcnow()))
    log_audit(db, org_id=org.id, user_id=user.id, action="auth.signup", target_type="user", target_id=user.id)
    db.commit()
    db.refresh(user)
    return _auth_payload(db, user)


@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="User is inactive")
    # pick an org for audit context
    mem = db.query(Membership).filter(Membership.user_id == user.id).first()
    log_audit(db, org_id=mem.org_id if mem else None, user_id=user.id, action="auth.login", target_type="user", target_id=user.id,
              details={"ip": request.client.host if request.client else None})
    db.commit()
    return _auth_payload(db, user)


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = db.query(Membership).filter(Membership.user_id == user.id).all()
    orgs = []
    for m in memberships:
        org = db.get(Organization, m.org_id)
        if org:
            orgs.append(serializers.org_dict(org, role=m.role))
    return {"user": serializers.user_dict(user), "orgs": orgs}


@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    mem = db.query(Membership).filter(Membership.user_id == user.id).first()
    log_audit(db, org_id=mem.org_id if mem else None, user_id=user.id, action="auth.logout", target_type="user", target_id=user.id)
    db.commit()
    return {"ok": True}


@router.post("/password-reset/request")
def request_password_reset(payload: PasswordResetRequestIn, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    expose = os.environ.get("SENTINEL_EXPOSE_RESET_TOKEN", "1") == "1"
    protected_demo = {"admin@sentinel.local", "demo@sentinel.local", "viewer@sentinel.local"}
    user = db.query(User).filter(User.email == email).first()
    # Always return ok to avoid account enumeration.
    token_out = None
    if user and (expose or email not in protected_demo):
        token = new_token(24)
        row = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=reset_expiry(),
            used_at=None,
            created_at=utcnow(),
        )
        db.add(row)
        mem = db.query(Membership).filter(Membership.user_id == user.id).first()
        log_audit(db, org_id=mem.org_id if mem else None, user_id=user.id, action="auth.password_reset_requested", target_type="user", target_id=user.id)
        db.commit()
        if expose:
            token_out = token
            print(f"[sentinel] password reset token for {email}: {token}")
    return {"ok": True, "reset_token": token_out, "note": "In local dev the token is returned; in production token delivery is disabled."}


@router.post("/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirmIn, db: Session = Depends(get_db)):
    row = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == hash_token(payload.token)).first()
    if not row or row.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or used reset token")
    if as_utc(row.expires_at) < utcnow():
        raise HTTPException(status_code=400, detail="Reset token expired")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=400, detail="Invalid reset token")
    user.password_hash = hash_password(payload.new_password)
    row.used_at = utcnow()
    mem = db.query(Membership).filter(Membership.user_id == user.id).first()
    log_audit(db, org_id=mem.org_id if mem else None, user_id=user.id, action="auth.password_reset_confirmed", target_type="user", target_id=user.id)
    db.commit()
    return {"ok": True}
