---
name: reproducible-paper-validation
description: Build an evidence-grounded reproduction report from provided papers and artifacts, with explicit provenance, environment, parameters, comparisons, uncertainty, silent-execution handling, and failure closure.
---
# Reproducible paper validation

Read `/input/case.json`, `task.md`, and every supplied file before making claims. Work only from observed content. Inventory inputs in deterministic relative-path order with size, media type, SHA-256, and readability. Record the task boundary and the exact claim(s), metric(s), table(s), or figure(s) requested.

For each requested case, produce a traceable run: locate paper/supplement/code/data/license; extract relevant page, section, table, figure, JSON pointer, or exact file span; snapshot runtime, package versions, hardware, seed, and command; transcribe typed parameters with units and provenance (`paper_stated`, `code_derived`, or `assumed`); run the smallest feasible reproduction with supplied tools; preserve stdout/stderr and generated artifacts; compare using the paper's split, metric definition, aggregation, and stated tolerance; classify claims as `reproduced`, `partially_reproduced`, `not_reproduced`, or `not_evaluable`; and attribute discrepancies only to evidence-backed causes (data/version, environment, implementation, parameter ambiguity, randomness, or unavailable resources).

Return only `/app/output/result.json` as a JSON object with exactly the fields required by the supplied contract; the standard contract has these twelve top-level fields: `case_id`, `status`, `input_inventory`, `source_snapshots`, `results`, `evidence_resolution`, `uncertainties`, `conflicts`, `scores`, `aggregate`, `failure_ledger`, and `change_record`. Every substantive result must include evidence locators and separate `paper_reported` from `computed` values. Preserve raw values, formulas, tolerances, commands, and artifact paths. Use stable IDs and deterministic ordering. Do not invent page numbers, scores, benchmark cases, hidden inputs, or successful execution.

If a source is missing, unreadable, image-only, inaccessible, or execution fails, mark the affected result `partial`, `not_evaluable`, or `failed`; explain the observed reason and the next human action. Keep missing evidence distinct from a negative result. On conflicts, quote both observed sources with locators and leave the conflict unresolved unless the evidence resolves it. A rerunner must be able to reconstruct the run from the inventory, source snapshots, environment, parameters, commands, and failure ledger.

Minimal result shape (illustrative only; never fill with invented case data):
`{"case_id":"<observed>","status":"partial","input_inventory":[],"source_snapshots":[],"results":[],"evidence_resolution":[],"uncertainties":[],"conflicts":[],"scores":[],"aggregate":{},"failure_ledger":[],"change_record":[]}`

## Input-contract adaptation and case coverage

Always derive the expected output contract and case ids from the actual `/input/case.json`, `task.md`, and `/input` tree; never hardcode a fixed number of cases. A harness invocation may supply one fixed case (scalar `case_id`, or a single `case` object / one-element `cases` array), or an ordered batch of two, three, or more cases via `case_ids` or `cases[].case_id`; the same case id may legitimately appear more than once when the contract requests repeated coverage. Keep one independent result object per requested case and preserve each observed `case_id` in contract order; never fabricate, omit, deduplicate, or overwrite a case.

- Single-case input: emit the observed scalar `case_id`; keep `aggregate` consistent with that one case without inventing extra cases or fields.
- Ordered batch input: emit `case_id` as an ordered list matching the requested ids exactly (including duplicates). Add a deterministic batch summary under `aggregate` with `case_count`, `case_ids`, `completed_cases`, `partial_cases`, `failed_cases`, and `not_evaluable_cases`.
- Before finishing, verify every requested case has a terminal status and every requested claim has a result row or an explicit failure-ledger entry. If a case is missing or fails, keep its terminal status or failure entry; do not fill it with placeholders.

Write only valid JSON to `/app/output/result.json`, but also preserve non-empty text artifacts for every executed command (stdout and stderr when present), a machine-readable inventory, and any generated tables or figures. A zero-byte artifact is not evidence: record it as `empty_artifact` and explain whether the command produced no output. Before returning, run a local contract check that parses `result.json` with duplicate-key detection, verifies the required top-level fields from the contract, verifies that `case_id` values match the contract without fabrication, omission, or overwrite, and checks that every referenced artifact exists, is inside `/app/output`, and has a recorded SHA-256. If the contract check fails, set the affected case to `failed` and include the check error in `failure_ledger`; never claim successful reproduction solely because the JSON parsed.

## Silent execution and artifact judgment

Judge execution and reproduction separately; never infer success from an empty stderr, empty stdout, or exit code alone. For every executed command capture and record: exit code, stdout text/path/size/SHA-256, stderr text/path/size/SHA-256, expected artifact existence and non-emptiness, and a numeric check of the artifact value against the paper reference. Use `scripts/run_capture.py` to collect these fields. Distinguish at least these four real-process outcomes:

1. `silent_success` — exit 0, empty stdout/stderr, expected artifact exists and is non-empty, numeric check within tolerance; status may be `reproduced`.
2. `silent_failure` — non-zero exit with empty stdout/stderr (for example `sys.exit(2)`); record exit code and status `failed`, never treat quiet output as success.
3. `success_missing_artifact` — exit 0 but expected artifact is missing or zero-byte (`empty_artifact`); status is `failed` or `partial`, not `reproduced` and not `not_reproduced`.
4. `artifact_value_mismatch` — exit 0 and artifact exists but the observed numeric value fails the tolerance check; status `not_reproduced`, with the observed and reference values recorded.

