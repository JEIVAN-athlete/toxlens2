"""Typed application errors and a single structured error envelope.

Source degradation is modelled as *data*, not as an exception: when PubChem is
unreachable, the analysis continues with a recorded ``SourceStatus`` of
``unavailable`` and the frontend shows which sources were live. The alternative
— substituting plausible-looking values — is the behaviour this platform
exists to avoid.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ErrorCode(str, Enum):
    VALIDATION_ERROR = "validation_error"
    INVALID_SMILES = "invalid_smiles"
    DRUG_NOT_RESOLVED = "drug_not_resolved"
    DUPLICATE_INGREDIENTS = "duplicate_ingredients"
    ANALYSIS_NOT_FOUND = "analysis_not_found"
    ANALYSIS_FAILED = "analysis_failed"
    MODEL_UNAVAILABLE = "model_unavailable"
    EXTERNAL_SOURCE_UNAVAILABLE = "external_source_unavailable"
    GRAPH_UNAVAILABLE = "graph_unavailable"
    INTERNAL_ERROR = "internal_error"


class PlatformError(Exception):
    """Base class for errors that map onto a structured HTTP response."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    status_code: int = 500

    def __init__(self, message: str, *, detail: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}


class InvalidSmilesError(PlatformError):
    code = ErrorCode.INVALID_SMILES
    status_code = 422


class DrugNotResolvedError(PlatformError):
    code = ErrorCode.DRUG_NOT_RESOLVED
    status_code = 404


class DuplicateIngredientsError(PlatformError):
    code = ErrorCode.DUPLICATE_INGREDIENTS
    status_code = 422


class AnalysisNotFoundError(PlatformError):
    code = ErrorCode.ANALYSIS_NOT_FOUND
    status_code = 404


class AnalysisFailedError(PlatformError):
    code = ErrorCode.ANALYSIS_FAILED
    status_code = 500


class ModelUnavailableError(PlatformError):
    code = ErrorCode.MODEL_UNAVAILABLE
    status_code = 503


class ExternalSourceError(PlatformError):
    """Raised only when a caller explicitly demands a live source.

    The analysis workflow does not raise this; it records degradation instead.
    """

    code = ErrorCode.EXTERNAL_SOURCE_UNAVAILABLE
    status_code = 502


class ErrorResponse(BaseModel):
    code: ErrorCode
    message: str
    detail: dict = Field(default_factory=dict)
    request_id: str | None = None


class SourceStatus(BaseModel):
    """Per-source availability, carried through the whole analysis and shown in the UI."""

    source: str
    status: str = Field(description="live | unavailable | disabled | offline_fallback")
    detail: str | None = None
    records_returned: int = 0
    latency_ms: int | None = None

    @property
    def is_live(self) -> bool:
        return self.status == "live"


__all__ = [
    "AnalysisFailedError",
    "AnalysisNotFoundError",
    "DrugNotResolvedError",
    "DuplicateIngredientsError",
    "ErrorCode",
    "ErrorResponse",
    "ExternalSourceError",
    "InvalidSmilesError",
    "ModelUnavailableError",
    "PlatformError",
    "SourceStatus",
]
