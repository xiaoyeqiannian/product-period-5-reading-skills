# Self-check and scoring checklist

Use this table before finalizing `/app/output/result.json`. It mirrors the
published scoring dimensions and the four quality questions in the challenge
statement; it is a self-check aid, not an official rubric or score.

## Published dimensions (100 points + up to 5 GitHub link)

| Dimension | Points | What to verify in the output |
|---|---:|---|
| Actual effect — task completion | 15 | All requested documents and dimensions covered; one row per document/experiment; answer directly addresses the question |
| Actual effect — correctness | 15 | Values match cited passages; units, datasets, metrics, averaging, direction and signs preserved; missing is not zero; conflicts not misread |
| Actual effect — completeness | 5 | Field groups covered: object, data, method, conditions, metric, conclusion, limitation; all six gates present |
| Actual effect — verifiability | 5 | Every cell and claim has `source_document_id`, `paragraph_id` and exact quote; arithmetic and conversion reproducible |
| Usage gain — quality | 15 | Same papers/fields compared under a common definition; explicit alignment prevents misleading ranking |
| Usage gain — efficiency | 5 | Inventory, count/compare/audit scripts reduce manual rework; output records ledger and counts |
| Usage gain — verifiability | 5 | Fair comparison records (same documents, definitions, scope) and reproducible counts/gates |
| Innovation — new capability | 5 | Two-level report/study identity, shared-control/overlap handling, six-gate alignment, conflict attribution |
| Innovation — method | 5 | Field dictionary + extraction order + deterministic checks + provenance ledger |
| Innovation — evidence | 5 | Synthetic/worked examples and local check outputs; boundaries stated; no fabricated official score |
| Reliability — invocation | 3 | `SKILL.md` frontmatter valid; trigger description clear; scripts run with Python 3 stdlib |
| Reliability — stability | 4 | Handles different topics/lengths/formats; absent values remain null; repeated inputs produce stable field semantics |
| Reliability — exceptions | 3 | PDF/parse failure, unreadable figures, unrelated docs, multiple versions, unresolved conflicts and partial results explicitly handled |
| Ecosystem — documentation | 3 | Usage, dependencies, field dictionary, checklist, example, scope, limitations, maintenance/version info present |
| Ecosystem — reuse | 4 | Skill, dictionary, scripts and output template usable on another paper set without author files |
| Ecosystem — sharing | 3 | Public GitHub directory with same files and examples; no secrets |
| GitHub public link | 5 | `GITHUB_URL.txt` first line opens publicly without login and points to this work; second line names `SKILL.md` |

## Gate and evidence checks

- [ ] `case_id` equals the input `case_id` (not `runtime-assigned` or a
  template placeholder).
- [ ] Every top-level field of `output_contract` is present with the required
  type/status values and output path; extra useful fields are merged, not
  substituted.
- [ ] Overall `status` is honest (`success`, `partial`, `undetermined`,
  `refusal` or the contract's allowed values), with reasons for partial or
  undetermined results.
- [ ] Every document in the supplied corpus appears in the matrix/inventory,
  including unreadable or unrelated documents and repeated reports.
- [ ] Document count and independent study count are separate; shared
  cohorts/arms/repeated visits/folds are not double counted; missing and
  conflicting denominators are preserved.
- [ ] Each pair decision covers **task, metric, units, material, pollutant,
  budget** plus workorder conditions, with both cited values, decision and
  rationale. Known mismatches are not hidden behind missing fields.
- [ ] No pooling across unlike datasets, dyes, materials, metrics, units,
  budgets or uncertain conditions; any pooling shows inputs, method,
  interval and sensitivity.
- [ ] Consistent / partly consistent / conflicting / undetermined evidence
  are distinguished; counterexamples, missing alternatives and unresolved
  discrepancies are stated with locators.
- [ ] Quotes are exact substrings with sign, precision and population
  qualifiers; the quote actually entails the extracted cell and claim.
- [ ] Study identity, subgroup selection and independence were manually
  re-checked after `audit.py` returned `valid=true`.
- [ ] `compare.py`/`count.py` outputs are attached or summarized; no
  significance, causality or superiority is inferred from a point estimate.
- [ ] `validate_result.py` returns `valid=true`; `change_log` records what
  changed; `limitations` and `uncertainties` name the remaining gaps.
- [ ] Submission package contains only UTF-8 text files, at most 50 files,
  each under 500 KB and under 2 MB total, no symlinks or binary documents.
- [ ] `GITHUB_URL.txt` points to the public copy that matches this submission
  byte for byte; `SUBMISSION.md` contains no credentials or API keys.
