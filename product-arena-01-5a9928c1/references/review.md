# Review, exceptions and self-check

This reference is for the Agent running the Skill on a real case. It does not replace reading the actual source. Mechanical checks catch token loss and shape changes; they cannot catch a swapped assignment, wrong referent or strengthened claim.

## Source extraction and coverage

- Read the requested range once end-to-end before slicing. Check the table of contents, section headings, footnotes, figure/table captions, table notes and equation numbers against what you include.
- For PDFs with a text layer, prefer layout-preserving extraction (for example `pdftotext -layout`) and render pages with `pdftoppm` to compare columns, reading order, superscripts/subscripts and hyphenated line breaks. If layout extraction splits two columns into interleaved lines, fix the ledger with recorded reasons rather than translating the interleaving.
- `ingest` marks `extraction_review.status` as `pending`. Set it to `reviewed` with a specific note only after comparing the segment list to the requested inventory (scope, order, headings/captions/tables/equations). If a region is unreadable, keep a segment with the readable text and an explicit unreadable note; do not invent missing symbols.
- A page with only form feeds and no usable text is a signal for OCR or manual transcription, not for guessing. Record the tool you used and any pages you could not recover.
- Keep every requested heading, caption, table header/note and citation marker. Excluding references or appendices is allowed only when the task excludes them; write the reason in `extraction_review` or `changes`.

## Meaning review checklist

For every segment compare source and restored target sentence by sentence, looking at these frequent failure modes:

1. **Scope and quantifiers**: `not all` vs `none`, `only`, `at least`, `up to`, `some` vs `all`; do not add a number or sample size the source does not state.
2. **Negation and modality**: `did not show`, `cannot exclude`, `suggests`, `may`, `consistent with`, `associated with` vs `causes` or `proves`. Do not upgrade a hypothesis into a finding, and do not turn "not proven sole mechanism" into "proven not the mechanism".
3. **Relationships**: passive direction (`X was inhibited by Y`), subjects carried across clauses (`X was inhibited by Y but activated Z`), `former`/`latter`, `respectively`, paired values and which group owns a metric. Preserve every number but also its owner and direction.
4. **Comparisons and statistics**: baseline vs change (from 20% to 30% is not a 30% relative increase), percentage vs percentage points, mean ± SD vs SEM, confidence intervals, sample size, test name. Do not add `p < 0.05` or statistical significance merely because the source says "significantly" unless the source reports the test; translate the strength honestly.
5. **Conditions and concessions**: `unless`, `provided that`, `while`, `although`, temperature/pH/dose conditions, range endpoints and units. Do not drop a condition or move it to the wrong clause.
6. **Citation and cross-reference attachment**: each citation marker and figure/table/equation/section number stays with the claim it supports. `Fig. 2b` is not `Fig. 2`; `Eq. (1)` is not a bare equation. Supplementary/Extended Data labels must remain distinct from main-text labels.
7. **Equations and symbols**: check variable identity (K vs V), transpose, radical scope, parentheses placement, subscripts/superscripts and equation numbering. If the source is occluded, transcribe visible parts and mark the unreadable position; never "repair" the formula from memory.
8. **Tables and captions**: preserve row/column mapping, units in headers, table notes and caption panel labels (`a`, `b`); do not collapse two rows or swap cells when translating. Keep caption numbers corresponding to in-text references.

## Translation style

Prefer natural, precise academic target language over word-by-word transposition. Keep technical terms consistent with the case glossary; if the reader supplied a required translation, use it everywhere in scope. Use established Chinese terms for common scientific concepts, but retain the source term in the glossary or a bracketed note when ambiguity matters. Avoid adding interpretation, conclusions, headings, or explanatory sentences that are not in the source; explanations belong in `uncertainty` or `semantic_review.notes`, not inside the translation text.

## Uncertainty and status

- `status: complete` only when the segment is fully translated and reviewed.
- `status: partial` when material content is missing, unreadable, or a translation choice needs human confirmation; put the exact location and alternatives in `uncertainty`.
- `status: unreadable` when the span cannot be read; include the location and what is visible.
- Keep uncertainty localized to the affected segment. Do not hide a gap by deleting a sentence or weakening a claim; do not mark everything partial out of caution when only one span is unclear.
- If a formula, table or citation is locked by a token, copying the token is necessary but not enough: the surrounding prose must still express the correct relation.

## Exception playbook

| Situation | Action |
| --- | --- |
| Empty PDF text layer or scan | Try available OCR; render pages; transcribe readable text with page/region; mark unreadable spans; report partial status. |
| OCR noise or garbled symbols | Keep readable spans; normalize obvious encoding artifacts only with the raw version retained in `changes`; flag uncertain readings. |
| Partly occluded equation | Preserve visible structure and equation number; write the unreadable position (for example `〔遮挡，无法辨认〕`) rather than inventing the symbol. |
| Image-only table | Transcribe cells you can read, keep row/column mapping, mark unreadable cells with their coordinates. |
| Mixed languages or old orthography | Translate the main language, retain quoted original terms where needed, record the choice in the glossary. |
| Missing line/column order | Compare rendered page; fix the ledger and record the change; do not translate a known interleaving. |
| Over budget | Save the translated range immediately, list remaining IDs and exact blockers; partial output is valid when honest. |
| Contract asks DOCX/PDF/slides | Export real files with runtime tools and inspect rendered previews; a Markdown file alone is not a substitute. |

## Self-check before delivery

- Run `assemble` and read `audit.json`; fix every error (missing IDs, lock mismatch, number mismatch, forbidden term, table shape, alignment mismatch) or mark unresolved material honestly.
- Verify every `output_contract` field and `case_id` in `/app/output/result.json`; ensure referenced artifacts exist under `/app/output`.
- Spot-check the target against source for: every requested heading/caption/table/equation/citation present; numbers and units unchanged; each term consistent with the glossary; no added claims; no untranslated English passed off as complete.
- State tools used, pages processed, unresolved IDs and limits in the final report. Do not report a score, time or quality gain that was not actually measured.
