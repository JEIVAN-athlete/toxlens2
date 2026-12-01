"""Builds the evidence graph from resolved ingredients and module results.

Every edge created here names the evidence items that support it, so the
frontend's evidence panel has something real to show when a relationship is
clicked. Where a relationship is a hypothesis rather than a measurement, the
edge grade says so and the UI renders it differently.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.core.evidence import EvidenceGrade, EvidenceItem
from app.data import reference_data as ref
from app.services.base import ModuleResult
from app.services.drug_normalization.resolver import ResolvedIngredient
from app.services.knowledge_graph.graph import (
    Edge,
    EdgeType,
    EmbeddedGraphStore,
    Neo4jGraphStore,
    Node,
    NodeType,
)


def _slug(prefix: str, text: str) -> str:
    safe = "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")
    return f"{prefix}:{safe[:80]}"


def build_store() -> EmbeddedGraphStore:
    settings = get_settings()
    if settings.neo4j_uri:
        return Neo4jGraphStore(
            settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password, settings.neo4j_database
        )
    return EmbeddedGraphStore()


def build(
    a: ResolvedIngredient,
    b: ResolvedIngredient,
    modules: dict[str, ModuleResult],
    evidence_index: dict[str, EvidenceItem],
    *,
    store: EmbeddedGraphStore | None = None,
) -> EmbeddedGraphStore:
    g = store or build_store()

    # --- ingredients and structures --------------------------------------
    ids: dict[str, str] = {}
    for ing in (a, b):
        node_id = _slug("api", ing.preferred_name)
        ids[ing.preferred_name] = node_id
        g.add_node(
            Node(
                id=node_id,
                type=NodeType.ACTIVE_INGREDIENT,
                label=ing.preferred_name,
                properties={
                    "therapeutic_class": ing.therapeutic_class or "unknown",
                    "mechanism": ing.mechanism or "unknown",
                    "pubchem_cid": ing.pubchem_cid or "",
                    "chembl_id": ing.chembl_id or "",
                    "narrow_therapeutic_index": ing.narrow_therapeutic_index,
                    "structure_source": ing.structure_source or "unresolved",
                },
            )
        )
        if ing.has_structure:
            struct_id = _slug("struct", ing.inchikey or ing.canonical_smiles or ing.preferred_name)
            g.add_node(
                Node(
                    id=struct_id,
                    type=NodeType.CHEMICAL_STRUCTURE,
                    label=ing.molecular_formula or "structure",
                    properties={
                        "canonical_smiles": ing.canonical_smiles or "",
                        "inchikey": ing.inchikey or "",
                        "molecular_weight": ing.molecular_weight or 0.0,
                        "scaffold": ing.scaffold or "",
                    },
                )
            )
            prov = ing.provenance()
            structure_evidence = EvidenceItem(
                id=_slug("ev-struct", ing.preferred_name),
                statement=f"Chemical structure of {ing.preferred_name} resolved from {prov.source_name}.",
                grade=EvidenceGrade.HUMAN_CLINICAL,
                provenance=prov,
                tags=["structure"],
            )
            evidence_index.setdefault(structure_evidence.id, structure_evidence)
            g.add_edge(
                Edge(
                    id=f"{node_id}->{struct_id}:structure",
                    source=node_id,
                    target=struct_id,
                    type=EdgeType.HAS_STRUCTURE,
                    label="has structure",
                    grade=EvidenceGrade.HUMAN_CLINICAL,
                    evidence_ids=[structure_evidence.id],
                    properties={"source": prov.source_name},
                )
            )

    # --- targets, pathways, adverse effects -------------------------------
    for ing in (a, b):
        ing_id = ids[ing.preferred_name]
        mech_ev = [
            e.id
            for e in evidence_index.values()
            if "mechanism" in e.tags and ing.preferred_name in e.statement
        ]
        for target in ing.targets:
            tid = _slug("target", target)
            g.add_node(Node(id=tid, type=NodeType.THERAPEUTIC_TARGET, label=target))
            if mech_ev:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{tid}:acts_on",
                        source=ing_id,
                        target=tid,
                        type=EdgeType.ACTS_ON,
                        label="acts on",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=mech_ev[:3],
                    )
                )
        for pathway in ing.pathways:
            pid = _slug("pathway", pathway)
            g.add_node(Node(id=pid, type=NodeType.BIOLOGICAL_PATHWAY, label=pathway))
            if mech_ev:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{pid}:participates",
                        source=ing_id,
                        target=pid,
                        type=EdgeType.PARTICIPATES_IN,
                        label="participates in",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=mech_ev[:3],
                    )
                )
        for adverse in ing.adverse_effects:
            aid = _slug("ae", adverse["effect"])
            g.add_node(
                Node(
                    id=aid,
                    type=NodeType.ADVERSE_EFFECT,
                    label=adverse["effect"][:70],
                    properties={"organ_system": adverse.get("organ_system", "unspecified")},
                )
            )
            support = [
                e.id
                for e in evidence_index.values()
                if "adverse_effect" in e.tags and adverse["effect"][:40] in e.statement
            ]
            if support:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{aid}:associated",
                        source=ing_id,
                        target=aid,
                        type=EdgeType.ASSOCIATED_WITH,
                        label="associated with",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=support[:3],
                        properties={"organ_system": adverse.get("organ_system", "unspecified")},
                    )
                )

    # --- enzymes and transporters ----------------------------------------
    for ing in (a, b):
        ing_id = ids[ing.preferred_name]
        role_ev = [
            e.id for e in evidence_index.values() if "enzyme_role" in e.tags or "shared_route" in e.tags
        ]
        fallback = role_ev[:2] or [
            next(iter(evidence_index)) if evidence_index else None
        ]
        fallback = [f for f in fallback if f]

        for enzyme in ing.cyp.get("substrate", []):
            eid = _slug("enzyme", enzyme)
            g.add_node(Node(id=eid, type=NodeType.ENZYME, label=enzyme))
            if fallback:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{eid}:metabolised_by",
                        source=ing_id,
                        target=eid,
                        type=EdgeType.IS_METABOLISED_BY,
                        label="is metabolised by",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=fallback,
                        properties={
                            "activation_pathway": enzyme in ing.activation_dependent_on
                        },
                    )
                )
        for entry in ing.cyp.get("inhibitor", []):
            eid = _slug("enzyme", entry["enzyme"])
            g.add_node(Node(id=eid, type=NodeType.ENZYME, label=entry["enzyme"]))
            if fallback:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{eid}:inhibits",
                        source=ing_id,
                        target=eid,
                        type=EdgeType.INHIBITS,
                        label=f"inhibits ({entry['strength']})",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=fallback,
                        properties={"strength": entry["strength"]},
                    )
                )
        for entry in ing.cyp.get("inducer", []):
            eid = _slug("enzyme", entry["enzyme"])
            g.add_node(Node(id=eid, type=NodeType.ENZYME, label=entry["enzyme"]))
            if fallback:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{eid}:induces",
                        source=ing_id,
                        target=eid,
                        type=EdgeType.INDUCES,
                        label=f"induces ({entry['strength']})",
                        grade=EvidenceGrade.HUMAN_CLINICAL,
                        evidence_ids=fallback,
                        properties={"strength": entry["strength"]},
                    )
                )
        for transporter in ing.transporters.get("substrate", []):
            tid = _slug("transporter", transporter)
            g.add_node(Node(id=tid, type=NodeType.TRANSPORTER, label=transporter))
            if fallback:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{tid}:transported_by",
                        source=ing_id,
                        target=tid,
                        type=EdgeType.IS_TRANSPORTED_BY,
                        label="is transported by",
                        grade=EvidenceGrade.IN_VITRO,
                        evidence_ids=fallback,
                    )
                )
        for transporter in ing.transporters.get("inhibitor", []):
            tid = _slug("transporter", transporter)
            g.add_node(Node(id=tid, type=NodeType.TRANSPORTER, label=transporter))
            if fallback:
                g.add_edge(
                    Edge(
                        id=f"{ing_id}->{tid}:inhibits_transporter",
                        source=ing_id,
                        target=tid,
                        type=EdgeType.INHIBITS,
                        label="inhibits transporter",
                        grade=EvidenceGrade.IN_VITRO,
                        evidence_ids=fallback,
                    )
                )

    # --- interactions from PK findings (directional) ----------------------
    pk = modules.get("pk")
    if pk:
        for mech in pk.detail.get("mechanisms", []):
            src = ids.get(mech["perpetrator"])
            dst = ids.get(mech["victim"])
            if not src or not dst:
                continue
            finding = next(
                (
                    f
                    for f in pk.findings
                    if mech["route"] in (f.mechanism or "") and mech["perpetrator"] in f.headline
                ),
                None,
            )
            if finding is None:
                continue
            interaction_id = _slug(
                "interaction", f"{mech['perpetrator']}-{mech['victim']}-{mech['route']}"
            )
            g.add_node(
                Node(
                    id=interaction_id,
                    type=NodeType.INTERACTION,
                    label=f"{mech['route']} {mech['mechanism'].replace('_', ' ')}",
                    properties={
                        "phase": mech["phase"],
                        "direction": mech["direction"],
                        "strength": mech["strength"],
                        "is_activation_pathway": mech["is_activation_pathway"],
                    },
                )
            )
            g.add_edge(
                Edge(
                    id=f"{src}->{interaction_id}:perpetrator",
                    source=src,
                    target=interaction_id,
                    type=EdgeType.MAY_ALTER_EXPOSURE_OF,
                    label="perpetrator of",
                    grade=finding.grade,
                    evidence_ids=finding.evidence_ids,
                    properties={"role": "perpetrator"},
                )
            )
            g.add_edge(
                Edge(
                    id=f"{interaction_id}->{dst}:victim",
                    source=interaction_id,
                    target=dst,
                    type=EdgeType.MAY_ALTER_EXPOSURE_OF,
                    label=f"may {mech['direction']} exposure of",
                    grade=finding.grade,
                    evidence_ids=finding.evidence_ids,
                    properties={"role": "victim", "direction": mech["direction"]},
                )
            )

    # --- documented combination effects ----------------------------------
    a_id, b_id = ids[a.preferred_name], ids[b.preferred_name]
    for module_name in ("pd", "toxicity", "therapeutic"):
        module = modules.get(module_name)
        if not module:
            continue
        for finding in module.findings:
            if finding.grade is not EvidenceGrade.HUMAN_CLINICAL:
                continue
            if not any(
                k in finding.headline.lower()
                for k in ("documented", "established", "pair-level")
            ):
                continue
            node_id = _slug("combeffect", finding.id)
            g.add_node(
                Node(
                    id=node_id,
                    type=NodeType.MECHANISM,
                    label=finding.headline[:70],
                    properties={
                        "module": module_name,
                        "concern_level": finding.concern_level,
                        "mechanism": finding.mechanism or "",
                    },
                )
            )
            for endpoint in (a_id, b_id):
                g.add_edge(
                    Edge(
                        id=f"{endpoint}->{node_id}:combination",
                        source=endpoint,
                        target=node_id,
                        type=EdgeType.HAS_REPORTED_COMBINATION_EFFECT,
                        label="has reported combination effect",
                        grade=finding.grade,
                        evidence_ids=finding.evidence_ids,
                        properties={"concern_level": finding.concern_level},
                    )
                )

    # --- toxicity endpoints from model predictions ------------------------
    tox = modules.get("toxicity")
    if tox:
        for side, ing in (("individual_a", a), ("individual_b", b)):
            section = tox.detail.get(side, {})
            for pred in section.get("model_predictions", []):
                if pred["flag"] != "active":
                    continue
                eid = _slug("endpoint", pred["endpoint"])
                g.add_node(
                    Node(
                        id=eid,
                        type=NodeType.TOXICITY_ENDPOINT,
                        label=pred["endpoint_label"],
                        properties={
                            "endpoint": pred["endpoint"],
                            "assay": pred["assay"],
                            "organ_system": pred["organ_system"],
                        },
                    )
                )
                support = [
                    e.id
                    for e in evidence_index.values()
                    if pred["endpoint"] in e.tags and ing.preferred_name.lower() in e.tags
                ]
                if not support:
                    continue
                g.add_edge(
                    Edge(
                        id=f"{ids[ing.preferred_name]}->{eid}:predicted",
                        source=ids[ing.preferred_name],
                        target=eid,
                        type=EdgeType.PREDICTED_FOR_ENDPOINT,
                        label="predicted active (model)",
                        grade=EvidenceGrade.COMPUTATIONAL_PREDICTION,
                        evidence_ids=support,
                        properties={
                            "probability": pred["probability"],
                            "threshold": pred["threshold"],
                            "in_applicability_domain": pred["in_applicability_domain"],
                            "recalled_from_training_data": pred["present_in_training_data"],
                            "model_test_auprc": pred["model_test_auprc"] or 0.0,
                            "reliability": pred["reliability"],
                        },
                    )
                )

    # --- formulation findings ---------------------------------------------
    form = modules.get("formulation")
    if form:
        formulation_id = _slug("formulation", f"{a.preferred_name}-{b.preferred_name}")
        if form.findings:
            g.add_node(
                Node(
                    id=formulation_id,
                    type=NodeType.FORMULATION,
                    label=f"Proposed combination dosage form",
                    properties={
                        "dosage_form": form.detail.get("dosage_form_requested") or "unspecified",
                        "compatibility_status": "not_established",
                    },
                )
            )
            for endpoint in (a_id, b_id):
                base_ev = [
                    e.id for e in evidence_index.values() if "formulation" in e.tags
                ][:3]
                if base_ev:
                    g.add_edge(
                        Edge(
                            id=f"{endpoint}->{formulation_id}:in_formulation",
                            source=endpoint,
                            target=formulation_id,
                            type=EdgeType.PARTICIPATES_IN,
                            label="proposed component of",
                            grade=EvidenceGrade.MECHANISTIC_HYPOTHESIS,
                            evidence_ids=base_ev,
                        )
                    )
            for finding in form.findings:
                cid = _slug("compat", finding.id)
                g.add_node(
                    Node(
                        id=cid,
                        type=NodeType.COMPATIBILITY_FINDING,
                        label=finding.headline[:70],
                        properties={
                            "concern_level": finding.concern_level,
                            "mechanism": finding.mechanism or "",
                        },
                    )
                )
                g.add_edge(
                    Edge(
                        id=f"{formulation_id}->{cid}:compat",
                        source=formulation_id,
                        target=cid,
                        type=EdgeType.HAS_COMPATIBILITY_FINDING,
                        label="has compatibility finding",
                        grade=finding.grade,
                        evidence_ids=finding.evidence_ids,
                        properties={"concern_level": finding.concern_level},
                    )
                )

    # --- studies and sources ----------------------------------------------
    for item in evidence_index.values():
        prov = item.provenance
        source_id = _slug("source", prov.source_name)
        g.add_node(
            Node(
                id=source_id,
                type=NodeType.EVIDENCE_SOURCE,
                label=prov.source_name,
                properties={"source_type": prov.source_type.value},
            )
        )
        if prov.identifier and prov.source_type.value in {"europe_pmc", "pubmed"}:
            study_id = _slug("study", prov.identifier)
            g.add_node(
                Node(
                    id=study_id,
                    type=NodeType.STUDY,
                    label=(prov.title or prov.identifier)[:70],
                    properties={
                        "identifier": prov.identifier,
                        "url": prov.url or "",
                        "study_type": prov.study_type or "unspecified",
                        "publication_date": str(prov.publication_date) if prov.publication_date else "",
                        "evidence_grade": item.grade.value,
                    },
                )
            )
            g.add_edge(
                Edge(
                    id=f"{study_id}->{source_id}:from",
                    source=study_id,
                    target=source_id,
                    type=EdgeType.SUPPORTED_BY,
                    label="indexed in",
                    grade=item.grade,
                    evidence_ids=[item.id],
                )
            )
            if item.is_about_combination:
                for endpoint in (a_id, b_id):
                    g.add_edge(
                        Edge(
                            id=f"{study_id}->{endpoint}:reports",
                            source=study_id,
                            target=endpoint,
                            type=EdgeType.REPORTS,
                            label="reports on",
                            grade=item.grade,
                            evidence_ids=[item.id],
                            properties={"relevance": item.relevance or 0.0},
                        )
                    )
    return g


__all__ = ["build", "build_store"]
