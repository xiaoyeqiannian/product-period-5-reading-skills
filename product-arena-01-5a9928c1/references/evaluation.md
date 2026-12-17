# Verification protocol, observed diagnostics and limits

Version 1.3.0. These are **local diagnostics only**; they are not platform scores, official benchmark gains, or proof of translation accuracy. The platform's fixed cases and scoring are separate. The prior packaged reference used for the local comparison is version 1.2.0 from attempt 63280 (68.3333 platform score); the historical attempt 68081 package was unavailable, so no claim about 68081's internals or a platform score delta is made.

## What the tool can verify

`assemble` checks:

1. **Structural integrity**: nonempty segments with unique IDs, source hash match, schema and plan ID match, extraction review declared, semantic review declared for every segment.
2. **Evidence locks**: exact multiset of `[[KEEP_NNNNNN]]` tokens, restoration of agreed term targets and exact protected spans/formulas/citations/cross-references/statistics/quantities, plus a residual numeral multiset check after term adjustment.
3. **Forbidden variants**: configured unwanted target strings are flagged with their segment.
4. **Sentence alignment**: for complete non-table segments, every source sentence is covered in order by the alignment items; concatenated targets (tokens restored, whitespace ignored) equal the full restored target. Missing, wrong or incomplete alignment is an error.
5. **Table shape**: Markdown pipe row counts and per-row cell counts match the source table; tables are not required to carry sentence alignment.
6. **Semantics on the record**: semantic review status and notes are required; segments with linguistic cues and declared review are reported as informational cues (not auto-graded). Mechanical checks deliberately do not claim semantic verification.

## Local regression run (2026-12 checkpoint, this workspace)

Command: `python3 -B run/verify/test_guard.py` against `scripts/translate_guard.py`.

Observed result: **26/26 assertions passed**, covering:

- author–year citations `(Smith et al., 2020)`, bracket citations `[1, 2]`, `Fig. 2b` without swallowing the closing `)`, `Supplementary Fig. S2`, `Table S1`, `Eq. (1)`;
- ordinary parentheses/`Version 2020` not misclassified as author–year citations (bare year remains a numeric lock);
- plural/possessive morphology (`Residual nets`, `anomalies`, `Cells`, `cell's`), with no false match on `Cellular`/`cello`;
- statistics (`p < 0.05`, `n = 12`) and quantities (`3.57%`, `25 ± 2 °C`) locked as units;
- structured ingest kinds: paragraph, heading, list, table, caption; dehyphenation with one change record; table `table_rows` metadata; list item boundaries preserved;
- empty/no-text input rejected with an OCR/source retrieval message;
- sentence splitter retaining `Smith et al. (2020) found 3.5% error in Fig. 2.` as one sentence, splitting `!` and `?` correctly;
- error detection by `assemble`: `lock_mismatch`, `sentence_alignment_missing`, `sentence_alignment_incomplete_source`, `sentence_alignment_source_mismatch`, `sentence_alignment_target_mismatch`, `table_structure_mismatch`, `forbidden_term_variant`, `number_mismatch`, `semantic_review_pending`, `unresolved_translation`; the clean fixture exited `0`.

Fixture review (`python3 -B run/verify/fixture_check.py`, outputs in `run/verify/fixture_check_results.json`):

- nine supplied source-only cases ingested and prepared without errors; quantities in cases 2, 4 and 7 locked (`20%`, `30%`, `8`, `3 ms`, `3.57%`);
- section fixture produced 13 segments including headings, table and caption, with seven term locks for `cell`/`capacity retention`;
- equation fixture locked `\(Q\)`, `\(K\)`, `\(V\)`, `\(d_k\)`, the full attention formula with `\tag{1}`, and `Eq. (1)`;
- scan fixture: `pdftotext -layout` returned 1 byte (no usable text) and `ingest` rejected it with an OCR/source retrieval error instead of inventing text;
- CLI exit codes: ingest `0`, prepare `0`, clean assemble `0`, lock-mismatch assemble `2` (with partial files), stale source hash assemble `1`.

## Controlled local comparison with the 1.2.0 reference helper

`python3 -B run/verify/compare_63280.py` ran the same synthetic input/glossary through the 63280 package helper and the 1.3.0 candidate helper (see `run/verify/compare_63280_results.json`):

| Check | 1.2.0 reference helper | 1.3.0 candidate |
| --- | --- | --- |
| Structured ingest kinds | five `unclassified` blocks | `paragraph`, `heading`, `list`, `table`, `caption` |
| Wrapped hyphenated line | raw `sen-\ntence` preserved | reflowed to `sentence`, with a recorded change |
| Table cell/line metadata | absent | `table_rows` present |
| Locks in the synthetic sentence | 9 | 10 |
| Author–year citation locked | no (only year as `number`) | yes (`Smith et al., 2020`) |
| Statistic group locked | no (`p <` then `0.05` separately) | yes (`p < 0.05`, `n = 12`) |
| Plural glossary term locked | no (`Residual nets` missed) | yes |
| Intentionally wrong sentence alignment | assemble exit `0` (not validated) | assemble exit `2` with alignment errors |
| Empty scan text | exit `1` no usable text | exit `1` OCR required |

These differences show that the new checks detect concrete failure modes the reference helper accepted; they do not establish that an arbitrary model's translations become better in meaning or that the platform will award a higher score.

## Fair comparison protocol for future platform runs

If paired platform runs become available, compare base Agent vs Skill Agent on the same fixed case/version and report actual per-case outcomes, request/time budgets, hard-gate pass/fail, and human/rubric review notes. Do not compare different model backbones, case selections, budgets or prompts. For each condition record model, harness, case ID, repetition, start/end time, request count/time, exit status, files delivered, and output validity. Separate service failures from translation failures. Keep the raw outputs and traces; do not fabricate scores. Platform scores are asynchronous and are not polled or inferred by this Skill.

## Known limits

- Locks catch token loss and changed protected strings; they do not verify that a citation sits on the correct claim or that a negation scope is semantically right. Those require Agent review and, ideally, independent human review.
- Automatic quantity/unit/statistic/citation patterns are bounded heuristics. Unrecognized phrases, written-out numbers, gene names with hyphens, uncommon units or notation should be added to `protected_spans` or a case glossary; inspect the generated plan.
- Sentence splitting is conservative and handles common abbreviations, initials, decimals and numbered starts. Unusual abbreviations/quotes may need an explicit alignment matching the tool's `source_sentences`; merged sentences are accepted, split single source sentences are not.
- Ingest recognizes simple Markdown-ish headings/tables/captions/lists and text-layer line wraps. Multi-column PDFs, footnotes, complex equations and scanned/image tables need visual inspection and curated ledger fixes. It never performs OCR or verifies PDF rendering itself.
- The Skill does not generate DOCX/PDF binaries or Office previews by itself; when a case requires them, use declared runtime tools and inspect rendered previews.
- No platform score, latency gain or benchmark ranking is claimed by this version.
