"""Formulation compatibility assessment.

The question: could these two ingredients plausibly go into one dosage form?

This module is the one where honesty is hardest and matters most, because
compatibility is **measured, not predicted**. Nothing computed from structure
can establish that two actives are chemically compatible in a tablet. So the
module does three things and refuses the fourth:

* It computes physicochemical properties that *frame* the problem (solubility
  class proxies, ionisable groups, lipophilicity, dose-number drivers), clearly
  labelled as computed descriptors.
* It reports documented stability and compatibility liabilities for each
  ingredient from the curated reference table.
* It identifies specific **incompatibility risks** where two documented
  liabilities interact — for example an active that liberates formaldehyde on
  degradation combined with an active bearing a primary amine.
* It never concludes that the pair is compatible. The strongest statement it
  can make is that no documented incompatibility was found, which is not the
  same thing, and it always emits the pre-formulation study programme that
  would be required.
"""

from __future__ import annotations

from typing import Any

from rdkit import Chem

from app.core.evidence import EvidenceGrade, EvidenceItem, Finding
from app.data import reference_data as ref
from app.services.base import (
    ModuleResult,
    curated_evidence,
    stable_id,
    structural_evidence,
)
from app.services.drug_normalization.resolver import ResolvedIngredient

MODULE = "formulation"
DISPLAY = "Formulation compatibility assessment"


# ---------------------------------------------------------------------------
# Reactive / pH-sensitive functional groups relevant to co-formulation
# ---------------------------------------------------------------------------

_GROUP_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("primary_aliphatic_amine", "[NX3;H2;!$(NC=O);!$(Nc)]", "Primary aliphatic amine — nucleophilic; can react with aldehydes, reducing sugars (Maillard) and esters."),
    ("secondary_amine", "[NX3;H1;!$(NC=O);!$(Nc)]", "Secondary amine — nucleophilic; Maillard and N-nitrosamine formation risk in the presence of nitrite impurities."),
    ("carboxylic_acid", "[CX3](=O)[OX2H1]", "Carboxylic acid — can catalyse acid-labile co-actives and form salts or eutectics with basic actives."),
    ("ester", "[CX3](=O)[OX2H0][#6]", "Ester — hydrolysis-prone, particularly at extremes of pH and with moisture."),
    ("amide", "[NX3][CX3](=O)[#6]", "Amide — generally stable, but hydrolysable under forcing conditions."),
    ("phenol", "[OX2H][c]", "Phenol — oxidation-prone; discolouration risk."),
    ("catechol", "[OX2H][c]1[c]([OX2H])[c,n][c,n][c,n][c,n]1", "Catechol — readily oxidised; requires antioxidant and light protection."),
    ("sulfonamide", "[SX4](=O)(=O)[NX3]", "Sulfonamide — can hydrolyse, in some cases liberating reactive fragments."),
    ("hydrazide", "[NX3][NX3][CX3]=O", "Hydrazide — highly reactive toward carbonyls; forms hydrazones with reducing sugars such as lactose."),
    ("thiol", "[SX2H]", "Thiol — oxidation-prone; forms disulfides."),
    ("aldehyde", "[CX3H1](=O)[#6]", "Aldehyde — electrophilic; reacts with amines."),
    ("nitrile", "[NX1]#[CX2]", "Nitrile — generally stable."),
    ("tetrazole", "c1nnn[nH]1", "Tetrazole — acidic; strongly ionisable."),
)

_COMPILED_GROUPS = [
    (name, Chem.MolFromSmarts(smarts), note) for name, smarts, note in _GROUP_PATTERNS
]


def functional_groups(smiles: str) -> list[dict[str, str]]:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return []
    out: list[dict[str, str]] = []
    for name, pattern, note in _COMPILED_GROUPS:
        if pattern is None:
            continue
        try:
            if mol.HasSubstructMatch(pattern):
                out.append({"group": name, "note": note})
        except Exception:
            continue
    return out


