---
name: evidence-pdf-reader
description: Parse scientific PDFs into traceable text, reading order, table cells and structural elements. Use for PDF parsing, document extraction and source-grounded parameter verification, especially multi-column papers; preserve physical page and bounding-box evidence.
---

# Evidence PDF Reader

Read the actual document, recover its structure, and attach source locations. The bundled parser supplies candidates and reversible evidence; you perform the final visual and semantic review. It does not promise automatic formula understanding or complete OCR.

## Task-first delivery gate

Before bulk parsing, turn the actual request and original output_contract into a required-output checklist: field/artifact, source pages, current state, remaining verification. Keep the checklist in work notes; add fields to result.json only when its contract permits. Write the requested answer skeleton immediately, with honest missing values using the contract's vocabulary. Never substitute document.json or a tool report for the requested result.

Spend the first 10% of the available budget resolving the request and locating answer-bearing pages; use roughly 60% for required extraction and source review, 20% for completing required answers/artifacts, and reserve the last 10% for reopening and checking delivery. These are planning limits, not a reason to stop early. If time is tight, defer optional full-text enrichment, extra overlays and nonrequested inventories until every required answer is delivered or explicitly unresolved. Full-document parsing requests still require a page inventory and coverage limits; targeted answers must not imply full-document review.

After each answer-bearing region, update the contract-aligned result and its physical-page evidence. Complete the minimal useful answer before exploring additional methods. A successful parser or a present file never implies completed delivery: check required content, source grounding and artifact readability separately. Unresolved requested evidence means partial (or the equivalent allowed contract state), with cause, attempted methods and exact remaining regions. Do not silently rename the requested status vocabulary.

## Runtime entry

1. Read `/input/case.json`, the supplied `task.md`, and `environment/resources.yaml` if present. Resolve material paths relative to the declaring file. Inspect actual filenames and PDF signatures; labels are not scientific evidence. Preserve `case_id` and **every field of the original `output_contract`** in the final `/app/output/result.json`. Do not replace the requested schema with the parser's schema. If input is missing, record which file is missing and stop dependent claims.
2. Write an honest initial partial result to `/app/output/result.json`, with missing work identified, using the requested contract. Work in `/app/work`; keep final editable artifacts and evidence in `/app/output`. Do not put answers into the installed skill directory.
3. Locate this skill's scripts relative to this `SKILL.md` (platform installation: `/skills/weekly-skill`). Check available software once: `python -c 'import pdfplumber; print(pdfplumber.__version__)'`; `command -v pdftotext pdftoppm tesseract`. Prefer existing pinned environment tools. If needed and permitted, `python -m pip install -r /skills/weekly-skill/requirements.txt`. No API credentials or external parsing service are needed. Offline installation failure is an explicit limitation, not a reason to pretend extraction ran.
4. Run the parser on each actual PDF, with a separate output directory per document:

   ```bash
   python /skills/weekly-skill/scripts/parse_pdf.py /input/paper.pdf --out /app/output/paper
   ```

   Replace the input path with the real material path. `--pages 1-4,8` supports targeted checks; default cap is 100 pages and truncation is reported. For longer full-document tasks, process disjoint page ranges, then retain a manifest linking every range. `--ocr --lang eng` attempts Tesseract only on pages without native words. Choose an installed language (`tesseract --list-langs`) rather than guessing one. Mixed image/text pages need region-level review; native words do not prove all content was extracted.

## Review and repair

Start with `document.json` and `review.html`. Physical PDF pages are 1-based; coordinates are PDF points from top left, `[x0, top, x1, bottom]`. Printed page labels remain unknown until read visually. PNG source and overlay paths are in each page record. Original characters retain font size, orientation and coordinates in `pNNNN-characters.json`; literal word evidence is separate. Nothing is silently deleted.

