# Self-check checklist before returning

- [ ] Read `/input/case.json`, `task.md`, and every supplied file; inventory in deterministic relative-path order with `size_bytes`, `sha256`, `media_type`, `readable`.
- [ ] `result.json` is valid JSON with exactly the 12 top-level fields.
- [ ] `case_id` lists the observed case ids in order; no placeholder values.
- [ ] Every requested claim has a result row or an explicit failure-ledger entry.
- [ ] Each row has `case_id`, `claim_id`, `paper_reported`, `computed`, `status`, `source`, `exit_code`, `artifact`, `error`, `tolerance`, `method`, `explanation`.
- [ ] Every `source` locator resolves to an inventoried input file and valid line/span.
- [ ] Supplied methods were actually run; commands, `cwd`, exit codes, stdout/stderr are preserved under output.
- [ ] Zero-byte artifacts are marked `empty_artifact` with explanation.
- [ ] Missing / unreadable / inaccessible / license-restricted items are recorded as observations, not negative results or successes.
- [ ] Silent non-zero exit is recorded separately from reproduction conclusion.
- [ ] Unit normalization formula, denominator, tolerance mode, and rounding are explicit; raw and normalized values both preserved.
- [ ] Provenance classes (`paper_stated`, `code_derived`, `assumed`) are attached to parameters and evidence.
- [ ] Parametric conflicts and data conflicts are recorded with both sources or explained by a single-variable intervention.
- [ ] `aggregate` has `case_count`, `case_ids`, `completed_cases`, `partial_cases`, `failed_cases`, `not_evaluable_cases`.
- [ ] `scripts/check_result.py` exited 0 and `artifact_registry.json` contains SHA-256 digests; any check error was written into `failure_ledger`.
- [ ] No invented numbers, page numbers, hidden inputs, or synthetic values in the official result.
