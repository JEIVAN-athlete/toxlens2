"""Module behaviour, and the separations the science requires.

The central rule under test: individual-ingredient evidence and
combination-specific evidence never merge, and no code path produces a
pair-level toxicity score from single-molecule predictions.
"""
from __future__ import annotations

import pytest

from app.core.evidence import NO_COMBINATION_EVIDENCE_STATEMENT, EvidenceGrade
from app.services.formulation_analysis import service as formulation
from app.services.pd_analysis import service as pd_service
from app.services.pk_analysis import service as pk_service
from app.services.therapeutic_analysis import service as therapeutic
from app.services.toxicity_analysis import service as toxicity


@pytest.fixture()
async def pair(resolver):
    return await resolver.resolve("warfarin"), await resolver.resolve("ibuprofen")


@pytest.fixture()
async def unrelated_pair(resolver):
    return await resolver.resolve("metformin"), await resolver.resolve("atorvastatin")


# --- toxicity: the separation guarantee ----------------------------------

@pytest.mark.asyncio
async def test_individual_and_combination_evidence_are_separate_sections(pair, predictor):
    a, b = pair
    result = toxicity.assess(a, b, predictor=predictor)
    detail = result.detail
    assert "individual_a" in detail and "individual_b" in detail
    assert "combination_specific" in detail
    # Individual sections must not contain pair-level conclusions.
    assert detail["individual_a"]["ingredient"] == a.preferred_name
    assert detail["individual_b"]["ingredient"] == b.preferred_name
    assert "separation_guarantee" in detail


@pytest.mark.asyncio
async def test_no_pair_level_score_is_produced_anywhere(pair, predictor):
    """There must be no combined toxicity figure in the module output."""
    a, b = pair
    result = toxicity.assess(a, b, predictor=predictor)
    serialised = result.model_dump_json()
    for forbidden in (
        "combined_toxicity",
        "combination_score",
        "overall_toxicity_score",
        "pair_risk_score",
        "interaction_score",
        "total_risk",
    ):
        assert forbidden not in serialised


@pytest.mark.asyncio
async def test_absent_combination_evidence_is_stated_in_the_required_words(
    unrelated_pair, predictor
):
    a, b = unrelated_pair
    result = toxicity.assess(a, b, predictor=predictor)
    combination = result.detail["combination_specific"]
    if not combination["established"]:
        assert combination["status"] == NO_COMBINATION_EVIDENCE_STATEMENT or (
            NO_COMBINATION_EVIDENCE_STATEMENT in " ".join(result.evidence_gaps)
        )


@pytest.mark.asyncio
async def test_combination_model_is_reported_as_unavailable(pair, predictor):
    a, b = pair
    result = toxicity.assess(a, b, predictor=predictor)
    combination = result.detail["combination_specific"]
    assert combination["model_available"] is False
    assert combination["model_unavailable_reason"]


@pytest.mark.asyncio
async def test_model_predictions_are_labelled_computational(pair, predictor):
    """A model output may never be graded as experimental evidence."""
    a, b = pair
    result = toxicity.assess(a, b, predictor=predictor)
    model_evidence = [
        e for e in result.evidence if e.provenance.source_type.value == "model_prediction"
    ]
    for item in model_evidence:
        assert item.grade == EvidenceGrade.COMPUTATIONAL_PREDICTION


@pytest.mark.asyncio
async def test_findings_only_cite_evidence_the_module_emitted(pair, predictor):
    a, b = pair
    result = toxicity.assess(a, b, predictor=predictor)
    available = {e.id for e in result.evidence}
    for finding in result.findings:
        assert set(finding.evidence_ids) <= available, finding.id


# --- pharmacokinetics ----------------------------------------------------

@pytest.mark.asyncio
async def test_shared_clearance_route_is_found_and_graded_as_a_hypothesis(pair):
    """Warfarin and ibuprofen are both CYP2C9 substrates.

    A shared route must be reported, but as a mechanistic hypothesis: route
    sharing alone does not establish that exposure changes.
    """
    a, b = pair
    result = pk_service.assess(a, b)
    shared = result.detail.get("shared_routes", [])
    assert any(route["route"] == "CYP2C9" for route in shared)
    shared_findings = [f for f in result.findings if "cleared via" in f.headline]
    assert shared_findings
    assert all(
        f.grade
        in (EvidenceGrade.MECHANISTIC_HYPOTHESIS, EvidenceGrade.COMPUTATIONAL_PREDICTION)
        for f in shared_findings
    )


@pytest.mark.asyncio
async def test_pk_does_not_claim_a_gap_it_has_just_filled(pair):
    """A module must not report 'no shared route' while reporting a shared route."""
    a, b = pair
    result = pk_service.assess(a, b)
    has_shared = bool(result.detail.get("shared_routes"))
    contradictory = [
        gap for gap in result.evidence_gaps if "No shared or opposing enzyme" in gap
    ]
    assert not (has_shared and contradictory)


