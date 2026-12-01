#!/usr/bin/env bash
# One-shot local setup: Python dependencies, derived datasets, frontend packages.
# Safe to re-run; every step is idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Python dependencies"
python -m pip install --upgrade pip
python -m pip install -r backend/requirements-dev.txt

echo "==> Environment file"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "    .env created from .env.example"
else
  echo "    .env already exists, left untouched"
fi

echo "==> Derived datasets"
if [ -f datasets/processed/endpoints.parquet ]; then
  echo "    already built (delete datasets/processed to force a rebuild)"
else
  (cd backend && python3 -m app.ml.datasets.build)
fi

echo "==> Model artifacts"
if [ -f model_artifacts/evaluation/summary.json ]; then
  echo "    already trained (run scripts/train.sh to retrain)"
else
  echo "    none found; run scripts/train.sh to train the endpoint models"
fi

echo "==> Frontend packages"
if command -v npm >/dev/null 2>&1; then
  (cd frontend && npm install)
else
  echo "    npm not found; skipping (Node 20+ required for the frontend)"
fi

echo
echo "Setup complete. Start the stack with:  scripts/run_dev.sh"
