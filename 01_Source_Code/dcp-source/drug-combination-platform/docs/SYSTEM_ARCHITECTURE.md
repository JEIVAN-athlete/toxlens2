# SYSTEM_ARCHITECTURE.md

---

## 1. Shape of the system

```mermaid
flowchart TB
    subgraph Client["Frontend — React 18 + TypeScript + Vite"]
        UI1[Dashboard]
        UI2[New assessment]
        UI3[Progress workspace]
        UI4["Overview · PK · PD · Toxicity · Formulation"]
        UI5[Evidence graph — React Flow]
        UI6[Evidence explorer]
        UI7[Report]
    end

    subgraph API["Backend — FastAPI + Pydantic v2"]
        R1["/drugs/*"]
        R2["/analysis/*"]
        R3["/health · /models/status · /dashboard · /reference/metadata"]
    end

    subgraph WF["Orchestration — combination_workflow"]
        S1[1 Resolve identities]
        S2[2 Molecular information]
        S3[3 Therapeutic mechanisms]
        S4[4 Literature retrieval]
        S5[5 PK interactions]
        S6[6 PD interactions]
        S7[7 Toxicity evidence]
        S8[8 Formulation compatibility]
        S9[9 Evidence graph]
        S10[10 Report]
    end

    subgraph SVC["Services"]
        SV1[drug_normalization]
        SV2[therapeutic_analysis]
        SV3[pk_analysis]
        SV4[pd_analysis]
        SV5[toxicity_analysis]
        SV6[formulation_analysis]
        SV7[evidence_retrieval]
        SV8[knowledge_graph]
        SV9[report_generation]
    end

    subgraph ML["Predictive layer"]
        M1[featurizer — ECFP4 + 30 RDKit descriptors]
        M2[13 single-molecule endpoint models]
        M3[Platt calibration · applicability domain]
        M4(["no combination model — no labelled data"])
    end

    subgraph DATA["Stores"]
        D1[(SQLite / PostgreSQL)]
        D2[(Embedded graph / Neo4j)]
        D3[(Embedded vectors / Qdrant)]
        D4[Curated reference data — offline]
        D5[Processed datasets — Tox21 · ClinTox · SIDER]
    end

    subgraph EXT["External sources — optional"]
        E1[PubChem]
        E2[ChEMBL]
        E3[Europe PMC]
        E4[openFDA]
    end

    Client -->|"relative /api path"| API
    API --> WF
    WF --> SVC
    SV1 --> D4
    SV1 -.->|"when reachable"| E1 & E2
    SV7 -.->|"when reachable"| E3 & E4
    SV7 --> D3
    SV5 --> ML
    SV2 & SV3 & SV4 & SV5 & SV6 --> D4
    SV5 --> D5
    SV8 --> D2
    WF --> D1
    ML --> M1 --> M2 --> M3
```

## 2. The spine: one envelope per module

Every analysis module — therapeutic, PK, PD, toxicity, formulation — returns the
same `ModuleResult`:

```python
ModuleResult(
    module, display_name,
    findings,                  # each with a grade and non-empty evidence_ids
    evidence,                  # each with full provenance
    evidence_gaps,             # named absences, rendered as content
    recommended_investigations,
    detail,                    # module-specific structured payload
    inconclusive,              # the module says so itself
)
```

Two consequences follow from this being the only shape:

1. A module cannot report a conclusion without evidence behind it — `Finding`
   rejects an empty `evidence_ids` unless the grade is `NO_EVIDENCE`.
2. A module that found nothing still produces output: gaps and recommended
   experiments. Silence is never the result.

## 3. Evidence grading is the type system

`EvidenceGrade` is ordered, and aggregation uses `weakest()`:

```
HUMAN_CLINICAL → HUMAN_OBSERVATIONAL → ANIMAL_IN_VIVO → IN_VITRO
   → COMPUTATIONAL_PREDICTION → MECHANISTIC_HYPOTHESIS → NO_EVIDENCE
```

Nothing in the codebase upgrades a grade. A conclusion drawn from a clinical
finding and a hypothesis is graded as a hypothesis. This is what structurally
prevents the legacy project's central failure, where a hardcoded sentence was
presented with the same authority as a measurement.

`NO_EVIDENCE` is a grade rather than a null, so "we looked and found nothing"
is a first-class, displayable result.

