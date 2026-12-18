import asyncio
import os
import random
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from .config import DEFAULT_SERVICE, SIM_SEED
from .db import Base, SessionLocal, engine, get_db
from .routers import admin, alerts, auth, eval as eval_router, incidents, logs, metrics, ops, simulate, traces
from .services import pipeline  # noqa: F401
from .services.auth import list_accessible_service_ids
from .services.bootstrap import migrate, seed_demo
from .services.k8s import render_prometheus_metrics
from .services.simulator import K8S_PODS, emit_correlated_telemetry, gen_normal, simulator
from .services.ws_manager import ws_manager
from .utils import decode_access_token, utcnow
from .models import Metric, Service, User


def _warm_start_demo_service(svc: Service):
    """Pre-seed 25 normal baseline ticks on an empty DB so live charts and anomaly injections work immediately."""
    rng = random.Random(SIM_SEED)
    t0 = utcnow() - timedelta(seconds=75)
    for idx in range(25):
        pod_meta = K8S_PODS[idx % len(K8S_PODS)]
        p = gen_normal(rng)
        p.update({
            "service_name": svc.name,
            "service_id": svc.id,
            "timestamp": t0 + timedelta(seconds=3 * idx),
            "source": "simulator",
            "cluster": pod_meta["cluster"],
            "namespace": pod_meta["namespace"],
            "pod_name": pod_meta["pod_name"],
            "node_name": pod_meta["node_name"],
            "trace_id": f"tr-init-{idx:02d}",
            "request_id": f"req-init-{idx:02d}",
        })
        pipeline.ingest(p, service_id=svc.id, project_id=svc.project_id)
        if idx in (23, 24):
            emit_correlated_telemetry(svc.id, svc.name, p, [], rng, force_trace=True)


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(bind=engine)
    migrate()
    demo = seed_demo()
    ws_manager.attach_loop(asyncio.get_running_loop())
    if os.environ.get("SENTINEL_AUTOSTART", "1") == "1":
        db = SessionLocal()
        try:
            svc = db.get(Service, demo["service_id"])
            has_metrics = bool(svc and db.query(Metric.id).filter(Metric.service_id == svc.id).first())
        finally:
            db.close()
        if svc:
            if not has_metrics:
                _warm_start_demo_service(svc)
            await simulator.start(service_id=svc.id, service_name=svc.name, seed=SIM_SEED)
    yield
    await simulator.stop_all()


app = FastAPI(title="SentinelLite", version="3.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(metrics.router)
app.include_router(alerts.router)
app.include_router(incidents.router)
app.include_router(simulate.router)
app.include_router(eval_router.router)
app.include_router(logs.router)
app.include_router(traces.router)
app.include_router(ops.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "sentinel-lite"}


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics(db: Session = Depends(get_db)):
    return PlainTextResponse(
        render_prometheus_metrics(db),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


WS_HEARTBEAT_SECONDS = 20


async def _ws_heartbeat(ws: WebSocket):
    try:
        while True:
            await asyncio.sleep(WS_HEARTBEAT_SECONDS)
            await ws.send_json({"type": "heartbeat", "ts": utcnow().isoformat()})
    except Exception:
        pass


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket, token: str = Query(default=""), service_id: int | None = Query(default=None)):
    if not token:
        await ws.close(code=4401)
        return
    db = SessionLocal()
    try:
        try:
            payload = decode_access_token(token)
            user = db.get(User, int(payload.get("sub")))
            if not user or not user.is_active:
                await ws.close(code=4401)
                return
        except Exception:
            await ws.close(code=4401)
            return
        allowed = list_accessible_service_ids(db, user)
        if service_id is not None and service_id not in allowed:
            await ws.close(code=4403)
            return
        scope = [service_id] if service_id is not None else allowed
    finally:
        db.close()

    await ws_manager.connect(ws, allowed_service_ids=scope)
    beat = asyncio.create_task(_ws_heartbeat(ws))
    try:
        while True:
            msg = await ws.receive_text()
            try:
                import json
                data = json.loads(msg)
                if isinstance(data, dict) and data.get("service_id"):
                    new_sid = int(data["service_id"])
                    db2 = SessionLocal()
                    try:
                        user2 = db2.get(User, int(payload.get("sub")))
                        allowed2 = list_accessible_service_ids(db2, user2) if user2 else []
                        if new_sid in allowed2:
                            ws_manager.set_allowed(ws, [new_sid])
                    finally:
                        db2.close()
            except Exception:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)
    finally:
        beat.cancel()
        ws_manager.disconnect(ws)


# Serve built frontend SPA when SENTINEL_STATIC_DIR (or ../../frontend/dist) exists
_static_dir_env = os.environ.get("SENTINEL_STATIC_DIR")
_static_dir = Path(_static_dir_env) if _static_dir_env else None
if _static_dir and _static_dir.is_dir() and (_static_dir / "index.html").is_file():
    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith(("api/", "ws/", "health", "metrics")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (_static_dir / full_path).resolve()
        if full_path and str(candidate).startswith(str(_static_dir.resolve())) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_static_dir / "index.html")
