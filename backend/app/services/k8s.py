"""Kubernetes discovery, Prometheus integration, health signals, and scaling suggestions."""
import json
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import desc

from .. import serializers
from ..models import Alert, HealthSignal, Incident, LogEvent, Metric, Service
from ..utils import as_utc, iso, utcnow


def _esc_label(val: str | None) -> str:
    if val is None:
        return ""
    return str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus_metrics(db) -> str:
    """Render SentinelLite and monitored service metrics in Prometheus text format."""
    lines = [
        "# HELP sentinel_up SentinelLite backend liveness gauge.",
        "# TYPE sentinel_up gauge",
        "sentinel_up 1",
        "# HELP sentinel_service_requests_per_min Rolling 60s request rate per service.",
        "# TYPE sentinel_service_requests_per_min gauge",
        "# HELP sentinel_service_error_rate_pct Latest error rate percentage per service.",
        "# TYPE sentinel_service_error_rate_pct gauge",
        "# HELP sentinel_service_latency_ms Latest latency in milliseconds per service.",
        "# TYPE sentinel_service_latency_ms gauge",
        "# HELP sentinel_service_cpu_pct Latest CPU utilization percentage per service.",
        "# TYPE sentinel_service_cpu_pct gauge",
        "# HELP sentinel_service_memory_pct Latest memory utilization percentage per service.",
        "# TYPE sentinel_service_memory_pct gauge",
        "# HELP sentinel_service_open_incidents Currently open or acknowledged incidents per service.",
        "# TYPE sentinel_service_open_incidents gauge",
        "# HELP sentinel_service_alerts_total Total alerts recorded per service.",
        "# TYPE sentinel_service_alerts_total counter",
        "# HELP sentinel_k8s_health_signals_total Kubernetes health signals recorded per service and type.",
        "# TYPE sentinel_k8s_health_signals_total counter",
    ]

    services = db.query(Service).order_by(Service.id.asc()).all()
    for svc in services:
        latest = (
            db.query(Metric)
            .filter(Metric.service_id == svc.id)
            .order_by(Metric.id.desc())
            .first()
        )
        ns = _esc_label(latest.namespace if latest and latest.namespace else "default")
        pod = _esc_label(latest.pod_name if latest and latest.pod_name else svc.name)
        cluster = _esc_label(latest.cluster if latest and latest.cluster else "local")
        sname = _esc_label(svc.name)
        labels = f'service="{sname}",namespace="{ns}",pod="{pod}",cluster="{cluster}"'
        if latest:
            lines.append(f"sentinel_service_requests_per_min{{{labels}}} {float(latest.requests_per_min):.2f}")
            lines.append(f"sentinel_service_error_rate_pct{{{labels}}} {float(latest.error_rate_pct):.4f}")
            lines.append(f"sentinel_service_latency_ms{{{labels}}} {float(latest.latency_ms):.2f}")
            lines.append(f"sentinel_service_cpu_pct{{{labels}}} {float(latest.cpu_pct):.2f}")
            lines.append(f"sentinel_service_memory_pct{{{labels}}} {float(latest.memory_pct):.2f}")

        open_inc = (
            db.query(Incident)
            .filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack")))
            .count()
        )
        total_alerts = db.query(Alert).filter(Alert.service_id == svc.id).count()
        lines.append(f'sentinel_service_open_incidents{{service="{sname}"}} {open_inc}')
        lines.append(f'sentinel_service_alerts_total{{service="{sname}"}} {total_alerts}')

        signals = db.query(HealthSignal).filter(HealthSignal.service_id == svc.id).all()
        by_type = defaultdict(int)
        for sig in signals:
            by_type[sig.signal_type] += 1
        for sig_type, cnt in sorted(by_type.items()):
            lines.append(
                f'sentinel_k8s_health_signals_total{{service="{sname}",signal_type="{_esc_label(sig_type)}"}} {cnt}'
            )

    return "\n".join(lines) + "\n"


