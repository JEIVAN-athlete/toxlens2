"""Classification metrics for severely imbalanced toxicology endpoints.

Accuracy is close to useless here — an endpoint with a 2.9% positive rate
scores 97.1% accuracy by predicting "negative" for everything. AUPRC, MCC and
balanced accuracy are therefore reported first, and a prevalence-matched
baseline is computed for every endpoint so a metric can be read against the
only number that matters: what a trivial model would have achieved.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    roc_auc_score,
)


@dataclass
class ClassificationMetrics:
    n: int
    n_positive: int
    positive_rate: float
    threshold: float
    auroc: float | None
    auprc: float | None
    auprc_baseline: float
    auprc_lift: float | None
    mcc: float
    f1: float
    precision: float
    recall: float
    balanced_accuracy: float
    brier: float
    ece: float
    tn: int
    fp: int
    fn: int
    tp: int

    def to_dict(self) -> dict:
        return asdict(self)


def expected_calibration_error(
    y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10
) -> float:
    """Equal-width binned |confidence - accuracy|, weighted by bin population."""
    if y_true.size == 0:
        return float("nan")
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(y_prob, bins[1:-1], right=True), 0, n_bins - 1)
    ece = 0.0
    for b in range(n_bins):
        mask = idx == b
        if not mask.any():
            continue
        ece += (mask.sum() / y_true.size) * abs(
            float(y_prob[mask].mean()) - float(y_true[mask].mean())
        )
    return float(ece)


def compute(
    y_true: np.ndarray, y_prob: np.ndarray, *, threshold: float = 0.5
) -> ClassificationMetrics:
    y_true = np.asarray(y_true).astype(int).ravel()
    y_prob = np.asarray(y_prob, dtype=float).ravel()
    y_pred = (y_prob >= threshold).astype(int)

    n = int(y_true.size)
    n_pos = int(y_true.sum())
    prevalence = n_pos / n if n else 0.0
    single_class = n_pos == 0 or n_pos == n

    auroc = None if single_class else float(roc_auc_score(y_true, y_prob))
    auprc = None if single_class else float(average_precision_score(y_true, y_prob))

    # A random classifier's average precision equals the positive rate.
    lift = (auprc / prevalence) if (auprc is not None and prevalence > 0) else None

    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(v) for v in cm.ravel())

    return ClassificationMetrics(
        n=n,
        n_positive=n_pos,
        positive_rate=round(prevalence, 6),
        threshold=round(float(threshold), 4),
        auroc=None if auroc is None else round(auroc, 4),
        auprc=None if auprc is None else round(auprc, 4),
        auprc_baseline=round(prevalence, 6),
        auprc_lift=None if lift is None else round(lift, 3),
        mcc=round(float(matthews_corrcoef(y_true, y_pred)) if not single_class else 0.0, 4),
        f1=round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        precision=round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        recall=round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        balanced_accuracy=round(
            float(balanced_accuracy_score(y_true, y_pred)) if not single_class else 0.5, 4
        ),
        brier=round(float(brier_score_loss(y_true, y_prob)), 4),
        ece=round(expected_calibration_error(y_true, y_prob), 4),
        tn=tn,
        fp=fp,
        fn=fn,
        tp=tp,
    )


def best_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> tuple[float, float]:
    """Threshold maximising MCC, searched on the *validation* set only.

    Returns ``(threshold, mcc)``. Selecting an operating point on the test set
    would be the same error the legacy pipeline made with early stopping.
    """
    y_true = np.asarray(y_true).astype(int).ravel()
    y_prob = np.asarray(y_prob, dtype=float).ravel()
    if y_true.sum() in (0, y_true.size):
        return 0.5, 0.0
    candidates = np.unique(np.round(np.concatenate([y_prob, [0.5]]), 4))
    candidates = candidates[(candidates > 0.0) & (candidates < 1.0)]
    if candidates.size == 0:
        return 0.5, 0.0
    if candidates.size > 400:  # keep the sweep bounded
        candidates = np.quantile(candidates, np.linspace(0, 1, 400))
    best_t, best_m = 0.5, -2.0
    for t in candidates:
        m = float(matthews_corrcoef(y_true, (y_prob >= t).astype(int)))
        if m > best_m:
            best_t, best_m = float(t), m
    return round(best_t, 4), round(best_m, 4)


__all__ = [
    "ClassificationMetrics",
    "best_threshold",
    "compute",
    "expected_calibration_error",
]
