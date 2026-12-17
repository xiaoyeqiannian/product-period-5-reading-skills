# Data interface and minimal example

All files are UTF-8 JSON, with no NaN/Infinity. Paths in these examples are illustrative; replace `SKILL_DIR` with the directory containing `SKILL.md`. Install by copying this entire directory, then use Python 3.9+; no pip dependencies. License: MIT (see LICENSE).

## Source ledger

```json
{
  "document_id": "my-paper",
  "source_name": "paper.pdf",
  "extraction_review": {"status": "reviewed", "notes": "Checked requested p. 3, both columns and caption, against rendered page."},
  "changes": [],
  "segments": [
    {
      "id": "p0003-b0001",
      "kind": "paragraph",
      "text": "The diffusion coefficient did not increase at 300 K (Smith et al., 2020; Fig. 2b).",
      "location": {"file": "paper.pdf", "page": 3, "paragraph": 1},
      "protected_spans": []
    }
  ]
}
```

The above sentence is **synthetic demonstration material**, not a paper result. `ingest` creates stable `pNNNN-bNNNN` IDs from form-feed pages and structural blocks: headings (`kind: heading`), paragraphs, lists, captions, display/pipe tables (`kind: table` with `table_rows` carrying line numbers and cell arrays), and equation-bearing paragraphs. It records text-line intervals under `location.lines`; these are extracted-text lines, not PDF visual coordinates. Reflow joins wrapped lines with spaces, joins English line-end hyphenations before lowercase continuations, and records each join in `changes` with page/lines before/after. Use `--no-reflow` if you need the raw line breaks. `extraction_review` starts pending: the tool cannot know whether a multi-column extraction is complete. Existing JSON may be curated directly. For cross-page joins retain `location.parts` with every original page/block and a change record; never silently discard a boundary. If there are no page numbers use a real section/paragraph or file/line locator, not invented pages. A segment needs at least one of page, lines, paragraph, section, bbox, or parts, plus a file.

`protected_spans` is a list of exact strings to copy verbatim, e.g. an inline formula or notation not recognized automatically. Every occurrence is protected; absent strings are an input error. Store unusual units, gene/protein names or other exact strings here if the automatic locks miss them.

## Automatic evidence locks

`prepare` locks, in priority order and without overlap:

- explicit `protected_spans` (highest priority);
- formulas in `$$...$$`, `\[...\]`, `\(...\)`, or single `$...$`;
- bracketed numeric citations `[1]`, `[1, 2]`, `[1–3]`, `[1a, 2b]`;
- parenthetical/bracketed author-year citations, including multiple works and page locators, e.g. `(Smith et al., 2020; Lee & Kim, 2021, p. 4)`. Ordinary parentheses and bare years are not locked;
- figure/table/equation/section references including `Fig. 2b`, `Tables S1`, `Eq. (1)`, `Section 3.2`, `Supplementary Fig. S2` and `Extended Data Fig. 3`;
- statistical notation such as `p < 0.05`, `n = 12`, `OR = 1.25`, `χ² = 3.84`, `R² = 0.98`;
- numeric quantities with recognized units/ranges/errors, e.g. `20%`, `300 K`, `8 and 3 ms`, `25 ± 2 °C`, `1.5 mM`;
- Greek and mathematical symbols (`α`, `β`, `°C`, `±`, `≤`, `→`, …);
- remaining standalone numerals (lowest priority).

Glossary terms are locked at higher priority than numbers but below explicit/formula/citation locks. Matching is case-insensitive by default, longest-first, word-bounded for Latin text; by default it also accepts conservative English plural/possessive forms (`cell` → `cells`, `residual net` → `residual nets`, `anomaly` → `anomalies`). Set `"match_morphology": false` on an entry to require exact form, or `"case_sensitive": true` to distinguish case. Locks protect the token text or agreed target; they do not check semantic attachment.

## Glossary

