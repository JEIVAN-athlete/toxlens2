# MODEL_DOCUMENTATION.md

The predictive layer: what is modelled, how it was trained and evaluated, what
the numbers mean, and what the models cannot be used for.

Machine-readable record: `model_artifacts/evaluation/summary.json` plus one
metadata file per endpoint in `model_artifacts/metadata/`. Training code:
`backend/app/ml/training/train.py`.

---

## 1. Scope

Thirteen **single-molecule** binary classifiers, one per endpoint. Twelve Tox21
in-vitro assays and one clinical-development outcome.

There is **no combination model**. See §8.

---

## 2. Why tree ensembles rather than a graph neural network

The legacy project used a two-layer GAT. This build uses gradient-boosted trees
and random forests over Morgan fingerprints plus RDKit descriptors. The reasons,
in order of weight:

1. **Dataset size.** Each endpoint has between 1,461 and 7,258 labelled
   molecules, with 112–942 positives. At that scale, fingerprint-plus-descriptor
   tree ensembles are competitive with message-passing networks on Tox21-style
   benchmarks, and they are markedly more stable across seeds.
2. **Calibration and applicability domain come cheaply.** Both are required here
   (§5, §6), and both are straightforward on a fixed feature vector.
3. **Reproducibility.** Training all thirteen endpoints takes under a minute on
   two CPU cores, with no GPU and no PyTorch dependency, so a reviewer can
   re-run the whole pipeline and get identical numbers.

This is an engineering trade-off, not a claim that GNNs are inferior. With a
combination dataset and more compute, a pairwise graph architecture would be the
natural next step — but it would need combination labels to be worth building,
which is exactly what is missing.

---

## 3. Features

| Component | Detail |
|---|---|
| Fingerprint | Morgan / ECFP4, radius 2, 2,048 bits, binary |
| Descriptors | 30 RDKit descriptors (MolWt, cLogP, TPSA, HBD/HBA, ring counts, fraction Csp3, Bertz CT, Balaban J, Chi/Kappa indices, Labute ASA, partial charges, QED, …) |
| Featuriser version | `b9137fc247af1301` — a hash over the feature definition |

The version hash is stored in every model artifact and in every analysis record.
Inference checks it before loading a model, so a model can never be served with a
featuriser it was not trained on. One module owns featurisation
(`app/ml/preprocessing/featurizer.py`) and both training and serving call it —
the legacy codebase had two divergent copies, one of which silently dropped
molecules with no bonds.

---

## 4. Split: Bemis–Murcko scaffold, 70 / 15 / 15

Molecules are grouped by Bemis–Murcko scaffold; whole groups are assigned to
train, validation or test. 2,655 distinct scaffolds across 8,799 molecules.

Verified scaffold overlap between folds is **zero** in every direction, recorded
per endpoint in the metadata and asserted by
`tests/unit/test_ml_pipeline.py::test_scaffold_split_keeps_each_scaffold_in_one_fold`.

Why it matters: a random split lets close analogues of the same scaffold sit on
both sides, and a fingerprint model can then recognise the scaffold rather than
learn the structure–activity relationship. The test suite demonstrates the
contrast — on a synthetic corpus, a random split leaks scaffolds while the
scaffold split does not.

Assignment is deterministic given the seed (42): groups are ordered by
descending size with the scaffold string as a tie-break, so the split does not
depend on input row order.

---

## 5. Training protocol

| Step | What happens |
|---|---|
| Candidates | L2 logistic regression, random forest, XGBoost — trained per endpoint |
| Class imbalance | Class weights / `scale_pos_weight`; no resampling, so the base rate is preserved |
| Model selection | **Validation AUPRC.** The test set is not consulted |
| Calibration | Platt scaling fitted on the **validation** set only |
| Operating threshold | Chosen on validation by maximising MCC — per endpoint, not a fixed 0.5 |
| Final evaluation | Test set read **exactly once**, after all selection is complete |
| Seed | 42 throughout |

The legacy pipeline checkpointed on best test F1 and early-stopped on it, which
makes the reported "test" metric a validation metric and biases it upward. The
protocol above exists to avoid exactly that.

Per-endpoint thresholds matter because the classes are imbalanced: `CT_TOX`
operates at 0.1456, not 0.5. The threshold, the Platt coefficients and the
validation MCC that selected it are all recorded in the endpoint metadata.

---

## 6. Applicability domain

For each endpoint, the maximum Tanimoto similarity (ECFP4, 2,048-bit) between
the query molecule and the training set is computed. If it falls below the
endpoint's threshold — the 5th percentile of validation max-similarity — the
prediction is returned **flagged as outside the applicability domain**, with the
similarity value attached.

