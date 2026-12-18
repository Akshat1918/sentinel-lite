"""Combined detector decision + severity."""
from ..config import IF_MIN_CORROBORATE, Z_CORROBORATE, Z_FLAG, Z_STRONG, Z_STRONG_SINGLE


def evaluate(feats, if_score, settings=None):
    """Combined decision for one tick.

    stat_flag = (a single metric with |z| > z_strong_single)
                OR (>= 2 metrics with |z| > z_flag)
    ALERT if stat_flag OR (IF anomaly AND >= if_min_corroborate corroborating metrics).
    """
    s = settings or {}
    z_flag = float(s.get("z_flag", Z_FLAG))
    z_strong_single = float(s.get("z_strong_single", Z_STRONG_SINGLE))
    z_corroborate = float(s.get("z_corroborate", Z_CORROBORATE))
    if_min = int(s.get("if_min_corroborate", IF_MIN_CORROBORATE))
    z_strong = float(s.get("z_strong", Z_STRONG))

    z = feats.get("z") or {}
    if not feats.get("z_active") or not z:
        return {
            "alert": False,
            "warmup": True,
            "flags": {},
            "corroborate": 0,
            "max_abs_z": 0.0,
            "stat_flag": False,
            "if_flag": False,
            "if_score": if_score,
            "z_strong": z_strong,
        }
    flags = {m: round(v, 2) for m, v in z.items() if abs(v) > z_flag}
    corroborate = sum(1 for v in z.values() if abs(v) > z_corroborate)
    max_abs_z = max(abs(v) for v in z.values())
    strong_single = max_abs_z > z_strong_single
    multi = len(flags) >= 2
    stat_flag = strong_single or multi
    if_flag = if_score is not None and if_score < 0
    alert = stat_flag or (if_flag and corroborate >= if_min)
    return {
        "alert": alert,
        "warmup": False,
        "flags": flags,
        "corroborate": corroborate,
        "max_abs_z": round(max_abs_z, 2),
        "stat_flag": stat_flag,
        "strong_single": strong_single,
        "multi_metric": multi,
        "if_flag": if_flag,
        "if_score": if_score,
        "z_strong": z_strong,
    }


def severity_from(corroborate, max_abs_z, settings=None):
    z_strong = float((settings or {}).get("z_strong", Z_STRONG))
    if corroborate >= 3 or max_abs_z > z_strong:
        return "high"
    if corroborate == 2:
        return "medium"
    return "low"
