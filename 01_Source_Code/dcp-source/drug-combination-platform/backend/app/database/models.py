"""Relational schema for analysis persistence.

Defaults to SQLite so the platform runs with no database server; point
``DATABASE_URL`` at PostgreSQL for a deployed instance. The schema is the same
either way, and JSON payloads are stored in a portable JSON column type.

Analyses are persisted because a research assessment that vanishes when the
browser closes is not a research record. Each run stores its inputs, its stage
timings, the full module output, the graph, every evidence item and the source
availability at the time it ran — so a result can be re-read later and its
provenance understood even if the external sources have since changed.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False, index=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_stage: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # -- request ----------------------------------------------------------
    ingredient_a_query: Mapped[str] = mapped_column(String(300), nullable=False)
    ingredient_b_query: Mapped[str] = mapped_column(String(300), nullable=False)
    therapeutic_area: Mapped[str | None] = mapped_column(String(300), nullable=True)
    research_objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    dosage_form: Mapped[str | None] = mapped_column(String(200), nullable=True)
    additional_context: Mapped[str | None] = mapped_column(Text, nullable=True)

    # -- resolved identities ----------------------------------------------
    ingredient_a_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ingredient_b_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ingredient_a: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ingredient_b: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # -- results ----------------------------------------------------------
    modules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    assessment: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    graph: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    retrieval: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_statuses: Mapped[list | None] = mapped_column(JSON, nullable=True)
    stage_log: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # -- reproducibility --------------------------------------------------
    platform_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    featurizer_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_versions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    graph_backend: Mapped[str | None] = mapped_column(String(32), nullable=True)
    vector_backend: Mapped[str | None] = mapped_column(String(32), nullable=True)

    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (Index("ix_analyses_pair", "ingredient_a_name", "ingredient_b_name"),)


class Evidence(Base):
    """One evidence item, stored individually so the Evidence Explorer can query it."""

    __tablename__ = "evidence_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[str] = mapped_column(String(80), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    grade: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    is_experimental: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    about_combination: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    source_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    identifier: Mapped[str | None] = mapped_column(String(200), nullable=True)
    url: Mapped[str | None] = mapped_column(String(600), nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    publication_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    study_type: Mapped[str | None] = mapped_column(String(300), nullable=True)
    experimental_model: Mapped[str | None] = mapped_column(String(300), nullable=True)

    direction: Mapped[str | None] = mapped_column(String(30), nullable=True)
    quantitative_effect: Mapped[str | None] = mapped_column(String(300), nullable=True)
    relevance: Mapped[float | None] = mapped_column(Float, nullable=True)
    dose_context: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    limitations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)

    analysis: Mapped[Analysis] = relationship(back_populates="evidence")

    __table_args__ = (Index("ix_evidence_analysis_grade", "analysis_id", "grade"),)


__all__ = ["Analysis", "Base", "Evidence"]
