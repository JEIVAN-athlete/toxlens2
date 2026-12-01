"""Shared contract for every analysis module.

Each module is a pure function of its inputs: two resolved ingredients plus
whatever evidence the retrieval layer has gathered. It returns a
``ModuleResult`` carrying findings, the evidence those findings rest on, and an
explicit statement of what it could *not* determine.

``evidence_gaps`` is a required part of the contract rather than an
afterthought. A module that finds nothing must say what it looked for and did
not find, because in a research setting the absence of evidence is itself a
result the user needs.
"""

from __future__ import annotations

import hashlib
from typing import Iterable

from pydantic import BaseModel, Field

from app.core.evidence import (
    DoseContext,
    EvidenceGrade,
    EvidenceItem,
    Finding,
    Provenance,
    SourceType,
    strongest,
)


class ModuleResult(BaseModel):
    """Output of one analysis module."""

    module: str
    display_name: str
    findings: list[Finding] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    #: Things the module searched for and could not establish.
    evidence_gaps: list[str] = Field(default_factory=list)
    #: Experiments or data that would resolve the gaps.
    recommended_investigations: list[str] = Field(default_factory=list)
    #: Structured payload for this module's dedicated UI view.
    detail: dict = Field(default_factory=dict)
    #: True when the module produced no positive finding of any kind.
    inconclusive: bool = False

    @property
    def best_available_grade(self) -> EvidenceGrade:
        return strongest([e.grade for e in self.evidence])

    @property
    def concern_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.findings:
            counts[f.concern_level] = counts.get(f.concern_level, 0) + 1
        return counts

    def highest_concern(self) -> str:
        order = ["significant", "monitor", "insufficient_evidence", "informational"]
        present = {f.concern_level for f in self.findings}
        for level in order:
            if level in present:
                return level
        return "informational"


def stable_id(prefix: str, *parts: str) -> str:
    """Deterministic identifier, so the same analysis yields the same IDs."""
    digest = hashlib.sha1("||".join(parts).encode()).hexdigest()[:10]
    return f"{prefix}-{digest}"


def curated_evidence(
    *,
    statement: str,
    grade: EvidenceGrade,
    identifier: str | None = None,
    source_detail: str | None = None,
    direction: str | None = None,
    limitations: Iterable[str] = (),
    tags: Iterable[str] = (),
    dose_context: DoseContext | None = None,
) -> EvidenceItem:
    """Build an evidence item from the shipped offline reference table.

    Always labelled ``CURATED_REFERENCE`` so the frontend can render it under
    an explicit "offline curated reference data" heading, and never confuse it
    with a retrieved publication.
    """
    base_limitations = [
        "Derived from the platform's offline curated reference table of approved-label "
        "and regulatory-guidance statements. It is not a retrieved publication and "
        "carries no study-level identifier.",
        *limitations,
    ]
    return EvidenceItem(
        id=stable_id("cur", statement),
        statement=statement,
        grade=grade,
        provenance=Provenance(
            source_type=SourceType.CURATED_REFERENCE,
            source_name="Curated reference data (offline)",
            identifier=identifier,
            title=source_detail,
            study_type="Approved product labelling / regulatory guidance statement",
        ),
        dose_context=dose_context or DoseContext(),
        direction=direction,
        limitations=base_limitations,
        tags=list(tags),
    )


def model_evidence(
    *,
    statement: str,
    model_version: str,
    limitations: Iterable[str] = (),
    tags: Iterable[str] = (),
) -> EvidenceItem:
    """Evidence item for one of this platform's own model predictions."""
    return EvidenceItem(
        id=stable_id("mdl", statement, model_version),
        statement=statement,
        grade=EvidenceGrade.COMPUTATIONAL_PREDICTION,
        provenance=Provenance(
            source_type=SourceType.PLATFORM_MODEL,
            source_name="Platform single-molecule model",
            identifier=model_version,
            study_type="Computational prediction (scaffold-split validated)",
        ),
        limitations=[
            "A computational prediction from a single-molecule model, not an experimental "
            "measurement. It describes one assay endpoint for one ingredient and says "
            "nothing about the behaviour of the combination.",
            *limitations,
        ],
        tags=["model_prediction", *tags],
    )


def structural_evidence(
    *, statement: str, rule_name: str, limitations: Iterable[str] = (), tags: Iterable[str] = ()
) -> EvidenceItem:
    """Evidence item for a structural alert or computed physicochemical rule."""
    return EvidenceItem(
        id=stable_id("str", statement, rule_name),
        statement=statement,
        grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
        provenance=Provenance(
            source_type=SourceType.STRUCTURAL_RULE,
            source_name="Structural alert / physicochemical rule",
            identifier=rule_name,
            study_type="Rule-based structural assessment",
        ),
        limitations=[
            "A structural alert flags a substructure associated with a liability across "
            "chemical series. It is not a prediction about this molecule and has a high "
            "false-positive rate; many approved drugs contain alerting substructures.",
            *limitations,
        ],
        tags=["structural_alert", *tags],
    )


__all__ = [
    "ModuleResult",
    "curated_evidence",
    "model_evidence",
    "stable_id",
    "structural_evidence",
]
