"""In-memory state for alert cooldown / snapshot dedupe."""
from ..config import COOLDOWN_SECONDS

SEV_ORDER = {"low": 0, "medium": 1, "high": 2}


def max_severity(a, b):
    return a if SEV_ORDER.get(a, 0) >= SEV_ORDER.get(b, 0) else b


class IncidentEngine:
    def __init__(self):
        self.last_alert_ts = {}   # key -> datetime (event time)
        self.last_hash = {}       # key -> snapshot hash

    def clear_service(self, service):
        for d in (self.last_alert_ts, self.last_hash):
            for k in [k for k in list(d) if k == service or (isinstance(k, tuple) and k and k[0] == service)]:
                d.pop(k, None)

    def in_cooldown(self, key, ts, cooldown_seconds=COOLDOWN_SECONDS):
        last = self.last_alert_ts.get(key)
        return last is not None and (ts - last).total_seconds() < cooldown_seconds

    def same_snapshot(self, key, snapshot_hash):
        return self.last_hash.get(key) == snapshot_hash

    def record_alert(self, key, ts, snapshot_hash):
        self.last_alert_ts[key] = ts
        self.last_hash[key] = snapshot_hash


engine = IncidentEngine()
