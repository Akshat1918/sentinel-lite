from ..config import (
    COOLDOWN_SECONDS,
    IF_MIN_CORROBORATE,
    INCIDENT_MERGE_SECONDS,
    INCIDENT_RESOLVE_SECONDS,
    Z_CORROBORATE,
    Z_FLAG,
    Z_STRONG,
    Z_STRONG_SINGLE,
)
from ..db import SessionLocal
from ..models import ProjectSettings
from ..utils import utcnow


DEFAULTS = {
    "z_flag": Z_FLAG,
    "z_strong_single": Z_STRONG_SINGLE,
    "z_corroborate": Z_CORROBORATE,
    "if_min_corroborate": IF_MIN_CORROBORATE,
    "z_strong": Z_STRONG,
    "cooldown_seconds": COOLDOWN_SECONDS,
    "merge_seconds": INCIDENT_MERGE_SECONDS,
    "resolve_seconds": INCIDENT_RESOLVE_SECONDS,
}


def defaults_dict():
    return dict(DEFAULTS)


def get_project_settings(project_id: int | None) -> dict:
    if not project_id:
        return defaults_dict()
    db = SessionLocal()
    try:
        s = db.get(ProjectSettings, project_id)
        if not s:
            return defaults_dict()
        return {
            "z_flag": float(s.z_flag),
            "z_strong_single": float(s.z_strong_single),
            "z_corroborate": float(s.z_corroborate),
            "if_min_corroborate": int(s.if_min_corroborate),
            "z_strong": float(s.z_strong),
            "cooldown_seconds": int(s.cooldown_seconds),
            "merge_seconds": int(s.merge_seconds),
            "resolve_seconds": int(s.resolve_seconds),
        }
    finally:
        db.close()
