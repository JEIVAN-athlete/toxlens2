# PROJECT_AUDIT.md

Audit of the uploaded archive `toxlens-ai-main.zip`, performed before any code was
written or removed. Every claim below was verified against the extracted files; the
checkpoint was inspected by disassembling its pickle so that the stored tensor shapes
(not the documentation) decide what the model actually is.

Audit date: 2026-11-26

---

## 1. Existing repository structure

The archive contains 26 files (excluding `__pycache__`). Full inventory:

```
toxlens-ai-main/
├── README .md                       0 bytes (empty, note the space in the filename)
├── dataset.py                       SMILES → PyG graph conversion + loader
├── prepare_dataset.py               Merges Tox21 + ClinTox + SIDER into one binary label
├── train_gnn.py                     Training loop (random split, early stop on test F1)
├── validate_model.py                Evaluation on ClinTox
├── sider.csv/sider.csv              Duplicate of data/sider.csv (nested dir, 184 KB)
├── __pycache__/                     Stale bytecode
├── data/
│   ├── tox21.csv                    7,831 rows, 12 assay columns + mol_id + smiles
│   ├── clintox.csv                  1,484 rows, FDA_APPROVED + CT_TOX
│   ├── sider.csv                    1,427 rows, 27 MedDRA system-organ-class columns
│   ├── BBBP.csv                     2,050 rows, num + name + p_np + smiles
│   └── combined.csv                 8,626 rows, generated artifact (smiles,label)
├── backend/
│   ├── app.py                       Flask app, single POST /predict route
│   ├── requirements.txt             0 bytes (empty)
│   ├── test_api.py                  Script that POSTs two SMILES; not a test suite
│   ├── model/
│   │   ├── model.py                 ToxicityGNN (GATConv ×2 + fingerprint MLP)
│   │   ├── predict.py               Inference + "interaction" risk logic
│   │   └── toxicity_gnn_model.pth   1.2 MB checkpoint
│   └── utils/reasoning.py           Calls a local Ollama phi3 endpoint for prose
└── TOXLENS FRONTEND/
    ├── index.html                   Static marketing page + analyzer form
    ├── script.js                    137 lines, fetch to http://127.0.0.1:5000/predict
    └── style.css                    1,061 lines, dark neon/glassmorphism theme
```

## 2. Existing technology stack

| Layer | Technology |
|---|---|
| Backend | Flask + flask-cors (no schema validation, no ORM, no config layer) |
| ML | PyTorch + PyTorch Geometric (`GATConv`, `global_mean_pool`) |
| Cheminformatics | RDKit (Morgan fingerprints, SMARTS substructure matching) |
| LLM | Ollama `phi3` over `http://localhost:11434`, hardcoded |
| Frontend | Vanilla HTML/CSS/JS, no build step, no framework |
| Persistence | None. No database, no analysis history, no caching |
| Tests | None (`test_api.py` is a manual request script) |

## 3. Model capabilities actually implemented

The checkpoint `backend/model/toxicity_gnn_model.pth` was opened as a zip and its
`data.pkl` disassembled. Recovered parameter shapes:

| Parameter | Shape | Meaning |
|---|---|---|
| `conv1.lin.weight` | 256 × 9 | GATConv, 9 input features → 64 × 4 heads |
| `conv1.att_src` / `att_dst` | 1 × 4 × 64 | 4 attention heads |
| `conv2.lin.weight` | 512 × 256 | GATConv, 256 → 128 × 4 heads |
| `fp_layer.weight` | 64 × 2048 | 2,048-bit Morgan fingerprint → 64 |
| `fc1.weight` | 64 × 576 | (128×4) + 64 = 576 → 64 |
| `fc2.weight` | 1 × 64 | **single scalar output** |

### Verification of the prior audit leads

Each lead from the brief was checked against the code and the checkpoint.

| Lead | Verdict | Evidence |
|---|---|---|
| Simpler GAT-based architecture | **Confirmed** | Two `GATConv` layers in `model.py`; matching shapes in checkpoint |
| Single-output toxicity prediction | **Confirmed** | `fc2 = Linear(64, 1)`; `fc2.weight` is 1 × 64 |
| Nine node features | **Confirmed** | `atom_features()` returns 9 values; `conv1.lin.weight` is 256 × 9 |
| No implemented edge-feature pathway | **Confirmed** | `smiles_to_graph` builds `edge_index` only, no `edge_attr`; no `lin_edge` tensor in checkpoint |
| 2,048-bit molecular fingerprint | **Confirmed** | `GetMorganFingerprintAsBitVect(radius=2, nBits=2048)`; `fp_layer.weight` is 64 × 2048 |
| No verified five-model ensemble | **Confirmed absent** | One checkpoint file, one `state_dict`, no ensemble code |
| No verified temperature scaling | **Confirmed absent** | Raw `torch.sigmoid(out)`, no temperature parameter anywhere |
| No verified Monte Carlo dropout inference | **Confirmed absent** | `model.eval()` then a single forward pass; dropout disabled |
| No verified conformal prediction | **Confirmed absent** | No calibration set, no quantile, no prediction sets |
| No verified applicability-domain analysis | **Confirmed absent** | No similarity-to-training-set computation |
| No verified GradientSHAP attribution | **Confirmed absent** | No Captum import, no gradient attribution; explanations come from 5 SMARTS patterns |

