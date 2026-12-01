# DATABASE_SCHEMA.md

Two relational tables plus two optional external stores. The relational schema
is created automatically on startup (`init_database()`), so no migration step is
needed for a fresh install.

Engine is chosen from `DATABASE_URL`. The default is SQLite via `aiosqlite`,
which means the platform runs with no database server; PostgreSQL via `asyncpg`
is a configuration change, not a code change.

---

## `analyses`

One row per assessment. Defined in `backend/app/database/models.py`.

| Column | Type | Notes |
|---|---|---|
| `id` | `String(40)` PK | e.g. `an_81e288730a684cb2` |
| `created_at` / `updated_at` | `DateTime` | indexed on `created_at` |
| `completed_at` | `DateTime` null | set on terminal state |
| `status` | `String(24)` indexed | `queued` \| `running` \| `completed` \| `failed` |
| `progress_percent` | `Integer` | derived from the weighted stage log |
| `current_stage` | `String(80)` null | label of the stage in flight |
| `error_code` / `error_message` | `String(60)` / `Text` null | preserved on failure |
| `ingredient_a_query` / `ingredient_b_query` | `String(300)` | exactly what the researcher typed |
| `therapeutic_area`, `research_objective`, `dosage_form`, `additional_context` | `String`/`Text` null | recorded, never treated as evidence |
| `ingredient_a_name` / `ingredient_b_name` | `String(300)` null | resolved preferred names |
| `ingredient_a` / `ingredient_b` | `JSON` null | full resolved identity |
| `modules` | `JSON` null | the five module results |
| `assessment` | `JSON` null | dimensions, summary, conflicts |
| `graph` | `JSON` null | nodes, edges, statistics |
| `retrieval` | `JSON` null | queries run and index statistics |
| `source_statuses` | `JSON` null | per-source availability for this run |
| `stage_log` | `JSON` null | stage, status, duration, error |
| `platform_version` | `String(32)` | |
| `featurizer_version` | `String(40)` null | ties the row to a feature definition |
| `model_versions` | `JSON` null | endpoint → model version actually used |
| `graph_backend` / `vector_backend` | `String(32)` null | which backend served this run |

### Why module output is stored as JSON

The module results are versioned documents, not relational facts: their shape
evolves with the science, and they are always read whole, for one analysis. Three
columns carry the keys that are actually queried — `status`, `created_at` and the
ingredient names — and those are indexed. The provenance columns are flat and
typed because reproducibility questions ("which model version produced this?")
must be answerable without parsing a blob.

---

## `evidence_items`

Evidence is extracted from the JSON into rows so the Evidence Explorer can
filter server-side.

| Column | Type | Notes |
|---|---|---|
| `id` | `Integer` PK autoincrement | |
| `analysis_id` | FK → `analyses.id` `ON DELETE CASCADE` | indexed |
| `evidence_id` | `String(80)` | id used inside the analysis, e.g. `cur-cddc2dba82` |
| `statement` | `Text` | the claim in neutral wording |
| `grade` | `String(40)` indexed | the evidence grade |
| `is_experimental` | `Boolean` | true only for measured grades |
| `about_combination` | `Boolean` indexed | **true only if the source studied the pair together** |
| `source_type` | `String(40)` indexed | `pubmed`, `europe_pmc`, `curated_reference`, `model_prediction`, … |
| `source_name` | `String(200)` | |
| `identifier` | `String(200)` null | PMID, CID, assay name |
| `url` | `String(600)` null | |
| `title` | `Text` null | |
| `publication_date` | `String(20)` null | as stated by the source |
| `study_type` | `String(300)` null | |
| `experimental_model` | `String(300)` null | assay, species or population |
| `direction` | `String(30)` null | increase / decrease / no_change / unclear |
| `quantitative_effect` | `String(300)` null | **only when a source states it** |
| `relevance` | `Float` null | retrieval score |
| `dose_context` | `JSON` null | dose, concentration, route, duration |
| `limitations` | `JSON` null | caveats carried from the source |
| `tags` | `JSON` null | filter tags |

`about_combination` is the column that keeps the central separation enforceable
at the data layer: the combination section of a report is built by selecting on
it, so individual-ingredient evidence cannot leak in.

---

## Graph store

`GRAPH_BACKEND=embedded` (default) holds the analysis graph in the `graph` JSON
column and traverses it in process with NetworkX. `GRAPH_BACKEND=neo4j` with
`NEO4J_URI` set mirrors the same model into Neo4j:

```
(:Entity {analysis_id, node_id, node_type, label, properties, evidence_ids})
  -[:RELATION {edge_id, edge_type, label, grade, evidence_ids, properties}]->
(:Entity)
```

Node types: `ActiveIngredient`, `ChemicalStructure`, `TherapeuticTarget`,
`BiologicalPathway`, `Enzyme`, `Transporter`, `Mechanism`, `Interaction`,
`AdverseEffect`, `ToxicityEndpoint`, `Formulation`, `CompatibilityFinding`,
`Study`, `EvidenceSource`, `DoseContext`.

Relationship types include `ACTS_ON`, `INHIBITS`, `INDUCES`,
`IS_METABOLISED_BY`, `MAY_ALTER_EXPOSURE_OF`,
`HAS_REPORTED_COMBINATION_EFFECT`, `ASSOCIATED_WITH`, `PARTICIPATES_IN`,
`PREDICTED_FOR_ENDPOINT`, `HAS_COMPATIBILITY_FINDING`, `HAS_STRUCTURE`.

Every relationship carries its evidence grade and evidence ids. If Neo4j is
configured but unreachable, the platform falls back to the embedded store and
reports `graph_store.backend = "embedded"` on `/health` — it does not pretend to
be running on Neo4j.

---

## Vector store

`VECTOR_BACKEND=embedded` keeps chunk embeddings in a NumPy matrix with exact
cosine search. `VECTOR_BACKEND=qdrant` with `QDRANT_URL` set writes to a Qdrant
collection (`QDRANT_COLLECTION`, cosine distance). Same fallback-and-report rule
as the graph store.

---

## Retention and deletion

Analyses are kept indefinitely; there is no scheduled purge. Deleting an
analysis row cascades to its evidence rows. The SQLite file lives under
`DATA_DIR` (`./data/platform.db` by default) and is excluded from version
control.
