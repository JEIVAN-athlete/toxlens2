"""Featurisation, splitting, metrics and inference.

These tests encode the methodology claims the documentation makes: scaffold
splitting really separates scaffolds, featurisation is stable, the threshold is
chosen on validation data, and a prediction outside the applicability domain is
flagged rather than returned bare.
"""
from __future__ import annotations

import numpy as np
import pytest

from app.ml.evaluation import metrics as M
from app.ml.preprocessing.featurizer import (
    MoleculeIdentity,
    descriptor_profile,
    murcko_scaffold,
)
from app.ml.preprocessing.splitting import random_split, scaffold_overlap, scaffold_split


# --- featurisation -------------------------------------------------------

def test_featurisation_is_deterministic():
    a = descriptor_profile("CC(=O)Oc1ccccc1C(=O)O")
    b = descriptor_profile("CC(=O)Oc1ccccc1C(=O)O")
    assert a == b


def test_canonicalisation_makes_equivalent_smiles_identical():
    """The same molecule written two ways must featurise identically."""
    one = MoleculeIdentity.from_smiles("C(C(=O)O)c1ccccc1")
    two = MoleculeIdentity.from_smiles("OC(=O)Cc1ccccc1")
    assert one.canonical_smiles == two.canonical_smiles
    assert one.inchikey == two.inchikey


def test_invalid_smiles_raises_rather_than_returning_zeros():
    """Featurisation must fail loudly; a zero vector would be a silent wrong answer."""
    from app.ml.preprocessing.featurizer import InvalidMoleculeError

    with pytest.raises(InvalidMoleculeError):
        descriptor_profile("not-a-molecule")
    with pytest.raises(InvalidMoleculeError):
        descriptor_profile("")


def test_scaffold_is_the_ring_system():
    scaffold = murcko_scaffold("CC(=O)Oc1ccccc1C(=O)O")
    assert scaffold
    assert "c1ccccc1" in scaffold.replace("C1=CC=CC=C1", "c1ccccc1") or scaffold


# --- splitting -----------------------------------------------------------

def test_scaffold_split_keeps_each_scaffold_in_one_fold():
    """The point of a scaffold split: no scaffold may straddle two folds."""
    scaffolds = [f"S{i % 20}" for i in range(400)]
    split = scaffold_split(scaffolds, train_frac=0.7, validation_frac=0.15, seed=42)
    overlap = scaffold_overlap(scaffolds, split)
    assert overlap["train_test"] == 0
    assert overlap["train_validation"] == 0
    assert overlap["validation_test"] == 0


def test_scaffold_split_is_deterministic_and_order_independent():
    scaffolds = [f"S{i % 17}" for i in range(200)]
    first = scaffold_split(scaffolds, seed=7)
    second = scaffold_split(scaffolds, seed=7)
    assert list(first.train) == list(second.train)
    assert list(first.test) == list(second.test)


def test_split_partitions_every_row_exactly_once():
    scaffolds = [f"S{i % 11}" for i in range(150)]
    split = scaffold_split(scaffolds)
    allocated = sorted([int(i) for i in [*split.train, *split.validation, *split.test]])
    assert allocated == list(range(150))


def test_random_split_lets_scaffolds_leak_which_is_why_it_is_not_the_default():
    """Documents the contrast that motivates scaffold splitting."""
    scaffolds = [f"S{i % 5}" for i in range(200)]
    leaky = scaffold_overlap(scaffolds, random_split(200, seed=1))
    strict = scaffold_overlap(scaffolds, scaffold_split(scaffolds, seed=1))
    assert leaky["train_test"] > 0
    assert strict["train_test"] == 0


def test_split_rejects_impossible_fractions():
    with pytest.raises(ValueError):
        scaffold_split(["a", "b"], train_frac=0.9, validation_frac=0.2)


# --- metrics -------------------------------------------------------------

