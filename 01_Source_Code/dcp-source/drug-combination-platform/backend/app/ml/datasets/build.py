"""Rebuild the training corpus from the raw MoleculeNet CSVs.

This module replaces the legacy ``prepare_dataset.py``, which collapsed 12
Tox21 assays, ClinTox clinical-trial failure and 27 SIDER side-effect classes
into one binary ``label`` column (see PROJECT_AUDIT.md §5). Three rules are
enforced here instead:

1. **Each endpoint stays its own task.** Nothing is OR-ed together.
2. **Missing stays missing.** Tox21 is sparsely measured; a blank cell means
   "not tested", never "negative". Blanks are carried through as NaN and masked
   out of training and metrics per endpoint.
3. **SIDER is not a toxicity target.** Side-effect *presence* on an approved
   drug label is adverse-effect evidence, not a toxicity measurement, so SIDER
   is exported as a separate evidence table and excluded from model targets.

Deduplication is on canonical SMILES, not the raw input string.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from app.ml.preprocessing.featurizer import (
    FEATURIZER_VERSION,
    InvalidMoleculeError,
    canonical_smiles,
    murcko_scaffold,
)

# ---------------------------------------------------------------------------
# Endpoint registry
# ---------------------------------------------------------------------------

TOX21_ENDPOINTS: tuple[str, ...] = (
    "NR-AR",
    "NR-AR-LBD",
    "NR-AhR",
    "NR-Aromatase",
    "NR-ER",
    "NR-ER-LBD",
    "NR-PPAR-gamma",
    "SR-ARE",
    "SR-ATAD5",
    "SR-HSE",
    "SR-MMP",
    "SR-p53",
)

#: Human-readable meaning of every modelled endpoint, surfaced in the UI so a
#: prediction is never shown as a bare "toxicity" score.
ENDPOINT_DEFINITIONS: dict[str, dict[str, str]] = {
    "NR-AR": {
        "label": "Androgen receptor (full)",
        "assay": "Tox21 nuclear-receptor agonist/antagonist signalling assay",
        "measures": "Activity against the androgen receptor in a cell-based reporter assay.",
        "organ_system": "Endocrine",
    },
    "NR-AR-LBD": {
        "label": "Androgen receptor (ligand-binding domain)",
        "assay": "Tox21 AR-LBD reporter assay",
        "measures": "Activity at the androgen-receptor ligand-binding domain.",
        "organ_system": "Endocrine",
    },
    "NR-AhR": {
        "label": "Aryl hydrocarbon receptor",
        "assay": "Tox21 AhR reporter assay",
        "measures": "AhR activation, associated with CYP1A induction.",
        "organ_system": "Hepatic / xenobiotic metabolism",
    },
    "NR-Aromatase": {
        "label": "Aromatase inhibition",
        "assay": "Tox21 aromatase assay",
        "measures": "Interference with CYP19A1-mediated oestrogen synthesis.",
        "organ_system": "Endocrine",
    },
    "NR-ER": {
        "label": "Oestrogen receptor (full)",
        "assay": "Tox21 ER reporter assay",
        "measures": "Activity against the oestrogen receptor.",
        "organ_system": "Endocrine",
    },
    "NR-ER-LBD": {
        "label": "Oestrogen receptor (ligand-binding domain)",
        "assay": "Tox21 ER-LBD reporter assay",
        "measures": "Activity at the oestrogen-receptor ligand-binding domain.",
        "organ_system": "Endocrine",
    },
    "NR-PPAR-gamma": {
        "label": "PPAR-gamma",
        "assay": "Tox21 PPAR-gamma reporter assay",
        "measures": "PPAR-gamma modulation, relevant to metabolic signalling.",
        "organ_system": "Metabolic",
    },
    "SR-ARE": {
        "label": "Antioxidant response element",
        "assay": "Tox21 ARE-Nrf2 stress-response assay",
        "measures": "Oxidative-stress response pathway activation.",
        "organ_system": "Cellular stress",
    },
    "SR-ATAD5": {
        "label": "ATAD5 genotoxicity",
        "assay": "Tox21 ATAD5 stress-response assay",
        "measures": "DNA-damage response signalling.",
        "organ_system": "Genotoxicity",
    },
    "SR-HSE": {
        "label": "Heat-shock response element",
        "assay": "Tox21 HSE stress-response assay",
        "measures": "Proteotoxic stress response activation.",
        "organ_system": "Cellular stress",
    },
    "SR-MMP": {
        "label": "Mitochondrial membrane potential",
        "assay": "Tox21 MMP assay",
        "measures": "Disruption of mitochondrial membrane potential.",
        "organ_system": "Mitochondrial / hepatic",
    },
    "SR-p53": {
        "label": "p53 response",
        "assay": "Tox21 p53 stress-response assay",
        "measures": "p53 pathway activation, associated with DNA damage.",
        "organ_system": "Genotoxicity",
    },
    "CT_TOX": {
        "label": "Clinical-trial toxicity failure",
        "assay": "ClinTox — drugs that failed clinical trials for toxicity",
        "measures": (
            "Whether a compound failed clinical trials for toxicity reasons. This is "
            "a historical development outcome, not a biochemical assay."
        ),
        "organ_system": "Clinical outcome",
    },
}

MODELLED_ENDPOINTS: tuple[str, ...] = TOX21_ENDPOINTS + ("CT_TOX",)


@dataclass
class EndpointStats:
    endpoint: str
    source: str
    n_labelled: int
    n_positive: int
    n_negative: int
    n_missing: int
    positive_rate: float

    @property
    def imbalance_ratio(self) -> float:
        return (self.n_negative / self.n_positive) if self.n_positive else float("inf")


@dataclass
class BuildReport:
    featurizer_version: str
    n_unique_molecules: int
    n_invalid_smiles: int
    n_duplicate_smiles_collapsed: int
    n_scaffolds: int
    endpoints: list[dict]
    sider_rows: int
    sider_classes: int
    notes: list[str]


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _standardise(
    df: pd.DataFrame, smiles_col: str = "smiles"
) -> tuple[pd.DataFrame, int]:
    """Canonicalise SMILES, attach scaffolds, drop unparseable rows."""
    canonical: list[str | None] = []
    scaffolds: list[str | None] = []
    invalid = 0
    for smi in df[smiles_col].astype(str):
        try:
            can = canonical_smiles(smi)
            canonical.append(can)
            scaffolds.append(murcko_scaffold(can))
        except InvalidMoleculeError:
            canonical.append(None)
            scaffolds.append(None)
            invalid += 1
    out = df.copy()
    out["canonical_smiles"] = canonical
    out["scaffold"] = scaffolds
    out = out[out["canonical_smiles"].notna()].reset_index(drop=True)
    return out, invalid


def _merge_duplicates(df: pd.DataFrame, value_cols: Iterable[str]) -> tuple[pd.DataFrame, int]:
    """Collapse duplicate molecules, resolving label conflicts explicitly.

    When the same canonical molecule appears more than once for an endpoint,
    a measured positive is kept over a measured negative (the assay fired at
    least once), and NaN never overwrites a measurement. This is a documented
    choice, not silent row-dropping.
    """
    value_cols = list(value_cols)
    n_before = len(df)
    grouped = df.groupby("canonical_smiles", as_index=False).agg(
        {
            **{c: "max" for c in value_cols},
            "scaffold": "first",
        }
    )
    return grouped, n_before - len(grouped)


def load_tox21(path: Path) -> tuple[pd.DataFrame, int]:
    df = pd.read_csv(path)
    missing = [c for c in TOX21_ENDPOINTS if c not in df.columns]
    if missing:
        raise ValueError(f"tox21.csv is missing expected endpoint columns: {missing}")
    df = df[["smiles", *TOX21_ENDPOINTS]]
    std, invalid = _standardise(df)
    for col in TOX21_ENDPOINTS:
        std[col] = pd.to_numeric(std[col], errors="coerce")
        # Anything that is not exactly 0 or 1 is treated as unmeasured.
        std.loc[~std[col].isin([0.0, 1.0]), col] = np.nan
    return std, invalid


def load_clintox(path: Path) -> tuple[pd.DataFrame, int]:
    df = pd.read_csv(path)
    if "CT_TOX" not in df.columns:
        raise ValueError("clintox.csv is missing the CT_TOX column.")
    df = df[["smiles", "CT_TOX"]]
    std, invalid = _standardise(df)
    std["CT_TOX"] = pd.to_numeric(std["CT_TOX"], errors="coerce")
    std.loc[~std["CT_TOX"].isin([0.0, 1.0]), "CT_TOX"] = np.nan
    return std, invalid


def load_sider(path: Path) -> tuple[pd.DataFrame, int, list[str]]:
    """SIDER as adverse-effect evidence, deliberately not a model target."""
    df = pd.read_csv(path)
    classes = [c for c in df.columns if c != "smiles"]
    std, invalid = _standardise(df)
    for col in classes:
        std[col] = pd.to_numeric(std[col], errors="coerce").fillna(0).astype(int)
    return std, invalid, classes


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build(raw_dir: Path, out_dir: Path, manifest_dir: Path) -> BuildReport:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_dir.mkdir(parents=True, exist_ok=True)

    notes: list[str] = []
    invalid_total = 0

    tox21, inv = load_tox21(raw_dir / "tox21.csv")
    invalid_total += inv
    clintox, inv = load_clintox(raw_dir / "clintox.csv")
    invalid_total += inv
    sider, inv, sider_classes = load_sider(raw_dir / "sider.csv")
    invalid_total += inv

    tox21, dup_tox21 = _merge_duplicates(tox21, TOX21_ENDPOINTS)
    clintox, dup_clintox = _merge_duplicates(clintox, ["CT_TOX"])
    sider, dup_sider = _merge_duplicates(sider, sider_classes)

    notes.append(
        "Duplicate canonical molecules collapsed with max-aggregation per endpoint: "
        f"tox21={dup_tox21}, clintox={dup_clintox}, sider={dup_sider}. "
        "A measured positive outranks a measured negative; NaN never overwrites a measurement."
    )

    # Outer join on structure. A molecule measured in Tox21 but absent from
    # ClinTox gets NaN for CT_TOX, which is exactly right: it was not tested.
    merged = tox21.merge(
        clintox[["canonical_smiles", "CT_TOX"]],
        on="canonical_smiles",
        how="outer",
    )
    # 'scaffold' may be missing for molecules contributed only by ClinTox.
    scaffold_map = (
        pd.concat(
            [
                tox21[["canonical_smiles", "scaffold"]],
                clintox[["canonical_smiles", "scaffold"]],
            ]
        )
        .dropna()
        .drop_duplicates("canonical_smiles")
        .set_index("canonical_smiles")["scaffold"]
    )
    merged["scaffold"] = merged["canonical_smiles"].map(scaffold_map)
    merged = merged.dropna(subset=["scaffold"]).reset_index(drop=True)
    merged = merged[["canonical_smiles", "scaffold", *MODELLED_ENDPOINTS]]

    notes.append(
        "Tox21 and ClinTox are outer-joined on canonical structure. Endpoints not "
        "measured for a given molecule remain NaN and are masked per endpoint during "
        "training and evaluation — they are never imputed as negatives."
    )
    notes.append(
        "SIDER is exported to adverse_effects.parquet as evidence only. Side-effect "
        "presence on an approved drug label is not a toxicity measurement, so it is "
        "excluded from every model target."
    )
    notes.append(
        "No drug-combination dataset is present. DrugComb, DrugCombDB and comparable "
        "combination-screening resources are not part of the source archive and were "
        "not reachable when this build ran, so every dataset here describes single "
        "molecules. No combination-effect or combination-toxicity model is trained, "
        "and pair-level assessment is evidence-retrieval based."
    )
    notes.append(
        "The legacy combined.csv is excluded. It merged Tox21, ClinTox and SIDER into "
        "one binary label and treated unmeasured assay cells as negatives, which makes "
        "the resulting target scientifically uninterpretable."
    )

    stats: list[EndpointStats] = []
    for ep in MODELLED_ENDPOINTS:
        col = merged[ep]
        n_pos = int((col == 1.0).sum())
        n_neg = int((col == 0.0).sum())
        n_mis = int(col.isna().sum())
        stats.append(
            EndpointStats(
                endpoint=ep,
                source="ClinTox" if ep == "CT_TOX" else "Tox21",
                n_labelled=n_pos + n_neg,
                n_positive=n_pos,
                n_negative=n_neg,
                n_missing=n_mis,
                positive_rate=round(n_pos / (n_pos + n_neg), 6) if (n_pos + n_neg) else 0.0,
            )
        )

    merged.to_parquet(out_dir / "endpoints.parquet", index=False)
    sider_out = sider[["canonical_smiles", *sider_classes]]
    sider_out.to_parquet(out_dir / "adverse_effects.parquet", index=False)

    report = BuildReport(
        featurizer_version=FEATURIZER_VERSION,
        n_unique_molecules=int(len(merged)),
        n_invalid_smiles=invalid_total,
        n_duplicate_smiles_collapsed=dup_tox21 + dup_clintox + dup_sider,
        n_scaffolds=int(merged["scaffold"].nunique()),
        endpoints=[
            {**asdict(s), "imbalance_ratio": round(s.imbalance_ratio, 2)} for s in stats
        ],
        sider_rows=int(len(sider_out)),
        sider_classes=len(sider_classes),
        notes=notes,
    )

    manifest = {
        "schema_version": 1,
        "featurizer_version": FEATURIZER_VERSION,
        "sources": {
            "tox21.csv": {
                "dataset": "Tox21 (MoleculeNet distribution)",
                "license": "Public domain (US Government work)",
                "endpoints": list(TOX21_ENDPOINTS),
            },
            "clintox.csv": {
                "dataset": "ClinTox (MoleculeNet)",
                "license": "MIT",
                "endpoints": ["CT_TOX"],
                "excluded_columns": ["FDA_APPROVED"],
            },
            "sider.csv": {
                "dataset": "SIDER 4.1 (MoleculeNet distribution)",
                "license": "CC BY-NC-SA 4.0 — non-commercial",
                "role": "adverse-effect evidence only; not a model target",
                "n_classes": len(sider_classes),
            },
            "BBBP.csv": {
                "dataset": "BBBP (MoleculeNet)",
                "license": "MIT",
                "role": "blood-brain-barrier permeability; retained but not a toxicity endpoint",
            },
        },
        "endpoint_definitions": ENDPOINT_DEFINITIONS,
        "report": asdict(report),
    }
    (manifest_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2))
    return report


def main() -> None:
    import argparse

    root = Path(__file__).resolve().parents[4]
    parser = argparse.ArgumentParser(description="Build processed datasets from raw CSVs.")
    parser.add_argument("--raw", type=Path, default=root / "datasets" / "raw")
    parser.add_argument("--out", type=Path, default=root / "datasets" / "processed")
    parser.add_argument("--manifests", type=Path, default=root / "datasets" / "manifests")
    args = parser.parse_args()

    report = build(args.raw, args.out, args.manifests)
    print(f"Molecules: {report.n_unique_molecules}  Scaffolds: {report.n_scaffolds}")
    print(f"Invalid SMILES dropped: {report.n_invalid_smiles}")
    print(f"{'endpoint':<16}{'labelled':>10}{'pos':>8}{'neg':>8}{'missing':>9}{'pos_rate':>10}")
    for ep in report.endpoints:
        print(
            f"{ep['endpoint']:<16}{ep['n_labelled']:>10}{ep['n_positive']:>8}"
            f"{ep['n_negative']:>8}{ep['n_missing']:>9}{ep['positive_rate']:>10.4f}"
        )
    print(f"SIDER evidence rows: {report.sider_rows} across {report.sider_classes} classes")


if __name__ == "__main__":
    main()
