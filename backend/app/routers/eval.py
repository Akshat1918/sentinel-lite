import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..models import EvalRun
from ..schemas import EvalIn
from ..services import evaluator
from ..services.auth import get_current_user, require_project_role, resolve_service_for_user

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/run")
async def run_eval(payload: EvalIn | None = None, user=Depends(get_current_user), db: Session = Depends(get_db)):
    body = payload or EvalIn()
    service_id = body.service_id
    project_id = None
    if service_id is not None:
        svc, project, _role = resolve_service_for_user(db, user, service_id=service_id)
        require_project_role(db, user, project.id, "member")
        service_id = svc.id
        project_id = project.id
    else:
        # fallback: require at least one accessible project? use first accessible service/project context not needed; keep eval global but adminless
        pass
    return await asyncio.to_thread(evaluator.run_scripted, body.seed, service_id=service_id, project_id=project_id)


@router.get("/runs")
def list_runs(limit: int = 10, project_id: int | None = Query(default=None), user=Depends(get_current_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 50))
    q = db.query(EvalRun)
    if project_id is not None:
        require_project_role(db, user, project_id, "viewer")
        q = q.filter(EvalRun.project_id == project_id)
    else:
        # only show runs user can access by project membership
        from ..models import Membership, Project
        allowed = db.query(Project.id).join(Membership, Membership.org_id == Project.org_id).filter(Membership.user_id == user.id)
        q = q.filter((EvalRun.project_id.in_(allowed)) | (EvalRun.project_id.is_(None)))
    rows = q.order_by(EvalRun.id.desc()).limit(limit).all()
    return [serializers.eval_dict(r) for r in rows]
