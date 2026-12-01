# USER_GUIDE.md

For the researcher using the platform. What each screen is for, and — more
importantly — how to read what it tells you.

---

## Starting an assessment

1. **New assessment** → enter the two active pharmaceutical ingredients. A name,
   a synonym or a SMILES string all work; autocomplete draws on the offline
   catalogue.
2. **Resolve identity** on each. Check what comes back before continuing:
   - the preferred name and therapeutic class are what you intended;
   - the canonical SMILES and InChIKey identify the right substance;
   - **form caveats** are read. "Input specifies the tartrate form" means the
     active moiety is the same but the salt affects dissolution and stability.
     An undefined stereocentre means the input does not identify a single
     isomer, and isomers can differ in activity and toxicity.
3. Optionally add the therapeutic area, research objective and proposed dosage
   form. The dosage form shapes which formulation questions are asked. The
   objective is recorded for traceability — **it is never treated as evidence
   for itself.**
4. **Start assessment.** Two salt forms or stereoisomers of one parent are
   refused: they are not two ingredients.

You can leave the page. The assessment continues server-side and is persisted.

## Watching it run

The progress view shows the backend's actual stage log — ten stages, each
turning green when the server finishes it, with its real duration. A stage that
fails says so and names its error; the remaining stages are marked skipped and
the analysis is kept as a failed record with the stage log intact.

Retrieval is usually the slowest stage. If your deployment has no network access
to Europe PMC, it will still complete, with zero records and a note saying so.

## Reading the result

### Overview

- **The research-prioritisation label** — one of *Promising evidence profile*,
  *Further investigation required*, *Significant concerns identified*,
  *Insufficient evidence*. Below it is the rule trace: the explicit reason it
  was assigned. It is a prioritisation label for R&D triage, **not** a clinical
  safety classification, not a prescribing recommendation and not a regulatory
  determination.
- **Eight dimensions**, each with its own status and its **governing evidence
  grade**. Read the grade before the status. "Monitor · Mechanistic hypothesis"
  and "Monitor · Human clinical evidence" are very different situations.
- **Evidence coverage** — how many literature records were retrieved and which
  sources were reachable. If every source reads *unavailable*, the findings rest
  on curated reference data and model predictions. That is a coverage
  limitation, not a clean bill of health.
- **Conflicting findings**, when present, are shown side by side with their
  grades rather than reconciled into one answer.

### PK

The route panel shows what each ingredient does to and through CYP enzymes and
transporters. **Amber marks a route both ingredients use** — that is where
competition can occur.

A shared route is a question, not a conclusion. Whether exposure actually
changes depends on how saturated the route is at the intended doses, what
fraction of clearance runs through it, and whether either ingredient has a
narrow therapeutic index. The platform does not estimate exposure ratios; if a
source states one, it is shown with its citation, and if none does, the gap says
so.

### PD

Shared targets, shared pathways and shared **effect axes** (for example,
bleeding risk or QT prolongation). An overlap means the two agents may be
additive on that axis and that evidence is needed — it does not establish
synergy. Synergy requires a combination experiment analysed against an explicit
additivity reference model, and the platform will say when no such experiment
was found.

Distinct mechanisms are reported too, labelled as a hypothesis: they mean the
ingredients are not obviously redundant, which is not the same as a therapeutic
rationale.

### Toxicity

This page is deliberately split, and the split is the point.

- **Combination-specific evidence** sits at the top and is populated *only* from
  sources that studied the two ingredients together. When there are none, it
  says: *"Combination-specific toxicity has not been established from the
  available evidence."* It is never filled in using the two ingredients'
  individual predictions.
- **Overlapping single-agent liabilities** show where the two ingredients have
  independent liabilities in the same organ system or on the same effect axis.
  Useful for prioritising which combined effect to test — not a prediction of
  the combined effect.
- **Per-ingredient panels** hold that ingredient's own evidence: documented
  adverse effects, structural alerts and model predictions.

Reading the model predictions:

| What you see | What it means |
|---|---|
| Probability + `cal.` | Calibrated probability for **that one in-vitro endpoint** |
| Red bar / "active" | Above the endpoint's operating threshold (not always 0.5) |
| "measured value, not a prediction" | This compound is in that endpoint's training data; the number is a recalled measurement |
| "outside" domain | The structure is unlike the training set; treat the number as unreliable |
| Test AUPRC vs base rate | How much skill that endpoint's model actually has — check it before weighing the prediction |

No number on this page describes the pair. There is no combination model; the
models page says so explicitly.

### Formulation

Physicochemical properties relevant to co-formulation, with computed values
labelled as computed. Compatibility and stability are established
experimentally, so where no study was found the module lists the
pre-formulation and stability work that would be needed instead of inferring
compatibility.

### Evidence graph

Entities and relationships from this assessment. Line colour and dash pattern
encode the evidence grade — solid green for clinical, teal for in-vitro, dashed
grey for computational, dotted amber for hypothesis. Filter by grade to see what
survives when you keep only experimental evidence; click any relationship to
read its provenance.

If the graph says it holds no relationships, that is deliberate: a picture of
two ingredient names with nothing between them would carry no information.

### Evidence explorer

Every record retained for the assessment, filterable by grade, source type,
combination-specific and experimental-only, with free-text search. Each record
shows its source, identifier, study type, experimental model, dose context and
limitations. This is where to check anything the other pages assert.

### Report

The full assessment as Markdown, with an executive summary, per-module findings,
uncertainties, recommended investigations and references. Download as Markdown,
or as PDF when the server has a renderer installed.

## Three habits worth keeping

1. **Read the grade before the claim.** The interface will never hide it.
2. **Read the gaps.** They are listed as content because what is missing usually
   determines the next experiment.
3. **Treat "no evidence found" as a finding.** It means the sources were
   searched and came back empty, which is different from safety — and different
   again from a source being unreachable, which is reported separately.

## Troubleshooting

| Symptom | Cause and remedy |
|---|---|
| "The backend could not be reached" | API not running: `cd backend && uvicorn app.main:app --port 8000` |
| Ingredient not found | Not in the offline catalogue and external sources unreachable. Paste a SMILES string instead |
| Every source shows *unavailable* | No network access to PubChem/ChEMBL/Europe PMC. The assessment still runs on curated data; set `ENABLE_EXTERNAL_SOURCES=false` to stop retrying |
| No endpoint predictions | No model artifacts. Run `scripts/train.sh` |
| PDF export returns a message | `reportlab` not installed server-side; use the Markdown export |
| Assessment failed | The stage log on the analysis page names the stage and the error |
