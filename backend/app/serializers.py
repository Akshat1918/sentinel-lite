import json

from .utils import iso


def _json(v, default=None):
    if not v:
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


def metric_dict(m):
    return {
        "id": m.id,
        "timestamp": iso(m.timestamp),
        "service_id": m.service_id,
        "project_id": m.project_id,
        "service_name": m.service_name,
        "requests": int(m.requests),
        "requests_per_min": round(float(m.requests_per_min), 1),
        "error_rate_pct": round(float(m.error_rate_pct), 2),
        "latency_ms": round(float(m.latency_ms), 1),
        "cpu_pct": round(float(m.cpu_pct), 1),
        "memory_pct": round(float(m.memory_pct), 1),
        "source": m.source,
        "namespace": getattr(m, "namespace", None),
        "pod_name": getattr(m, "pod_name", None),
        "node_name": getattr(m, "node_name", None),
        "cluster": getattr(m, "cluster", None),
        "trace_id": getattr(m, "trace_id", None),
        "request_id": getattr(m, "request_id", None),
    }


def alert_dict(a):
    return {
        "id": a.id,
        "created_at": iso(a.created_at),
        "event_ts": iso(a.event_ts),
        "service_id": a.service_id,
        "project_id": a.project_id,
        "service_name": a.service_name,
        "severity": a.severity,
        "anomaly_score": round(float(a.anomaly_score), 2),
        "cause_type": a.cause_type,
        "metric_snapshot": _json(a.metric_snapshot, {}),
        "top_reasons": _json(a.top_reasons, []),
        "likely_cause": a.likely_cause,
        "suggested_action": a.suggested_action,
        "incident_id": a.incident_id,
        "acknowledged": bool(a.acknowledged),
        "namespace": getattr(a, "namespace", None),
        "pod_name": getattr(a, "pod_name", None),
        "node_name": getattr(a, "node_name", None),
        "cluster": getattr(a, "cluster", None),
        "trace_id": getattr(a, "trace_id", None),
        "request_id": getattr(a, "request_id", None),
        "confidence": getattr(a, "confidence", None),
    }


def incident_dict(i):
    return {
        "id": i.id,
        "service_id": i.service_id,
        "project_id": i.project_id,
        "service_name": i.service_name,
        "cause_type": i.cause_type,
        "status": i.status,
        "started_at": iso(i.started_at),
        "last_seen_at": iso(i.last_seen_at),
        "resolved_at": iso(i.resolved_at) if i.resolved_at else None,
        "severity": i.severity,
        "title": i.title,
        "summary": i.summary,
        "alert_count": int(i.alert_count or 0),
        "namespace": getattr(i, "namespace", None),
        "pod_name": getattr(i, "pod_name", None),
        "node_name": getattr(i, "node_name", None),
        "cluster": getattr(i, "cluster", None),
        "confidence": getattr(i, "confidence", None),
        "remediation": _json(getattr(i, "remediation_json", None), []),
        "correlation": _json(getattr(i, "correlation_json", None), None),
    }


def eval_dict(run):
    return {
        "id": run.id,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
        "scenario": run.scenario,
        "project_id": run.project_id,
        "service_id": run.service_id,
        "results": _json(run.results, {}),
    }


def user_dict(u):
    return {"id": u.id, "email": u.email, "name": u.name, "created_at": iso(u.created_at)}


def org_dict(o, role=None):
    out = {"id": o.id, "name": o.name, "created_at": iso(o.created_at)}
    if role is not None:
        out["role"] = role
    return out


def project_dict(p):
    return {"id": p.id, "org_id": p.org_id, "name": p.name, "created_at": iso(p.created_at)}


def service_dict(s):
    return {"id": s.id, "project_id": s.project_id, "name": s.name, "created_at": iso(s.created_at)}


def membership_dict(m, user):
    return {
        "id": m.id, "org_id": m.org_id, "user_id": m.user_id, "role": m.role,
        "email": user.email, "name": user.name, "created_at": iso(m.created_at),
    }


def api_key_dict(k, service_name=None, plain_key=None):
    out = {
        "id": k.id, "project_id": k.project_id, "service_id": k.service_id,
        "service_name": service_name, "name": k.name, "key_prefix": k.key_prefix,
        "created_at": iso(k.created_at), "last_used_at": iso(k.last_used_at) if k.last_used_at else None,
        "revoked_at": iso(k.revoked_at) if k.revoked_at else None,
    }
    if plain_key is not None:
        out["key"] = plain_key
    return out


def settings_dict(s):
    return {
        "project_id": s.project_id, "z_flag": s.z_flag, "z_strong_single": s.z_strong_single,
        "z_corroborate": s.z_corroborate, "if_min_corroborate": s.if_min_corroborate,
        "z_strong": s.z_strong, "cooldown_seconds": s.cooldown_seconds,
        "merge_seconds": s.merge_seconds, "resolve_seconds": s.resolve_seconds, "updated_at": iso(s.updated_at),
    }


def audit_dict(a, user_email=None):
    return {
        "id": a.id, "org_id": a.org_id, "user_id": a.user_id, "user_email": user_email,
        "action": a.action, "target_type": a.target_type, "target_id": a.target_id,
        "details": _json(a.details_json, None), "created_at": iso(a.created_at),
    }


def log_dict(l):
    return {
        "id": l.id, "timestamp": iso(l.timestamp), "project_id": l.project_id, "service_id": l.service_id,
        "service_name": l.service_name, "level": l.level, "message": l.message,
        "trace_id": l.trace_id, "request_id": l.request_id, "namespace": l.namespace, "pod_name": l.pod_name,
        "attributes": _json(l.attributes_json, {}),
    }


def trace_dict(t):
    return {
        "id": t.id, "timestamp": iso(t.timestamp), "project_id": t.project_id, "service_id": t.service_id,
        "service_name": t.service_name, "trace_id": t.trace_id, "span_id": t.span_id,
        "parent_span_id": t.parent_span_id, "name": t.name, "status": t.status,
        "duration_ms": round(float(t.duration_ms), 2), "request_id": t.request_id,
        "attributes": _json(t.attributes_json, {}),
    }


def dependency_dict(d, source_name=None, target_name=None):
    return {
        "id": d.id, "project_id": d.project_id, "source_service_id": d.source_service_id,
        "target_service_id": d.target_service_id, "source_service_name": source_name,
        "target_service_name": target_name, "kind": d.kind, "created_at": iso(d.created_at),
    }


def health_signal_dict(h):
    return {
        "id": h.id, "timestamp": iso(h.timestamp), "project_id": h.project_id, "service_id": h.service_id,
        "service_name": h.service_name, "pod_name": h.pod_name, "namespace": h.namespace,
        "signal_type": h.signal_type, "value": h.value, "details": _json(h.details_json, {}),
    }


def feedback_dict(f):
    return {
        "id": f.id, "incident_id": f.incident_id, "user_id": f.user_id, "helpful": bool(f.helpful),
        "correct_cause": f.correct_cause, "notes": f.notes, "created_at": iso(f.created_at),
    }
