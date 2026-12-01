"""Toxicity and safety assessment.

The module's structure is its most important property. It produces **three
strictly separate sections**:

``individual_a`` / ``individual_b``
    Per-endpoint model predictions, documented adverse effects and structural
    alerts, for one ingredient at a time.

``combination_specific``
    Evidence about the *pair*. This section is populated only from documented
    pair-level facts and retrieved literature. If neither exists it states
    ``"Combination-specific toxicity has not been established from the
    available evidence."`` and nothing else.

There is no code path from the individual sections into the combination
section. The legacy project's ``TOXIC + TOXIC -> HIGH RISK`` rule, and its
averaging of two unrelated probabilities into an "overall confidence", are the
specific errors this separation exists to make impossible: no combination
number is computed, because no combination model has been trained and the
available datasets contain no combination labels.

Shared adverse-effect profiles are reported in their own section, and are
explicitly described as overlapping single-agent liabilities rather than as a
measured combination effect.
"""

from __future__ import annotations

from typing import Any

from rdkit import Chem

from app.core.evidence import (
    NO_COMBINATION_EVIDENCE_STATEMENT,
    EvidenceGrade,
    EvidenceItem,
    Finding,
)
from app.data import reference_data as ref
from app.ml.inference.predictor import MoleculePredictionSet, ToxicityPredictor
from app.ml.preprocessing.featurizer import InvalidMoleculeError
from app.services.base import (
    ModuleResult,
    curated_evidence,
    model_evidence,
    stable_id,
    structural_evidence,
)
from app.services.drug_normalization.resolver import ResolvedIngredient

MODULE = "toxicity"
DISPLAY = "Toxicity and safety assessment"


# ---------------------------------------------------------------------------
# Structural alerts
#
# A small set of widely published reactive-metabolite and toxicophore alerts.
# They are reported as alerts — a substructure associated with a liability
# across chemical series — never as predictions about the specific molecule.
# Many approved drugs contain alerting substructures, which is stated in every
# alert's limitations.
# ---------------------------------------------------------------------------

STRUCTURAL_ALERTS: tuple[dict[str, str], ...] = (
    {
        "name": "Nitroaromatic",
        "smarts": "[$([NX3](=O)=O),$([NX3+](=O)[O-])][c]",
        "liability": "Nitroreduction can yield nitroso and hydroxylamine intermediates associated with genotoxicity and idiosyncratic toxicity.",
    },
    {
        "name": "Aromatic primary amine",
        "smarts": "[NX3;H2][c]",
        "liability": "Can be oxidised to hydroxylamine and nitroso species; associated with haematological toxicity and, in some series, genotoxicity.",
    },
    {
        "name": "Hydrazine / hydrazide",
        "smarts": "[NX3][NX3]",
        "liability": "Associated with hepatotoxicity through reactive intermediate formation.",
    },
    {
        "name": "Michael acceptor (activated alkene)",
        "smarts": "C=CC(=O)[#6,#7,#8]",
        "liability": "Electrophilic; can covalently modify protein thiols.",
    },
    {
        "name": "Epoxide",
        "smarts": "C1OC1",
        "liability": "Direct-acting electrophile; associated with genotoxicity.",
    },
    {
        "name": "Quinone / quinone-imine precursor (para-substituted phenol or aniline)",
        "smarts": "[OX2H,NX3H2][c]1[c][c][c]([OX2H,NX3H1,NX3H2])[c][c]1",
        "liability": "Can be oxidised to quinone or quinone-imine electrophiles; a recognised route to hepatotoxicity.",
    },
    {
        "name": "Thiophene",
        "smarts": "c1ccsc1",
        "liability": "Can undergo S-oxidation or epoxidation to reactive intermediates.",
    },
    {
        "name": "Terminal alkyne",
        "smarts": "[CX2]#[CX2H]",
        "liability": "Associated with mechanism-based cytochrome P450 inactivation.",
    },
    {
        "name": "Acyl halide / anhydride",
        "smarts": "[CX3](=O)[F,Cl,Br,I,$(OC=O)]",
        "liability": "Highly reactive acylating agent.",
    },
    {
        "name": "Halogenated aniline",
        "smarts": "[NX3;H1,H2][c]1[c][c][c]([F,Cl,Br,I])[c][c]1",
        "liability": "Associated with reactive metabolite formation in several drug classes.",
    },
)

