# DATASET_DOCUMENTATION.md

Every dataset the platform uses, where it came from, what licence it carries,
how it was transformed, and what it cannot support.

Generated artifacts live in `datasets/processed/`; the machine-readable record
is `datasets/manifests/dataset_manifest.json`, written by the same code that
builds the data (`backend/app/ml/datasets/build.py`).

---

## 1. Sources

| File | Dataset | Origin | Licence | Role here |
|---|---|---|---|---|
| `datasets/raw/tox21.csv` | Tox21 (MoleculeNet distribution) | Tox21 Data Challenge — NIH/NCATS, EPA, FDA | Underlying assay data are a US Government work (public domain); the MoleculeNet distribution is MIT | 12 in-vitro endpoints, each modelled separately |
| `datasets/raw/clintox.csv` | ClinTox (MoleculeNet) | FDA-approved drugs vs drugs that failed clinical trials for toxicity | MIT | 1 endpoint (`CT_TOX`) |
| `datasets/raw/sider.csv` | SIDER 4.1 (MoleculeNet distribution) | Side Effect Resource — adverse reactions from approved drug labels | **CC BY-NC-SA 4.0 — non-commercial** | Adverse-effect **evidence only**; never a model target |
| `datasets/raw/BBBP.csv` | BBBP (MoleculeNet) | Blood–brain barrier penetration | MIT | Retained for provenance; **not** a toxicity endpoint |

Citations: Huang R. *et al.*, *Front. Environ. Sci.* 2016 (Tox21); Gayvert K.M.
*et al.*, *Cell Chem. Biol.* 2016 (ClinTox); Kuhn M. *et al.*, *Nucleic Acids
Res.* 2016 (SIDER 4.1); Martins I.F. *et al.*, *J. Chem. Inf. Model.* 2012
(BBBP); Wu Z. *et al.*, *Chem. Sci.* 2018 (MoleculeNet).

### Licence consequence worth stating plainly

SIDER is non-commercial. Any commercial deployment of this platform must either
remove the SIDER-derived evidence table or obtain separate permission. The
restriction is recorded in the manifest and on every piece of evidence derived
from it, so it travels with the data rather than living only in this document.

---

## 2. What the build produces

```
datasets/processed/endpoints.parquet          8,799 molecules × 13 endpoint columns
datasets/processed/adverse_effects.parquet    1,427 drugs × 27 MedDRA system-organ classes
datasets/manifests/dataset_manifest.json      provenance, licences, per-endpoint statistics
```

Build statistics from the current run:

| Measure | Value |
|---|---|
| Unique molecules after canonicalisation | 8,799 |
| SMILES RDKit could not parse (dropped, counted) | 12 |
| Duplicate canonical structures collapsed | 19 |
| Distinct Bemis–Murcko scaffolds | 2,655 |
| SIDER evidence rows | 1,427 across 27 classes |
| Featuriser version | `b9137fc247af1301` |

---

## 3. Per-endpoint label statistics

Positives, negatives and **missing** counts, as measured. Missing means the
assay was not run for that molecule.

| Endpoint | Source | Labelled | Positive | Negative | Missing | Positive rate |
|---|---|---|---|---|---|---|
| NR-AR | Tox21 | 7,258 | 308 | 6,950 | 1,541 | 0.0424 |
| NR-AR-LBD | Tox21 | 6,751 | 237 | 6,514 | 2,048 | 0.0351 |
| NR-AhR | Tox21 | 6,542 | 768 | 5,774 | 2,257 | 0.1174 |
| NR-Aromatase | Tox21 | 5,815 | 300 | 5,515 | 2,984 | 0.0516 |
| NR-ER | Tox21 | 6,186 | 791 | 5,395 | 2,613 | 0.1279 |
| NR-ER-LBD | Tox21 | 6,948 | 349 | 6,599 | 1,851 | 0.0502 |
| NR-PPAR-gamma | Tox21 | 6,443 | 186 | 6,257 | 2,356 | 0.0289 |
| SR-ARE | Tox21 | 5,825 | 942 | 4,883 | 2,974 | 0.1617 |
| SR-ATAD5 | Tox21 | 7,065 | 264 | 6,801 | 1,734 | 0.0374 |
| SR-HSE | Tox21 | 6,460 | 372 | 6,088 | 2,339 | 0.0576 |
| SR-MMP | Tox21 | 5,804 | 918 | 4,886 | 2,995 | 0.1582 |
| SR-p53 | Tox21 | 6,767 | 423 | 6,344 | 2,032 | 0.0625 |
| CT_TOX | ClinTox | 1,461 | 112 | 1,349 | 7,338 | 0.0767 |

