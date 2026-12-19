# reproducible-paper-validation

Evidence-grounded Skill for reproducing and validating numerical methods from research papers.

## Layout

- `SKILL.md` — Skill entrypoint and full workflow (usage, inputs/outputs, limits, exceptions).
- `SUBMISSION.md` — submission statement (好任务 / 好作品 / 好效果).
- `scripts/` — reusable Python 3 standard-library helpers:
  - `inventory.py` — deterministic input inventory with SHA-256.
  - `compare_values.py` — unit normalization and tolerance comparison records.
  - `check_result.py` — local contract check and artifact SHA-256 registry.
- `references/` — usage, schema, checklist, template, and a synthetic minimal example.
- `GITHUB_URL.txt` — public work link for this submission.

## Quick start

1. Read `/input/case.json`, `task.md`, and every supplied file.
2. Run the supplied numerical methods and keep raw commands, logs, exit codes, and artifacts under `/app/output`.
3. Assemble `/app/output/result.json` with the twelve required top-level fields.
4. Validate with `python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json`.

Dependencies: Python 3.8+ standard library only; no network access. See `references/usage.md` for details.

Version: 1.0. Maintainer: skill author; extend scripts without changing the result contract.
