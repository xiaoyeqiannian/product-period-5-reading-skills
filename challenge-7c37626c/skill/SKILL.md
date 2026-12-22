---
name: formula-parse-math-verify
version: 2.0.0
description: Parse formulas from supplied scientific literature into structure-preserving LaTeX, cross-check derived formula subsets against publisher XML by source id, build a symbol ledger with units/ranges/definitions that point back to the source, explain derivations with their assumptions, and verify computable formulas numerically with a domain and unit guard. Use for scientific-formula reading when the case supplies paper text, formula XML/MathML, LaTeX, or a formula image under /input.
---

# Formula Parse, Explain, and Verify

For researchers, reviewers, and students who must turn paper formulas into auditable,
re-runnable results. This skill is self-contained: it needs no network and no private
files. It works only from the material actually supplied in the run.

## Invocation and inputs

1. Read `/input/case.json` and `/input/task.md` (if present) first, and obey the
   `output_contract` recorded there. Read every artifact the case lists under
   `/input/artifacts/` (for example `publisher-source.xml`, `source-formulas.xml`) and
   every document under `/input/documents/`. Read actual files; never assume content
   from a label or a prior subject tag.
2. Work under `/app/work`. Write the final UTF-8 JSON to `/app/output/result.json`.
3. Use only supplied material plus arithmetic you can recompute. Do not search the
   web, do not invent citations, and do not import outside constants.
4. Copy `case_id` and every identifier exactly as given. Echo any additional
   `output_contract` fields; when a required field has no honest value, emit the
   documented empty/uncertain value instead of a guess.

## Pin the scope of the run

Inventory what is actually present before doing any work. For each requested object
(equation, symbol, derivation, numeric claim) classify it as `present`, `absent`, or
`unreadable`, and name the artifact and locator you checked. If the case asks for a
derivation or a recomputation but the supply contains no formula representation or no
re-computable data, keep that branch open and report `partial` or
`insufficient_evidence`. Never reverse-engineer a hidden formula, never fill an
unknown with 0, and never present a re-derived guess as a reported result.

## Procedure

1. **Transcribe structure faithfully.** For every formula, produce LaTeX that preserves:
   subscripts and superscripts (including stacked/nested), bracket hierarchy, fractions,
   roots, sums/products with limits, integrals with bounds, matrices/vectors, piecewise
   definitions, and equation numbers. Keep Greek letters, primes, dots, hats, bars, and
   operators distinct; never merge, reorder, or drop a term. Convert MathML by structure
   (`mfrac`→`\frac`, `msup`/`msub`→`^`/`_`, `mtable`→matrix), not by flattening to text.
   For images, render/zoom the region, then reconstruct and re-render the LaTeX to compare
   shape against the source; record the tool used.
2. **Self-check the transcription.** Re-read the source against the LaTeX and confirm:
   balanced delimiters, every symbol in the source appears once, term count matches, and
   no unit was absorbed into a number. If a glyph or subscript is ambiguous, record the
   competing readings and mark the symbol `ambiguous`; do not pick one silently.
3. **Build the symbol ledger.** For every symbol in the declared formulas record:
   `symbol`, `latex`, `role` (variable/parameter/operator/index/constant), `definition`,
   `unit`, `domain_or_range`, `first_definition` (equation id, paragraph id, page or
   section, with a short verbatim quote), and `provenance` = `original_definition`
   (the paper states it), `contextual_inference` (unambiguous from notation/conditions),
   or `common_knowledge` (standard, explicitly labelled as such). Distinguish clearly:
   a symbol whose definition is not supplied is `unknown`, with the searched scope
   recorded — never "obvious" by default.
4. **Explain the derivation only from supplied steps.** When the source gives a
   derivation, break the requested chain into checkable steps. Each step records
   `from`, `to`, `operation`, `assumptions`, `approximations`, `boundary_conditions`,
   `basis` (`reported_step` or `inferred_step`), and `dependencies` (cross-formula
   references). State why the step is valid and under what limit. If the source supplies
   no derivation for a requested transition, mark it `insufficient_evidence`; an inferred
   step must be labelled and must not be presented as the authors' derivation.
5. **Verify numerically when the formula is computable.** Substitute only values that
   have a supplied value and unit. Use `scripts/formula_check.py` to evaluate the
   expression, guard its domain, propagate units, and flag dimensional inconsistency and
   order-of-magnitude problems. Record the expression, the substitution table, the unit
   map, intermediate values, the result with unit, and the outcome (`consistent`,
   `inconsistent`, `not_computable`). A `common_knowledge` value may be substituted only
   when explicitly labelled and paired with its source; otherwise the result is
   `not_computable`.
6. **Write early, then improve.** Save a schema-valid `result.json` after the first pass,
   then deepen the weakest formula and re-validate. Keep every claim attached to its
   locator so a reviewer can re-run the same steps.

