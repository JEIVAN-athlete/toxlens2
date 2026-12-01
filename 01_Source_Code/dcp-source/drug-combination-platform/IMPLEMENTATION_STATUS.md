# IMPLEMENTATION_STATUS.md

What works, what does not, and what was deliberately not built.

Last verified: 2026-11-26 — 110 backend tests and 23 frontend tests passing;
frontend production build clean; one end-to-end assessment run against a live
server for two different ingredient pairs.

---

## Verified working

| Area | Status | How it was verified |
|---|---|---|
| Legacy audit | Complete | Checkpoint pickle disassembled; all 12 prior audit leads confirmed against code and tensor shapes (`docs/PROJECT_AUDIT.md`) |
| Dataset derivation | Complete | `python -m app.ml.datasets.build` → 8,799 molecules, 13 endpoints, manifest with licences; 9 integrity tests |
| Drug normalisation | Complete | 15 tests; offline resolution, salt annotation, parent-moiety duplicate refusal |
| Molecular processing | Complete | 30 RDKit descriptors, canonical SMILES, InChIKey, parent moiety, scaffold; determinism tested |
| Therapeutic module | Complete | Rationale categorisation; objective-is-not-evidence test |
| PK module | Complete | Shared/directional CYP and transporter routes; no invented exposure ratios (tested) |
| PD module | Complete | Shared targets, pathways, effect axes; synergy never claimed without a combination experiment (tested) |
| Toxicity module | Complete | Individual/combination separation enforced at module, database and UI layers; 6 dedicated tests |
| Formulation module | Complete | Property comparison plus study programme when no compatibility data exists |
| Evidence retrieval | Complete, **unexercised against live sources here** | BM25 + dense + RRF + rerank all tested on local corpora; external APIs unreachable in this environment |
| Knowledge graph | Complete | 34 nodes / 37 edges for warfarin + ibuprofen; every edge graded; 5 tests |
| Assessment layer | Complete | 8 dimensions, rule-derived label with trace, conflict surfacing; tested |
| Report generation | Complete (Markdown) | End-to-end test asserts headings, both ingredients, scope limits, references |
| Model training | Complete | 13 endpoints trained, scaffold split, Platt calibration, test read once |
| Applicability domain | Complete | Out-of-domain molecule flagged on all 13 endpoints; in-domain drug not flagged |
| API | Complete | 14 endpoints; 22 integration tests including a full assessment |
| Frontend | Complete | 13 routes; 23 tests; `npm run build` clean with chunk splitting |
| Persistence | Complete | Analyses, stage logs, evidence rows, graphs; history and dashboard read back |
| Containerisation | Written, **not built here** | Dockerfiles and compose stack present; Docker is unavailable in this environment |

## Known limitations

### Scientific

1. **No combination model.** No combination-labelled dataset is present in the
   source archive or reachable from this environment, so all 13 models are
   single-molecule. Pair-level assessment is evidence-retrieval only. This is
   reported by the API, shown in the UI, and enforced by a test that no
   pair-level score field exists anywhere in module output.
2. **SR-ATAD5 discriminates weakly** (test AUPRC 0.138 against a 0.051 base
   rate, MCC 0.156). Reported with its metrics rather than dropped.
3. **Curated reference data carries no study-level identifiers.** It records
   approved-label and FDA-guidance statements, graded and labelled as curated
   reference data. No PMID or DOI is attached, because attaching one would be
   fabricating a citation.
4. **PD effect axes are a curated list**, not exhaustive pharmacology.
5. **No absorption-level or protein-binding interaction analysis.** The PK
   module covers CYP and transporter routes and names this gap in its output.
6. **Offline ingredient coverage is limited** to the curated catalogue. Outside
   it a SMILES string is required, unless PubChem is reachable.

### Environmental

7. **External sources were unreachable throughout this build.** PubChem, ChEMBL,
   Europe PMC and openFDA all return HTTP 403 from the build network. The
   connectors are fully implemented with retry, rate limiting, caching and an
   identifying User-Agent, and the degradation path is what has been exercised:
   every analysis records `source_statuses` as `unavailable` with the reason and
   substitutes nothing. **The live retrieval path has therefore not been
   observed returning records.** Running the platform on a networked host with
   `ENABLE_EXTERNAL_SOURCES=true` is the remaining verification step.
