"""Core ingestion pipeline.

store metric -> features -> detectors -> incident engine -> RCA/correlation -> broadcast
"""
import hashlib
import json
import threading

from sqlalchemy import func

from .. import serializers
from ..config import (
    COOLDOWN_SECONDS,
    DEFAULT_SERVICE,
    IF_WARMUP_TICKS,
    INCIDENT_MERGE_SECONDS,
    INCIDENT_RESOLVE_SECONDS,
    WINDOW_LONG,
    WINDOW_SHORT,
)
from ..db import SessionLocal
from ..models import Alert, Incident, Metric, Service
from ..utils import as_utc, iso, utcnow
from .correlation import build_incident_correlation
from .decision import evaluate, severity_from
from .detector_if import IFDetector
from .features import compute_features, feature_vector
from .incidents import engine, max_severity
from .rca import classify_cause, confidence_score, top_reasons
from .settings import get_project_settings
from .ws_manager import ws_manager

_lock = threading.RLock()
_states = {}


class ServiceState:
    def __init__(self, service_id, service_name):
        self.service_id = service_id
        self.service_name = service_name
        self.buffer = []
        self.normal_buf = []
        self.ticks = 0
        self.if_det = IFDetector()
        self.training_vectors = []


def _row_to_point(r):
    return {
        "timestamp": as_utc(r.timestamp),
        "requests": int(r.requests),
        "requests_per_min": float(r.requests_per_min),
        "error_rate_pct": float(r.error_rate_pct),
        "latency_ms": float(r.latency_ms),
        "cpu_pct": float(r.cpu_pct),
        "memory_pct": float(r.memory_pct),
    }


def _state_key(service_id):
    return int(service_id)


def _ensure_state(db, service_id, service_name):
    key = _state_key(service_id)
    st = _states.get(key)
    if st is not None:
        return st
    st = ServiceState(service_id, service_name)
    q = db.query(Metric).filter(Metric.service_id == service_id).order_by(Metric.id.desc()).limit(WINDOW_LONG)
    rows = q.all()
    rows.reverse()
    st.buffer = [_row_to_point(r) for r in rows]
    st.normal_buf = list(st.buffer)
    st.ticks = int(db.query(func.count(Metric.id)).filter(Metric.service_id == service_id).scalar() or 0)
    if len(st.buffer) >= 30:
        vectors = []
        for i in range(1, len(st.buffer)):
            feats = compute_features(st.buffer[:i], st.buffer[i])
            vectors.append(feature_vector(feats, st.buffer[i]))
        st.if_det.fit(vectors)
    _states[key] = st
    return st


def _snapshot_hash(cur):
    raw = json.dumps(
        {
            k: round(float(cur[k]), 2)
            for k in ("requests", "requests_per_min", "error_rate_pct", "latency_ms", "cpu_pct", "memory_pct")
        },
        sort_keys=True,
    )
    return hashlib.md5(raw.encode()).hexdigest()


def resolve_service(db, *, service_id=None, service_name=None, project_id=None):
    q = db.query(Service)
    if service_id is not None:
        q = q.filter(Service.id == service_id)
    if service_name is not None:
        q = q.filter(Service.name == service_name)
    if project_id is not None:
        q = q.filter(Service.project_id == project_id)
    svc = q.first()
    if svc is None and service_name and project_id is None and service_id is None:
        svc = db.query(Service).filter(Service.name == service_name).order_by(Service.id.asc()).first()
    return svc


def _get_or_create_legacy_service(db, name):
    from ..models import Organization, Project
    from .bootstrap import ensure_settings
    svc = db.query(Service).filter(Service.name == name).order_by(Service.id.asc()).first()
    if svc:
        return svc
    org = db.query(Organization).filter(Organization.name == "Legacy Org").first()
    if not org:
        org = Organization(name="Legacy Org", created_at=utcnow())
        db.add(org); db.flush()
    project = db.query(Project).filter(Project.org_id == org.id, Project.name == "Legacy Project").first()
    if not project:
        project = Project(org_id=org.id, name="Legacy Project", created_at=utcnow())
        db.add(project); db.flush()
        ensure_settings(db, project.id)
    svc = Service(project_id=project.id, name=name, created_at=utcnow())
    db.add(svc); db.flush()
    return svc


def ingest(point, *, service_id=None, project_id=None):
    with _lock:
        db = SessionLocal()
        try:
            return _ingest(db, point, service_id=service_id, project_id=project_id)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


