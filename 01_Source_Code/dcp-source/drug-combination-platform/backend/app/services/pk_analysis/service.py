"""Pharmacokinetic interaction assessment.

The module reasons over documented enzyme and transporter roles to identify
*mechanistically plausible* PK interactions, then looks for evidence that the
interaction has actually been observed for this pair.

Two things it deliberately does not do:

* **It does not invent exposure changes.** No AUC or Cmax ratio is produced.
  Where a magnitude is known it comes from the FDA's qualitative inhibitor
  classification or from retrieved literature, and is reported as such.
* **It does not promote a mechanism to a finding.** "A inhibits CYP3A4 and B
  is a CYP3A4 substrate" is a hypothesis of grade
  ``MECHANISTIC_HYPOTHESIS``. It is only upgraded when pair-specific evidence
  is found, and then the upgrade is carried by *that* evidence item, not
  asserted by this module.

A consequence worth stating: the module reports interactions that reduce
exposure as carefully as those that increase it, because for a prodrug such as
clopidogrel or tramadol the clinically important failure mode is loss of
efficacy, not toxicity.
"""

from __future__ import annotations

from typing import Any

from app.core.evidence import (
    NO_COMBINATION_EVIDENCE_STATEMENT,
    EvidenceGrade,
    EvidenceItem,
    Finding,
)
from app.data import reference_data as ref
from app.services.base import ModuleResult, curated_evidence, stable_id
from app.services.drug_normalization.resolver import ResolvedIngredient

MODULE = "pk"
DISPLAY = "Pharmacokinetic interaction assessment"

#: The ADME phase each mechanism acts on, used to group the UI view.
PHASE_ABSORPTION = "absorption"
PHASE_DISTRIBUTION = "distribution"
PHASE_METABOLISM = "metabolism"
PHASE_ELIMINATION = "elimination"

#: Qualitative consequence of inhibiting or inducing a route, by FDA class.
_INHIBITION_LANGUAGE = {
    "strong": "a substantial increase in exposure",
    "moderate": "a moderate increase in exposure",
    "weak": "a small increase in exposure",
}
_INDUCTION_LANGUAGE = {
    "strong": "a substantial decrease in exposure",
    "moderate": "a moderate decrease in exposure",
    "weak": "a small decrease in exposure",
}

_TRANSPORTER_PHASE = {
    "P-glycoprotein (ABCB1)": PHASE_ABSORPTION,
    "BCRP (ABCG2)": PHASE_ABSORPTION,
    "OATP1B1 (SLCO1B1)": PHASE_DISTRIBUTION,
    "OCT1 (SLC22A1)": PHASE_DISTRIBUTION,
    "OCT2 (SLC22A2)": PHASE_ELIMINATION,
    "MATE1 (SLC47A1)": PHASE_ELIMINATION,
    "OAT3 (SLC22A8)": PHASE_ELIMINATION,
    "OAT (SLC22A)": PHASE_ELIMINATION,
    "LAT1 (SLC7A5)": PHASE_ABSORPTION,
}


def _inhibitor_map(ing: ResolvedIngredient) -> dict[str, str]:
    return {e["enzyme"]: e["strength"] for e in ing.cyp.get("inhibitor", [])}


def _inducer_map(ing: ResolvedIngredient) -> dict[str, str]:
    return {e["enzyme"]: e["strength"] for e in ing.cyp.get("inducer", [])}


