# Unified field dictionary and comparison worksheet

Use this dictionary to normalize the wording of different papers without
erasing their original terms. Add every field requested by the runtime
workorder/output_contract; the rows below are the minimum common-field set.

## Evidence-cell contract

For **each cell** keep: value, original unit/label, original term, converted
value (if any), conversion formula and basis, `source_document_id`,
`paragraph_id`, a short exact quote, and optional table/figure/page locator.
Preserve reported precision, sign and uncertainty (CI/SD/SE/range). Record an
absent value as `null` with one of these reasons: `not_reported`,
`unreadable`, `ambiguous`, `inapplicable`. Never turn missing data into zero.
Record the cited definition separately when it appears elsewhere.

## Minimum common-field matrix

| Field group | Field | Extraction / normalization rule |
|---|---|---|
| Object | study object, population, material, system | Use original term plus normalized category; keep inclusion/exclusion and qualifiers in the quote |
| Data | dataset, source, registry/DOI, cohort, time window | Preserve version, site, recruitment period and train/validation/test split; check nested cohorts |
| Method | design, randomization, intervention/exposure, comparator, dose, duration | Keep arm labels, baseline, co-interventions, protocol and model/version |
| Conditions | setting, temperature/pH/solvent, dose, time horizon, budget, pollutant | State units and conditions for every numeric value; note conditions that are irrelevant to the question |
| Metric | name, definition, averaging, label universe, positive class, threshold, direction, unit | Normalize only verified aliases (see F1 rules below); preserve original wording and citation |
| Result | estimate, uncertainty, denominator, p/effect, direction | Preserve raw and converted values; do not infer significance or causality from a point estimate |
| Conclusion | authors' claim, direction and strength | Quote or cite authors' wording; keep separate from your synthesis |
| Limitation | authors' limitation, bias risk, precision/directness | Include reported and review-identified limits; mark review-identified as such |

## Identity, counts and overlap

- Map each report to a study using registry/trial ID, DOI, recruitment window,
  sites and cohort description; cite the linkage. Unknown or missing study
  identity is **not** evidence that two reports are the same study.
- Keep every report row even when it repeats a study; report both the number
  of documents and the number of independent studies. Preserve conflicting
  denominators and repeated arms; separate enrollment from analysis ledgers.
- For counts, pass `scripts/count.py` rows `[document, study, {arm: count}]`.
  Set `disjoint: true` only when distinct study-arm keys represent mutually
  exclusive people. Add `overlaps` entries
  `{"studies": ["S1", "S2"], "count": n}` (and higher-order subsets when
  needed) for known shared participants; without complete overlap evidence
  `people` remains `null`. Do not double-count repeated visits, folds, arms or
  reused benchmark samples.

## Comparability gates (all six before quantitative synthesis)

| Gate | Comparable only if | Known mismatch example |
|---|---|---|
| task | same question/estimand and endpoint definition | different outcome construct or task |
| metric | same metric definition, averaging, label universe, threshold and direction | micro-F1 vs macro-F1; different positive class |
| units | same unit/scale or verified exact conversion with formula | g/L vs mg/L without conversion; opposite scale without exact inverse evidence |
| material | same material/population/dataset and relevant preparation | unlike dyes, cell lines, cohorts or benchmark versions |
| pollutant | same pollutant/target or verified equivalence | different pollutant/species or target definition |
| budget | same dose/time/cost window or justified comparable range | different dose, time horizon or budget |

Additional conditions requested by the workorder (population, split, protocol,
comparator, temperature, pH, etc.) get the same three-way decision:
`comparable` only with positive evidence, `not_comparable` for a known
mismatch, `undetermined` for missing essentials. Explain irrelevant conditions
separately within the allowed schema rather than dropping them.

## Metric-specific rules

- **F1**: accepted verified aliases include `F1`, `F-1`, `f1`, `f1-score`,
  `F1-score`, `f1 measure`, `F₁`; normalize these to metric `F1`. Always keep
  the averaging method (`micro`, `macro`, `weighted`, `binary`, `samples`) for
  both sides. If either side is unknown, ranking is `undetermined`; if known
  averages differ, it is `not_comparable` even when other conditions are
  missing. F1 values must be proportions in `[0,1]`. A full confusion matrix
  can be used to derive a common definition if shown with formula and source.
- **Other metrics**: supply `higher_is_better` for both sides. If directions
  differ, require `exact_inverse: true` plus the verified `[min,max]` range;
  comparison converts B into A's orientation with decimal arithmetic. Missing
  endpoints or values outside the declared range => `undetermined`. A change
  of instrument or scale without exact inverse evidence => `not_comparable`
  or `undetermined`, never a silent ranking. Verify high-score meaning before
  comparing, and keep raw values plus conversion formula.
- **Statistical reading**: equal values are not automatically evidence of no
  difference; different significance is not automatically a conflict. Compare
  effect sizes, confidence intervals, precision, bias and directness, and never
  decide agreement by counting significant results.

## Claim audit input

`scripts/audit.py` expects one JSON object per claim:

```json
{
  "claim": {
    "text": "bounded finding",
    "group_reason": "shared question, comparator, endpoint, time, units and exclusions",
    "evidence": [
      {"ref": "doc/paragraph", "role": "support", "quote": "exact original substring"}
    ],
    "disputed": [["docA/p1", "docB/p3"]]
  },
  "register": {
    "doc/paragraph": {"study": "S1", "endpoint": "response at week 4",
                      "value": 0.42, "role": "support"}
  },
  "documents": {"doc": {"paragraph": "original paragraph text"}},
  "inventory": ["doc", "docB"]
}
```

Roles are `support`, `counter`, `missing` or `uncertain`; quotes must be
exact substrings including sign and population qualifiers. If one paragraph
contains two independent studies, make `register["doc/p1"]` a list of records
and identify each evidence item by `study` or `record_index`; discrepancy keys
then use the emitted `doc/p1#study` form. Include `inventory` listing every
original document ID so omitting a whole document cannot pass silently.
`audit.py` checks structure and arithmetic only; manual semantic verification
of study identity, quote meaning and population fit remains required.
