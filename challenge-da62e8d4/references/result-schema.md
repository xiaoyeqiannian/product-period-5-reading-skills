# result.json schema

## Top-level fields

The contract supplied by the task defines the exact top-level fields. The standard contract has exactly 12:
`case_id`, `status`, `input_inventory`, `source_snapshots`, `results`, `evidence_resolution`, `uncertainties`, `conflicts`, `scores`, `aggregate`, `failure_ledger`, `change_record`.

- `case_id`: observed case id from `case.json`. For a single-case contract use the scalar id (e.g. `"<case-a>"`); for an ordered batch use the ordered list of requested ids, including duplicates (e.g. `["<case-a>", "<case-b>", "<case-c>"]`). Never placeholders, never fabricated or overwritten.
- `status`: terminal status (`success`, `partial`, `not_evaluable`, or `failed`).
- `input_inventory`: one entry per input file with `relative_path` (or `path`), `size_bytes`, `sha256`, `media_type`, `readable`. Deterministic relative-path order.
- `source_snapshots`: per-run entries with `case_id`, runtime/environment snapshot, command, `cwd`, `exit_code`, stdout/stderr locators, and artifact paths. Every decision traceable.
- `results`: flat array; one row per requested metric:
  - `case_id`, `claim_id`, `paper_reported`, `computed` (normalized to paper units; `null` when not measured), `status` (`reproduced` / `partially_reproduced` / `not_reproduced` / `not_evaluable` / `partial` / `failed`), `source` (`file:line` or JSON pointer into an input file), `exit_code`, `artifact` (output-relative path or `null`), `error` (observed decision error or `null`), `tolerance`, `method`, `explanation`.
- `evidence_resolution`: per-claim normalization and provenance records. Each comparison emits `normalization_id`, `raw_paper_value`, `raw_computed_value`, `raw_paper_text`, `raw_computed_text`, `normalized_paper_value`, `normalized_computed_value`, `formula`, `tolerance`, `unit_status`, `reference_role`, `denominator`, `error`, `rounded_error`, `within_tolerance`, `zero_reference`; parameters carry provenance `paper_stated` / `code_derived` / `assumed` and a locator.
- `uncertainties`: unresolved causes that cannot be decided from evidence.
- `conflicts`: pairs of observed sources with locators; leave unresolved unless evidence decides.
- `scores`: optional numeric checks observed from runs; never invent scores.
- `aggregate`: for an ordered batch, batch summary with at least `case_count`, `case_ids`, `completed_cases`, `partial_cases`, `failed_cases`, `not_evaluable_cases`; for a single case, keep it consistent with that one case and do not invent extra cases.
- `failure_ledger`: one entry per missing/unreadable/inaccessible input, failed or partial execution, silent non-zero exit, or empty artifact, with observed reason and next action.
- `change_record`: ordered record of operations that changed files or state.

## Environment snapshot

`env_snapshot.py` emits `schema_version: env-snapshot.v1` with a whitelisted `runtime` block (`python_version`, `python_version_info`, `platform`, `system`, `executable`, `cwd`, `seed`, `requested_packages`), optional `declared_resources` (path/size/SHA-256/parsed declarations), `resource_checks` (`satisfied: true|false|null`), and canonical `content_sha256`. `--verify <file>` recomputes the hash excluding `content_sha256` and the optional volatile `generated_at_utc`; tampering or mismatch exits 1.

## Comparison and execution records

`compare_values.py` emits `reference_role` (`paper_is_reference_computed_is_candidate` by default) and warns via `reference_role_warning` if `computed` is used as the denominator. Relative/percent errors with a zero reference produce `error: 0` for equal zeros and `error: null`, `zero_reference: undefined_nonzero_difference` otherwise. `within_tolerance` compares the unrounded error with `<=`; `rounded_error` is display-only.

`run_capture.py` emits a per-run record with `exit_code`, `timed_out`, `timeout_seconds`, `launch_error`, `stdout`/`stderr` paths/sizes/SHA-256/emptiness, `artifacts` existence/size/SHA-256/`empty_artifact`, `numeric_check`, `silent_execution`, and `classification` (`silent_success`, `silent_failure`, `success_missing_artifact`, `artifact_value_mismatch`, `timeout`, `launch_failed`, and related outcomes) plus `suggested_status`. `compare_values.py` rejects non-finite inputs with exit code 2 and emits `precision_warnings` when float conversion overflows or underflows, while `*_text` fields keep exact decimal text. `check_result.py` rejects NaN/Infinity in `result.json`, verifies `input_inventory` `size_bytes`/`sha256` against `--input`, and checks contract-declared claims coverage.

## Provenance record

Each reported field may also carry: `claim_id`, `value`, `status` (`reported|computed|inferred|missing`), `source_locator`, `transformation`, `input_hash`, `uncertainty`.

## Artifact registry

`scripts/check_result.py` writes `<output>/artifact_registry.json`: `{"artifacts":[{"path":..., "size_bytes":..., "sha256":...}, ...]}` for every output file except the registry itself.
