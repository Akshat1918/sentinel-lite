from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import InjectIn, SimStartIn
from ..services.auth import get_current_user, require_project_role, resolve_service_for_user
from ..services.simulator import INJECTION_TYPES, simulator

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
