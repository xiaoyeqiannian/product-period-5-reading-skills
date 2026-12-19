# Self-check checklist before returning

- [ ] Read `/input/case.json`, `task.md`, and every supplied file; inventory in deterministic relative-path order with `size_bytes`, `sha256`, `media_type`, `readable`.
- [ ] Derive expected top-level fields and case ids from the actual contract; never hardcode one, two, or three cases.
- [ ] `result.json` is valid JSON without duplicate keys and has exactly the required top-level fields (standard 12).
- [ ] `case_id` is a scalar for a single-case contract or an ordered list for a batch; observed ids match the contract including duplicates; no placeholders, omissions, fabrication, or overwrites.
- [ ] Every requested claim has a result row or an explicit failure-ledger entry.
- [ ] Each row has `case_id`, `claim_id`, `paper_reported`, `computed`, `status`, `source`, `exit_code`, `artifact`, `error`, `tolerance`, `method`, `explanation`.
- [ ] Every `source` locator resolves to an inventoried input file and valid line/span.
- [ ] Supplied methods were actually run; commands, `cwd`, exit codes, stdout/stderr are preserved under output.
- [ ] Zero-byte artifacts are marked `empty_artifact` with explanation.
- [ ] Missing / unreadable / inaccessible / license-restricted items are recorded as observations, not negative results or successes.
- [ ] Execution and reproduction are judged separately: exit 0 with empty streams is only a silent success when the artifact is non-empty and the numeric check passes; silent failure, success-missing-artifact, and artifact-value-mismatch are recorded distinctly.
- [ ] `paper_reported` is the reference denominator by default (`|computed - paper| / |paper|`); role reversal is explicit; zero reference and boundary equality follow the documented rules; tolerance is checked on the unrounded error, rounding is display-only.
- [ ] Unit normalization formula, reference role, denominator, tolerance mode, and rounding are explicit; raw text and normalized values are preserved.
- [ ] Provenance classes (`paper_stated`, `code_derived`, `assumed`) are attached to parameters and evidence.
- [ ] Parametric conflicts and data conflicts are recorded with both sources or explained by a single-variable intervention.
- [ ] For an ordered batch, `aggregate` has `case_count`, `case_ids`, `completed_cases`, `partial_cases`, `failed_cases`, `not_evaluable_cases`; for a single case, `aggregate` does not invent extra cases.
- [ ] `scripts/check_result.py` exited 0 and `artifact_registry.json` contains SHA-256 digests; any check error was written into `failure_ledger`.
- [ ] No invented numbers, page numbers, hidden inputs, or synthetic values in the official result.
