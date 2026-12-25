---
name: evidence-aligned-document-comparison
description: Compare multiple research documents in a common-field, evidence-traceable matrix; gate quantitative synthesis on task, metric, units, material, pollutant, and budget; and write honest JSON and Markdown deliverables.
---

# Evidence-aligned document comparison

## Invocation

Use this Skill for a request to compare or synthesize multiple supplied research documents. No scripts, dependencies, network access, or prepared answers are needed.

1. Read `/input/comparison-workorder.json`, `/input/case.json`, `/input/task.md` when present, and **every supplied corpus document**, including every paragraph record. Treat the documents—not filenames, labels, or prior knowledge—as factual sources.
2. Work under `/app/work`; save partial deliverables early if processing may be interrupted.
3. Write `/app/output/result.json` and a human-readable `/app/output/report.md`. Use the input `output_contract`, including every original field, and copy `case_id` exactly.

## Method

### 1. Inventory and evidence ledger

- Record every supplied document and its read status. Do not silently omit unreadable, duplicate, conflicting, or apparently irrelevant documents.
- Preserve `source_document_id` and `paragraph_id` exactly as supplied; never renumber, shorten, or invent them.
- For each extracted value, retain a contiguous, verbatim source passage and its exact locator. Keep `evidence` unchanged even when a separate `normalized_value` is used. Do not use ellipses, paraphrases, or reconstructed quotations as verbatim evidence.
- If several paragraphs support one field, retain all necessary locators and passages. If several values conflict, retain each value with its own evidence.

### 2. Common-field comparison matrix

Use the workorder's fields and definitions. Unless it specifies otherwise, include at least: `task`, `metric`, `units`, `material`, `pollutant`, `budget`, `removal_efficiency`, and `limitations`; retain dataset/sample, method, experimental conditions, and other fields needed to interpret the result.

Use one consistent field vocabulary across documents. A long-format row per document/paragraph is suitable:

```json
{
  "source_document_id": "exact id",
  "paragraph_id": "exact id",
  "field": "metric",
  "reported_value": "exact source value",
  "normalized_value": "optional normalized value",
  "units": "source and normalized units as applicable",
  "evidence": "verbatim source passage"
}
```

Keep source-specific conditions attached to values. Mark missing information as `unreported`; use `unclear` for ambiguous text and `unreadable` for extraction failures. Never convert these states to zero, “none,” or an assumed default. Explain any unit conversion and retain the original value and units.

### 3. Six-dimension comparability gate

Before **any** quantitative cross-document synthesis, evaluate every proposed comparison group separately for:

1. **Task:** same research objective, outcome, and relevant experimental scope.
2. **Metric:** same definition, calculation, aggregation, and direction.
3. **Units:** identical or explicitly convertible without changing meaning; preserve conversion details.
4. **Material:** same material identity and relevant form, composition, and preparation conditions.
5. **Pollutant:** same pollutant identity and relevant conditions; never pool unlike dyes.
6. **Budget:** same budget type, amount, units, and accounting scope; do not infer equivalence between different budgets.

For each dimension, record `comparable`, `noncomparable`, or `not_established`, with a reason and exact source references. Unreported or ambiguous conditions mean `not_established`, not implicit agreement. Also check dataset/sample identity and other outcome-changing conditions. Never pool unlike datasets or dyes, even when the six required checks pass.

Only a group for which all six dimensions are explicitly `comparable`, with no known incompatible dataset or condition, is eligible for quantitative synthesis. One differing, missing, or unclear dimension blocks pooling for that group. Retain the blocked group, all source-level values, all noncomparable conditions, and the reason; do not delete them to obtain a pooled result.

### 4. Bounded synthesis

- For blocked groups, provide only source-specific statements and qualitative comparison supported by evidence. Set the synthesis status to `blocked` and identify the blocking dimensions. Do not calculate a pooled mean, combined efficiency, meta-analytic estimate, or cross-dataset/dye aggregate.
- For eligible groups, report each input value and locator, the synthesis method/formula, and the result. Pool only quantities supported by the reported data and workorder; otherwise use a clearly labelled descriptive comparison rather than inventing weights, denominators, variance, or significance.
- Distinguish agreement, partial agreement, and conflict. Attribute differences only to documented conditions; label proposed explanations as hypotheses. Never resolve conflicts by majority vote or discard a dissenting source.
- Preserve every limitation and unreported condition in the matrix, uncertainty, and report.

### 5. Output contract

Populate every original `output_contract` field, normally these exact top-level keys:

- `case_id`: exact input identifier.
- `status`: honest overall state such as `success`, `partial`, `unable_to_determine`, or `failed`; explain reasons in the result and report.
- `comparison_matrix`: aligned fields with exact locators and verbatim evidence.
- `comparability`: all six decisions, rationales, source references, and affected groups.
- `synthesis`: eligible calculations or an explicit pooling block; never omit blocked results.
- `sources`: every document used, exact `source_document_id`/`paragraph_id`, verbatim evidence, and read status.
- `uncertainty`: unreported, unclear, conflicting, noncomparable, and unreadable items.
- `change_records`: files processed, conversions, grouping/exclusion decisions, corrections, and output updates; do not invent runtimes, scores, or events.

Ensure `result.json` parses as JSON. In `report.md`, provide the comparison table, six-dimension gate, bounded synthesis, evidence/source list, limitations and uncertainty, status, and change records. Use the same values and identifiers in both deliverables.

## Minimal synthetic example (not a formal answer)

Two invented records both concern removal of `ExampleDye` by `ExampleCarbon`, measured as percent removal. `S1/p1` reports 70% at an adsorbent-dose budget of 1 g/L; `S2/p1` reports 80% at 2 g/L. The matrix retains both paragraphs and their exact evidence. Task, metric, units, material, and pollutant are comparable, but **budget is noncomparable**. Therefore `synthesis.status` is `blocked`; no pooled 75% is calculated, and both values and budgets remain in the output.

## Limitations

The Skill cannot establish comparability or numerical correctness that the sources do not support. Unit conversion does not make different metrics, materials, pollutants, datasets, or budgets equivalent. Unreadable tables/figures and missing denominators may prevent extraction or pooling. Qualitative conflict explanations are hypotheses unless the documents demonstrate the cause.

## Failure handling

- For malformed input, missing files, or parse failures, record the exact path and error, continue with readable documents when possible, and use `partial`; use `failed` when no meaningful comparison can be produced.
- For an unreadable paragraph or figure, mark only the affected fields `unreadable`, retain its locator, and block any synthesis that depends on it.
- For duplicates or multiple versions, preserve identifiers and versions and do not silently merge them.
- For unresolved contradictions, report all supported positions and the unresolved cause; use `unable_to_determine` where appropriate rather than choosing one.
- If output writing is interrupted, preserve the most recent honest partial JSON/report and record remaining work in `uncertainty` and `change_records`.

## Self-check

Before finishing, verify:

- Every supplied corpus document and paragraph is accounted for; no single-paper summary replaces the comparison.
- Every key value and synthesis claim has exact `source_document_id`, `paragraph_id`, and verbatim evidence; identifiers match the input byte-for-byte.
- All common fields, unreported values, limitations, conflicts, and noncomparable conditions remain visible.
- All six gate dimensions have explicit decisions, and no quantitative synthesis crosses a `noncomparable` or `not_established` dimension.
- No unlike datasets or dyes are pooled; original values/units and any conversions are retained.
- `case_id` is exact, every original output-contract field is present, status and uncertainty are honest, `result.json` parses, and `report.md` is readable and consistent with it.
