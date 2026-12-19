# result.json schema

## Top-level fields (exactly 12)

`case_id`, `status`, `input_inventory`, `source_snapshots`, `results`, `evidence_resolution`, `uncertainties`, `conflicts`, `scores`, `aggregate`, `failure_ledger`, `change_record`.

- `case_id`: ordered list of observed case ids from `case.json` (e.g. `["<case-a>", "<case-b>", "<case-c>"]`), never placeholders.
- `status`: terminal batch status (`success`, `partial`, `not_evaluable`, or `failed`).
- `input_inventory`: one entry per input file with `relative_path` (or `path`), `size_bytes`, `sha256`, `media_type`, `readable`. Deterministic relative-path order.
- `source_snapshots`: per-run entries with `case_id`, runtime/environment snapshot, command, `cwd`, `exit_code`, stdout/stderr locators, and artifact paths. Every decision traceable.
- `results`: flat array; one row per requested metric:
  - `case_id`, `claim_id`, `paper_reported`, `computed` (normalized to paper units; `null` when not measured), `status` (`reproduced` / `partially_reproduced` / `not_reproduced` / `not_evaluable` / `partial` / `failed`), `source` (`file:line` or JSON pointer into an input file), `exit_code`, `artifact` (output-relative path or `null`), `error` (observed decision error or `null`), `tolerance`, `method`, `explanation`.
- `evidence_resolution`: per-claim normalization and provenance records. Each comparison emits `normalization_id`, `raw_paper_value`, `raw_computed_value`, `normalized_paper_value`, `normalized_computed_value`, `formula`, `tolerance`, `unit_status`; parameters carry provenance `paper_stated` / `code_derived` / `assumed` and a locator.
- `uncertainties`: unresolved causes that cannot be decided from evidence.
- `conflicts`: pairs of observed sources with locators; leave unresolved unless evidence decides.
- `scores`: optional numeric checks observed from runs; never invent scores.
- `aggregate`: batch summary with at least `case_count`, `case_ids`, `completed_cases`, `partial_cases`, `failed_cases`, `not_evaluable_cases`.
- `failure_ledger`: one entry per missing/unreadable/inaccessible input, failed or partial execution, silent non-zero exit, or empty artifact, with observed reason and next action.
- `change_record`: ordered record of operations that changed files or state.

## Provenance record

Each reported field may also carry: `claim_id`, `value`, `status` (`reported|computed|inferred|missing`), `source_locator`, `transformation`, `input_hash`, `uncertainty`.

## Artifact registry

`scripts/check_result.py` writes `<output>/artifact_registry.json`: `{"artifacts":[{"path":..., "size_bytes":..., "sha256":...}, ...]}` for every output file except the registry itself.
