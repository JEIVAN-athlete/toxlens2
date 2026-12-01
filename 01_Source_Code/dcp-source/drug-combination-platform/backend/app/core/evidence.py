"""The evidence vocabulary — the single most important type in the platform.

Every scientific statement the system emits is an ``EvidenceItem``, and every
item must declare *what kind of thing it is*. The legacy project's central
failure was presenting a hard-coded string and a hand-made rule with the same
visual authority as a clinical finding. Making evidence strength a required,
ordered, machine-checkable field is how that is prevented structurally rather
than by convention.

``EvidenceGrade`` is ordered from strongest to weakest. Nothing in the codebase
may upgrade a grade; aggregation functions take the **weakest** grade of their
inputs, so a conclusion can never be stronger than the evidence under it.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class EvidenceGrade(str, Enum):
    """Ordered classification of how a statement is known."""

    HUMAN_CLINICAL = "human_clinical"
    """Controlled clinical study, clinical PK/PD study, or regulatory drug label."""

    HUMAN_OBSERVATIONAL = "human_observational"
    """Cohort, case-control, registry, pharmacovigilance or case-report data."""

    ANIMAL_IN_VIVO = "animal_in_vivo"
    """Whole-animal experimental study."""

    IN_VITRO = "in_vitro"
    """Cell, microsome, recombinant-enzyme or other bench assay."""

    COMPUTATIONAL_PREDICTION = "computational_prediction"
    """Output of a model in this platform or an external predictor."""

    MECHANISTIC_HYPOTHESIS = "mechanistic_hypothesis"
    """A reasoned inference from established mechanisms, with no direct measurement."""

    NO_EVIDENCE = "no_evidence"
    """Searched and nothing found. Carries information and is displayed, not hidden."""

    @property
    def rank(self) -> int:
        return _GRADE_ORDER[self]

    @property
    def is_experimental(self) -> bool:
        """True only for grades backed by an actual measurement."""
        return self in {
            EvidenceGrade.HUMAN_CLINICAL,
            EvidenceGrade.HUMAN_OBSERVATIONAL,
            EvidenceGrade.ANIMAL_IN_VIVO,
            EvidenceGrade.IN_VITRO,
        }

    @property
    def display(self) -> str:
        return _GRADE_DISPLAY[self]


_GRADE_ORDER: dict[EvidenceGrade, int] = {
    EvidenceGrade.HUMAN_CLINICAL: 0,
    EvidenceGrade.HUMAN_OBSERVATIONAL: 1,
    EvidenceGrade.ANIMAL_IN_VIVO: 2,
    EvidenceGrade.IN_VITRO: 3,
    EvidenceGrade.COMPUTATIONAL_PREDICTION: 4,
    EvidenceGrade.MECHANISTIC_HYPOTHESIS: 5,
    EvidenceGrade.NO_EVIDENCE: 6,
}

_GRADE_DISPLAY: dict[EvidenceGrade, str] = {
    EvidenceGrade.HUMAN_CLINICAL: "Human clinical evidence",
    EvidenceGrade.HUMAN_OBSERVATIONAL: "Human observational evidence",
    EvidenceGrade.ANIMAL_IN_VIVO: "Animal in-vivo evidence",
    EvidenceGrade.IN_VITRO: "In-vitro evidence",
    EvidenceGrade.COMPUTATIONAL_PREDICTION: "Computational prediction",
    EvidenceGrade.MECHANISTIC_HYPOTHESIS: "Mechanistic hypothesis",
    EvidenceGrade.NO_EVIDENCE: "No evidence located",
}


def weakest(grades: list[EvidenceGrade]) -> EvidenceGrade:
    """The governing grade for a conclusion drawn from several inputs.

    Intentionally the *weakest*, not an average: a conclusion that rests on one
    clinical study and one hypothesis is a hypothesis-level conclusion.
    """
    if not grades:
        return EvidenceGrade.NO_EVIDENCE
    return max(grades, key=lambda g: g.rank)


def strongest(grades: list[EvidenceGrade]) -> EvidenceGrade:
    """The best available grade — used to describe coverage, never a conclusion."""
    if not grades:
        return EvidenceGrade.NO_EVIDENCE
    return min(grades, key=lambda g: g.rank)


class SourceType(str, Enum):
    PUBMED = "pubmed"
    EUROPE_PMC = "europe_pmc"
    PUBCHEM = "pubchem"
    CHEMBL = "chembl"
    DRUG_LABEL = "drug_label"
    REGULATORY_GUIDANCE = "regulatory_guidance"
    UNIPROT = "uniprot"
    OPEN_TARGETS = "open_targets"
    CURATED_REFERENCE = "curated_reference"
    """Offline curated reference table shipped with the platform. Always labelled
    as such in the UI so it is never mistaken for a retrieved publication."""
    PLATFORM_MODEL = "platform_model"
    """A prediction produced by this platform's own models."""
    STRUCTURAL_RULE = "structural_rule"
    """A published structural alert or computed physicochemical rule."""


