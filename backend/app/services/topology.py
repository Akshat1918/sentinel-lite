"""Phase 5: Project service dependency topology, causal chains, and RCA feedback stats."""
from collections import deque

from sqlalchemy import desc

from ..models import Incident, IncidentFeedback, Metric, Service, ServiceDependency
from ..utils import iso


def build_project_topology(db, project_id: int) -> dict:
    services = db.query(Service).filter(Service.project_id == project_id).order_by(Service.id.asc()).all()
    deps = db.query(ServiceDependency).filter(ServiceDependency.project_id == project_id).order_by(ServiceDependency.id.asc()).all()

    names = {s.id: s.name for s in services}

    # Compute topological layer (left-to-right column) via Kahn-like longest path
    in_deg = {s.id: 0 for s in services}
    adj = {s.id: [] for s in services}
    for d in deps:
        if d.source_service_id in adj and d.target_service_id in in_deg:
            adj[d.source_service_id].append(d.target_service_id)
            in_deg[d.target_service_id] += 1

    layer = {s.id: 0 for s in services}
    q = deque([sid for sid, deg in in_deg.items() if deg == 0])
    visited = set()
    while q:
        u = q.popleft()
        visited.add(u)
        for v in adj.get(u, []):
            layer[v] = max(layer[v], layer[u] + 1)
            in_deg[v] -= 1
            if in_deg[v] <= 0 and v not in visited:
                q.append(v)

    nodes = []
    open_by_service = {}
    for svc in services:
        open_incs = (
            db.query(Incident)
            .filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack")))
            .order_by(desc(Incident.id))
            .all()
        )
        open_by_service[svc.id] = open_incs
        latest_m = db.query(Metric).filter(Metric.service_id == svc.id).order_by(Metric.id.desc()).first()

        sev_rank = {"high": 3, "medium": 2, "low": 1}
        worst_sev = None
        if open_incs:
            worst_sev = max((i.severity for i in open_incs), key=lambda s: sev_rank.get(s, 0))
        status = "critical" if worst_sev == "high" else "degraded" if open_incs else "healthy"

        top_inc = open_incs[0] if open_incs else None
        nodes.append({
            "service_id": svc.id,
            "service_name": svc.name,
            "layer": layer.get(svc.id, 0),
            "status": status,
            "open_incidents": len(open_incs),
            "worst_severity": worst_sev,
            "latest_incident_id": top_inc.id if top_inc else None,
            "latest_cause": top_inc.cause_type if top_inc else None,
            "confidence": top_inc.confidence if top_inc else None,
            "metrics": {
                "requests_per_min": round(float(latest_m.requests_per_min), 1),
                "latency_ms": round(float(latest_m.latency_ms), 1),
                "error_rate_pct": round(float(latest_m.error_rate_pct), 2),
                "cpu_pct": round(float(latest_m.cpu_pct), 1),
                "memory_pct": round(float(latest_m.memory_pct), 1),
                "pod_name": latest_m.pod_name,
            } if latest_m else None,
        })

    node_status = {n["service_id"]: n["status"] for n in nodes}
    edges = []
    causal_chains = []
    for d in deps:
        src_bad = node_status.get(d.source_service_id) in ("critical", "degraded")
        tgt_bad = node_status.get(d.target_service_id) in ("critical", "degraded")
        impacted = src_bad or tgt_bad
        edges.append({
            "id": d.id,
            "source_service_id": d.source_service_id,
            "target_service_id": d.target_service_id,
            "source_service_name": names.get(d.source_service_id),
            "target_service_name": names.get(d.target_service_id),
            "kind": d.kind,
            "impacted": impacted,
            "cascading": src_bad and tgt_bad,
        })
        if src_bad and tgt_bad:
            src_inc = open_by_service[d.source_service_id][0]
            tgt_inc = open_by_service[d.target_service_id][0]
            causal_chains.append({
                "root_service": names.get(d.source_service_id),
                "impacted_service": names.get(d.target_service_id),
                "kind": d.kind,
                "root_cause": src_inc.cause_type,
                "downstream_cause": tgt_inc.cause_type,
                "root_incident_id": src_inc.id,
                "downstream_incident_id": tgt_inc.id,
            })

    feedback_summary = get_project_feedback_stats(db, project_id)

    return {
        "project_id": project_id,
        "nodes": nodes,
        "edges": edges,
        "causal_chains": causal_chains,
        "feedback_summary": feedback_summary,
    }


def get_project_feedback_stats(db, project_id: int) -> dict:
    rows = (
        db.query(IncidentFeedback, Incident.service_name, Incident.cause_type)
        .join(Incident, Incident.id == IncidentFeedback.incident_id)
        .filter(Incident.project_id == project_id)
        .order_by(desc(IncidentFeedback.id))
        .limit(50)
        .all()
    )
    total = len(rows)
    helpful_cnt = sum(1 for f, _, _ in rows if f.helpful)
    judged_cause = [f for f, _, _ in rows if f.correct_cause is not None]
    accurate_cnt = sum(1 for f in judged_cause if f.correct_cause)
    return {
        "total": total,
        "helpful_count": helpful_cnt,
        "helpful_pct": round((helpful_cnt / total) * 100.0, 1) if total else None,
        "accurate_count": accurate_cnt,
        "accuracy_pct": round((accurate_cnt / len(judged_cause)) * 100.0, 1) if judged_cause else None,
        "recent": [
            {
                "id": f.id,
                "incident_id": f.incident_id,
                "service_name": sname,
                "cause_type": cause,
                "helpful": bool(f.helpful),
                "correct_cause": f.correct_cause,
                "notes": f.notes,
                "created_at": iso(f.created_at),
            }
            for f, sname, cause in rows[:10]
        ],
    }
