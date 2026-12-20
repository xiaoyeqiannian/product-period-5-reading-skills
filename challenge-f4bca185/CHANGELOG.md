# Changelog

## 4.0
- General exact-rational unit engine: SI prefixes, compound units and parentheses, pressure/energy/force/power/volume/density/molarity families, temperature affine vs delta, task-declared target units with dimension matching.
- Task.md auto-read; same-op endpoint/SD conflict policy and se target-unit semantics parsed from task text; `se` retained only in raw and never written as `sd`.
- Numeric hardening: ± uncertainty, superscript exponents, decimal comma/thousands declarations, unicode minus, non-finite JSON tokens isolated as strings with review.
- Output contract mapping expanded by normalized aliases and semantic keywords; count fields and summary kept consistent.
- Added `rules.json` machine-readable registry, `selftest.py`, and `tests/cases.json`; documented in `REFERENCE.md`.
- Preserved existing three-family row behavior and example output; local regression run before submission.

## 3.0
- Baseline candidate (submission 172212): compact stdlib engine, dynamic contract mapping, field aliases, exact rational three-family conversions, source identity, review/relations, docs and synthetic example.