def _directional_pairs(
    perpetrator: ResolvedIngredient, victim: ResolvedIngredient
) -> list[dict[str, Any]]:
    """Mechanistic PK interaction candidates in one direction.

    ``perpetrator`` modulates an enzyme or transporter; ``victim`` depends on
    it. The asymmetry is the point: PK interactions have a direction, and the
    legacy project's symmetric "risk band" lost that information entirely.
    """
    out: list[dict[str, Any]] = []

    victim_substrates = set(victim.cyp.get("substrate", []))
    for enzyme, strength in _inhibitor_map(perpetrator).items():
        if enzyme in victim_substrates:
            activation = enzyme in set(victim.activation_dependent_on)
            out.append(
                {
                    "phase": PHASE_METABOLISM,
                    "mechanism": "cyp_inhibition",
                    "route": enzyme,
                    "perpetrator": perpetrator.preferred_name,
                    "victim": victim.preferred_name,
                    "strength": strength,
                    "direction": "decrease" if activation else "increase",
                    "effect": (
                        f"Reduced formation of the active metabolite of "
                        f"{victim.preferred_name}, and therefore potential loss of efficacy"
                        if activation
                        else f"{_INHIBITION_LANGUAGE.get(strength, 'a change in exposure')} "
                        f"of {victim.preferred_name}"
                    ),
                    "is_activation_pathway": activation,
                    "narrow_therapeutic_index_victim": victim.narrow_therapeutic_index,
                }
            )

    for enzyme, strength in _inducer_map(perpetrator).items():
        if enzyme in victim_substrates:
            activation = enzyme in set(victim.activation_dependent_on)
            out.append(
                {
                    "phase": PHASE_METABOLISM,
                    "mechanism": "cyp_induction",
                    "route": enzyme,
                    "perpetrator": perpetrator.preferred_name,
                    "victim": victim.preferred_name,
                    "strength": strength,
                    "direction": "increase" if activation else "decrease",
                    "effect": (
                        f"Increased formation of the active metabolite of "
                        f"{victim.preferred_name}"
                        if activation
                        else f"{_INDUCTION_LANGUAGE.get(strength, 'a change in exposure')} "
                        f"of {victim.preferred_name}, with potential loss of efficacy"
                    ),
                    "is_activation_pathway": activation,
                    "narrow_therapeutic_index_victim": victim.narrow_therapeutic_index,
                }
            )

    victim_transporters = set(victim.transporters.get("substrate", []))
    for transporter in perpetrator.transporters.get("inhibitor", []):
        if transporter in victim_transporters:
            out.append(
                {
                    "phase": _TRANSPORTER_PHASE.get(transporter, PHASE_DISTRIBUTION),
                    "mechanism": "transporter_inhibition",
                    "route": transporter,
                    "perpetrator": perpetrator.preferred_name,
                    "victim": victim.preferred_name,
                    "strength": "unspecified",
                    "direction": "increase",
                    "effect": (
                        f"Reduced {transporter}-mediated transport of "
                        f"{victim.preferred_name}, which can increase its systemic exposure"
                    ),
                    "is_activation_pathway": False,
                    "narrow_therapeutic_index_victim": victim.narrow_therapeutic_index,
                }
            )
    return out


def _shared_route_competition(
    a: ResolvedIngredient, b: ResolvedIngredient
) -> list[dict[str, Any]]:
    """Both ingredients cleared by the same route — a capacity question, not an interaction.

    Reported separately and at low concern, because shared metabolism only
    matters where the route is saturable or where one agent has a narrow
    therapeutic index. Presenting it as an interaction would overstate it.
    """
    shared_cyp = set(a.cyp.get("substrate", [])) & set(b.cyp.get("substrate", []))
    shared_tp = set(a.transporters.get("substrate", [])) & set(
        b.transporters.get("substrate", [])
    )
    out: list[dict[str, Any]] = []
    for route in sorted(shared_cyp) + sorted(shared_tp):
        out.append(
            {
                "phase": PHASE_METABOLISM if route in shared_cyp else PHASE_DISTRIBUTION,
                "mechanism": "shared_clearance_route",
                "route": route,
                "effect": (
                    f"Both ingredients are substrates of {route}. Shared clearance becomes "
                    f"significant only if the route is saturated at the intended doses, or "
                    f"if one ingredient has a narrow therapeutic index."
                ),
                "narrow_therapeutic_index_involved": (
                    a.narrow_therapeutic_index or b.narrow_therapeutic_index
                ),
            }
        )
    return out