- **Order:** inspect the first page, every distinct layout and all pages relevant to the requested answer. Open original and numbered overlay images. The parser detects persistent whitespace gutters and separates full-width anchors. Check left-column end → right-column start, spanning headings, captions, footnotes and page transitions. Short/irregular layouts may remain in geometric order: correct `order` and `column` in a derived copy and log the old/new order with image evidence. Do not assume top-left sorting alone handles columns. Never join adjacent columns into one sentence. Keep line breaks in verbatim transcription; put any dehyphenated reading text in a separate field.
- **Structure:** label title, authors, affiliations, abstract, section/subsection headings, paragraphs, captions, references, running headers/footers and footnotes from the rendered page. The parser emits line-level blocks, not verified paragraphs or a verified hierarchy. Build hierarchy and paragraph membership from consecutive reviewed block IDs. Repeated top/bottom edge lines are retained verbatim in each page's `marginalia` array (`kind: running_header|running_footer`, `suppressed_from_body: true`, excluded from `reading_sequence`); review them because repeated edge text can still be real content. The parser also reports `structure.references_start_block` when an exact `References`/`Bibliography`/`参考文献` heading line exists; confirm it visually before treating later blocks as bibliography.
- **Tables:** red boxes are *ruled-table candidates* or *caption-anchored borderless table candidates* (`method: caption-anchored borderless columns (gap-based)`, `borderless: true`, `caption_block_id`, `column_bounds`). The borderless detector only fires below a short `Table N` / `表 N` caption when the region forms a consistent multi-row, multi-column grid with real gutters; two-column body prose without such a grid is rejected, and captions inside ruled tables are skipped. Inspect rows, merged cells and all header levels. Export HTML or JSON cells with row/column, rowspan/colspan, page and bbox. The JSON `cells` array is sorted by `(row, col)`; when reading a table row by row, group cells by `row` then `col`, never by array position. Do not flatten multi-level headers into guessed labels; retain blank versus unreadable cells distinctly. No table candidate does **not** mean no table exists. For other borderless tables, inspect the caption area, crop it, and use `pdfplumber` text strategies only inside that region; compare each cell against the crop. For scanned tables, visually transcribe/OCR cells and retain the image. Adjacent-page table fragments are linked only when column count, normalized column boundaries (max deviation ≤ 0.02) and repeated first-row header text all agree; links are always `verified: false` with `continuation_review: cross_page_table_join_requires_review` and appear in `table_continuations` / `continued_by` / `continuation_of`. Keep per-page fragments and confirm the join visually before merging. In the final answer cite each fragment's own physical page and table ID and mark the cross-page join as unverified/requires-review; never present the merged table as a verified single table.
- **Equations:** a formula candidate is a region, not reliable LaTeX. Use original glyph coordinates/fonts to distinguish subscripts and superscripts, and render/crop the full equation plus number. The parser attaches small raised/lowered words to their base line as `scripts` (`role: superscript|subscript`, bbox, size, `confidence: geometry_heuristic`) and inserts `^{...}`/`_{...}` markers in `text_with_scripts`, while the literal base text and character JSON stay unchanged; verify every script visually because the heuristic can misclassify footnote markers or small fonts. Verify minus signs, Greek letters, multiplication, exponents and unit prefixes. Supply exact visible symbols or a faithful image; set `unreadable`/`uncertain` when decoding fails. Do not invent symbols or reconstruct a scientific derivation from context.
- **Figures:** PDFs can contain vector figures without embedded images. Inspect pages/captions; preserve figure and caption bounding boxes, labels and source crops. The `images` array is only embedded-image regions, not a complete figure inventory. This task does not require reproducing scientific plots unless the actual case explicitly requests it. A visual overlay is a parsing audit, not a reproduced experimental result.
- **OCR:** after OCR, inspect all numerical/symbol-bearing text used in the answer. Preserve raw OCR, confidence and corrected text separately. Flag low-confidence words, rotation, low resolution, encoding corruption and image-only regions. Retry only a failed region with a changed setting, at most twice. If OCR software/language is unavailable, use available visual reading and state the coverage limit.

For detailed table, crop and symbol handling, see [references/review.md](references/review.md).

## Extract parameters and answer the actual request

For every requested parameter record its literal label/value, unit, condition (dataset/model/group), and evidence (document hash, physical page, block or table cell, bbox, short quote). Separate `reported`, `derived`, `not_reported`, `unreadable` and `conflicting`. Do not convert units or round in the literal field, and do not copy a unit from a different table, page or row when the source cell or caption has none — record `not_reported` instead. Derived values need their formula, inputs and an independently executed check. Check that train/test splits, baseline versus proposed methods, mean/SD/SE/CI and percentages versus fractions are not conflated.

