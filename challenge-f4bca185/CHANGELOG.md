# Changelog

## 5.1
- Unit registry consistency: rebuild `UNIT_BASES_LOWER` after `rules.json` merge, so aliases such as `wt.%` resolve case-insensitively (`WT.%`); merge `extra_units` before `unit_aliases`.
- Removed the incorrect `dag -> g` registry alias: `dag` now resolves through SI prefix `da` as 10 g (e.g. `dag/m²` = 10 g/m²), not 1 g.
- Added common microgram alias `mcg` (= μg, 1e-6 g) via `rules.json extra_units`; `ug` also parses through the `u` prefix.
- Docs synced with 5.0/5.1 behavior: `wt%`/`vol%` keep distinct mass/volume bases (no collapse to bare `%`), `atm`/`torr`/`P`/`Å`/`d`/`ppt`/fraction-basis rules documented; `rules.json` schema 5.1.
- Tests: added `registry_aliases` and `si_prefix_dag` cases to `tests/cases.json` (9 CLI cases); selftest, example-output parity and fixed-case replay stay green.

## 5.0
- Robustness: lone Unicode surrogates in raw keys/values are replaced with U+FFFD and flagged in review instead of crashing UTF-8 serialization; all outputs are sanitized and written via atomic temp-file replace so failures never truncate an existing result; malformed JSON still salvages `case_id` and `output_contract` keys into a structured failed result.
- Auditability: JSON duplicate keys are preserved via `object_pairs_hook`; affected rows are reviewed with all duplicate values listed in `changes[].reasons`, blocked from pairing, while `raw` stays standard last-wins JSON.
- Provenance: top-level `source`/`doi`/`paper_id`/`table_id` are inherited by rows lacking them and kept as `parent_*`; parent/row DOI or source conflicts enter review; supplemental `supplement`/`tables`/`sheets` containers and table objects are flattened with preserved parent metadata.
- Traceability and mapping: `changes` entries now include `input_row`, `source`, `paper_id`/`doi`, original value/unit, target unit and normalized value/high/sd; optional `field_mapping`/`unmapped_fields`/`input_fields` contract fields expose column mapping and unknown columns without dropping raw.
- Unit/alias coverage: Chinese composite units (`毫克每升`, `g/平方米`, `mg/升`, `wt%`/`vol%` etc.) translate before parsing; expanded English/Chinese field aliases for DOI, paper id, SD/SE, sample/experiment/condition, timepoint and metric; `rules.json` synced to schema 5.0 with 18 numbered rules and new metric/contract alias registries.
- Tests/docs: added parent/Chinese-unit/supplement cases and portable `tests/fixtures/` for duplicate keys, lone surrogates, parent/supplement metadata and malformed-contract salvage; `selftest.py` now covers 7 cases + fixture/failure isolation + example parity; updated `SKILL.md`, `REFERENCE.md` (including exact unit conversion table), `SUBMISSION.md` and synthetic `example-output.json`.

## 4.0
- General exact-rational unit engine: SI prefixes, compound units and parentheses, pressure/energy/force/power/volume/density/molarity families, temperature affine vs delta, task-declared target units with dimension matching.
- Task.md auto-read; same-op endpoint/SD conflict policy and se target-unit semantics parsed from task text; `se` retained only in raw and never written as `sd`.
- Numeric hardening: ± uncertainty, superscript exponents, decimal comma/thousands declarations, unicode minus, non-finite JSON tokens isolated as strings with review.
- Output contract mapping expanded by normalized aliases and semantic keywords; count fields and summary kept consistent.
- Added `rules.json` machine-readable registry, `selftest.py`, and `tests/cases.json`; documented in `REFERENCE.md`.
- Preserved existing three-family row behavior and example output; local regression run before submission.

## 3.0
- Baseline candidate (submission 172212): compact stdlib engine, dynamic contract mapping, field aliases, exact rational three-family conversions, source identity, review/relations, docs and synthetic example.
