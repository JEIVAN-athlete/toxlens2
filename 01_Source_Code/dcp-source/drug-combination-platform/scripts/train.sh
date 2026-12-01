#!/usr/bin/env bash
# Rebuild the derived datasets and retrain every endpoint model.
#
# Training reads the final test set exactly once, after model choice and
# threshold selection are complete. Re-running this overwrites
# model_artifacts/, including the evaluation summary the UI displays.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"

echo "==> Building derived datasets"
python3 -m app.ml.datasets.build

echo "==> Training endpoint models"
python3 -m app.ml.training.train

echo
echo "Done. Metrics: model_artifacts/evaluation/summary.json"