## 4. Orchestration

`app/workflows/combination_workflow.py` runs the ten stages in order, each
wrapped so that:

- the stage's real duration is recorded in the stage log;
- a failure marks that stage `failed`, leaves the rest `skipped`, and persists
  the error — the analysis is retained as a failed record rather than vanishing;
- `progress_percent` is computed from stage **weights**, so the UI's progress
  reflects work done, not elapsed time.

Retrieval is weighted heaviest (22) because it is the slowest stage and the one
most often blocked by network conditions.

Assessment (`app/workflows/assessment.py`) then reduces the module outputs to
eight independent dimensions — therapeutic benefit, PK concern, PD concern,
individual toxicity, combination safety, formulation compatibility, evidence
quality, uncertainties — and a research-prioritisation label derived from
explicit rules, with the rule trace returned alongside it. There is no weighted
scoring and no aggregate number.

## 5. Degradation behaviour

The platform is built to be useful with no network at all, and to say so.

| Condition | Behaviour |
|---|---|
| PubChem / ChEMBL unreachable | Identity resolved from the offline curated catalogue; `source_statuses` records `unavailable` with the reason |
| Europe PMC unreachable | Retrieval returns zero records; the UI states that findings rest on curated data and models, and that this is a coverage limitation, not evidence of absence |
| No model artifacts | Endpoint predictions reported unavailable; evidence-based modules continue |
| Neo4j configured but down | Embedded graph store used; `/health` reports `backend: "embedded"` |
| Qdrant configured but down | Embedded vector index used; reported the same way |
| PDF renderer absent | Report endpoint returns a message naming the Markdown export |

The rule throughout: **an unavailable source is reported, never substituted.**

## 6. Why these technology choices

| Choice | Reason |
|---|---|
| FastAPI + Pydantic v2 | Request validation and the OpenAPI schema come from the same models the services use, so docs cannot drift from behaviour |
| Async SQLAlchemy 2 | One code path for SQLite and PostgreSQL; the backend is a configuration change |
| Embedded stores by default | The platform must run on a laptop with no servers; the external backends are adapters behind the same interface |
| TF-IDF + truncated SVD embeddings | A real dense semantic representation fitted on the indexed corpus, with no model download; swappable for sentence-transformers via one environment variable |
| BM25 + dense + RRF fusion | Lexical retrieval finds exact identifiers (`CYP2C9`, `NR-AR`), dense retrieval finds paraphrase; reciprocal-rank fusion needs no score calibration between them |
| Tree ensembles over GNN | Dataset size and reproducibility — see `MODEL_DOCUMENTATION.md` §2 |
| React Flow for the graph | Deterministic layout by node type, with per-edge styling by evidence grade |
| Recharts | Charts driven only by returned data; no decorative series |

## 7. Request lifecycle

```mermaid
sequenceDiagram
    participant R as Researcher
    participant F as Frontend
    participant A as API
    participant W as Workflow
    participant S as Services
    participant D as Stores

    R->>F: two ingredient names
    F->>A: POST /drugs/resolve (each)
    A->>S: resolve → normalise → check distinctness
    S-->>F: identities, salt/stereo caveats, source statuses
    R->>F: confirm and start
    F->>A: POST /analysis/start
    A->>D: persist queued analysis
    A-->>F: 202 + analysis id + stage plan
    A->>W: run in background
    loop each stage
        W->>S: execute
        S->>D: evidence + findings
        W->>D: stage status + duration
    end
    loop while running
        F->>A: GET /analysis/{id}
        A-->>F: real stage log + weighted progress
    end
    F->>A: GET result · graph · evidence · report
```

## 8. Module boundaries

Modules communicate only through typed contracts: `ResolvedIngredient` in,
`ModuleResult` out. No module reads another's internals, which is what allows
the toxicity module to be tested in isolation for the separation guarantee, and
what would allow a PK module backed by a licensed interaction database to be
dropped in without touching the rest of the system.

## 9. Where the LLM is — and is not

There is no LLM in the analysis path. The legacy project generated explanatory
prose with a local model, which is where unsourced claims entered the output.
Here, every sentence in a report is either (a) copied from an evidence record,
(b) assembled from structured module output by deterministic templates, or (c) a
named gap. An LLM could be added as a presentation layer over retrieved
evidence; it must not be the thing that supplies missing evidence.