```json
{
  "version": 1,
  "source_language": "en",
  "target_language": "zh-CN",
  "entries": [
    {
      "source": "diffusion coefficient",
      "target": "扩散系数",
      "aliases": ["diffusion coefficients"],
      "forbidden_targets": ["扩散常数"],
      "evidence": "p0003-b0001",
      "sense": "transport coefficient",
      "segment_ids": [],
      "match_morphology": true
    }
  ]
}
```

`segment_ids` restricts a sense to those paragraphs; absent/empty means all segments. A conflicting form in overlapping scopes fails instead of selecting an arbitrary translation. `forbidden_targets` identifies unwanted variants for audit, scoped to segments containing that source term. Do not use overly broad forbidden words. Non-Latin terms are matched as substrings; inspect compound terms. Source and target languages are unrestricted.

## Plan and Agent response

`prepare` emits a versioned plan and `batch-0001.json` etc. A batch's `segments` need translation; `context_before` and `context_after` are context only. Each segment contains its raw `text`, pre-split `source_sentences`, `locked_text`, `source_sha256`, `location`, `locks` and `kind` (plus `table_rows` for tables). `locks` in `plan.json` gives each token's type, original and replacement.

The miniature's locked sentence is:

```text
The [[KEEP_000001]] did not increase at [[KEEP_000002]] ([[KEEP_000003]]; [[KEEP_000004]]).
```

After reading the generated plan, the Agent writes (hashes and tokens below must be copied from the real generated plan):

```json
{
  "plan_id": "COPY_FROM_PLAN",
  "segments": [
    {
      "id": "p0003-b0001",
      "source_sha256": "COPY_FROM_SEGMENT",
      "translation": "在[[KEEP_000002]]下，[[KEEP_000001]]并未增加（[[KEEP_000003]]；[[KEEP_000004]]）。",
      "status": "complete",
      "uncertainty": [],
      "semantic_review": {
        "status": "reviewed",
        "notes": "did not increase is preserved; the temperature remains the condition and the citations stay attached to that claim."
      },
      "sentence_alignment": [
        {
          "source": "The diffusion coefficient did not increase at 300 K (Smith et al., 2020; Fig. 2b).",
          "target": "在300 K下，扩散系数并未增加（Smith et al., 2020；Fig. 2b）。"
        }
      ]
    }
  ]
}
```

`sentence_alignment` rules:

- Required for every non-table segment whose `status` is `complete` (including single-sentence segments). Table segments are validated by pipe row/column shape; include `sentence_alignment` there only if useful.
- One item per source sentence, in source order. `source` must exactly match the raw source sentence (normalized whitespace only), or, if several consecutive source sentences are merged into one target, their space-joined concatenation.
- Each `target` is the translated sentence(s); lock tokens may be copied or already expanded. Concatenating all targets (ignoring whitespace) must equal the full restored translation of the segment. Merging is allowed; splitting one source sentence into multiple alignment items is not.
- Use `status`: `complete`, `partial`, or `unreadable`; leave material doubts in `uncertainty` so `assemble` exits 2 instead of silently passing.

Table segments keep one record per table block; the translation must keep the same Markdown pipe row count and per-row cell count. `assemble` reports `table_structure_mismatch` otherwise.

## Outputs and exit codes

`assemble` writes to `--out`:

- `translation_result.json`: document, status, source hash, plan ID, coverage counts, segments with source/target/location/status/uncertainty/review/alignment, glossary, extraction review, changes and audit summary;
- `audit.json`: issues, mechanical/alignment/semantic statuses and explicit limits;
- `bilingual.md`: readable bilingual source/translation view with locations and review notes.

Exit codes: `0` = no structural errors and declared review complete; `2` = partial deliverables saved, with errors or unresolved review (read `audit.json`, fix and rerun); `1` = invalid input or CLI error.

## Contract handoff

Read the actual `output_contract`, which may be a schema or a task-defined field list. Do not assume a particular schema representation. Map actual deliverables to each required field; retain `case_id`. When a field is unavailable, use its allowed null/status representation and explain why. Validate JSON with a parser, then validate expected keys/types against the actual contract. Confirm artifact paths exist under `/app/output`, and open rendered previews where requested. Save partial results before spending remaining time on refinements.
