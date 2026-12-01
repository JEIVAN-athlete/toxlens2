"""Single source of truth for molecular featurisation.

The legacy ToxLens project duplicated ``atom_features`` in both ``dataset.py``
and ``predict.py``. A one-sided edit would silently break train/inference
parity. This module exists exactly once and is imported by the training
pipeline, the evaluation pipeline and the inference service alike.

Feature vector layout (deterministic, order-stable):
    [0 : n_bits]              Morgan/ECFP4 count-based fingerprint, folded
    [n_bits : n_bits + n_desc] RDKit physicochemical descriptors

Changing anything here invalidates existing model artifacts, so the layout is
hashed into ``FEATURIZER_VERSION`` and recorded in every artifact's metadata.
Inference refuses to run a model whose recorded version does not match.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

from rdkit import Chem, RDLogger
from rdkit.Chem import Crippen, Descriptors, Lipinski, rdFingerprintGenerator
from rdkit.Chem.Scaffolds import MurckoScaffold

RDLogger.DisableLog("rdApp.*")

FP_RADIUS = 2
FP_BITS = 2048

# (name, callable) — order is part of the contract.
DESCRIPTORS: tuple[tuple[str, object], ...] = (
    ("MolWt", Descriptors.MolWt),
    ("HeavyAtomCount", lambda m: float(m.GetNumHeavyAtoms())),
    ("MolLogP", Crippen.MolLogP),
    ("MolMR", Crippen.MolMR),
    ("TPSA", Descriptors.TPSA),
    ("NumHDonors", Lipinski.NumHDonors),
    ("NumHAcceptors", Lipinski.NumHAcceptors),
    ("NumRotatableBonds", Lipinski.NumRotatableBonds),
    ("RingCount", Lipinski.RingCount),
    ("NumAromaticRings", Lipinski.NumAromaticRings),
    ("NumSaturatedRings", Lipinski.NumSaturatedRings),
    ("NumAliphaticRings", Lipinski.NumAliphaticRings),
    ("FractionCSP3", Descriptors.FractionCSP3),
    ("HeteroatomCount", Lipinski.NumHeteroatoms),
    ("NHOHCount", Lipinski.NHOHCount),
    ("NOCount", Lipinski.NOCount),
    ("FormalCharge", lambda m: float(Chem.GetFormalCharge(m))),
    ("BalabanJ", Descriptors.BalabanJ),
    ("BertzCT", Descriptors.BertzCT),
    ("Chi0v", Descriptors.Chi0v),
    ("Chi1v", Descriptors.Chi1v),
    ("Kappa1", Descriptors.Kappa1),
    ("Kappa2", Descriptors.Kappa2),
    ("HallKierAlpha", Descriptors.HallKierAlpha),
    ("LabuteASA", Descriptors.LabuteASA),
    ("MaxPartialCharge", Descriptors.MaxPartialCharge),
    ("MinPartialCharge", Descriptors.MinPartialCharge),
    ("NumRadicalElectrons", lambda m: float(Descriptors.NumRadicalElectrons(m))),
    ("NumValenceElectrons", lambda m: float(Descriptors.NumValenceElectrons(m))),
    ("QED", Descriptors.qed),
)

DESCRIPTOR_NAMES: tuple[str, ...] = tuple(name for name, _ in DESCRIPTORS)
N_DESCRIPTORS = len(DESCRIPTORS)
N_FEATURES = FP_BITS + N_DESCRIPTORS

FEATURE_NAMES: tuple[str, ...] = tuple(
    [f"ecfp_{i}" for i in range(FP_BITS)] + [f"desc_{n}" for n in DESCRIPTOR_NAMES]
)


def _compute_version() -> str:
    spec = f"ecfp:r={FP_RADIUS}:bits={FP_BITS}:counts=1|desc:" + ",".join(DESCRIPTOR_NAMES)
    return hashlib.sha256(spec.encode()).hexdigest()[:16]


FEATURIZER_VERSION = _compute_version()

_GENERATOR = rdFingerprintGenerator.GetMorganGenerator(
    radius=FP_RADIUS, fpSize=FP_BITS
)


class InvalidMoleculeError(ValueError):
    """Raised when a SMILES string cannot be parsed by RDKit."""


def parse_smiles(smiles: str) -> Chem.Mol:
    """Parse and sanitise a SMILES string.

    Raises ``InvalidMoleculeError`` rather than returning ``None``, so callers
    cannot accidentally propagate a null molecule into a feature vector.
    """
    if not isinstance(smiles, str) or not smiles.strip():
        raise InvalidMoleculeError("Empty SMILES string.")
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None:
        raise InvalidMoleculeError(f"RDKit could not parse SMILES: {smiles!r}")
    return mol


def canonical_smiles(smiles: str) -> str:
    """Canonical SMILES — the only safe key for molecular deduplication.

    The legacy pipeline deduplicated on the raw input string, so the same
    molecule written two ways survived twice.
    """
    return Chem.MolToSmiles(parse_smiles(smiles))


def murcko_scaffold(smiles: str) -> str:
    """Bemis-Murcko scaffold SMILES, used for leakage-free dataset splitting.

    Molecules with no ring system yield an empty scaffold; those are grouped
    under the sentinel ``"<acyclic>"`` so they stay in a single split rather
    than being spread across train and test as thousands of singletons.
    """
    mol = parse_smiles(smiles)
    try:
        scaffold = MurckoScaffold.MurckoScaffoldSmiles(mol=mol, includeChirality=False)
    except Exception:  # RDKit can fail on pathological valences
        scaffold = ""
    return scaffold if scaffold else "<acyclic>"


def fingerprint(mol: Chem.Mol) -> np.ndarray:
    """Count-based folded Morgan fingerprint as a dense float32 vector."""
    counts = _GENERATOR.GetCountFingerprintAsNumPy(mol)
    return counts.astype(np.float32, copy=False)


def descriptors(mol: Chem.Mol) -> np.ndarray:
    """RDKit descriptor block. Non-finite values are mapped to 0.0.

    ``MaxPartialCharge``/``MinPartialCharge`` return NaN for molecules that
    Gasteiger charges cannot be assigned to, so this guard is load-bearing:
    an unguarded NaN propagates silently through tree ensembles.
    """
    out = np.zeros(N_DESCRIPTORS, dtype=np.float32)
    for i, (_, fn) in enumerate(DESCRIPTORS):
        try:
            value = float(fn(mol))
        except Exception:
            value = 0.0
        out[i] = value if np.isfinite(value) else 0.0
    return out


def featurize_mol(mol: Chem.Mol) -> np.ndarray:
    return np.concatenate([fingerprint(mol), descriptors(mol)])


def featurize(smiles: str) -> np.ndarray:
    """SMILES -> feature vector of length ``N_FEATURES``."""
    return featurize_mol(parse_smiles(smiles))


def featurize_many(smiles_list: Sequence[str]) -> tuple[np.ndarray, list[int]]:
    """Featurise a batch, reporting which rows failed instead of dropping silently.

    Returns ``(matrix, failed_indices)``. ``matrix`` has one row per *successful*
    molecule, in input order.
    """
    rows: list[np.ndarray] = []
    failed: list[int] = []
    for i, smi in enumerate(smiles_list):
        try:
            rows.append(featurize(smi))
        except InvalidMoleculeError:
            failed.append(i)
    matrix = (
        np.vstack(rows) if rows else np.zeros((0, N_FEATURES), dtype=np.float32)
    )
    return matrix, failed


# --------------------------------------------------------------------------
# Binary fingerprints for similarity / applicability-domain work
# --------------------------------------------------------------------------


def binary_fingerprint(mol: Chem.Mol) -> np.ndarray:
    """Folded binary ECFP4 as a uint8 vector, for Tanimoto similarity."""
    bits = _GENERATOR.GetFingerprintAsNumPy(mol)
    return bits.astype(np.uint8, copy=False)


def tanimoto(a: np.ndarray, b: np.ndarray) -> float:
    """Tanimoto coefficient between two binary fingerprint vectors."""
    inter = float(np.bitwise_and(a, b).sum())
    union = float(np.bitwise_or(a, b).sum())
    return inter / union if union else 0.0


def tanimoto_to_matrix(query: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Tanimoto of one query against every row of a binary reference matrix.

    Vectorised: ``|A ∩ B| / (|A| + |B| - |A ∩ B|)``.
    """
    if reference.size == 0:
        return np.zeros(0, dtype=np.float32)
    q = query.astype(np.float32)
    ref = reference.astype(np.float32)
    inter = ref @ q
    union = ref.sum(axis=1) + q.sum() - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        sim = np.where(union > 0, inter / union, 0.0)
    return sim.astype(np.float32)


