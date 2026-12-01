"""Therapeutic complementarity assessment.

Answers the question a pharmaceutical development team actually asks first:
*is there a defensible reason to put these two ingredients in one product?*

The module classifies the rationale into one of five strictly ordered
categories, which mirror the distinction the project brief demands:

1. ``experimentally_demonstrated`` — a combination experiment measured a benefit.
2. ``clinically_reported`` — a clinical study or approved combination product.
3. ``preclinical`` — animal or in-vitro combination evidence.
4. ``mechanistic_hypothesis`` — the mechanisms are complementary on paper.
5. ``unsupported_theoretical`` — nothing beyond "the two drugs are different".

Category 4 is where mechanism-only reasoning lands, and the module never
promotes it. Promotion requires an evidence item of experimental grade that is
tagged as being about the combination. Mechanistic distinctness alone yields
category 5, with a statement saying so.
"""

from __future__ import annotations

from app.core.evidence import (
    NO_COMBINATION_EVIDENCE_STATEMENT,
    EvidenceGrade,
    EvidenceItem,
    Finding,
)
from app.data import reference_data as ref
from app.services.base import ModuleResult, curated_evidence, stable_id
from app.services.drug_normalization.resolver import ResolvedIngredient

MODULE = "therapeutic"
DISPLAY = "Therapeutic complementarity assessment"

RATIONALE_CATEGORIES: dict[str, dict[str, str]] = {
    "experimentally_demonstrated": {
        "label": "Experimentally demonstrated benefit",
        "meaning": "A combination experiment measured a benefit relative to the single agents.",
    },
    "clinically_reported": {
        "label": "Clinically reported benefit",
        "meaning": "Clinical evidence or an approved combination product supports the pairing.",
    },
    "preclinical": {
        "label": "Preclinical combination evidence",
        "meaning": "Animal or in-vitro combination data exists; clinical benefit is not established.",
    },
    "mechanistic_hypothesis": {
        "label": "Mechanistic hypothesis only",
        "meaning": (
            "The mechanisms are complementary on paper, but no combination experiment was "
            "located. This is a hypothesis to test, not a rationale that has been validated."
        ),
    },
    "unsupported_theoretical": {
        "label": "Unsupported theoretical possibility",
        "meaning": (
            "No shared indication, no pathway relationship and no combination evidence were "
            "identified. Mechanistic distinctness alone is not a therapeutic rationale."
        ),
    },
}


