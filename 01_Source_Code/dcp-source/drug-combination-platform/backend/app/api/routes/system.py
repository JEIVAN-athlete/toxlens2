"""Health, model status, dashboard and reference metadata."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.core.config import get_settings
from app.data import reference_data as ref
from app.database.models import Analysis, Evidence
from app.database.session import session_scope
from app.ml.datasets.build import ENDPOINT_DEFINITIONS, MODELLED_ENDPOINTS
from app.schemas.api import AnalysisSummary, DashboardResponse, HealthResponse
from app.services.evidence_retrieval.embeddings import build_embedder
from app.workflows.assessment import DIMENSIONS, SUMMARY_CATEGORIES
from app.workflows.combination_workflow import STAGES

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    checks: dict[str, Any] = {}

    try:
        async with session_scope() as session:
            await session.execute(select(func.count()).select_from(Analysis))
        checks["database"] = {"status": "ok", "backend": settings.relational_backend}
    except Exception as exc:
        checks["database"] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}

    checks["graph_store"] = {"status": "ok", "backend": settings.graph_backend}
    checks["vector_store"] = {"status": "ok", "backend": settings.vector_backend}
    checks["external_sources"] = {
        "status": "enabled" if settings.enable_external_sources else "disabled",
        "note": (
            "Availability is determined per request and reported per analysis. A source "
            "that cannot be reached is recorded as unavailable; no value is substituted."
        ),
    }
    overall = "ok" if checks["database"]["status"] == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        version=settings.app_version,
        environment=settings.environment,
        checks=checks,
    )


@router.get("/models/status")
async def models_status(request: Request) -> dict[str, Any]:
    """Honest model inventory, including what the platform cannot do."""
    predictor = request.app.state.predictor
    if predictor is None:
        return {
            "available": False,
            "reason": "No model artifacts were found. Run the training pipeline.",
            "n_endpoints_available": 0,
            "endpoints": [],
        }
    status = predictor.status()
    status["available"] = status["n_endpoints_available"] > 0
    status["endpoint_definitions"] = ENDPOINT_DEFINITIONS
    status["modelled_endpoints"] = list(MODELLED_ENDPOINTS)
    return status


@router.get("/reference/metadata")
async def reference_metadata() -> dict[str, Any]:
    """Vocabulary the frontend renders: grades, dimensions, stages, effect axes."""
    from app.core.evidence import EvidenceGrade, SourceType
    from app.services.therapeutic_analysis.service import RATIONALE_CATEGORIES
    from app.services.toxicity_analysis.service import STRUCTURAL_ALERTS

    settings = get_settings()
    return {
        "evidence_grades": [
            {
                "value": g.value,
                "display": g.display,
                "rank": g.rank,
                "is_experimental": g.is_experimental,
            }
            for g in EvidenceGrade
        ],
        "source_types": [s.value for s in SourceType],
        "assessment_dimensions": list(DIMENSIONS),
        "summary_categories": SUMMARY_CATEGORIES,
        "rationale_categories": RATIONALE_CATEGORIES,
        "pd_effect_axes": ref.PD_EFFECTS,
        "stages": [{"key": s.key, "label": s.label, "weight": s.weight} for s in STAGES],
        "structural_alerts": [
            {"name": a["name"], "liability": a["liability"]} for a in STRUCTURAL_ALERTS
        ],
        "catalogue_size": len(ref.INGREDIENTS),
        "documented_pair_facts": len(ref.COMBINATION_FACTS),
        "backends": {
            "relational": settings.relational_backend,
            "graph": settings.graph_backend,
            "vector": settings.vector_backend,
            "embedding_provider": settings.embedding_provider,
        },
    }


@router.get("/dashboard", response_model=DashboardResponse)
async def dashboard(request: Request) -> DashboardResponse:
    settings = get_settings()
    predictor = request.app.state.predictor

    async with session_scope() as session:
        total = (await session.execute(select(func.count()).select_from(Analysis))).scalar_one()
        completed = (
            await session.execute(
                select(func.count()).select_from(Analysis).where(Analysis.status == "completed")
            )
        ).scalar_one()
        failed = (
            await session.execute(
                select(func.count()).select_from(Analysis).where(Analysis.status == "failed")
            )
        ).scalar_one()
        running = (
            await session.execute(
                select(func.count())
                .select_from(Analysis)
                .where(Analysis.status.in_(["queued", "running"]))
            )
        ).scalar_one()
        evidence_total = (
            await session.execute(select(func.count()).select_from(Evidence))
        ).scalar_one()
        combination_evidence = (
            await session.execute(
                select(func.count())
                .select_from(Evidence)
                .where(Evidence.about_combination.is_(True))
            )
        ).scalar_one()
        by_grade = dict(
            (
                await session.execute(
                    select(Evidence.grade, func.count()).group_by(Evidence.grade)
                )
            ).all()
        )
        by_source = dict(
            (
                await session.execute(
                    select(Evidence.source_type, func.count()).group_by(Evidence.source_type)
                )
            ).all()
        )
        recent = (
            (
                await session.execute(
                    select(Analysis).order_by(Analysis.created_at.desc()).limit(8)
                )
            )
            .scalars()
            .all()
        )

        recent_summaries: list[AnalysisSummary] = []
        recent_pairs: list[dict[str, Any]] = []
        for a in recent:
            assessment = a.assessment or {}
            summary = assessment.get("summary", {})
            n_findings = sum(
                len((m or {}).get("findings", [])) for m in (a.modules or {}).values()
            )
            recent_summaries.append(
                AnalysisSummary(
                    analysis_id=a.id,
                    status=a.status,
                    created_at=a.created_at,
                    completed_at=a.completed_at,
                    ingredient_a_name=a.ingredient_a_name or a.ingredient_a_query,
                    ingredient_b_name=a.ingredient_b_name or a.ingredient_b_query,
                    summary_category=summary.get("category"),
                    summary_label=summary.get("label"),
                    n_findings=n_findings,
                )
            )
            recent_pairs.append(
                {
                    "analysis_id": a.id,
                    "a": a.ingredient_a_name or a.ingredient_a_query,
                    "b": a.ingredient_b_name or a.ingredient_b_query,
                    "status": a.status,
                    "summary_label": summary.get("label"),
                    "created_at": a.created_at.isoformat(),
                }
            )

    model_status = predictor.status() if predictor else {"n_endpoints_available": 0, "endpoints": []}
    embedder = build_embedder(
        settings.embedding_provider,
        model_name=settings.embedding_model_name,
        dimension=settings.embedding_dimension,
    )

    return DashboardResponse(
        platform={
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "purpose": (
                "An evidence-driven decision-support platform for pharmaceutical R&D. It "
                "assesses proposed combinations of two active pharmaceutical ingredients "
                "against available evidence. It is not a prescription interaction checker "
                "and it does not invent drugs."
            ),
            "scope_limits": [
                "Does not declare a combination safe or effective.",
                "Does not replace laboratory testing.",
                "Carries no clinical or regulatory approval.",
                "Serves no drug-combination prediction model; combination assessment is evidence-based.",
            ],
        },
        counts={
            "total_analyses": int(total),
            "completed_analyses": int(completed),
            "failed_analyses": int(failed),
            "in_progress_analyses": int(running),
            "evidence_items": int(evidence_total),
            "combination_specific_evidence": int(combination_evidence),
        },
        recent_analyses=recent_summaries,
        recent_pairs=recent_pairs,
        models={
            "n_endpoints_available": model_status.get("n_endpoints_available", 0),
            "endpoints": model_status.get("endpoints", []),
            "combination_capability": model_status.get("combination_capability"),
            "featurizer_version": model_status.get("featurizer_version"),
            "load_errors": model_status.get("load_errors", {}),
        },
        evidence_database={
            "stored_evidence_items": int(evidence_total),
            "by_grade": {k: int(v) for k, v in by_grade.items()},
            "by_source_type": {k: int(v) for k, v in by_source.items()},
            "curated_catalogue_ingredients": len(ref.INGREDIENTS),
            "documented_pair_facts": len(ref.COMBINATION_FACTS),
            "vector_backend": settings.vector_backend,
            "embedding_provider": embedder.describe(),
        },
        system_health={
            "relational_backend": settings.relational_backend,
            "graph_backend": settings.graph_backend,
            "vector_backend": settings.vector_backend,
            "external_sources_enabled": settings.enable_external_sources,
            "note": (
                "Backends marked 'embedded' run in-process and need no server. Configure "
                "DATABASE_URL, NEO4J_URI or QDRANT_URL to use PostgreSQL, Neo4j or Qdrant."
            ),
        },
    )


__all__ = ["router"]
