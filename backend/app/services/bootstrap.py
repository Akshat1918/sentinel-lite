"""Lightweight startup migration + demo seed.

This project uses SQLite without Alembic. On startup we:
- create missing tables
- add missing columns for Phase 2+
- seed a demo org/project/service/admin so the existing demo still works
- backfill legacy rows (service_name only) into the demo service/project
"""
from sqlalchemy import inspect, text

from ..config import (
    COOLDOWN_SECONDS,
    DEFAULT_ADMIN_EMAIL,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ORG,
    DEFAULT_PROJECT,
    DEFAULT_SERVICE,
    IF_MIN_CORROBORATE,
    INCIDENT_MERGE_SECONDS,
    INCIDENT_RESOLVE_SECONDS,
    Z_CORROBORATE,
    Z_FLAG,
    Z_STRONG,
    Z_STRONG_SINGLE,
)
from ..db import SessionLocal, engine
from ..models import (
    ApiKey,
    Membership,
    Organization,
    Project,
    ProjectSettings,
    Service,
    User,
)
from ..utils import hash_password, hash_token, new_token, utcnow


def _add_column(table: str, col: str, ddl: str):
    cols = {c["name"] for c in inspect(engine).get_columns(table)}
    if col not in cols:
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))


def migrate():
    insp = inspect(engine)
    tables = set(insp.get_table_names())

    # Add tenant columns to legacy tables
    if "metrics" in tables:
        _add_column("metrics", "service_id", "service_id INTEGER")
        _add_column("metrics", "project_id", "project_id INTEGER")
        _add_column("metrics", "namespace", "namespace VARCHAR(120)")
        _add_column("metrics", "pod_name", "pod_name VARCHAR(160)")
        _add_column("metrics", "node_name", "node_name VARCHAR(160)")
        _add_column("metrics", "cluster", "cluster VARCHAR(120)")
        _add_column("metrics", "trace_id", "trace_id VARCHAR(120)")
        _add_column("metrics", "request_id", "request_id VARCHAR(120)")
    if "alerts" in tables:
        _add_column("alerts", "service_id", "service_id INTEGER")
        _add_column("alerts", "project_id", "project_id INTEGER")
        _add_column("alerts", "namespace", "namespace VARCHAR(120)")
        _add_column("alerts", "pod_name", "pod_name VARCHAR(160)")
        _add_column("alerts", "node_name", "node_name VARCHAR(160)")
        _add_column("alerts", "cluster", "cluster VARCHAR(120)")
        _add_column("alerts", "trace_id", "trace_id VARCHAR(120)")
        _add_column("alerts", "request_id", "request_id VARCHAR(120)")
        _add_column("alerts", "confidence", "confidence FLOAT")
    if "incidents" in tables:
        _add_column("incidents", "service_id", "service_id INTEGER")
        _add_column("incidents", "project_id", "project_id INTEGER")
        _add_column("incidents", "namespace", "namespace VARCHAR(120)")
        _add_column("incidents", "pod_name", "pod_name VARCHAR(160)")
        _add_column("incidents", "node_name", "node_name VARCHAR(160)")
        _add_column("incidents", "cluster", "cluster VARCHAR(120)")
        _add_column("incidents", "confidence", "confidence FLOAT")
        _add_column("incidents", "remediation_json", "remediation_json TEXT")
        _add_column("incidents", "correlation_json", "correlation_json TEXT")
    if "eval_runs" in tables:
        _add_column("eval_runs", "project_id", "project_id INTEGER")
        _add_column("eval_runs", "service_id", "service_id INTEGER")


def ensure_settings(db, project_id: int):
    s = db.get(ProjectSettings, project_id)
    if s:
        return s
    s = ProjectSettings(
        project_id=project_id,
        z_flag=Z_FLAG,
        z_strong_single=Z_STRONG_SINGLE,
        z_corroborate=Z_CORROBORATE,
        if_min_corroborate=IF_MIN_CORROBORATE,
        z_strong=Z_STRONG,
        cooldown_seconds=COOLDOWN_SECONDS,
        merge_seconds=INCIDENT_MERGE_SECONDS,
        resolve_seconds=INCIDENT_RESOLVE_SECONDS,
        updated_at=utcnow(),
    )
    db.add(s)
    db.flush()
    return s


