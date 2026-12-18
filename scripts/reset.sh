#!/usr/bin/env bash
# Reset the demo database (stop any running backend first).
set -euo pipefail
cd "$(dirname "$0")/../backend"

if pgrep -f "uvicorn app.main:app" >/dev/null 2>&1; then
  echo "Stopping running uvicorn backend..."
  pkill -f "uvicorn app.main:app" || true
  sleep 1
fi

rm -f sentinel.db sentinel.db-shm sentinel.db-wal
echo "Database reset. Start the backend again with scripts/run_backend.sh"
echo "Wait ~60s for the statistical detector (20 ticks) before injecting anomalies;"
echo "wait ~3 minutes if you want the Isolation Forest active too."
