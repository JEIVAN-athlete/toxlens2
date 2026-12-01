"""Inference service for the per-endpoint toxicity models.

Every prediction returned by this module carries four things the legacy
pipeline did not provide:

* the **endpoint it refers to** — never a bare "toxicity" verdict;
* a **calibrated** probability, using the Platt parameters fitted on the
  validation split, with the raw probability kept alongside it;
* an **applicability-domain** judgement from Tanimoto similarity to the
  training set, so out-of-domain molecules are flagged rather than scored
  confidently;
* the **model's measured test performance**, so a caller can weigh the
  prediction against what the model is actually known to achieve.

The predictor refuses to serve a model whose recorded featurizer version does
not match the running code, because a silent feature-layout change would
produce confident nonsense.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from app.ml.preprocessing.featurizer import (
    FEATURIZER_VERSION,
    InvalidMoleculeError,
    binary_fingerprint,
    featurize,
    parse_smiles,
    tanimoto_to_matrix,
)
from app.ml.training.train import apply_platt


@dataclass
class EndpointPrediction:
    """One endpoint, one molecule. Deliberately verbose — no field is decorative."""

    endpoint: str
    endpoint_label: str
    assay: str
    measures: str
    organ_system: str
    probability: float
    probability_uncalibrated: float
    threshold: float
    flag: str  # "active" | "inactive"
    #: Similarity of this molecule to the nearest training molecule.
    nearest_training_similarity: float
    in_applicability_domain: bool
    #: True when the molecule is (fingerprint-)identical to a training molecule,
    #: so the output reflects memorisation rather than generalisation. Most
    #: marketed drugs fall in this category for these public datasets.
    present_in_training_data: bool
    #: Spread across ensemble members where the family exposes them, else None.
    prediction_spread: float | None
    model_family: str
    model_version: str
    #: Measured test-set performance of this model, for honest weighting.
    model_test_auprc: float | None
    model_test_auprc_baseline: float
    model_test_auroc: float | None
    model_test_mcc: float
    reliability: str  # "moderate" | "low" | "very_low"
    reliability_reason: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MoleculePredictionSet:
    """All endpoint predictions for a single molecule.

    There is no aggregate score. Collapsing 13 unrelated assay endpoints into
    one number is the error that produced the legacy project's merged label,
    and it is not reproduced here at inference time either.
    """

    canonical_smiles: str
    predictions: list[EndpointPrediction] = field(default_factory=list)
    unavailable_endpoints: list[dict[str, str]] = field(default_factory=list)
    featurizer_version: str = FEATURIZER_VERSION

    @property
    def active_endpoints(self) -> list[EndpointPrediction]:
        return [p for p in self.predictions if p.flag == "active"]

    @property
    def n_out_of_domain(self) -> int:
        return sum(1 for p in self.predictions if not p.in_applicability_domain)

    @property
    def n_memorised(self) -> int:
        return sum(1 for p in self.predictions if p.present_in_training_data)

    def to_dict(self) -> dict:
        return {
            "canonical_smiles": self.canonical_smiles,
            "featurizer_version": self.featurizer_version,
            "predictions": [p.to_dict() for p in self.predictions],
            "unavailable_endpoints": self.unavailable_endpoints,
            "summary": {
                "n_endpoints_evaluated": len(self.predictions),
                "n_flagged_active": len(self.active_endpoints),
                "n_out_of_applicability_domain": self.n_out_of_domain,
                "n_recalled_from_training_data": self.n_memorised,
                "note": (
                    "Endpoint flags are independent single-molecule model outputs. "
                    "They are not summed, averaged or combined into an overall "
                    "toxicity score, and they say nothing about the behaviour of "
                    "this molecule in combination with another."
                ),
            },
        }


class ModelNotLoadedError(RuntimeError):
    pass


class ToxicityPredictor:
    """Lazily loads per-endpoint artifacts and serves calibrated predictions."""

    def __init__(self, artifacts_dir: Path) -> None:
        self.artifacts_dir = Path(artifacts_dir)
        self._lock = threading.Lock()
        self._models: dict[str, Any] = {}
        self._meta: dict[str, dict] = {}
        self._domain: dict[str, np.ndarray] = {}
        self._load_errors: dict[str, str] = {}
        self._discovered = False

    # -- loading ----------------------------------------------------------

    def _discover(self) -> None:
        if self._discovered:
            return
        with self._lock:
            if self._discovered:
                return
            meta_dir = self.artifacts_dir / "metadata"
            if meta_dir.is_dir():
                for path in sorted(meta_dir.glob("*.json")):
                    try:
                        meta = json.loads(path.read_text())
                    except Exception as exc:
                        self._load_errors[path.stem] = f"unreadable metadata: {exc}"
                        continue
                    endpoint = meta.get("endpoint", path.stem)
                    recorded = meta.get("featurizer_version")
                    if recorded != FEATURIZER_VERSION:
                        self._load_errors[endpoint] = (
                            f"featurizer mismatch: artifact={recorded} "
                            f"runtime={FEATURIZER_VERSION}. Retrain required."
                        )
                        continue
                    self._meta[endpoint] = meta
            self._discovered = True

    def _model(self, endpoint: str):
        if endpoint in self._models:
            return self._models[endpoint]
        import joblib

        with self._lock:
            if endpoint in self._models:
                return self._models[endpoint]
            path = self.artifacts_dir / "checkpoints" / endpoint / "model.joblib"
            if not path.is_file():
                raise ModelNotLoadedError(f"No checkpoint for endpoint {endpoint!r}.")
            self._models[endpoint] = joblib.load(path)
            dom = self.artifacts_dir / "checkpoints" / endpoint / "domain.npz"
            if dom.is_file():
                with np.load(dom) as z:
                    self._domain[endpoint] = z["train_fingerprints"]
            return self._models[endpoint]

    # -- status -----------------------------------------------------------

    @property
    def available_endpoints(self) -> list[str]:
        self._discover()
        return sorted(self._meta)

    def status(self) -> dict:
        """Honest model-availability report for ``GET /api/v1/models/status``."""
        self._discover()
        summary_path = self.artifacts_dir / "evaluation" / "summary.json"
        summary = json.loads(summary_path.read_text()) if summary_path.is_file() else None
        return {
            "featurizer_version": FEATURIZER_VERSION,
            "artifacts_dir": str(self.artifacts_dir),
            "n_endpoints_available": len(self._meta),
            "endpoints": [
                {
                    "endpoint": ep,
                    "model_family": m["model_family"],
                    "model_version": m["model_version"],
                    "label": m.get("definition", {}).get("label", ep),
                    "test_auprc": m["test_metrics"]["auprc"],
                    "test_auprc_baseline": m["test_metrics"]["auprc_baseline"],
                    "test_auroc": m["test_metrics"]["auroc"],
                    "test_mcc": m["test_metrics"]["mcc"],
                    "test_n": m["test_metrics"]["n"],
                    "split_strategy": m["split"]["strategy"],
                    "loaded": ep in self._models,
                }
                for ep, m in sorted(self._meta.items())
            ],
            "load_errors": self._load_errors,
            "training_summary": summary,
            "combination_capability": {
                "available": False,
                "reason": (
                    "No drug-combination model is served. The available training data "
                    "(Tox21, ClinTox, SIDER) contains single-molecule measurements only, "
                    "with no combination-specific labels. Combination assessment in this "
                    "platform is evidence-retrieval based, not model based."
                ),
            },
        }

    # -- prediction -------------------------------------------------------

    #: Fingerprint identity threshold above which a query molecule is treated as
    #: being the training molecule itself.
    MEMORISATION_SIMILARITY = 0.999

    @staticmethod
    def _reliability(
        in_domain: bool,
        similarity: float,
        auprc: float | None,
        baseline: float,
        memorised: bool = False,
    ) -> tuple[str, str]:
        """Map measured model quality onto a coarse, conservative band.

        Deliberately caps at "moderate": none of these models reaches a
        performance level that would justify calling a prediction reliable, and
        the band describes *model* quality only — never evidence quality.
        """
        if memorised:
            return (
                "not_a_prediction",
                "This molecule is identical to a molecule in the model's training "
                "set, so the output is recall of a training label rather than a "
                "prediction. Use the measured assay result directly instead of this "
                "model output. Most marketed drugs fall into this category for the "
                "Tox21 and ClinTox datasets.",
            )
        if not in_domain:
            return (
                "very_low",
                f"Molecule is outside the model's applicability domain "
                f"(nearest training similarity {similarity:.2f}). The model has not "
                f"seen comparable chemistry; this output should not be relied on.",
            )
        if auprc is None:
            return "very_low", "No test AUPRC recorded for this endpoint."
        lift = auprc / baseline if baseline > 0 else 0.0
        if auprc >= 0.45 and lift >= 2.5:
            return (
                "moderate",
                f"In domain; endpoint model achieves test AUPRC {auprc:.2f} against a "
                f"prevalence baseline of {baseline:.3f} ({lift:.1f}x). Screening-grade "
                f"signal only.",
            )
        if auprc >= 0.25:
            return (
                "low",
                f"In domain, but endpoint model test AUPRC is only {auprc:.2f} "
                f"({lift:.1f}x baseline). Treat as a weak hypothesis-generating signal.",
            )
        return (
            "very_low",
            f"Endpoint model test AUPRC {auprc:.2f} ({lift:.1f}x baseline) is too low "
            f"to support interpretation of an individual prediction.",
        )

    @staticmethod
    def _spread(model, x: np.ndarray) -> float | None:
        """Disagreement across ensemble members, where the family exposes them.

        A real measure of model uncertainty for forest-type models. Returns
        ``None`` rather than inventing a number for families without members.
        """
        estimators = getattr(model, "estimators_", None)
        if not estimators or len(estimators) < 5:
            return None
        try:
            per = np.array(
                [float(e.predict_proba(x)[0][1]) for e in estimators[:100]], dtype=float
            )
        except Exception:
            return None
        return round(float(per.std()), 4)

    def predict(self, smiles: str) -> MoleculePredictionSet:
        """Predict every available endpoint for one molecule."""
        self._discover()
        mol = parse_smiles(smiles)  # raises InvalidMoleculeError
        from rdkit import Chem

        canonical = Chem.MolToSmiles(mol)
        x = featurize(canonical).reshape(1, -1)
        fp = binary_fingerprint(mol)

        result = MoleculePredictionSet(canonical_smiles=canonical)

        for endpoint, err in self._load_errors.items():
            result.unavailable_endpoints.append({"endpoint": endpoint, "reason": err})

        for endpoint in sorted(self._meta):
            meta = self._meta[endpoint]
            try:
                model = self._model(endpoint)
            except ModelNotLoadedError as exc:
                result.unavailable_endpoints.append(
                    {"endpoint": endpoint, "reason": str(exc)}
                )
                continue

            p_raw = float(model.predict_proba(x)[0][1])
            cal = meta["calibration"]
            p_cal = float(apply_platt(np.array([p_raw]), cal["a"], cal["b"])[0])
            threshold = float(meta["operating_threshold"]["value"])

            train_fps = self._domain.get(endpoint)
            similarity = (
                float(tanimoto_to_matrix(fp, train_fps).max())
                if train_fps is not None and train_fps.size
                else 0.0
            )
            ad_threshold = float(meta["applicability_domain"]["threshold"])
            in_domain = similarity >= ad_threshold
            memorised = similarity >= self.MEMORISATION_SIMILARITY

            tm = meta["test_metrics"]
            reliability, reason = self._reliability(
                in_domain, similarity, tm["auprc"], tm["auprc_baseline"], memorised
            )
            definition = meta.get("definition", {})

            result.predictions.append(
                EndpointPrediction(
                    endpoint=endpoint,
                    endpoint_label=definition.get("label", endpoint),
                    assay=definition.get("assay", "unspecified"),
                    measures=definition.get("measures", ""),
                    organ_system=definition.get("organ_system", "unspecified"),
                    probability=round(p_cal, 4),
                    probability_uncalibrated=round(p_raw, 4),
                    threshold=round(threshold, 4),
                    flag="active" if p_cal >= threshold else "inactive",
                    nearest_training_similarity=round(similarity, 4),
                    in_applicability_domain=in_domain,
                    present_in_training_data=memorised,
                    prediction_spread=self._spread(model, x),
                    model_family=meta["model_family"],
                    model_version=meta["model_version"],
                    model_test_auprc=tm["auprc"],
                    model_test_auprc_baseline=tm["auprc_baseline"],
                    model_test_auroc=tm["auroc"],
                    model_test_mcc=tm["mcc"],
                    reliability=reliability,
                    reliability_reason=reason,
                )
            )
        return result


__all__ = [
    "EndpointPrediction",
    "InvalidMoleculeError",
    "ModelNotLoadedError",
    "MoleculePredictionSet",
    "ToxicityPredictor",
]