_COMPILED_ALERTS = [
    {**alert, "pattern": Chem.MolFromSmarts(alert["smarts"])} for alert in STRUCTURAL_ALERTS
]


def structural_alerts_for(smiles: str) -> list[dict[str, str]]:
    """Match the alert set against a structure. Returns an empty list on parse failure."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return []
    hits: list[dict[str, str]] = []
    for alert in _COMPILED_ALERTS:
        pattern = alert["pattern"]
        if pattern is None:
            continue
        try:
            if mol.HasSubstructMatch(pattern):
                hits.append(
                    {
                        "name": alert["name"],
                        "smarts": alert["smarts"],
                        "liability": alert["liability"],
                    }
                )
        except Exception:
            continue
    return hits


# ---------------------------------------------------------------------------
# Per-ingredient assessment
# ---------------------------------------------------------------------------


def _assess_individual(
    ing: ResolvedIngredient, predictor: ToxicityPredictor | None
) -> tuple[dict[str, Any], list[EvidenceItem], list[Finding], list[str]]:
    evidence: list[EvidenceItem] = []
    findings: list[Finding] = []
    gaps: list[str] = []

    # --- documented adverse effects (strongest available) ----------------
    for adverse in ing.adverse_effects:
        item = curated_evidence(
            statement=f"{ing.preferred_name}: {adverse['effect']}.",
            grade=EvidenceGrade.HUMAN_CLINICAL,
            source_detail=f"Documented adverse effect ({adverse.get('organ_system', 'unspecified')})",
            tags=["individual", "adverse_effect", ing.preferred_name.lower()],
        )
        evidence.append(item)

    if ing.adverse_effects:
        organ_systems = sorted({a.get("organ_system", "unspecified") for a in ing.adverse_effects})
        findings.append(
            Finding(
                id=stable_id("txadv", ing.preferred_name),
                module=MODULE,
                headline=f"{ing.preferred_name}: documented adverse-effect profile",
                detail=(
                    f"{len(ing.adverse_effects)} documented adverse effect(s) affecting "
                    f"{', '.join(organ_systems)}. These are established single-agent "
                    f"findings from approved labelling, and are the strongest available "
                    f"evidence for this ingredient."
                ),
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[
                    e.id for e in evidence if ing.preferred_name.lower() in e.tags
                ],
                concern_level="monitor",
            )
        )
    else:
        gaps.append(
            f"No documented adverse-effect profile was available for {ing.preferred_name}."
        )

    # --- model predictions -----------------------------------------------
    prediction_set: MoleculePredictionSet | None = None
    model_rows: list[dict] = []

    if predictor is None or not ing.has_structure:
        gaps.append(
            f"No model prediction was produced for {ing.preferred_name}: "
            + (
                "no chemical structure could be resolved."
                if not ing.has_structure
                else "no trained models are available."
            )
        )
    elif not predictor.available_endpoints:
        # The predictor exists but has no artifacts. Saying nothing here would
        # leave an empty predictions table looking like a negative result.
        gaps.append(
            f"No endpoint model was evaluated for {ing.preferred_name}: no trained "
            f"model artifacts are present on this installation. Run the training "
            f"pipeline to enable computational endpoint screening. The absence of "
            f"predictions is not evidence of safety."
        )
    else:
        try:
            prediction_set = predictor.predict(ing.canonical_smiles)  # type: ignore[arg-type]
        except InvalidMoleculeError as exc:
            gaps.append(f"Structure for {ing.preferred_name} could not be featurised: {exc}")
        except Exception as exc:  # pragma: no cover - artifact corruption
            # A failure to load or score must surface as a named gap rather than
            # failing the whole assessment.
            gaps.append(
                f"Endpoint models could not be evaluated for {ing.preferred_name} "
                f"({type(exc).__name__}). This is an infrastructure failure, not a "
                f"finding about the ingredient."
            )

    if prediction_set:
        for pred in prediction_set.predictions:
            model_rows.append(pred.to_dict())
            if pred.flag != "active":
                continue
            limitations = [
                f"Endpoint: {pred.measures}",
                f"Model test AUPRC {pred.model_test_auprc} against a prevalence baseline of "
                f"{pred.model_test_auprc_baseline}; AUROC {pred.model_test_auroc}; "
                f"MCC {pred.model_test_mcc}. Scaffold-split evaluation.",
                pred.reliability_reason,
            ]
            if pred.present_in_training_data:
                limitations.append(
                    "This molecule is in the model's training set, so the output reflects a "
                    "recalled training label rather than a prediction."
                )
            item = model_evidence(
                statement=(
                    f"{ing.preferred_name} is flagged active for {pred.endpoint_label} "
                    f"({pred.endpoint}) with a calibrated probability of {pred.probability} "
                    f"against an operating threshold of {pred.threshold}."
                ),
                model_version=pred.model_version,
                limitations=limitations,
                tags=["individual", "endpoint", pred.endpoint, ing.preferred_name.lower()],
            )
            evidence.append(item)

        active = prediction_set.active_endpoints
        usable = [
            p
            for p in active
            if p.in_applicability_domain and not p.present_in_training_data
        ]
        if active:
            findings.append(
                Finding(
                    id=stable_id("txmdl", ing.preferred_name),
                    module=MODULE,
                    headline=(
                        f"{ing.preferred_name}: {len(active)} of "
                        f"{len(prediction_set.predictions)} endpoint models flagged active"
                    ),
                    detail=(
                        "Flagged endpoints: "
                        + ", ".join(f"{p.endpoint_label} ({p.probability})" for p in active)
                        + ". These are independent single-molecule predictions for distinct "
                        "assay endpoints. They are not summed or averaged into an overall "
                        "toxicity score, because the endpoints measure unrelated biology. "
                        + (
                            f"{len(active) - len(usable)} of these are either outside the "
                            f"model's applicability domain or recalled from training data, "
                            f"and should not be treated as predictions."
                            if len(usable) < len(active)
                            else ""
                        )
                    ),
                    grade=EvidenceGrade.COMPUTATIONAL_PREDICTION,
                    evidence_ids=[
                        e.id
                        for e in evidence
                        if "endpoint" in e.tags and ing.preferred_name.lower() in e.tags
                    ],
                    concern_level="informational",
                )
            )
        if prediction_set.n_memorised:
            gaps.append(
                f"{prediction_set.n_memorised} of {len(prediction_set.predictions)} endpoint "
                f"outputs for {ing.preferred_name} are recalled training labels rather than "
                f"predictions, because this molecule is in the training data. Use the "
                f"measured assay results directly."
            )

    # --- structural alerts ------------------------------------------------
    alerts = structural_alerts_for(ing.canonical_smiles) if ing.has_structure else []
    for alert in alerts:
        item = structural_evidence(
            statement=(
                f"{ing.preferred_name} contains a {alert['name']} substructure. "
                f"{alert['liability']}"
            ),
            rule_name=alert["name"],
            limitations=[f"SMARTS pattern matched: {alert['smarts']}"],
            tags=["individual", "structural_alert", ing.preferred_name.lower()],
        )
        evidence.append(item)
    if alerts:
        findings.append(
            Finding(
                id=stable_id("txalert", ing.preferred_name),
                module=MODULE,
                headline=f"{ing.preferred_name}: {len(alerts)} structural alert(s) matched",
                detail=(
                    "Matched alerts: "
                    + ", ".join(a["name"] for a in alerts)
                    + ". A structural alert identifies a substructure associated with a "
                    "liability across chemical series. It is not a prediction about this "
                    "molecule, and alerting substructures appear in many approved drugs — "
                    "for this ingredient the documented clinical safety profile is the "
                    "stronger evidence."
                ),
                grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
                evidence_ids=[
                    e.id
                    for e in evidence
                    if "structural_alert" in e.tags and ing.preferred_name.lower() in e.tags
                ],
                concern_level="informational",
            )
        )

    section = {
        "ingredient": ing.preferred_name,
        "has_structure": ing.has_structure,
        "narrow_therapeutic_index": ing.narrow_therapeutic_index,
        "documented_adverse_effects": ing.adverse_effects,
        "organ_systems_affected": sorted(
            {a.get("organ_system", "unspecified") for a in ing.adverse_effects}
        ),
        "model_predictions": model_rows,
        "model_summary": prediction_set.to_dict()["summary"] if prediction_set else None,
        "structural_alerts": alerts,
        "note": (
            "Every item in this section describes this ingredient alone. Nothing here "
            "describes the combination."
        ),
    }
    return section, evidence, findings, gaps


# ---------------------------------------------------------------------------
# Combination-specific section
# ---------------------------------------------------------------------------


def _assess_combination(
    a: ResolvedIngredient, b: ResolvedIngredient, retrieved: list[EvidenceItem]
) -> tuple[dict[str, Any], list[EvidenceItem], list[Finding], list[str]]:
    """Pair-level toxicity evidence ONLY.

    No input to this function is derived from the individual model predictions.
    """
    evidence: list[EvidenceItem] = []
    findings: list[Finding] = []
    gaps: list[str] = []

    documented = []
    if a.catalogue_key and b.catalogue_key:
        documented = ref.combination_facts_for(a.catalogue_key, b.catalogue_key)

    for fact in documented:
        item = curated_evidence(
            statement=fact["statement"],
            grade=EvidenceGrade.HUMAN_CLINICAL,
            identifier=fact.get("regulatory_status"),
            source_detail=f"{a.preferred_name} + {b.preferred_name}: pair-level documented fact",
            tags=["combination", "regulatory"],
        )
        evidence.append(item)
        findings.append(
            Finding(
                id=stable_id("txcomb", fact["statement"]),
                module=MODULE,
                headline=(
                    f"Pair-level documented safety finding: {a.preferred_name} + {b.preferred_name}"
                ),
                detail=fact["statement"]
                + (
                    " Recorded caveats: " + " ".join(fact.get("caveats", []))
                    if fact.get("caveats")
                    else ""
                ),
                grade=EvidenceGrade.HUMAN_CLINICAL,
                evidence_ids=[item.id],
                concern_level=fact.get("concern_level", "significant"),
                mechanism=fact.get("mechanism"),
            )
        )

    combination_literature = [e for e in retrieved if e.is_about_combination]
    experimental = [e for e in combination_literature if e.grade.is_experimental]
    if experimental:
        evidence.extend(experimental)
        findings.append(
            Finding(
                id=stable_id("txlit", a.preferred_name, b.preferred_name),
                module=MODULE,
                headline="Combination-specific literature was retrieved for this pair",
                detail=(
                    f"{len(experimental)} record(s) with experimental or clinical grade "
                    f"appear to address the combination directly. Review them for the "
                    f"measured effect, the model studied and the exposures used; the "
                    f"platform does not restate their findings."
                ),
                grade=min(experimental, key=lambda e: e.grade.rank).grade,
                evidence_ids=[e.id for e in experimental[:15]],
                concern_level="informational",
            )
        )

    established = not documented and not experimental
    if established:
        gaps.append(NO_COMBINATION_EVIDENCE_STATEMENT)
        gaps.append(
            "No combination-specific toxicity study, pair-level labelling statement or "
            "combination dataset was located. The platform does not serve a drug-combination "
            "toxicity model, because the available public training data (Tox21, ClinTox, "
            "SIDER) contains single-molecule measurements only, with no combination labels. "
            "Combining the individual endpoint predictions would not be a valid substitute."
        )

    section = {
        "status": (
            NO_COMBINATION_EVIDENCE_STATEMENT
            if established
            else "Pair-level evidence was located; see findings."
        ),
        "established": not established,
        "documented_pair_facts": len(documented),
        "retrieved_combination_records": len(combination_literature),
        "retrieved_experimental_records": len(experimental),
        "model_available": False,
        "model_unavailable_reason": (
            "No drug-combination model is served. The platform's models are trained on "
            "single-molecule assay data and are not validated for combination prediction. "
            "No combination score is computed from them."
        ),
        "note": (
            "This section is populated exclusively from pair-level documented facts and "
            "retrieved literature. It is not derived in any way from the individual "
            "ingredient predictions above."
        ),
    }
    return section, evidence, findings, gaps


# ---------------------------------------------------------------------------
# Shared liabilities
# ---------------------------------------------------------------------------


def _shared_profile(a: ResolvedIngredient, b: ResolvedIngredient) -> dict[str, Any]:
    organs_a = {x.get("organ_system", "unspecified") for x in a.adverse_effects}
    organs_b = {x.get("organ_system", "unspecified") for x in b.adverse_effects}
    shared_axes = sorted(set(a.pd_effects) & set(b.pd_effects))
    return {
        "shared_organ_systems": sorted(organs_a & organs_b),
        "organ_systems_a_only": sorted(organs_a - organs_b),
        "organ_systems_b_only": sorted(organs_b - organs_a),
        "shared_effect_axes": [
            {"tag": t, **ref.PD_EFFECTS.get(t, {})} for t in shared_axes
        ],
        "note": (
            "Overlapping single-agent liabilities. Two ingredients independently affecting "
            "the same organ system is a reason to investigate the combination on that axis; "
            "it is not a measurement of combined toxicity, and no combined magnitude is "
            "stated."
        ),
    }


def assess(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    *,
    predictor: ToxicityPredictor | None = None,
    retrieved: list[EvidenceItem] | None = None,
) -> ModuleResult:
    result = ModuleResult(module=MODULE, display_name=DISPLAY)
    retrieved = retrieved or []

    sec_a, ev_a, find_a, gaps_a = _assess_individual(a, predictor)
    sec_b, ev_b, find_b, gaps_b = _assess_individual(b, predictor)
    sec_comb, ev_c, find_c, gaps_c = _assess_combination(a, b, retrieved)

    result.evidence.extend(ev_a + ev_b + ev_c)
    result.findings.extend(find_c + find_a + find_b)  # pair-level findings first
    result.evidence_gaps.extend(gaps_c + gaps_a + gaps_b)

    shared = _shared_profile(a, b)
    if shared["shared_organ_systems"]:
        result.findings.append(
            Finding(
                id=stable_id("txshared", a.preferred_name, b.preferred_name),
                module=MODULE,
                headline=(
                    "Overlapping organ-system liabilities: "
                    + ", ".join(shared["shared_organ_systems"])
                ),
                detail=(
                    f"{a.preferred_name} and {b.preferred_name} each have documented adverse "
                    f"effects involving {', '.join(shared['shared_organ_systems'])}. "
                    + shared["note"]
                ),
                grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
                evidence_ids=[],
                concern_level="monitor",
            )
        )

    result.inconclusive = not result.findings
    result.recommended_investigations = _investigations(a, b, shared, sec_comb)
    result.detail = {
        "individual_a": sec_a,
        "individual_b": sec_b,
        "combination_specific": sec_comb,
        "shared_profile": shared,
        "separation_guarantee": (
            "Individual and combination-specific evidence are produced by separate code "
            "paths. No combination value is computed from the individual predictions, and "
            "no overall toxicity score is produced for either ingredient or for the pair."
        ),
    }
    return result


def _investigations(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    shared: dict,
    combination_section: dict,
) -> list[str]:
    out: list[str] = []
    if not combination_section["established"]:
        out.append(
            "A combination toxicity study is the primary gap. Until the pair has been "
            "tested together, combination safety is unknown — it cannot be inferred from "
            "the single-agent profiles."
        )
    if shared["shared_organ_systems"]:
        out.append(
            "Repeat-dose toxicity study of the combination with endpoints targeted at the "
            f"overlapping organ systems ({', '.join(shared['shared_organ_systems'])}), "
            "including the single agents as comparator arms so any departure from the "
            "single-agent effects can be attributed."
        )
    for axis in shared["shared_effect_axes"]:
        if axis["tag"] == "qt_prolongation":
            out.append(
                "In-vitro hERG assay and an in-vivo cardiovascular safety study of the "
                "combination, given that both ingredients carry QT liabilities."
            )
        if axis["tag"] == "hepatotoxic":
            out.append(
                "Hepatocyte and mitochondrial-toxicity assessment of the combination, "
                "given that both ingredients carry hepatic liabilities."
            )
        if axis["tag"] == "nephrotoxic":
            out.append(
                "Renal function and proximal-tubule biomarker assessment of the combination."
            )
    if any(ing.narrow_therapeutic_index for ing in (a, b)):
        out.append(
            "Exposure-response characterisation for the narrow-therapeutic-index "
            "ingredient, so the safety margin of the combination can be defined."
        )
    out.append(
        "Genotoxicity battery (Ames and in-vitro micronucleus) on the combination, since "
        "the endpoint models available here cover a limited set of Tox21 stress-response "
        "assays and do not include a validated Ames mutagenicity model."
    )
    return out


__all__ = ["STRUCTURAL_ALERTS", "assess", "structural_alerts_for"]
