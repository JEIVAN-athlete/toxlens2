"""Risk-benefit synthesis across eight independent dimensions.

The brief is explicit that the analysis must not collapse into a single risk
score, and there is a scientific reason: the dimensions are not commensurable.
"Formulation compatibility unknown" and "documented QT additivity" cannot be
averaged into a number that means anything, and a single score would hide
exactly the information a development team needs.

So this module produces **eight separately-reported dimensions**, each with its
own status, governing evidence grade and supporting findings. It then derives a
single *research prioritisation label* from transparent, inspectable rules —
clearly marked as a prioritisation aid, not a safety classification or a
regulatory determination.

Contradictory findings are surfaced rather than reconciled: where two findings
in the same dimension point in opposite directions, both are reported and the
conflict is named.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.evidence import EvidenceGrade, EvidenceItem, Finding, strongest, weakest
from app.services.base import ModuleResult

# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------

DIMENSIONS: tuple[dict[str, str], ...] = (
    {"key": "therapeutic_benefit", "label": "Therapeutic benefit evidence", "module": "therapeutic"},
    {"key": "pk_interaction", "label": "Pharmacokinetic interaction concern", "module": "pk"},
    {"key": "pd_interaction", "label": "Pharmacodynamic interaction concern", "module": "pd"},
    {"key": "individual_toxicity", "label": "Individual ingredient toxicity signals", "module": "toxicity"},
    {"key": "combination_safety", "label": "Combination-specific safety evidence", "module": "toxicity"},
    {"key": "formulation_compatibility", "label": "Formulation compatibility evidence", "module": "formulation"},
    {"key": "evidence_quality", "label": "Evidence quality and coverage", "module": None},
    {"key": "uncertainties", "label": "Major uncertainties", "module": None},
)

#: Research prioritisation labels. Explicitly NOT safety classifications.
SUMMARY_CATEGORIES: dict[str, dict[str, str]] = {
    "promising_evidence_profile": {
        "label": "Promising evidence profile",
        "meaning": (
            "Clinical-grade evidence supports a therapeutic rationale and no significant "
            "interaction or safety concern was identified in the available evidence."
        ),
    },
    "further_investigation_required": {
        "label": "Further investigation required",
        "meaning": (
            "A rationale exists or concerns are modest, but key evidence is missing. The "
            "specific studies needed are listed per module."
        ),
    },
    "significant_concerns_identified": {
        "label": "Significant concerns identified",
        "meaning": (
            "At least one significant interaction or safety concern was identified with "
            "experimental or regulatory backing."
        ),
    },
    "insufficient_evidence": {
        "label": "Insufficient evidence",
        "meaning": (
            "Too little evidence was located to characterise this combination in any "
            "dimension. This is a statement about the evidence, not about the combination."
        ),
    },
}

_DISCLAIMER = (
    "This is a research prioritisation label produced for pharmaceutical R&D "
    "decision support. It is not a clinical safety classification, not a "
    "prescribing recommendation, and not a regulatory determination. It does not "
    "replace laboratory testing, and it carries no claim of clinical or "
    "regulatory approval."
)


@dataclass
class Dimension:
    key: str
    label: str
    status: str  # "supported" | "concern" | "monitor" | "not_established" | "insufficient_evidence"
    headline: str
    governing_grade: EvidenceGrade
    best_available_grade: EvidenceGrade
    finding_ids: list[str] = field(default_factory=list)
    n_findings: int = 0
    gaps: list[str] = field(default_factory=list)
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "headline": self.headline,
            "governing_grade": self.governing_grade.value,
            "governing_grade_display": self.governing_grade.display,
            "best_available_grade": self.best_available_grade.value,
            "best_available_grade_display": self.best_available_grade.display,
            "finding_ids": self.finding_ids,
            "n_findings": self.n_findings,
            "gaps": self.gaps,
            "detail": self.detail,
        }


def _grade_of(findings: list[Finding]) -> EvidenceGrade:
    return weakest([f.grade for f in findings]) if findings else EvidenceGrade.NO_EVIDENCE


def _best_grade(findings: list[Finding]) -> EvidenceGrade:
    return strongest([f.grade for f in findings]) if findings else EvidenceGrade.NO_EVIDENCE


def _significant(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.concern_level == "significant"]


def detect_conflicts(modules: dict[str, ModuleResult]) -> list[dict[str, Any]]:
    """Surface findings that point in opposite directions.

    The system is required to support contradictory findings rather than hide
    them. Two cases are detected: a documented benefit alongside a significant
    safety concern for the same pair, and opposing exposure directions on the
    same metabolic route.
    """
    conflicts: list[dict[str, Any]] = []

    therapeutic = modules.get("therapeutic")
    toxicity = modules.get("toxicity")
    if therapeutic and toxicity:
        benefit = [
            f
            for f in therapeutic.findings
            if f.grade is EvidenceGrade.HUMAN_CLINICAL and "established" in f.headline.lower()
        ]
        concerns = _significant(toxicity.findings)
        if benefit and concerns:
            conflicts.append(
                {
                    "type": "benefit_with_significant_concern",
                    "description": (
                        "This pair has a documented therapeutic rationale and a significant "
                        "safety concern at the same time. Both are real; the combination is "
                        "used or proposed despite the concern, which is a risk-benefit "
                        "judgement rather than a contradiction to be resolved by the platform."
                    ),
                    "finding_ids": [f.id for f in benefit + concerns],
                }
            )

    pk = modules.get("pk")
    if pk:
        by_route: dict[tuple[str, str], set[str]] = {}
        for mech in pk.detail.get("mechanisms", []):
            key = (mech["route"], mech["victim"])
            by_route.setdefault(key, set()).add(mech["direction"])
        for (route, victim), directions in by_route.items():
            if len(directions) > 1:
                conflicts.append(
                    {
                        "type": "opposing_exposure_directions",
                        "description": (
                            f"Exposure of {victim} is subject to mechanisms acting in "
                            f"opposite directions at {route} ({', '.join(sorted(directions))}). "
                            f"The net effect cannot be determined from these mechanisms "
                            f"alone and requires measurement."
                        ),
                        "finding_ids": [
                            f.id for f in pk.findings if route in (f.mechanism or "")
                        ],
                    }
                )

    # Findings whose own grades disagree about the same mechanism.
    for name, module in modules.items():
        experimental = [f for f in module.findings if f.grade.is_experimental]
        hypotheses = [f for f in module.findings if f.grade is EvidenceGrade.MECHANISTIC_HYPOTHESIS]
        for hypothesis in hypotheses:
            if not hypothesis.mechanism:
                continue
            opposing = [
                f
                for f in experimental
                if f.mechanism and f.mechanism != hypothesis.mechanism
                and any(
                    tok in (f.mechanism or "").lower()
                    for tok in hypothesis.mechanism.lower().split()[:2]
                )
            ]
            if opposing:
                conflicts.append(
                    {
                        "type": "hypothesis_vs_measurement",
                        "description": (
                            f"In the {name} module, a mechanistic hypothesis and an "
                            f"experimentally-backed finding address the same mechanism. The "
                            f"experimental finding takes precedence; the hypothesis is "
                            f"retained for transparency."
                        ),
                        "finding_ids": [hypothesis.id, *[f.id for f in opposing]],
                    }
                )
    return conflicts


def _evidence_quality(
    modules: dict[str, ModuleResult], evidence: list[EvidenceItem]
) -> Dimension:
    by_grade: dict[str, int] = {}
    for item in evidence:
        by_grade[item.grade.value] = by_grade.get(item.grade.value, 0) + 1
    combination = [e for e in evidence if e.is_about_combination]
    experimental = [e for e in evidence if e.grade.is_experimental]
    retrieved = [e for e in evidence if e.provenance.source_type.value in {"europe_pmc", "pubmed"}]

    modules_with_findings = sum(1 for m in modules.values() if m.findings)
    coverage = modules_with_findings / max(1, len(modules))

    if not retrieved:
        status = "insufficient_evidence"
        headline = (
            "No literature was retrieved. All findings rest on offline curated reference "
            "data and model predictions, which is a materially narrower evidence base."
        )
    elif not combination:
        status = "not_established"
        headline = (
            f"{len(evidence)} evidence items across {modules_with_findings} modules, but none "
            f"addresses the combination itself."
        )
    elif len(experimental) < 3:
        status = "monitor"
        headline = (
            f"{len(evidence)} evidence items, of which only {len(experimental)} are "
            f"experimental or clinical grade."
        )
    else:
        status = "supported"
        headline = (
            f"{len(evidence)} evidence items, {len(experimental)} of experimental or clinical "
            f"grade, {len(combination)} addressing the combination."
        )

    return Dimension(
        key="evidence_quality",
        label="Evidence quality and coverage",
        status=status,
        headline=headline,
        governing_grade=weakest([e.grade for e in evidence]) if evidence else EvidenceGrade.NO_EVIDENCE,
        best_available_grade=strongest([e.grade for e in evidence]) if evidence else EvidenceGrade.NO_EVIDENCE,
        n_findings=len(evidence),
        gaps=[
            g for m in modules.values() for g in m.evidence_gaps if "no evidence" in g.lower()
        ][:5],
        detail={
            "n_evidence_items": len(evidence),
            "by_grade": by_grade,
            "n_combination_specific": len(combination),
            "n_experimental": len(experimental),
            "n_retrieved_from_literature": len(retrieved),
            "module_coverage": round(coverage, 3),
            "modules_with_findings": modules_with_findings,
            "modules_total": len(modules),
        },
    )


def build(
    modules: dict[str, ModuleResult],
    evidence: list[EvidenceItem],
    *,
    retrieval_notes: list[str] | None = None,
) -> dict[str, Any]:
    dimensions: list[Dimension] = []

    # --- therapeutic benefit ---------------------------------------------
    ther = modules.get("therapeutic")
    if ther:
        category = ther.detail.get("rationale_category", "unsupported_theoretical")
        status = {
            "experimentally_demonstrated": "supported",
            "clinically_reported": "supported",
            "preclinical": "monitor",
            "mechanistic_hypothesis": "not_established",
            "unsupported_theoretical": "insufficient_evidence",
        }[category]
        dimensions.append(
            Dimension(
                key="therapeutic_benefit",
                label="Therapeutic benefit evidence",
                status=status,
                headline=ther.detail.get("rationale_category_label", "Unknown"),
                governing_grade=_grade_of(ther.findings),
                best_available_grade=_best_grade(ther.findings),
                finding_ids=[f.id for f in ther.findings],
                n_findings=len(ther.findings),
                gaps=ther.evidence_gaps,
                detail={
                    "rationale_category": category,
                    "meaning": ther.detail.get("rationale_category_meaning"),
                    "shared_indications": ther.detail.get("shared_indications", []),
                    "synergy_claim": ther.detail.get("synergy_claim"),
                },
            )
        )

    # --- PK / PD ---------------------------------------------------------
    for key, module_name, label in (
        ("pk_interaction", "pk", "Pharmacokinetic interaction concern"),
        ("pd_interaction", "pd", "Pharmacodynamic interaction concern"),
    ):
        module = modules.get(module_name)
        if not module:
            continue
        sig = _significant(module.findings)
        monitor = [f for f in module.findings if f.concern_level == "monitor"]
        if sig:
            status, headline = "concern", f"{len(sig)} significant concern(s) identified"
        elif monitor:
            status, headline = "monitor", f"{len(monitor)} finding(s) warranting investigation"
        elif module.findings:
            status, headline = "not_established", "No concern identified beyond informational findings"
        else:
            status, headline = "insufficient_evidence", "No interaction mechanism could be evaluated"
        dimensions.append(
            Dimension(
                key=key,
                label=label,
                status=status,
                headline=headline,
                governing_grade=_grade_of(sig or monitor or module.findings),
                best_available_grade=_best_grade(module.findings),
                finding_ids=[f.id for f in module.findings],
                n_findings=len(module.findings),
                gaps=module.evidence_gaps,
                detail={"concern_counts": module.concern_counts},
            )
        )

    # --- individual vs combination toxicity, kept separate ---------------
    tox = modules.get("toxicity")
    if tox:
        individual = [
            f
            for f in tox.findings
            if not f.headline.lower().startswith(("pair-level", "overlapping organ"))
            and "combination" not in f.headline.lower()
        ]
        dimensions.append(
            Dimension(
                key="individual_toxicity",
                label="Individual ingredient toxicity signals",
                status="monitor" if individual else "insufficient_evidence",
                headline=(
                    f"{len(individual)} single-ingredient finding(s) across documented "
                    f"adverse effects, endpoint models and structural alerts"
                    if individual
                    else "No single-ingredient toxicity information available"
                ),
                governing_grade=_grade_of(individual),
                best_available_grade=_best_grade(individual),
                finding_ids=[f.id for f in individual],
                n_findings=len(individual),
                gaps=[g for g in tox.evidence_gaps if "combination" not in g.lower()],
                detail={
                    "note": (
                        "These are single-ingredient signals. They are reported per endpoint "
                        "and are never combined into a pair-level score."
                    )
                },
            )
        )

        comb_section = tox.detail.get("combination_specific", {})
        comb_findings = [
            f for f in tox.findings if "pair-level" in f.headline.lower() or "combination" in f.headline.lower()
        ]
        established = bool(comb_section.get("established"))
        sig_comb = _significant(comb_findings)
        if sig_comb:
            status, headline = "concern", f"{len(sig_comb)} significant pair-level safety finding(s)"
        elif established:
            status, headline = "monitor", "Pair-level evidence located; no significant concern flagged"
        else:
            status, headline = "insufficient_evidence", comb_section.get(
                "status", "Combination-specific toxicity has not been established."
            )
        dimensions.append(
            Dimension(
                key="combination_safety",
                label="Combination-specific safety evidence",
                status=status,
                headline=headline,
                governing_grade=_grade_of(comb_findings),
                best_available_grade=_best_grade(comb_findings),
                finding_ids=[f.id for f in comb_findings],
                n_findings=len(comb_findings),
                gaps=[g for g in tox.evidence_gaps if "combination" in g.lower()],
                detail={
                    **comb_section,
                    "separation_note": (
                        "This dimension is populated only from pair-level documented facts "
                        "and retrieved literature. It is never derived from the individual "
                        "toxicity dimension above."
                    ),
                },
            )
        )

    # --- formulation -----------------------------------------------------
    form = modules.get("formulation")
    if form:
        sig = _significant(form.findings)
        dimensions.append(
            Dimension(
                key="formulation_compatibility",
                label="Formulation compatibility evidence",
                status="concern" if sig else "not_established",
                headline=(
                    f"{len(sig)} significant incompatibility risk(s) identified; compatibility "
                    f"not established"
                    if sig
                    else "Compatibility not established; no specific incompatibility mechanism identified"
                ),
                governing_grade=_grade_of(form.findings),
                best_available_grade=_best_grade(form.findings),
                finding_ids=[f.id for f in form.findings],
                n_findings=len(form.findings),
                gaps=form.evidence_gaps,
                detail=form.detail.get("compatibility_conclusion", {}),
            )
        )

    # --- evidence quality -------------------------------------------------
    dimensions.append(_evidence_quality(modules, evidence))

    # --- uncertainties ----------------------------------------------------
    all_gaps = [g for m in modules.values() for g in m.evidence_gaps]
    major = [
        g
        for g in all_gaps
        if any(
            k in g.lower()
            for k in ("not established", "no combination", "has not been", "could not", "no quantitative")
        )
    ]
    dimensions.append(
        Dimension(
            key="uncertainties",
            label="Major uncertainties",
            status="concern" if len(major) >= 3 else "monitor" if major else "supported",
            headline=f"{len(major)} major evidence gap(s) across {len(modules)} modules",
            governing_grade=EvidenceGrade.NO_EVIDENCE,
            best_available_grade=EvidenceGrade.NO_EVIDENCE,
            n_findings=len(major),
            gaps=major,
            detail={
                "total_gaps": len(all_gaps),
                "major_gaps": major,
                "retrieval_notes": retrieval_notes or [],
            },
        )
    )

    conflicts = detect_conflicts(modules)
    category, rationale = _summary_category(dimensions)

    return {
        "dimensions": [d.to_dict() for d in dimensions],
        "summary": {
            "category": category,
            "label": SUMMARY_CATEGORIES[category]["label"],
            "meaning": SUMMARY_CATEGORIES[category]["meaning"],
            "rationale": rationale,
            "rule_basis": (
                "Derived from the dimension statuses by the transparent rules in "
                "app/workflows/assessment.py::_summary_category. No weighting, scoring or "
                "model is involved."
            ),
            "disclaimer": _DISCLAIMER,
            "categories": SUMMARY_CATEGORIES,
        },
        "conflicting_findings": conflicts,
        "no_single_score_rationale": (
            "The eight dimensions above are reported separately and are not combined into "
            "an overall score. They are not commensurable: an unknown formulation "
            "compatibility and a documented pharmacodynamic interaction cannot be averaged "
            "into a number that carries meaning, and doing so would conceal the specific "
            "information a development decision depends on."
        ),
        "recommended_investigations": {
            name: module.recommended_investigations for name, module in modules.items()
        },
    }


def _summary_category(dimensions: list[Dimension]) -> tuple[str, list[str]]:
    """Transparent rules, in priority order. Each returns its reasoning."""
    by_key = {d.key: d for d in dimensions}
    rationale: list[str] = []

    concerns = [d for d in dimensions if d.status == "concern"]
    experimental_concerns = [d for d in concerns if d.governing_grade.is_experimental]

    if experimental_concerns:
        rationale.append(
            "At least one dimension carries a concern supported by experimental, clinical "
            f"or regulatory evidence: {', '.join(d.label for d in experimental_concerns)}."
        )
        return "significant_concerns_identified", rationale

    quality = by_key.get("evidence_quality")
    if quality and quality.status == "insufficient_evidence":
        rationale.append(
            "The evidence base is too narrow to characterise this combination: "
            + quality.headline
        )
        return "insufficient_evidence", rationale

    benefit = by_key.get("therapeutic_benefit")
    if benefit and benefit.status == "insufficient_evidence":
        rationale.append(
            "No therapeutic rationale is supported by the available evidence, so there is "
            "no basis on which to prioritise this combination."
        )
        return "insufficient_evidence", rationale

    if concerns:
        rationale.append(
            "Concerns were identified but rest on mechanistic hypotheses rather than "
            f"measurements: {', '.join(d.label for d in concerns)}."
        )
        return "further_investigation_required", rationale

    not_established = [d for d in dimensions if d.status == "not_established"]
    if benefit and benefit.status == "supported" and not not_established:
        rationale.append(
            "A therapeutic rationale is supported at clinical grade and no dimension "
            "raises a concern."
        )
        return "promising_evidence_profile", rationale

    rationale.append(
        "A rationale or partial evidence exists, but key dimensions remain unestablished: "
        + ", ".join(d.label for d in not_established)
        + "."
    )
    return "further_investigation_required", rationale


__all__ = ["DIMENSIONS", "SUMMARY_CATEGORIES", "Dimension", "build", "detect_conflicts"]
