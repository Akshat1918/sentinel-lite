import json
from collections import deque
from datetime import timedelta

from sqlalchemy import desc, or_

from ..models import Alert, HealthSignal, Incident, LogEvent, Service, ServiceDependency, TraceSpan
from ..routers.logs import normalize_log_pattern
from ..utils import as_utc, iso
from .rca import confidence_breakdown, playbook_for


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


def _bfs_graph(edges: list[tuple[int, int, str]], start_id: int, names: dict[int, str], reverse: bool = False):
    adj = {}
    for src, tgt, kind in edges:
        u, v = (tgt, src) if reverse else (src, tgt)
        adj.setdefault(u, []).append((v, kind))

    visited = {start_id}
    q = deque([(start_id, 0, [names.get(start_id, str(start_id))])])
    direct = []
    all_nodes = []
    while q:
        cur, hop, path = q.popleft()
        for nxt, kind in adj.get(cur, []):
            if nxt in visited:
                continue
            visited.add(nxt)
            nxt_name = names.get(nxt, str(nxt))
            entry = {"service_id": nxt, "service_name": nxt_name, "kind": kind, "hops": hop + 1, "path": path + [nxt_name]}
            if hop == 0:
                direct.append(entry)
            all_nodes.append(entry)
            q.append((nxt, hop + 1, path + [nxt_name]))
    return direct, all_nodes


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

    # Multi-hop graph traversal over project ServiceDependency edges
    svc_rows = db.query(Service).filter(Service.project_id == incident.project_id).all()
    names = {s.id: s.name for s in svc_rows}
    dep_rows = db.query(ServiceDependency).filter(ServiceDependency.project_id == incident.project_id).all()
    edges = [(d.source_service_id, d.target_service_id, d.kind) for d in dep_rows]

    downstream, transitive_downstream = _bfs_graph(edges, incident.service_id, names, reverse=False)
    upstream, transitive_upstream = _bfs_graph(edges, incident.service_id, names, reverse=True)

    # Same-time incidents across project services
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
        .limit(20)
        .all()
    )
    related_payload = []
    upstream_map = {u["service_id"]: u for u in transitive_upstream}
    downstream_map = {d["service_id"]: d for d in transitive_downstream}

    for r in related:
        relation = "same_project"
        hops = None
        if r.service_id in upstream_map:
            relation = "upstream_dependency"
            hops = upstream_map[r.service_id]["hops"]
        elif r.service_id in downstream_map:
            relation = "downstream_dependency"
            hops = downstream_map[r.service_id]["hops"]
        related_payload.append({
            "incident_id": r.id,
            "service_id": r.service_id,
            "service_name": r.service_name,
            "cause_type": r.cause_type,
            "severity": r.severity,
            "status": r.status,
            "relation": relation,
            "hops": hops,
            "started_at": iso(r.started_at),
        })

    # Causal root vs downstream heuristic: prefer deepest/earliest upstream service with active/high-med incident
    upstream_incidents = [
        r for r in related
        if r.service_id in upstream_map and r.severity in ("high", "medium")
    ]
    upstream_incidents.sort(key=lambda r: (-upstream_map[r.service_id]["hops"], as_utc(r.started_at)))

    root_candidate = incident.service_name
    causal_chain = [incident.service_name]
    reason = "No upstream incident correlation found; this service is the likely origin."
    if upstream_incidents:
        top_up = upstream_incidents[0]
        root_candidate = top_up.service_name
        causal_chain = upstream_map[top_up.service_id]["path"][::-1]
        reason = (
            f"Upstream dependency {top_up.service_name} ({top_up.cause_type.replace('_', ' ')}) "
            f"also experienced a {top_up.severity} incident in the same window ({upstream_map[top_up.service_id]['hops']} hop(s) upstream)."
        )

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
    conf_detail = confidence_breakdown(
        z=z_map,
        reasons=reasons_list,
        logs=logs,
        traces=traces,
        health=health,
        has_upstream_correlation=bool(upstream_incidents),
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
        "blast_radius_services": [d["service_name"] for d in transitive_downstream],
        "blast_radius_details": transitive_downstream,
        "related_incidents": related_payload,
        "root_cause_assessment": {
            "likely_root_service": root_candidate,
            "is_downstream_impact": root_candidate != incident.service_name,
            "causal_chain": causal_chain,
            "reason": reason,
        },
        "confidence": conf_detail["score"],
        "confidence_breakdown": conf_detail["factors"],
        "remediation_playbook": playbook_for(incident.cause_type),
    }
