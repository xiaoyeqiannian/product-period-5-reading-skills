---
name: formula-parse-math-verify
version: 1.1.0
description: Parse formulas from supplied scientific literature into structure-preserving LaTeX, build a symbol ledger with units/ranges/definitions that point back to the source, explain derivations with their assumptions, and verify computable formulas numerically. Use for scientific-formula reading when the case supplies paper text, formula XML/MathML, LaTeX, or a formula image under /input.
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

## Fixed opening — do this before reading any artifact

A run that leaves no structured result scores zero, so never do "read everything, then
write at the end": the result file must exist from the very start and get better at every
step.

1. **Read the contract.** From `/input/case.json` and `/input/task.md`, copy `case_id`
   exactly and collect every `output_contract` field. Use the contract's own names
   throughout; an unfamiliar field gets an honest structured value, never omission.
2. **Write the skeleton now.** Write `/app/output/result.json` with `case_id`, `status:
   "partial"`, and every contract field as an empty-but-valid shell (`[]`, `{}`,
   `"unknown"`). Keep this file parseable JSON at every point in the run.
3. **Fill one object at a time.** For each requested object (equation, symbol,
   derivation step, numeric claim) read its artifact, add the record, and rewrite
   `result.json`. Never batch to the end.

If step 1 fails, still write a parseable result with the recoverable `case_id`, `status:
"input_error"`, and the exact error in the reason/coverage field.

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
   expression, propagate units, and flag dimensional inconsistency and order-of-magnitude
   problems. Record the expression, the substitution table, the unit map, intermediate
   values, the result with unit, and the outcome (`consistent`, `inconsistent`,
   `not_computable`). A `common_knowledge` value may be substituted only when explicitly
   labelled and paired with its source; otherwise the result is `not_computable`.
6. **Write early, then improve.** The skeleton already exists; now deepen the weakest
   formula and re-validate after each object. Keep every claim attached to its
   locator so a reviewer can re-run the same steps.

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
      "latex": "structure-preserving LaTeX",
      "source_locator": "artifact + equation id / paragraph id / page",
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
      "expression": "computable expression",
      "substitutions": [{"symbol": "rho", "value": 1.225, "unit": "kg/m^3", "source": "supplied | common_knowledge (labelled)"}],
      "unit_check": {"expected": "unit or null", "computed": "unit or null", "consistent": true},
      "intermediates": [{"label": "v^2", "value": 100, "unit": "m^2/s^2"}],
      "result": {"value": 61.25, "unit": "Pa"},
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
  `inconsistent` result is reported as such, not hidden.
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
reported and inferred steps apart. It may "verify" a number while dropping units; the
unit propagation and dimensional check catch sign/unit/order errors. A run that dies
before writing anything loses everything; the fixed opening keeps a parseable result on
disk from the first step. Any claim of quality or efficiency gain must be established by
the platform's matched baseline run, not asserted here.

## Limits and reuse

This skill reads only supplied material and does not recover missing figures,
supplements, or derivations. OCR of low-quality images may need human confirmation.
Reuse the ledger and checker unchanged across scientific domains; never relax the
provenance or unit rules to make a case look complete.