8. **PyTorch is not installed** in this environment, which is one of the reasons
   the predictive layer uses tree ensembles (see `MODEL_DOCUMENTATION.md` §2).
   The legacy GNN checkpoint is archived, not loaded.
9. **Docker images are not built.** The Dockerfiles and compose file are written
   against the dependency set actually in use, but no container was built or run
   here.
10. **Neo4j and Qdrant adapters are not exercised against live servers.** Both
    are implemented behind the same interface as the embedded stores, with
    loud fallback and honest health reporting; neither server is available here.

### Engineering

11. **No authentication or multi-user separation.** An optional
    `API_SHARED_SECRET` header gate is the only access control. Not suitable
    as-is for a shared deployment.
12. **Single-process background execution.** Analyses run in the API process;
    there is no distributed queue, so throughput is bounded by one host and
    in-flight analyses are lost on restart (they are persisted as `running` and
    can be re-run).
13. **PDF export requires `reportlab`**, which is commented out of
    `requirements.txt`. Without it the endpoint returns a message naming the
    Markdown export rather than a broken file.
14. **No browser end-to-end tests.** Component tests and API-contract tests
    exist; there is no Playwright suite driving the built frontend.
15. **No ESLint configuration.** `npm run lint` is declared but no config file is
    present; TypeScript strict mode and the build's `tsc --noEmit` are what
    currently enforce correctness.

## Deliberately not built

| Not built | Why |
|---|---|
| Combination-effect prediction | No labelled data. Building it anyway would mean presenting an invalid model as valid |
| A single overall risk score | No validated basis for combining eight independent dimensions into one number; the UI explains the choice where a score would otherwise sit |
| LLM-generated explanations | The legacy project's unsourced-prose failure. Reports are assembled from evidence records and structured module output |
| Exposure-ratio estimation | AUC/Cmax ratios are study-specific measurements; estimating one would be inventing data |
| SIDER-derived toxicity labels | Adverse-effect presence on a label is not a toxicity measurement, and absence is not safety |
| Merged multi-endpoint toxicity target | The legacy defect this rebuild exists to correct |

## Defects found and fixed during this build

Each was found by a test written against a documented claim, then fixed:

1. **Workflow crashed on the first stage.** `logger.info(extra={"module": …})`
   collides with a reserved `LogRecord` attribute, raising `KeyError` and
   failing every analysis. Renamed to `stage`.
2. **Model-level validation errors returned HTTP 500.** `RequestValidationError`
   can carry the original exception object in `ctx`, which is not
   JSON-serialisable, so the error handler itself failed — including for the
   duplicate-ingredient refusal. Now encoded before serialisation, and the
   single validator message is surfaced as the response message.
3. **Unsourced findings were possible.** `Finding.evidence_ids` had a default of
   `[]` despite the class docstring stating the guarantee. Now a model validator
   rejects any finding with no evidence unless its grade is `NO_EVIDENCE`.
4. **Empty evidence statements were accepted** — a citation with no claim. Now
   rejected by a field validator.
5. **Salt forms of one ingredient were not detected as duplicates.**
   `MoleculeIdentity` did not strip salts, so aspirin and aspirin sodium looked
   like two ingredients. Added parent-moiety computation (largest covalent
   fragment, neutralised) and compared parent InChIKeys in the distinctness
   check.
6. **The PK module contradicted itself**, emitting "no shared or opposing enzyme
   route was identified" in the same result as a shared-CYP2C9 finding. The gap
   is now conditioned correctly, and a precise gap about the missing exposure
   consequence was added in its place.
7. **The dataset manifest did not record the absence of combination data.** Now
   stated in the manifest notes alongside the exclusion of the legacy merged
   label.
8. **`DATA_DIR` did not move the database.** The SQLite path was baked in at
   class-definition time, so relocating the data directory left the database
   behind and startup failed on a read-only install path. The URL is now derived
   from `DATA_DIR` after validation.
9. **A missing model artifact produced a silent empty predictions table**, which
   reads like a negative result. The toxicity module now emits an explicit gap
   naming the absence and stating that it is not evidence of safety — covered by
   two new tests.

## Reproducing the verification

```bash
scripts/test.sh                                   # all suites
cd backend && uvicorn app.main:app --port 8000 &
python scripts/smoke_assessment.py warfarin ibuprofen
python scripts/smoke_assessment.py metformin sitagliptin
```

The smoke script asserts, on the live response, that every finding cites
evidence from its own module and that no pair-level score field exists.
