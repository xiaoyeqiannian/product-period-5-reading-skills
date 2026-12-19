# Usage, inputs, outputs, limits, and failure handling

## Purpose and applicability

`reproducible-paper-validation` guides an Agent through validating numerical methods from research papers with traceable evidence. Apply it when the task supplies a paper excerpt plus code/data/materials and asks for reproduction claims, comparisons with reported values, and an auditable `result.json`. It is written for read-only `/input` and writable `/app/output` (work files in `/app/work`); paths can be adapted to local directories.

## Dependencies

- Python 3.8+ standard library only (no third-party packages, no network).
- Any numerical runtime needed by the supplied methods (the Skill records the observed runtime and exit codes; it never installs or fabricates results).

## Call steps

1. Read `/input/case.json`, `task.md`, and every supplied file before making claims.
2. Run `python3 scripts/inventory.py --input /input --output /app/work/input_inventory.json` to obtain deterministic relative-path order, `size_bytes`, `sha256`, `media_type`, `readable`.
3. For each case, follow the workflow in `SKILL.md`: locate evidence (`file:line` or JSON pointer), snapshot environment, transcribe parameters with provenance, run the supplied method preserving stdout/stderr/exit code, recompute with an explicit tolerance formula, and classify each claim.
4. Use `python3 scripts/compare_values.py --paper <v> --computed <v> --unit <u> --tolerance <t> --mode <absolute|relative|percent> --denominator <paper|computed>` to emit a normalization record; copy the record fields into `evidence_resolution`.
5. Assemble `/app/output/result.json` with exactly the twelve top-level fields documented in `references/result-schema.md`; keep logs and raw artifacts under `/app/output`.
6. Self-check: `python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json`. It prints a JSON report, writes `artifact_registry.json` (SHA-256 for every output file), and exits non-zero on failures.

## Input and output

- Input: the task directory (`case.json` with `output_contract`, `case_ids`, `cases`; `task.md`; paper and materials).
- Output: `/app/output/result.json` plus preserved logs, generated tables/figures, and `artifact_registry.json`. Intermediate scripts and notes stay in the work directory (not required in the output).

## Key method

Inventory everything; bind each value to a locator and provenance class; separate paper-reported values from computed values; state one normalization formula and tolerance rule per comparison; keep missing, unreadable, inaccessible, empty-artifact, silent non-zero exit, `not_reproduced`, `not_evaluable`, and conflicts distinct; close every requested claim with a result row or a failure-ledger entry.

## Limits

- The scripts validate structure, hashes, locators, and arithmetic only; they do not judge scientific correctness or invent missing values.
- No network access; resources that require credentials or licenses are recorded as unavailable rather than bypassed.
- Single-run outputs are reported as observed; statistical generalization needs the paper's own protocol.

## Failure handling

If a command exits non-zero, produces no output, or an artifact is zero bytes, record the actual exit code, stderr, and `empty_artifact` marking; set the affected claim to `partial`, `not_evaluable`, or `failed`. If `check_result.py` reports an error, set the affected case to `failed`, add the check error to `failure_ledger`, and do not claim success. If a source is missing or unreadable, record the observed reason and the next human action.

## Self-check

Run `check_result.py` and confirm: 12 exact top-level fields; observed ordered `case_id`; every requested claim covered; every artifact inside output with recorded SHA-256; every locator resolves; aggregate counts match; `artifact_registry.json` exists. See `references/checklist.md`.
