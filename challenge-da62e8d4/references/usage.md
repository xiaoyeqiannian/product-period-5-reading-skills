# Usage, inputs, outputs, limits, and failure handling

## Purpose and applicability

`reproducible-paper-validation` guides an Agent through validating numerical methods from research papers with traceable evidence. Apply it when the task supplies a paper excerpt plus code/data/materials and asks for reproduction claims, comparisons with reported values, and an auditable `result.json`. It is written for read-only `/input` and writable `/app/output` (work files in `/app/work`); paths can be adapted to local directories.

## Dependencies

- Python 3.8+ standard library only (no third-party packages, no network).
- Any numerical runtime needed by the supplied methods (the Skill records the observed runtime and exit codes; it never installs or fabricates results).

## Call steps

1. Read `/input/case.json`, `task.md`, and every supplied file before making claims. Derive expected fields and case ids from the actual contract: a scalar `case_id` or one `case` object means one fixed case; a `case_ids` list or `cases[].case_id` array means an ordered batch (two, three, or more cases, possibly with repeated ids). Never assume a fixed count.
2. Run `python3 scripts/inventory.py --input /input --output /app/work/input_inventory.json` to obtain deterministic relative-path order, `size_bytes`, `sha256`, `media_type`, `readable`.
3. For each case, follow the workflow in `SKILL.md`: locate evidence (`file:line` or JSON pointer), snapshot the environment with `python3 scripts/env_snapshot.py --output /app/work/env_snapshot.json [--resource /input/environment/resources.yaml] [--package <name> ...] [--seed <value>]` (whitelisted runtime facts only; verify with `--verify <file>`), transcribe parameters with provenance, run the supplied method through `scripts/run_capture.py --run-id <id> --case-id <id> --cwd <dir> --log-dir <dir> --artifact <expected> [--numeric-file <json> --numeric-key <key> --expected <value> --tolerance <t> --numeric-mode absolute|relative] [--timeout <seconds>] -- <command>` so exit code, stdout/stderr emptiness, artifact existence/size/SHA-256, and numeric check are captured separately, then classify silent success, silent failure, success-but-missing-artifact, artifact-value-mismatch, timeout, or launch-failure.
4. Use `python3 scripts/compare_values.py --paper <v> --computed <v> --unit <u> --tolerance <t> --mode <absolute|relative|percent> --denominator paper [--rounding <n>]` to emit a normalization record. `paper` is always the reference and `computed` the candidate; relative/percent error is `|computed - paper| / |paper|`, zero reference with equal values gives error 0 and within tolerance, zero reference with non-zero difference gives `error: null` and `not_evaluable`, and tolerance uses the unrounded decimal error with inclusive `<=`. Copy the record fields into `evidence_resolution`.
5. Assemble `/app/output/result.json`: use the contract's top-level fields (standard contract: exactly twelve fields documented in `references/result-schema.md`). For a single-case contract emit scalar `case_id`; for an ordered batch emit the ordered `case_id` list and the six-field `aggregate` batch summary. Keep logs and raw artifacts under `/app/output`.
6. Self-check: `python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json`. It rejects NaN/Infinity and duplicate JSON keys, adapts to single-case, ordered-batch, or list-shaped contracts, checks observed case coverage (no fabrication, omission, overwrite, or placeholders), verifies `input_inventory` `size_bytes`/`sha256` against the actual input tree, checks contract-declared `cases[].claims`/`claims` have result rows or failure-ledger entries, writes `artifact_registry.json` (SHA-256 for every output file), and exits non-zero on failures.

## Input and output

- Input: the task directory (`case.json` with the actual `output_contract` and either a scalar/single case or `case_ids`/`cases`; `task.md`; paper and materials).
- Output: `/app/output/result.json` plus preserved logs, generated tables/figures, and `artifact_registry.json`. Intermediate scripts and notes stay in the work directory (not required in the output).

## Key method

Inventory everything; bind each value to a locator and provenance class; separate paper-reported reference values from computed candidate values; state one normalization formula, reference direction, and tolerance rule per comparison; capture execution facts and reproduction verdicts separately; keep missing, unreadable, inaccessible, empty-artifact, silent non-zero exit, `not_reproduced`, `not_evaluable`, and conflicts distinct; close every requested claim with a result row or a failure-ledger entry.

## Limits

- The scripts validate structure, hashes, locators, and arithmetic only; they do not judge scientific correctness or invent missing values.
- `env_snapshot.py` records a fixed whitelist of runtime facts and declared packages; it never dumps environment variables or credentials, and an unverified declared constraint stays `satisfied: null` rather than assumed true.
- No network access; resources that require credentials or licenses are recorded as unavailable rather than bypassed.
- Single-run outputs are reported as observed; statistical generalization needs the paper's own protocol.

## Failure handling

If a command exits non-zero, produces no output, or an artifact is zero bytes, record the actual exit code, stderr, and `empty_artifact` marking; classify silent failure, success-missing-artifact, or value mismatch and set the affected claim to `partial`, `not_evaluable`, or `failed`. If `check_result.py` reports an error, set the affected case to `failed`, add the check error to `failure_ledger`, and do not claim success. If a source is missing or unreadable, record the observed reason and the next human action.

## Self-check

Run `check_result.py` and `env_snapshot.py --verify` and confirm: strict JSON (no NaN/Infinity); contract-required top-level fields; observed `case_id` shape and order matching the contract; every requested claim covered; input inventory sizes/hashes match the input tree; every artifact inside output with recorded SHA-256; every locator resolves; aggregate consistent with single-case or batch mode; `artifact_registry.json` exists. See `references/checklist.md`.