def assess(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    *,
    retrieved: list[EvidenceItem] | None = None,
) -> ModuleResult:
    result = ModuleResult(module=MODULE, display_name=DISPLAY)
    retrieved = retrieved or []

    mechanisms = _directional_pairs(a, b) + _directional_pairs(b, a)
    shared = _shared_route_competition(a, b)

    # --- pair-specific documented facts come first -----------------------
    documented: list[dict] = []
    if a.catalogue_key and b.catalogue_key:
        documented = [
            f
            for f in ref.combination_facts_for(a.catalogue_key, b.catalogue_key)
            if f["kind"] in {"adverse_pk", "adverse_mixed"}
        ]

    for fact in documented:
        item = curated_evidence(
            statement=fact["statement"],
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=fact.get("regulatory_status"),
            source_detail=f"{a.preferred_name} + {b.preferred_name}: documented PK interaction",
            tags=["combination", "pk", "regulatory"],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("pkf", fact["statement"]),
                module=MODULE,
                headline=f"Documented pharmacokinetic interaction between {a.preferred_name} and {b.preferred_name}",
                detail=fact["statement"],
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[item.id],
                concern_level=fact.get("concern_level", "significant"),
                mechanism=fact.get("mechanism"),
            )
        )

    # --- mechanistic candidates ------------------------------------------
    for mech in mechanisms:
        route_statement = (
            f"{mech['perpetrator']} is a documented "
            f"{mech['strength']} {'inhibitor' if 'inhibition' in mech['mechanism'] else 'inducer' if 'induction' in mech['mechanism'] else 'inhibitor'} "
            f"of {mech['route']}, and {mech['victim']} is a documented substrate of {mech['route']}."
        )
        route_item = curated_evidence(
            statement=route_statement,
            # The enzyme-role classifications themselves rest on clinical DDI
            # studies, which is what the FDA classification encodes.
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=mech["route"],
            source_detail="FDA drug-interaction guidance classification / product labelling",
            direction=mech["direction"],
            tags=["pk", "enzyme_role", mech["mechanism"]],
        )
        result.evidence.append(route_item)

        # Is there pair-specific evidence that this actually happens?
        supporting = [
            e
            for e in retrieved
            if mech["route"].split()[0].lower() in e.statement.lower()
            or (
                a.preferred_name.lower() in e.statement.lower()
                and b.preferred_name.lower() in e.statement.lower()
            )
        ]
        already_documented = bool(documented)

        if already_documented:
            # Avoid duplicating a finding already stated at clinical grade.
            continue

        escalate = [e for e in supporting if e.grade.is_experimental]
        if escalate:
            grade = min(escalate, key=lambda e: e.grade.rank).grade
            concern = "significant" if mech["narrow_therapeutic_index_victim"] else "monitor"
            detail = (
                f"{mech['effect'].capitalize()}. Literature retrieved for this pair appears "
                f"to address this interaction; review the linked studies for the measured "
                f"magnitude and the conditions under which it was observed."
            )
            evidence_ids = [route_item.id, *[e.id for e in escalate[:5]]]
        else:
            grade = EvidenceGrade.MECHANISTIC_HYPOTHESIS
            concern = (
                "significant"
                if mech["narrow_therapeutic_index_victim"] or mech["is_activation_pathway"]
                else "monitor"
            )
            detail = (
                f"Mechanistically plausible but not confirmed for this pair: "
                f"{mech['effect']}. No pair-specific study was retrieved, so the magnitude "
                f"of any exposure change is unknown and is not estimated here."
            )
            evidence_ids = [route_item.id]

        notes: list[str] = []
        if mech["is_activation_pathway"]:
            notes.append(
                f"{mech['victim']} depends on {mech['route']} for conversion to its active "
                f"form, so the clinically important consequence here is reduced efficacy "
                f"rather than increased toxicity."
            )
        if mech["narrow_therapeutic_index_victim"]:
            notes.append(
                f"{mech['victim']} has a narrow therapeutic index, so even a modest "
                f"exposure change may be clinically significant."
            )

        result.findings.append(
            Finding(
                id=stable_id("pkm", mech["perpetrator"], mech["victim"], mech["route"], mech["mechanism"]),
                module=MODULE,
                headline=(
                    f"{mech['perpetrator']} may alter exposure of {mech['victim']} "
                    f"via {mech['route']}"
                ),
                detail=detail + ((" " + " ".join(notes)) if notes else ""),
                grade=grade,
                evidence_ids=evidence_ids,
                concern_level=concern,
                mechanism=(
                    f"{mech['mechanism'].replace('_', ' ')} at {mech['route']} "
                    f"({mech['strength']})"
                ),
            )
        )

    for sh in shared:
        item = curated_evidence(
            statement=sh["effect"],
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=sh["route"],
            source_detail="Documented substrate roles",
            tags=["pk", "shared_route"],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("pks", sh["route"], a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=f"Both ingredients are cleared via {sh['route']}",
                detail=sh["effect"],
                grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
                evidence_ids=[item.id],
                concern_level=(
                    "monitor" if sh["narrow_therapeutic_index_involved"] else "informational"
                ),
                mechanism=f"Shared clearance route: {sh['route']}",
            )
        )

    # --- gaps -------------------------------------------------------------
    for ing in (a, b):
        if not ing.cyp.get("substrate") and not ing.cyp.get("inhibitor") and not ing.cyp.get("inducer"):
            result.evidence_gaps.append(
                f"No cytochrome P450 role is recorded for {ing.preferred_name} in the "
                f"available sources, so metabolic interaction potential could not be "
                f"evaluated for this ingredient. This is missing data, not evidence of no "
                f"interaction."
            )
        if not ing.transporters.get("substrate") and not ing.transporters.get("inhibitor"):
            result.evidence_gaps.append(
                f"No transporter data is recorded for {ing.preferred_name}, so "
                f"transporter-mediated interactions could not be evaluated."
            )

    if not mechanisms and not documented and shared:
        # A shared clearance route is a real finding, so the module is not
        # inconclusive; what is missing is the quantitative exposure consequence.
        result.evidence_gaps.append(
            "A shared clearance route was identified, but no directional "
            "inhibition or induction relationship and no measured exposure change "
            "were found for this pair. Whether competition at this route changes "
            "exposure at the intended doses is an open question requiring a "
            "clinical drug-interaction study."
        )

    if not mechanisms and not documented and not shared:
        result.inconclusive = True
        result.evidence_gaps.append(
            "No shared or opposing enzyme or transporter route was identified between the "
            "two ingredients in the reviewed evidence.. This does not exclude a "
            "pharmacokinetic interaction; absorption-level and protein-binding "
            "interactions in particular are not covered by the data sources used here."
        )

    if not any(e.quantitative_effect for e in result.evidence):
        result.evidence_gaps.append(
            "No quantitative exposure change (AUC or Cmax ratio) was available from any "
            "source for this pair. The platform does not estimate exposure ratios."
        )

    result.recommended_investigations = _investigations(a, b, mechanisms)

    result.detail = {
        "mechanisms": mechanisms,
        "shared_routes": shared,
        "by_phase": {
            phase: [m for m in mechanisms if m["phase"] == phase]
            for phase in (PHASE_ABSORPTION, PHASE_DISTRIBUTION, PHASE_METABOLISM, PHASE_ELIMINATION)
        },
        "enzyme_profile": {
            a.preferred_name: {"cyp": a.cyp, "transporters": a.transporters},
            b.preferred_name: {"cyp": b.cyp, "transporters": b.transporters},
        },
        "documented_pair_facts": len(documented),
        "note": (
            "Mechanistic candidates are hypotheses derived from documented enzyme and "
            "transporter roles. They indicate where to look for evidence; they are not "
            "measurements, and no exposure magnitude is estimated."
        ),
    }
    if not documented:
        result.detail["combination_specific_status"] = NO_COMBINATION_EVIDENCE_STATEMENT
    return result