**Conclusion: the uploaded code is a single-task, single-model binary classifier.**
It must not be described as a multi-endpoint GINE ensemble with uncertainty
quantification, because none of those components exist in the archive.

## 4. Scientific defects found (these drove the redesign)

These are the findings that matter most, because they are correctness problems rather
than engineering gaps.

1. **Unrelated endpoints collapsed into one binary label.** `prepare_dataset.py`
   defines a molecule as toxic if *any* column is 1 across Tox21 (12 in-vitro nuclear
   receptor and stress-response assays), ClinTox (`CT_TOX`, clinical trial failure for
   toxicity) and SIDER (27 MedDRA system-organ classes of post-marketing adverse
   events). An androgen-receptor assay hit, a failed clinical trial and a reported
   headache become the same label. The resulting target has no coherent scientific
   meaning.
2. **Missing labels treated as negatives.** Tox21 is sparsely measured — most
   compound/assay pairs are blank. `(labels == 1).any(axis=1)` maps blank to "not
   toxic", so unmeasured is silently recoded as safe.
3. **Every SIDER record becomes a positive.** SIDER lists adverse events observed for
   marketed drugs; essentially every approved drug has at least one. The transform
   therefore labels almost the whole SIDER set toxic, which is a labelling artefact,
   not a signal.
4. **Individual predictions presented as interaction risk.** In `predict.py`,
   `TOXIC + TOXIC → "HIGH RISK"`, mismatch → `"MEDIUM RISK"`. This is a rule over two
   independent single-molecule predictions. No combination data was used to fit or
   validate it, so it cannot support a claim about the pair.
5. **A fixed sentence is emitted as a mechanistic finding.** `interaction_reason` is
   the hardcoded string "Potential additive or synergistic toxic effects due to
   overlapping mechanisms", returned for every input pair regardless of chemistry.
6. **Test set used for model selection.** `train_gnn.py` checkpoints on best
   `test_f1` and early-stops on it, so the reported test metric is optimistically
   biased — it is a validation metric.
7. **Random split over a chemically redundant corpus.** `train_test_split` with
   `drop_duplicates(subset="smiles")` removes exact duplicates only. Analogues and
   salt forms of the same scaffold can straddle the split, inflating performance.
8. **Artificial class balancing changes the base rate.** Downsampling to a 50/50 set
   makes reported accuracy incomparable to the real prevalence of any endpoint.
9. **Mechanism strings are decorative.** Five SMARTS patterns map to fixed prose; a
   benzene ring yields "increased lipophilicity and bioaccumulation potential"
   regardless of context, with no source.
10. **`model.py` import path is broken.** `train_gnn.py` and `validate_model.py` do
    `from model import ToxicityGNN`, but the file is at `backend/model/model.py`;
    `backend/model/predict.py` does `from model.model import ToxicityGNN`. The
    training scripts cannot run from the repository root as shipped.
11. **Graphs with no bonds are dropped silently** in `dataset.py` but accepted in
    `predict.py`, so training and inference disagree on valid input.
12. **`debug=True` in production entry point**, no environment configuration, no
    secrets handling, empty `requirements.txt` (dependencies undocumented).

## 5. Dataset inventory

| File | Rows | Nature | Verified content |
|---|---|---|---|
| `data/tox21.csv` | 7,831 | In-vitro assays | 12 sparse binary columns (NR-AR, NR-AR-LBD, NR-AhR, NR-Aromatase, NR-ER, NR-ER-LBD, NR-PPAR-gamma, SR-ARE, SR-ATAD5, SR-HSE, SR-MMP, SR-p53) + `mol_id` + `smiles`. Matches the MoleculeNet Tox21 release. |
| `data/clintox.csv` | 1,484 | Clinical outcome | `FDA_APPROVED`, `CT_TOX`. Matches MoleculeNet ClinTox. |
| `data/sider.csv` | 1,427 | Post-marketing ADRs | 27 MedDRA system-organ-class columns. Matches MoleculeNet SIDER 4.1. |
| `data/BBBP.csv` | 2,050 | Blood-brain barrier permeability | `num`, `name`, `p_np`, `smiles`. **Not a toxicity dataset** — correctly excluded from the legacy label, but valuable: it is the only file in the archive carrying **drug names**, so it is reused as the offline name→structure dictionary. |
| `data/combined.csv` | 8,626 | Generated | Output of the defective merge in §4.1. Retained read-only for audit reproducibility; never used for training in the new system. |
| `sider.csv/sider.csv` | 1,427 | Duplicate | Byte-comparable duplicate of `data/sider.csv`. Redundant. |