def seed_demo():
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.name == DEFAULT_ORG).first()
        if not org:
            org = Organization(name=DEFAULT_ORG, created_at=utcnow())
            db.add(org)
            db.flush()

        admin = db.query(User).filter(User.email == DEFAULT_ADMIN_EMAIL.lower()).first()
        if not admin:
            admin = User(
                email=DEFAULT_ADMIN_EMAIL.lower(),
                name="Admin",
                password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
                is_active=True,
                created_at=utcnow(),
            )
            db.add(admin)
            db.flush()

        mem = (
            db.query(Membership)
            .filter(Membership.org_id == org.id, Membership.user_id == admin.id)
            .first()
        )
        if not mem:
            db.add(Membership(org_id=org.id, user_id=admin.id, role="admin", created_at=utcnow()))

        # Seed a read-only demo viewer user and an interactive demo member user
        for demo_email, demo_name, demo_pw, demo_role in (
            ("viewer@sentinel.local", "Demo Viewer", "viewer123", "viewer"),
            ("demo@sentinel.local", "Interactive Demo", "demo1234", "member"),
        ):
            du = db.query(User).filter(User.email == demo_email).first()
            if not du:
                du = User(
                    email=demo_email,
                    name=demo_name,
                    password_hash=hash_password(demo_pw),
                    is_active=True,
                    created_at=utcnow(),
                )
                db.add(du)
                db.flush()

            d_mem = (
                db.query(Membership)
                .filter(Membership.org_id == org.id, Membership.user_id == du.id)
                .first()
            )
            if not d_mem:
                db.add(Membership(org_id=org.id, user_id=du.id, role=demo_role, created_at=utcnow()))

        project = (
            db.query(Project)
            .filter(Project.org_id == org.id, Project.name == DEFAULT_PROJECT)
            .first()
        )
        if not project:
            project = Project(org_id=org.id, name=DEFAULT_PROJECT, created_at=utcnow())
            db.add(project)
            db.flush()

        ensure_settings(db, project.id)

        service = (
            db.query(Service)
            .filter(Service.project_id == project.id, Service.name == DEFAULT_SERVICE)
            .first()
        )
        if not service:
            service = Service(project_id=project.id, name=DEFAULT_SERVICE, created_at=utcnow())
            db.add(service)
            db.flush()

        # Ensure a default API key exists (deterministic for local demo).
        plain = "sk_demo_local_dev_key_1234567890"
        kh = hash_token(plain)
        existing_key = db.query(ApiKey).filter(ApiKey.key_hash == kh).first()
        if not existing_key:
            db.add(
                ApiKey(
                    project_id=project.id,
                    service_id=service.id,
                    name="Default demo key",
                    key_prefix=plain[:12],
                    key_hash=kh,
                    created_at=utcnow(),
                    last_used_at=None,
                    revoked_at=None,
                    created_by=admin.id,
                )
            )
            print(f"[sentinel] demo API key (save this): {plain}")

        # Backfill legacy rows
        db.execute(
            text(
                "UPDATE metrics SET project_id=:pid, service_id=:sid "
                "WHERE (project_id IS NULL OR service_id IS NULL) AND service_name=:name"
            ),
            {"pid": project.id, "sid": service.id, "name": DEFAULT_SERVICE},
        )
        db.execute(
            text(
                "UPDATE alerts SET project_id=:pid, service_id=:sid "
                "WHERE (project_id IS NULL OR service_id IS NULL) AND service_name=:name"
            ),
            {"pid": project.id, "sid": service.id, "name": DEFAULT_SERVICE},
        )
        db.execute(
            text(
                "UPDATE incidents SET project_id=:pid, service_id=:sid "
                "WHERE (project_id IS NULL OR service_id IS NULL) AND service_name=:name"
            ),
            {"pid": project.id, "sid": service.id, "name": DEFAULT_SERVICE},
        )

        db.commit()
        return {"org_id": org.id, "project_id": project.id, "service_id": service.id, "admin_email": admin.email}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