def assess(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    *,
    therapeutic_area: str | None = None,
    research_objective: str | None = None,
    retrieved: list[EvidenceItem] | None = None,
) -> ModuleResult:
    result = ModuleResult(module=MODULE, display_name=DISPLAY)
    retrieved = retrieved or []

    shared_indications = sorted(
        {i.lower() for i in a.indications} & {i.lower() for i in b.indications}
    )
    shared_pathways = sorted(set(a.pathways) & set(b.pathways))
    shared_targets = sorted(set(a.targets) & set(b.targets))

    documented = []
    if a.catalogue_key and b.catalogue_key:
        documented = ref.combination_facts_for(a.catalogue_key, b.catalogue_key)
    established = [f for f in documented if f.get("benefit")]

    combination_literature = [e for e in retrieved if e.is_about_combination]
    clinical_lit = [
        e
        for e in combination_literature
        if e.grade in {EvidenceGrade.HUMAN_CLINICAL, EvidenceGrade.HUMAN_OBSERVATIONAL}
    ]
    preclinical_lit = [
        e
        for e in combination_literature
        if e.grade in {EvidenceGrade.ANIMAL_IN_VIVO, EvidenceGrade.IN_VITRO}
    ]

    # --- classify ---------------------------------------------------------
    if established:
        category = "clinically_reported"
    elif clinical_lit:
        category = "clinically_reported"
    elif preclinical_lit:
        category = "preclinical"
    elif shared_indications or shared_pathways:
        category = "mechanistic_hypothesis"
    else:
        category = "unsupported_theoretical"

    # --- established combination products --------------------------------
    for fact in established:
        item = curated_evidence(
            statement=fact["statement"],
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=fact.get("regulatory_status"),
            source_detail=f"{a.preferred_name} + {b.preferred_name}: established combination",
            tags=["combination", "therapeutic", "regulatory"],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("thest", fact["statement"]),
                module=MODULE,
                headline=(
                    f"{a.preferred_name} and {b.preferred_name} are an established "
                    f"therapeutic combination"
                ),
                detail=fact["statement"]
                + (
                    "\n\nRecorded caveats: " + " ".join(fact.get("caveats", []))
                    if fact.get("caveats")
                    else ""
                ),
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[item.id],
                concern_level="informational",
                mechanism=fact.get("mechanism"),
            )
        )

    # --- shared indication ------------------------------------------------
    if shared_indications:
        item = curated_evidence(
            statement=(
                f"Both ingredients are indicated for: {', '.join(shared_indications)}."
            ),
            grade=EvidenceGrade.HUMAN_CLINICAL,
            source_detail="Approved indications",
            tags=["therapeutic", "indication_overlap"],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("thind", a.preferred_name, b.preferred_name),
                module=MODULE,
                headline="The ingredients share an approved indication",
                detail=(
                    f"Shared indication(s): {', '.join(shared_indications)}. A shared "
                    f"indication establishes that both agents treat the same condition, "
                    f"which is a precondition for a combination product. It does not "
                    f"establish that the combination performs better than either agent "
                    f"alone — that requires a comparative combination study."
                ),
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[item.id],
                concern_level="informational",
            )
        )
    else:
        result.evidence_gaps.append(
            "The two ingredients have no shared approved indication in the reviewed evidence.. "
            "A combination product would need a therapeutic rationale that explains the "
            "intended patient population."
        )

    # --- mechanism relationship ------------------------------------------
    if shared_targets:
        detail = (
            f"The ingredients share the molecular target(s) {', '.join(shared_targets)}. "
            f"Agents acting at the same target tend to be redundant rather than "
            f"complementary, and a rationale for combining them must explain what the "
            f"second agent contributes beyond dose escalation of the first."
        )
        concern = "monitor"
    elif shared_pathways:
        detail = (
            f"The ingredients act at different targets within the shared pathway(s) "
            f"{', '.join(shared_pathways)}. This configuration can yield complementary "
            f"effects, and it can equally yield redundancy; which applies here has not "
            f"been determined from the available evidence."
        )
        concern = "informational"
    else:
        detail = (
            f"No shared target or pathway was identified. {a.preferred_name} acts via "
            f"{a.mechanism or 'a mechanism not recorded here'}; {b.preferred_name} acts via "
            f"{b.mechanism or 'a mechanism not recorded here'}. Distinct mechanisms are a "
            f"common starting point for combination development, but distinctness is not "
            f"itself evidence of benefit."
        )
        concern = "informational"

    mech_item = curated_evidence(
        statement=(
            f"{a.preferred_name}: {a.mechanism or 'mechanism not recorded'}. "
            f"{b.preferred_name}: {b.mechanism or 'mechanism not recorded'}."
        ),
        grade=EvidenceGrade.HUMAN_CLINICAL,
        source_detail="Documented mechanisms of action",
        tags=["therapeutic", "mechanism"],
    )
    result.evidence.append(mech_item)
    result.findings.append(
        Finding(
            id=stable_id("thmech", a.preferred_name, b.preferred_name),
            module=MODULE,
            headline="Mechanistic relationship between the ingredients",
            detail=detail,
            grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
            evidence_ids=[mech_item.id],
            concern_level=concern,
        )
    )

    # --- retrieved combination literature --------------------------------
    for bucket, label, grade_note in (
        (clinical_lit, "clinical or observational", "clinical"),
        (preclinical_lit, "preclinical", "preclinical"),
    ):
        if not bucket:
            continue
        result.evidence.extend(bucket)
        result.findings.append(
            Finding(
                id=stable_id("thlit", grade_note, a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=f"{len(bucket)} {label} record(s) retrieved about this combination",
                detail=(
                    f"Records retrieved from the literature appear to address this "
                    f"combination at {label} level. Review them directly to determine what "
                    f"benefit, if any, was measured and against what comparator."
                ),
                grade=min(bucket, key=lambda e: e.grade.rank).grade,
                evidence_ids=[e.id for e in bucket[:15]],
                concern_level="informational",
            )
        )

    # --- gaps and the explicit statement about synergy -------------------
    if not combination_literature and not established:
        result.evidence_gaps.append(
            "No study of this combination was located. No claim of additive or synergistic "
            "benefit is made: establishing that requires a combination experiment analysed "
            "against an explicit additivity reference model."
        )
        result.evidence_gaps.append(NO_COMBINATION_EVIDENCE_STATEMENT)

    if category == "unsupported_theoretical":
        result.inconclusive = True
        result.evidence_gaps.append(
            "The therapeutic rationale for this pairing is not supported by the available "
            "evidence. This is a finding in its own right, and it is the appropriate point "
            "at which to question the combination concept rather than proceed to "
            "formulation work."
        )

    if research_objective:
        result.detail["research_objective_echo"] = research_objective
        result.evidence_gaps.append(
            "The stated research objective was recorded but not independently verified "
            "against evidence; the platform assesses what the sources support, not what "
            "the objective proposes."
        )

    result.recommended_investigations = _investigations(category, a, b, shared_targets)

    result.detail.update(
        {
            "rationale_category": category,
            "rationale_category_label": RATIONALE_CATEGORIES[category]["label"],
            "rationale_category_meaning": RATIONALE_CATEGORIES[category]["meaning"],
            "rationale_scale": RATIONALE_CATEGORIES,
            "shared_indications": shared_indications,
            "shared_targets": shared_targets,
            "shared_pathways": shared_pathways,
            "indications_a": a.indications,
            "indications_b": b.indications,
            "mechanism_a": a.mechanism,
            "mechanism_b": b.mechanism,
            "therapeutic_class_a": a.therapeutic_class,
            "therapeutic_class_b": b.therapeutic_class,
            "therapeutic_area_requested": therapeutic_area,
            "established_combination_products": len(established),
            "retrieved_clinical_records": len(clinical_lit),
            "retrieved_preclinical_records": len(preclinical_lit),
            "synergy_claim": (
                "Not made. Synergy requires a combination experiment analysed against an "
                "explicit additivity reference model; no such experiment was located."
            ),
        }
    )
    return result


def _investigations(
    category: str, a: ResolvedIngredient, b: ResolvedIngredient, shared_targets: list[str]
) -> list[str]:
    if category == "unsupported_theoretical":
        return [
            "Define and document the therapeutic rationale before any further work. "
            "Specify the intended indication, the patient population, and what the "
            "combination is expected to achieve that neither agent achieves alone.",
            "A literature and patent landscape review for the proposed indication, to "
            "establish whether the combination has already been investigated.",
        ]
    out = [
        "A comparative efficacy study of the combination against each single agent at "
        "matched doses, which is the minimum design capable of demonstrating that the "
        "combination adds benefit.",
        "A dose-ratio exploration, since a fixed-dose combination commits to one ratio "
        "and the optimal ratio is an empirical question.",
    ]
    if shared_targets:
        out.insert(
            0,
            "A redundancy assessment: establish whether the second agent adds anything at "
            "the shared target beyond increasing occupancy, which dose escalation of a "
            "single agent would also achieve.",
        )
    if category == "mechanistic_hypothesis":
        out.insert(
            0,
            "A proof-of-concept combination experiment in a disease-relevant model. The "
            "rationale is currently mechanistic only, and this is the study that would "
            "move it to preclinical evidence.",
        )
    out.append(
        "A clinical justification for a fixed-dose combination specifically, addressing "
        "whether patients need the components titrated independently."
    )
    return out


__all__ = ["RATIONALE_CATEGORIES", "assess"]
