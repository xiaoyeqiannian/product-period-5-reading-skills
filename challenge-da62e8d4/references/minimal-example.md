# Minimal illustrative example (synthetic, not a real case)

> **Example only.** The values below are synthetic illustrations of the call shape and output structure. Never reuse these numbers in a real `result.json`.

## Call

```bash
python3 scripts/inventory.py --input /input --output /app/work/input_inventory.json
python3 scripts/compare_values.py --paper 0.125 --computed 0.126 --unit dimensionless --tolerance 0.01 --mode relative --denominator paper
python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json
```

## Illustrative output of `compare_values.py`

```json
{
  "normalization_id": "norm-example-1",
  "raw_paper_value": 0.125,
  "raw_computed_value": 0.126,
  "normalized_paper_value": 0.125,
  "normalized_computed_value": 0.126,
  "formula": "|computed - paper| / |paper|",
  "tolerance": 0.01,
  "error": 0.008,
  "within_tolerance": true,
  "unit_status": "identical"
}
```

A corresponding synthetic row in `result.json` would contain:
`{"case_id": "<observed-case-id>", "claim_id": "<claim-id>", "paper_reported": 0.125, "computed": 0.126, "status": "reproduced", "source": "<file>:<line>", "exit_code": 0, "artifact": "<relative-path-in-output>", "error": 0.008, "tolerance": 0.01, "method": "<method-name>", "explanation": "<observed comparison>"}`.
