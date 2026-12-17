# Claim and synthesis template

## One synthesis per question and comparable subgroup

**Finding [text]** — State the bounded conclusion and strength of evidence.
Give `group_reason` with the shared question, comparator, endpoint, time,
units and justified exclusions.

| Study | Document/paragraph | Verbatim evidence | Role | Estimate and uncertainty | Limitation |
|---|---|---|---|---|---|
| Study ID | `doc/pN` | exact quote incl. sign and population | support / counter / missing / uncertain | original and normalized with formula | impact on claim |

**Disagreements [disputed]** — List each pair of reports with differing values
or directions for the same study and endpoint, both values and locators, plus
precision, denominators, versions and corrections. Resolve with evidence or
leave unresolved and describe how the conclusion changes under either reading.
Distinguish contrary direction from different statistical precision.

**Scope and limits** — Name the covered documents, excluded documents and
reason, unreadable locations, missing fields, and what evidence would change
the conclusion. Distinguish `not_reported`, `unreadable`, `ambiguous` and
`inapplicable`.

**Manual review** — Compare against an independent extraction of every group
document. Check quote meaning, qualifiers, subgroup selection, study identity
and independence manually even when `audit.py` returns `valid=true`.

## Comparison matrix row (fallback shape)

```json
{
  "source_document_id": "docA",
  "paragraph_id": "p3",
  "study": "S1",
  "field": "primary endpoint",
  "value": 0.42,
  "unit": "proportion",
  "original_term": "response rate",
  "quote": "exact short original passage",
  "uncertainty": "95% CI 0.35-0.49",
  "status": "reported",
  "conversion": {"raw": null, "formula": null}
}
```

Use one row per document (or distinct experiment) and repeat field rows as the
workorder requires. Every cell must carry its own `source_document_id` and
`paragraph_id`; do not attach locators only at the document summary level.

## Pairwise gate decision (fallback shape)

```json
{
  "documents": ["docA", "docB"],
  "question": "comparison question",
  "gates": {
    "task": {"decision": "comparable", "A": "cited value", "B": "cited value", "evidence": "docA/p2; docB/p1", "rationale": "same endpoint"},
    "metric": {"decision": "undetermined", "A": "F1 micro", "B": "not reported", "evidence": "docA/p4", "rationale": "averaging missing on B"},
    "units": {"decision": "comparable", "A": "g/L", "B": "g/L", "evidence": "docA/p4; docB/p3", "rationale": "same unit"},
    "material": {"decision": "comparable", "A": "material", "B": "material", "evidence": "docA/p1; docB/p1", "rationale": "same class"},
    "pollutant": {"decision": "comparable", "A": "target", "B": "target", "evidence": "docA/p1; docB/p1", "rationale": "same target"},
    "budget": {"decision": "not_comparable", "A": "value", "B": "value", "evidence": "docA/p5; docB/p4", "rationale": "different window"}
  },
  "pooling": {"allowed": false, "reason": "metric or budget mismatch"},
  "conclusion": "compare only within comparable subgroups; state non-inferable claims"
}
```

Use the contract's allowed status values if they differ. Never mark
`comparable` without positive evidence; `undetermined` is not a license to
rank. Keep raw and converted values with formula and citations.

## Overall result.json fallback

See `references/result-template.json`. Preserve all fields from the runtime
`output_contract` and `case_id`; include `sources`, `comparison_matrix`,
`pairwise_comparisons`, `comparability_gates`, `synthesis_claims`,
`uncertainties`, `unresolved_conflicts`, `limitations`, `change_log` and an
honest `status`. If the contract specifies different names, merge these into
its schema rather than deleting its fields.
