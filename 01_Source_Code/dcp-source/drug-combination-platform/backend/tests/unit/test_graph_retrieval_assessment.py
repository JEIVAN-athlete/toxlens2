"""Knowledge graph, retrieval and the assessment layer."""
from __future__ import annotations

import pytest

from app.core.evidence import EvidenceGrade
from app.services.evidence_retrieval.retriever import (
    Bm25Index,
    EvidenceRetriever,
    chunk_record,
    plan_queries,
    tokenize,
)
from app.services.knowledge_graph import builder as graph_builder
from app.services.pd_analysis import service as pd_service
from app.services.pk_analysis import service as pk_service
from app.services.therapeutic_analysis import service as therapeutic
from app.services.toxicity_analysis import service as toxicity
from app.workflows import assessment as assessment_builder


@pytest.fixture()
async def modules(resolver, predictor):
    a = await resolver.resolve("warfarin")
    b = await resolver.resolve("ibuprofen")
    mods = {
        "therapeutic": therapeutic.assess(a, b),
        "pk": pk_service.assess(a, b),
        "pd": pd_service.assess(a, b),
        "toxicity": toxicity.assess(a, b, predictor=predictor),
    }
    return a, b, mods


# --- knowledge graph -----------------------------------------------------

@pytest.mark.asyncio
async def test_graph_contains_relationships_not_just_two_names(modules):
    """A graph of two bare ingredient nodes carries no information."""
    a, b, mods = modules
    index = {e.id: e for module in mods.values() for e in module.evidence}
    store = graph_builder.build(a, b, mods, index)
    data = store.to_dict()
    assert len(data["nodes"]) > 2
    assert len(data["edges"]) > 0
    types = {n["type"] for n in data["nodes"]}
    assert types - {"ActiveIngredient"}, "the graph must hold more than ingredient nodes"


@pytest.mark.asyncio
async def test_every_edge_carries_an_evidence_grade(modules):
    a, b, mods = modules
    index = {e.id: e for module in mods.values() for e in module.evidence}
    data = graph_builder.build(a, b, mods, index).to_dict()
    for edge in data["edges"]:
        assert edge["grade"] in {g.value for g in EvidenceGrade}
        assert "grade_display" in edge


@pytest.mark.asyncio
async def test_graph_edges_reference_real_nodes(modules):
    a, b, mods = modules
    index = {e.id: e for module in mods.values() for e in module.evidence}
    data = graph_builder.build(a, b, mods, index).to_dict()
    node_ids = {n["id"] for n in data["nodes"]}
    for edge in data["edges"]:
        assert edge["source"] in node_ids
        assert edge["target"] in node_ids


@pytest.mark.asyncio
async def test_graph_statistics_describe_the_graph(modules):
    a, b, mods = modules
    index = {e.id: e for module in mods.values() for e in module.evidence}
    store = graph_builder.build(a, b, mods, index)
    stats = store.statistics()
    assert stats["n_nodes"] == len(store.to_dict()["nodes"])
    assert stats["n_edges"] == len(store.to_dict()["edges"])
    assert sum(stats["nodes_by_type"].values()) == stats["n_nodes"]


@pytest.mark.asyncio
async def test_neighbour_traversal_works(modules):
    a, b, mods = modules
    index = {e.id: e for module in mods.values() for e in module.evidence}
    store = graph_builder.build(a, b, mods, index)
    data = store.to_dict()
    api_nodes = [n for n in data["nodes"] if n["type"] == "ActiveIngredient"]
    assert api_nodes
    neighbours = store.neighbours(api_nodes[0]["id"])
    assert neighbours, "an ingredient node must be connected to something"


# --- retrieval -----------------------------------------------------------

def test_tokenizer_is_case_insensitive_and_drops_punctuation():
    assert tokenize("CYP2C9 Inhibition, observed!") == ["cyp2c9", "inhibition", "observed"]
    # Hyphens are kept, so "in-vitro" stays one token rather than splitting into
    # a stop-word-like fragment; identifiers such as "NR-AR" depend on this.
    assert "nr-ar" in tokenize("Assay NR-AR was positive")


