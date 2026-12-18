import random
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Service, ServiceDependency
from ..schemas import InjectIn, SimStartIn
from ..services import pipeline
from ..services.auth import get_current_user, require_project_role, resolve_service_for_user
from ..services.simulator import INJECTION_TYPES, apply_injection, emit_correlated_telemetry, gen_normal, simulator
from ..utils import utcnow

router = APIRouter(prefix="/api/simulate", tags=["simulate"])


@router.get("/status")
def status(service_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    svc, _project, _role = resolve_service_for_user(db, user, service_id=service_id)
    st = simulator.status(svc.id)
    st["service_name"] = svc.name
    st["service_id"] = svc.id
    return st


@router.post("/start")
async def start(payload: SimStartIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not payload.service_id:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, project, _role = resolve_service_for_user(db, user, service_id=payload.service_id)
    require_project_role(db, user, project.id, "member")
    return await simulator.start(service_id=svc.id, service_name=svc.name, seed=payload.seed)


@router.post("/stop")
async def stop(payload: SimStartIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not payload.service_id:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, project, _role = resolve_service_for_user(db, user, service_id=payload.service_id)
    require_project_role(db, user, project.id, "member")
    return await simulator.stop(svc.id)


@router.post("/inject")
def inject(payload: InjectIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not payload.service_id:
        raise HTTPException(status_code=400, detail="service_id is required")
    if payload.type not in INJECTION_TYPES:
        raise HTTPException(status_code=400, detail=f"Unknown injection type. Choose one of: {', '.join(INJECTION_TYPES)}")
    svc, project, _role = resolve_service_for_user(db, user, service_id=payload.service_id)
    require_project_role(db, user, project.id, "member")
    try:
        return simulator.inject(svc.id, payload.type, duration_s=payload.duration_s, magnitude=payload.magnitude)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/telemetry-burst")
def telemetry_burst(payload: InjectIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not payload.service_id:
        raise HTTPException(status_code=400, detail="service_id is required")
    svc, project, _role = resolve_service_for_user(db, user, service_id=payload.service_id)
    require_project_role(db, user, project.id, "member")
    scenario = payload.type if payload.type in INJECTION_TYPES else "latency_spike"
    return simulator.emit_demo_burst(svc.id, svc.name, scenario=scenario)


@router.post("/cascade")
def simulate_cascade(payload: SimStartIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Create/use a 3-tier microservice chain and inject a cross-service cascading failure."""
    if not payload.service_id:
        raise HTTPException(status_code=400, detail="service_id is required")
    auth_svc, project, _role = resolve_service_for_user(db, user, service_id=payload.service_id)
    require_project_role(db, user, project.id, "member")

    def _ensure_svc(name: str):
        s = db.query(Service).filter(Service.project_id == project.id, Service.name == name).first()
        if not s:
            s = Service(project_id=project.id, name=name, created_at=utcnow())
            db.add(s)
            db.flush()
        return s

    gw = _ensure_svc("api-gateway")
    db_svc = _ensure_svc("user-db")

    def _ensure_dep(src_id: int, tgt_id: int, kind: str):
        if src_id == tgt_id:
            return
        ex = db.query(ServiceDependency).filter(
            ServiceDependency.project_id == project.id,
            ServiceDependency.source_service_id == src_id,
            ServiceDependency.target_service_id == tgt_id,
        ).first()
        if not ex:
            db.add(ServiceDependency(project_id=project.id, source_service_id=src_id, target_service_id=tgt_id, kind=kind, created_at=utcnow()))
            db.flush()

    _ensure_dep(gw.id, auth_svc.id, "http")
    _ensure_dep(auth_svc.id, db_svc.id, "sql")
    db.commit()

    rng = random.Random(payload.seed or 404)
    base_t = utcnow() - timedelta(minutes=3)

    def _warm_and_spike(svc_obj: Service, inj: str, pod: str, trace_id: str):
        # Ensure at least 22 baseline ticks exist for clean z-score detection
        for i in range(22):
            p = gen_normal(rng)
            p.update({
                "timestamp": base_t + timedelta(seconds=3 * i),
                "service_name": svc_obj.name,
                "cluster": "prod-us-east-1",
                "namespace": "production",
                "pod_name": pod,
                "node_name": "ip-10-0-14-82",
                "source": "cascade_sim",
            })
            pipeline.ingest(p, service_id=svc_obj.id, project_id=project.id)
        sp = gen_normal(rng)
        apply_injection(sp, inj, rng)
        sp.update({
            "timestamp": utcnow(),
            "service_name": svc_obj.name,
            "cluster": "prod-us-east-1",
            "namespace": "production",
            "pod_name": pod,
            "node_name": "ip-10-0-14-82",
            "trace_id": trace_id,
            "request_id": f"req-{trace_id}",
            "source": "cascade_sim",
        })
        res = pipeline.ingest(sp, service_id=svc_obj.id, project_id=project.id)
        emit_correlated_telemetry(svc_obj.id, svc_obj.name, sp, [inj], rng, force_trace=True)
        return res

    trace_id = f"tr-cascade-{rng.randint(1000, 9999)}"
    r_gw = _warm_and_spike(gw, "traffic_surge", "api-gateway-6b8c4-9k2p", trace_id)
    r_auth = _warm_and_spike(auth_svc, "latency_spike", "auth-api-7d9f6c8b4-xk2p9", trace_id)
    r_db = _warm_and_spike(db_svc, "cpu_spike", "user-db-0", trace_id)

    return {
        "trace_id": trace_id,
        "chain": [gw.name, auth_svc.name, db_svc.name],
        "incidents": {
            gw.name: r_gw["incident"]["id"] if r_gw.get("incident") else None,
            auth_svc.name: r_auth["incident"]["id"] if r_auth.get("incident") else None,
            db_svc.name: r_db["incident"]["id"] if r_db.get("incident") else None,
        },
    }
