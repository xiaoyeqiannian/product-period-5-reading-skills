# Usage, method and handoff guide

## What this skill is for

`compare-research-papers` turns a set of research papers on a shared question
into a **source-traceable common-field comparison matrix**, explicit
comparability decisions for task, metric, units, material, pollutant and
budget, and an evidence-linked synthesis that states conflicts, missing data
and uncertainty. It is intended for 2-10 papers (and also works for one paper
as a partial extraction), including JSON/text corpora, Markdown and PDFs
parsed with the runtime's available readers.

## Runtime inputs and outputs

- Input: `/input/case.json`, `/input/task.md`,
  `/input/comparison-workorder.json`, corpus documents under `/input`
  (search recursively), and `environment/resources.yaml` when present.
- Work directory: `/app/work` for scratch ledgers, script inputs/outputs and
  early checkpoints.
- Required final result: `/app/output/result.json` containing every original
  `output_contract` field and the real `case_id`, plus honest `status`,
  sources, uncertainty and change records. Editable Office/slide/diagram
  outputs need real rendered previews when the contract asks for them.
- Skill installation path during evaluation: `/skills/weekly-skill`
  (`SKILL.md`, `references/`, `scripts/`). No network dependency is required;
  all scripts use Python 3 standard library only.

## Step-by-step invocation

1. Inventory the input and save an early partial result:

   ```bash
   cd /skills/weekly-skill
   python3 scripts/survey_corpus.py /input > /app/work/inventory.json
   mkdir -p /app/output /app/work
   ```

   For a single paper or non-standard shape, write the inventory by hand and
   keep the same `documents` / `inventory` / `warnings` shape. For PDFs, scan
   `warnings` and use the available PDF/figure readers on the actual files;
   record page/paragraph locators and `unreadable` status where needed.

2. Extract one matrix row per document (and per distinct experiment) using
   `references/fields.md` and `references/claim.md`. Save
   `/app/work/matrix.json` and an early `/app/output/result.json` while
   extracting.

3. Resolve counts and study overlap when participant counts are compared:

   ```bash
   python3 scripts/count.py < /app/work/arms.json > /app/work/counts.json
   ```

   Input shape:

   ```json
   {"rows": [["docA", "S1", {"control": 40, "treated": 40}]],
    "disjoint": true,
    "overlaps": [{"studies": ["S1", "S2"], "count": 12}]}
   ```

   `disjoint: true` means listed study-arm groups are mutually exclusive. Use
   `overlaps` for known shared participants (include higher-order subset
   intersections if three or more studies overlap). If identities or overlap
   are unknown, `people` is `null` and `issues` says why; preserve that null.
   Repeated reports with the same count are counted once, conflicting counts
   produce `conflict`, and missing counts produce `missing`.

4. Compare two aligned point estimates when useful:

   ```bash
   python3 scripts/compare.py < /app/work/pair.json > /app/work/compare.json
   ```

   Input shape and behavior are in `references/fields.md`. The output keeps
   `input`, `winner` (`A`, `B`, `tie`, `not_comparable`, `undetermined`),
   `aligned`, `formula` and `reason`. F1 aliases are normalized; unknown
   averaging returns `undetermined`, known differing averaging returns
   `not_comparable`; reverse-coded scales use decimal arithmetic and reject
   missing/invalid ranges. Descriptions only: no significance or causality.

5. Audit each synthesis claim:

   ```bash
   python3 scripts/audit.py < /app/work/claim.json > /app/work/audit.json
   ```

   Required shape is in `references/fields.md`. The audit returns
   `{"valid": bool, "issues": [...], "warnings": [...]}`. Fix every issue
   (or explain in `limitations` why it cannot be fixed), then manually verify
   quote semantics, study identity, population qualifiers and independence.
   `valid=true` does not prove those semantic checks. Supply `inventory` so a
   whole omitted document is caught.

6. Validate the result and finalize:

   ```bash
   python3 scripts/validate_result.py /app/output/result.json /input/case.json
   ```

   Fix any hard issue (`valid=false`), review warnings, and ensure the
   runtime contract fields are complete. Write `/app/output/comparison.md`
   when no schema provides the narrative deliverable. Update `change_log`
   each time you add or correct fields.

## Method notes and limitations

- Comparability is three-valued: positive evidence (`comparable`), known
  mismatch (`not_comparable`), missing essentials (`undetermined`). Never
  infer comparability from missing fields; never rank across uncertain
  conditions.
- Pooling is separate from comparison: it also requires independent
  contributions, appropriate weights, uncertainty data and justified
  assumptions. Show inputs, method, interval and sensitivity or report a
  matched-subgroup contrast and what cannot be inferred.
- Numbers are preserved with their original unit, precision, sign,
  denominator and uncertainty. Normalization records the raw value and
  formula. Missing is never zero; non-significance is not conflict.
- PDFs, figures, scanned tables and ambiguous labels may be unreadable or
  need a different reader. Record the affected source, fields and exact
  manual review location rather than filling guesses.
- Conflicting versions, duplicate reports, shared cohorts, updated
  corrections and unrelated documents must remain visible in `limitations`
  and `uncertainties`.
- The deterministic scripts cover arithmetic and structure only. Semantic
  reading of the actual papers remains the agent's responsibility.

## Failure handling

- Empty/malformed JSON input to `count.py` raises an error with the expected
  shape; fix the input in `/app/work` rather than editing the script.
- `compare.py` returns `undetermined`/`not_comparable` instead of guessing
  when averaging, direction, scale, range or values are missing/invalid.
- `audit.py` lists concrete issues (`quote`, `role`, `inventory`, `omitted`,
  `discrepancies`, `duplicate discrepancies`, `population`, `scope`). Fix
  quotes/codes using original passages, re-extract the register independently,
  or disclose unresolvable issues.
- If a source cannot be read, mark it `unreadable` in the matrix and
  `result.json`, save a partial deliverable and name the manual review
  location; do not invent values.
- If time is short, save a partial `result.json` with all known fields and
  explicit missing/unresolved entries; never leave the output directory
  empty.

## Version and self-check

- Version: 2026-12 (v2), Python 3 standard library only.
- Files: `SKILL.md`; `references/fields.md` (field dictionary),
  `references/claim.md` (claim/report template), `references/checklist.md`
  (self-check scoring table), `references/minimal-example.md` (synthetic
  example), `references/result-template.json` (fallback result shape);
  `scripts/survey_corpus.py`, `count.py`, `compare.py`, `audit.py`,
  `validate_result.py`.
- Run the synthetic example in `references/minimal-example.md` after copying
  the skill to verify paths and the five scripts work before relying on it.
- Listing of all files is available with `find /skills/weekly-skill -type f`.