def physicochemical_frame(ing: ResolvedIngredient) -> dict[str, Any]:
    """Computed properties that frame formulation, each labelled as computed."""
    if not ing.has_structure:
        return {"available": False, "reason": "No structure resolved."}

    d = ing.descriptors
    logp = d.get("MolLogP")
    tpsa = d.get("TPSA")
    mw = d.get("MolWt")
    hbd = d.get("NumHDonors")
    rotb = d.get("NumRotatableBonds")

    # A coarse, well-known permeability heuristic. Reported as a heuristic.
    permeability_hint = (
        "likely high passive permeability"
        if (logp is not None and tpsa is not None and 0 < logp < 5 and tpsa < 90)
        else "permeability uncertain from descriptors alone"
    )
    lipinski_violations = sum(
        [
            bool(mw and mw > 500),
            bool(logp is not None and logp > 5),
            bool(hbd is not None and hbd > 5),
            bool(d.get("NumHAcceptors") and d["NumHAcceptors"] > 10),
        ]
    )

    return {
        "available": True,
        "molecular_weight": mw,
        "clogp": logp,
        "tpsa": tpsa,
        "h_bond_donors": hbd,
        "h_bond_acceptors": d.get("NumHAcceptors"),
        "rotatable_bonds": rotb,
        "aromatic_rings": d.get("NumAromaticRings"),
        "formal_charge": d.get("FormalCharge"),
        "fraction_csp3": d.get("FractionCSP3"),
        "lipinski_violations": lipinski_violations,
        "permeability_heuristic": permeability_hint,
        "functional_groups": functional_groups(ing.canonical_smiles),  # type: ignore[arg-type]
        "documented_properties": ing.formulation,
        "caveat": (
            "These are descriptors computed from the chemical structure, not measured "
            "properties. Aqueous solubility, dissolution rate, hygroscopicity, polymorphic "
            "form and compaction behaviour must be measured; they cannot be established "
            "from structure."
        ),
    }


# ---------------------------------------------------------------------------
# Cross-ingredient incompatibility rules
#
# Each rule encodes a mechanism documented in the pharmaceutical literature.
# A rule fires only when both sides are present, and it reports a *risk to
# investigate*, never a measured incompatibility.
# ---------------------------------------------------------------------------