Search the complete relevant section, table, caption and footnotes before writing `not_reported`; if pages were not read, say `not_verified`. For conflicting values retain both source locations. Do not fill omissions using model knowledge. Keep task answers distinct from the full extraction artifacts.

## Finish within the execution budget

Keep the initial partial output and update it after extraction and after review. The platform budget is 900 seconds and 64 model requests; reserve time for final contract checks. Process pages in batches, inspect representative layouts plus every answer-bearing region, and report which remaining pages/structures have not been visually checked. If the request is full parsing, inventory every page and mark unresolved regions explicitly.

Before completion: reopen final `result.json`; check `case_id`, all requested fields, status/reason, source references, uncertainty and change records. Ensure cited page/block/cell IDs exist and artifact paths resolve. Confirm numeric facts against visible source. Include editable JSON/Markdown/HTML and the source PNG/crop previews. Parser status `extracted_unreviewed` is **not** a completed case. Use the case's requested status vocabulary; any unread requested region requires partial status. Service/software failure, material absence and scientific uncertainty are different causes.

The evaluator supplies its own cases, whiteboard and comparison runs. Never fabricate scores or present local diagnostics as official gain. Submit only this skill and text resources, not prepared case answers.

## Minimal reproducible example

This is a synthetic interface example, **not an official case or scientific result**:

```bash
python scripts/make_example.py /tmp/example.pdf
python scripts/parse_pdf.py /tmp/example.pdf --out /tmp/example-output
```

The example has two columns and a merged table cell. The output contains `document.json`, `document.md`, `review.html`, character/word JSON and original/order PNGs. An illustrative block is `{"id":"p0001-b0001","page":1,"text":"...","bbox":[50,40,300,55],"review_status":"unreviewed"}`; the exact coordinates depend on the actual input. See `references/review.md` for limitations, dependencies and reuse information.


## Executable completion checks (v1.2)

Parser 1.2.0 adds review-required structure candidates on top of the 1.1.0 literal extraction: repeated running headers/footers are separated into `marginalia` (never deleted), `structure.references_start_block` anchors the bibliography, caption-anchored borderless tables are emitted with `borderless: true` and `caption_block_id`, adjacent-page table fragments receive conservative `continued_by` / `continuation_of` links only when header text and normalized column boundaries agree, and formula scripts are recorded in `scripts` + `text_with_scripts`. These are candidates, not verified facts: inspect the preview images, confirm or reject each one, and keep both the original and corrected reading in your work notes. The local `gap_suite.py` fixture in the development repository covers positive and negative controls; it is not an official case.

After reading the actual case, enumerate each requested output in a work checklist. Preserve line-level evidence and build reviewed paragraph/section membership by block IDs, without overwriting raw text. Finish required answers before optional whole-document enrichment. Do not stop at delivering parser intermediates.

For a borderless table, first visually identify its exact region, then run:
`python /skills/weekly-skill/scripts/region_table.py /input/paper.pdf --page 3 --bbox 50 120 550 380 --out /app/output/table-region`
Replace page/bounds with observed coordinates. If columns are wrong, provide `--columns` with observed column boundary x coordinates. Inspect source.png against tables.html; text strategies can introduce separator rows and incorrect spans. Record all corrections with original cell IDs/bboxes. Do not declare automatic table output verified.

Before final response, run:
`python /skills/weekly-skill/scripts/check_contract.py /input/case.json /app/output/result.json`
It supports explicit JSON Schema, including schema/json_schema wrappers. The checker emits status `manual_review_required` and exit 2 for a descriptive contract; this is not a pass. Perform a manual field-by-field checklist against the original wording, noting evidence and unresolved items; a checker refusal must not be treated as success. Do not invent a schema and claim the original contract passed. The checker verifies structure and declared artifact existence, not scientific truth. Verify numeric facts and evidence locations separately.

A parser exit code 2 still leaves diagnostic JSON when possible. Read that JSON instead of chaining all steps with shell && and abandoning final delivery. Always produce a contract-aligned partial/failed result with nonempty cause, attempted methods and unresolved requested regions. Never treat zero native words as an empty scientific result. Check installed OCR language packs and actually run OCR for requested scan content; if unavailable, use permitted installation or visual transcription and explicitly report coverage. Respect the actual runtime budget if it differs from the published 900-second default.
