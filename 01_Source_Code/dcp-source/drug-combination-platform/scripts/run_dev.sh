#!/usr/bin/env bash
# Start the backend and the frontend dev server together.
# Backend: http://127.0.0.1:8000  (docs at /docs)
# Frontend: http://127.0.0.1:5173 (proxies /api to the backend)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cleanup() {
  [ -n "${BACKEND_PID:-}" ] && kill "$BACKEND_PID" 2>/dev/null || true
  [ -n "${FRONTEND_PID:-}" ] && kill "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "==> Backend on :8000"
(cd "$ROOT/backend" && python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

sleep 3
echo "==> Frontend on :5173"
(cd "$ROOT/frontend" && npm run dev) &
FRONTEND_PID=$!

wait
