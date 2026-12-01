"""Research report generation.

The report renders **only** what the stored analysis contains. There is no
template prose that asserts a finding, no placeholder conclusion, and no
summary sentence that is not derived from the persisted dimensions. Where a
section has no content, it says so explicitly — an empty section in a research
report is information.

Markdown is produced directly; PDF is produced from it when a renderer is
available, and the API reports honestly when it is not.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from app.database.models import Analysis

_GRADE_ORDER = (
    "human_clinical",
    "human_observational",
    "animal_in_vivo",
    "in_vitro",
    "computational_prediction",
    "mechanistic_hypothesis",
    "no_evidence",
)

_GRADE_LABEL = {
    "human_clinical": "Human clinical evidence",
    "human_observational": "Human observational evidence",
    "animal_in_vivo": "Animal in-vivo evidence",
    "in_vitro": "In-vitro evidence",
    "computational_prediction": "Computational prediction",
    "mechanistic_hypothesis": "Mechanistic hypothesis",
    "no_evidence": "No evidence located",
}

_STATUS_LABEL = {
    "supported": "Supported",
    "concern": "Concern identified",
    "monitor": "Investigate further",
    "not_established": "Not established",
    "insufficient_evidence": "Insufficient evidence",
}


def _h(level: int, text: str) -> str:
    return f"\n{'#' * level} {text}\n"


def _module_section(name: str, module: dict[str, Any]) -> str:
    out = _h(3, module.get("display_name", name))
    findings = module.get("findings", [])
    if findings:
        for f in findings:
            out += (
                f"\n**{f['headline']}**  \n"
                f"*Evidence grade: {_GRADE_LABEL.get(f['grade'], f['grade'])} · "
                f"Concern level: {f['concern_level']}*\n\n{f['detail']}\n"
            )
            if f.get("mechanism"):
                out += f"\nMechanism: {f['mechanism']}\n"
            if f.get("evidence_ids"):
                out += f"\nSupporting evidence: {', '.join(f['evidence_ids'][:8])}\n"
    else:
        out += "\nNo finding was produced by this module.\n"

    gaps = module.get("evidence_gaps", [])
    if gaps:
        out += _h(4, "Evidence gaps")
        for g in gaps:
            out += f"- {g}\n"

    investigations = module.get("recommended_investigations", [])
    if investigations:
        out += _h(4, "Recommended investigations")
        for i, item in enumerate(investigations, 1):
            out += f"{i}. {item}\n"
    return out


def _ingredient_block(ing: dict[str, Any] | None, label: str) -> str:
    if not ing:
        return f"\n**{label}:** not resolved.\n"
    out = _h(3, f"{label}: {ing.get('preferred_name', 'unknown')}")
    rows = [
        ("Query as entered", ing.get("query")),
        ("Therapeutic class", ing.get("therapeutic_class")),
        ("Mechanism of action", ing.get("mechanism")),
        ("Molecular formula", ing.get("molecular_formula")),
        ("Molecular weight", ing.get("molecular_weight")),
        ("Canonical SMILES", ing.get("canonical_smiles")),
        ("InChIKey", ing.get("inchikey")),
        ("PubChem CID", ing.get("pubchem_cid")),
        ("ChEMBL ID", ing.get("chembl_id")),
        ("Structure source", ing.get("structure_source")),
        ("Narrow therapeutic index", "Yes" if ing.get("narrow_therapeutic_index") else "No"),
    ]
    out += "\n| Field | Value |\n|---|---|\n"
    for key, value in rows:
        out += f"| {key} | {value if value not in (None, '', []) else '*not available*'} |\n"

    form = ing.get("form") or {}
    if form.get("salt_or_hydrate") or form.get("stereochemistry"):
        out += _h(4, "Form annotation")
        for note in form.get("notes", []):
            out += f"- {note}\n"

    targets = ing.get("targets") or []
    if targets:
        out += f"\n**Targets:** {', '.join(targets)}\n"
    pathways = ing.get("pathways") or []
    if pathways:
        out += f"\n**Pathways:** {', '.join(pathways)}\n"
    indications = ing.get("indications") or []
    if indications:
        out += f"\n**Indications:** {', '.join(indications)}\n"

    cyp = ing.get("cyp") or {}
    if any(cyp.values()):
        out += _h(4, "Metabolic profile")
        if cyp.get("substrate"):
            out += f"- Substrate of: {', '.join(cyp['substrate'])}\n"
        for entry in cyp.get("inhibitor", []):
            out += f"- Inhibitor of {entry['enzyme']} ({entry['strength']})\n"
        for entry in cyp.get("inducer", []):
            out += f"- Inducer of {entry['enzyme']} ({entry['strength']})\n"
    tp = ing.get("transporters") or {}
    if tp.get("substrate"):
        out += f"- Transporter substrate: {', '.join(tp['substrate'])}\n"
    if tp.get("inhibitor"):
        out += f"- Transporter inhibitor: {', '.join(tp['inhibitor'])}\n"

    missing = ing.get("missing_information") or []
    if missing:
        out += _h(4, "Information not available")
        for m in missing:
            out += f"- {m}\n"
    return out


def render_markdown(analysis: Analysis) -> str:
    a = analysis.ingredient_a or {}
    b = analysis.ingredient_b or {}
    assessment = analysis.assessment or {}
    modules = analysis.modules or {}
    graph = analysis.graph or {}
    retrieval = analysis.retrieval or {}
    summary = assessment.get("summary", {})
    dimensions = assessment.get("dimensions", [])

    name_a = a.get("preferred_name", analysis.ingredient_a_query)
    name_b = b.get("preferred_name", analysis.ingredient_b_query)

    md = f"# Drug Combination Research Assessment\n\n## {name_a} + {name_b}\n"
    md += (
        f"\n*Analysis ID: `{analysis.id}` · "
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} · "
        f"Platform version: {analysis.platform_version}*\n"
    )

    md += _h(2, "Scope and limitations of this document")
    md += (
        "\nThis is a pharmaceutical R&D decision-support assessment. It is **not** a "
        "prescription interaction check, **not** a clinical safety determination, and "
        "**not** a regulatory submission document. It does not replace laboratory "
        "testing, and nothing in it constitutes clinical or regulatory approval.\n\n"
        "Every statement below carries an evidence grade. Statements graded "
        "*Mechanistic hypothesis* or *Computational prediction* are not measurements; "
        "they indicate where evidence should be sought. Sections reporting that "
        "something could not be established are reporting a real result.\n"
    )

    # --- executive summary ----------------------------------------------
    md += _h(2, "1. Executive summary")
    if summary:
        md += f"\n**Research prioritisation label: {summary.get('label', 'unknown')}**\n"
        md += f"\n{summary.get('meaning', '')}\n"
        if summary.get("rationale"):
            md += "\nBasis for this label:\n"
            for r in summary["rationale"]:
                md += f"- {r}\n"
        md += f"\n> {summary.get('disclaimer', '')}\n"
    else:
        md += "\nNo assessment summary is available for this analysis.\n"

    if dimensions:
        md += _h(3, "Assessment dimensions")
        md += (
            "\nThe eight dimensions below are reported separately and are deliberately "
            "not combined into an overall score.\n\n"
        )
        md += "| Dimension | Status | Governing evidence grade | Findings |\n|---|---|---|---|\n"
        for d in dimensions:
            md += (
                f"| {d['label']} | {_STATUS_LABEL.get(d['status'], d['status'])} | "
                f"{d['governing_grade_display']} | {d['n_findings']} |\n"
            )
        md += f"\n{assessment.get('no_single_score_rationale', '')}\n"

    # --- candidate details -----------------------------------------------
    md += _h(2, "2. Candidate active pharmaceutical ingredients")
    md += _ingredient_block(a, "Ingredient A")
    md += _ingredient_block(b, "Ingredient B")

    # --- modules ----------------------------------------------------------
    section_titles = {
        "therapeutic": "3. Therapeutic rationale",
        "pk": "4. Pharmacokinetic findings",
        "pd": "5. Pharmacodynamic findings",
        "toxicity": "6. Toxicity assessment",
        "formulation": "7. Formulation considerations",
    }
    for key, title in section_titles.items():
        module = modules.get(key)
        md += _h(2, title)
        if not module:
            md += "\nThis module did not run for this analysis.\n"
            continue
        if key == "toxicity":
            detail = module.get("detail", {})
            comb = detail.get("combination_specific", {})
            md += _h(3, "6.1 Combination-specific toxicity evidence")
            md += f"\n**{comb.get('status', 'Status unavailable.')}**\n"
            md += f"\n{comb.get('note', '')}\n"
            md += f"\n{comb.get('model_unavailable_reason', '')}\n"
            md += _h(3, "6.2 Individual ingredient evidence")
            md += (
                f"\n{detail.get('separation_guarantee', '')}\n"
            )
        md += _module_section(key, module)

    # --- graph -------------------------------------------------------------
    md += _h(2, "8. Evidence graph summary")
    stats = graph.get("statistics", {})
    if stats:
        md += (
            f"\nThe evidence graph contains **{stats.get('n_nodes', 0)} nodes** and "
            f"**{stats.get('n_edges', 0)} relationships**, of which "
            f"**{stats.get('n_experimentally_supported_edges', 0)}** are supported by "
            f"experimental or clinical evidence. Graph backend: "
            f"`{graph.get('backend', 'unknown')}`.\n"
        )
        if stats.get("edges_by_evidence_grade"):
            md += "\n| Evidence grade | Relationships |\n|---|---|\n"
            for grade in _GRADE_ORDER:
                count = stats["edges_by_evidence_grade"].get(grade)
                if count:
                    md += f"| {_GRADE_LABEL[grade]} | {count} |\n"
        md += (
            "\nEvery relationship in the graph carries the identifiers of the evidence "
            "supporting it; relationships without provenance are rejected when the graph "
            "is built.\n"
        )
    else:
        md += "\nNo evidence graph was produced for this analysis.\n"

    # --- conflicts ---------------------------------------------------------
    md += _h(2, "9. Conflicting findings")
    conflicts = assessment.get("conflicting_findings", [])
    if conflicts:
        md += "\nThe following findings point in different directions. Both sides are "
        md += "retained rather than reconciled.\n"
        for c in conflicts:
            md += f"\n- **{c['type'].replace('_', ' ').title()}** — {c['description']}\n"
    else:
        md += "\nNo contradictory findings were detected among the retrieved evidence.\n"

    # --- uncertainties -----------------------------------------------------
    md += _h(2, "10. Uncertainties and evidence gaps")
    gap_dimension = next((d for d in dimensions if d["key"] == "uncertainties"), None)
    if gap_dimension and gap_dimension["gaps"]:
        for g in gap_dimension["gaps"]:
            md += f"- {g}\n"
    else:
        md += "\nNo major evidence gap was recorded.\n"

    # --- recommendations ---------------------------------------------------
    md += _h(2, "11. Research recommendations")
    recommendations = assessment.get("recommended_investigations", {})
    if recommendations:
        for module_name, items in recommendations.items():
            if not items:
                continue
            md += _h(3, modules.get(module_name, {}).get("display_name", module_name))
            for i, item in enumerate(items, 1):
                md += f"{i}. {item}\n"
    else:
        md += "\nNo recommendations were generated.\n"

    # --- sources and provenance -------------------------------------------
    md += _h(2, "12. Evidence sources and provenance")
    statuses = analysis.source_statuses or []
    if statuses:
        md += "\n| Source | Status | Records | Detail |\n|---|---|---|---|\n"
        seen: set[tuple[str, str]] = set()
        for s in statuses:
            key = (s.get("source", ""), s.get("status", ""))
            if key in seen:
                continue
            seen.add(key)
            md += (
                f"| {s.get('source')} | {s.get('status')} | {s.get('records_returned', 0)} | "
                f"{(s.get('detail') or '—')[:120]} |\n"
            )
    index_stats = retrieval.get("index_stats", {})
    if index_stats:
        md += _h(3, "Retrieval configuration")
        md += (
            f"\n- Records retrieved: {index_stats.get('n_records', 0)}\n"
            f"- Passages indexed: {index_stats.get('n_chunks', 0)}\n"
            f"- Queries executed: {index_stats.get('n_queries', 0)}\n"
            f"- Records mentioning both ingredients: {index_stats.get('n_mentioning_both', 0)}\n"
            f"- Lexical backend: `{index_stats.get('lexical_backend')}`\n"
            f"- Vector backend: `{index_stats.get('vector_backend')}`\n"
            f"- Fusion: `{index_stats.get('fusion')}`\n"
            f"- Reranker: `{index_stats.get('reranker')}`\n"
        )
        embedder = index_stats.get("embedder", {})
        if embedder:
            md += f"- Embedding provider: `{embedder.get('provider')}` "
            md += f"(dimension {embedder.get('dimension')}, fitted: {embedder.get('fitted')})\n"
            if embedder.get("limitation"):
                md += f"- Embedding limitation: {embedder['limitation']}\n"
    for note in retrieval.get("notes", []):
        md += f"\n> {note}\n"

    # --- references --------------------------------------------------------
    md += _h(2, "13. References")
    literature = [
        e
        for e in (analysis.evidence or [])
        if e.source_type in {"europe_pmc", "pubmed"} and e.url
    ]
    if literature:
        literature.sort(key=lambda e: (-(e.relevance or 0.0)))
        for i, e in enumerate(literature, 1):
            bits = [e.title or e.statement]
            if e.publication_date:
                bits.append(e.publication_date[:4])
            if e.identifier:
                bits.append(e.identifier)
            md += f"{i}. {'. '.join(str(x) for x in bits)}. <{e.url}>\n"
    else:
        md += (
            "\nNo literature references were retrieved for this analysis. Findings rest on "
            "the platform's offline curated reference table of approved-label and "
            "regulatory-guidance statements, and on its own model predictions. Both are "
            "labelled as such throughout this report.\n"
        )

    curated_count = sum(
        1 for e in (analysis.evidence or []) if e.source_type == "curated_reference"
    )
    model_count = sum(1 for e in (analysis.evidence or []) if e.source_type == "platform_model")
    md += _h(3, "Non-literature evidence used")
    md += (
        f"\n- Curated reference statements (offline, approved-label and regulatory "
        f"guidance derived): {curated_count}\n"
        f"- Platform model predictions: {model_count}\n"
    )
    if analysis.model_versions:
        md += f"- Model versions: {', '.join(sorted(analysis.model_versions.values()))}\n"
    md += f"- Featurizer version: `{analysis.featurizer_version}`\n"

    md += _h(2, "14. Reproducibility")
    md += (
        f"\n- Analysis ID: `{analysis.id}`\n"
        f"- Created: {analysis.created_at}\n"
        f"- Completed: {analysis.completed_at}\n"
        f"- Graph backend: `{analysis.graph_backend}`\n"
        f"- Vector backend: `{analysis.vector_backend}`\n"
    )
    if analysis.stage_log:
        md += "\n| Stage | Status | Duration (ms) |\n|---|---|---|\n"
        for s in analysis.stage_log:
            md += f"| {s.get('label')} | {s.get('status')} | {s.get('duration_ms')} |\n"
    return md


def render_pdf(markdown_text: str, title: str) -> bytes | None:
    """Render the report to PDF. Returns ``None`` when no renderer is installed.

    The API reports the absence honestly rather than returning an empty file.
    """
    try:
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError:
        return None

    import html
    import re

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body",
        parent=styles["BodyText"],
        fontSize=9.5,
        leading=13.5,
        alignment=TA_LEFT,
        spaceAfter=5,
    )
    heads = {
        1: ParagraphStyle("H1", parent=styles["Heading1"], fontSize=17, spaceBefore=10, spaceAfter=8, textColor="#0B1F3A"),
        2: ParagraphStyle("H2", parent=styles["Heading2"], fontSize=13.5, spaceBefore=12, spaceAfter=6, textColor="#0B1F3A"),
        3: ParagraphStyle("H3", parent=styles["Heading3"], fontSize=11.5, spaceBefore=9, spaceAfter=4, textColor="#13507A"),
        4: ParagraphStyle("H4", parent=styles["Heading4"], fontSize=10.5, spaceBefore=7, spaceAfter=3, textColor="#13507A"),
    }
    quote = ParagraphStyle(
        "Quote", parent=body, leftIndent=8 * mm, textColor="#5A4300", backColor="#FFF8E1",
        borderPadding=4, spaceBefore=4, spaceAfter=6,
    )

    def inline(text: str) -> str:
        text = html.escape(text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)
        text = re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', text)
        text = re.sub(r"&lt;(https?://[^&]+)&gt;", r'<link href="\1" color="#13507A">\1</link>', text)
        return text

    story: list = []
    for raw in markdown_text.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            story.append(Spacer(1, 3))
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-", ":", " "} for c in cells if c):
                continue
            story.append(Paragraph(inline(" &nbsp;·&nbsp; ".join(cells)), body))
            continue
        if line.startswith("> "):
            story.append(Paragraph(inline(line[2:]), quote))
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            story.append(Paragraph(inline(line[level:].strip()), heads.get(min(level, 4), heads[4])))
            continue
        if line.lstrip().startswith(("- ", "* ")):
            story.append(Paragraph(f"• {inline(line.lstrip()[2:])}", body))
            continue
        if re.match(r"^\d+\.\s", line.lstrip()):
            story.append(Paragraph(inline(line.lstrip()), body))
            continue
        story.append(Paragraph(inline(line), body))

    doc.build(story)
    return buffer.getvalue()


__all__ = ["render_markdown", "render_pdf"]