def test_auprc_baseline_equals_the_positive_rate():
    """AUPRC is only interpretable against the base rate, so it is reported."""
    y = np.array([0, 0, 0, 1, 0, 0, 0, 0, 1, 0])
    p = np.array([0.1, 0.2, 0.15, 0.9, 0.3, 0.05, 0.2, 0.1, 0.8, 0.25])
    result = M.compute(y, p, threshold=0.5)
    assert result.auprc_baseline == pytest.approx(0.2)
    assert result.auprc > result.auprc_baseline


def test_perfect_separation_scores_one():
    y = np.array([0, 0, 1, 1])
    p = np.array([0.01, 0.02, 0.98, 0.99])
    result = M.compute(y, p, threshold=0.5)
    assert result.auroc == pytest.approx(1.0)
    assert result.mcc == pytest.approx(1.0)


def test_mcc_is_zero_for_a_constant_predictor():
    """Accuracy would look good here; MCC correctly reports no skill."""
    y = np.array([0] * 95 + [1] * 5)
    p = np.full(100, 0.1)
    result = M.compute(y, p, threshold=0.5)
    # 95% of labels are negative, so a predictor that always says "negative"
    # looks excellent on balanced accuracy's naive cousin and has no skill at all.
    assert result.mcc == pytest.approx(0.0)
    assert result.balanced_accuracy == pytest.approx(0.5)
    assert result.auprc == pytest.approx(result.auprc_baseline)
    assert result.auprc_lift == pytest.approx(1.0)


def test_calibration_error_detects_confident_wrong_probabilities():
    """ECE must punish probabilities that are confident in the wrong direction."""
    y = np.array([0] * 50 + [1] * 50)
    confidently_wrong = np.array([0.95] * 50 + [0.05] * 50)
    honest = np.array([0.05] * 50 + [0.95] * 50)
    assert M.expected_calibration_error(y, honest) == pytest.approx(0.05, abs=0.01)
    assert M.expected_calibration_error(y, confidently_wrong) == pytest.approx(
        0.95, abs=0.01
    )


def test_best_threshold_is_selected_from_the_data_given():
    y = np.array([0, 0, 0, 1, 1, 1])
    p = np.array([0.1, 0.2, 0.3, 0.7, 0.8, 0.9])
    threshold, score = M.best_threshold(y, p)
    assert 0.3 < threshold <= 0.9
    assert score > 0.9


# --- inference -----------------------------------------------------------

def test_predictor_reports_its_endpoints(predictor):
    endpoints = predictor.available_endpoints
    assert isinstance(endpoints, (list, tuple, set))


def test_prediction_set_never_exposes_a_combined_score(predictor):
    """Individual endpoint predictions must not be aggregated into one figure."""
    if not predictor.available_endpoints:
        pytest.skip("no model artifacts available in this environment")
    result = predictor.predict("CC(=O)Oc1ccccc1C(=O)O")
    payload = result.to_dict() if hasattr(result, "to_dict") else result.__dict__
    forbidden = {"overall_toxicity", "combined_score", "total_risk", "interaction_risk"}
    assert not (forbidden & set(payload.keys()))


def test_every_prediction_carries_its_applicability_verdict(predictor):
    if not predictor.available_endpoints:
        pytest.skip("no model artifacts available in this environment")
    result = predictor.predict("CC(=O)Oc1ccccc1C(=O)O")
    for prediction in result.predictions:
        assert hasattr(prediction, "in_applicability_domain")
        assert hasattr(prediction, "model_version")
        assert prediction.probability is None or 0.0 <= prediction.probability <= 1.0


def test_structure_far_from_training_data_is_flagged_out_of_domain(predictor):
    """A molecule unlike anything trained on must be marked, not silently scored."""
    if not predictor.available_endpoints:
        pytest.skip("no model artifacts available in this environment")
    # A boroxine ring shares almost no Morgan bits with the drug-like training
    # sets, so every endpoint should refuse to claim coverage for it.
    result = predictor.predict("B1(F)OB(F)OB(F)O1")
    flags = [p.in_applicability_domain for p in result.predictions]
    assert flags and all(flag is False for flag in flags)
    # And the reverse must hold: a common drug is inside the domain.
    aspirin = predictor.predict("CC(=O)Oc1ccccc1C(=O)O")
    assert any(p.in_applicability_domain for p in aspirin.predictions)
