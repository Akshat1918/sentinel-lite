import json
from datetime import timedelta

from sqlalchemy import desc, or_

from ..models import Alert, HealthSignal, Incident, LogEvent, Metric, Service, ServiceDependency, TraceSpan
from ..routers.logs import normalize_log_pattern
from ..utils import as_utc, iso
from .rca import confidence_score, playbook_for


def _window(ts, seconds=300):
    ts = as_utc(ts)
    return ts - timedelta(seconds=seconds), ts + timedelta(seconds=60)


def recent_logs(db, project_id, service_id, ts, limit=30, trace_ids=None, request_ids=None):
    start, end = _window(ts)
    q = db.query(LogEvent).filter(LogEvent.project_id == project_id, LogEvent.service_id == service_id)
    conds = [(LogEvent.timestamp >= start) & (LogEvent.timestamp <= end)]
    if trace_ids:
        conds.append(LogEvent.trace_id.in_(list(trace_ids)))
    if request_ids:
        conds.append(LogEvent.request_id.in_(list(request_ids)))
    return q.filter(or_(*conds)).order_by(desc(LogEvent.timestamp)).limit(limit).all()


def recent_traces(db, project_id, service_id, ts, limit=30, trace_ids=None, request_ids=None):
    start, end = _window(ts)
    q = db.query(TraceSpan).filter(TraceSpan.project_id == project_id, TraceSpan.service_id == service_id)
    conds = [(TraceSpan.timestamp >= start) & (TraceSpan.timestamp <= end)]
    if trace_ids:
        conds.append(TraceSpan.trace_id.in_(list(trace_ids)))
    if request_ids:
        conds.append(TraceSpan.request_id.in_(list(request_ids)))
    return q.filter(or_(*conds)).order_by(desc(TraceSpan.timestamp)).limit(limit).all()


def recent_health(db, project_id, service_id, ts, limit=20):
    start, end = _window(ts)
    return (
        db.query(HealthSignal)
        .filter(
            HealthSignal.project_id == project_id,
            HealthSignal.service_id == service_id,
            HealthSignal.timestamp >= start,
            HealthSignal.timestamp <= end,
        )
        .order_by(desc(HealthSignal.timestamp))
        .limit(limit)
        .all()
    )


def _extract_error_patterns(logs: list[LogEvent], limit=5):
    groups = {}
    for l in logs:
        if l.level not in ("error", "warn", "warning", "fatal"):
            continue
        sig = normalize_log_pattern(l.message)
        g = groups.get((l.level, sig))
        if g is None:
            groups[(l.level, sig)] = {
                "level": l.level,
                "signature": sig,
                "sample_message": l.message,
                "count": 1,
                "sample_trace_id": l.trace_id,
            }
        else:
            g["count"] += 1
    return sorted(groups.values(), key=lambda x: -x["count"])[:limit]


