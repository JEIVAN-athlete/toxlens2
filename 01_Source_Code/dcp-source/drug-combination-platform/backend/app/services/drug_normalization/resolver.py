"""Ingredient identity resolution.

Resolution order, with the strongest identity source first:

1. **Direct SMILES input** — if the user typed a structure, that *is* the
   identity; RDKit canonicalises it and no name lookup is needed.
2. **Offline curated catalogue** — synonym index over the shipped reference
   data. Instant, deterministic, works without network.
3. **PubChem** — authoritative name-to-structure resolution.
4. **ChEMBL** — adds development phase, approval year and curated mechanisms.

The result always states which sources contributed, so a researcher can see
whether an identity came from a live authority or from offline reference data.
When nothing resolves, the service says so and the analysis stops: it never
proceeds with a guessed structure.

Salt, isomer and form handling is explicit. "Metoprolol succinate" and
"metoprolol tartrate" resolve to the same active moiety but are recorded as
distinct input forms, because the distinction matters for both dosing and
formulation.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import DrugNotResolvedError, SourceStatus
from app.core.evidence import Provenance, SourceType
from app.core.logging import get_logger
from app.data import reference_data as ref
from app.ml.preprocessing.featurizer import (
    InvalidMoleculeError,
    MoleculeIdentity,
    descriptor_profile,
)
from app.services.evidence_retrieval.sources import ChemblClient, PubChemClient

logger = get_logger(__name__)

#: Salt and hydrate forms that qualify an active moiety without changing it.
SALT_FORMS: tuple[str, ...] = (
    "hydrochloride", "hcl", "sodium", "potassium", "calcium", "magnesium",
    "sulfate", "sulphate", "besylate", "mesylate", "maleate", "tartrate",
    "succinate", "fumarate", "citrate", "acetate", "phosphate", "nitrate",
    "bromide", "hydrobromide", "bitartrate", "bisulfate", "tosylate",
    "monohydrate", "dihydrate", "trihydrate", "anhydrous", "oxalate",
    "pamoate", "valerate", "propionate", "stearate", "gluconate",
)

#: Stereochemical and isomeric qualifiers.
STEREO_PREFIXES: tuple[str, ...] = (
    "levo", "dextro", "l-", "d-", "r-", "s-", "rac-", "racemic", "es", "ar",
)

_SMILES_CHARS = re.compile(r"^[A-Za-z0-9@+\-\[\]\(\)=#$%:/\\.*]+$")


def looks_like_smiles(text: str) -> bool:
    """Heuristic for distinguishing a typed structure from a typed name.

    Conservative on purpose: a false positive here would send a drug name into
    the SMILES parser and produce a confusing error, so the test demands
    structural punctuation or an element pattern that names do not have.
    """
    t = text.strip()
    if not t or " " in t or not _SMILES_CHARS.match(t):
        return False
    if any(c in t for c in "=#()[]@\\/"):
        return True
    # Short all-caps-ish token of organic subset symbols, e.g. "CCO".
    return len(t) >= 2 and all(c in "CNOSPFIBrclnosi123456789" for c in t) and t[0].isupper()


class FormAnnotation(BaseModel):
    """What the user's input string said about salt, hydrate and stereochemistry."""

    raw_input: str
    base_name: str
    salt_or_hydrate: str | None = None
    stereochemistry: str | None = None
    notes: list[str] = Field(default_factory=list)

    @property
    def is_qualified(self) -> bool:
        return bool(self.salt_or_hydrate or self.stereochemistry)


def annotate_form(raw: str) -> FormAnnotation:
    tokens = ref.normalise_key(raw).split()
    salt: str | None = None
    stereo: str | None = None
    notes: list[str] = []

    kept: list[str] = []
    for tok in tokens:
        if tok in SALT_FORMS:
            salt = tok
            continue
        kept.append(tok)

    base = " ".join(kept) or ref.normalise_key(raw)

    for prefix in STEREO_PREFIXES:
        if base.startswith(prefix) and len(base) > len(prefix) + 2:
            stereo = prefix.rstrip("-")
            break

    if salt:
        notes.append(
            f"Input specifies the {salt} form. The active moiety is the same, but salt "
            f"choice affects solubility, dissolution rate, hygroscopicity, stability and "
            f"the salt-corrected dose, so it is carried through the formulation assessment."
        )
    if stereo:
        notes.append(
            f"Input carries the stereochemical qualifier '{stereo}'. Enantiomers can differ "
            f"in potency, metabolism and toxicity, so the qualifier is retained rather than "
            f"normalised away."
        )
    return FormAnnotation(
        raw_input=raw, base_name=base, salt_or_hydrate=salt, stereochemistry=stereo, notes=notes
    )


