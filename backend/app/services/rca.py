"""Rule-based root-cause mapping, confidence, and playbooks."""
import json

CORE_METRICS = ["latency_ms", "error_rate_pct", "requests_per_min", "cpu_pct", "memory_pct"]


def _comparable(metric_z, *others, ratio=0.5):
    best_other = max(abs(v) for v in others) if others else 0.0
    return abs(metric_z) >= best_other * ratio


def classify_cause(z: dict):
    zl = z.get("latency_ms", 0.0)
    ze = z.get("error_rate_pct", 0.0)
    zr = z.get("requests_per_min", z.get("requests", 0.0))
    zc = z.get("cpu_pct", 0.0)
    zm = z.get("memory_pct", 0.0)

    if zr < -3 and _comparable(zr, zl, ze, zc, zm):
        return _with_playbook({
            "cause_type": "traffic_drop",
            "likely_cause": "Traffic dropped sharply below baseline - possible outage or upstream/DNS failure.",
            "suggested_action": "Check upstream, load balancer and DNS; review recent deploys.",
        })
    if ze > 3 and _comparable(ze, zl, zr, zc, zm):
        return _with_playbook({
            "cause_type": "app_error_spike",
            "likely_cause": "Error rate spiked while other signals stayed lower - likely an application fault.",
            "suggested_action": "Check recent deploy and error logs.",
        })
    if zr > 3 and _comparable(zr, zl, zc, ze, zm) and (zc > 1.5 or zl > 1.5):
        return _with_playbook({
            "cause_type": "traffic_surge",
            "likely_cause": "Traffic surged above baseline, pushing CPU and latency up - possible overload.",
            "suggested_action": "Scale replicas / enable rate limiting.",
        })
    if zm > 4 and zm >= zc and zl < 3 and abs(zr) < 3:
        return _with_playbook({
            "cause_type": "memory_leak",
            "likely_cause": "Memory usage climbed sharply while latency and traffic stayed normal - possible leak.",
            "suggested_action": "Inspect heap growth / schedule a restart.",
        })
    if (zc > 3 or zm > 3) and zl > 1.5:
        return _with_playbook({
            "cause_type": "resource_exhaustion",
            "likely_cause": "CPU/memory saturation is pushing latency up while traffic stays normal.",
            "suggested_action": "Raise resource limits / restart the leaking pod.",
        })
    if zl > 3 and ze < zl and zc <= 3 and zm <= 3 and abs(zr) < 3:
        return _with_playbook({
            "cause_type": "latency_degradation",
            "likely_cause": "Latency rose sharply without a traffic or resource change - likely a slow downstream dependency.",
            "suggested_action": "Check downstream dependencies and database.",
        })
    worst = max(CORE_METRICS, key=lambda m: abs(z.get(m, 0.0)))
    return _with_playbook({
        "cause_type": "generic_anomaly",
        "likely_cause": f"Unusual behavior detected on {worst} (z={z.get(worst,0.0):.1f}).",
        "suggested_action": "Inspect the top deviating metrics and correlated logs/traces.",
    })


def top_reasons(z, cur, baseline, k=3):
    rows = []
    for m in CORE_METRICS:
        if m not in z:
            continue
        mean = baseline[m]["mean"]
        dev = ((cur[m] - mean) / abs(mean) * 100.0) if abs(mean) > 1e-9 else None
        rows.append({
            "metric": m,
            "value": round(float(cur[m]), 2),
            "baseline_mean": round(float(mean), 2),
            "z": round(float(z[m]), 2),
            "deviation_pct": round(dev, 1) if dev is not None else None,
        })
    rows.sort(key=lambda r: abs(r["z"]), reverse=True)
    return rows[:k]


PLAYBOOKS = {
    "traffic_drop": ["Check upstream/LB/DNS health", "Verify recent deploy/route changes", "Confirm dependency availability", "Roll back bad config if needed"],
    "app_error_spike": ["Check error logs for top exception", "Compare with recent deploy", "Roll back or hotfix", "Add guardrails/tests for failing path"],
    "traffic_surge": ["Enable rate limiting", "Scale replicas/HPA", "Protect downstreams with timeouts/circuit breakers", "Cache hot endpoints"],
    "memory_leak": ["Inspect heap/object growth", "Restart leaking pod as mitigation", "Compare memory by release", "Patch leak and add memory alert"],
    "resource_exhaustion": ["Check CPU/memory limits and throttling", "Scale up/out", "Restart unhealthy pod", "Profile hot path"],
    "latency_degradation": ["Check downstream dependency latency", "Inspect DB slow queries", "Check network/timeouts", "Add fallback/circuit breaker"],
    "generic_anomaly": ["Inspect top metrics", "Correlate logs/traces around timestamp", "Check recent deploy/config changes"],
}


def _with_playbook(cause):
    cause["remediation_playbook"] = PLAYBOOKS.get(cause["cause_type"], PLAYBOOKS["generic_anomaly"])
    return cause


def confidence_breakdown(
    z: dict,
    reasons: list,
    logs: list | None = None,
    traces: list | None = None,
    health: list | None = None,
    has_upstream_correlation: bool = False,
):
    factors = [{"label": "Base rule match", "delta": 0.45}]
    score = 0.45
    maxz = max((abs(r.get("z", 0.0)) for r in reasons), default=0.0)
    z_bonus = round(min(0.25, maxz / 40.0), 2)
    if z_bonus > 0:
        score += z_bonus
        factors.append({"label": f"Peak z-score ({maxz:.1f}σ)", "delta": z_bonus})
    if len(reasons) >= 2:
        score += 0.08
        factors.append({"label": "Multi-metric corroboration", "delta": 0.08})
    if logs:
        score += 0.07
        factors.append({"label": f"Correlated logs ({len(logs)})", "delta": 0.07})
    if traces:
        score += 0.07
        factors.append({"label": f"Correlated trace spans ({len(traces)})", "delta": 0.07})
    if health:
        score += 0.08
        factors.append({"label": f"K8s health signals ({len(health)})", "delta": 0.08})
    if has_upstream_correlation:
        score += 0.04
        factors.append({"label": "Upstream incident match", "delta": 0.04})
    weak = sum(1 for v in z.values() if 1.5 < abs(v) < 2.5)
    if weak:
        penalty = round(min(0.1, weak * 0.02), 2)
        score -= penalty
        factors.append({"label": "Borderline signal noise", "delta": -penalty})
    final_score = round(max(0.35, min(0.98, score)), 2)
    return {"score": final_score, "factors": factors}


def confidence_score(z: dict, reasons: list, logs: list | None = None, traces: list | None = None, health: list | None = None):
    return confidence_breakdown(z, reasons, logs=logs, traces=traces, health=health)["score"]


def playbook_for(cause_type: str):
    return PLAYBOOKS.get(cause_type, PLAYBOOKS["generic_anomaly"])