def build_incident_correlation(db, incident: Incident, latest_alert: Alert | None = None):
    ts = as_utc(incident.last_seen_at)
    alert_rows = (
        db.query(Alert)
        .filter(Alert.incident_id == incident.id)
        .order_by(desc(Alert.id))
        .limit(30)
        .all()
    )
    trace_ids = {a.trace_id for a in alert_rows if a.trace_id}
    req_ids = {a.request_id for a in alert_rows if a.request_id}
    if latest_alert and latest_alert.trace_id:
        trace_ids.add(latest_alert.trace_id)
    if latest_alert and latest_alert.request_id:
        req_ids.add(latest_alert.request_id)

    logs = recent_logs(db, incident.project_id, incident.service_id, ts, trace_ids=trace_ids, request_ids=req_ids)
    traces = recent_traces(db, incident.project_id, incident.service_id, ts, trace_ids=trace_ids, request_ids=req_ids)
    health = recent_health(db, incident.project_id, incident.service_id, ts)

    for l in logs:
        if l.trace_id:
            trace_ids.add(l.trace_id)
    for t in traces:
        if t.trace_id:
            trace_ids.add(t.trace_id)

    # Dependency / blast radius
    deps = (
        db.query(ServiceDependency, Service.name)
        .join(Service, Service.id == ServiceDependency.target_service_id)
        .filter(
            ServiceDependency.project_id == incident.project_id,
            ServiceDependency.source_service_id == incident.service_id,
        )
        .all()
    )
    downstream = [{"service_id": d.target_service_id, "service_name": name, "kind": d.kind} for d, name in deps]

    upstream_rows = (
        db.query(ServiceDependency, Service.name)
        .join(Service, Service.id == ServiceDependency.source_service_id)
        .filter(
            ServiceDependency.project_id == incident.project_id,
            ServiceDependency.target_service_id == incident.service_id,
        )
        .all()
    )
    upstream = [{"service_id": d.source_service_id, "service_name": name, "kind": d.kind} for d, name in upstream_rows]

    # Same-time incidents on related services
    start, end = _window(ts, seconds=300)
    related = (
        db.query(Incident)
        .filter(
            Incident.project_id == incident.project_id,
            Incident.id != incident.id,
            Incident.last_seen_at >= start,
            Incident.started_at <= end,
            Incident.status.in_(("open", "ack", "resolved")),
        )
        .order_by(desc(Incident.last_seen_at))
        .limit(10)
        .all()
    )
    related_payload = []
    upstream_names = {u["service_name"] for u in upstream}
    downstream_names = {d["service_name"] for d in downstream}
    for r in related:
        relation = "same_project"
        if r.service_name in upstream_names:
            relation = "upstream_dependency"
        elif r.service_name in downstream_names:
            relation = "downstream_dependency"
        related_payload.append({
            "incident_id": r.id,
            "service_name": r.service_name,
            "cause_type": r.cause_type,
            "severity": r.severity,
            "status": r.status,
            "relation": relation,
        })

    # Root vs downstream heuristic
    root_candidate = incident.service_name
    reason = "No upstream incident correlation found; this service is the likely origin."
    for r in related:
        if r.service_name in upstream_names and r.severity in ("high", "medium"):
            root_candidate = r.service_name
            reason = f"Upstream dependency {r.service_name} also has an incident in the same window."
            break

    pod_context = {
        "namespace": incident.namespace,
        "pod_name": incident.pod_name,
        "node_name": incident.node_name,
        "cluster": incident.cluster,
    }

    slowest_spans = [
        {
            "trace_id": t.trace_id,
            "span_id": t.span_id,
            "name": t.name,
            "status": t.status,
            "duration_ms": round(float(t.duration_ms), 2),
            "timestamp": iso(t.timestamp),
        }
        for t in sorted(traces, key=lambda x: float(x.duration_ms or 0.0), reverse=True)[:5]
    ]
    failing_spans = [
        {
            "trace_id": t.trace_id,
            "span_id": t.span_id,
            "name": t.name,
            "duration_ms": round(float(t.duration_ms), 2),
        }
        for t in traces
        if t.status != "ok"
    ][:5]

    reasons_list = json.loads(latest_alert.top_reasons) if latest_alert and latest_alert.top_reasons else []
    z_map = {r["metric"]: r["z"] for r in reasons_list} if reasons_list else {}
    conf = confidence_score(
        z=z_map,
        reasons=reasons_list,
        logs=logs,
        traces=traces,
        health=health,
    )

    return {
        "window_seconds": 300,
        "pod_context": pod_context,
        "related_logs_count": len(logs),
        "related_traces_count": len(traces),
        "trace_ids": sorted(trace_ids)[:12],
        "error_patterns": _extract_error_patterns(logs),
        "slowest_spans": slowest_spans,
        "failing_spans": failing_spans,
        "health_signals": [
            {
                "id": h.id,
                "type": h.signal_type,
                "value": h.value,
                "pod_name": h.pod_name,
                "namespace": h.namespace,
                "timestamp": iso(h.timestamp),
            }
            for h in health
        ],
        "upstream_dependencies": upstream,
        "downstream_dependencies": downstream,
        "blast_radius_services": [d["service_name"] for d in downstream],
        "related_incidents": related_payload,
        "root_cause_assessment": {
            "likely_root_service": root_candidate,
            "is_downstream_impact": root_candidate != incident.service_name,
            "reason": reason,
        },
        "confidence": conf,
        "remediation_playbook": playbook_for(incident.cause_type),
    }
