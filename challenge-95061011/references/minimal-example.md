# Minimal invocation example (synthetic, illustrative only)

This is a synthetic example for checking the interface and scripts. It is
**not** a formal test case, contains no real paper data and any output shown
below is illustrative only.

## Input fixture

`/app/work/demo/input` contains two short synthetic documents and metadata:

- `docA.md`: `Synthetic Trial A. In adults, response at week 4 was 42% (n=40 per arm).`
- `docB.md`: `Synthetic Trial B. In adults, response at week 4 was 38% (n=40 per arm).`
- `case.json`: `{"case_id": "demo-synthetic-001", "output_contract": {"fields": [{"name": "answer"}, {"name": "comparison_matrix"}, {"name": "comparability_gates"}, {"name": "synthesis_claims"}, {"name": "sources"}, {"name": "uncertainty"}]}}`
- `comparison-workorder.json`: question asks to compare week-4 response in
  adults across the two synthetic trials.

## 1. Inventory

```bash
cd /skills/weekly-skill
python3 scripts/survey_corpus.py /app/work/demo/input > /app/work/inventory.json
```

Illustrative excerpt:

```json
{
  "documents": {
    "docA": {"path": "docA.md", "locator_kind": "assigned",
             "paragraphs": {"p1": "Synthetic Trial A. In adults, response at week 4 was 42% (n=40 per arm)."}},
    "docB": {"path": "docB.md", "locator_kind": "assigned",
             "paragraphs": {"p1": "Synthetic Trial B. In adults, response at week 4 was 38% (n=40 per arm)."}}
  },
  "inventory": ["docA", "docB"],
  "warnings": []
}
```

## 2. Counts

`/app/work/demo/arms.json`:

```json
{"rows": [["docA", "S1", {"control": 40, "treated": 40}],
          ["docB", "S2", {"control": 40, "treated": 40}]],
 "disjoint": true}
```

```bash
python3 scripts/count.py < /app/work/demo/arms.json
```

Illustrative output: `documents=2`, `studies=2`, `people=160`, `issues=[]`.

## 3. Compare a pair

`/app/work/demo/pair.json` (week-4 response proportions, same definition):

```json
{"matched": true, "raw": [0.42, 0.38], "metric": "response at week 4",
 "higher_is_better": [true, true], "range": [0, 1]}
```

```bash
python3 scripts/compare.py < /app/work/demo/pair.json
```

Returns `winner: "A"`, `aligned: [0.42, 0.38]`, `formula: "identity"`,
`reason: "descriptive point estimates only"`.

For the same values labelled F1 with different averaging:

```json
{"matched": true, "raw": [0.42, 0.38], "metric": "F1-score",
 "averaging": ["micro", "macro"]}
```

Returns `winner: "not_comparable"`, `reason: "different averaging"` even
though the two numbers are otherwise comparable.

## 4. Audit one claim

`/app/work/demo/claim.json`:

```json
{
  "claim": {
    "text": "Synthetic trial A reported a higher week-4 response than B in adults.",
    "group_reason": "Both are synthetic adult week-4 response comparisons; no pooling requested.",
    "evidence": [
      {"ref": "docA/p1", "role": "support", "quote": "response at week 4 was 42%"},
      {"ref": "docB/p1", "role": "counter", "quote": "response at week 4 was 38%"}
    ],
    "disputed": []
  },
  "register": {
    "docA/p1": {"study": "S1", "endpoint": "response at week 4", "value": 0.42, "role": "support"},
    "docB/p1": {"study": "S2", "endpoint": "response at week 4", "value": 0.38, "role": "counter"}
  },
  "documents": {
    "docA": {"p1": "Synthetic Trial A. In adults, response at week 4 was 42% (n=40 per arm)."},
    "docB": {"p1": "Synthetic Trial B. In adults, response at week 4 was 38% (n=40 per arm)."}
  },
  "inventory": ["docA", "docB"]
}
```

```bash
python3 scripts/audit.py < /app/work/demo/claim.json
```

Returns `{"valid": true, "issues": [], "warnings": []}`. Change the quote to
`"42%"` and it still passes sign/quote checks, but if the original said
`"-42%"` and the quote dropped the sign, the audit reports `quote docA/p1`.

## 5. Illustrative result.json fragment (synthetic, not a formal answer)

```json
{
  "case_id": "demo-synthetic-001",
  "status": "success",
  "answer": "In the two synthetic trials, week-4 response in adults was 42% in A and 38% in B; no pooling or significance claim is made.",
  "comparison_matrix": [
    {"source_document_id": "docA", "paragraph_id": "p1", "study": "S1", "field": "week-4 response", "value": 0.42, "unit": "proportion", "quote": "response at week 4 was 42%", "status": "reported"},
    {"source_document_id": "docB", "paragraph_id": "p1", "study": "S2", "field": "week-4 response", "value": 0.38, "unit": "proportion", "quote": "response at week 4 was 38%", "status": "reported"}
  ],
  "comparability_gates": [
    {"documents": ["docA", "docB"], "task": "comparable", "metric": "comparable", "units": "comparable", "material": "comparable", "pollutant": "inapplicable", "budget": "undetermined", "rationale": "synthetic illustration"}
  ],
  "pairwise_comparisons": [{"documents": ["docA", "docB"], "metric": "response at week 4", "winner": "A", "note": "descriptive only"}],
  "synthesis_claims": [{"text": "A reported 42% vs B 38% in synthetic adults.", "evidence": ["docA/p1", "docB/p1"], "scope": "synthetic only"}],
  "sources": [{"source_document_id": "docA", "paragraph_id": "p1"}, {"source_document_id": "docB", "paragraph_id": "p1"}],
  "uncertainty": ["Synthetic example only; no real papers or hidden case data."],
  "uncertainties": ["Synthetic example only; no real papers or hidden case data."],
  "unresolved_conflicts": [],
  "limitations": ["No pooling; no statistical inference."],
  "change_log": ["Initial illustrative result."]
}
```

Check the fragment with:

```bash
python3 scripts/validate_result.py /app/output/result.json /app/work/demo/input/case.json
```

It should return `valid: true` (synthetic example only).