class ResolvedIngredient(BaseModel):
    """A normalised active pharmaceutical ingredient identity."""

    query: str
    resolved: bool
    preferred_name: str
    form: FormAnnotation

    # -- structure (may be absent; never guessed) -------------------------
    smiles: str | None = None
    canonical_smiles: str | None = None
    inchikey: str | None = None
    #: InChIKey of the salt-stripped, neutralised active moiety.
    parent_inchikey: str | None = None
    salt_components: list[str] = Field(default_factory=list)
    molecular_formula: str | None = None
    molecular_weight: float | None = None
    scaffold: str | None = None
    descriptors: dict[str, float] = Field(default_factory=dict)
    structure_source: str | None = None

    # -- identifiers ------------------------------------------------------
    pubchem_cid: int | None = None
    chembl_id: str | None = None
    synonyms: list[str] = Field(default_factory=list)

    # -- pharmacology -----------------------------------------------------
    therapeutic_class: str | None = None
    mechanism: str | None = None
    targets: list[str] = Field(default_factory=list)
    pathways: list[str] = Field(default_factory=list)
    indications: list[str] = Field(default_factory=list)
    cyp: dict[str, Any] = Field(default_factory=dict)
    transporters: dict[str, list[str]] = Field(default_factory=dict)
    pd_effects: list[str] = Field(default_factory=list)
    adverse_effects: list[dict[str, str]] = Field(default_factory=list)
    formulation: dict[str, Any] = Field(default_factory=dict)
    narrow_therapeutic_index: bool = False
    activation_dependent_on: list[str] = Field(default_factory=list)
    metabolism_notes: str | None = None
    max_phase: float | None = None
    first_approval: int | None = None

    # -- provenance -------------------------------------------------------
    catalogue_key: str | None = None
    sources_used: list[str] = Field(default_factory=list)
    source_statuses: list[SourceStatus] = Field(default_factory=list)
    unresolved_reason: str | None = None
    #: Fields the platform could not populate, surfaced in the UI as gaps.
    missing_information: list[str] = Field(default_factory=list)

    @property
    def has_structure(self) -> bool:
        return bool(self.canonical_smiles)

    def provenance(self) -> Provenance:
        if self.pubchem_cid:
            return Provenance(
                source_type=SourceType.PUBCHEM,
                source_name="PubChem",
                identifier=f"CID {self.pubchem_cid}",
                url=f"https://pubchem.ncbi.nlm.nih.gov/compound/{self.pubchem_cid}",
                title=self.preferred_name,
            )
        return Provenance(
            source_type=SourceType.CURATED_REFERENCE,
            source_name="Curated reference data (offline)",
            identifier=self.catalogue_key,
            title=self.preferred_name,
        )