def _incompatibility_risks(
    a: ResolvedIngredient, b: ResolvedIngredient, frame_a: dict, frame_b: dict
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []

    groups_a = {g["group"] for g in frame_a.get("functional_groups", [])}
    groups_b = {g["group"] for g in frame_b.get("functional_groups", [])}
    form_a, form_b = a.formulation or {}, b.formulation or {}
    notes_a = (form_a.get("notes") or "").lower()
    notes_b = (form_b.get("notes") or "").lower()

    def add(
        kind: str,
        mechanism: str,
        detail: str,
        *,
        severity: str = "monitor",
        experiment: str,
    ) -> None:
        risks.append(
            {
                "kind": kind,
                "mechanism": mechanism,
                "detail": detail,
                "severity": severity,
                "resolving_experiment": experiment,
            }
        )

    # Formaldehyde-liberating degradant + nucleophilic amine.
    amine_a = bool(groups_a & {"primary_aliphatic_amine", "secondary_amine", "hydrazide"})
    amine_b = bool(groups_b & {"primary_aliphatic_amine", "secondary_amine", "hydrazide"})
    if "formaldehyde" in notes_a and amine_b:
        add(
            "reactive_degradant",
            "Formaldehyde liberated by degradation of one active reacting with an amine on the other",
            f"{a.preferred_name} is documented as liberating formaldehyde on degradation, and "
            f"{b.preferred_name} bears a nucleophilic amine. Amine-formaldehyde adduct "
            f"formation is a recognised cause of co-formulation failure.",
            severity="significant",
            experiment="Binary mixture stability study under accelerated conditions with "
            "degradant identification by LC-MS, looking specifically for adducts.",
        )
    if "formaldehyde" in notes_b and amine_a:
        add(
            "reactive_degradant",
            "Formaldehyde liberated by degradation of one active reacting with an amine on the other",
            f"{b.preferred_name} is documented as liberating formaldehyde on degradation, and "
            f"{a.preferred_name} bears a nucleophilic amine.",
            severity="significant",
            experiment="Binary mixture stability study under accelerated conditions with "
            "degradant identification by LC-MS.",
        )

    # Acid + acid-labile active.
    acid_a = "carboxylic_acid" in groups_a
    acid_b = "carboxylic_acid" in groups_b
    labile_a = "acid-labile" in notes_a or "acid-sensitive" in notes_a
    labile_b = "acid-labile" in notes_b or "acid-sensitive" in notes_b
    if acid_a and labile_b:
        add(
            "ph_incompatibility",
            "Acidic active creating a local microenvironment that degrades an acid-labile co-active",
            f"{a.preferred_name} carries a carboxylic acid and {b.preferred_name} is "
            f"documented as acid-labile. Direct contact in a single blend risks degradation "
            f"of {b.preferred_name}; physical separation such as a bilayer tablet, coated "
            f"granules or separate compartments is a recognised mitigation.",
            severity="significant",
            experiment="Microenvironmental pH measurement in the blend and a binary "
            "compatibility study at controlled humidity.",
        )
    if acid_b and labile_a:
        add(
            "ph_incompatibility",
            "Acidic active creating a local microenvironment that degrades an acid-labile co-active",
            f"{b.preferred_name} carries a carboxylic acid and {a.preferred_name} is "
            f"documented as acid-labile.",
            severity="significant",
            experiment="Microenvironmental pH measurement and binary compatibility study.",
        )

    # Hygroscopic active + moisture-sensitive co-active.
    hygro_a, hygro_b = bool(form_a.get("hygroscopic")), bool(form_b.get("hygroscopic"))
    moist_a, moist_b = bool(form_a.get("moisture_sensitive")), bool(form_b.get("moisture_sensitive"))
    if (hygro_a and moist_b) or (hygro_b and moist_a):
        hygro_name = a.preferred_name if hygro_a else b.preferred_name
        moist_name = b.preferred_name if hygro_a else a.preferred_name
        add(
            "moisture_transfer",
            "Water taken up by a hygroscopic active becoming available to a moisture-sensitive co-active",
            f"{hygro_name} is documented as hygroscopic and {moist_name} as "
            f"moisture-sensitive. Moisture redistribution within a blend is a documented "
            f"co-formulation failure mode even when each component is stable alone.",
            severity="significant",
            experiment="Water-activity measurement across the blend and stability study at "
            "multiple relative humidities, with moisture-uptake isotherms for each component.",
        )
    elif moist_a and moist_b:
        add(
            "shared_moisture_sensitivity",
            "Both actives moisture-sensitive",
            f"Both {a.preferred_name} and {b.preferred_name} are documented as "
            f"moisture-sensitive, so the product requires tight water control through "
            f"processing, excipient selection and packaging.",
            experiment="Moisture-uptake isotherms and a packaging-configuration stability study.",
        )

    # Shared photolability.
    if form_a.get("photosensitive") and form_b.get("photosensitive"):
        add(
            "shared_photolability",
            "Both actives photolabile",
            f"Both {a.preferred_name} and {b.preferred_name} are documented as light-sensitive. "
            f"The product needs light-protective packaging, and photostability must be "
            f"confirmed for the combination, not only for the components.",
            experiment="ICH Q1B photostability study on the finished combination product.",
        )

    # Documented pair-level formulation caveats from the reference table.
    if a.catalogue_key and b.catalogue_key:
        for fact in ref.combination_facts_for(a.catalogue_key, b.catalogue_key):
            for caveat in fact.get("caveats", []):
                low = caveat.lower()
                if any(
                    k in low
                    for k in ("formulation", "stability", "decomposition", "solubility", "release", "excipient")
                ):
                    add(
                        "documented_pair_formulation_issue",
                        "Documented formulation problem for this specific pair",
                        caveat,
                        severity="significant",
                        experiment="Reproduce the documented failure mode in a binary "
                        "stability study before committing to a formulation approach.",
                    )

    # Opposing solubility behaviour complicating a single release profile.
    sol_a = (form_a.get("aqueous_solubility") or "").lower()
    sol_b = (form_b.get("aqueous_solubility") or "").lower()
    low_terms = ("practically insoluble", "very slightly soluble", "slightly soluble", "sparingly")
    high_terms = ("freely soluble", "very soluble", "soluble in water")
    a_low = any(t in sol_a for t in low_terms)
    b_low = any(t in sol_b for t in low_terms)
    a_high = any(t in sol_a for t in high_terms) and not a_low
    b_high = any(t in sol_b for t in high_terms) and not b_low
    if (a_low and b_high) or (b_low and a_high):
        add(
            "divergent_solubility",
            "Large difference in aqueous solubility between the two actives",
            f"{a.preferred_name} ({sol_a or 'solubility not recorded'}) and "
            f"{b.preferred_name} ({sol_b or 'solubility not recorded'}) differ substantially "
            f"in aqueous solubility. Achieving a matched release profile for both from one "
            f"dosage form is a recognised formulation challenge, and dissolution method "
            f"development for the combination is non-trivial.",
            experiment="Biphasic or dual-medium dissolution method development, and a "
            "discriminatory dissolution method for each active in the combined product.",
        )

    return risks


def assess(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    *,
    dosage_form: str | None = None,
    retrieved: list[EvidenceItem] | None = None,
) -> ModuleResult:
    result = ModuleResult(module=MODULE, display_name=DISPLAY)
    retrieved = retrieved or []

    frame_a = physicochemical_frame(a)
    frame_b = physicochemical_frame(b)
    risks = _incompatibility_risks(a, b, frame_a, frame_b)

    # --- documented single-ingredient liabilities ------------------------
    for ing in (a, b):
        notes = (ing.formulation or {}).get("notes")
        if notes:
            item = curated_evidence(
                statement=f"{ing.preferred_name} formulation characteristics: {notes}",
                grade=EvidenceGrade.HUMAN_CLINICAL,
                source_detail="Documented formulation and stability characteristics",
                tags=["formulation", "single_ingredient", ing.preferred_name.lower()],
            )
            result.evidence.append(item)
        else:
            result.evidence_gaps.append(
                f"No documented formulation or stability characteristics were available for "
                f"{ing.preferred_name}."
            )

    # --- computed descriptors, clearly labelled --------------------------
    for ing, frame in ((a, frame_a), (b, frame_b)):
        if not frame.get("available"):
            result.evidence_gaps.append(
                f"No structure was resolved for {ing.preferred_name}, so even computed "
                f"physicochemical framing is unavailable."
            )
            continue
        item = structural_evidence(
            statement=(
                f"{ing.preferred_name} computed descriptors: MW {frame['molecular_weight']}, "
                f"cLogP {frame['clogp']}, TPSA {frame['tpsa']}, "
                f"{len(frame['functional_groups'])} formulation-relevant functional group(s)."
            ),
            rule_name="RDKit physicochemical descriptors",
            limitations=[frame["caveat"]],
            tags=["formulation", "computed", ing.preferred_name.lower()],
        )
        result.evidence.append(item)

    # --- incompatibility risks -------------------------------------------
    for risk in risks:
        item = curated_evidence(
            statement=risk["detail"],
            grade=(
                EvidenceGrade.HUMAN_CLINICAL
                if risk["kind"] == "documented_pair_formulation_issue"
                else EvidenceGrade.MECHANISTIC_HYPOTHESIS
            ),
            source_detail=f"Formulation incompatibility risk: {risk['mechanism']}",
            tags=["formulation", "incompatibility_risk", risk["kind"]],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("fmr", risk["kind"], risk["mechanism"], a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=f"Formulation risk: {risk['mechanism']}",
                detail=risk["detail"]
                + f" This is a risk identified from documented properties, not a measured "
                f"incompatibility. Resolving experiment: {risk['resolving_experiment']}",
                grade=(
                    EvidenceGrade.HUMAN_CLINICAL
                    if risk["kind"] == "documented_pair_formulation_issue"
                    else EvidenceGrade.MECHANISTIC_HYPOTHESIS
                ),
                evidence_ids=[item.id],
                concern_level=risk["severity"],
                mechanism=risk["mechanism"],
            )
        )

    # --- retrieved compatibility literature ------------------------------
    compat_lit = [
        e
        for e in retrieved
        if any(
            t in e.statement.lower()
            for t in ("compatibilit", "stability", "fixed-dose", "fixed dose", "co-formulat", "bilayer")
        )
        and e.grade.is_experimental
    ]
    if compat_lit:
        result.evidence.extend(compat_lit)
        result.findings.append(
            Finding(
                id=stable_id("fmlit", a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=f"{len(compat_lit)} record(s) retrieved on compatibility or stability",
                detail=(
                    "Retrieved literature appears to address compatibility, stability or "
                    "fixed-dose formulation relevant to these ingredients. Review it "
                    "directly; the platform does not restate experimental findings."
                ),
                grade=min(compat_lit, key=lambda e: e.grade.rank).grade,
                evidence_ids=[e.id for e in compat_lit[:15]],
                concern_level="informational",
            )
        )
    else:
        result.evidence_gaps.append(
            "No experimental compatibility or stability study for this specific ingredient "
            "pair was located."
        )

    # --- the statement the module refuses to make ------------------------
    result.evidence_gaps.append(
        "Formulation compatibility for this pair is NOT established. No compatibility or "
        "stability study for the combination was located, and compatibility cannot be "
        "established from chemical structure or from the components' individual properties. "
        "The pre-formulation programme below is what would be required to determine it."
    )
    if not risks:
        result.evidence_gaps.append(
            "No specific incompatibility mechanism was identified from the available "
            "documented properties. Absence of an identified risk is not evidence of "
            "compatibility — the documented property set used here is limited, and the "
            "required studies have not been performed."
        )

    result.inconclusive = True  # always: compatibility is never concluded here
    result.recommended_investigations = _study_programme(a, b, risks, dosage_form)

    result.detail = {
        "ingredient_a": {"name": a.preferred_name, **frame_a},
        "ingredient_b": {"name": b.preferred_name, **frame_b},
        "incompatibility_risks": risks,
        "dosage_form_requested": dosage_form,
        "compatibility_conclusion": {
            "status": "not_established",
            "statement": (
                "Formulation compatibility has not been established for this combination. "
                "The platform does not conclude compatibility without supporting "
                "compatibility and stability studies."
            ),
        },
        "assessment_dimensions": {
            "physical_compatibility": "Not measured. Requires binary blend studies.",
            "chemical_compatibility": "Not measured. Requires binary stability studies with degradant identification.",
            "chemical_degradation": "Not measured. Requires forced-degradation and accelerated stability studies.",
            "solubility": "Documented or computed where available; requires measurement in biorelevant media.",
            "dissolution": "Not measured. Requires a discriminatory method for each active in the combined product.",
            "moisture_sensitivity": "Documented where available; requires moisture-uptake isotherms.",
            "temperature_sensitivity": "Not measured. Requires thermal analysis (DSC/TGA).",
            "light_sensitivity": "Documented where available; requires ICH Q1B photostability on the combination.",
            "stability": "Not measured. Requires an ICH Q1A stability programme on the finished product.",
            "excipient_compatibility": "Not measured. Requires an excipient compatibility screen.",
            "drug_release": "Not measured. Requires release-profile development for both actives.",
            "release_modality": (
                "Immediate- versus modified-release design is constrained by the two actives' "
                "differing solubility and dose; see the divergent-solubility risk if flagged."
            ),
        },
    }
    return result


def _study_programme(
    a: ResolvedIngredient, b: ResolvedIngredient, risks: list[dict], dosage_form: str | None
) -> list[str]:
    out: list[str] = [
        "Binary drug-drug compatibility screen: 1:1 physical mixtures of the two actives "
        "held at accelerated conditions (for example 40 C / 75% RH and 60 C dry), assayed "
        "for both actives with degradant profiling by LC-MS. This is the first experiment "
        "and it decides whether co-formulation is feasible at all.",
        "Forced-degradation study on each active and on the binary mixture (acid, base, "
        "oxidative, thermal, photolytic) to identify degradation pathways and establish "
        "stability-indicating analytical methods for both actives in one another's presence.",
        "Thermal analysis (DSC and TGA) of each active and the binary mixture, to detect "
        "eutectic formation, polymorphic transitions and melting-point depression.",
        "Excipient compatibility screen against the intended excipient set, performed on the "
        "binary active mixture rather than on each active separately.",
        "Solid-state characterisation: XRPD polymorph screening and moisture-uptake "
        "isotherms for each active and for the blend.",
        "Measured aqueous and biorelevant-media solubility, and an intrinsic dissolution "
        "rate determination for each active.",
        "Dissolution method development capable of discriminating both actives from the "
        "combined product, followed by release-profile optimisation.",
        "ICH Q1A stability programme on the prototype combination product in the intended "
        "packaging, with ICH Q1B photostability.",
    ]
    for risk in risks:
        if risk["resolving_experiment"] not in out:
            out.insert(1, risk["resolving_experiment"])
    if dosage_form:
        out.append(
            f"Process feasibility work for the requested dosage form ({dosage_form}), "
            f"including blend uniformity and compaction behaviour of the two actives together."
        )
    if a.narrow_therapeutic_index or b.narrow_therapeutic_index:
        nti = [i.preferred_name for i in (a, b) if i.narrow_therapeutic_index]
        out.append(
            f"Tightened content-uniformity and dissolution specifications, since "
            f"{', '.join(nti)} has a narrow therapeutic index."
        )
    out.append(
        "A bioequivalence or relative-bioavailability study of the fixed-dose combination "
        "against the co-administered single agents, which is normally required for a "
        "combination product."
    )
    return out


__all__ = ["assess", "functional_groups", "physicochemical_frame"]
