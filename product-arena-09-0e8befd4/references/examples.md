# Synthetic examples — not official cases or scientific findings

Every name, measurement and sentence below was invented solely to explain claim decisions. Never reuse these as evidence for an actual case. The rows show possible transformations; each runtime extraction must reread its own source and obtain real locators.

| # | Synthetic input | Faithful atomic assertion or review decision |
|---|---|---|
| 1 | In mice, treatment X lowered marker A and increased marker B at day 7. | X lowered A in mice at day 7. Split from B. |
| 2 | Same sentence as #1. | X increased B in mice at day 7. Retain the shared conditions and quote. |
| 3 | X and Y together increased yield; X alone did not. | The joint X+Y intervention increased yield. Do not assign the effect independently to X. |
| 4 | Same sentence as #3. | X alone did not show the reported increase. Preserve the comparison and original uncertainty. |
| 5 | Exposure A correlated with score B among 40 volunteers. | A was associated with B among 40 volunteers. `associated_with`, not `causes`. |
| 6 | Same input; requested claim: A causes B. | Requested causal claim is insufficiently supported; keep it in the review ledger with that reason. |
| 7 | We hypothesize that A increases B. | Authors hypothesize A may increase B. `hypothesized`, uncertain polarity. |
| 8 | We simulated a 12% reduction in energy at 300 K. | The model predicts a 12% reduction under the simulated 300 K condition; not an experimental observation. |
| 9 | Difference was not significant (p=0.18). | No statistically significant difference was detected; not proof of equivalence or zero effect. |
| 10 | Mean concentration was 4.2 mg/L (95% CI 3.8–4.6). | The reported mean concentration was 4.2 mg/L with the stated interval; retain units and interval. |
| 11 | The treatment group improved by 5 points relative to control. | Treatment improvement relative to control was 5 points. Keep one comparison, not two invented absolute scores. |
| 12 | A was higher at day 2 but lower at day 9. | A was higher at day 2. Separate time conditions. |
| 13 | Same sentence as #12. | A was lower at day 9. These are not necessarily contradictory. |
| 14 | The caption names groups G1/G2; Table 2 lists 8/6 mg under a mass header. | G1 mass is 8 mg. Bind header, row and group-definition evidence; do not quote only “8”. |
| 15 | Same table as #14. | G2 mass is 6 mg. Never infer statistical significance from 8 versus 6 alone. |
| 16 | “A increases B” appears twice, once in background and once in results. | Disambiguate by source/page/context; report the requested occurrence. Locator returns both; `--select 2 --reason 'Results section'` records the chosen match and rejected candidate. |
| 17 | Introduction cites Smith: A raises B; own experiment found no increase. | The cited claim is secondary and the own result has separate provenance; do not attribute both to one experiment. |
| 18 | Abstract states +5%; correction states −5% for the same sample. | Record the conflict and version/correction linkage; do not silently select one value. |
| 19 | Full supplied excerpt reports A and B, but contains no sample count. | Sample size is null/unreported within the inspected excerpt. Do not claim absence from an inaccessible full paper. |
| 20 | “It inhibits R” follows two possible chemical antecedents. | Subject is ambiguous; confidence undetermined until context resolves it. Never choose the nearest name automatically; record the ambiguity in `uncertainty` or `review_notes`. |

## Executable minimal demonstration

From the skill directory:

```sh
python3 scripts/demo.py --out-dir /app/work/nanopub-demo
python3 scripts/nanopub.py check /app/work/nanopub-demo/claims.json --verify-files
```

This writes a clearly labeled synthetic source and extracts two demonstrative records through the real index/locator/check/export functions. Output includes `index.json`, `claims.json`, `validation.json`, `claims.jsonl`, `record-summary.json`, and `nanopublications.trig`. All generated results stay in the chosen work directory, outside the submitted skill. The example has no real authors or DOI and explicitly retains those missing fields. The repository also ships `scripts/selfcheck.py`, which runs a synthetic positive record plus deterministic negative checks (wrong line numbers including a cross-line quote, role/status mismatch, invalid medium, wrong prefix, changed source file, export scope and content/publication identifier stability).

Expected interface shape (abbreviated, not an output file):

```json
{
  "case_id": "SYNTHETIC-INTERFACE-DEMO",
  "status": "success",
  "claims": [
    {"claim_id": "demo-c1", "predicate": "associated_with", "epistemic_status": "observed"},
    {"claim_id": "demo-c2", "predicate": "increases", "epistemic_status": "hypothesized"}
  ]
}
```

The demo's success means its narrow illustrative extraction and structural checks completed. It does not establish an official case result or baseline improvement. Semantic extraction in actual cases is performed by the invoking agent using this skill, not by the deterministic example generator.
