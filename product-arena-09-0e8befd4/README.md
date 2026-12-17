# nanopub-evidence (v1.1.0)

A text-only Skill package that turns supplied scientific material into atomic, evidence-bound claim records with exact source locations, then exports traceable JSON/JSONL and local Nanopublication TriG. The invoking agent performs semantic review; the bundled Python helpers perform deterministic indexing, exact quote/line/medium/role checks and serialization. No network, credentials or paid services are used by the helpers.

## Requirements

- Python 3.9+ (standard library only for text, Markdown, JSON and TriG).
- For PDFs: `pdftotext` (Poppler) or PyMuPDF (`fitz`) already installed in the runtime. A PDF without a usable text layer is reported with empty-page warnings; render/OCR only the relevant pages and record the derivation as described in `SKILL.md`.
- Inputs supplied by the task: `/input/case.json`, `task.md`, and materials declared by `environment/resources.yaml`. Always read the actual input files; never infer scientific content from a filename or label.

## Package layout

| Path | Role |
|---|---|
| `SKILL.md` | Entry point and agent procedure: contract first, extract/locate, semantic review, deterministic check, export, honest failure handling |
| `references/record-format.md` | Field dictionary for sources, claims, evidence, statuses and exports |
| `references/method.md` | Claim/evidence decision rules, failure modes, method limits and deterministic check boundaries |
| `references/examples.md` | 20 synthetic claim-decision examples plus an executable two-claim demo (not official cases) |
| `references/ab-evidence.md` | Local synthetic A/B comparison record (not an official score) |
| `scripts/nanopub.py` | `index`, `locate`, `check`, `export` CLI and helpers |
| `scripts/demo.py` | Generates and validates the clearly labeled synthetic demonstration |
| `scripts/selfcheck.py` | Reproducible positive record + deterministic negative checks for the helper invariants |
| `SUBMISSION.md` | Submission note: task, work and local evidence |
| `GITHUB_URL.txt` | Public repository link for this package |

## Quick start

Copy this directory to `/skills/weekly-skill` (or use its path directly), then from the runtime:

```sh
python3 /skills/weekly-skill/scripts/nanopub.py index /input/paper.pdf --out /app/work/index.json
python3 /skills/weekly-skill/scripts/nanopub.py locate --index /app/work/index.json --quote 'Exact sentence from the paper.'
python3 /skills/weekly-skill/scripts/nanopub.py check /app/output/claims.json --report /app/output/validation.json --verify-files
python3 /skills/weekly-skill/scripts/nanopub.py export /app/output/claims.json --out-dir /app/output
```

Local reproduction of the bundled checks (no official case material needed):

```sh
python3 -B scripts/selfcheck.py
python3 -B scripts/demo.py --out-dir /tmp/nanopub-demo
```

`selfcheck.py` currently checks 29 positive/negative assertions and exits 0 only when all pass. The demo writes `index.json`, `claims.json`, `validation.json`, `claims.jsonl`, `record-summary.json` and `nanopublications.trig`; it is explicitly synthetic.

## Locate options

`locate` returns every exact and whitespace-normalized occurrence with 1-based page/line positions, raw `quote`, 0-based Unicode offsets, `prefix`/`suffix`, `match_mode`, `role` and `medium`. Useful options:

- `--role support|contradiction|context` (default `support`) labels the role of the returned locator.
- `--medium text|ocr|manual-transcription|table|figure` (default `text`) labels how the text was obtained.
- `--select N --reason 'why this occurrence'` returns a `chosen` locator, a `rejected` candidate list (indices, pages, offsets, line ranges, context), the reason and all matches for audit.

Resolve duplicates by page/context; never silently take the first match. Copy the chosen locator unchanged into `claims[].evidence[]` and add an `explanation` of what that span contributes.

## Check and export semantics

- `check` exit code 0 = structurally valid, 2 = invalid or execution failure. It verifies JSON shape, source hashes (`--verify-files`), extraction text hashes, exact quote slices, prefix/suffix, `line_start`/`line_end` recomputed from offsets, evidence roles, medium enum and status/evidence consistency. Warnings flag missing metadata, OCR-labelled-as-text, multi-span missing explanations, conflict notes and absence claims without an inspected source reference.
- `export` refuses invalid records. It writes `claims.jsonl` (each line = claim + referenced sources without page text + record-level status/uncertainty/coverage/change_records), `record-summary.json` (record-level scope and hashes, including for zero-claim records) and `nanopublications.trig` (four named graphs per claim; record-level status/scope in the publication-info graph).
- Assertion/provenance/evidence graph IRIs are deterministic content hashes, stable across export times. Nanopublication/head/publication-info IRIs also include the actual `created_at`, so exporting the same content later creates a distinct publication version instead of mutating one identifier. These are local unsigned exports, not trusty URIs or network-published nanopublications.

## Limits and honest claims

The deterministic helpers cannot decide whether a quote semantically entails an assertion, whether a claim is atomic, whether OCR read a decimal correctly, or whether bibliographic metadata is true. Those stay explicit agent/human review duties. `result.json` must follow the actual `output_contract` from `/input/case.json`; the internal record is a sidecar (`claims.json`) and must not replace required fields. No benchmark score is claimed here; the platform's own controlled evaluation is authoritative.

## Maintenance

- Version 1.1.0 (2026-12): added `locate --role/--medium/--select/--reason`, line-number and medium validation, OCR-medium warning, multi-span explanation warning, symmetric `contradicted`/`conflicting`/`not_reported` checks, record-level fields in JSONL/TriG/summary, content-vs-publication IRI separation, `record-summary.json`, `selfcheck.py`, and updated documentation.
- To change a rule: add a failing negative case to `scripts/selfcheck.py` first, change `scripts/nanopub.py`, rerun `selfcheck.py` and `demo.py` with `python3 -B`, then update `references/record-format.md` and `SKILL.md` in the same change.