No drug-combination dataset (DrugComb, DrugCombDB, or equivalent) is present in the
archive. This single fact determines the scope of Phase Three: see
`MODEL_DOCUMENTATION.md` §"Combination prediction".

## 6. Reusable components

| Component | Disposition |
|---|---|
| Tox21 / ClinTox / SIDER / BBBP CSVs | **Kept.** Re-derived into per-endpoint datasets with missing labels preserved as missing. |
| `atom_features()` 9-feature atom encoder | **Kept as reference** in `legacy_archive/`, not used — the new featurizer computes RDKit descriptors + Morgan counts for the tree models actually trained. |
| Morgan fingerprint generation | **Refactored** into `backend/app/services/chemical_processing/featurizer.py` with explicit radius/bit-count configuration and caching. |
| SMARTS functional-group detection | **Refactored and relabelled.** Still useful as a structural-alert signal, but now carries `evidence_type=computational_prediction` and no invented mechanism prose. |
| `ToxicityGNN` architecture + checkpoint | **Archived, not loaded.** Trained on the invalid merged label (§4.1–4.3), so its predictions are not scientifically interpretable; PyTorch is also unavailable in the target environment. Preserved under `legacy_archive/` so the audit remains reproducible. |
| Flask `app.py`, `predict.py` risk logic | **Removed.** Replaced by FastAPI services; the interaction rule is invalid (§4.4). |
| `utils/reasoning.py` | **Removed.** Replaced by an evidence-grounded synthesiser that cannot emit a claim without a retrievable source. |
| `TOXLENS FRONTEND/` | **Removed.** Single static page with no routing, no typed API layer and no component system; cannot host eleven workspaces. Its neon/glass aesthetic also conflicts with the requested design direction. |

## 7. Broken or incomplete components

- `backend/requirements.txt` — empty.
- `README .md` — empty (and misnamed, with an embedded space).
- `train_gnn.py`, `validate_model.py` — broken imports (§4.10).
- `backend/test_api.py` — a request script, not a test.
- `utils/reasoning.py` — depends on an undocumented local Ollama service; bare
  `except:` swallows every failure into a fixed string.
- No error handling on `data["smiles1"]` — a missing key raises `KeyError` and returns
  HTTP 500.

## 8. Redundant files

| Path | Reason |
|---|---|
| `sider.csv/sider.csv` | Duplicate of `data/sider.csv` |
| `__pycache__/` | Stale bytecode |
| `data/combined.csv` | Regenerable artifact of a defective transform |

Nothing was deleted on the basis of its filename. Each removal above was checked for
inbound references (`grep` across the archive) before being archived.

## 9. Missing capabilities (relative to the target product)

Drug name resolution and normalisation; chemical identifier resolution; salt/isomer
handling; therapeutic-target and pathway data; PK (CYP/transporter) assessment; PD
assessment; combination-specific toxicity evidence; formulation compatibility
assessment; evidence retrieval and RAG; a knowledge graph; provenance tracking;
persistence and analysis history; per-endpoint models; calibration; applicability
domain; uncertainty; report generation; a typed API; a component-based frontend;
tests at any level; configuration and secrets management; containerisation.

## 10. Recommended migration plan

1. Archive the legacy tree verbatim under `legacy_archive/` (done) so every audit
   claim stays reproducible.
2. Keep the four source CSVs; discard `combined.csv` as a training input and re-derive
   per-endpoint datasets that preserve missing labels.
3. Build name→structure resolution on the BBBP name column plus a live PubChem
   connector, so the system has a working offline path and a richer online one.
4. Replace the single merged classifier with per-endpoint models under scaffold
   splitting, with an untouched test set, calibration on validation data only, and an
   applicability-domain check.
5. Implement no combination-toxicity model. No combination-labelled data exists in the
   archive and none is reachable from this environment, so the combination path is
   evidence-retrieval only and reports its own absence of evidence.
6. Rebuild the backend as modular FastAPI services with typed contracts between
   modules and provenance on every finding.
7. Rebuild the frontend as a React + TypeScript application against the real API.
8. Make every external source pluggable, so the platform degrades to an explicit
   "source unreachable / evidence unavailable" state instead of substituting guesses.
