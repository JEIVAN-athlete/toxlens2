"""Per-endpoint training pipeline.

One independent binary classifier per toxicity endpoint. Nothing is shared
across endpoints and no endpoint is merged with another.

Protocol, per endpoint:

1. Select rows where the endpoint is *measured*. NaN rows are excluded from
   that endpoint only — they still train other endpoints.
2. Bemis-Murcko scaffold split into train / validation / test.
3. Fit candidate models on **train** only.
4. Choose the model family and the operating threshold on **validation**
   (selection metric: AUPRC; threshold: max MCC).
5. Calibrate probabilities on **validation** with Platt scaling.
6. Evaluate exactly once on **test**, which is touched by nothing above.
7. Fit the applicability domain on train fingerprints; derive its threshold
   from the validation similarity distribution.

The legacy pipeline checkpointed on best *test* F1 with early stopping on the
same signal. That is why its reported numbers were not usable, and why the
test set here is read only in step 6.
"""

from __future__ import annotations

import json
import platform
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.ml.datasets.build import ENDPOINT_DEFINITIONS, MODELLED_ENDPOINTS
from app.ml.evaluation import metrics as M
from app.ml.preprocessing.featurizer import (
    FEATURIZER_VERSION,
    N_FEATURES,
    binary_fingerprint,
    featurize,
    parse_smiles,
    tanimoto_to_matrix,
)
from app.ml.preprocessing.splitting import scaffold_overlap, scaffold_split

RANDOM_SEED = 42
MIN_POSITIVES_TO_TRAIN = 25
MIN_TEST_POSITIVES = 5


@dataclass
class TrainedEndpoint:
    endpoint: str
    status: str  # "trained" | "skipped_insufficient_data"
    reason: str | None = None
    payload: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Candidate models
# ---------------------------------------------------------------------------


def _candidates(n_pos: int, n_neg: int) -> dict[str, Any]:
    """Model families appropriate to sparse, imbalanced fingerprint data.

    Class weighting rather than resampling: downsampling the majority class, as
    the legacy pipeline did, discards most of the measured negatives and
    destroys the prevalence information the calibration step needs.
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier

    pos_weight = max(1.0, n_neg / max(1, n_pos))

    return {
        "logistic_l2": Pipeline(
            [
                ("scale", StandardScaler(with_mean=False)),
                (
                    "clf",
                    LogisticRegression(
                        C=0.1,
                        max_iter=3000,
                        class_weight="balanced",
                        solver="liblinear",
                        random_state=RANDOM_SEED,
                    ),
                ),
            ]
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=400,
            min_samples_leaf=2,
            max_features="sqrt",
            class_weight="balanced_subsample",
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
        "xgboost": XGBClassifier(
            n_estimators=350,
            max_depth=6,
            learning_rate=0.06,
            subsample=0.85,
            colsample_bytree=0.4,
            min_child_weight=2.0,
            reg_lambda=1.5,
            scale_pos_weight=pos_weight,
            tree_method="hist",
            eval_metric="aucpr",
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
    }


def _fit_platt(p_raw: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Platt scaling fitted on validation probabilities.

    Returns ``(a, b)`` for ``sigmoid(a * logit(p) + b)``. Falls back to the
    identity transform when validation has a single class.
    """
    from sklearn.linear_model import LogisticRegression

    if y.sum() in (0, y.size):
        return 1.0, 0.0
    eps = 1e-6
    p = np.clip(p_raw, eps, 1 - eps)
    z = np.log(p / (1 - p)).reshape(-1, 1)
    lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=2000)
    lr.fit(z, y)
    return float(lr.coef_[0][0]), float(lr.intercept_[0])


def apply_platt(p_raw: np.ndarray, a: float, b: float) -> np.ndarray:
    eps = 1e-6
    p = np.clip(np.asarray(p_raw, dtype=float), eps, 1 - eps)
    z = np.log(p / (1 - p))
    return 1.0 / (1.0 + np.exp(-(a * z + b)))


# ---------------------------------------------------------------------------
# Feature cache
# ---------------------------------------------------------------------------