def discover_k8s_topology(db, project_id: int) -> dict:
    """Aggregate K8s clusters, namespaces, nodes, pods, health signals, and scaling hints."""
    services = db.query(Service).filter(Service.project_id == project_id).order_by(Service.id.asc()).all()
    cutoff = utcnow() - timedelta(hours=6)

    clusters = set()
    namespaces = set()
    nodes = {}
    pods_out = []
    service_cards = []

    for svc in services:
        recent_metrics = (
            db.query(Metric)
            .filter(Metric.service_id == svc.id)
            .order_by(Metric.id.desc())
            .limit(120)
            .all()
        )
        recent_signals = (
            db.query(HealthSignal)
            .filter(HealthSignal.service_id == svc.id)
            .order_by(HealthSignal.id.desc())
            .limit(40)
            .all()
        )
        open_incidents = (
            db.query(Incident)
            .filter(Incident.service_id == svc.id, Incident.status.in_(("open", "ack")))
            .order_by(desc(Incident.id))
            .all()
        )

        # Group latest telemetry by pod_name
        pod_map = {}
        for m in recent_metrics:
            pod_key = m.pod_name or f"{svc.name}-unassigned"
            if m.cluster:
                clusters.add(m.cluster)
            if m.namespace:
                namespaces.add(m.namespace)
            if m.node_name:
                nd = nodes.setdefault(
                    m.node_name,
                    {"node_name": m.node_name, "cluster": m.cluster or "default", "pods": set(), "services": set()},
                )
                nd["pods"].add(pod_key)
                nd["services"].add(svc.name)

            if pod_key not in pod_map:
                pod_map[pod_key] = {
                    "pod_name": m.pod_name,
                    "display_name": pod_key,
                    "service_id": svc.id,
                    "service_name": svc.name,
                    "namespace": m.namespace or "default",
                    "node_name": m.node_name or "unassigned",
                    "cluster": m.cluster or "local",
                    "cpu_pct": round(float(m.cpu_pct), 1),
                    "memory_pct": round(float(m.memory_pct), 1),
                    "latency_ms": round(float(m.latency_ms), 1),
                    "error_rate_pct": round(float(m.error_rate_pct), 2),
                    "requests_per_min": round(float(m.requests_per_min), 1),
                    "last_seen": iso(m.timestamp),
                    "restarts": 0,
                    "oom_killed": 0,
                    "cpu_throttling": 0,
                    "pod_down": 0,
                    "samples": 0,
                }
            pod_map[pod_key]["samples"] += 1

        for sig in recent_signals:
            if sig.namespace:
                namespaces.add(sig.namespace)
            pod_key = sig.pod_name or f"{svc.name}-unassigned"
            if pod_key not in pod_map:
                pod_map[pod_key] = {
                    "pod_name": sig.pod_name,
                    "display_name": pod_key,
                    "service_id": svc.id,
                    "service_name": svc.name,
                    "namespace": sig.namespace or "default",
                    "node_name": "unassigned",
                    "cluster": "local",
                    "cpu_pct": None,
                    "memory_pct": None,
                    "latency_ms": None,
                    "error_rate_pct": None,
                    "requests_per_min": None,
                    "last_seen": iso(sig.timestamp),
                    "restarts": 0,
                    "oom_killed": 0,
                    "cpu_throttling": 0,
                    "pod_down": 0,
                    "samples": 0,
                }
            st = sig.signal_type.lower()
            val = int(sig.value) if sig.value and sig.value >= 1 else 1
            if st == "restart":
                pod_map[pod_key]["restarts"] += val
            elif st == "oom_killed":
                pod_map[pod_key]["oom_killed"] += val
            elif st == "cpu_throttling":
                pod_map[pod_key]["cpu_throttling"] += val
            elif st == "pod_down":
                pod_map[pod_key]["pod_down"] += val

        # Check recent error logs per pod
        err_logs = (
            db.query(LogEvent)
            .filter(LogEvent.service_id == svc.id, LogEvent.level == "error", LogEvent.timestamp >= cutoff)
            .count()
        )

        svc_pods = []
        for p in pod_map.values():
            status = "healthy"
            if p["oom_killed"] > 0 or p["pod_down"] > 0 or (p["cpu_pct"] is not None and p["cpu_pct"] > 90) or (p["error_rate_pct"] is not None and p["error_rate_pct"] > 8):
                status = "critical"
            elif p["restarts"] > 0 or p["cpu_throttling"] > 0 or (p["cpu_pct"] is not None and p["cpu_pct"] > 75) or (p["memory_pct"] is not None and p["memory_pct"] > 80) or (p["latency_ms"] is not None and p["latency_ms"] > 400):
                status = "degraded"
            p["status"] = status
            svc_pods.append(p)
            pods_out.append(p)

        latest_m = recent_metrics[0] if recent_metrics else None
        suggestion = build_scaling_suggestion(svc, recent_metrics, recent_signals, open_incidents, len(svc_pods))
        service_cards.append({
            "service_id": svc.id,
            "service_name": svc.name,
            "context": {
                "namespace": latest_m.namespace if latest_m else None,
                "pod_name": latest_m.pod_name if latest_m else None,
                "node_name": latest_m.node_name if latest_m else None,
                "cluster": latest_m.cluster if latest_m else None,
                "timestamp": iso(latest_m.timestamp) if latest_m else None,
            } if latest_m else None,
            "pod_count": len([p for p in svc_pods if p["pod_name"]]),
            "pods": svc_pods,
            "open_incidents_count": len(open_incidents),
            "recent_error_logs": err_logs,
            "recent_health_signals": [serializers.health_signal_dict(s) for s in recent_signals[:10]],
            "scaling_suggestion": suggestion,
        })

    node_list = [
        {
            "node_name": n["node_name"],
            "cluster": n["cluster"],
            "pod_count": len(n["pods"]),
            "services": sorted(n["services"]),
        }
        for n in sorted(nodes.values(), key=lambda x: x["node_name"])
    ]

    return {
        "project_id": project_id,
        "summary": {
            "clusters": sorted(clusters),
            "namespaces": sorted(namespaces),
            "nodes_count": len(node_list),
            "pods_count": len([p for p in pods_out if p["pod_name"]]),
            "services_count": len(services),
            "critical_pods": sum(1 for p in pods_out if p["status"] == "critical"),
            "degraded_pods": sum(1 for p in pods_out if p["status"] == "degraded"),
        },
        "nodes": node_list,
        "pods": pods_out,
        "services": service_cards,
    }