@pytest.mark.asyncio
async def test_pk_never_invents_an_exposure_ratio(pair):
    a, b = pair
    result = pk_service.assess(a, b)
    for item in result.evidence:
        if item.quantitative_effect:
            # Any number present must have come from a source, which means the
            # item carries an identifier or a URL to go back to.
            assert item.provenance.identifier or item.provenance.url


@pytest.mark.asyncio
async def test_missing_transporter_data_is_named_as_missing(pair):
    a, b = pair
    result = pk_service.assess(a, b)
    if not a.transporters.get("substrate") and not a.transporters.get("inhibitor"):
        assert any("transporter" in gap.lower() for gap in result.evidence_gaps)


# --- pharmacodynamics ----------------------------------------------------

@pytest.mark.asyncio
async def test_shared_effect_axis_is_reported_without_claiming_synergy(pair):
    a, b = pair
    result = pd_service.assess(a, b)
    axes = result.detail.get("shared_effect_axes", [])
    assert any("bleeding" in str(axis).lower() for axis in axes)
    text = result.model_dump_json().lower()
    # "Synergy" may only appear as an explicit denial that it was established.
    for finding in result.findings:
        if "synerg" in finding.detail.lower():
            assert any(
                phrase in finding.detail.lower()
                for phrase in ("not been established", "requires a combin", "not made")
            )
    assert text


@pytest.mark.asyncio
async def test_distinct_mechanisms_are_not_treated_as_a_benefit(unrelated_pair):
    a, b = unrelated_pair
    result = pd_service.assess(a, b)
    distinct = [f for f in result.findings if "distinct mechanisms" in f.headline.lower()]
    for finding in distinct:
        assert finding.grade == EvidenceGrade.MECHANISTIC_HYPOTHESIS
        assert "not by itself evidence" in finding.detail.lower()


# --- therapeutic complementarity ----------------------------------------

@pytest.mark.asyncio
async def test_therapeutic_rationale_is_categorised_not_asserted(unrelated_pair):
    a, b = unrelated_pair
    result = therapeutic.assess(a, b)
    category = result.detail.get("rationale_category")
    assert category in therapeutic.RATIONALE_CATEGORIES
    assert result.detail.get("synergy_claim")


@pytest.mark.asyncio
async def test_stated_objective_is_not_evidence(unrelated_pair):
    """A research objective must never be converted into support for itself."""
    a, b = unrelated_pair
    result = therapeutic.assess(
        a, b, research_objective="Prove that this combination is synergistic and safe"
    )
    for item in result.evidence:
        assert "prove that this combination" not in item.statement.lower()
    assert any("objective" in gap.lower() for gap in result.evidence_gaps)


# --- formulation ---------------------------------------------------------

@pytest.mark.asyncio
async def test_formulation_does_not_claim_compatibility_without_studies(unrelated_pair):
    a, b = unrelated_pair
    result = formulation.assess(a, b, dosage_form="immediate-release tablet")
    for finding in result.findings:
        if "compatib" in finding.headline.lower():
            assert finding.grade != EvidenceGrade.HUMAN_CLINICAL or finding.evidence_ids
    assert result.recommended_investigations, (
        "with no compatibility study available the module must name the "
        "pre-formulation work required"
    )


@pytest.mark.asyncio
async def test_computed_properties_are_labelled_as_computed(unrelated_pair):
    a, b = unrelated_pair
    result = formulation.assess(a, b)
    computed = [
        e
        for e in result.evidence
        if e.grade == EvidenceGrade.COMPUTATIONAL_PREDICTION
    ]
    for item in computed:
        assert item.provenance.source_type.value in {"model_prediction", "computed_descriptor", "rdkit"}


# --- degradation when the predictive layer is absent ---------------------

@pytest.mark.asyncio
async def test_missing_model_artifacts_are_reported_as_a_gap(pair):
    """An empty predictions table must never read as a negative result."""
    from app.ml.inference.predictor import ToxicityPredictor

    a, b = pair
    empty = ToxicityPredictor("/nonexistent/model/artifacts")
    assert not empty.available_endpoints
    result = toxicity.assess(a, b, predictor=empty)

    assert result.detail["individual_a"]["model_predictions"] == []
    gaps = " ".join(result.evidence_gaps).lower()
    assert "no trained model artifacts" in gaps
    assert "not evidence of safety" in gaps
    # The rest of the assessment still runs on documented evidence.
    assert result.findings


@pytest.mark.asyncio
async def test_no_predictor_at_all_still_produces_an_assessment(pair):
    a, b = pair
    result = toxicity.assess(a, b, predictor=None)
    assert result.detail["individual_a"]["model_predictions"] == []
    assert any("no model prediction was produced" in g.lower() for g in result.evidence_gaps)