def build_feature_cache(smiles: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Featurise once for all endpoints. Returns (X, binary_fps, valid_mask)."""
    X = np.zeros((len(smiles), N_FEATURES), dtype=np.float32)
    fps: list[np.ndarray] = []
    valid = np.ones(len(smiles), dtype=bool)
    for i, smi in enumerate(smiles):
        try:
            X[i] = featurize(smi)
            fps.append(binary_fingerprint(parse_smiles(smi)))
        except Exception:
            valid[i] = False
            fps.append(np.zeros(2048, dtype=np.uint8))
    return X, np.vstack(fps), valid


# ---------------------------------------------------------------------------
# Per-endpoint training
# ---------------------------------------------------------------------------


def train_endpoint(
    endpoint: str,
    df: pd.DataFrame,
    X: np.ndarray,
    fps: np.ndarray,
    valid: np.ndarray,
    artifacts_dir: Path,
) -> TrainedEndpoint:
    import joblib

    measured = df[endpoint].notna().to_numpy() & valid
    idx = np.flatnonzero(measured)
    y_all = df[endpoint].to_numpy()[idx].astype(int)
    n_pos = int(y_all.sum())

    if n_pos < MIN_POSITIVES_TO_TRAIN:
        return TrainedEndpoint(
            endpoint,
            "skipped_insufficient_data",
            reason=(
                f"Only {n_pos} measured positives (minimum {MIN_POSITIVES_TO_TRAIN}). "
                "No model trained; the platform reports this endpoint as unavailable "
                "rather than serving an unvalidated prediction."
            ),
        )

    scaffolds = df["scaffold"].to_numpy()[idx]
    split = scaffold_split(list(scaffolds), seed=RANDOM_SEED)
    overlap = scaffold_overlap(list(scaffolds), split)
    assert sum(overlap.values()) == 0, f"scaffold leakage in {endpoint}: {overlap}"

    Xe, fpse = X[idx], fps[idx]
    tr, va, te = split.train, split.validation, split.test
    y_tr, y_va, y_te = y_all[tr], y_all[va], y_all[te]

    if y_te.sum() < MIN_TEST_POSITIVES or y_va.sum() < 3:
        return TrainedEndpoint(
            endpoint,
            "skipped_insufficient_data",
            reason=(
                f"Scaffold split leaves too few positives to evaluate honestly "
                f"(validation={int(y_va.sum())}, test={int(y_te.sum())}). "
                "Reporting a metric from this split would not be meaningful."
            ),
        )

    t0 = time.time()
    results: dict[str, dict[str, Any]] = {}
    fitted: dict[str, Any] = {}

    for name, model in _candidates(int(y_tr.sum()), int((y_tr == 0).sum())).items():
        model.fit(Xe[tr], y_tr)
        p_va = model.predict_proba(Xe[va])[:, 1]
        results[name] = {"validation": M.compute(y_va, p_va).to_dict()}
        fitted[name] = model

    # --- selection on validation AUPRC, never on test -----------------------
    def _score(name: str) -> float:
        v = results[name]["validation"]["auprc"]
        return v if v is not None else -1.0

    best_name = max(results, key=_score)
    best = fitted[best_name]

    p_va_raw = best.predict_proba(Xe[va])[:, 1]
    a, b = _fit_platt(p_va_raw, y_va)
    p_va_cal = apply_platt(p_va_raw, a, b)
    threshold, va_mcc = M.best_threshold(y_va, p_va_cal)

    # --- applicability domain, fitted on train only -------------------------
    sims_va = np.array(
        [float(tanimoto_to_matrix(fpse[j], fpse[tr]).max()) for j in va],
        dtype=np.float32,
    )
    ad_threshold = float(np.quantile(sims_va, 0.05)) if sims_va.size else 0.0

    # --- single independent test evaluation ---------------------------------
    p_te_raw = best.predict_proba(Xe[te])[:, 1]
    p_te_cal = apply_platt(p_te_raw, a, b)
    test_uncal = M.compute(y_te, p_te_raw, threshold=threshold).to_dict()
    test_cal = M.compute(y_te, p_te_cal, threshold=threshold).to_dict()

    sims_te = np.array(
        [float(tanimoto_to_matrix(fpse[j], fpse[tr]).max()) for j in te],
        dtype=np.float32,
    )
    in_domain = sims_te >= ad_threshold
    test_in_domain = (
        M.compute(y_te[in_domain], p_te_cal[in_domain], threshold=threshold).to_dict()
        if in_domain.sum() > 0 and 0 < y_te[in_domain].sum() < in_domain.sum()
        else None
    )

    # Prevalence-matched trivial baselines, for context in the report.
    rng = np.random.default_rng(RANDOM_SEED)
    baseline_random = M.compute(y_te, rng.random(y_te.size), threshold=0.5).to_dict()

    model_dir = artifacts_dir / "checkpoints" / endpoint
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(best, model_dir / "model.joblib", compress=3)
    np.savez_compressed(
        model_dir / "domain.npz",
        train_fingerprints=fpse[tr].astype(np.uint8),
        validation_similarity=sims_va,
    )

    payload = {
        "endpoint": endpoint,
        "definition": ENDPOINT_DEFINITIONS.get(endpoint, {}),
        "model_family": best_name,
        "model_version": f"{endpoint}-v1",
        "featurizer_version": FEATURIZER_VERSION,
        "random_seed": RANDOM_SEED,
        "training_seconds": round(time.time() - t0, 1),
        "split": {
            "strategy": split.strategy,
            "sizes": split.sizes(),
            "scaffold_overlap": overlap,
            **split.meta,
        },
        "class_distribution": {
            "train_positive": int(y_tr.sum()),
            "train_total": int(y_tr.size),
            "validation_positive": int(y_va.sum()),
            "validation_total": int(y_va.size),
            "test_positive": int(y_te.sum()),
            "test_total": int(y_te.size),
        },
        "calibration": {
            "method": "platt_scaling_on_validation",
            "a": round(a, 6),
            "b": round(b, 6),
        },
        "operating_threshold": {
            "value": threshold,
            "selected_on": "validation",
            "criterion": "max_mcc",
            "validation_mcc": va_mcc,
        },
        "applicability_domain": {
            "method": "max_tanimoto_to_training_set",
            "fingerprint": "ecfp4_2048_binary",
            "threshold": round(ad_threshold, 4),
            "threshold_rule": "5th percentile of validation max-similarity",
            "test_fraction_in_domain": round(float(in_domain.mean()), 4),
        },
        "candidate_validation_metrics": {k: v["validation"] for k, v in results.items()},
        "test_metrics": test_cal,
        "test_metrics_uncalibrated": test_uncal,
        "test_metrics_in_domain_only": test_in_domain,
        "baseline_random_test": baseline_random,
    }
    (artifacts_dir / "metadata").mkdir(parents=True, exist_ok=True)
    (artifacts_dir / "metadata" / f"{endpoint}.json").write_text(json.dumps(payload, indent=2))
    return TrainedEndpoint(endpoint, "trained", payload=payload)


def run(processed_dir: Path, artifacts_dir: Path) -> dict:
    import sklearn
    import xgboost

    df = pd.read_parquet(processed_dir / "endpoints.parquet")
    smiles = df["canonical_smiles"].tolist()
    print(f"Featurising {len(smiles)} molecules ...")
    X, fps, valid = build_feature_cache(smiles)
    print(f"  valid: {int(valid.sum())}  features: {X.shape[1]}")

    trained: list[dict] = []
    skipped: list[dict] = []
    for endpoint in MODELLED_ENDPOINTS:
        print(f"[{endpoint}] ", end="", flush=True)
        res = train_endpoint(endpoint, df, X, fps, valid, artifacts_dir)
        if res.status == "trained":
            p = res.payload
            t = p["test_metrics"]
            print(
                f"{p['model_family']:<14} test AUPRC={t['auprc']} "
                f"(baseline {t['auprc_baseline']:.3f}, lift {t['auprc_lift']}) "
                f"AUROC={t['auroc']} MCC={t['mcc']}"
            )
            trained.append(p)
        else:
            print(f"SKIPPED — {res.reason}")
            skipped.append({"endpoint": res.endpoint, "reason": res.reason})

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "featurizer_version": FEATURIZER_VERSION,
        "random_seed": RANDOM_SEED,
        "environment": {
            "python": platform.python_version(),
            "scikit_learn": sklearn.__version__,
            "xgboost": xgboost.__version__,
            "numpy": np.__version__,
        },
        "protocol": {
            "split": "Bemis-Murcko scaffold, 70/15/15, deterministic",
            "model_selection": "validation AUPRC",
            "threshold_selection": "validation max MCC",
            "calibration": "Platt scaling fitted on validation",
            "test_set_usage": "read exactly once, after all selection",
        },
        "n_trained": len(trained),
        "n_skipped": len(skipped),
        "trained_endpoints": [
            {
                "endpoint": p["endpoint"],
                "model_family": p["model_family"],
                "test_auprc": p["test_metrics"]["auprc"],
                "test_auprc_baseline": p["test_metrics"]["auprc_baseline"],
                "test_auprc_lift": p["test_metrics"]["auprc_lift"],
                "test_auroc": p["test_metrics"]["auroc"],
                "test_mcc": p["test_metrics"]["mcc"],
                "test_ece": p["test_metrics"]["ece"],
                "test_n": p["test_metrics"]["n"],
                "test_n_positive": p["test_metrics"]["n_positive"],
            }
            for p in trained
        ],
        "skipped_endpoints": skipped,
    }
    (artifacts_dir / "evaluation").mkdir(parents=True, exist_ok=True)
    (artifacts_dir / "evaluation" / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    import argparse

    root = Path(__file__).resolve().parents[4]
    parser = argparse.ArgumentParser(description="Train per-endpoint toxicity models.")
    parser.add_argument("--processed", type=Path, default=root / "datasets" / "processed")
    parser.add_argument("--artifacts", type=Path, default=root / "model_artifacts")
    args = parser.parse_args()

    summary = run(args.processed, args.artifacts)
    print(f"\nTrained {summary['n_trained']} endpoints, skipped {summary['n_skipped']}.")


if __name__ == "__main__":
    main()
