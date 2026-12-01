"""Pharmacodynamic interaction assessment.

The module compares the two ingredients' targets, pathways and documented
physiological effects to identify where their actions could reinforce,
duplicate or oppose one another.

The central discipline here is the one the project brief names explicitly:
**different mechanisms do not prove synergy, and shared effects do not prove
additivity.** Overlap on an effect axis is reported as a question to
investigate — grade ``MECHANISTIC_HYPOTHESIS`` — and the words "synergy" and
"additive" are only used when a retrieved or documented source used them about
this pair. Establishing synergy requires a combination experiment with a
defined reference model (Loewe additivity, Bliss independence or similar), and
the module says so rather than guessing.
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

MODULE = "pd"
DISPLAY = "Pharmacodynamic interaction assessment"


def _shared_effect_axes(a: ResolvedIngredient, b: ResolvedIngredient) -> list[dict]:
    shared = sorted(set(a.pd_effects) & set(b.pd_effects))
    out = []
    for tag in shared:
        meta = ref.PD_EFFECTS.get(tag, {})
        out.append(
            {
                "tag": tag,
                "label": meta.get("label", tag),
                "organ_system": meta.get("organ_system", "unspecified"),
                "concern": meta.get("concern", ""),
            }
        )
    return out


def _target_relationship(a: ResolvedIngredient, b: ResolvedIngredient) -> dict:
    """Classify how the two ingredients' targets and pathways relate."""
    ta, tb = set(a.targets), set(b.targets)
    pa, pb = set(a.pathways), set(b.pathways)
    shared_targets = sorted(ta & tb)
    shared_pathways = sorted(pa & pb)

    if shared_targets:
        relationship = "same_target"
        interpretation = (
            "The two ingredients act on at least one common molecular target. Combining "
            "agents at the same target usually produces effects that are not greater than "
            "the better single agent, and can produce competition at that target. A "
            "therapeutic rationale for combining them needs to explain what the second "
            "agent adds."
        )
    elif shared_pathways:
        relationship = "same_pathway_different_target"
        interpretation = (
            "The ingredients act at different molecular targets within a shared pathway. "
            "This is the configuration in which complementary or vertical-blockade effects "
            "are sometimes observed, but it equally permits redundancy. Which of the two "
            "applies here is an empirical question, not something that follows from the "
            "pathway overlap."
        )
    else:
        relationship = "distinct_mechanisms"
        interpretation = (
            "No shared target or pathway was identified in the reviewed evidence. Distinct "
            "mechanisms are a common starting point for combination development, but "
            "mechanistic distinctness is not by itself evidence of benefit — it only means "
            "the ingredients are not obviously redundant."
        )
    return {
        "relationship": relationship,
        "interpretation": interpretation,
        "shared_targets": shared_targets,
        "shared_pathways": shared_pathways,
        "targets_a": sorted(ta),
        "targets_b": sorted(tb),
        "pathways_a": sorted(pa),
        "pathways_b": sorted(pb),
    }


