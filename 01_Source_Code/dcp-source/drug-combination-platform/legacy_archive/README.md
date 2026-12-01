# legacy_archive/

The uploaded ToxLens project, preserved verbatim so every claim in
`docs/PROJECT_AUDIT.md` can be re-checked against the original files. Nothing
here is imported by the running platform.

```
README .md                       empty in the original (filename contains a space)
dataset.py                       SMILES → PyG graph conversion
prepare_dataset.py               the defective Tox21+ClinTox+SIDER merge (audit §4.1–4.3)
train_gnn.py                     training loop that selected on the test set (audit §4.6)
validate_model.py                ClinTox evaluation
backend/app.py                   Flask app, debug=True
backend/model/model.py           ToxicityGNN (GATConv ×2 + fingerprint MLP)
backend/model/predict.py         inference and the invalid interaction rule (audit §4.4)
backend/model/toxicity_gnn_model.pth   1.2 MB checkpoint, md5 cb7fc2917cf00576c7857114aeed2af8
backend/utils/reasoning.py       Ollama phi3 prose generator
TOXLENS FRONTEND/                static single-page UI
data/                            tox21, clintox, sider, BBBP and the generated combined.csv
sider.csv/sider.csv              byte-identical duplicate of data/sider.csv
```

## Why the checkpoint is archived rather than served

The checkpoint is a single-output binary classifier trained on the merged label
built by `prepare_dataset.py`. That label combines twelve in-vitro assays, a
clinical-trial outcome and post-marketing adverse-event reports, and treats
unmeasured assay cells as negatives, so its predictions have no interpretable
meaning. The parameter shapes recovered from the file are listed in
`docs/PROJECT_AUDIT.md` §3; they are what established that the architecture is a
simple two-layer GAT rather than the multi-endpoint ensemble the older
documentation described.

Verbatim copies of the four source CSVs also live in `datasets/raw/`, which is
what the current pipeline reads. `combined.csv` is kept here only, and only for
audit reproducibility.
