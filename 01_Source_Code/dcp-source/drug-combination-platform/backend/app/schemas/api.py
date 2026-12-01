"""Request and response schemas. Validation happens here, not in route bodies."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class DrugResolveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300, description="Ingredient name or SMILES.")

    @field_validator("query")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Query cannot be blank.")
        return v.strip()


class SuggestionItem(BaseModel):
    key: str
    name: str
    matched_on: str
    therapeutic_class: str
    source: str


class AnalysisCreateRequest(BaseModel):
    ingredient_a: str = Field(min_length=1, max_length=300)
    ingredient_b: str = Field(min_length=1, max_length=300)
    therapeutic_area: str | None = Field(default=None, max_length=300)
    research_objective: str | None = Field(default=None, max_length=4000)
    dosage_form: str | None = Field(default=None, max_length=200)
    additional_context: str | None = Field(default=None, max_length=8000)

    @field_validator("ingredient_a", "ingredient_b")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Ingredient cannot be blank.")
        return v.strip()

    @model_validator(mode="after")
    def _distinct(self) -> "AnalysisCreateRequest":
        if self.ingredient_a.strip().lower() == self.ingredient_b.strip().lower():
            raise ValueError(
                "The two ingredients are identical. A combination assessment requires two "
                "distinct active pharmaceutical ingredients."
            )
        return self


class StageStatus(BaseModel):
    key: str
    label: str
    weight: int
    status: str = "pending"
    duration_ms: int | None = None
    error: str | None = None


class AnalysisStatusResponse(BaseModel):
    analysis_id: str
    status: str
    progress_percent: int
    current_stage: str | None
    stages: list[StageStatus]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    ingredient_a_name: str | None
    ingredient_b_name: str | None
    error_code: str | None = None
    error_message: str | None = None


class AnalysisSummary(BaseModel):
    analysis_id: str
    status: str
    created_at: datetime
    completed_at: datetime | None
    ingredient_a_name: str | None
    ingredient_b_name: str | None
    summary_category: str | None = None
    summary_label: str | None = None
    n_findings: int = 0
    n_evidence: int = 0
    highest_concern: str | None = None


class AnalysisDetailResponse(BaseModel):
    analysis_id: str
    status: str
    created_at: datetime
    completed_at: datetime | None
    request: dict[str, Any]
    ingredient_a: dict[str, Any] | None
    ingredient_b: dict[str, Any] | None
    modules: dict[str, Any] | None
    assessment: dict[str, Any] | None
    retrieval: dict[str, Any] | None
    source_statuses: list[dict[str, Any]] | None
    stage_log: list[dict[str, Any]] | None
    provenance: dict[str, Any]
    error_code: str | None = None
    error_message: str | None = None


class EvidenceResponse(BaseModel):
    analysis_id: str
    total: int
    returned: int
    filters_applied: dict[str, Any]
    available_filters: dict[str, list[str]]
    items: list[dict[str, Any]]


class GraphResponse(BaseModel):
    analysis_id: str
    backend: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    statistics: dict[str, Any]
    legend: dict[str, Any]
    filters_applied: dict[str, Any]


class DashboardResponse(BaseModel):
    platform: dict[str, Any]
    counts: dict[str, int]
    recent_analyses: list[AnalysisSummary]
    recent_pairs: list[dict[str, Any]]
    models: dict[str, Any]
    evidence_database: dict[str, Any]
    system_health: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    checks: dict[str, Any]


__all__ = [
    "AnalysisCreateRequest",
    "AnalysisDetailResponse",
    "AnalysisStatusResponse",
    "AnalysisSummary",
    "DashboardResponse",
    "DrugResolveRequest",
    "EvidenceResponse",
    "GraphResponse",
    "HealthResponse",
    "StageStatus",
    "SuggestionItem",
]
