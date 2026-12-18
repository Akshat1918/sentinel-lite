import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("SENTINEL_DB", str(BASE_DIR / "sentinel.db"))
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Auth
SECRET_KEY = os.environ.get("SENTINEL_SECRET_KEY") or os.environ.get("SENTINEL_JWT_SECRET") or "dev-secret-change-me"
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.environ.get("SENTINEL_ACCESS_TOKEN_MINUTES", "720"))
RESET_TOKEN_MINUTES = int(os.environ.get("SENTINEL_RESET_TOKEN_MINUTES", "30"))

DEFAULT_SERVICE = "auth-api"
EVAL_SERVICE = "eval-sim"
DEFAULT_ORG = "Demo Org"
DEFAULT_PROJECT = "Demo Project"
DEFAULT_ADMIN_EMAIL = os.environ.get("SENTINEL_ADMIN_EMAIL", "admin@sentinel.local")
DEFAULT_ADMIN_PASSWORD = os.environ.get("SENTINEL_ADMIN_PASSWORD", "admin123")

TICK_SECONDS = 3.0

# Windows are measured in ticks (3s per tick)
WINDOW_SHORT = 20      # 1 minute  -> z-score baseline
WINDOW_LONG = 100      # 5 minutes -> context / evidence only

# Detector parameters
MIN_HISTORY_STATS = 20   # ticks (including current) before z-scores are active
IF_WARMUP_TICKS = 60     # Isolation Forest starts scoring after this many ticks
IF_REFIT_EVERY = 100     # refit IF on normal points after this many new normal points

Z_FLAG = 3.2             # metric z above this counts as flagged
Z_STRONG_SINGLE = 5.0    # a single metric z above this is enough to alert
Z_CORROBORATE = 2.2      # z above this counts as a corroborating metric
IF_MIN_CORROBORATE = 2   # IF-only alert needs at least this many corroborating metrics
Z_STRONG = 6.0           # severity: max |z| above this => high

# Incident lifecycle (event time, seconds)
COOLDOWN_SECONDS = 60
INCIDENT_MERGE_SECONDS = 300
INCIDENT_RESOLVE_SECONDS = 120

SIM_SEED = 42
