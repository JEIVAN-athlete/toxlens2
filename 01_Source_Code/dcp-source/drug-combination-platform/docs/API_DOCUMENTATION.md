# API_DOCUMENTATION.md

Base path `/api/v1`. Interactive schema at `/docs`, raw OpenAPI at
`/openapi.json` — both generated from the same Pydantic models the routes use,
so they cannot drift from the implementation.

All responses are JSON except the report endpoint, which returns Markdown or
PDF. Requests and responses are validated; an invalid request never reaches a
service.

---

## Error envelope

Every failure returns the same shape with an HTTP status that matches:

```json
{
  "code": "analysis_not_found",
  "message": "No analysis with id 'an_x'.",
  "detail": { "analysis_id": "an_x" },
  "request_id": null
}
```

| Code | Status | Meaning |
|---|---|---|
| `validation_error` | 422 | Request failed schema or model validation; `detail.errors` lists each problem |
| `invalid_smiles` | 422 | A structure could not be parsed by RDKit |
| `drug_not_resolved` | 404 | The ingredient was not found offline and external sources could not confirm it; `detail.suggestions` offers near matches |
| `duplicate_ingredients` | 422 | Both slots resolve to the same active moiety |
| `analysis_not_found` | 404 | Unknown analysis id |
| `analysis_failed` | 409 | The analysis exists but did not complete; the stage log says where it stopped |
| `model_unavailable` | 503 | A requested model artifact is not loaded |
| `external_source_unavailable` | 502 | A required upstream source could not be reached |
| `graph_unavailable` | 503 | The graph for this analysis could not be served |
| `internal_error` | 500 | Unhandled fault; the exception type is returned, the message only in development |

Optional gate: set `API_SHARED_SECRET` and every request must carry
`X-API-Key`. Unset, the API is open — appropriate for a workstation, not for a
shared deployment.

---

## System

### `GET /health`
Component status. Each store reports **which backend is actually serving it**,
so a fallback from Neo4j to the embedded store is visible rather than silent.

```json
{
  "status": "ok",
  "version": "1.0.0",
  "environment": "development",
  "checks": {
    "database":         { "status": "ok", "backend": "sqlite" },
    "graph_store":      { "status": "ok", "backend": "embedded" },
    "vector_store":     { "status": "ok", "backend": "embedded" },
    "external_sources": { "status": "enabled", "note": "Availability is determined per request…" }
  }
}
```

### `GET /models/status`
Served endpoints with their test metrics, the featuriser version, load errors,
the full training protocol, and:

```json
"combination_capability": {
  "available": false,
  "reason": "No drug-combination dataset is available to this build…"
}
```

### `GET /reference/metadata`
The controlled vocabularies the UI renders: evidence grades with their ranks,
source types, assessment dimensions, summary categories and rationale
categories. Fetch this rather than hardcoding the enums client-side.

### `GET /dashboard`
Platform identity and scope limits, analysis counts, recent analyses and pairs,
model status, evidence-index statistics.

---

## Drug resolution

### `POST /drugs/resolve`
```json
{ "query": "warfarin" }
```
Accepts a name, a synonym or a SMILES string. Returns the normalised identity:
preferred name, canonical SMILES, InChIKey, parent InChIKey (salt-stripped),
formula, weight, scaffold, 30 descriptors, therapeutic class, mechanism,
targets, pathways, indications, CYP and transporter roles, PD effect axes,
documented adverse effects, formulation properties, narrow-therapeutic-index
flag, plus `source_statuses` and `missing_information`.

A name that cannot be resolved returns 404 with suggestions — it is never
silently replaced by a near match.

### `POST /drugs/resolve-pair`
```json
{ "a": { "query": "warfarin" }, "b": { "query": "ibuprofen" } }
```
Resolves both and returns `distinct` plus a `conflict` message when the two
reduce to the same active moiety. Salt forms and stereoisomers of one parent are
reported as a conflict, because they are not two ingredients.

### `GET /drugs/suggest?q=warf&limit=12`
Offline autocomplete over the curated catalogue. Works with no network.