## XML / MathML branch (cases with `publisher-source.xml` or `source-formulas.xml`)

Two of the fixed cases supply two XML artifacts: `publisher-source.xml` is an original
copy of the publisher XML, `source-formulas.xml` is a derived subset of its formula
nodes that keeps MathML fractions, sub/superscripts and source ids. Treat them as a
pair, not as independent inputs:

1. **Convert both, keep ids and paths.** Run, when python3 exists:
   `python3 scripts/xml_check.py convert /input/artifacts/publisher-source.xml --out /app/work/publisher-latex.json`
   `python3 scripts/xml_check.py convert /input/artifacts/source-formulas.xml --out /app/work/source-latex.json`
   Each record carries `formula_id`/`source_id`, `latex`, `xml_path`, `display_number`.
   If the script fails (missing python3, malformed XML), transcribe the MathML by hand
   and record that failure in `coverage.reason`; never silently flatten.
2. **Cross-check by source id.** Run:
   `python3 scripts/xml_check.py crosscheck --publisher /input/artifacts/publisher-source.xml --formulas /input/artifacts/source-formulas.xml --out /app/work/crosscheck.json`
   Match by `source_id` / `xml:id`, never by display number alone (duplicate numbers and
   repeated ids occur). Report `matched`, `mismatched`, `missing_in_publisher`, and
   `publisher_only_ids`; carry every `mismatched` pair and `missing_in_publisher` id into
   `uncertainty` / `formula.notes`, never drop a mismatch silently.
3. **The derived list is a subset, not a linearized answer.** Group rows by the owning
   `source_id`; one multi-row container (`<mtable>`) is one formula, not one formula per
   `<mtr>`. Do not infer unlisted formulas or the surrounding derivation from the subset.
4. **`semantics` and invisible content.** Inside `<semantics>` the first child is the
   primary expression; `annotation` / `annotation-xml` are secondary. When their token
   sets differ (e.g. MathML `x^2` vs TeX annotation `2x`), record the conflict, both
   strings, and a concrete counterexample (at `x=3`, `x^2=9` while `2x=6`) in
   `uncertainty`; never silently pick one. `<mphantom>` is invisible and is excluded from
   the visible LaTeX but recorded as `phantom_present`; invisible operators U+2061–U+2064
   are preserved, not rewritten.
5. **No formula node.** If the XML has no formula representation, record
   `formula_status: "absent"` with the inventory locator and report the branch honestly as
   below; do not reconstruct formulas from outside knowledge.

## Required result schema

Use this structure; additional `output_contract` fields are allowed, but do not rename
or omit these fields. `status` is one of `complete | partial | insufficient_evidence |
input_error`. `formula_status` and `verification_status` are one of
`present | absent | unreadable | ambiguous` and
`consistent | inconsistent | not_computable | insufficient_evidence`.

```json
{
  "case_id": "exact input value",
  "status": "complete | partial | insufficient_evidence | input_error",
  "formulas": [
    {
      "formula_id": "exact input id or assigned stable id",
      "source_id": "id from the XML when present",
      "latex": "structure-preserving LaTeX",
      "source_locator": "artifact + equation id / paragraph id / page",
      "xml_path": "XML path when the artifact carries one",
      "display_number": "label when present",
      "formula_status": "present | absent | unreadable | ambiguous",
      "notes": "ambiguities, competing readings, rendering check"
    }
  ],
  "symbols": [
    {
      "symbol": "x",
      "latex": "x",
      "role": "variable | parameter | operator | index | constant",
      "definition": "definition or 'unknown'",
      "unit": "unit or 'unknown'",
      "domain_or_range": "range or 'unknown'",
      "first_definition": {"locator": "equation/paragraph/page id", "quote": "short verbatim source quote"},
      "provenance": "original_definition | contextual_inference | common_knowledge | unknown"
    }
  ],
  "derivation": [
    {
      "step_id": "D1",
      "from_latex": "expression",
      "to_latex": "expression",
      "operation": "what was done",
      "assumptions": [],
      "approximations": [],
      "boundary_conditions": [],
      "basis": "reported_step | inferred_step",
      "dependencies": ["formula_id or step_id"],
      "source_locator": "locator or 'not supplied'"
    }
  ],
  "verification": [
    {
      "formula_id": "id",
      "verification_status": "consistent | inconsistent | not_computable | insufficient_evidence",
      "expression": "computable expression (no '=' sign)",
      "substitutions": [{"symbol": "rho", "value": 1.225, "unit": "kg/m^3", "source": "supplied | common_knowledge (labelled)"}],
      "unit_check": {"expected": "unit or null", "computed": "unit or null", "consistent": true},
      "intermediates": [{"label": "v^2", "value": 100, "unit": "m^2/s^2"}],
      "result": {"value": 61.25, "unit": "Pa"},
      "domain_issues": [],
      "checker_output": "path to the checker JSON, or null"
    }
  ],
  "coverage": {
    "artifacts_read": ["exact artifact paths"],
    "present": [], "absent": [], "unreadable": [],
    "reason": "why anything is missing or unreadable; empty string when complete"
  },
  "uncertainty": ["each open ambiguity, with the locator searched"],
  "change_records": [{"at": "ISO-8601", "change": "what was revised and why"}]
}
```