def _ingest(db, point, *, service_id=None, project_id=None):
    ts = as_utc(point.get("timestamp") or utcnow())
    svc = None
    if service_id is not None:
        svc = db.get(Service, int(service_id))
    if svc is None:
        svc = resolve_service(
            db,
            service_id=service_id,
            service_name=point.get("service_name") or DEFAULT_SERVICE,
            project_id=project_id,
        )
    if svc is None:
        svc = _get_or_create_legacy_service(db, point.get("service_name") or DEFAULT_SERVICE)

    settings = get_project_settings(svc.project_id)
    st = _ensure_state(db, svc.id, svc.name)

    req = int(point["requests"])
    recent = st.buffer[-(WINDOW_SHORT - 1):]
    rpm = float(sum(p["requests"] for p in recent) + req)

    cur = {
        "timestamp": ts,
        "service_name": svc.name,
        "service_id": svc.id,
        "project_id": svc.project_id,
        "requests": req,
        "requests_per_min": rpm,
        "error_rate_pct": float(point["error_rate_pct"]),
        "latency_ms": float(point["latency_ms"]),
        "cpu_pct": float(point["cpu_pct"]),
        "memory_pct": float(point["memory_pct"]),
        "source": point.get("source", "agent"),
        "namespace": point.get("namespace"),
        "pod_name": point.get("pod_name"),
        "node_name": point.get("node_name"),
        "cluster": point.get("cluster"),
        "trace_id": point.get("trace_id"),
        "request_id": point.get("request_id"),
    }

    row = Metric(
        timestamp=ts, service_id=svc.id, project_id=svc.project_id, service_name=svc.name,
        requests=req, requests_per_min=rpm, error_rate_pct=cur["error_rate_pct"],
        latency_ms=cur["latency_ms"], cpu_pct=cur["cpu_pct"], memory_pct=cur["memory_pct"], source=cur["source"],
        namespace=cur["namespace"], pod_name=cur["pod_name"], node_name=cur["node_name"], cluster=cur["cluster"],
        trace_id=cur["trace_id"], request_id=cur["request_id"],
    )
    db.add(row)
    db.flush()

    prev = list(st.normal_buf)
    feats = compute_features(prev, cur, recent=st.buffer)
    vec = feature_vector(feats, cur)

    st.ticks += 1
    if_score = st.if_det.score(vec) if st.if_det.is_trained() else None
    decision = evaluate(feats, if_score, settings=settings)
    if not st.if_det.is_trained():
        if not decision["alert"] and len(st.training_vectors) < IF_WARMUP_TICKS:
            st.training_vectors.append(vec)
        if len(st.training_vectors) >= IF_WARMUP_TICKS:
            st.if_det.fit(st.training_vectors)
    else:
        st.if_det.observe(vec, anomalous=bool(decision["alert"]))

    alert_row = None
    incident_row = None
    incident_created = False
    resolved = []

    cooldown_s = int(settings.get("cooldown_seconds", COOLDOWN_SECONDS))
    merge_s = int(settings.get("merge_seconds", INCIDENT_MERGE_SECONDS))
    resolve_s = int(settings.get("resolve_seconds", INCIDENT_RESOLVE_SECONDS))

    if decision["alert"]:
        severity = severity_from(decision["corroborate"], decision["max_abs_z"], settings=settings)
        cause = classify_cause(feats["z"])
        reasons = top_reasons(feats["z"], cur, feats["baseline"])
        conf = confidence_score(feats["z"], reasons)
        key = ("svc", svc.id)
        snap_hash = _snapshot_hash(cur)
        suppressed = engine.in_cooldown(key, ts, cooldown_seconds=cooldown_s) or engine.same_snapshot(key, snap_hash)

        inc = (
            db.query(Incident)
            .filter(Incident.service_id == svc.id, Incident.cause_type == cause["cause_type"], Incident.status.in_(("open", "ack")))
            .order_by(Incident.id.desc()).first()
        )
        if inc is not None and (ts - as_utc(inc.last_seen_at)).total_seconds() > merge_s:
            inc = None

        if suppressed:
            latest = (
                db.query(Incident)
                .filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack")))
                .order_by(Incident.id.desc()).first()
            )
            if latest is not None and (ts - as_utc(latest.last_seen_at)).total_seconds() <= merge_s:
                latest.last_seen_at = ts
                latest.severity = max_severity(latest.severity, severity)
                incident_row = latest
        else:
            if inc is None:
                inc = Incident(
                    service_id=svc.id, project_id=svc.project_id, service_name=svc.name,
                    cause_type=cause["cause_type"], status="open", started_at=ts, last_seen_at=ts,
                    severity=severity, title=f"{cause['cause_type'].replace('_', ' ').title()} on {svc.name}",
                    summary=cause["likely_cause"], alert_count=0,
                    namespace=cur.get("namespace"), pod_name=cur.get("pod_name"), node_name=cur.get("node_name"), cluster=cur.get("cluster"),
                    confidence=conf, remediation_json=json.dumps(cause.get("remediation_playbook", [])),
                )
                db.add(inc)
                db.flush()
                incident_created = True
            else:
                inc.last_seen_at = ts
                inc.severity = max_severity(inc.severity, severity)
                inc.namespace = inc.namespace or cur.get("namespace")
                inc.pod_name = inc.pod_name or cur.get("pod_name")
                inc.node_name = inc.node_name or cur.get("node_name")
                inc.cluster = inc.cluster or cur.get("cluster")

            alert_row = Alert(
                created_at=utcnow(), event_ts=ts, service_id=svc.id, project_id=svc.project_id,
                service_name=svc.name, severity=severity, anomaly_score=decision["max_abs_z"],
                cause_type=cause["cause_type"],
                metric_snapshot=json.dumps({**cur, "timestamp": iso(ts)}),
                top_reasons=json.dumps(reasons), likely_cause=cause["likely_cause"],
                suggested_action=cause["suggested_action"], incident_id=inc.id, acknowledged=False,
                namespace=cur.get("namespace"), pod_name=cur.get("pod_name"), node_name=cur.get("node_name"), cluster=cur.get("cluster"),
                trace_id=cur.get("trace_id"), request_id=cur.get("request_id"), confidence=conf,
            )
            db.add(alert_row)
            inc.alert_count = (inc.alert_count or 0) + 1
            inc.confidence = conf
            engine.record_alert(key, ts, snap_hash)
            db.flush()
            # correlation / blast radius
            try:
                corr = build_incident_correlation(db, inc, latest_alert=alert_row)
                inc.correlation_json = json.dumps(corr, default=str)
                inc.remediation_json = json.dumps(corr.get("remediation_playbook", cause.get("remediation_playbook", [])))
                if corr.get("confidence") is not None:
                    inc.confidence = corr["confidence"]
                    alert_row.confidence = corr["confidence"]
            except Exception:
                pass
            incident_row = inc

    open_incidents = db.query(Incident).filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack"))).all()
    for inc in open_incidents:
        if (ts - as_utc(inc.last_seen_at)).total_seconds() >= resolve_s:
            inc.status = "resolved"
            inc.resolved_at = ts
            resolved.append(inc)

    db.commit()

    result = {
        "metric": serializers.metric_dict(row),
        "alert": serializers.alert_dict(alert_row) if alert_row is not None else None,
        "incident": serializers.incident_dict(incident_row) if incident_row is not None else None,
        "incident_created": incident_created,
        "alert_event_ts": ts if alert_row is not None else None,
        "resolved_incidents": [serializers.incident_dict(i) for i in resolved],
    }

    st.buffer.append(cur)
    if len(st.buffer) > WINDOW_LONG:
        del st.buffer[:-WINDOW_LONG]
    if not decision["alert"]:
        st.normal_buf.append(cur)
        if len(st.normal_buf) > WINDOW_LONG:
            del st.normal_buf[:-WINDOW_LONG]

    ws_manager.publish({"type": "metrics", "data": result["metric"]})
    if result["alert"] is not None:
        ws_manager.publish({"type": "alert", "data": result["alert"]})
    if result["incident"] is not None:
        ws_manager.publish({"type": "incident", "data": result["incident"]})
    for inc_dict in result["resolved_incidents"]:
        ws_manager.publish({"type": "incident", "data": inc_dict})
    return result


def clear_service(service=None, *, service_id=None):
    with _lock:
        db = SessionLocal()
        try:
            q_alert = db.query(Alert)
            q_inc = db.query(Incident)
            q_met = db.query(Metric)
            if service_id is not None:
                q_alert = q_alert.filter(Alert.service_id == service_id)
                q_inc = q_inc.filter(Incident.service_id == service_id)
                q_met = q_met.filter(Metric.service_id == service_id)
            elif service is not None:
                q_alert = q_alert.filter(Alert.service_name == service)
                q_inc = q_inc.filter(Incident.service_name == service)
                q_met = q_met.filter(Metric.service_name == service)
            else:
                return
            q_alert.delete(synchronize_session=False)
            q_inc.delete(synchronize_session=False)
            q_met.delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
        if service_id is not None:
            _states.pop(int(service_id), None)
            engine.clear_service(("svc", int(service_id)))
        if service is not None:
            for k in [k for k in list(_states.keys()) if getattr(_states[k], "service_name", None) == service]:
                _states.pop(k, None)
            engine.clear_service(service)