def _investigations(
    a: ResolvedIngredient, b: ResolvedIngredient, mechanisms: list[dict]
) -> list[str]:
    out: list[str] = []
    metabolic = [m for m in mechanisms if m["phase"] == PHASE_METABOLISM]
    if metabolic:
        routes = sorted({m["route"] for m in metabolic})
        out.append(
            f"In-vitro reaction-phenotyping and inhibition studies in human liver "
            f"microsomes and recombinant enzymes for {', '.join(routes)}, to establish "
            f"inhibition constants and determine whether the interaction is relevant at "
            f"clinically achievable concentrations."
        )
        out.append(
            "Physiologically based pharmacokinetic (PBPK) modelling using those in-vitro "
            "parameters, to predict the exposure change before committing to a clinical study."
        )
        out.append(
            "A clinical drug-interaction study in healthy volunteers if the in-vitro and "
            "PBPK work indicates a clinically relevant exposure change."
        )
    transporter = [m for m in mechanisms if m["mechanism"] == "transporter_inhibition"]
    if transporter:
        out.append(
            f"Transporter inhibition assays in transfected cell systems for "
            f"{', '.join(sorted({m['route'] for m in transporter}))}."
        )
    if any(ing.narrow_therapeutic_index for ing in (a, b)):
        nti = [ing.preferred_name for ing in (a, b) if ing.narrow_therapeutic_index]
        out.append(
            f"Therapeutic drug monitoring design for {', '.join(nti)}, given the narrow "
            f"therapeutic index, including the sampling schedule needed to detect an "
            f"exposure change."
        )
    if not out:
        out.append(
            "A reaction-phenotyping study for both ingredients, to establish which enzymes "
            "and transporters are involved in their disposition. The interaction potential "
            "cannot be assessed until these routes are characterised."
        )
    out.append(
        "A protein-binding displacement assessment, which is not covered by the data "
        "sources used here and can matter for highly bound ingredients."
    )
    return out


__all__ = ["assess"]
