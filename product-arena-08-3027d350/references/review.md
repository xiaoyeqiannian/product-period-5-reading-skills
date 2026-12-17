# Evidence review and implementation notes

Version: 1.0.0. Python 3.10+. Parser dependency: pdfplumber 0.11.9 (MIT, https://github.com/jsvine/pdfplumber); its pdfminer.six, Pillow and pypdfium2 dependencies are installed by pip. Optional OCR: Tesseract CLI with the correct trained language, https://tesseract-ocr.github.io/. Example generation only: reportlab (`python -m pip install reportlab`). No network calls are made by these scripts; no credentials or personal paths are required.

The implementation clusters words into visual lines, splits large gaps, chooses persistent gutter candidates, and recursively reads column bands separated by spanning lines (up to three/four-column partitions at recursion depth 2). This is a heuristic for mostly horizontal scientific pages. It is not a universal layout model: irregular sidebars, vertical scripts, rotated content, floating elements and short sparse columns require visual repair. All font/symbol details are preserved as raw characters, but their semantic math structure is not automatically solved. No synthetic-example metric establishes general scientific quality.

## Crop a candidate region

Coordinates are PDF points with origin at top left; scale to preview pixels with `pixel_x=x*image_width/page_width`. After rotation, pdfplumber reports coordinates for its rendered orientation; always validate against the preview.

```python
import pdfplumber
with pdfplumber.open('/input/paper.pdf') as doc:
    page = doc.pages[2]  # physical PDF page 3
    crop = page.crop((50, 120, 550, 380))  # replace by observed bounds
    crop.to_image(resolution=200).save('/app/output/region.png')
    print(crop.extract_text())
    print(crop.extract_tables({'vertical_strategy':'text',
                              'horizontal_strategy':'text'}))
```

These are candidate extractions. Text strategies applied to a whole two-column page often mistake prose for a table. For a borderless table, infer column boundaries from reviewed headings, supply explicit boundaries or assign words by their centers, and confirm every row. Preserve multi-line cells. Empty cell text is an observed empty cell, not `0`. A missing cell boundary is unresolved, not an invented merged cell. A repeated header alone is insufficient to join two tables.

## Equation and symbol fidelity

`pNNNN-characters.json` retains original text and baseline-related top/bottom/font/size information. Inspect smaller glyphs above/below adjacent normal-size glyphs for super/subscript; do not infer math from plain flattened text alone. Separate source text, a verified normalized transcription, and a source crop. Normalization changes must state the replaced characters, source IDs and reason. Ligature expansion is disabled in the parser to retain literal extraction. Replacement glyphs and `(cid:N)` are warnings rather than readable characters. For symbol-bearing claims, an OCR confidence score cannot substitute for visual comparison.

## Failure and fallback

Missing input, encrypted PDF without a supplied password, invalid PDF, missing libraries and invalid page selections return code 2 with a failure JSON. A page-level error preserves other pages and reports a partial document. Zero text triggers a scan/blank warning; optional OCR is bounded to 90 seconds per page and never silently labels OCR as native. For many scan pages, use short page batches to fit the overall budget. A nonzero return code is not permission to delete evidence.

If pdfplumber is unavailable and cannot be installed, use installed Poppler:

```bash
pdfinfo /input/paper.pdf
pdftotext -bbox-layout /input/paper.pdf /app/work/words.html
pdftotext -layout /input/paper.pdf /app/work/layout.txt
pdftoppm -f 1 -l 3 -scale-to 1600 -png /input/paper.pdf /app/output/page
```

Use the word coordinates and visible pages to reconstruct the required regions. This fallback is manual review, not equivalent to successful script execution. Report absent table/formula structure. A missing executable is a software limitation. Absence of text on a scanned page is a material/recognition limitation.

## Output conventions

`document.json` is the machine extraction intermediate, not the official result contract. It contains input hash, pages with blocks/table cells/image regions, source files, uncertainty and reversible changes. `document.md` exposes literal line blocks with IDs. Tables are additionally serialized as HTML to preserve spans. `review.html` compares original and overlay PNGs beside the extracted content. Every candidate is `unreviewed` until you record the review. Repeated edge text is moved into `marginalia_candidate` but retained. No line, caption or footnote is deleted merely for looking repetitive.

For a case result, preserve the provided `output_contract` exactly; use allowed extra fields or linked artifacts for additional evidence. Example parameter record (illustrative only):

```json
{"name":"temperature","literal_value":"298","unit":"K","condition":"sample A","status":"reported","source":{"file":"paper.pdf","page":3,"block_id":"p0003-b0012","bbox":[50,120,260,136],"quote":"temperature of 298 K"}}
```

## Reuse

Original scripts and instructions in this package are released under the MIT license in `LICENSE`. Third-party packages retain their own licenses. Maintain by rerunning the synthetic example and document-specific extraction checks before changing tolerances. There are no official test answers, hidden cases or benchmark scores in this package.