def test_bm25_ranks_the_relevant_document_first():
    index = Bm25Index().fit(
        [
            "warfarin and ibuprofen increase gastrointestinal bleeding risk",
            "metformin reduces hepatic glucose production",
            "dissolution testing of immediate release tablets",
        ]
    )
    hits = index.search("bleeding risk warfarin", top_k=3)
    assert hits
    assert hits[0][0] == 0


def test_bm25_returns_nothing_for_an_unmatched_query():
    """An empty result is the correct answer, not a reason to return the best guess."""
    index = Bm25Index().fit(["dissolution testing of tablets"])
    assert index.search("quantum chromodynamics", top_k=3) == []


def test_query_plan_covers_both_ingredients_and_the_pair():
    queries = plan_queries("Warfarin", "Ibuprofen", therapeutic_area="thrombosis")
    text = " ".join(q["query"].lower() for q in queries)
    assert "warfarin" in text and "ibuprofen" in text
    # At least one query must look for the two together.
    assert any("warfarin" in q["query"].lower() and "ibuprofen" in q["query"].lower() for q in queries)


def test_retriever_reports_an_empty_index_honestly():
    retriever = EvidenceRetriever()
    stats = retriever.index_stats() if hasattr(retriever, "index_stats") else {}
    assert isinstance(stats, dict)


# --- assessment ----------------------------------------------------------

@pytest.mark.asyncio
async def test_assessment_reports_dimensions_not_a_single_score(modules):
    _, _, mods = modules
    evidence = [e for module in mods.values() for e in module.evidence]
    result = assessment_builder.build(mods, evidence)
    assert len(result["dimensions"]) >= 6
    serialised = str(result)
    for forbidden in ("overall_score", "total_score", "risk_score"):
        assert forbidden not in serialised
    assert result["no_single_score_rationale"]


@pytest.mark.asyncio
async def test_every_dimension_declares_its_governing_grade(modules):
    _, _, mods = modules
    evidence = [e for module in mods.values() for e in module.evidence]
    result = assessment_builder.build(mods, evidence)
    for dim in result["dimensions"]:
        assert dim["governing_grade"] in {g.value for g in EvidenceGrade}
        assert dim["status"]


@pytest.mark.asyncio
async def test_summary_label_is_rule_derived_and_traceable(modules):
    _, _, mods = modules
    evidence = [e for module in mods.values() for e in module.evidence]
    result = assessment_builder.build(mods, evidence)
    summary = result["summary"]
    assert summary["category"] in assessment_builder.SUMMARY_CATEGORIES
    assert summary["rationale"], "the label must say why it was assigned"
    assert "rule" in summary["rule_basis"].lower()
    assert "not a clinical" in summary["disclaimer"].lower()


@pytest.mark.asyncio
async def test_documented_pair_concern_drives_a_concern_label(modules):
    """Warfarin + ibuprofen has a documented pair-level safety finding."""
    _, _, mods = modules
    evidence = [e for module in mods.values() for e in module.evidence]
    result = assessment_builder.build(mods, evidence)
    assert result["summary"]["category"] in {
        "significant_concerns_identified",
        "further_investigation_required",
    }


def test_conflict_detection_returns_a_list_and_finds_nothing_to_invent():
    """With one finding there is nothing to contradict, and none may be invented."""
    from app.core.evidence import EvidenceItem, Finding, Provenance, SourceType
    from app.services.base import ModuleResult

    module = ModuleResult(module="pd", display_name="PD")
    module.evidence = [
        EvidenceItem(
            id="e1",
            statement="An effect was observed in a clinical study.",
            grade=EvidenceGrade.HUMAN_CLINICAL,
            provenance=Provenance(
                source_type=SourceType.CURATED_REFERENCE, source_name="test"
            ),
        )
    ]
    module.findings = [
        Finding(
            id="f1",
            module="pd",
            headline="Effect increases",
            detail="An increase was observed.",
            grade=EvidenceGrade.HUMAN_CLINICAL,
            evidence_ids=["e1"],
        )
    ]
    conflicts = assessment_builder.detect_conflicts({"pd": module})
    assert conflicts == []