def build_scaling_suggestion(svc: Service, metrics: list[Metric], signals: list[HealthSignal], open_incidents: list[Incident], pod_count: int) -> dict:
    """Derive Kubernetes HPA / resource limit recommendations from telemetry, incidents, and health signals."""
    current_replicas = max(1, pod_count)
    if not metrics and not signals:
        return {
            "service_id": svc.id,
            "service_name": svc.name,
            "action": "awaiting_telemetry",
            "urgency": "low",
            "current_replicas": current_replicas,
            "recommended_replicas": current_replicas,
            "recommended_cpu_limit": "500m",
            "recommended_memory_limit": "512Mi",
            "reason": "No metrics or Kubernetes health signals ingested yet for this service.",
            "kubectl_command": f"kubectl get pods -l app={svc.name}",
            "hpa_yaml": None,
        }

    sample = metrics[:30]
    avg_cpu = sum(m.cpu_pct for m in sample) / len(sample) if sample else 0.0
    peak_cpu = max((m.cpu_pct for m in sample), default=0.0)
    avg_mem = sum(m.memory_pct for m in sample) / len(sample) if sample else 0.0
    peak_mem = max((m.memory_pct for m in sample), default=0.0)
    peak_lat = max((m.latency_ms for m in sample), default=0.0)
    avg_rpm = sum(m.requests_per_min for m in sample) / len(sample) if sample else 0.0

    oom_count = sum(1 for s in signals if s.signal_type == "oom_killed")
    throttle_count = sum(1 for s in signals if s.signal_type == "cpu_throttling")
    restart_count = sum(1 for s in signals if s.signal_type == "restart")
    pod_down_count = sum(1 for s in signals if s.signal_type == "pod_down")
    causes = {i.cause_type for i in open_incidents}

    ns = next((m.namespace for m in sample if m.namespace), "production")

    # Priority 1: OOMKilled or memory leak
    if oom_count > 0 or "memory_leak" in causes or peak_mem >= 85.0:
        rec_replicas = max(current_replicas + 1, 2)
        hpa = (
            f"apiVersion: autoscaling/v2\nkind: HorizontalPodAutoscaler\nmetadata:\n  name: {svc.name}-hpa\n  namespace: {ns}\n"
            f"spec:\n  scaleTargetRef:\n    apiVersion: apps/v1\n    kind: Deployment\n    name: {svc.name}\n"
            f"  minReplicas: {rec_replicas}\n  maxReplicas: {rec_replicas * 3}\n"
            f"  metrics:\n    - type: Resource\n      resource:\n        name: memory\n        target:\n          type: Utilization\n          averageUtilization: 75"
        )
        return {
            "service_id": svc.id,
            "service_name": svc.name,
            "action": "increase_memory_and_restart",
            "urgency": "high",
            "current_replicas": current_replicas,
            "recommended_replicas": rec_replicas,
            "recommended_cpu_limit": "500m",
            "recommended_memory_limit": "1Gi",
            "metrics_snapshot": {"avg_cpu": round(avg_cpu, 1), "peak_mem": round(peak_mem, 1), "oom_signals": oom_count, "restarts": restart_count},
            "reason": (
                f"Detected {oom_count} OOMKilled signal(s) and peak memory {peak_mem:.1f}%. "
                "Raise container memory limits to 1Gi, capture a heap profile, and trigger a rolling restart."
            ),
            "kubectl_command": f"kubectl -n {ns} set resources deployment/{svc.name} --limits=memory=1Gi --requests=memory=512Mi && kubectl -n {ns} rollout restart deployment/{svc.name}",
            "hpa_yaml": hpa,
        }

    # Priority 2: Traffic surge or CPU saturation / throttling
    if "traffic_surge" in causes or "resource_exhaustion" in causes or throttle_count > 0 or peak_cpu >= 80.0 or avg_cpu >= 70.0:
        rec_replicas = min(12, max(current_replicas + 2, int(round(current_replicas * 1.5)) + 1))
        hpa = (
            f"apiVersion: autoscaling/v2\nkind: HorizontalPodAutoscaler\nmetadata:\n  name: {svc.name}-hpa\n  namespace: {ns}\n"
            f"spec:\n  scaleTargetRef:\n    apiVersion: apps/v1\n    kind: Deployment\n    name: {svc.name}\n"
            f"  minReplicas: {current_replicas}\n  maxReplicas: {max(rec_replicas + 2, 6)}\n"
            f"  metrics:\n    - type: Resource\n      resource:\n        name: cpu\n        target:\n          type: Utilization\n          averageUtilization: 65"
        )
        return {
            "service_id": svc.id,
            "service_name": svc.name,
            "action": "scale_out",
            "urgency": "high" if (peak_cpu >= 85.0 or throttle_count > 0 or pod_down_count > 0) else "medium",
            "current_replicas": current_replicas,
            "recommended_replicas": rec_replicas,
            "recommended_cpu_limit": "1000m",
            "recommended_memory_limit": "512Mi",
            "metrics_snapshot": {"avg_cpu": round(avg_cpu, 1), "peak_cpu": round(peak_cpu, 1), "peak_latency_ms": round(peak_lat, 1), "throttling_signals": throttle_count},
            "reason": (
                f"CPU peaked at {peak_cpu:.1f}% (avg {avg_cpu:.1f}%) with {throttle_count} throttling signal(s) "
                f"and {avg_rpm:.0f} req/min. Scale out to {rec_replicas} replicas and raise CPU limit to 1000m."
            ),
            "kubectl_command": f"kubectl -n {ns} scale deployment/{svc.name} --replicas={rec_replicas} && kubectl -n {ns} set resources deployment/{svc.name} --limits=cpu=1000m",
            "hpa_yaml": hpa,
        }

    # Priority 3: Pod restarts or pod_down without CPU/mem saturation
    if restart_count > 0 or pod_down_count > 0 or "app_error_spike" in causes:
        rec_replicas = max(current_replicas, 2)
        return {
            "service_id": svc.id,
            "service_name": svc.name,
            "action": "stabilize_replicas",
            "urgency": "medium",
            "current_replicas": current_replicas,
            "recommended_replicas": rec_replicas,
            "recommended_cpu_limit": "500m",
            "recommended_memory_limit": "512Mi",
            "metrics_snapshot": {"restarts": restart_count, "pod_down": pod_down_count, "avg_cpu": round(avg_cpu, 1)},
            "reason": (
                f"Observed {restart_count} restart(s) and {pod_down_count} pod-down signal(s). "
                "Keep at least 2 replicas for PDB availability and inspect pod logs / readiness probes."
            ),
            "kubectl_command": f"kubectl -n {ns} scale deployment/{svc.name} --replicas={rec_replicas} && kubectl -n {ns} get events --sort-by=.lastTimestamp",
            "hpa_yaml": None,
        }

    # Priority 4: Over-provisioned / scale-in candidate
    if len(sample) >= 20 and current_replicas > 1 and peak_cpu < 25.0 and peak_mem < 35.0 and not open_incidents:
        rec_replicas = max(1, current_replicas - 1)
        return {
            "service_id": svc.id,
            "service_name": svc.name,
            "action": "scale_in",
            "urgency": "low",
            "current_replicas": current_replicas,
            "recommended_replicas": rec_replicas,
            "recommended_cpu_limit": "300m",
            "recommended_memory_limit": "256Mi",
            "metrics_snapshot": {"avg_cpu": round(avg_cpu, 1), "peak_cpu": round(peak_cpu, 1), "peak_mem": round(peak_mem, 1)},
            "reason": f"Workload is underutilized (peak CPU {peak_cpu:.1f}%, peak mem {peak_mem:.1f}%). Safe to scale down to {rec_replicas} replica(s).",
            "kubectl_command": f"kubectl -n {ns} scale deployment/{svc.name} --replicas={rec_replicas}",
            "hpa_yaml": None,
        }

    return {
        "service_id": svc.id,
        "service_name": svc.name,
        "action": "optimal",
        "urgency": "low",
        "current_replicas": current_replicas,
        "recommended_replicas": current_replicas,
        "recommended_cpu_limit": "500m",
        "recommended_memory_limit": "512Mi",
        "metrics_snapshot": {"avg_cpu": round(avg_cpu, 1), "peak_cpu": round(peak_cpu, 1), "avg_mem": round(avg_mem, 1), "peak_mem": round(peak_mem, 1)},
        "reason": f"Healthy headroom (avg CPU {avg_cpu:.1f}%, avg memory {avg_mem:.1f}%, no critical signals). Keep {current_replicas} replica(s).",
        "kubectl_command": f"kubectl -n {ns} top pods -l app={svc.name}",
        "hpa_yaml": None,
    }
