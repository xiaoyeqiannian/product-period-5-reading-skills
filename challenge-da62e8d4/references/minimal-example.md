# Minimal illustrative example (synthetic, not a real case)

> **Example only.** The values below are synthetic illustrations of the call shape and output structure. Never reuse these numbers in a real `result.json`.

## Call

```bash
python3 scripts/inventory.py --input /input --output /app/work/input_inventory.json
python3 scripts/env_snapshot.py --output /app/output/env_snapshot.json --seed 0
python3 scripts/compare_values.py --paper 0.125 --computed 0.126 --unit dimensionless --tolerance 0.01 --mode relative --denominator paper
python3 scripts/run_capture.py --run-id demo --cwd /app/work --log-dir /app/output/logs --artifact /app/output/demo.json -- /bin/sh -c 'printf "{\"value\": 0.126}\n" > /app/output/demo.json'
python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json
```

## Illustrative output of `compare_values.py` (selected fields)

```json
{
  "normalization_id": "norm-example-1",
  "raw_paper_value": 0.125,
  "raw_computed_value": 0.126,
  "raw_paper_text": "0.125",
  "raw_computed_text": "0.126",
  "formula": "|computed - paper| / |paper|",
  "tolerance": 0.01,
  "denominator": "paper",
  "reference_role": "paper_is_reference_computed_is_candidate",
  "error": 0.008,
  "rounded_error": null,
  "within_tolerance": true,
  "unit_status": "identical",
  "zero_reference": null
}
```

## Illustrative reference-direction contrast (synthetic)

- `--paper 100 --computed 111 --mode relative --tolerance 0.1` -> `error` 0.11, `within_tolerance` false.
- `--paper 111 --computed 100 --mode relative --tolerance 0.1` -> `error` 0.0991 (approximately), `within_tolerance` true; roles are not interchangeable.
- `--paper 0 --computed 0 --mode relative --tolerance 0.1` -> `error` 0, `within_tolerance` true.
- `--paper 0 --computed 5 --mode relative --tolerance 0.1` -> `error` null, `zero_reference` `undefined_nonzero_difference`, `within_tolerance` false.

A corresponding synthetic row in `result.json` would contain:
`{"case_id": "<observed-case-id>", "claim_id": "<claim-id>", "paper_reported": 0.125, "computed": 0.126, "status": "reproduced", "source": "<file>:<line>", "exit_code": 0, "artifact": "<relative-path-in-output>", "error": 0.008, "tolerance": 0.01, "method": "<method-name>", "explanation": "<observed comparison>"}`. A single-case contract uses a scalar `case_id`; an ordered-batch contract uses the ordered list and six-field `aggregate`.
