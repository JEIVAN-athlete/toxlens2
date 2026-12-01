"""API-level tests, including a full end-to-end assessment."""
from __future__ import annotations

import time

import pytest


# --- system endpoints ----------------------------------------------------

def test_health_reports_every_component(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["checks"]
    # The health report must name which backends are actually live, so a
    # fallback to an embedded store can never pass for the real service.
    checks = body["checks"]
    assert {"database", "graph_store", "vector_store", "external_sources"} <= set(checks)
    # Each store names the backend actually serving it.
    assert checks["graph_store"]["backend"] in {"embedded", "neo4j"}
    assert checks["vector_store"]["backend"] in {"embedded", "qdrant"}


def test_models_status_declares_no_combination_capability(client):
    body = client.get("/api/v1/models/status").json()
    assert body["combination_capability"]["available"] is False
    assert body["combination_capability"]["reason"]
    assert body["featurizer_version"]


def test_every_served_endpoint_reports_its_test_metrics(client):
    body = client.get("/api/v1/models/status").json()
    for endpoint in body["endpoints"]:
        assert endpoint["split_strategy"]
        assert endpoint["model_version"]
        # A model without an honest evaluation must not be presented as usable.
        assert endpoint["test_auprc"] is not None
        assert endpoint["test_auprc_baseline"] is not None


def test_reference_metadata_exposes_the_grade_vocabulary(client):
    body = client.get("/api/v1/reference/metadata").json()
    grades = {g["value"] for g in body["evidence_grades"]}
    assert "human_clinical" in grades
    assert "mechanistic_hypothesis" in grades
    assert "no_evidence" in grades


# --- drug resolution -----------------------------------------------------

def test_resolve_known_ingredient(client):
    response = client.post("/api/v1/drugs/resolve", json={"query": "warfarin"})
    assert response.status_code == 200
    body = response.json()
    ingredient = body.get("ingredient", body)
    assert ingredient["preferred_name"] == "Warfarin"
    assert ingredient["inchikey"]


def test_resolve_unknown_ingredient_returns_a_typed_error(client):
    response = client.post("/api/v1/drugs/resolve", json={"query": "zzzzz-not-a-drug"})
    assert response.status_code in {404, 422}
    body = response.json()
    assert body["code"]
    assert body["message"]


def test_resolve_rejects_an_empty_query(client):
    response = client.post("/api/v1/drugs/resolve", json={"query": ""})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_suggestions_are_served_offline(client):
    body = client.get("/api/v1/drugs/suggest?q=warf").json()
    assert body
    assert any("warfarin" in item["name"].lower() for item in body)


def test_identical_ingredients_are_refused_at_the_api(client):
    response = client.post(
        "/api/v1/analysis/start",
        json={"ingredient_a": "warfarin", "ingredient_b": "warfarin"},
    )
    assert response.status_code in {400, 409, 422}
    body = response.json()
    assert body["code"]
    # The refusal must explain itself rather than returning a bare error code.
    assert "distinct" in str(body).lower() or "identical" in str(body).lower()


def test_malformed_start_request_is_rejected(client):
    response = client.post("/api/v1/analysis/start", json={"ingredient_a": "warfarin"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_unknown_analysis_id_returns_404(client):
    response = client.get("/api/v1/analysis/an_does_not_exist")
    assert response.status_code == 404
    assert response.json()["code"] == "analysis_not_found"


# --- end to end ----------------------------------------------------------

@pytest.fixture(scope="module")
def completed_analysis(client):
    """Run one real assessment and reuse it across the assertions below."""
    response = client.post(
        "/api/v1/analysis/start",
        json={
            "ingredient_a": "warfarin",
            "ingredient_b": "ibuprofen",
            "dosage_form": "immediate-release tablet",
            "research_objective": "fixed-dose combination feasibility",
        },
    )
    assert response.status_code in {200, 202}
    analysis_id = response.json()["analysis_id"]

    deadline = time.time() + 300
    status = {}
    while time.time() < deadline:
        status = client.get(f"/api/v1/analysis/{analysis_id}").json()
        if status["status"] in {"completed", "failed"}:
            break
        time.sleep(1)
    assert status["status"] == "completed", status.get("error_message")
    return analysis_id


def test_workflow_completes_and_every_stage_is_accounted_for(client, completed_analysis):
    status = client.get(f"/api/v1/analysis/{completed_analysis}").json()
    assert status["progress_percent"] == 100
    assert status["stages"]
    for stage in status["stages"]:
        assert stage["status"] in {"completed", "skipped"}
        # A completed stage reports a real duration, not a placeholder.
        assert stage["duration_ms"] is not None


def test_result_contains_every_module(client, completed_analysis):
    result = client.get(f"/api/v1/analysis/{completed_analysis}/result").json()
    assert set(result["modules"]) >= {"therapeutic", "pk", "pd", "toxicity", "formulation"}
    assert result["assessment"]["dimensions"]
    assert result["provenance"]["platform_version"]


def test_source_availability_is_reported_rather_than_hidden(client, completed_analysis):
    """With external sources disabled the result must say so, not fake coverage."""
    result = client.get(f"/api/v1/analysis/{completed_analysis}/result").json()
    assert result["source_statuses"]
    statuses = {s["status"] for s in result["source_statuses"]}
    assert statuses <= {"ok", "empty", "unavailable", "disabled", "offline_fallback"}
    # Nothing may be silently substituted: every status is an explicit verdict.
    for entry in result["source_statuses"]:
        assert entry["source"]
        assert entry["records_returned"] >= 0


def test_every_finding_in_the_result_cites_evidence(client, completed_analysis):
    result = client.get(f"/api/v1/analysis/{completed_analysis}/result").json()
    for name, module in result["modules"].items():
        known = {e["id"] for e in module["evidence"]}
        for finding in module["findings"]:
            assert finding["evidence_ids"], f"{name}:{finding['id']} cites nothing"
            assert set(finding["evidence_ids"]) <= known, f"{name}:{finding['id']}"


def test_graph_is_informative_and_provenance_bearing(client, completed_analysis):
    graph = client.get(f"/api/v1/analysis/{completed_analysis}/graph").json()
    assert graph["statistics"]["n_nodes"] > 2
    assert graph["statistics"]["n_edges"] > 0
    assert graph["statistics"]["edges_by_evidence_grade"]
    for edge in graph["edges"]:
        assert edge["grade"]


def test_evidence_explorer_filters_work(client, completed_analysis):
    base = client.get(f"/api/v1/analysis/{completed_analysis}/evidence").json()
    assert base["total"] > 0
    experimental = client.get(
        f"/api/v1/analysis/{completed_analysis}/evidence?experimental_only=true"
    ).json()
    assert experimental["returned"] <= base["total"]
    for item in experimental["items"]:
        assert item["is_experimental"] is True

    combination = client.get(
        f"/api/v1/analysis/{completed_analysis}/evidence?combination_only=true"
    ).json()
    for item in combination["items"]:
        assert item["about_combination"] is True


def test_evidence_search_narrows_results(client, completed_analysis):
    hits = client.get(
        f"/api/v1/analysis/{completed_analysis}/evidence?search=bleeding"
    ).json()
    for item in hits["items"]:
        assert "bleeding" in (item["statement"] + (item["title"] or "")).lower()


def test_report_is_generated_with_sources_and_limits(client, completed_analysis):
    response = client.get(f"/api/v1/analysis/{completed_analysis}/report")
    assert response.status_code == 200
    markdown = response.text
    assert "# Drug Combination Research Assessment" in markdown
    assert "Warfarin" in markdown and "Ibuprofen" in markdown
    # The report must carry its scope limits and its references.
    assert "not" in markdown.lower() and "limitation" in markdown.lower()
    assert "Reference" in markdown or "reference" in markdown


def test_report_states_the_combination_evidence_position(client, completed_analysis):
    markdown = client.get(f"/api/v1/analysis/{completed_analysis}/report").text
    lowered = markdown.lower()
    assert "combination" in lowered
    # No merged pair-level score may appear anywhere in the document.
    for forbidden in ("combined toxicity score", "overall risk score", "pair risk score"):
        assert forbidden not in lowered


def test_dashboard_counts_the_completed_analysis(client, completed_analysis):
    body = client.get("/api/v1/dashboard").json()
    assert body["counts"]["completed_analyses"] >= 1
    assert any(
        row["analysis_id"] == completed_analysis for row in body["recent_analyses"]
    )


def test_analysis_history_lists_the_run(client, completed_analysis):
    rows = client.get("/api/v1/analysis").json()
    assert any(row["analysis_id"] == completed_analysis for row in rows)
