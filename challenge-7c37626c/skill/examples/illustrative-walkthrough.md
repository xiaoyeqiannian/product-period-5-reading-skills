# Illustrative walkthrough (synthetic, not a formal result)

This example shows the interface only. It is not an organizer case and not a
formal result.

## Input (illustrative)

`/input/case.json`

```json
{
  "case_id": "demo-01",
  "artifacts": ["artifacts/source-formulas.xml"],
  "documents": ["documents/excerpt.md"],
  "output_contract": {"required": ["case_id", "status", "formulas", "symbols", "verification"]}
}
```

`artifacts/source-formulas.xml` contains MathML for `p = rho v^2 / 2`; the text
defines `rho` in kg/m^3 and `v` in m/s and gives `rho = 1.225`, `v = 10`.

## Invocation

1. Load the skill; read `/input/case.json`, the XML artifact, and the document.
2. Transcribe MathML to LaTeX: `p = \frac{\rho v^{2}}{2}`.
3. Build the ledger for `p`, `rho`, `v` with locators and provenance.
4. Run the checker:

```bash
python3 scripts/formula_check.py --input check.json --out checker-output.json
```

`check.json`:

```json
{
  "expression": "rho * v**2 / 2",
  "substitutions": {
    "rho": {"value": 1.225, "unit": "kg/m^3"},
    "v": {"value": 10, "unit": "m/s"}
  },
  "expected_unit": "Pa",
  "intermediates": ["v**2", "rho*v**2"]
}
```

## Illustrative output excerpt

```json
{
  "case_id": "demo-01",
  "status": "partial",
  "formulas": [{"formula_id": "eq-1", "latex": "p = \\frac{\\rho v^{2}}{2}",
                "source_locator": "artifacts/source-formulas.xml#eq-1",
                "formula_status": "present"}],
  "symbols": [
    {"symbol": "p", "role": "variable", "definition": "dynamic pressure",
     "unit": "Pa", "provenance": "original_definition",
     "first_definition": {"locator": "documents/excerpt.md"}},
    {"symbol": "rho", "role": "parameter", "definition": "density",
     "unit": "kg/m^3", "provenance": "original_definition",
     "first_definition": {"locator": "documents/excerpt.md"}},
    {"symbol": "v", "role": "variable", "definition": "speed",
     "unit": "m/s", "provenance": "original_definition",
     "first_definition": {"locator": "documents/excerpt.md"}}
  ],
  "verification": [{"formula_id": "eq-1", "verification_status": "consistent",
                    "result": {"value": 61.25, "unit": "Pa"}}]
}
```

The checker's real output for this request reports `numeric_value` 61.25 and a
consistent `kg/(m*s^2)` dimension. `status` is `partial` because no derivation
was supplied, which the run must report rather than invent.

## XML cross-check (when both artifacts are supplied)

```bash
python3 scripts/xml_check.py convert  artifacts/source-formulas.xml --out source-latex.json
python3 scripts/xml_check.py convert  artifacts/publisher-source.xml --out publisher-latex.json
python3 scripts/xml_check.py crosscheck --publisher artifacts/publisher-source.xml \
                                        --formulas artifacts/source-formulas.xml --out crosscheck.json
```

The cross-check returns `matched`, `mismatched`, `missing_in_publisher` and
`publisher_only_ids` keyed by `source_id`; every mismatch and missing id goes
into `uncertainty` / `formula.notes`, and is never silently dropped.