Also record `nonzero_exit` (non-zero with output), `success_numeric_match`, and `launch_failed` (command cannot start) when they occur. Put exit-code facts in `failure_ledger`; a non-zero exit that the task explicitly defines as evidence (such as an expected error exit tested by a claim) must be marked `reproduced` only with an explanation that records the exit code and why it was expected.

## Relative-error reference direction

Bind `paper_reported` as the reference and `computed` as the candidate. For relative or percent error use `|computed - paper| / |paper|` (absolute paper reference as denominator) unless `task.md` explicitly defines another formula; record `denominator`, `reference_role`, and the formula, and warn when denominator is switched to `computed`. Example: paper=100, computed=111, relative tolerance 0.10 gives error 0.11 and `not_reproduced`; reversing the roles gives 0.0991 and changes the verdict, so role binding must be explicit. If the paper reference is zero: equal zero values give error 0 and `within_tolerance: true` for relative/percent modes; a non-zero difference with zero reference is undefined (`error: null`, `within_tolerance: false`, `zero_reference: undefined_nonzero_difference`) and the claim is `not_evaluable`. Compare the unrounded decimal error against tolerance using inclusive `<=`; treat rounding as display-only (`rounded_error`) and preserve raw value text before float conversion. Use `scripts/compare_values.py`.

## Negative-result integrity and claim closure
For every requested claim, maintain a claim ledger with stable `claim_id`, claim text, evidence locators, observed value, comparison rule, and terminal disposition. A negative or null observation is valid only when the search scope and attempted operation are recorded. Distinguish `not_observed`, `not_evaluable`, `failed`, and `not_reproduced`; never collapse them into a generic failure. Before finalizing, compute a closure check: every claim must have at least one locator or a failure-ledger entry, every locator must resolve to an inventoried file/span, and every discrepancy explanation must cite the observation that supports it. Emit unresolved claims explicitly under `uncertainties` or `conflicts`.

## Comparison normalization and unit integrity
Before comparing any computed value with a paper value, preserve the raw value and its original unit, then state one explicit normalization formula and conversion factor. Record whether the comparison is exact, absolute-error, relative-error, or interval-based, including denominator and rounding policy. Never compare percentages with fractions, log values with linear values, or averages with single-run values without an observed source defining the equivalence. For tables and figures, align row/column labels and split names before calculation; an unmatched label is `not_evaluable`, not a zero. Emit `normalization_id`, `raw_paper_value`, `raw_computed_value`, `normalized_paper_value`, `normalized_computed_value`, `formula`, `tolerance`, `unit_status`, `reference_role`, `error`, `rounded_error`, and `within_tolerance` in the evidence for each comparison. If units, aggregation, or label mapping are ambiguous, preserve both values and classify the claim as `not_evaluable` or `partial` with the exact missing evidence.

## Runtime provenance ledger (added)
For every reported field, emit a provenance record with `claim_id`, `value`, `status` (`reported|computed|inferred|missing`), `source_locator`, `transformation`, `input_hash`, and `uncertainty`. Do not aggregate fields whose status is `missing` or `inferred` unless the report explicitly labels the aggregation as provisional. Recompute the ledger from the saved raw extraction and compare its canonical hash before finalizing; any mismatch downgrades the affected claim to `unverified` and records a next action.

## Bundled resources, usage, and limits

Portable text resources ship with this Skill; all paths are relative to the Skill root:

- `scripts/inventory.py` — deterministic input inventory (`--input <dir> [--output <file>]`): relative path, size_bytes, media type, SHA-256, readability.
- `scripts/compare_values.py` — explicit unit normalization, reference-direction binding, and tolerance comparison (`--paper`, `--computed`, `--unit`, `--tolerance`, `--mode absolute|relative|percent`, `--denominator paper|computed`, `--rounding`): prints a normalization record including raw text values, `reference_role`, `error`, `rounded_error`, `within_tolerance`, `zero_reference`, and `unit_status`.
- `scripts/run_capture.py` — real-process evidence recorder (`--run-id`, `--case-id`, `--log-dir`, `--artifact`, optional `--numeric-file/--numeric-key/--expected/--tolerance`, then `-- <command>`): captures exit code, stdout/stderr emptiness and hashes, artifact existence/size/SHA-256, numeric check, and classifies silent failure/silent success/missing artifact/value mismatch.
- `scripts/check_result.py` — local contract check (`--result /app/output/result.json --output /app/output [--input /input] [--contract /input/case.json]`): adapts to single-case or ordered-batch contracts, detects duplicate JSON keys, validates top-level fields, observed `case_id` order and coverage (no fabrication, omission, or overwrite), per-row required fields and source locators, artifact existence inside the output directory, zero-byte `empty_artifact` marking, aggregate fields, and writes `artifact_registry.json` with SHA-256 digests for every output file.
- `references/usage.md` — call steps, dependencies (Python 3 standard library only), input/output, key method, limits, failure handling, and self-check.
- `references/result-schema.md` — field definitions for `result.json`, claim ledger rows, normalization records, and provenance entries.
- `references/checklist.md` — self-check list to run before returning.
- `references/result-template.json` — structural template only; never fill with invented case data.
- `references/minimal-example.md` — synthetic illustrative call and output, clearly marked as an example.

Usage: treat `/input` as read-only, keep intermediate files in the work directory, and write final artifacts under `/app/output`. Before returning, run `python3 /skills/weekly-skill/scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json` (or the equivalent relative path). If the contract check fails, set the affected case to `failed`, append the check error to `failure_ledger`, and never claim successful reproduction solely because the JSON parsed.

Scope and limits: the scripts check structure, hashes, and arithmetic only; they never invent missing values or decide scientific truth. No network access is required. Version 1.1; maintain the result contract when extending the scripts.