class DrugResolver:
    """Resolves ingredient names and structures, degrading gracefully offline."""

    def __init__(
        self,
        *,
        pubchem: PubChemClient | None = None,
        chembl: ChemblClient | None = None,
    ) -> None:
        self._pubchem = pubchem
        self._chembl = chembl

    # -- suggestions for the autocomplete field ---------------------------

    @staticmethod
    def suggest(prefix: str, limit: int = 12) -> list[dict[str, str]]:
        """Offline-first autocomplete over the curated catalogue."""
        q = ref.normalise_key(prefix)
        if not q:
            return []
        starts: list[tuple[str, str]] = []
        contains: list[tuple[str, str]] = []
        for name, key in ref.SYNONYM_INDEX.items():
            if name.startswith(q):
                starts.append((name, key))
            elif q in name:
                contains.append((name, key))

        seen: set[str] = set()
        out: list[dict[str, str]] = []
        for name, key in starts + contains:
            if key in seen:
                continue
            seen.add(key)
            record = ref.INGREDIENTS[key]
            out.append(
                {
                    "key": key,
                    "name": record["preferred_name"],
                    "matched_on": name,
                    "therapeutic_class": record.get("therapeutic_class", ""),
                    "source": "curated_reference",
                }
            )
            if len(out) >= limit:
                break
        return out

    # -- resolution -------------------------------------------------------

    def _from_catalogue(self, key: str, form: FormAnnotation, query: str) -> ResolvedIngredient:
        record = ref.INGREDIENTS[key]
        resolved = ResolvedIngredient(
            query=query,
            resolved=True,
            preferred_name=record["preferred_name"],
            form=form,
            catalogue_key=key,
            therapeutic_class=record.get("therapeutic_class"),
            mechanism=record.get("mechanism"),
            targets=list(record.get("targets", [])),
            pathways=list(record.get("pathways", [])),
            indications=list(record.get("indications", [])),
            cyp=dict(record.get("cyp", {})),
            transporters=dict(record.get("transporters", {})),
            pd_effects=list(record.get("pd_effects", [])),
            adverse_effects=list(record.get("adverse_effects", [])),
            formulation=dict(record.get("formulation", {})),
            narrow_therapeutic_index=bool(record.get("narrow_therapeutic_index", False)),
            activation_dependent_on=list(record.get("activation_dependent_on", [])),
            metabolism_notes=record.get("metabolism_notes"),
            synonyms=list(record.get("synonyms", [])),
            sources_used=["curated_reference"],
        )
        if record.get("smiles"):
            self._attach_structure(resolved, record["smiles"], "curated_reference")
        return resolved

    @staticmethod
    def _attach_structure(target: ResolvedIngredient, smiles: str, source: str) -> None:
        try:
            identity = MoleculeIdentity.from_smiles(smiles)
        except InvalidMoleculeError as exc:
            logger.warning("Structure from %s failed to parse: %s", source, exc)
            return
        target.smiles = smiles
        target.canonical_smiles = identity.canonical_smiles
        target.inchikey = identity.inchikey
        target.parent_inchikey = identity.parent_inchikey or None
        target.salt_components = list(identity.salt_components)
        if identity.is_multi_component:
            target.missing_information.append(
                "The supplied structure contains more than one component. The active "
                "moiety was taken as the largest covalent fragment; salt form affects "
                "solubility, dissolution and stability and is carried into the "
                "formulation assessment."
            )
        target.molecular_formula = identity.molecular_formula
        target.molecular_weight = identity.molecular_weight
        target.scaffold = identity.scaffold
        target.descriptors = descriptor_profile(identity.canonical_smiles)
        target.structure_source = source

    async def resolve(self, query: str) -> ResolvedIngredient:
        raw = (query or "").strip()
        if not raw:
            raise DrugNotResolvedError("An ingredient name or SMILES string is required.")

        # 1. A typed structure is its own identity.
        if looks_like_smiles(raw):
            try:
                identity = MoleculeIdentity.from_smiles(raw)
            except InvalidMoleculeError as exc:
                raise DrugNotResolvedError(
                    f"Input looked like a chemical structure but could not be parsed: {exc}",
                    detail={"query": raw},
                ) from exc
            result = ResolvedIngredient(
                query=raw,
                resolved=True,
                preferred_name=f"Structure {identity.inchikey[:14]}",
                form=annotate_form(raw),
                sources_used=["user_supplied_structure"],
            )
            self._attach_structure(result, raw, "user_supplied_structure")
            result.missing_information.append(
                "Identity was supplied as a structure only, so no name, therapeutic class, "
                "metabolic profile or label information is available from the offline "
                "catalogue. Pharmacological context must be retrieved from external sources."
            )
            await self._enrich_from_external(result, by_structure=True)
            return result

        form = annotate_form(raw)

        # 2. Offline curated catalogue.
        key = ref.SYNONYM_INDEX.get(form.base_name) or ref.SYNONYM_INDEX.get(
            ref.normalise_key(raw)
        )
        if key:
            result = self._from_catalogue(key, form, raw)
            await self._enrich_from_external(result)
            self._note_gaps(result)
            return result

        # 3./4. External authorities only.
        result = ResolvedIngredient(
            query=raw, resolved=False, preferred_name=raw.title(), form=form
        )
        await self._enrich_from_external(result)

        if not result.resolved:
            result.unresolved_reason = (
                f"'{raw}' was not found in the offline reference catalogue, and external "
                f"sources could not confirm an identity. The analysis cannot proceed with "
                f"an unverified ingredient. Supply a SMILES structure, or check the "
                f"international non-proprietary name."
            )
            raise DrugNotResolvedError(
                result.unresolved_reason,
                detail={
                    "query": raw,
                    "source_statuses": [s.model_dump() for s in result.source_statuses],
                    "suggestions": self.suggest(raw[:4]),
                },
            )
        self._note_gaps(result)
        return result

    async def _enrich_from_external(
        self, result: ResolvedIngredient, *, by_structure: bool = False
    ) -> None:
        """Add live-source detail where available. Never overwrites a verified structure."""
        name = result.form.base_name if not by_structure else None

        if self._pubchem is not None and name:
            compound = await self._pubchem.compound_by_name(name)
            result.source_statuses.extend(self._pubchem.statuses)
            self._pubchem.statuses = []
            if compound:
                result.resolved = True
                result.pubchem_cid = compound.cid
                result.sources_used.append("pubchem")
                if compound.iupac_name and result.preferred_name.startswith("Structure "):
                    result.preferred_name = compound.iupac_name
                for syn in compound.synonyms:
                    if syn.lower() not in {s.lower() for s in result.synonyms}:
                        result.synonyms.append(syn)
                if not result.has_structure and compound.best_smiles:
                    self._attach_structure(result, compound.best_smiles, "pubchem")

        if self._chembl is not None and name:
            molecule = await self._chembl.molecule_by_name(name)
            result.source_statuses.extend(self._chembl.statuses)
            self._chembl.statuses = []
            if molecule:
                result.resolved = True
                result.chembl_id = molecule.molecule_chembl_id
                result.sources_used.append("chembl")
                result.max_phase = molecule.max_phase
                result.first_approval = molecule.first_approval
                if not result.has_structure and molecule.canonical_smiles:
                    self._attach_structure(result, molecule.canonical_smiles, "chembl")
                mechanisms = await self._chembl.mechanisms(molecule.molecule_chembl_id)
                result.source_statuses.extend(self._chembl.statuses)
                self._chembl.statuses = []
                for mech in mechanisms:
                    if mech.target_name and mech.target_name not in result.targets:
                        result.targets.append(mech.target_name)
                    if mech.mechanism_of_action and not result.mechanism:
                        result.mechanism = mech.mechanism_of_action
                for indication in await self._chembl.indications(
                    molecule.molecule_chembl_id
                ):
                    if indication not in result.indications:
                        result.indications.append(indication)
                result.source_statuses.extend(self._chembl.statuses)
                self._chembl.statuses = []

    @staticmethod
    def _note_gaps(result: ResolvedIngredient) -> None:
        """Record what could not be populated, so the UI shows gaps rather than blanks."""
        if not result.has_structure:
            result.missing_information.append(
                "No chemical structure could be resolved for this ingredient, so "
                "structure-based descriptors and model predictions are unavailable."
            )
        if not result.cyp.get("substrate") and not result.cyp.get("inhibitor"):
            result.missing_information.append(
                "No cytochrome P450 substrate or inhibition data is recorded for this "
                "ingredient in the available sources. Absence of data is not evidence of "
                "absence of interaction."
            )
        if not result.adverse_effects:
            result.missing_information.append(
                "No adverse-effect profile was retrieved for this ingredient."
            )
        if "pubchem" not in result.sources_used and "chembl" not in result.sources_used:
            result.missing_information.append(
                "External sources (PubChem, ChEMBL) did not contribute to this identity; "
                "it rests on offline curated reference data only."
            )


