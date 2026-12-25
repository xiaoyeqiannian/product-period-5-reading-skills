---
name: cross-document-comparison-synthesis
description: Compare and synthesize multiple research documents with a common-field matrix, exact paragraph-level evidence, comparability gates, and explicit uncertainty. Use when asked to align methods, conditions, metrics, results, or conclusions across papers without pooling incompatible evidence.
---

# Cross-document comparison and synthesis

Read the actual `/input/comparison-workorder.json`, `/input/case.json`, `/input/task.md`, and every supplied corpus document. In a local replay, resolve the equivalent paths beneath the current working directory. Do not infer content from filenames or domain labels. Work in `/app/work` (or `work/` locally) and write final deliverables to `/app/output` (or `output/` locally).

## Procedure

1. Read the work order first. Preserve its `case_id`, question, document set, requested dimensions, and every field in `output_contract`. Inventory all documents and read each one, including tables and figure captions when available. If a document cannot be parsed, report the affected document and fields instead of substituting guesses.
2. Save an honest partial `result.json` early, then improve it. Use only status values allowed by the work order; otherwise use `success`, `partial`, `unable_to_determine`, or `failed`.
3. Build one common-field matrix row per source document. Include the requested dimensions and, when reported, research object, data/sample, method, experimental conditions, metric definition, units, budget or dose, main result, conclusion, and limitations. Keep original values and units; any normalization must be an additional value with its conversion stated.
4. Attach evidence to every reported matrix value and synthesis claim using the exact `source_document_id` and `paragraph_id`, plus a short verbatim quote. Represent each matrix field as an object with `value` and `evidence` keys so no citation can be detached from its cell. Add page, table, figure, or section locators when present. Never cite a paragraph that does not contain the claim. Use `not_reported` for absent information and `uncertain` for unresolved ambiguity; neither means zero or agreement.
5. Test comparability separately for `task`, `metric`, `units`, `material`, `pollutant`, and `budget` before synthesis. For each gate, record `comparable`, `not_comparable`, or `undetermined`, the compared values, reason, and supporting evidence. Missing information makes a gate undetermined, not comparable.
6. Perform quantitative pooling only when all six gates are comparable and the underlying estimands and conditions genuinely match. Otherwise set pooling as not justified and do not calculate a pooled effect, average, ranking, or consensus magnitude. Report within-document findings and condition-linked differences instead. Do not pool unlike datasets, pollutants, dyes, materials, metrics, or budgets.
7. Classify cross-document conclusions as consistent, partially consistent, conflicting, or undetermined. Explain conflicts only with supported differences in sample, method, conditions, metric, or evaluation setup; label other explanations as hypotheses.
8. Write `result.json` containing exactly the required contract fields (additional diagnostic fields are allowed only if useful), and `comparison.md` with the matrix, gate decisions, evidence-linked synthesis, uncertainties, and review instructions. Ensure `sources` lists all cited documents and `change_records` records the partial checkpoint and final validation.

## Final self-check

- Every requested document appears once in the matrix and every contract field is present.
- Every factual cell and synthesis claim has an exact document/paragraph citation and verbatim quote.
- All six comparability gates are explicit, including unreported and noncomparable conditions.
- No unsupported pooled value or causal explanation remains.
- JSON parses, source identifiers resolve, quotes match the cited paragraphs, and status reflects any limitations.

## Minimal invocation example (synthetic illustration only)

Input: a work order naming two documents and the six dimensions above, with corpus files containing stable document and paragraph identifiers.

Call: load this Skill and ask, “Compare these documents under the work order and decide whether quantitative pooling is justified.”

Illustrative output shape: `output/result.json` with `case_id`, `status`, `comparison_matrix`, `comparability`, `synthesis`, `sources`, `uncertainty`, and `change_records`, plus `output/comparison.md`. Values must come from the supplied documents; this example prescribes no research result.

## Limits and handoff

No external dependency is required. PDF/OCR tools available in the runtime may be used, but unreadable figures, missing identifiers, conflicting versions, and unrelated documents must be disclosed. For duplicate versions, keep identifiers distinct and state the version-selection basis. A partial result must name the unreadable source, affected fields, and exact manual review location.
