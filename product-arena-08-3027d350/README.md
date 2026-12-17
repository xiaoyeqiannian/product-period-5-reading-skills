# Evidence PDF Reader (v1.2.0)

A traceable scientific-PDF parsing Skill for Agent use. It extracts literal text,
reading order, table cells, equations, figures and page evidence, then asks the
Agent to review and repair the machine candidates before answering the case.

## What it does

- **Literal extraction with evidence:** every block keeps its physical page, bbox
  and reading order; raw characters (font, size, coordinates) and word evidence
  are written per page. Nothing is silently deleted.
- **Reading order:** persistent whitespace gutters separate columns; full-width
  anchors (titles, captions, tables) delimit column bands.
- **Running headers/footers:** repeated top/bottom edge lines are classified as
  `running_header` / `running_footer`, kept verbatim in `marginalia`, and removed
  from `reading_sequence`.
- **Tables:** ruled tables come from pdfplumber's line intersections. A
  conservative caption-anchored detector also recovers borderless tables below a
  short `Table N` / `表 N` caption when the region forms a consistent multi-row,
  multi-column grid with real gutters; two-column body prose is rejected.
- **Cross-page table continuation:** adjacent-page fragments are linked only when
  column count, normalized column boundaries (max deviation ≤ 0.02) and repeated
  header row text all agree. Links stay `verified: false` and carry
  `cross_page_table_join_requires_review`.
- **Equations and special characters:** small raised/lowered words are attached to
  their base line as `scripts` (`superscript` / `subscript`) with `text_with_scripts`
  using `^{...}` / `_{...}` markers, while literal text and character JSON remain
  unchanged. Symbol fonts and encoding suspects are flagged.
- **Scans:** `--ocr --lang <lang>` attempts Tesseract on pages without native
  words; mixed image/text pages carry explicit warnings and require visual review.

## Installation

Requires Python ≥ 3.10 and the pinned dependencies in `requirements.txt`
(`pdfplumber==0.11.9`, `jsonschema`). `reportlab` is optional, only for
`scripts/make_example.py`.

```bash
python -m pip install -r requirements.txt
```

The platform installs this Skill at `/skills/weekly-skill`; in a local checkout
replace that path with this directory.

## Usage

```bash
# Parse one PDF into its own output directory
python /skills/weekly-skill/scripts/parse_pdf.py /input/paper.pdf --out /app/output/paper

# Targeted pages, or OCR for image-only pages
python /skills/weekly-skill/scripts/parse_pdf.py /input/paper.pdf --out /app/output/paper --pages 1-4,8
python /skills/weekly-skill/scripts/parse_pdf.py /input/scan.pdf --out /app/output/scan --ocr --lang eng

# Manual region table (borderless/scanned table crop)
python /skills/weekly-skill/scripts/region_table.py /input/paper.pdf --page 3 --bbox 50 120 550 380 --out /app/output/table-region

# Minimal synthetic example (not an official case)
python /skills/weekly-skill/scripts/make_example.py /tmp/example.pdf
python /skills/weekly-skill/scripts/parse_pdf.py /tmp/example.pdf --out /tmp/example-output

# Check the final result.json against the case contract
python /skills/weekly-skill/scripts/check_contract.py /input/case.json /app/output/result.json
```

## Inputs and outputs

- Input: a PDF path plus the case's `case.json`, `task.md` and optional
  `environment/resources.yaml`.
- Parser outputs in `--out`: `document.json` (pages, blocks, tables, images,
  warnings, `structure`, `marginalia`, `table_continuations`), `document.md`,
  `review.html`, per-page `pNNNN-characters.json` / `pNNNN-words.json`, and
  optional `pNNNN-original.png` / `pNNNN-order.png` previews.
- Case output: `/app/output/result.json` must preserve `case_id` and every field
  of the original `output_contract`; the parser's `document.json` is evidence, not
  the answer.

## Layout

```
SKILL.md                 instructions and review workflow
README.md                this file
SUBMISSION.md            task/work/effect summary
GITHUB_URL.txt           public repository link and entry file
requirements.txt         pinned dependencies
references/review.md     detailed table, crop and symbol handling notes
scripts/parse_pdf.py     main parser (1.2.0)
scripts/region_table.py  manual region table extraction
scripts/check_contract.py result.json contract checker
scripts/make_example.py  synthetic example generator
```

## Scope, limitations and maintenance

- Candidate structure is not verified science: titles, headings, paragraphs,
  tables, equation scripts and continuation links must be reviewed against the
  rendered page or crops. The parser does not promise automatic formula
  understanding, complete figure inventory or end-to-end OCR accuracy.
- The borderless detector only fires on short `Table N` / `表 N` captions; tables
  without a caption or with multi-line cells still need manual `region_table.py`
  extraction or visual transcription.
- Cross-page links are conservative suggestions, never merged automatically.
- Script attachment is a geometry heuristic; footnote markers and small-font text
  can be misclassified, so confirm every script visually.
- Repeated edge text is preserved in `marginalia` rather than discarded; a repeated
  edge line can still be real content.
- Maintenance: bump `VERSION` in `scripts/parse_pdf.py` and `SKILL.md` together,
  re-run the synthetic gap suite and the layout controls before publishing.