def assess(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    *,
    retrieved: list[EvidenceItem] | None = None,
) -> ModuleResult:
    result = ModuleResult(module=MODULE, display_name=DISPLAY)
    retrieved = retrieved or []

    relationship = _target_relationship(a, b)
    axes = _shared_effect_axes(a, b)

    documented = []
    if a.catalogue_key and b.catalogue_key:
        documented = [
            f
            for f in ref.combination_facts_for(a.catalogue_key, b.catalogue_key)
            if f["kind"] in {"adverse_pd", "adverse_mixed", "established_combination"}
        ]

    # --- documented pair-level PD facts ----------------------------------
    for fact in documented:
        item = curated_evidence(
            statement=fact["statement"],
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=fact.get("regulatory_status"),
            source_detail=f"{a.preferred_name} + {b.preferred_name}: documented PD interaction",
            tags=["combination", "pd", "regulatory"],
        )
        result.evidence.append(item)
        is_benefit = bool(fact.get("benefit"))
        result.findings.append(
            Finding(
                id=stable_id("pdf", fact["statement"]),
                module=MODULE,
                headline=(
                    f"Documented combined effect of {a.preferred_name} and {b.preferred_name}"
                    if not is_benefit
                    else f"{a.preferred_name} and {b.preferred_name} are an established combination"
                ),
                detail=fact["statement"]
                + (
                    "\n\nCaveats recorded for this combination: "
                    + " ".join(fact.get("caveats", []))
                    if fact.get("caveats")
                    else ""
                ),
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[item.id],
                concern_level=fact.get("concern_level", "monitor"),
                mechanism=fact.get("mechanism"),
            )
        )

    # --- target / pathway relationship -----------------------------------
    rel_item = curated_evidence(
        statement=(
            f"{a.preferred_name} acts on {', '.join(relationship['targets_a']) or 'targets not recorded'}; "
            f"{b.preferred_name} acts on {', '.join(relationship['targets_b']) or 'targets not recorded'}."
        ),
        grade=EvidenceGrade.HUMAN_CLINICAL,
        source_detail="Documented mechanisms of action",
        tags=["pd", "mechanism"],
    )
    result.evidence.append(rel_item)
    result.findings.append(
        Finding(
            id=stable_id("pdr", relationship["relationship"], a.preferred_name, b.preferred_name),
            module=MODULE,
            headline={
                "same_target": "The ingredients share a molecular target",
                "same_pathway_different_target": "The ingredients act at different points in a shared pathway",
                "distinct_mechanisms": "The ingredients act through distinct mechanisms",
            }[relationship["relationship"]],
            detail=relationship["interpretation"],
            grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
            evidence_ids=[rel_item.id],
            concern_level="informational",
            mechanism=(
                f"Shared targets: {', '.join(relationship['shared_targets']) or 'none'}; "
                f"shared pathways: {', '.join(relationship['shared_pathways']) or 'none'}"
            ),
        )
    )

    # --- shared adverse-effect axes --------------------------------------
    for axis in axes:
        if any(axis["label"].lower() in f.detail.lower() for f in result.findings if f.grade is EvidenceGrade.HUMAN_CLINICAL):
            continue  # already covered at clinical grade by a documented fact
        item = curated_evidence(
            statement=(
                f"Both {a.preferred_name} and {b.preferred_name} are documented as having "
                f"{axis['label'].lower()} effects."
            ),
            grade=EvidenceGrade.HUMAN_CLINICAL,
            source_detail="Documented adverse-effect profiles",
            tags=["pd", "effect_overlap", axis["tag"]],
        )
        result.evidence.append(item)
        result.findings.append(
            Finding(
                id=stable_id("pda", axis["tag"], a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=f"Overlapping effect axis: {axis['label']}",
                detail=(
                    f"{axis['concern']} Both ingredients are independently documented as "
                    f"affecting this axis, so the combination raises a question that needs "
                    f"evidence. Whether the combined effect is additive, less than additive "
                    f"or more than additive has not been established here — that requires a "
                    f"combination study with a defined additivity reference model."
                ),
                grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
                evidence_ids=[item.id],
                concern_level="monitor",
                mechanism=f"Overlap on {axis['label'].lower()} ({axis['organ_system']})",
            )
        )

    # --- synergy / antagonism status -------------------------------------
    synergy_terms = ("synerg", "additive", "antagonis", "potentiat", "supra-additive")
    synergy_evidence = [
        e
        for e in retrieved
        if any(t in e.statement.lower() for t in synergy_terms) and e.grade.is_experimental
    ]
    if synergy_evidence:
        result.evidence.extend(synergy_evidence)
        result.findings.append(
            Finding(
                id=stable_id("pdsyn", a.preferred_name, b.preferred_name),
                module=MODULE,
                headline="Retrieved literature discusses combined-effect magnitude for this pair",
                detail=(
                    f"{len(synergy_evidence)} retrieved record(s) use additivity, synergy or "
                    f"antagonism language in relation to this pair. Review them directly: the "
                    f"claim depends on which reference model the authors used and at which "
                    f"concentrations, and the platform does not restate their conclusion."
                ),
                grade=min(synergy_evidence, key=lambda e: e.grade.rank).grade,
                evidence_ids=[e.id for e in synergy_evidence[:10]],
                concern_level="informational",
            )
        )
    else:
        result.evidence_gaps.append(
            "No combination experiment establishing additivity, synergy or antagonism for "
            "this pair was located. Mechanistic complementarity is not evidence of synergy, "
            "and no synergy claim is made."
        )

    if not axes:
        result.evidence_gaps.append(
            "No overlapping adverse-effect axis was identified between the two ingredients "
            "in the reviewed evidence. The platform's effect-axis catalogue is limited, so "
            "this does not exclude a shared pharmacodynamic liability."
        )
    if not documented:
        result.evidence_gaps.append(
            "No pair-specific pharmacodynamic finding was available from approved labelling "
            "or the curated reference table."
        )
    for ing in (a, b):
        if not ing.targets:
            result.evidence_gaps.append(
                f"No molecular target is recorded for {ing.preferred_name}, so target-level "
                f"overlap could not be assessed."
            )

    result.inconclusive = not result.findings

    result.recommended_investigations = [
        "A concentration-response combination experiment in a relevant pharmacological "
        "model, analysed against an explicit additivity reference (Loewe additivity or "
        "Bliss independence), to determine whether the combined effect departs from "
        "additivity. This is the only way to establish synergy.",
        "Receptor- and pathway-level selectivity profiling for both ingredients, so that "
        "off-target overlap is characterised and not only the primary targets.",
    ]
    if axes:
        result.recommended_investigations.insert(
            0,
            "Targeted safety pharmacology on the overlapping axes identified above "
            f"({', '.join(ax['label'].lower() for ax in axes)}), measuring the combined "
            "effect rather than each ingredient separately.",
        )
    if any("qt_prolongation" == ax["tag"] for ax in axes):
        result.recommended_investigations.insert(
            0,
            "An in-vitro hERG assay on both ingredients and a combined cardiac "
            "repolarisation assessment, since QT effects were flagged on both ingredients.",
        )

    result.detail = {
        "target_relationship": relationship,
        "shared_effect_axes": axes,
        "effects_a": [
            {"tag": t, **ref.PD_EFFECTS.get(t, {})} for t in sorted(a.pd_effects)
        ],
        "effects_b": [
            {"tag": t, **ref.PD_EFFECTS.get(t, {})} for t in sorted(b.pd_effects)
        ],
        "documented_pair_facts": len(documented),
        "synergy_status": (
            "Literature discussing combined-effect magnitude was retrieved; review it directly."
            if synergy_evidence
            else "Not established. No combination experiment was located for this pair."
        ),
        "note": (
            "Shared effect axes indicate where combined effects are plausible. They are "
            "not measurements of the combined effect, and they do not establish additivity "
            "or synergy."
        ),
    }
    if not documented:
        result.detail["combination_specific_status"] = NO_COMBINATION_EVIDENCE_STATEMENT
    return result


__all__ = ["assess"]
