#!/usr/bin/env bash
# Start the SentinelLite frontend dev server on http://localhost:5173
set -euo pipefail
cd "$(dirname "$0")/../frontend"

if [ ! -d node_modules ]; then
  npm install --no-audit --no-fund
fi
exec npm run dev -- --host 127.0.0.1 --port 5173
