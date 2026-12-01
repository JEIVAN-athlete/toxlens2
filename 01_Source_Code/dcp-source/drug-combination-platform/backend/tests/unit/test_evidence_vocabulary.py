"""The evidence vocabulary carries the platform's central guarantee.

If a conclusion could be graded more strongly than the evidence under it, every
other safeguard becomes cosmetic. These tests pin that down.
"""
from __future__ import annotations

import pytest

from app.core.evidence import (
    EvidenceGrade,
    EvidenceItem,
    Finding,
    Provenance,
    SourceType,
    strongest,
    weakest,
)


def test_grades_are_ordered_strongest_first():
    assert EvidenceGrade.HUMAN_CLINICAL.rank < EvidenceGrade.IN_VITRO.rank
    assert EvidenceGrade.IN_VITRO.rank < EvidenceGrade.COMPUTATIONAL_PREDICTION.rank
    assert (
        EvidenceGrade.COMPUTATIONAL_PREDICTION.rank
        < EvidenceGrade.MECHANISTIC_HYPOTHESIS.rank
    )
    assert EvidenceGrade.MECHANISTIC_HYPOTHESIS.rank < EvidenceGrade.NO_EVIDENCE.rank


def test_only_measured_grades_count_as_experimental():
    experimental = {g for g in EvidenceGrade if g.is_experimental}
    assert experimental == {
        EvidenceGrade.HUMAN_CLINICAL,
        EvidenceGrade.HUMAN_OBSERVATIONAL,
        EvidenceGrade.ANIMAL_IN_VIVO,
        EvidenceGrade.IN_VITRO,
    }
    assert not EvidenceGrade.COMPUTATIONAL_PREDICTION.is_experimental
    assert not EvidenceGrade.MECHANISTIC_HYPOTHESIS.is_experimental


def test_aggregation_takes_the_weakest_grade():
    """A conclusion can never be stronger than its weakest supporting input."""
    grades = [EvidenceGrade.HUMAN_CLINICAL, EvidenceGrade.MECHANISTIC_HYPOTHESIS]
    assert weakest(grades) == EvidenceGrade.MECHANISTIC_HYPOTHESIS
    assert strongest(grades) == EvidenceGrade.HUMAN_CLINICAL


def test_weakest_of_empty_is_no_evidence():
    assert weakest([]) == EvidenceGrade.NO_EVIDENCE


def _item(grade: EvidenceGrade = EvidenceGrade.IN_VITRO) -> EvidenceItem:
    return EvidenceItem(
        id="ev-test",
        statement="A measurable statement.",
        grade=grade,
        provenance=Provenance(source_type=SourceType.CURATED_REFERENCE, source_name="test"),
    )


def test_evidence_statement_must_not_be_empty():
    with pytest.raises(Exception):
        EvidenceItem(
            id="ev-empty",
            statement="   ",
            grade=EvidenceGrade.IN_VITRO,
            provenance=Provenance(source_type=SourceType.CURATED_REFERENCE, source_name="t"),
        )


def test_finding_requires_at_least_one_evidence_id():
    """An unsourced conclusion is a type error, not a style lapse."""
    with pytest.raises(Exception):
        Finding(
            id="f1",
            module="pk",
            headline="Something is true",
            detail="No source behind this.",
            grade=EvidenceGrade.HUMAN_CLINICAL,
            evidence_ids=[],
        )


def test_finding_accepts_a_sourced_conclusion():
    finding = Finding(
        id="f2",
        module="pk",
        headline="Shared clearance route",
        detail="Both ingredients are substrates of the same enzyme.",
        grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
        evidence_ids=["ev-test"],
    )
    assert finding.evidence_ids == ["ev-test"]
    assert not finding.grade.is_experimental