Every endpoint is imbalanced — positive rates run from 2.9% to 22%. That is why
AUPRC against the base rate, MCC and calibration error are the headline metrics
and accuracy is never used for model selection.

---

## 4. Transformations, and the reasoning behind each

### 4.1 Canonicalisation
Each SMILES is parsed with RDKit, canonicalised, and keyed by InChIKey. Rows
that fail to parse are dropped and **counted** in the manifest (12 of them)
rather than silently skipped.

### 4.2 Missing labels stay missing
Tox21 is sparsely measured: a blank cell means the assay was not run on that
compound. Blanks remain `NaN` through the parquet file and are masked **per
endpoint** during training and evaluation.

This is the single most important difference from the legacy pipeline, which
used `(labels == 1).any(axis=1)` and so recoded every unmeasured compound as
non-toxic. The effect was large: roughly a quarter of all Tox21 cells are blank.

### 4.3 Endpoints are never merged
Thirteen endpoints remain thirteen label columns. The twelve Tox21 assays
measure activation or inhibition of specific nuclear receptors and
stress-response pathways; `CT_TOX` is a clinical-development outcome. Collapsing
them into one "toxic" flag produces a target with no coherent meaning — an
androgen-receptor assay hit and a failed clinical trial are not the same
observation. The integrity test suite asserts that no column named `label`,
`toxic` or `combined` exists in the processed data.

### 4.4 Duplicate structures are collapsed with max-aggregation
Where the same canonical structure appears more than once for an endpoint, a
measured positive outranks a measured negative, and `NaN` never overwrites a
measurement. 19 duplicates were collapsed, all from ClinTox.

Rationale: an assay hit observed in any replicate is a real observation, and
discarding it would lose signal. Where ClinTox labels genuinely conflicted for
one structure, the structure is excluded rather than resolved arbitrarily —
there is no defensible way to pick a winner for a clinical outcome.

### 4.5 SIDER is evidence, not a label
SIDER records adverse reactions listed on approved drug labels. Two properties
make it unusable as a classification target:

1. Nearly every marketed drug carries at least one record, so "has an adverse
   effect" is close to a constant.
2. Absence of a record is not evidence of safety — it reflects what reached a
   label, not what was tested.

It is therefore exported to `adverse_effects.parquet` and surfaced as
`DATABASE_RECORD`-grade evidence about documented adverse effects, which is what
it actually is.

### 4.6 BBBP is retained but not used as toxicity
Blood–brain barrier permeability is a distribution property, not a toxicity
endpoint. The legacy pipeline was right to exclude it from the label and this
build keeps that decision.

### 4.7 No class rebalancing
The legacy pipeline downsampled to a 50/50 split, which changes the base rate
and makes reported accuracy incomparable to any real prevalence. Here the
natural class distribution is preserved and the imbalance is handled with class
weights during training and with imbalance-appropriate metrics.

---

## 5. What is deliberately excluded

| Excluded | Reason |
|---|---|
| `legacy_archive/data/combined.csv` | The defective merge described in §4.3; retained only under `legacy_archive/` so the audit can be reproduced |
| ClinTox `FDA_APPROVED` column | Approval status is a regulatory fact, not a toxicity measurement |
| SIDER as a model target | §4.5 |
| BBBP as a toxicity endpoint | §4.6 |
| **Any drug-combination dataset** | None is present, and none was reachable — see below |

### The absence of combination data

No combination-labelled dataset (DrugComb, DrugCombDB, NCI-ALMANAC or
equivalent) is part of the source archive, and no external download was
reachable from the build environment. Every dataset above describes **single
molecules**.

The consequence is stated once here and enforced everywhere: **no
combination-effect or combination-toxicity model is trained or served.**
Pair-level assessment is evidence-retrieval based. Individual-ingredient
predictions are never combined into a pair-level score — see
`MODEL_DOCUMENTATION.md` §"Combination prediction" and the test
`tests/unit/test_module_separation.py::test_no_pair_level_score_is_produced_anywhere`.

To add a combination dataset later: place it in `datasets/raw/`, extend
`backend/app/ml/datasets/build.py` with a loader that keeps pair identity, and
train with a split that prevents the same drug *or* the same pair appearing in
both train and test, depending on which generalisation is claimed.

---

## 6. Reproducing the build

```bash
cd backend
python -m app.ml.datasets.build            # writes parquet files + manifest
python -m pytest tests/integration/test_dataset_integrity.py
```

The build is deterministic. The integrity suite re-checks the invariants above
against the files on disk: separate endpoint columns, missing labels preserved,
binary labels, unique structures, parseable SMILES, recorded licences.
