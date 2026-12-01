"""Analysis lifecycle: start, poll, list, read, evidence, graph, report."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from sqlalchemy import func, select

from app.core.errors import AnalysisNotFoundError
from app.core.logging import get_logger
from app.database.models import Analysis, Evidence
from app.database.session import session_scope
from app.schemas.api import (
    AnalysisCreateRequest,
    AnalysisDetailResponse,
    AnalysisStatusResponse,
    AnalysisSummary,
    EvidenceResponse,
    GraphResponse,
    StageStatus,
)
from app.services.knowledge_graph.graph import EdgeType, NodeType
from app.services.report_generation import service as report_service
from app.workflows.combination_workflow import (
    STAGES,
    AnalysisRequest,
    AnalysisWorkflow,
    create_analysis,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/analysis", tags=["analysis"])


async def _get(analysis_id: str) -> Analysis:
    async with session_scope() as session:
        analysis = await session.get(Analysis, analysis_id)
        if analysis is None:
            raise AnalysisNotFoundError(
                f"No analysis with id {analysis_id!r}.", detail={"analysis_id": analysis_id}
            )
        _ = analysis.evidence  # force the selectin load inside the session
        return analysis


def _stage_statuses(analysis: Analysis) -> list[StageStatus]:
    log = {entry["stage"]: entry for entry in (analysis.stage_log or [])}
    out: list[StageStatus] = []
    for stage in STAGES:
        entry = log.get(stage.key)
        if entry:
            status = entry.get("status", "completed")
        elif analysis.current_stage == stage.label:
            status = "running"
        elif analysis.status == "failed":
            status = "skipped"
        else:
            status = "pending"
        out.append(
            StageStatus(
                key=stage.key,
                label=stage.label,
                weight=stage.weight,
                status=status,
                duration_ms=(entry or {}).get("duration_ms"),
                error=(entry or {}).get("error"),
            )
        )
    return out


@router.post("/start", status_code=202)
async def start(
    payload: AnalysisCreateRequest, request: Request, background: BackgroundTasks
) -> dict[str, Any]:
    """Queue an analysis and return immediately with its id.

    The analysis runs as a background task; the client polls
    ``GET /analysis/{id}`` for real stage progress.
    """
    req = AnalysisRequest(
        ingredient_a=payload.ingredient_a,
        ingredient_b=payload.ingredient_b,
        therapeutic_area=payload.therapeutic_area,
        research_objective=payload.research_objective,
        dosage_form=payload.dosage_form,
        additional_context=payload.additional_context,
    )
    analysis_id = await create_analysis(req)
    workflow = AnalysisWorkflow(predictor=request.app.state.predictor)

    async def _run() -> None:
        try:
            await workflow.run(analysis_id, req)
        except Exception:
            # Already persisted as a failed analysis with a typed error code.
            logger.warning("Background analysis %s ended in failure.", analysis_id)

    background.add_task(_run)
    return {
        "analysis_id": analysis_id,
        "status": "queued",
        "stages": [
            {"key": s.key, "label": s.label, "weight": s.weight} for s in STAGES
        ],
        "poll_url": f"/api/v1/analysis/{analysis_id}",
    }


@router.get("", response_model=list[AnalysisSummary])
async def list_analyses(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
) -> list[AnalysisSummary]:
    async with session_scope() as session:
        stmt = select(Analysis).order_by(Analysis.created_at.desc())
        if status:
            stmt = stmt.where(Analysis.status == status)
        rows = (await session.execute(stmt.limit(limit).offset(offset))).scalars().all()
        out: list[AnalysisSummary] = []
        for a in rows:
            assessment = a.assessment or {}
            summary = assessment.get("summary", {})
            dimensions = assessment.get("dimensions", [])
            n_findings = sum(
                len((m or {}).get("findings", [])) for m in (a.modules or {}).values()
            )
            concern = next(
                (d["status"] for d in dimensions if d["status"] == "concern"), None
            )
            n_evidence = (
                await session.execute(
                    select(func.count()).select_from(Evidence).where(Evidence.analysis_id == a.id)
                )
            ).scalar_one()
            out.append(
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
                    n_evidence=int(n_evidence),
                    highest_concern=concern,
                )
            )
        return out


@router.get("/{analysis_id}", response_model=AnalysisStatusResponse)
async def status_of(analysis_id: str) -> AnalysisStatusResponse:
    """Real pipeline position. Progress comes from completed stages, not a timer."""
    a = await _get(analysis_id)
    return AnalysisStatusResponse(
        analysis_id=a.id,
        status=a.status,
        progress_percent=a.progress_percent,
        current_stage=a.current_stage,
        stages=_stage_statuses(a),
        created_at=a.created_at,
        updated_at=a.updated_at,
        completed_at=a.completed_at,
        ingredient_a_name=a.ingredient_a_name,
        ingredient_b_name=a.ingredient_b_name,
        error_code=a.error_code,
        error_message=a.error_message,
    )


@router.get("/{analysis_id}/result", response_model=AnalysisDetailResponse)
async def result(analysis_id: str) -> AnalysisDetailResponse:
    a = await _get(analysis_id)
    return AnalysisDetailResponse(
        analysis_id=a.id,
        status=a.status,
        created_at=a.created_at,
        completed_at=a.completed_at,
        request={
            "ingredient_a": a.ingredient_a_query,
            "ingredient_b": a.ingredient_b_query,
            "therapeutic_area": a.therapeutic_area,
            "research_objective": a.research_objective,
            "dosage_form": a.dosage_form,
            "additional_context": a.additional_context,
        },
        ingredient_a=a.ingredient_a,
        ingredient_b=a.ingredient_b,
        modules=a.modules,
        assessment=a.assessment,
        retrieval=a.retrieval,
        source_statuses=a.source_statuses,
        stage_log=a.stage_log,
        provenance={
            "platform_version": a.platform_version,
            "featurizer_version": a.featurizer_version,
            "model_versions": a.model_versions,
            "graph_backend": a.graph_backend,
            "vector_backend": a.vector_backend,
        },
        error_code=a.error_code,
        error_message=a.error_message,
    )


@router.get("/{analysis_id}/evidence", response_model=EvidenceResponse)
async def evidence(
    analysis_id: str,
    grade: str | None = Query(default=None, description="Filter by evidence grade."),
    source_type: str | None = Query(default=None),
    combination_only: bool = Query(default=False),
    experimental_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> EvidenceResponse:
    await _get(analysis_id)
    async with session_scope() as session:
        base = select(Evidence).where(Evidence.analysis_id == analysis_id)
        total = (
            await session.execute(
                select(func.count()).select_from(Evidence).where(Evidence.analysis_id == analysis_id)
            )
        ).scalar_one()

        stmt = base
        if grade:
            stmt = stmt.where(Evidence.grade == grade)
        if source_type:
            stmt = stmt.where(Evidence.source_type == source_type)
        if combination_only:
            stmt = stmt.where(Evidence.about_combination.is_(True))
        if experimental_only:
            stmt = stmt.where(Evidence.is_experimental.is_(True))
        if search:
            like = f"%{search.lower()}%"
            stmt = stmt.where(
                func.lower(Evidence.statement).like(like)
                | func.lower(func.coalesce(Evidence.title, "")).like(like)
            )

        rows = (
            await session.execute(
                stmt.order_by(Evidence.relevance.desc().nullslast(), Evidence.id).limit(limit).offset(offset)
            )
        ).scalars().all()

        all_rows = (await session.execute(base)).scalars().all()
        items = [
            {
                "evidence_id": e.evidence_id,
                "statement": e.statement,
                "grade": e.grade,
                "is_experimental": e.is_experimental,
                "about_combination": e.about_combination,
                "source_type": e.source_type,
                "source_name": e.source_name,
                "identifier": e.identifier,
                "url": e.url,
                "title": e.title,
                "publication_date": e.publication_date,
                "study_type": e.study_type,
                "experimental_model": e.experimental_model,
                "direction": e.direction,
                "quantitative_effect": e.quantitative_effect,
                "relevance": e.relevance,
                "dose_context": e.dose_context,
                "limitations": e.limitations or [],
                "tags": e.tags or [],
            }
            for e in rows
        ]
        return EvidenceResponse(
            analysis_id=analysis_id,
            total=int(total),
            returned=len(items),
            filters_applied={
                "grade": grade,
                "source_type": source_type,
                "combination_only": combination_only,
                "experimental_only": experimental_only,
                "search": search,
            },
            available_filters={
                "grades": sorted({e.grade for e in all_rows}),
                "source_types": sorted({e.source_type for e in all_rows}),
                "tags": sorted({t for e in all_rows for t in (e.tags or [])}),
            },
            items=items,
        )


@router.get("/{analysis_id}/graph", response_model=GraphResponse)
async def graph(
    analysis_id: str,
    node_type: str | None = Query(default=None),
    min_grade: str | None = Query(
        default=None, description="Include only edges at this grade or stronger."
    ),
    experimental_only: bool = Query(default=False),
) -> GraphResponse:
    a = await _get(analysis_id)
    payload = a.graph or {"nodes": [], "edges": [], "statistics": {}, "backend": "unknown"}
    nodes = list(payload.get("nodes", []))
    edges = list(payload.get("edges", []))

    if experimental_only:
        edges = [e for e in edges if e.get("is_experimental")]
    if min_grade:
        try:
            from app.core.evidence import EvidenceGrade

            ceiling = EvidenceGrade(min_grade).rank
            edges = [e for e in edges if EvidenceGrade(e["grade"]).rank <= ceiling]
        except ValueError:
            pass
    if node_type:
        nodes = [n for n in nodes if n.get("type") == node_type]

    if experimental_only or min_grade or node_type:
        keep = {n["id"] for n in nodes}
        if node_type:
            edges = [e for e in edges if e["source"] in keep and e["target"] in keep]
        else:
            keep |= {e["source"] for e in edges} | {e["target"] for e in edges}
            nodes = [n for n in payload.get("nodes", []) if n["id"] in keep]

    from app.core.evidence import EvidenceGrade

    return GraphResponse(
        analysis_id=analysis_id,
        backend=payload.get("backend", "unknown"),
        nodes=nodes,
        edges=edges,
        statistics=payload.get("statistics", {}),
        legend={
            "node_types": [t.value for t in NodeType],
            "edge_types": [t.value for t in EdgeType],
            "evidence_grades": [
                {
                    "value": g.value,
                    "display": g.display,
                    "rank": g.rank,
                    "is_experimental": g.is_experimental,
                }
                for g in EvidenceGrade
            ],
            "note": (
                "Every edge carries the identifiers of the evidence supporting it. Edges "
                "without provenance are rejected when the graph is constructed."
            ),
        },
        filters_applied={
            "node_type": node_type,
            "min_grade": min_grade,
            "experimental_only": experimental_only,
        },
    )


@router.get("/{analysis_id}/report")
async def report(
    analysis_id: str,
    format: str = Query(default="markdown", pattern="^(markdown|pdf|json)$"),
) -> Response:
    a = await _get(analysis_id)
    if a.status != "completed":
        return Response(
            content=(
                f'{{"error":"Analysis is {a.status}; a report is only generated for a '
                f'completed analysis.","status":"{a.status}"}}'
            ),
            media_type="application/json",
            status_code=409,
        )

    markdown = report_service.render_markdown(a)
    name_a = (a.ingredient_a_name or "a").replace(" ", "_")
    name_b = (a.ingredient_b_name or "b").replace(" ", "_")
    stem = f"combination_assessment_{name_a}_{name_b}_{a.id}"

    if format == "markdown":
        return Response(
            content=markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}.md"'},
        )
    if format == "json":
        import json

        return Response(
            content=json.dumps(
                {
                    "analysis_id": a.id,
                    "markdown": markdown,
                    "assessment": a.assessment,
                    "modules": a.modules,
                },
                default=str,
            ),
            media_type="application/json",
        )

    pdf = report_service.render_pdf(markdown, f"{a.ingredient_a_name} + {a.ingredient_b_name}")
    if pdf is None:
        return Response(
            content=(
                '{"error":"PDF rendering is unavailable because the reportlab package is '
                'not installed in this deployment. Install it (pip install reportlab) or '
                'export the report as Markdown instead.","markdown_available":true}'
            ),
            media_type="application/json",
            status_code=503,
        )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{stem}.pdf"'},
    )


__all__ = ["router"]
