"""Dataset integrity.

These tests guard the data-handling rules that the legacy pipeline broke: no
merged target, no missing label recoded as negative, and no duplicate structure
counted twice.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from app.core.config import get_settings

SETTINGS = get_settings()
PROCESSED = Path(SETTINGS.dataset_processed_dir)
MANIFEST = Path(SETTINGS.dataset_manifest_dir) / "dataset_manifest.json"

pytestmark = pytest.mark.skipif(
    not (PROCESSED / "endpoints.parquet").exists(),
    reason="processed datasets not built; run scripts/prepare_datasets.py",
)


@pytest.fixture(scope="module")
def endpoints() -> pd.DataFrame:
    return pd.read_parquet(PROCESSED / "endpoints.parquet")


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def test_endpoints_are_kept_as_separate_columns(endpoints):
    """Twelve Tox21 assays plus ClinTox must stay separate label columns."""
    label_columns = [c for c in endpoints.columns if c.startswith(("NR-", "SR-")) or c == "CT_TOX"]
    assert len(label_columns) >= 13
    # And there must be no merged target of the kind the legacy pipeline built.
    for forbidden in ("label", "toxic", "is_toxic", "any_toxic", "combined"):
        assert forbidden not in endpoints.columns


def test_missing_labels_are_preserved_as_missing(endpoints):
    """A blank Tox21 cell means 'not tested' and must never become a 0."""
    label_columns = [c for c in endpoints.columns if c.startswith(("NR-", "SR-"))]
    total_missing = sum(int(endpoints[c].isna().sum()) for c in label_columns)
    assert total_missing > 0, (
        "Tox21 is sparsely measured; zero missing values would mean blanks were "
        "silently coerced into negatives"
    )


def test_labels_are_binary_where_present(endpoints):
    label_columns = [c for c in endpoints.columns if c.startswith(("NR-", "SR-")) or c == "CT_TOX"]
    for column in label_columns:
        present = endpoints[column].dropna().unique()
        assert set(present) <= {0, 1, 0.0, 1.0}, column


def test_structures_are_deduplicated(endpoints):
    key = "inchikey" if "inchikey" in endpoints.columns else "canonical_smiles"
    assert endpoints[key].is_unique, "the same structure must not appear twice"


def test_every_row_has_a_parseable_structure(endpoints):
    from app.ml.preprocessing.featurizer import parse_smiles

    sample = endpoints["canonical_smiles"].dropna().sample(
        min(50, len(endpoints)), random_state=0
    )
    for smiles in sample:
        assert parse_smiles(smiles) is not None


def test_manifest_records_provenance_and_licence(manifest):
    text = json.dumps(manifest).lower()
    for dataset in ("tox21", "clintox", "sider"):
        assert dataset in text
    assert "licen" in text, "dataset licences must be recorded"


def test_manifest_explains_what_was_excluded_and_why(manifest):
    text = json.dumps(manifest).lower()
    # The defective legacy merge and the absence of combination data are both
    # recorded rather than left implicit.
    assert "combin" in text


def test_sider_is_not_used_as_a_training_target(endpoints):
    """SIDER is adverse-effect evidence; its classes must not be label columns."""
    soc_like = [c for c in endpoints.columns if "disorder" in c.lower()]
    assert not soc_like


def test_adverse_effect_table_is_separate_from_endpoints():
    adverse = PROCESSED / "adverse_effects.parquet"
    if not adverse.exists():
        pytest.skip("adverse-effect table not built")
    frame = pd.read_parquet(adverse)
    assert len(frame) > 0
    assert any("disorder" in c.lower() or "soc" in c.lower() for c in frame.columns)
