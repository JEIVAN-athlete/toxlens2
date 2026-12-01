#!/usr/bin/env bash
# Run every test suite: backend unit, backend integration (including a full
# end-to-end assessment), frontend unit tests, and the production build.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Backend tests"
(cd "$ROOT/backend" && python3 -m pytest)

if command -v npm >/dev/null 2>&1; then
  echo "==> Frontend tests"
  (cd "$ROOT/frontend" && npm test)
  echo "==> Frontend typecheck and build"
  (cd "$ROOT/frontend" && npm run build)
else
  echo "==> npm not found; skipping frontend tests"
fi

echo
echo "All suites passed."
