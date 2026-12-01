"""The end-to-end combination analysis workflow.

Ten stages, executed in order, each persisting its own completion to the
database. The progress the frontend displays is the real position in this
pipeline — written by the stage that just finished — not a timer. A stage that
degrades (an unreachable source) records that and the pipeline continues; a
stage that cannot produce a meaningful result at all fails the analysis with a
typed error rather than returning a plausible-looking empty result.

Orchestration is plain async Python with an explicit stage table. LangGraph was
considered and not adopted: the graph here is a fixed linear pipeline with no
branching or cycles, so a graph framework would add a dependency and an
indirection without buying anything. The stage table below gives the same
traceability and is directly testable.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Awaitable, Callable

import httpx

from app.core.config import get_settings
from app.core.errors import (
    AnalysisFailedError,
    DrugNotResolvedError,
    DuplicateIngredientsError,
    SourceStatus,
)
from app.core.evidence import EvidenceItem
from app.core.logging import get_logger
from app.database.models import Analysis, Evidence
from app.database.session import session_scope
from app.ml.inference.predictor import ToxicityPredictor
from app.ml.preprocessing.featurizer import FEATURIZER_VERSION
from app.services.base import ModuleResult
from app.services.drug_normalization.resolver import (
    DrugResolver,
    ResolvedIngredient,
    check_distinct,
)
from app.services.evidence_retrieval.retriever import EvidenceRetriever, RetrievalResult
from app.services.evidence_retrieval.sources import ChemblClient, EuropePmcClient, PubChemClient
from app.services.formulation_analysis import service as formulation_service
from app.services.knowledge_graph import builder as graph_builder
from app.services.pd_analysis import service as pd_service
from app.services.pk_analysis import service as pk_service
from app.services.therapeutic_analysis import service as therapeutic_service
from app.services.toxicity_analysis import service as toxicity_service
from app.workflows import assessment as assessment_builder

logger = get_logger(__name__)


@dataclass
class Stage:
    key: str
    label: str
    weight: int


#: The stages the UI displays. Weights sum to 100 and set the progress curve.
STAGES: tuple[Stage, ...] = (
    Stage("resolve_identities", "Resolving API identities", 8),
    Stage("molecular_information", "Retrieving molecular information", 7),
    Stage("therapeutic", "Investigating therapeutic mechanisms", 10),
    Stage("retrieval", "Retrieving scientific literature", 22),
    Stage("pk", "Evaluating pharmacokinetic interactions", 10),
    Stage("pd", "Evaluating pharmacodynamic interactions", 10),
    Stage("toxicity", "Assessing toxicity evidence", 13),
    Stage("formulation", "Reviewing formulation compatibility", 8),
    Stage("graph", "Constructing the evidence graph", 7),
    Stage("report", "Generating the research assessment", 5),
)

STAGE_INDEX = {s.key: i for i, s in enumerate(STAGES)}


@dataclass
class AnalysisRequest:
    ingredient_a: str
    ingredient_b: str
    therapeutic_area: str | None = None
    research_objective: str | None = None
    dosage_form: str | None = None
    additional_context: str | None = None


class AnalysisWorkflow:
    """Runs one analysis, persisting progress as it goes."""

    def __init__(self, *, predictor: ToxicityPredictor | None = None) -> None:
        self.settings = get_settings()
        self.predictor = predictor
        self._stage_log: list[dict[str, Any]] = []
        self._source_statuses: list[SourceStatus] = []

    # -- persistence helpers ----------------------------------------------

    async def _update(self, analysis_id: str, **fields: Any) -> None:
        async with session_scope() as session:
            analysis = await session.get(Analysis, analysis_id)
            if analysis is None:
                return
            for key, value in fields.items():
                setattr(analysis, key, value)
            analysis.updated_at = datetime.utcnow()

    def _progress_after(self, stage_key: str) -> int:
        idx = STAGE_INDEX[stage_key]
        return sum(s.weight for s in STAGES[: idx + 1])

    async def _run_stage(
        self,
        analysis_id: str,
        stage: Stage,
        fn: Callable[[], Awaitable[Any]],
    ) -> Any:
        await self._update(
            analysis_id, status="running", current_stage=stage.label, progress_percent=
            sum(s.weight for s in STAGES[: STAGE_INDEX[stage.key]])
        )
        started = time.monotonic()
        try:
            value = await fn()
            status = "completed"
            error = None
        except Exception as exc:
            status = "failed"
            error = f"{type(exc).__name__}: {exc}"
            self._stage_log.append(
                {
                    "stage": stage.key,
                    "label": stage.label,
                    "status": status,
                    "duration_ms": int((time.monotonic() - started) * 1000),
                    "error": error,
                }
            )
            await self._update(analysis_id, stage_log=list(self._stage_log))
            raise
        duration = int((time.monotonic() - started) * 1000)
        self._stage_log.append(
            {
                "stage": stage.key,
                "label": stage.label,
                "status": status,
                "duration_ms": duration,
                "error": error,
            }
        )
        logger.info(
            "Stage complete: %s (%d ms)",
            stage.key,
            duration,
            extra={"analysis_id": analysis_id, "stage": stage.key, "duration_ms": duration},
        )
        await self._update(
            analysis_id,
            progress_percent=self._progress_after(stage.key),
            stage_log=list(self._stage_log),
        )
        return value

    # -- the pipeline ------------------------------------------------------

    async def run(self, analysis_id: str, request: AnalysisRequest) -> dict[str, Any]:
        settings = self.settings
        http_client: httpx.AsyncClient | None = None
        pubchem = chembl = pmc = None

        if settings.enable_external_sources:
            http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(settings.external_timeout_seconds),
                headers={
                    "User-Agent": settings.external_user_agent,
                    "Accept": "application/json",
                },
                follow_redirects=True,
            )
            pubchem = PubChemClient(client=http_client)
            chembl = ChemblClient(client=http_client)
            pmc = EuropePmcClient(client=http_client)

        try:
            resolver = DrugResolver(pubchem=pubchem, chembl=chembl)

            # --- 1. identities ---------------------------------------------
            async def _resolve() -> tuple[ResolvedIngredient, ResolvedIngredient]:
                a, b = await asyncio.gather(
                    resolver.resolve(request.ingredient_a),
                    resolver.resolve(request.ingredient_b),
                )
                if (duplicate := check_distinct(a, b)) is not None:
                    raise DuplicateIngredientsError(duplicate)
                return a, b

            a, b = await self._run_stage(analysis_id, STAGES[0], _resolve)
            self._source_statuses.extend(a.source_statuses + b.source_statuses)
            await self._update(
                analysis_id,
                ingredient_a_name=a.preferred_name,
                ingredient_b_name=b.preferred_name,
                ingredient_a=a.model_dump(mode="json"),
                ingredient_b=b.model_dump(mode="json"),
            )

            # --- 2. molecular information ----------------------------------
            async def _molecular() -> dict:
                return {
                    "a": {
                        "has_structure": a.has_structure,
                        "descriptors": a.descriptors,
                        "structure_source": a.structure_source,
                    },
                    "b": {
                        "has_structure": b.has_structure,
                        "descriptors": b.descriptors,
                        "structure_source": b.structure_source,
                    },
                }

            await self._run_stage(analysis_id, STAGES[1], _molecular)

            modules: dict[str, ModuleResult] = {}

            # --- 3. therapeutic (first pass, pre-retrieval) ----------------
            async def _therapeutic_initial() -> ModuleResult:
                return therapeutic_service.assess(
                    a,
                    b,
                    therapeutic_area=request.therapeutic_area,
                    research_objective=request.research_objective,
                )

            modules["therapeutic"] = await self._run_stage(
                analysis_id, STAGES[2], _therapeutic_initial
            )

            # --- 4. literature retrieval -----------------------------------
            retriever = EvidenceRetriever(europepmc=pmc)

            async def _retrieve() -> RetrievalResult:
                return await retriever.retrieve(
                    a.preferred_name,
                    b.preferred_name,
                    therapeutic_area=request.therapeutic_area,
                )

            retrieval: RetrievalResult = await self._run_stage(
                analysis_id, STAGES[3], _retrieve
            )
            self._source_statuses.extend(retrieval.source_statuses)
            retrieved = retrieval.evidence

            # Re-run therapeutic assessment now that literature is available,
            # so its rationale category reflects retrieved evidence.
            modules["therapeutic"] = therapeutic_service.assess(
                a,
                b,
                therapeutic_area=request.therapeutic_area,
                research_objective=request.research_objective,
                retrieved=retrieved,
            )

            # --- 5-8. the remaining modules --------------------------------
            async def _pk() -> ModuleResult:
                return pk_service.assess(a, b, retrieved=retrieved)

            async def _pd() -> ModuleResult:
                return pd_service.assess(a, b, retrieved=retrieved)

            async def _tox() -> ModuleResult:
                return toxicity_service.assess(
                    a, b, predictor=self.predictor, retrieved=retrieved
                )

            async def _form() -> ModuleResult:
                return formulation_service.assess(
                    a, b, dosage_form=request.dosage_form, retrieved=retrieved
                )

            modules["pk"] = await self._run_stage(analysis_id, STAGES[4], _pk)
            modules["pd"] = await self._run_stage(analysis_id, STAGES[5], _pd)
            modules["toxicity"] = await self._run_stage(analysis_id, STAGES[6], _tox)
            modules["formulation"] = await self._run_stage(analysis_id, STAGES[7], _form)

            # --- evidence index --------------------------------------------
            evidence_index: dict[str, EvidenceItem] = {}
            for module in modules.values():
                for item in module.evidence:
                    evidence_index.setdefault(item.id, item)
            for item in retrieved:
                evidence_index.setdefault(item.id, item)

            # --- 9. knowledge graph ----------------------------------------
            async def _graph() -> dict:
                store = graph_builder.build(a, b, modules, evidence_index)
                persisted = False
                if hasattr(store, "persist"):
                    persisted = store.persist(analysis_id)  # type: ignore[attr-defined]
                payload = store.to_dict()
                payload["persisted_to_neo4j"] = persisted
                if getattr(store, "error", None):
                    payload["backend_error"] = store.error  # type: ignore[attr-defined]
                return payload

            graph = await self._run_stage(analysis_id, STAGES[8], _graph)

            # --- 10. assessment --------------------------------------------
            async def _assess() -> dict:
                return assessment_builder.build(
                    modules, list(evidence_index.values()), retrieval_notes=retrieval.notes
                )

            assessment = await self._run_stage(analysis_id, STAGES[9], _assess)

            model_versions = {
                e["endpoint"]: e["model_version"]
                for e in (self.predictor.status()["endpoints"] if self.predictor else [])
            }

            await self._persist_results(
                analysis_id,
                modules=modules,
                assessment=assessment,
                graph=graph,
                retrieval=retrieval,
                evidence_index=evidence_index,
                model_versions=model_versions,
            )
            return {"analysis_id": analysis_id, "status": "completed"}

        except (DrugNotResolvedError, DuplicateIngredientsError) as exc:
            await self._update(
                analysis_id,
                status="failed",
                error_code=exc.code.value,
                error_message=exc.message,
                completed_at=datetime.utcnow(),
                source_statuses=[s.model_dump() for s in self._source_statuses],
            )
            raise
        except Exception as exc:
            logger.exception("Analysis failed", extra={"analysis_id": analysis_id})
            await self._update(
                analysis_id,
                status="failed",
                error_code="analysis_failed",
                error_message=f"{type(exc).__name__}: {exc}",
                completed_at=datetime.utcnow(),
                source_statuses=[s.model_dump() for s in self._source_statuses],
            )
            raise AnalysisFailedError(str(exc)) from exc
        finally:
            if http_client is not None:
                await http_client.aclose()

    async def _persist_results(
        self,
        analysis_id: str,
        *,
        modules: dict[str, ModuleResult],
        assessment: dict,
        graph: dict,
        retrieval: RetrievalResult,
        evidence_index: dict[str, EvidenceItem],
        model_versions: dict[str, str],
    ) -> None:
        async with session_scope() as session:
            analysis = await session.get(Analysis, analysis_id)
            if analysis is None:
                return
            analysis.modules = {k: v.model_dump(mode="json") for k, v in modules.items()}
            analysis.assessment = assessment
            analysis.graph = graph
            analysis.retrieval = {
                "queries_run": retrieval.queries_run,
                "index_stats": retrieval.index_stats,
                "notes": retrieval.notes,
                "n_records": len(retrieval.records),
                "n_evidence": len(retrieval.evidence),
            }
            analysis.source_statuses = [s.model_dump() for s in self._source_statuses]
            analysis.stage_log = list(self._stage_log)
            analysis.featurizer_version = FEATURIZER_VERSION
            analysis.model_versions = model_versions
            analysis.graph_backend = graph.get("backend")
            analysis.vector_backend = retrieval.index_stats.get("vector_backend")
            analysis.status = "completed"
            analysis.progress_percent = 100
            analysis.current_stage = "Completed"
            analysis.completed_at = datetime.utcnow()

            for item in evidence_index.values():
                prov = item.provenance
                session.add(
                    Evidence(
                        analysis_id=analysis_id,
                        evidence_id=item.id,
                        statement=item.statement,
                        grade=item.grade.value,
                        is_experimental=item.grade.is_experimental,
                        about_combination=item.is_about_combination,
                        source_type=prov.source_type.value,
                        source_name=prov.source_name,
                        identifier=prov.identifier,
                        url=prov.url,
                        title=prov.title,
                        publication_date=(
                            str(prov.publication_date) if prov.publication_date else None
                        ),
                        study_type=prov.study_type,
                        experimental_model=prov.experimental_model,
                        direction=item.direction,
                        quantitative_effect=item.quantitative_effect,
                        relevance=item.relevance,
                        dose_context=item.dose_context.model_dump(mode="json"),
                        limitations=item.limitations,
                        tags=item.tags,
                    )
                )


async def create_analysis(request: AnalysisRequest) -> str:
    """Insert the analysis row and return its id. Does not start the run."""
    analysis_id = f"an_{uuid.uuid4().hex[:16]}"
    async with session_scope() as session:
        session.add(
            Analysis(
                id=analysis_id,
                status="queued",
                progress_percent=0,
                current_stage="Queued",
                ingredient_a_query=request.ingredient_a,
                ingredient_b_query=request.ingredient_b,
                therapeutic_area=request.therapeutic_area,
                research_objective=request.research_objective,
                dosage_form=request.dosage_form,
                additional_context=request.additional_context,
                featurizer_version=FEATURIZER_VERSION,
            )
        )
    return analysis_id


__all__ = [
    "STAGES",
    "AnalysisRequest",
    "AnalysisWorkflow",
    "create_analysis",
]
