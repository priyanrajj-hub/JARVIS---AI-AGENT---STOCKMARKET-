#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

LAN_IP=""
if command -v hostname >/dev/null 2>&1; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
fi

echo "Starting J.A.R.V.I.S. Live Trading & AI Market Predictor..."
echo "  Local Browser : http://127.0.0.1:8000"
if [ -n "$LAN_IP" ]; then
  echo "  LAN / Mobile  : http://${LAN_IP}:8000"
fi

python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