## Mandatory validation before finishing

- `case_id` and every identifier match the input exactly; `result.json` parses and exists.
- Every declared formula has a `latex` string and a `source_locator`; every symbol used
  in a declared formula appears once in `symbols`.
- Every `symbols[].first_definition.quote`, when present, is an exact contiguous
  substring of the supplied text (whitespace-normalized); a definition that is not in the
  supplied material is not written as fact.
- Every derivation step has `basis` and at least one of `assumptions`/`approximations`/
  `boundary_conditions` recorded (empty is allowed only when the step needs none, which
  must be stated).
- Every numeric verification has a substitution table with units and a unit check; an
  `inconsistent` result is reported as such, not hidden. A `not_computable` result keeps
  its `missing_values`, never a fabricated `0`.
- Sum every coverage class to the inventory: each requested object is present, absent,
  unreadable, or ambiguous exactly once.
- If validation fails, repair the result or downgrade its status; never hide a failure.

## Error handling

- **Artifact unreadable / image blurry / formula truncated:** record the exact locator
  and failure, mark the formula `unreadable`, and continue with the parts that are
  readable; use `partial`.
- **Symbol ambiguity:** list the competing readings under `uncertainty`, mark the symbol
  `ambiguous`, and do not build a numeric verification on it.
- **Missing unit or missing value:** `unit: "unknown"` / omit the substitution; the
  verification is `not_computable`, never a silent 0.
- **Domain failure (division by zero, log/sqrt of a non-positive number, complex or**
  **overflow result):** `formula_check.py` returns status `error` with `domain_issues`;
  carry that into `verification.verification_status` as `insufficient_evidence` or
  `inconsistent` with the exact issue, never as a pass.
- **Input cannot be parsed at all:** still write a valid `result.json` with `status:
  input_error`, every detectable `case_id`, and the exact error in `coverage.reason`.
- **Case asks for a derivation/recomputation the supply cannot support:** return
  `insufficient_evidence` for that object, name the missing representation, and do not
  reconstruct it from outside knowledge.

## Minimal illustrative example (synthetic, not a formal result)

Input `case_id="demo"`: text `The pressure follows p = rho v^2 / 2 with rho the density
[kg/m^3] and v the speed [m/s].`; a supplied substitution block `rho=1.225 kg/m^3,
v=10 m/s`. Invocation: load this skill, read the case, follow the procedure, run
`python3 scripts/formula_check.py --input check.json`, then write `/app/output/result.json`.

Illustrative output excerpt: `formulas[0].latex = "p = \\frac{\\rho v^{2}}{2}"`,
`symbols = [{symbol:"rho",unit:"kg/m^3",provenance:"original_definition",...},
{symbol:"v",unit:"m/s",provenance:"original_definition",...}]`,
`verification[0] = {verification_status:"consistent", result:{value:61.25,unit:"Pa"}}`.
This excerpt is illustrative only; it is not a formal case result.

## Baseline gaps this addresses

A general agent often flattens a formula to a single line, losing bracket or sub/superscript
structure; the structure-preserving transcription plus the term-count/delimiter check
targets that. It tends to define symbols from general knowledge without a locator; the
ledger's provenance field and quote check separate source definitions from inference.
It may present an unsourced derivation as the paper's; the per-step `basis` field keeps
reported and inferred steps apart. It may "verify" a number while dropping units or while
dividing by zero / taking log of a non-positive number; the unit propagation plus the
domain guard catch sign/unit/order errors and undefined points instead of passing them.
It may treat a derived formula subset as the full paper or mismatch the subset against the
publisher by display number; the source-id cross-check catches wrong, missing and
duplicate ids. Any claim of quality or efficiency gain must be established by the
platform's matched baseline run, not asserted here.

## Limits and reuse

This skill reads only supplied material and does not recover missing figures,
supplements, or derivations. OCR of low-quality images may need human confirmation.
Reuse the ledger and checker unchanged across scientific domains; never relax the
provenance, unit or domain rules to make a case look complete. Helper scripts require
python3 and (for formula_check.py) sympy; when they are unavailable, fall back to hand
transcription and report `insufficient_evidence` with the import error rather than
inventing a number.