The UI renders out-of-domain predictions in amber, the API marks them, and the
report says so. The platform does not suppress the number, and it does not
present it as if it were in-domain.

A second flag is raised when a query molecule is in an endpoint's **training
data** (similarity ≈ 1.0). The returned value is then a recalled measurement
rather than a prediction, and it is labelled that way — "measured value, not a
prediction" — because presenting it as predictive performance would be
circular. This is common in practice: for ibuprofen, 12 of 13 endpoints have a
measured Tox21 value.

---

## 7. Results on the held-out scaffold test set

Read once, after selection. `baseline` is the positive-class base rate, which is
what a no-skill model achieves on AUPRC; `lift` is AUPRC ÷ baseline.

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

13 endpoints trained, 0 skipped. Environment: Python 3.13.18, scikit-learn
1.9.1, XGBoost 3.4.1, NumPy 2.5.3.

### How to read this honestly

- **AUROC 0.68–0.89, AUPRC 0.14–0.61.** These are mid-range results for Tox21
  under a scaffold split, which is the regime a scaffold split is supposed to
  produce. Published Tox21 AUROCs above 0.9 are usually random-split numbers and
  are not comparable to these.
- **SR-ATAD5 is weak** (AUPRC 0.138, lift 2.7×, MCC 0.156). It is reported rather
  than dropped. It should carry little weight in any decision; the UI shows the
  metric beside the prediction so a reader can see that.
- **Calibration is good** (ECE 0.006–0.039 after Platt scaling), which is what
  makes the probabilities usable as probabilities.
- **MCC 0.16–0.51** on strongly imbalanced endpoints. Accuracy is not reported as
  a headline because, at a 3% base rate, predicting "inactive" for everything
  scores 97%.
- No metric here was transcribed by hand; the tables are generated from
  `summary.json`, and `tests/unit/test_reproducibility.py` asserts that every
  trained endpoint carries its test metrics and its protocol declaration.

---

## 8. Combination prediction: not available, and why

**No model in this platform predicts combination effects or combination
toxicity.** The reason is data, not effort: no combination-labelled dataset is
present in the source archive and none was reachable from the build environment
(see `DATASET_DOCUMENTATION.md` §5). Every dataset available describes single
molecules.

What follows from that, and is enforced in code:

- `/api/v1/models/status` reports `combination_capability.available = false`
  with the reason, and the UI shows it on the dashboard and the models page.
- The toxicity module keeps individual and combination evidence in separate
  fields, and populates the combination section **only** from sources that
  studied the two ingredients together.
- When no such source exists, the section states: *"Combination-specific
  toxicity has not been established from the available evidence."*
- No code path multiplies, averages, maximises or otherwise combines
  individual-ingredient probabilities into a pair-level figure. A test asserts
  that no such field name appears anywhere in the serialised module output.

The legacy project's rule — `TOXIC + TOXIC → HIGH RISK` — is the thing being
avoided. Two independently predicted single-molecule probabilities carry no
information about their interaction, because interaction is precisely what was
never measured.

### What it would take to add one

A dataset with pair-level labels (DrugComb, DrugCombDB, NCI-ALMANAC), a pairwise
representation, a split that prevents leakage of the same drug *or* the same pair
across folds depending on the generalisation claimed, and an explicit additivity
reference model (Loewe, Bliss or ZIP) so that "synergy" means something
measurable rather than rhetorical.

---

## 9. What a prediction is not

The API returns `model_confidence_note` with every prediction, and the UI prints
it: *model confidence reflects agreement with the training distribution for that
endpoint only; it is not a measure of scientific evidence quality.*

Concretely, a prediction from these models:

- is graded `COMPUTATIONAL_PREDICTION` and can never be upgraded to an
  experimental grade by any aggregation in the codebase;
- speaks to one in-vitro assay endpoint, not to clinical toxicity;
- says nothing about dose, exposure or duration;
- says nothing about the other ingredient in the pair.

---

## 10. Reproducing training

```bash
cd backend
python -m app.ml.datasets.build      # derived datasets + manifest
python -m app.ml.training.train      # trains 13 endpoints, writes model_artifacts/
python -m pytest tests/unit/test_ml_pipeline.py tests/unit/test_reproducibility.py
```

Retraining overwrites `model_artifacts/`, including the evaluation summary the
UI displays. Artifacts are versioned with the code deliberately: a report is
only reproducible if the exact model that produced it can be recovered.