---

## Analysis

### `POST /analysis/start`
```json
{
  "ingredient_a": "warfarin",
  "ingredient_b": "ibuprofen",
  "therapeutic_area": null,
  "research_objective": "fixed-dose combination feasibility",
  "dosage_form": "immediate-release tablet",
  "additional_context": null
}
```
Returns `202 Accepted` with the analysis id and the stage plan. Work runs in the background; the
request does not block. Identical ingredients are refused here with an
explanation.

### `GET /analysis/{analysis_id}`
Live status. `progress_percent` is computed from the **weighted stage log**, not
a timer; each stage carries its real duration.

```json
{
  "analysis_id": "an_81e2…",
  "status": "running",
  "progress_percent": 25,
  "current_stage": "Retrieving scientific literature",
  "stages": [
    { "key": "resolve_identities", "label": "Resolving API identities",
      "weight": 8, "status": "completed", "duration_ms": 8514, "error": null }
  ]
}
```

Statuses: `queued`, `running`, `completed`, `failed`. Poll while queued or
running; the frontend stops polling on a terminal state.

### `GET /analysis/{analysis_id}/result`
The complete assessment: both resolved ingredients, all five modules
(`therapeutic`, `pk`, `pd`, `toxicity`, `formulation`), the assessment
dimensions and summary, retrieval statistics, per-source statuses, the stage log
and provenance (platform version, featuriser version, model versions, live
backends).

Each module carries `findings`, `evidence`, `evidence_gaps`,
`recommended_investigations`, `detail` and `inconclusive`. Every finding carries
a `grade` and non-empty `evidence_ids` pointing into that module's `evidence`.

### `GET /analysis/{analysis_id}/graph`
Nodes and relationships with statistics. Optional filters: `node_type`,
`min_grade`, `experimental_only`. Every edge carries `grade`, `grade_display`,
`is_experimental` and `evidence_ids`.

### `GET /analysis/{analysis_id}/evidence`
Filterable evidence list. Query parameters: `grade`, `source_type`,
`combination_only`, `experimental_only`, `search`, `limit`, `offset`. The
response includes `available_filters`, so the UI offers only values that exist
in this analysis.

### `GET /analysis/{analysis_id}/report?format=markdown|pdf`
Markdown by default. PDF requires `reportlab` on the server; when it is absent
the endpoint returns a message saying so and pointing at the Markdown export,
rather than returning a corrupt file.

### `GET /analysis?limit=&offset=&status=`
History, newest first, with per-row finding and evidence counts.

---

## Worked example

```bash
BASE=http://127.0.0.1:8000/api/v1

curl -s $BASE/health | jq .status

ID=$(curl -s -X POST $BASE/analysis/start \
  -H 'Content-Type: application/json' \
  -d '{"ingredient_a":"warfarin","ingredient_b":"ibuprofen",
       "dosage_form":"immediate-release tablet"}' | jq -r .analysis_id)

until [ "$(curl -s $BASE/analysis/$ID | jq -r .status)" = "completed" ]; do
  curl -s $BASE/analysis/$ID | jq -r '"\(.progress_percent)% \(.current_stage)"'
  sleep 2
done

curl -s $BASE/analysis/$ID/result | jq '.assessment.summary.label'
curl -s "$BASE/analysis/$ID/evidence?combination_only=true" | jq '.items[].statement'
curl -s $BASE/analysis/$ID/report -o report.md
```

`scripts/smoke_assessment.py` does the same thing and additionally asserts the
platform's invariants on the response.

---

## Conventions worth knowing

- **Absence is data.** An empty `findings` list with a populated `evidence_gaps`
  list is a meaningful result, not an error.
- **Grades never rise.** Aggregation takes the weakest grade of its inputs, so
  nothing in a response is graded above the evidence beneath it.
- **No pair-level score exists.** There is no field anywhere that merges
  individual-ingredient predictions into one number for the pair.
- **Source failures are reported per analysis** in `source_statuses`, with the
  reason and the record count. Nothing is substituted for an unreachable source.
