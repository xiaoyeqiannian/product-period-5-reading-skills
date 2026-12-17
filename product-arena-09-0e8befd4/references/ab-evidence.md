# Local synthetic A/B evidence (not an official score)

This file records a small local comparison run on **2026-12-17** with two DSH subagents on the same synthetic case. It measures simple deterministic properties of the produced records; it is **not** the platform's controlled evaluation, does **not** predict an official human-review score, and must not be cited as one. The platform's fixed cases and baseline Agent run remain authoritative.

## Case used

A 10-line synthetic excerpt invented solely for this check (no real paper, no real data):

```text
# Synthetic Reading Case for Local A/B (not a real paper)

## Abstract
In a synthetic greenhouse trial of 60 tomato plants, treatment T increased fruit yield by 12% at 21 days compared with untreated controls (p = 0.03). Treatment T did not significantly change leaf count (p = 0.42).

## Results
At 21 days, treatment T increased fruit yield by 12% (95% CI 4%-20%) relative to controls in the 60-plant trial. Leaf count did not differ significantly between groups (mean difference 0.4 leaves, p = 0.42). The authors state that these results do not establish a mechanism. They hypothesize that T may increase root length; root length was not measured in this trial.

## Correction
A correction published with the same trial reports that the fruit yield increase was 8%, not 12%, for the same sample and time point. The corrected confidence interval was 2%-14%.
```

## Arms

- **Baseline arm**: one DSH subagent received the same task requirements (extract key scientific claims into `result.json`, each claim with atomic assertion, subject/predicate/object, verbatim quote plus page/line location, review status, confidence, review notes, and top-level uncertainty) and was told to work directly without loading any skill package.
- **Skill arm**: one DSH subagent received the same task requirements, plus was told to read and follow this package's `SKILL.md`, adapting its `/skills/weekly-skill`, `/app/work` and `/app/output` paths to local scratch directories. It used the bundled `nanopub.py index/locate/check/export` helpers.

Both subagents ran concurrently on the same machine/model family and wrote their outputs without the other arm's visibility. Full artifacts stay outside the submitted package at `attempts/att-646eed57e2/run/ab/` in the work directory (`case.md`, `baseline/result.json`, `skill/out/result.json`, `skill/out/claims.json`, `eval/evaluate.py`, `eval/evaluation.json`).

## Measured results

| Deterministic property | Baseline | Skill | Notes |
|---|---:|---:|---|
| Claims extracted | 7 | 6 | Both covered all 4 planted target facts (yield effect, leaf non-significance, unmeasured root-length hypothesis, correction discrepancy) |
| Atomic-claim heuristic (assertion ≤260 chars, no merged yield+leaf claim) | 7/7 | 6/6 | Heuristic only; semantic atomicity still needs review |
| Exact verbatim evidence quotes | 9/9 | 12/12 | Checked as exact substrings of the case text |
| Evidence line ranges correct | 9/9 | 12/12 | Recomputed from offsets and compared to reported `line_start`/`line_end` |
| Canonical record schema conformance (enum status, structured subject/object and confidence, list review notes, evidence role/medium, per-span explanation) | 0/7 | 6/6 | Baseline used ad hoc fields (`superseded`/`verified`/`unverified`, numeric confidence, string subject/object/notes) outside the documented schema |
| Evidence role labels from `support`/`contradiction`/`context` | 0/9 | 12/12 | Baseline had no role field |
| Evidence `medium` valid | 9/9 default | 12/12 explicit | Default `text` counted for baseline |
| Claims with explanation on every span | 0/7 | 6/6 | Includes 5/5 multi-span claims fully explained |
| Conflict acknowledged (12% vs 8% correction) | Yes | Yes | Baseline marked original 12% as `superseded`; Skill marked it `contradicted` with both support and contradiction spans and retained the explanation |
| Deterministic helper validation | Not run (no canonical record) | `check --verify-files` exit 0, valid=true, 0 errors, 1 expected unreported-metadata warning | Skill also produced `claims.jsonl`, `record-summary.json`, `nanopublications.trig` |
| Approximate wall time to `result.json` | ~12 s | ~102 s | From start marker to output mtime, parallel run; Skill read docs, indexed/located, built, checked and exported. Not an instrumented efficiency benchmark; a tiny case includes fixed overhead |

## Interpretation and limits

1. On this very small synthetic case, the plain agent already extracted substantive claims, including the correction discrepancy, with 100% exact quotes and correct line numbers. The measured advantage of the Skill arm here is **machine-checkable record consistency** (allowed statuses, structured evidence roles/media/explanations, validated exact locations, canonical schema, deterministic exports), not higher fact coverage.
2. The Skill arm also spent roughly 90 extra seconds on this trivial input because it read the package, indexed the source, ran locate/check/export and built the canonical record. Any efficiency benefit on realistic papers is unmeasured; the extra local checks are the expected cost of the stronger verification chain.
3. `references/method.md` and `SKILL.md` still require agent/human semantic review for entailment, atomicity and scientific truth. Passing the deterministic checks does not prove those properties, and a local synthetic comparison cannot establish an official score or baseline improvement.
4. Reproduce locally from the work directory: `python3 -B attempts/att-646eed57e2/run/ab/eval/evaluate.py`. The separate helper regression is `python3 -B attempts/att-646eed57e2/candidate/scripts/selfcheck.py` (29/29 checks passed on the packaged version at this run).