def check_distinct(a: ResolvedIngredient, b: ResolvedIngredient) -> str | None:
    """Detect accidental duplicate ingredient selection.

    Compares at three levels, because a user can reach the same active moiety
    by three different routes: the same catalogue entry, the same structure, or
    two salt forms of one moiety.
    """
    if a.catalogue_key and a.catalogue_key == b.catalogue_key:
        return (
            f"Both ingredients resolve to the same active moiety "
            f"({a.preferred_name}). A combination requires two distinct ingredients."
        )
    if a.inchikey and a.inchikey == b.inchikey:
        return (
            f"Both ingredients resolve to the same chemical structure "
            f"(InChIKey {a.inchikey}). A combination requires two distinct ingredients."
        )
    parent_a = a.parent_inchikey or a.inchikey
    parent_b = b.parent_inchikey or b.inchikey
    if parent_a and parent_b and parent_a == parent_b:
        return (
            f"Both ingredients reduce to the same active moiety once salt form and "
            f"charge state are normalised ({a.preferred_name} vs {b.preferred_name}). "
            f"Two salt forms of one ingredient are not a combination of two "
            f"ingredients."
        )
    if (
        parent_a
        and parent_b
        and parent_a.split("-")[0] == parent_b.split("-")[0]
    ):
        return (
            f"The two ingredients share the same InChIKey skeleton "
            f"({parent_a.split('-')[0]}), which means they are the same molecular "
            f"connectivity differing only in salt, isotope or stereochemistry "
            f"({a.preferred_name} vs {b.preferred_name}). Confirm this is intentional."
        )
    return None


__all__ = [
    "DrugResolver",
    "FormAnnotation",
    "ResolvedIngredient",
    "SALT_FORMS",
    "annotate_form",
    "check_distinct",
    "looks_like_smiles",
]
