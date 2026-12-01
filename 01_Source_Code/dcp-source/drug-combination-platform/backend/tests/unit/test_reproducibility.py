"""Reproducibility of inference and of the derived datasets.

A prediction that changes between two identical calls cannot be cited in a
report, so determinism is treated as a correctness property.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import get_settings

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"


def test_repeated_prediction_is_identical(predictor):
    if not predictor.available_endpoints:
        pytest.skip("no model artifacts available")
    first = predictor.predict(ASPIRIN)
    second = predictor.predict(ASPIRIN)
    a = {p.endpoint: p.probability for p in first.predictions}
    b = {p.endpoint: p.probability for p in second.predictions}
    assert a == b


def test_equivalent_smiles_give_the_same_prediction(predictor):
    """Canonicalisation must happen before featurisation, not after."""
    if not predictor.available_endpoints:
        pytest.skip("no model artifacts available")
    one = predictor.predict("OC(=O)c1ccccc1OC(C)=O")
    two = predictor.predict(ASPIRIN)
    a = {p.endpoint: p.probability for p in one.predictions}
    b = {p.endpoint: p.probability for p in two.predictions}
    assert a == b


def test_each_artifact_records_the_featuriser_it_was_trained_with(predictor):
    """A model must refuse to be used with a featuriser it was not trained on."""
    settings = get_settings()
    metadata_dir = Path(settings.model_artifacts_dir) / "metadata"
    if not metadata_dir.exists():
        pytest.skip("no model metadata available")
    files = list(metadata_dir.glob("*.json"))
    assert files
    for path in files:
        meta = json.loads(path.read_text())
        assert meta.get("featurizer_version"), path.name
        assert meta.get("split_strategy") or meta.get("split"), path.name


def test_training_summary_declares_the_protocol():
    settings = get_settings()
    summary_path = Path(settings.model_artifacts_dir) / "evaluation" / "summary.json"
    if not summary_path.exists():
        pytest.skip("no training summary available")
    summary = json.loads(summary_path.read_text())
    protocol = summary["protocol"]
    # The three claims that make the reported test metrics meaningful.
    assert "scaffold" in protocol["split"].lower()
    assert "validation" in protocol["model_selection"].lower()
    assert "once" in protocol["test_set_usage"].lower()


def test_reported_metrics_are_present_for_every_trained_endpoint():
    settings = get_settings()
    summary_path = Path(settings.model_artifacts_dir) / "evaluation" / "summary.json"
    if not summary_path.exists():
        pytest.skip("no training summary available")
    summary = json.loads(summary_path.read_text())
    for entry in summary["trained_endpoints"]:
        assert entry["test_auprc"] is not None
        assert entry["test_auprc_baseline"] is not None
        assert entry["test_n"] > 0
        # A model that scores at or below the base rate has no demonstrated skill;
        # it must still be reported rather than quietly dropped.
        assert entry["test_auprc_lift"] is not None


def test_no_endpoint_claims_combination_capability():
    settings = get_settings()
    metadata_dir = Path(settings.model_artifacts_dir) / "metadata"
    if not metadata_dir.exists():
        pytest.skip("no model metadata available")
    for path in metadata_dir.glob("*.json"):
        meta = json.loads(path.read_text())
        text = json.dumps(meta).lower()
        assert "drugcomb" not in text
        assert "combination_label" not in text
