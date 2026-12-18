#!/usr/bin/env bash
# Start the SentinelLite backend on http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")/../backend"

if [ ! -x .venv/bin/python ]; then
  echo "No virtualenv found. Create it first:"
  echo "  uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt"
  exit 1
fi

exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 "$@"
