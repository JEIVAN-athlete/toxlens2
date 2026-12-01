# Drug Combination Discovery and Evidence-Based Risk Assessment

An evidence-driven decision-support platform for pharmaceutical R&D. Give it two
proposed active pharmaceutical ingredients; it returns a structured research
assessment of their therapeutic complementarity, pharmacokinetic and
pharmacodynamic interaction potential, individual and combination-specific
toxicity evidence, and formulation compatibility — with the evidence grade behind
every finding and an explicit list of what is missing.

> **Scope.** This is a research decision-support system. It does not declare a
> combination safe or effective, does not replace laboratory testing, and carries
> no clinical or regulatory approval. It is not a prescription interaction
> checker. It serves **no combination-prediction model**: the available datasets
> contain single-molecule measurements only, so pair-level assessment is
> evidence-retrieval based and individual-ingredient predictions are never
> merged into a pair-level score.

---

## Quick start

Requirements: Python 3.11+ and Node 20+. No database server needed.

```bash
scripts/setup.sh        # dependencies, .env, derived datasets, npm install
scripts/train.sh        # train the 13 endpoint models (under a minute)
scripts/run_dev.sh      # backend :8000, frontend :5173
```

Open http://localhost:5173. API docs at http://localhost:8000/docs.

With Docker:

```bash
docker compose up --build            # backend :8000, frontend :8080
docker compose --profile full up     # adds PostgreSQL, Neo4j, Qdrant
```

Check it works end to end:

```bash
python scripts/smoke_assessment.py warfarin ibuprofen
```

## What it does

1. **Resolves** two ingredient names or SMILES strings to unambiguous chemical
   identities — including salt form and stereochemistry, so two salts of one
   drug are refused rather than assessed as a combination.
2. **Assembles** what is known about each: targets, pathways, mechanism, CYP and
   transporter roles, documented adverse effects, formulation properties.
3. **Assesses** six dimensions separately: therapeutic rationale, PK interaction,
   PD interaction, individual toxicity, combination-specific toxicity,
   formulation compatibility.
4. **Grades** every finding — human clinical, human observational, animal
   in vivo, in vitro, computational prediction, mechanistic hypothesis, or no
   evidence found — and never lets a conclusion outrank its evidence.
5. **Names the gaps** and the experiments that would close them.
6. **Builds an evidence graph** where every relationship carries its provenance.
7. **Generates a report** with traceable references.

## The design principle

A statement's strength is carried by its type, not implied by its formatting.

`EvidenceGrade` is a required, ordered field on every scientific statement, and
aggregation always takes the *weakest* grade of its inputs. Nothing in the
codebase upgrades a grade. A `Finding` with no supporting evidence is rejected by
a validator rather than discouraged by a comment. "No evidence found" is a grade,
not a null, so a searched-and-empty result is displayable rather than invisible.

This is a direct response to what the audit found in the project this one
replaces: a hardcoded sentence and a hand-made rule were rendered with the same
authority as a clinical finding. See `docs/PROJECT_AUDIT.md`.

## Documentation

| Document | Contents |
|---|---|
| [`PROJECT_DOCUMENTATION.md`](PROJECT_DOCUMENTATION.md) | The complete reference — architecture, workflow, modules, datasets, models, API, frontend, installation, sample output, limitations |
| [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md) | What works, what does not, what was deliberately not built, and the defects found and fixed |
| [`docs/PROJECT_AUDIT.md`](docs/PROJECT_AUDIT.md) | Audit of the uploaded ToxLens project, with the checkpoint inspected rather than trusted |
| [`docs/SYSTEM_ARCHITECTURE.md`](docs/SYSTEM_ARCHITECTURE.md) | Component diagram, module contracts, degradation behaviour, technology rationale |
| [`docs/DATASET_DOCUMENTATION.md`](docs/DATASET_DOCUMENTATION.md) | Every dataset, licence, transformation and exclusion, with per-endpoint statistics |
| [`docs/MODEL_DOCUMENTATION.md`](docs/MODEL_DOCUMENTATION.md) | Features, splitting, training protocol, full results, and why there is no combination model |
| [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md) | Every endpoint, the error envelope, a worked example |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | Tables, columns, graph and vector store models |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | How to run an assessment and, more importantly, how to read it |

## Repository layout

```
backend/            FastAPI application, services, ML pipeline, tests
frontend/           React + TypeScript single-page application
datasets/           raw CSVs · processed parquet · manifest with licences
model_artifacts/    checkpoints · per-endpoint metadata · evaluation summary
docs/               documentation set
legacy_archive/     the uploaded ToxLens project, verbatim, for audit
scripts/            setup · train · run_dev · test · smoke_assessment
```

## Models

Thirteen single-molecule endpoint models: twelve Tox21 in-vitro assays and
ClinTox clinical-trial toxicity. Bemis–Murcko scaffold split (70/15/15, zero
scaffold overlap between folds), model chosen on validation AUPRC, Platt
calibration fitted on validation, operating threshold set by validation MCC, test
set read exactly once. Test AUROC 0.68–0.89; AUPRC 0.14–0.61 against base rates
of 0.04–0.22; calibration error 0.006–0.039. Full table in
[`docs/MODEL_DOCUMENTATION.md`](docs/MODEL_DOCUMENTATION.md).

Every prediction is returned with its endpoint's test metrics, an
applicability-domain verdict, and a flag when the compound is in that endpoint's
training data — in which case the value is a recalled measurement, not a
prediction.

## Running without network access

The platform is built to work, and to be honest, with no external connectivity.
Identity resolution falls back to an offline curated catalogue; literature
retrieval returns zero records; and every analysis records per-source status with
the reason. Nothing is substituted for an unreachable source, and the interface
states that the coverage is limited rather than implying a clean result.

Set `ENABLE_EXTERNAL_SOURCES=false` to skip the retries entirely.

## Tests

```bash
scripts/test.sh
```

110 backend tests and 23 frontend tests, including a full end-to-end assessment
through the API. The suites assert the platform's scientific invariants directly:
grades never rise, findings always cite evidence, individual and combination
toxicity never merge, missing dataset labels are never recoded as negatives, and
no exposure ratio is ever invented.

## Licence note

The SIDER-derived adverse-effect data is **CC BY-NC-SA 4.0 (non-commercial)**.
Any commercial deployment must remove it or obtain separate permission. The
restriction is recorded in the dataset manifest and travels with every piece of
evidence derived from it.
