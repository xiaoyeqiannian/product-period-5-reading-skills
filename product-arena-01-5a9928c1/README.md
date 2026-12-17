# evidence-locked-scientific-translation v1.3.0

A text-only Skill package for evidence-locked scientific literature translation. It provides a standard-library Python helper for structure-aware ingest, glossary/evidence locking, sentence-alignment validation, table-shape checks and bilingual deliverable assembly. The Agent still performs translation and semantic review; the helper checks evidence and structure and records honest uncertainty.

## Package contents

- `SKILL.md` — trigger, workflow, runtime contract and limits (read first).
- `scripts/translate_guard.py` — Python 3.9+ stdlib-only CLI (`ingest`, `prepare`, `assemble`), no network or API key.
- `references/interface.md` — input/output JSON schema, lock rules, alignment rules and contract handoff.
- `references/review.md` — semantic review checklist and exception playbook.
- `references/example.md` — complete synthetic miniature with actual illustrative output (not a platform case).
- `references/evaluation.md` — local verification protocol, measured diagnostics and limits.
- `SUBMISSION.md` — 好任务 / 好作品 / 好效果 statement.
- `GITHUB_URL.txt` — public GitHub work link and relative entry file.
- `LICENSE` — MIT.

## Minimal call

```bash
python3 "$SKILL_DIR/scripts/translate_guard.py" ingest --text source.txt --source-name paper.pdf --out source.json
python3 "$SKILL_DIR/scripts/translate_guard.py" prepare --source source.json --glossary glossary.json --out plan.json --batches batches
# Agent fills translations.json from the generated batches
python3 "$SKILL_DIR/scripts/translate_guard.py" assemble --plan plan.json --translations translations.json --out output
```

See `SKILL.md` for the full evaluator workflow and `/app/output/result.json` contract handoff.