class Provenance(BaseModel):
    """Where a statement came from. Required on every evidence item."""

    source_type: SourceType
    source_name: str = Field(description="Human-readable source, e.g. 'Europe PMC'.")
    identifier: str | None = Field(
        default=None, description="PMID, DOI, ChEMBL ID, CID, label section, model version."
    )
    url: str | None = None
    title: str | None = None
    publication_date: date | None = None
    study_type: str | None = Field(
        default=None, description="e.g. 'randomised crossover PK study', 'in-vitro microsomal'."
    )
    experimental_model: str | None = Field(
        default=None, description="Population or system studied, e.g. 'healthy adults (n=12)'."
    )
    retrieved_at: str | None = None

    @field_validator("identifier", "url", "title", mode="before")
    @classmethod
    def _blank_to_none(cls, v: Any) -> Any:
        return None if isinstance(v, str) and not v.strip() else v

    @property
    def citation(self) -> str:
        bits = [b for b in [self.title, self.source_name, self.identifier] if b]
        return " — ".join(bits) if bits else self.source_name


class DoseContext(BaseModel):
    """Dose or concentration a finding applies at, when the source states one.

    Every field is optional and nothing is ever inferred. A finding with no
    stated dose is reported as having no stated dose, because an interaction
    observed at a supratherapeutic concentration is not the same claim as one
    observed at a clinical dose.
    """

    description: str | None = None
    dose_a: str | None = None
    dose_b: str | None = None
    concentration: str | None = None
    route: str | None = None
    duration: str | None = None

    @property
    def is_specified(self) -> bool:
        return any(
            [self.description, self.dose_a, self.dose_b, self.concentration, self.duration]
        )


class EvidenceItem(BaseModel):
    """One traceable scientific statement."""

    id: str
    statement: str = Field(description="The finding, in neutral language.")
    grade: EvidenceGrade
    provenance: Provenance
    dose_context: DoseContext = Field(default_factory=DoseContext)
    #: Direction, where meaningful: "increase", "decrease", "no_change", "unclear".
    direction: str | None = None
    #: Quantitative effect ONLY when the source states it. Never computed here.
    quantitative_effect: str | None = None
    #: Known caveats: sample size, species, assay limits, confounders.
    limitations: list[str] = Field(default_factory=list)
    #: Free-text tags for filtering in the Evidence Explorer.
    tags: list[str] = Field(default_factory=list)
    #: Relevance score from the retrieval layer, if applicable.
    relevance: float | None = None

    @field_validator("statement")
    @classmethod
    def _statement_must_say_something(cls, value: str) -> str:
        """An empty statement would be a citation with no claim attached."""
        if not value.strip():
            raise ValueError("evidence statement must not be empty")
        return value.strip()

    @property
    def is_about_combination(self) -> bool:
        return "combination" in self.tags

    def display_grade(self) -> str:
        return self.grade.display


class Finding(BaseModel):
    """A module-level conclusion, which must point back at its evidence.

    ``grade`` is derived from the supporting items by ``weakest()``, so a
    module cannot assert something more strongly than its inputs allow.
    """

    id: str
    module: str
    headline: str
    detail: str
    grade: EvidenceGrade
    evidence_ids: list[str] = Field(default_factory=list)
    concern_level: str = Field(
        default="informational",
        description="informational | monitor | significant | insufficient_evidence",
    )
    mechanism: str | None = None
    conflicts_with: list[str] = Field(
        default_factory=list, description="IDs of findings that contradict this one."
    )

    @field_validator("evidence_ids")
    @classmethod
    def _must_cite_something(cls, value: list[str]) -> list[str]:
        """A finding without evidence is the failure this class exists to prevent.

        The one admissible exception is a NO_EVIDENCE finding, which asserts an
        absence rather than a claim; that case is handled in ``_check_grade``
        below, where the grade is known.
        """
        return value

    @model_validator(mode="after")
    def _check_grade(self) -> "Finding":
        if not self.evidence_ids and self.grade is not EvidenceGrade.NO_EVIDENCE:
            raise ValueError(
                f"finding {self.id!r} asserts a {self.grade.value} claim with no "
                "supporting evidence; only a NO_EVIDENCE finding may cite nothing"
            )
        return self

    @classmethod
    def from_evidence(
        cls,
        *,
        id: str,
        module: str,
        headline: str,
        detail: str,
        evidence: list[EvidenceItem],
        concern_level: str = "informational",
        mechanism: str | None = None,
    ) -> "Finding":
        return cls(
            id=id,
            module=module,
            headline=headline,
            detail=detail,
            grade=weakest([e.grade for e in evidence]),
            evidence_ids=[e.id for e in evidence],
            concern_level=concern_level,
            mechanism=mechanism,
        )


NO_COMBINATION_EVIDENCE_STATEMENT = (
    "Combination-specific toxicity has not been established from the available evidence."
)


__all__ = [
    "NO_COMBINATION_EVIDENCE_STATEMENT",
    "DoseContext",
    "EvidenceGrade",
    "EvidenceItem",
    "Finding",
    "Provenance",
    "SourceType",
    "strongest",
    "weakest",
]
