# Drug Combination Discovery and Evidence-Based Risk Assessment

Complete technical and user-facing documentation of what is implemented.

Nothing in this document describes a planned feature. Where something is absent
or limited, it is listed as such here and in `IMPLEMENTATION_STATUS.md`.

**Version** 1.0.0 · **Built on** the audited ToxLens project (`docs/PROJECT_AUDIT.md`)

---

## Contents

1. [Project overview](#1-project-overview)
2. [Revised problem statement](#2-revised-problem-statement)
3. [Objectives](#3-objectives)
4. [Target users](#4-target-users)
5. [System scope](#5-system-scope)
6. [Architecture](#6-architecture)
7. [Architecture diagram](#7-architecture-diagram)
8. [End-to-end workflow](#8-end-to-end-workflow)
9. [The modules](#9-the-modules)
10. [ToxLens reuse and modifications](#10-toxlens-reuse-and-modifications)
11. [Drug normalisation](#11-drug-normalisation)
12. [Dataset sources and licences](#12-dataset-sources-and-licences)
13. [Dataset preprocessing](#13-dataset-preprocessing)
14. [ML architecture](#14-ml-architecture)
15. [Training methodology](#15-training-methodology)
16. [Train/validation/test split](#16-trainvalidationtest-split)
17. [Model evaluation results](#17-model-evaluation-results)
18. [Limitations of the predictive models](#18-limitations-of-the-predictive-models)
19. [PK analysis](#19-pk-analysis)
20. [PD analysis](#20-pd-analysis)
21. [Toxicity analysis](#21-toxicity-analysis)
22. [Formulation assessment](#22-formulation-assessment)
23. [Evidence retrieval and RAG](#23-evidence-retrieval-and-rag)
24. [Knowledge graph](#24-knowledge-graph)
25. [Database schema](#25-database-schema)
26. [API endpoints](#26-api-endpoints)
27. [Frontend pages](#27-frontend-pages)
28. [Backend architecture](#28-backend-architecture)
29. [Installation](#29-installation)
30. [Environment variables](#30-environment-variables)
31. [Database setup](#31-database-setup)
32. [Model training](#32-model-training)
33. [Running the application](#33-running-the-application)
34. [Testing](#34-testing)
35. [Sample workflow](#35-sample-workflow)
36. [Sample output](#36-sample-output)
37. [Limitations](#37-limitations)
38. [Future improvements](#38-future-improvements)
39. [References and acknowledgements](#39-references-and-acknowledgements)

---

## 1. Project overview

An evidence-driven decision-support platform for pharmaceutical R&D. It takes
two proposed active pharmaceutical ingredients (APIs) and produces a structured
research assessment of their therapeutic complementarity, pharmacokinetic and
pharmacodynamic interaction potential, individual and combination-specific
toxicity evidence, and formulation compatibility — stating the evidence grade
behind every finding and naming what is missing.

The design principle, from which most other decisions follow: **a statement's
strength must be visible in its type, not implied by its formatting.** Every
scientific claim the system emits is an evidence item carrying a required,
ordered grade, and aggregation always takes the weakest grade of its inputs. A
mechanistic hypothesis can therefore never acquire the authority of a clinical
finding anywhere in the pipeline or the interface.

At a glance:

| | |
|---|---|
| Backend | ~11,700 lines of application Python plus ~1,350 lines of tests (FastAPI, Pydantic v2, async SQLAlchemy 2, RDKit, scikit-learn, XGBoost) |
| Frontend | ~5,100 lines of application TypeScript plus ~350 lines of tests (React 18, Vite 6, Tailwind, React Flow, Recharts, TanStack Query) |
| Tests | 110 backend tests, 23 frontend tests, all passing |
| Models | 13 single-molecule endpoint models, scaffold-split, calibrated |
| Combination models | **none** — no combination-labelled data exists; see §18 |
| External services required | none; PostgreSQL, Neo4j and Qdrant are optional adapters |

## 2. Revised problem statement

Combining two APIs into one dosage form can offer complementary therapeutic
effects, better adherence or a simpler regimen. Before development starts a team
must know whether the ingredients interact beneficially or adversely, whether
one alters the other's pharmacokinetics or pharmacodynamics, whether the
combination introduces additional toxicity, and whether the two can be
formulated together at all.

That information is scattered across publications, drug databases, toxicology
datasets and regulatory documents, and it is frequently incomplete or
contradictory. Assembling it by hand is slow, and the main failure mode of
automating it is worse than slow: a system that fills gaps with plausible
language produces confident answers that are not supported by anything.

This platform assembles the available evidence, grades it, and reports the gaps
as findings in their own right.

**It is a pharmaceutical R&D decision-support system. It is not a prescription
interaction checker and not an automatic drug invention system.** It does not
declare a combination safe or effective, does not replace laboratory testing,
and carries no clinical or regulatory approval.

## 3. Objectives

1. Normalise two proposed APIs to unambiguous chemical identities, including
   salt and stereochemical form.
2. Assemble what is known about each ingredient from available sources, keeping
   provenance on every fact.
3. Assess therapeutic complementarity, PK interaction potential, PD interaction
   potential, individual toxicity, combination-specific toxicity and formulation
   compatibility — each as a separate dimension.
4. Grade every finding by how it is known, and never let a conclusion outrank
   its evidence.
5. Report missing evidence explicitly, with the experiments that would close
   each gap.
6. Keep individual-ingredient evidence and pair-level evidence structurally
   separate.
7. Make every conclusion traceable to a source, a dataset record or a named
   model version.
8. Remain useful, and honest, when external sources are unreachable.

## 4. Target users

Formulation scientists and pre-formulation teams scoping a fixed-dose
combination; PK/PD and DMPK scientists screening interaction risk; computational
and regulatory toxicologists assembling evidence dossiers; R&D portfolio
reviewers triaging combination proposals.

The interface assumes domain literacy — it shows MedDRA system-organ classes,
CYP roles and AUPRC against base rate rather than simplifying them away — but it
never assumes the reader will go to the code to find out how a number was
produced.

## 5. System scope

**In scope:** identity resolution and normalisation; molecular descriptor
computation; therapeutic rationale categorisation; CYP and transporter route
analysis; PD target, pathway and effect-axis overlap; per-endpoint toxicity
prediction for single molecules; documented adverse-effect profiles; structural
alerts; formulation property comparison and study-programme recommendations;
literature retrieval with hybrid search; evidence graph construction; report
generation; persistence and history.

**Out of scope, deliberately:** clinical advice or dosing; regulatory
submissions; combination-effect prediction (no labelled data — §18); de-novo
molecule generation; replacing experimental compatibility, stability or
interaction studies.

## 6. Architecture

Modular service architecture behind a typed API. Full detail, including the
rationale for each technology choice, is in `docs/SYSTEM_ARCHITECTURE.md`.

```
frontend/              React + TypeScript SPA, calls a relative /api path
backend/app/
  api/routes/          drugs · analysis · system
  core/                config · errors · logging · evidence vocabulary
  data/                curated offline reference data
  database/            async engine, ORM models
  ml/                  featurizer · splitting · training · evaluation · inference
  services/            one package per analysis module, plus retrieval, graph, reports
  workflows/           stage orchestration and the assessment reducer
datasets/              raw · processed · manifests
model_artifacts/        checkpoints · metadata · evaluation
docs/                  this documentation set
legacy_archive/        the uploaded ToxLens project, verbatim
scripts/               setup · train · run · test · smoke
```

Every module exchanges exactly two types: `ResolvedIngredient` in,
`ModuleResult` out. No module reads another's internals.

## 7. Architecture diagram

```mermaid
flowchart LR
    R([Researcher]) --> FE[React SPA]
    FE -->|/api/v1| API[FastAPI]
    API --> WF[combination_workflow\n10 weighted stages]

    WF --> N[drug_normalization]
    WF --> T[therapeutic_analysis]
    WF --> PK[pk_analysis]
    WF --> PD[pd_analysis]
    WF --> TX[toxicity_analysis]
    WF --> FM[formulation_analysis]
    WF --> RT[evidence_retrieval]
    WF --> KG[knowledge_graph]
    WF --> RP[report_generation]

    N --> REF[(curated reference data)]
    N -.-> PC[PubChem] & CH[ChEMBL]
    RT -.-> EP[Europe PMC] & FDA[openFDA]
    RT --> VS[(vector store\nembedded or Qdrant)]
    TX --> ML[13 endpoint models\nECFP4 + descriptors\nPlatt calibrated]
    TX --> DS[(Tox21 · ClinTox · SIDER)]
    KG --> GS[(graph store\nembedded or Neo4j)]
    WF --> DB[(SQLite or PostgreSQL)]

    ML -. "no combination model:\nno labelled data" .-> X[ ]
    style X fill:none,stroke:none
```

## 8. End-to-end workflow

| # | Stage | Weight | What it does |
|---|---|---|---|
| 1 | Resolve identities | 8 | Names/SMILES → canonical structure, InChIKey, parent moiety, form caveats; distinctness check |
| 2 | Molecular information | 7 | 30 RDKit descriptors, scaffold, functional groups; catalogue facts with provenance |
| 3 | Therapeutic mechanisms | 10 | Shared indications, targets, pathways; rationale categorisation |
| 4 | Literature retrieval | 22 | Query planning, fetch, chunk, embed, BM25 + dense search, RRF fusion, rerank |
| 5 | PK interactions | 10 | CYP/transporter routes, directional inhibition/induction, shared clearance |
| 6 | PD interactions | 10 | Target and pathway relationships, shared effect axes, documented pair effects |
| 7 | Toxicity evidence | 13 | Per-ingredient endpoint predictions and documented ADRs; pair-level evidence separately |
| 8 | Formulation compatibility | 8 | Physicochemical comparison, incompatibility risks, study programme |
| 9 | Evidence graph | 6 | Nodes and relationships with provenance per edge |
| 10 | Report | 6 | Markdown assembly with references |

Stage weights drive `progress_percent`, so progress reflects work rather than
elapsed time. A failed stage is recorded with its error; later stages are marked
skipped and the analysis is retained as a failed record.

## 9. The modules

### A — Candidate input
Two ingredients plus optional therapeutic area, research objective, dosage form
and free-text context. Validation, synonym resolution, structure identification,
salt/isomer handling and duplicate prevention. The normalised identities are
shown for confirmation before the assessment runs.

### B — Drug and chemical intelligence
Structure, SMILES, formula, weight, 30 descriptors, scaffold; targets, pathways,
mechanism of action, CYP roles, transporters, indications, documented adverse
effects, formulation properties. Offline from the curated reference table;
enriched from PubChem and ChEMBL when reachable. Every fact keeps its source,
and anything unavailable is listed in `missing_information`.

### C — Therapeutic complementarity
Categorises the rationale as *experimentally demonstrated*, *clinically
reported*, *preclinical*, *mechanistic hypothesis* or *unsupported theoretical
possibility*. Distinct mechanisms are explicitly **not** treated as evidence of
benefit. No synergy claim is made without a combination experiment analysed
against an additivity reference model, and the module says so in those terms.

### D — Pharmacokinetics
Substrate, inhibitor and inducer roles per CYP enzyme and transporter;
directional perpetrator→victim relationships with the FDA's qualitative
strength classification; shared clearance routes. Narrow-therapeutic-index
ingredients and prodrugs dependent on a route for activation are flagged,
because the clinical consequence differs. **No exposure ratio is ever estimated**
— a quantitative effect appears only when a source states it.

### E — Pharmacodynamics
Shared and opposing targets, shared pathways, and shared effect axes (bleeding
risk, QT prolongation, CNS depression, nephrotoxicity, hepatotoxicity,
hyperkalaemia, hypoglycaemia, hypotension, GI mucosal injury, seizure threshold,
myopathy and others). An overlap is reported as a question requiring evidence;
documented pair effects are reported at the grade of the source that documents
them.

### F — Toxicity and safety
Three separate sections by construction: ingredient A's individual evidence,
ingredient B's individual evidence, and combination-specific evidence populated
only from pair-level sources. Where none exists: *"Combination-specific toxicity
has not been established from the available evidence."* Overlapping single-agent
liabilities are shown as a prioritisation aid, clearly distinguished from a
prediction about the pair. **No code path merges individual predictions into a
pair-level score**; a test asserts this on the serialised output.

### G — Formulation compatibility
Physicochemical comparison (solubility class, logP, ionisation, photosensitivity,
moisture and temperature sensitivity where recorded), known incompatibility
risks, and — where no compatibility or stability study was found — the
pre-formulation and stability programme that would be needed. Computed estimates
are labelled as computed; compatibility is never inferred from their absence.

### H — Evidence retrieval and RAG
Query planning per ingredient and for the pair; fetch from Europe PMC and
openFDA when reachable; cleaning, chunking (90-word windows, 25-word overlap),
embedding, BM25 lexical index, dense cosine search, reciprocal-rank fusion,
feature-based reranking; retrieved evidence passed to the modules. Respects rate
limits, sends an identifying User-Agent, caches responses, and **invents no
citations**: an unreachable source is recorded as unavailable.

### I — Knowledge graph
15 node types and 11 relationship types built from the modules' own findings.
Every relationship carries its evidence grade and evidence ids. Interactive in
the frontend with zoom, pan, selection, grade filtering and a provenance panel.
When there are no relationships, the graph says so rather than drawing two
disconnected ingredient nodes.

## 10. ToxLens reuse and modifications

Full audit: `docs/PROJECT_AUDIT.md`. Summary:

| Legacy component | Disposition |
|---|---|
| Tox21 / ClinTox / SIDER / BBBP CSVs | **Kept.** Re-derived per endpoint with missing labels preserved |
| Morgan fingerprint generation | **Refactored** into one shared featuriser used by training and serving |
| SMARTS functional-group detection | **Refactored and relabelled** as a structural-alert signal, graded computational |
| `ToxicityGNN` + checkpoint | **Archived, not served.** Trained on an invalid merged label; shapes verified from the checkpoint |
| `prepare_dataset.py` merge | **Removed.** Merged 12 assays + a clinical outcome + ADR reports into one label and read blanks as negatives |
| `predict.py` interaction rule | **Removed.** `TOXIC+TOXIC → HIGH RISK` over two independent single-molecule predictions |
| `utils/reasoning.py` | **Removed.** Generated prose with no source |
| Flask backend | **Replaced** by modular FastAPI services |
| Static frontend | **Replaced** by the React/TypeScript application |

Twelve defects were identified and each is addressed structurally rather than by
convention — see `PROJECT_AUDIT.md` §4 for the list and
`SYSTEM_ARCHITECTURE.md` §3 for the mechanism.

## 11. Drug normalisation

Input may be a name, a synonym or a SMILES string; a heuristic prevents a name
being parsed as a structure. Names are normalised (case, punctuation, salt-word
stripping) and matched against the offline catalogue, then enriched from PubChem
and ChEMBL when reachable.

Structure handling computes canonical SMILES, InChI, InChIKey, formula, weight,
Bemis–Murcko scaffold, and the **parent moiety** — the largest covalent fragment
after neutralisation. The parent InChIKey is what makes salt forms comparable:
aspirin and aspirin sodium reduce to the same parent and are refused as a
"combination", while the salt difference is carried into the formulation
assessment because it changes dissolution and stability. Undefined stereocentres
are counted and reported.

An unresolvable name returns 404 with near-match suggestions. It is never
silently replaced.

## 12. Dataset sources and licences

| Dataset | Licence | Role |
|---|---|---|
| Tox21 (MoleculeNet) | Public domain (US Government work); MIT distribution | 12 modelled endpoints |
| ClinTox (MoleculeNet) | MIT | 1 modelled endpoint |
| SIDER 4.1 (MoleculeNet) | **CC BY-NC-SA 4.0 — non-commercial** | Adverse-effect evidence only |
| BBBP (MoleculeNet) | MIT | Provenance only; not a toxicity endpoint |

SIDER's non-commercial restriction is recorded in the manifest and on every
piece of evidence derived from it. Full detail: `docs/DATASET_DOCUMENTATION.md`.

## 13. Dataset preprocessing

8,799 unique molecules across 2,655 scaffolds; 12 unparseable SMILES dropped and
counted; 19 duplicate structures collapsed with max-aggregation. Missing labels
stay missing and are masked per endpoint. Endpoints are never merged. SIDER is
evidence, not a target. No class rebalancing, so the base rate is preserved.

## 14. ML architecture

Thirteen single-molecule binary classifiers. Features: ECFP4 (radius 2, 2,048
bits) concatenated with 30 RDKit descriptors; featuriser version
`b9137fc247af1301`, checked at load time. Candidates per endpoint: L2 logistic
regression, random forest, XGBoost. Tree ensembles rather than a GNN — the
reasoning is in `docs/MODEL_DOCUMENTATION.md` §2.

## 15. Training methodology

Validation AUPRC selects the model; Platt scaling calibrates on validation; the
operating threshold maximises validation MCC per endpoint; the test set is read
exactly once, after all selection. Class weights handle imbalance. Seed 42
throughout. Applicability domain is the 5th percentile of validation
max-Tanimoto similarity to the training set.

## 16. Train/validation/test split

Bemis–Murcko scaffold split, 70/15/15, deterministic given the seed. Verified
scaffold overlap between folds is zero in every direction, recorded per endpoint
and asserted by the test suite.

## 17. Model evaluation results

| Endpoint | Model | Test n | Pos | Base rate | AUPRC | Lift | AUROC | MCC | ECE |
|---|---|---|---|---|---|---|---|---|---|
| CT_TOX | XGBoost | 219 | 25 | 0.114 | 0.606 | 5.3× | 0.893 | 0.454 | 0.039 |
| NR-AhR | Random forest | 981 | 162 | 0.165 | 0.563 | 3.4× | 0.838 | 0.408 | 0.018 |
| SR-MMP | XGBoost | 870 | 163 | 0.187 | 0.537 | 2.9× | 0.837 | 0.450 | 0.022 |
| NR-ER | Random forest | 928 | 131 | 0.141 | 0.527 | 3.7× | 0.772 | 0.354 | 0.024 |
| NR-ER-LBD | Random forest | 1,042 | 48 | 0.046 | 0.459 | 10.0× | 0.839 | 0.512 | 0.006 |
| SR-ARE | Random forest | 874 | 196 | 0.224 | 0.443 | 2.0× | 0.728 | 0.296 | 0.017 |
| NR-AR-LBD | Random forest | 1,012 | 36 | 0.036 | 0.416 | 11.7× | 0.770 | 0.499 | 0.008 |
| NR-AR | Random forest | 1,088 | 47 | 0.043 | 0.403 | 9.3× | 0.786 | 0.500 | 0.009 |
| NR-PPAR-gamma | Random forest | 966 | 40 | 0.041 | 0.347 | 8.4× | 0.796 | 0.301 | 0.020 |
| SR-p53 | Random forest | 1,015 | 118 | 0.116 | 0.322 | 2.8× | 0.763 | 0.255 | 0.030 |
| NR-Aromatase | Random forest | 872 | 76 | 0.087 | 0.316 | 3.6× | 0.770 | 0.254 | 0.016 |
| SR-HSE | Random forest | 968 | 86 | 0.089 | 0.281 | 3.2× | 0.733 | 0.220 | 0.031 |
| SR-ATAD5 | XGBoost | 1,059 | 54 | 0.051 | 0.138 | 2.7× | 0.684 | 0.156 | 0.011 |

13 trained, 0 skipped. These are mid-range Tox21 results, which is what a
scaffold split produces; published AUROCs above 0.9 are generally random-split
numbers and are not comparable. SR-ATAD5 is weak and is reported rather than
dropped. Calibration error after Platt scaling is 0.006–0.039.

## 18. Limitations of the predictive models

- **No combination model exists.** No combination-labelled dataset is present or
  reachable, so every model describes single molecules.
  `/api/v1/models/status` reports this, the UI displays it, and the toxicity
  module refuses to fill the pair-level section from individual predictions.
- A prediction speaks to **one in-vitro endpoint**, not to clinical toxicity.
- Predictions carry no dose, exposure or duration.
- Out-of-domain predictions are flagged, not suppressed.
- A compound present in an endpoint's training data returns a recalled
  measurement, labelled as such, not a prediction.
- Model confidence measures agreement with the training distribution. It is not
  a measure of scientific evidence quality, and the API says so with every
  prediction.

## 19. PK analysis

See §9-D. Implemented from the curated reference table of FDA-classified CYP
substrate/inhibitor/inducer roles and transporter roles, plus retrieved
literature when available. Reports shared clearance routes, directional exposure
relationships, and — explicitly — that no quantitative exposure change was
available when none was found.

## 20. PD analysis

See §9-E. Target and pathway relationships plus shared effect axes. Overlap is a
hypothesis; documented pair effects are graded by their source. The warfarin +
ibuprofen pair, for instance, yields a `HUMAN_CLINICAL`-grade documented
combined effect alongside a `MECHANISTIC_HYPOTHESIS`-grade shared-axis finding —
both shown, separately graded.

## 21. Toxicity analysis

See §9-F. The separation between individual and combination evidence is enforced
at three layers: the module's output shape, the `about_combination` database
column used to build the combination section, and the UI's layout. Six tests
cover it.

## 22. Formulation assessment

See §9-G. Honest by construction: with no compatibility study in evidence, the
module produces a study programme instead of a compatibility verdict.

## 23. Evidence retrieval and RAG

See §9-H. Embeddings default to a locally fitted TF-IDF + truncated-SVD
projection (256 dimensions) — a genuine dense representation that needs no model
download — and can be switched to sentence-transformers with one environment
variable. The vector index is embedded by default and can be switched to Qdrant.
Which is live is reported on `/health` and in each analysis's provenance.

## 24. Knowledge graph

See §9-I. Embedded NetworkX-backed store by default, Neo4j optional. 15 node
types, 11 relationship types, provenance on every edge. For warfarin +
ibuprofen the graph holds 34 nodes and 37 relationships across 11 node types.

## 25. Database schema

Two tables — `analyses` and `evidence_items` — plus the optional graph and
vector stores. Full column-level detail and the reasoning behind the JSON
columns: `docs/DATABASE_SCHEMA.md`.

## 26. API endpoints

```
GET  /api/v1/health                               component and backend status
GET  /api/v1/models/status                        endpoints, metrics, combination capability
GET  /api/v1/reference/metadata                   controlled vocabularies
GET  /api/v1/dashboard                            counts, recent analyses, model status
POST /api/v1/drugs/resolve                        name or SMILES → normalised identity
POST /api/v1/drugs/resolve-pair                   resolve both and check distinctness
GET  /api/v1/drugs/suggest?q=                     offline autocomplete
POST /api/v1/analysis/start                       202 + analysis id + stage plan
GET  /api/v1/analysis                             history
GET  /api/v1/analysis/{id}                        live status and stage log
GET  /api/v1/analysis/{id}/result                 complete assessment
GET  /api/v1/analysis/{id}/graph                  nodes, edges, statistics
GET  /api/v1/analysis/{id}/evidence               filterable evidence
GET  /api/v1/analysis/{id}/report?format=         Markdown or PDF
```

Request/response shapes, the error envelope and a worked example:
`docs/API_DOCUMENTATION.md`. Interactive schema at `/docs`.

## 27. Frontend pages

| Route | Page | Content |
|---|---|---|
| `/` | Dashboard | Counts, recent assessments, model availability, scope limits, health |
| `/new` | New assessment | Autocomplete, per-ingredient resolution with form caveats, duplicate refusal, optional context |
| `/analyses` | History | Sortable table with outcome labels and counts |
| `/analyses/:id` | Progress / workspace | Real stage log while running; tabbed sections when complete |
| `…/` | Overview | Outcome label with rule trace, eight dimensions, coverage, conflicts, both ingredients, execution trace |
| `…/pk` | PK | Route diagram with shared routes highlighted, findings, gaps |
| `…/pd` | PD | Shared targets/pathways/effect axes, findings, gaps |
| `…/toxicity` | Toxicity | Combination section first, overlapping liabilities, per-ingredient panels with endpoint charts |
| `…/formulation` | Formulation | Property comparison, findings, required studies |
| `…/graph` | Evidence graph | React Flow graph, grade filters, provenance panel, type/relationship charts |
| `…/evidence` | Evidence explorer | Filter by grade, source, combination-specific, experimental; full record detail |
| `…/report` | Report | Rendered Markdown, Markdown and PDF export |
| `/models` | Models & data | Per-endpoint metrics against base rate, protocol, environment, how to read the numbers |

Design: deep-navy foundation, white and neutral surfaces, a single teal accent,
and green/amber/red reserved strictly for evidence semantics. Surfaces are
defined by 1px borders rather than shadows; IBM Plex Sans with Plex Mono for
identifiers. No chart in the application is driven by anything other than
returned data.

## 28. Backend architecture

FastAPI with a lifespan that initialises the database, loads the predictor
lazily and opens one shared HTTP client. All errors leave through one typed
envelope; `debug` is refused in production. Structured logging with optional
JSON output. Background execution for analyses with per-stage persistence, so a
restart leaves a failed analysis legible rather than missing.

## 29. Installation

Requirements: Python 3.11+ (3.13 used here), Node 20+ for the frontend. No
database server needed.

```bash
git clone <repository>
cd drug-combination-platform
scripts/setup.sh            # dependencies, .env, derived datasets, npm install
```

Manual equivalent:

```bash
pip install -r backend/requirements-dev.txt
cp .env.example .env
cd backend && python -m app.ml.datasets.build && cd ..
cd frontend && npm install && cd ..
```

Docker:

```bash
docker compose up --build              # backend :8000, frontend :8080
docker compose --profile full up       # adds PostgreSQL, Neo4j, Qdrant
```

## 30. Environment variables

Every variable, with its default and effect, is documented in `.env.example`.
The ones that change behaviour most:

| Variable | Default | Effect |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` refuses `DEBUG=true` |
| `DATABASE_URL` | SQLite under `DATA_DIR` | `postgresql+asyncpg://…` for PostgreSQL |
| `GRAPH_BACKEND` | `embedded` | `neo4j` with `NEO4J_URI` |
| `VECTOR_BACKEND` | `embedded` | `qdrant` with `QDRANT_URL` |
| `EMBEDDING_PROVIDER` | `local_tfidf_svd` | `sentence_transformers` |
| `ENABLE_EXTERNAL_SOURCES` | `true` | `false` runs fully offline without retry delays |
| `EXTERNAL_USER_AGENT` | placeholder | **Set a real contact** — NCBI and EBI ask for one |
| `API_SHARED_SECRET` | unset | When set, requires `X-API-Key` |

No credential has a non-empty default.

## 31. Database setup

Nothing to do for SQLite: tables are created on startup under `DATA_DIR`. For
PostgreSQL, create the database, install `asyncpg`, set `DATABASE_URL`, and
start — the schema is created the same way.

## 32. Model training

```bash
scripts/train.sh
# or
cd backend
python -m app.ml.datasets.build
python -m app.ml.training.train
```

Takes under a minute on two CPU cores. Writes `model_artifacts/checkpoints/`,
`metadata/` and `evaluation/summary.json`, which is what the models page
displays. Retraining overwrites the artifacts; they are versioned with the code
so a past report stays reproducible.

## 33. Running the application

```bash
scripts/run_dev.sh                     # backend :8000 + frontend :5173
```

Separately:

```bash
cd backend && uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

Production build: `cd frontend && npm run build` produces `dist/`, served by
nginx in the Docker image with `/api` proxied to the backend, so the bundle
contains no hostname.

## 34. Testing

```bash
scripts/test.sh            # everything
cd backend && pytest       # 110 backend tests
cd frontend && npm test    # 23 frontend tests
```

| Suite | Covers |
|---|---|
| `test_evidence_vocabulary.py` | Grade ordering, weakest-grade aggregation, unsourced findings refused |
| `test_resolver.py` | Name vs SMILES, salt annotation, offline resolution, duplicate and salt-form refusal |
| `test_ml_pipeline.py` | Featurisation determinism, scaffold-split integrity, metric behaviour under imbalance, applicability domain |
| `test_module_separation.py` | Individual vs combination separation, no pair-level score, no invented exposure ratios, objective not treated as evidence |
| `test_graph_retrieval_assessment.py` | Graph informativeness and provenance, BM25 ranking, dimension grading, rule-derived labels |
| `test_reproducibility.py` | Identical repeated predictions, canonicalisation, protocol declarations |
| `test_api.py` | Every endpoint, the error envelope, and a **full end-to-end assessment** with invariant checks |
| `test_dataset_integrity.py` | Separate endpoints, missing labels preserved, deduplication, licences recorded |
| Frontend | Grade presentation, API error handling, component states including empty graph and empty chart |

`scripts/smoke_assessment.py` runs a real assessment against a live server and
asserts the invariants on the response.

## 35. Sample workflow

```bash
cd backend && uvicorn app.main:app --port 8000 &
python scripts/smoke_assessment.py warfarin ibuprofen
```

In the UI: New assessment → `warfarin`, `ibuprofen` → resolve both → dosage form
"immediate-release tablet" → Start. Watch the ten stages, then read Overview →
Toxicity → PK → Evidence graph → Report.

## 36. Sample output

Real output from `warfarin + ibuprofen` (external sources unreachable, so the
findings rest on curated reference data and models — which the result states):

```
outcome: Significant concerns identified
  - At least one dimension carries a concern supported by experimental,
    clinical or regulatory evidence: Pharmacodynamic interaction concern,
    Combination-specific safety evidence.

dimensions                              status                  governing grade
  Therapeutic benefit evidence            insufficient_evidence   Mechanistic hypothesis
  Pharmacokinetic interaction concern     monitor                 Mechanistic hypothesis
  Pharmacodynamic interaction concern     concern                 Human clinical evidence
  Individual ingredient toxicity signals  monitor                 Mechanistic hypothesis
  Combination-specific safety evidence    concern                 Human clinical evidence
  Formulation compatibility evidence      not_established         Mechanistic hypothesis
  Evidence quality and coverage           insufficient_evidence   Mechanistic hypothesis
  Major uncertainties                     concern                 No evidence located

evidence: 27 records (1 combination-specific)
graph:    34 nodes, 37 edges
sources:  PubChem unavailable · ChEMBL unavailable · Europe PMC unavailable
```

Representative findings:

- **PD, human clinical:** NSAIDs co-administered with warfarin increase the risk
  of serious gastrointestinal bleeding; approved labelling carries a
  corresponding warning. *Mechanism: additive haemostatic impairment —
  anticoagulation plus antiplatelet effect plus direct gastric mucosal injury.*
- **PK, mechanistic hypothesis:** Both ingredients are substrates of CYP2C9.
  Shared clearance becomes significant only if the route is saturated at the
  intended doses, or if one ingredient has a narrow therapeutic index (warfarin
  does).
- **Gap:** No quantitative exposure change (AUC or Cmax ratio) was available
  from any source for this pair. The platform does not estimate exposure ratios.
- **Gap:** The therapeutic rationale for this pairing is not supported by the
  available evidence — the appropriate point at which to question the concept
  rather than proceed to formulation work.

Note what the two "concern" dimensions rest on: human-clinical-grade evidence.
The PK dimension, by contrast, reads *monitor · mechanistic hypothesis* — a
shared CYP2C9 route with no measured exposure change behind it. The interface
shows the grade next to the status precisely so those two are not read alike.

For `metformin + sitagliptin`, a marketed fixed-dose combination, the therapeutic
dimension instead reports a supported rationale, and the formulation dimension
reports a human-clinical-grade concern, while the PK dimension returns
*insufficient_evidence · no evidence located*.

## 37. Limitations

Known and current, with no planned-feature language. Also in
`IMPLEMENTATION_STATUS.md`.

1. **No combination model** — no labelled data (§18).
2. **Offline reference catalogue is small.** Ingredient coverage offline is
   limited to the curated catalogue; outside it, a SMILES string is required
   unless PubChem is reachable.
3. **Curated reference data carries no study-level identifiers.** It records
   approved-label and FDA-guidance statements and is graded and labelled as
   curated reference data; it deliberately carries no PMID or DOI, because
   attaching one would be fabricating a citation.
4. **Literature retrieval requires network access.** In this build environment
   PubChem, ChEMBL, Europe PMC and openFDA are all unreachable, so retrieval
   returns zero records and the platform reports that. With access, the full
   retrieval path runs.
5. **PD effect axes are a curated list**, not an exhaustive pharmacology.
6. **No absorption-level or protein-binding interaction analysis** — the PK
   module covers CYP and transporter routes, and names this gap.
7. **SR-ATAD5 has weak discrimination** (AUPRC 0.138); reported, not hidden.
8. **No authentication or multi-user separation.** A shared-secret header is the
   only gate. Not suitable as-is for a shared deployment.
9. **PDF export needs `reportlab`** installed server-side.
10. **No end-to-end browser automation tests.** Component and API-contract tests
    exist; a Playwright suite does not.
11. **Report is Markdown-first.** Faithful, but not a typeset dossier.
12. **Single-process background execution.** Analyses run in the API process;
    there is no distributed queue, so throughput is bounded by one host.

## 38. Future improvements

Ordered by how much they would add relative to effort.

1. Integrate a combination dataset (DrugComb / DrugCombDB / NCI-ALMANAC) and
   train a pairwise model with an explicit additivity reference model — the one
   change that would convert pair-level assessment from retrieval to prediction.
2. Add a licensed interaction database (DrugBank, Lexicomp) behind the existing
   PK module interface for quantitative exposure ratios with citations.
3. Expand the curated catalogue, or replace it with a licensed drug dictionary
   (RxNorm, WHO ATC/DDD).
4. Protein-binding displacement and absorption-level interaction analysis.
5. Multi-user accounts, project workspaces and per-user history.
6. Distributed task queue for concurrent assessments.
7. Playwright end-to-end suite over the built frontend.
8. Typeset PDF reports with embedded structure images.
9. Experimental-data ingestion so in-house compatibility and stability results
   become first-class evidence.
10. Per-endpoint conformal prediction for calibrated prediction sets.

## 39. References and acknowledgements

**Datasets**

- Huang R., Xia M., *et al.* Tox21Challenge. *Front. Environ. Sci.* 2016.
  Tox21 is a collaboration of NIH/NCATS, EPA and FDA.
- Gayvert K.M., Madhukar N.S., Elemento O. A data-driven approach to predicting
  successes and failures of clinical trials. *Cell Chem. Biol.* 2016 (ClinTox).
- Kuhn M., Letunic I., Jensen L.J., Bork P. The SIDER database of drugs and side
  effects. *Nucleic Acids Res.* 2016. **CC BY-NC-SA 4.0.**
- Martins I.F., *et al.* A Bayesian approach to in silico blood-brain barrier
  penetration modeling. *J. Chem. Inf. Model.* 2012 (BBBP).
- Wu Z., Ramsundar B., *et al.* MoleculeNet: a benchmark for molecular machine
  learning. *Chem. Sci.* 2018.

**Methods**

- Bemis G.W., Murcko M.A. The properties of known drugs. 1. Molecular
  frameworks. *J. Med. Chem.* 1996 (scaffold split).
- Rogers D., Hahn M. Extended-connectivity fingerprints. *J. Chem. Inf. Model.*
  2010.
- Platt J. Probabilistic outputs for support vector machines. 1999
  (calibration).
- Robertson S., Zaragoza H. The probabilistic relevance framework: BM25 and
  beyond. 2009.
- Cormack G.V., Clarke C.L.A., Buettcher S. Reciprocal rank fusion. *SIGIR*
  2009.
- Delaney J.S. ESOL: estimating aqueous solubility directly from molecular
  structure. *J. Chem. Inf. Comput. Sci.* 2004.
- US FDA. *Clinical Drug Interaction Studies — Cytochrome P450 Enzyme- and
  Transporter-Mediated Drug Interactions*, guidance for industry (source of the
  CYP inhibitor/inducer/substrate classifications in the curated reference
  table).

**Software**

RDKit; scikit-learn; XGBoost; NumPy; pandas; FastAPI; Pydantic; SQLAlchemy;
React; Vite; Tailwind CSS; React Flow; Recharts; TanStack Query.

**Prior work**

The ToxLens project supplied the source datasets and the molecular-processing
starting point. Its code is preserved verbatim under `legacy_archive/` so the
audit in `docs/PROJECT_AUDIT.md` can be re-checked line by line.
