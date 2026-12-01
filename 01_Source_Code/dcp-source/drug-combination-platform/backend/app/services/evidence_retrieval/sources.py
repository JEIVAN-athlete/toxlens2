"""Clients for PubChem, ChEMBL and Europe PMC.

Each client returns typed, provenance-carrying records, or ``None`` when the
source could not answer. No client ever fabricates a field, and no client
guesses an identifier it did not receive.

PubChem property-name note: PubChem renamed the SMILES properties
(``CanonicalSMILES`` → ``SMILES``, ``IsomericSMILES`` → ``ConnectivitySMILES``)
while keeping the old names working for a transition period. The client
requests the modern names and falls back to the legacy names if the response
does not contain them, so it works against either generation of the API.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.evidence import (
    EvidenceGrade,
    EvidenceItem,
    Provenance,
    SourceType,
)
from app.core.logging import get_logger
from app.services.evidence_retrieval.http_client import ScientificApiClient

logger = get_logger(__name__)


def _now_iso() -> str:
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# PubChem
# ---------------------------------------------------------------------------


class PubChemCompound(BaseModel):
    cid: int
    name_queried: str
    iupac_name: str | None = None
    canonical_smiles: str | None = None
    isomeric_smiles: str | None = None
    inchi_key: str | None = None
    molecular_formula: str | None = None
    molecular_weight: float | None = None
    xlogp: float | None = None
    tpsa: float | None = None
    hbond_donors: int | None = None
    hbond_acceptors: int | None = None
    synonyms: list[str] = Field(default_factory=list)

    @property
    def url(self) -> str:
        return f"https://pubchem.ncbi.nlm.nih.gov/compound/{self.cid}"

    @property
    def best_smiles(self) -> str | None:
        return self.isomeric_smiles or self.canonical_smiles


class PubChemClient(ScientificApiClient):
    source_name = "PubChem"

    MODERN_PROPERTIES = (
        "IUPACName,SMILES,ConnectivitySMILES,InChIKey,MolecularFormula,"
        "MolecularWeight,XLogP,TPSA,HBondDonorCount,HBondAcceptorCount"
    )
    LEGACY_PROPERTIES = (
        "IUPACName,CanonicalSMILES,IsomericSMILES,InChIKey,MolecularFormula,"
        "MolecularWeight,XLogP,TPSA,HBondDonorCount,HBondAcceptorCount"
    )

    async def cids_for_name(self, name: str) -> list[int]:
        base = self.settings.pubchem_base_url
        body = await self.get_json(f"{base}/compound/name/{name}/cids/JSON")
        if not body:
            return []
        return [int(c) for c in body.get("IdentifierList", {}).get("CID", [])]

    async def _properties(self, cid: int) -> dict[str, Any] | None:
        base = self.settings.pubchem_base_url
        for props in (self.MODERN_PROPERTIES, self.LEGACY_PROPERTIES):
            body = await self.get_json(f"{base}/compound/cid/{cid}/property/{props}/JSON")
            if body:
                table = body.get("PropertyTable", {}).get("Properties", [])
                if table:
                    return table[0]
        return None

    async def synonyms(self, cid: int, limit: int = 25) -> list[str]:
        base = self.settings.pubchem_base_url
        body = await self.get_json(f"{base}/compound/cid/{cid}/synonyms/JSON")
        if not body:
            return []
        info = body.get("InformationList", {}).get("Information", [])
        if not info:
            return []
        return [str(s) for s in info[0].get("Synonym", [])[:limit]]

    async def compound_by_name(self, name: str) -> PubChemCompound | None:
        """Resolve an ingredient name to a single PubChem compound record."""
        cids = await self.cids_for_name(name)
        if not cids:
            return None
        cid = cids[0]
        props = await self._properties(cid)
        if props is None:
            return None
        return PubChemCompound(
            cid=cid,
            name_queried=name,
            iupac_name=props.get("IUPACName"),
            # Accept either API generation.
            canonical_smiles=props.get("SMILES") or props.get("CanonicalSMILES"),
            isomeric_smiles=props.get("ConnectivitySMILES") or props.get("IsomericSMILES"),
            inchi_key=props.get("InChIKey"),
            molecular_formula=props.get("MolecularFormula"),
            molecular_weight=(
                float(props["MolecularWeight"]) if props.get("MolecularWeight") else None
            ),
            xlogp=props.get("XLogP"),
            tpsa=props.get("TPSA"),
            hbond_donors=props.get("HBondDonorCount"),
            hbond_acceptors=props.get("HBondAcceptorCount"),
            synonyms=await self.synonyms(cid),
        )

    def provenance(self, compound: PubChemCompound) -> Provenance:
        return Provenance(
            source_type=SourceType.PUBCHEM,
            source_name="PubChem",
            identifier=f"CID {compound.cid}",
            url=compound.url,
            title=compound.iupac_name or compound.name_queried,
            retrieved_at=_now_iso(),
        )


# ---------------------------------------------------------------------------
# ChEMBL
# ---------------------------------------------------------------------------


class ChemblMechanism(BaseModel):
    """A curated drug mechanism-of-action record from ChEMBL."""

    molecule_chembl_id: str
    mechanism_of_action: str | None = None
    action_type: str | None = None
    target_chembl_id: str | None = None
    target_name: str | None = None
    max_phase: float | None = None
    references: list[str] = Field(default_factory=list)


class ChemblMolecule(BaseModel):
    molecule_chembl_id: str
    pref_name: str | None = None
    max_phase: float | None = None
    molecule_type: str | None = None
    first_approval: int | None = None
    oral: bool | None = None
    parenteral: bool | None = None
    topical: bool | None = None
    black_box_warning: bool | None = None
    canonical_smiles: str | None = None
    inchi_key: str | None = None
    synonyms: list[str] = Field(default_factory=list)

    @property
    def url(self) -> str:
        return (
            "https://www.ebi.ac.uk/chembl/compound_report_card/"
            f"{self.molecule_chembl_id}/"
        )


class ChemblClient(ScientificApiClient):
    source_name = "ChEMBL"

    async def molecule_by_name(self, name: str) -> ChemblMolecule | None:
        base = self.settings.chembl_base_url
        body = await self.get_json(
            f"{base}/molecule",
            params={"pref_name__iexact": name, "format": "json", "limit": 1},
        )
        molecules = (body or {}).get("molecules") or []
        if not molecules:
            # Fall back to the free-text search endpoint.
            body = await self.get_json(
                f"{base}/molecule/search",
                params={"q": name, "format": "json", "limit": 1},
            )
            molecules = (body or {}).get("molecules") or []
        if not molecules:
            return None
        m = molecules[0]
        structures = m.get("molecule_structures") or {}
        props = m.get("molecule_properties") or {}
        return ChemblMolecule(
            molecule_chembl_id=m.get("molecule_chembl_id", ""),
            pref_name=m.get("pref_name"),
            max_phase=_as_float(m.get("max_phase")),
            molecule_type=m.get("molecule_type"),
            first_approval=m.get("first_approval"),
            oral=m.get("oral"),
            parenteral=m.get("parenteral"),
            topical=m.get("topical"),
            black_box_warning=bool(m.get("black_box_warning"))
            if m.get("black_box_warning") is not None
            else None,
            canonical_smiles=structures.get("canonical_smiles"),
            inchi_key=structures.get("standard_inchi_key"),
            synonyms=[
                s.get("molecule_synonym", "")
                for s in (m.get("molecule_synonyms") or [])
                if s.get("molecule_synonym")
            ][:25],
        ) if m.get("molecule_chembl_id") else None

    async def mechanisms(self, chembl_id: str) -> list[ChemblMechanism]:
        """Curated mechanism-of-action records. These are genuinely curated data,
        not predictions, so they carry an in-vitro-or-better grade downstream."""
        base = self.settings.chembl_base_url
        body = await self.get_json(
            f"{base}/mechanism",
            params={"molecule_chembl_id": chembl_id, "format": "json", "limit": 50},
        )
        out: list[ChemblMechanism] = []
        for row in (body or {}).get("mechanisms") or []:
            out.append(
                ChemblMechanism(
                    molecule_chembl_id=chembl_id,
                    mechanism_of_action=row.get("mechanism_of_action"),
                    action_type=row.get("action_type"),
                    target_chembl_id=row.get("target_chembl_id"),
                    max_phase=_as_float(row.get("max_phase")),
                    references=[
                        r.get("ref_url", "")
                        for r in (row.get("mechanism_refs") or [])
                        if r.get("ref_url")
                    ],
                )
            )
        # Resolve target names where a target id was returned.
        for mech in out:
            if mech.target_chembl_id:
                mech.target_name = await self.target_name(mech.target_chembl_id)
        return out

    async def target_name(self, target_chembl_id: str) -> str | None:
        base = self.settings.chembl_base_url
        body = await self.get_json(f"{base}/target/{target_chembl_id}", params={"format": "json"})
        return (body or {}).get("pref_name")

    async def indications(self, chembl_id: str) -> list[str]:
        base = self.settings.chembl_base_url
        body = await self.get_json(
            f"{base}/drug_indication",
            params={"molecule_chembl_id": chembl_id, "format": "json", "limit": 50},
        )
        seen: list[str] = []
        for row in (body or {}).get("drug_indications") or []:
            name = row.get("efo_term") or row.get("mesh_heading")
            if name and name not in seen:
                seen.append(name)
        return seen

    def provenance(self, molecule: ChemblMolecule) -> Provenance:
        return Provenance(
            source_type=SourceType.CHEMBL,
            source_name="ChEMBL",
            identifier=molecule.molecule_chembl_id,
            url=molecule.url,
            title=molecule.pref_name,
            retrieved_at=_now_iso(),
        )


def _as_float(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Europe PMC
# ---------------------------------------------------------------------------


class LiteratureRecord(BaseModel):
    """One publication record. ``abstract`` may be absent; it is never invented."""

    source: str
    external_id: str
    pmid: str | None = None
    doi: str | None = None
    title: str
    abstract: str | None = None
    journal: str | None = None
    publication_year: int | None = None
    publication_type: list[str] = Field(default_factory=list)
    authors: str | None = None
    is_open_access: bool = False
    cited_by_count: int | None = None

    @property
    def url(self) -> str:
        if self.doi:
            return f"https://doi.org/{self.doi}"
        if self.pmid:
            return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"
        return f"https://europepmc.org/article/{self.source}/{self.external_id}"

    @property
    def publication_date(self) -> date | None:
        return date(self.publication_year, 1, 1) if self.publication_year else None


#: Publication-type strings mapped onto the evidence vocabulary. Anything not
#: listed falls back to HUMAN_OBSERVATIONAL only when the abstract shows clear
#: clinical-study language; otherwise the record is graded as a hypothesis.
_PUBTYPE_GRADE: list[tuple[tuple[str, ...], EvidenceGrade]] = [
    (
        ("randomized controlled trial", "clinical trial", "controlled clinical trial"),
        EvidenceGrade.HUMAN_CLINICAL,
    ),
    (("meta-analysis", "systematic review"), EvidenceGrade.HUMAN_CLINICAL),
    (
        ("observational study", "case reports", "comparative study", "cohort studies"),
        EvidenceGrade.HUMAN_OBSERVATIONAL,
    ),
    (("review", "editorial", "comment", "letter"), EvidenceGrade.MECHANISTIC_HYPOTHESIS),
]

_IN_VITRO_CUES = (
    "in vitro",
    "human liver microsome",
    "recombinant cyp",
    "hepatocyte",
    "cell line",
    "caco-2",
    "transfected cell",
)
_ANIMAL_CUES = ("in rats", "in mice", "rat liver", "murine", "in dogs", "rabbits", "in vivo rat")
_CLINICAL_CUES = (
    "healthy volunteers",
    "healthy subjects",
    "in patients",
    "pharmacokinetic study in",
    "crossover study",
    "randomised",
    "randomized",
    "double-blind",
)


class EuropePmcClient(ScientificApiClient):
    source_name = "Europe PMC"

    async def search(self, query: str, *, page_size: int = 25) -> list[LiteratureRecord]:
        base = self.settings.europepmc_base_url
        body = await self.get_json(
            f"{base}/search",
            params={
                "query": query,
                "format": "json",
                "resultType": "core",
                "pageSize": min(page_size, 100),
            },
        )
        results = ((body or {}).get("resultList") or {}).get("result") or []
        out: list[LiteratureRecord] = []
        for row in results:
            title = (row.get("title") or "").strip()
            if not title:
                continue
            pub_types = [
                str(t)
                for t in ((row.get("pubTypeList") or {}).get("pubType") or [])
                if t
            ]
            out.append(
                LiteratureRecord(
                    source=row.get("source", "MED"),
                    external_id=str(row.get("id", "")),
                    pmid=str(row["pmid"]) if row.get("pmid") else None,
                    doi=row.get("doi"),
                    title=title,
                    abstract=(row.get("abstractText") or None),
                    journal=((row.get("journalInfo") or {}).get("journal") or {}).get("title"),
                    publication_year=_as_int(row.get("pubYear")),
                    publication_type=pub_types,
                    authors=row.get("authorString"),
                    is_open_access=str(row.get("isOpenAccess", "N")).upper() == "Y",
                    cited_by_count=_as_int(row.get("citedByCount")),
                )
            )
        if out:
            self._record("live", None, records=len(out))
        return out

    @staticmethod
    def grade_record(record: LiteratureRecord) -> tuple[EvidenceGrade, list[str]]:
        """Classify a publication's evidence grade conservatively.

        Publication-type metadata is trusted first because it is curated. Only
        if that is absent does the classifier look at abstract language, and a
        record with neither signal is graded ``MECHANISTIC_HYPOTHESIS`` — the
        weaker assumption — rather than being promoted on a guess.
        """
        limitations: list[str] = []
        types = " ".join(record.publication_type).lower()
        for cues, grade in _PUBTYPE_GRADE:
            if any(c in types for c in cues):
                if grade is EvidenceGrade.MECHANISTIC_HYPOTHESIS:
                    limitations.append(
                        "Narrative review or commentary — reports others' findings rather "
                        "than presenting primary measurements."
                    )
                return grade, limitations

        text = f"{record.title} {record.abstract or ''}".lower()
        if any(c in text for c in _CLINICAL_CUES):
            limitations.append(
                "Grade inferred from abstract language, not from curated publication-type "
                "metadata; verify the study design against the source."
            )
            return EvidenceGrade.HUMAN_CLINICAL, limitations
        if any(c in text for c in _ANIMAL_CUES):
            limitations.append("Animal study — interspecies extrapolation required.")
            return EvidenceGrade.ANIMAL_IN_VIVO, limitations
        if any(c in text for c in _IN_VITRO_CUES):
            limitations.append(
                "In-vitro finding — in-vivo relevance depends on achievable exposure."
            )
            return EvidenceGrade.IN_VITRO, limitations

        limitations.append(
            "Study design could not be determined from available metadata; graded "
            "conservatively as a mechanistic hypothesis."
        )
        if not record.abstract:
            limitations.append("No abstract available from the source.")
        return EvidenceGrade.MECHANISTIC_HYPOTHESIS, limitations

    def to_evidence(
        self, record: LiteratureRecord, *, evidence_id: str, tags: list[str]
    ) -> EvidenceItem:
        grade, limitations = self.grade_record(record)
        return EvidenceItem(
            id=evidence_id,
            # The title is the source's own factual description of the work. The
            # abstract is deliberately NOT copied into the statement; it is kept
            # in the retrieval index and the user is linked to the original.
            statement=record.title,
            grade=grade,
            provenance=Provenance(
                source_type=SourceType.EUROPE_PMC,
                source_name="Europe PMC",
                identifier=record.pmid or record.doi or record.external_id,
                url=record.url,
                title=record.title,
                publication_date=record.publication_date,
                study_type=", ".join(record.publication_type) or None,
                retrieved_at=_now_iso(),
            ),
            limitations=limitations,
            tags=tags,
        )


def _as_int(v: Any) -> int | None:
    try:
        return int(v) if v is not None and str(v).strip() else None
    except (TypeError, ValueError):
        return None


__all__ = [
    "ChemblClient",
    "ChemblMechanism",
    "ChemblMolecule",
    "EuropePmcClient",
    "LiteratureRecord",
    "PubChemClient",
    "PubChemCompound",
]
