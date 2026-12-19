# reproducible-paper-validation

Evidence-grounded Skill for reproducing and validating numerical methods from research papers.

## Layout

- `SKILL.md` — Skill entrypoint and full workflow (usage, inputs/outputs, limits, exceptions).
- `SUBMISSION.md` — submission statement (好任务 / 好作品 / 好效果).
- `scripts/` — reusable Python 3 standard-library helpers:
  - `inventory.py` — deterministic input inventory with SHA-256.
  - `compare_values.py` — unit normalization, reference-direction binding, and tolerance comparison records.
  - `run_capture.py` — real-process evidence recorder separating exit code, streams, artifacts, numeric checks, timeouts, and launch failures.
  - `env_snapshot.py` — deterministic whitelisted runtime snapshot with canonical `content_sha256` and `--verify` (no environment-variable dump).
  - `check_result.py` — adaptive contract check (single case, ordered batch, or list-shaped contract), input inventory hash/size and requested-claim coverage verification, strict JSON (rejects NaN/Infinity), and artifact SHA-256 registry.
- `references/` — usage, schema, checklist, template, and a synthetic minimal example.
- `GITHUB_URL.txt` — public work link for this submission.

## Quick start

1. Read `/input/case.json`, `task.md`, and every supplied file; derive the expected case ids and output fields from the actual contract instead of assuming a fixed case count.
2. Capture a deterministic runtime snapshot with `python3 scripts/env_snapshot.py --output /app/work/env_snapshot.json [--resource /input/environment/resources.yaml]`, and run supplied numerical methods through `scripts/run_capture.py`; keep raw commands, logs, exit codes, timeouts, and artifacts under `/app/output`.
3. Compare paper reference vs computed values with `scripts/compare_values.py` (paper is the reference denominator; unrounded comparison, display rounding separate).
4. Assemble `/app/output/result.json` with the required fields (standard contract: twelve top-level fields; scalar `case_id` for one case or ordered list for a batch).
5. Validate with `python3 scripts/check_result.py --result /app/output/result.json --output /app/output --input /input --contract /input/case.json`.

Dependencies: Python 3.8+ standard library only; no network access. See `references/usage.md` for details.

Version: 1.3. Maintainer: skill author; extend scripts without changing the result contract.