def parent_fragment(mol: "Chem.Mol") -> tuple["Chem.Mol", list[str]]:
    """Return the active moiety and any counter-ion / co-former fragments.

    The parent is taken as the fragment with the most heavy atoms and is then
    neutralised, so a hydrochloride, a sodium salt and the free acid or base of
    one drug all reduce to the same parent structure. The discarded fragments
    are returned rather than dropped silently, because the salt form changes
    solubility, dissolution and stability and so belongs in the formulation
    assessment.
    """
    from rdkit.Chem.MolStandardize import rdMolStandardize

    fragments = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=True)
    components: list[str] = []
    parent = mol
    if len(fragments) > 1:
        ordered = sorted(fragments, key=lambda m: (m.GetNumHeavyAtoms(), Chem.MolToSmiles(m)), reverse=True)
        parent = ordered[0]
        components = [Chem.MolToSmiles(f) for f in ordered[1:]]
    try:
        neutral = rdMolStandardize.Uncharger().uncharge(Chem.Mol(parent))
        if neutral is not None:
            Chem.SanitizeMol(neutral)
            parent = neutral
    except Exception:  # pragma: no cover - standardiser edge cases
        pass
    return parent, components


@dataclass(frozen=True)
class MoleculeIdentity:
    """Normalised chemical identity derived purely from structure."""

    input_smiles: str
    canonical_smiles: str
    inchikey: str
    molecular_formula: str
    molecular_weight: float
    scaffold: str
    #: Largest covalent fragment, neutralised: the active moiety independent of
    #: salt form. Two salts of one drug share a parent InChIKey, which is how
    #: an accidental duplicate ingredient selection is detected.
    parent_smiles: str = ""
    parent_inchikey: str = ""
    is_multi_component: bool = False
    salt_components: tuple[str, ...] = ()

    @classmethod
    def from_smiles(cls, smiles: str) -> "MoleculeIdentity":
        from rdkit.Chem import rdMolDescriptors

        mol = parse_smiles(smiles)
        parent, components = parent_fragment(mol)
        return cls(
            input_smiles=smiles,
            canonical_smiles=Chem.MolToSmiles(mol),
            inchikey=Chem.MolToInchiKey(mol),
            molecular_formula=rdMolDescriptors.CalcMolFormula(mol),
            molecular_weight=round(float(Descriptors.MolWt(mol)), 4),
            scaffold=murcko_scaffold(smiles),
            parent_smiles=Chem.MolToSmiles(parent),
            parent_inchikey=Chem.MolToInchiKey(parent),
            is_multi_component=bool(components),
            salt_components=tuple(components),
        )


def descriptor_profile(smiles: str) -> dict[str, float]:
    """Named descriptor dictionary for display in the UI and reports."""
    mol = parse_smiles(smiles)
    values = descriptors(mol)
    return {name: round(float(v), 4) for name, v in zip(DESCRIPTOR_NAMES, values)}


__all__ = [
    "DESCRIPTOR_NAMES",
    "FEATURE_NAMES",
    "FEATURIZER_VERSION",
    "FP_BITS",
    "FP_RADIUS",
    "InvalidMoleculeError",
    "MoleculeIdentity",
    "N_DESCRIPTORS",
    "N_FEATURES",
    "binary_fingerprint",
    "canonical_smiles",
    "descriptor_profile",
    "descriptors",
    "featurize",
    "featurize_many",
    "featurize_mol",
    "fingerprint",
    "murcko_scaffold",
    "parse_smiles",
    "tanimoto",
    "tanimoto_to_matrix",
]
