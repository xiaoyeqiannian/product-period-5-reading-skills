# Claim and evidence decisions

## Atomicity is a semantic test

Ask: could one part be true and the other false, under the same conditions? If yes, usually split. Preserve a single comparison and its comparator. Do not split away causally essential conditions or transform a joint interaction into two independent effects. Shared methods/definitions can support multiple claims through separate context spans. Keep one claim per requested relation, not one per sentence or comma.

For “X reduced A and B in mice at day 7,” make two claims and repeat species/time. For “X and Y together reduced A, whereas either alone did not,” retain the combination as a compound intervention; do not say X alone reduced A. For “A correlated with B and might cause C,” separate the observed association from the explicitly hypothetical causal statement. Relation direction must follow the source, not the order of mention.

## Minimal sufficient evidence

Start with the shortest result span that contains the subject, relation and outcome. Add only spans necessary to resolve pronouns, define groups, supply conditions, describe units or identify the measurement. Remove each span mentally: if the interpretation becomes ambiguous or loses a qualifier, keep it. A numerical table result needs row label, column header, units, footnotes and relevant group definitions; preserve each location. A caption alone may describe an experiment without supporting its result.

Do not claim a citation supports an assertion just because it shares terms. Explicitly compare (subject, relation, object, direction, polarity, system, comparator, time, modality). Name discrepancies. Do not rewrite a quote to match a claim. If text extraction merges columns, inspect the rendered page and use reviewed page/region evidence; record transcription limitations. A normalized-whitespace match is a location aid, not license to change mathematical symbols, minus signs, decimal points or chemical formulae.

## Evidence and scientific scope

Distinguish direct reported findings, author interpretation, model inference, background/cited findings, and proposed future work. Report them at their original epistemic level. A model's mechanistic inference is not a new experiment. A statistical association, predictive relationship or temporal sequence alone does not establish causation. Causal wording needs a suitable design plus the source's claimed interpretation; still preserve the population and intervention conditions.

“No statistically significant difference” means non-detection under the reported design. It does not mean equivalence, no effect, or evidence of zero. Preserve effect sizes, intervals, sample counts and units as reported, including missing information. Do not infer numerical values from a plot by eye without recording digitization and uncertainty. Do not attach an invented p-value or confidence interval to a qualitative claim.

Distinguish contradiction from absence. A search failure is `insufficient` unless an appropriately bounded review supports `not_reported`. Distinguish separate studies, subgroups, endpoints and versions before labeling results conflicting. Retain genuine conflicting evidence, including limitations/corrections. If the task only permits supplied sources, do not resolve conflicts with unrelated web material.

## Deduplicate conservatively

Merge only equivalent subject/predicate/object, polarity, epistemic status, qualifiers, measurement context and source version. Add evidence links rather than throwing away source attribution. Do not merge different conditions, doses, effect measures, species, timepoints or conflicting results. Do not collapse reported hypothesis and observed result. Stable local IDs refer to reviewed records, not equivalence classes of all future scientific claims.

## Failure modes

- Missing/inaccessible paper: state exactly what was received; do not manufacture text or metadata from its title.
- Scanned or corrupted page: keep accessible results, identify affected pages, retain OCR/rendering evidence if used.
- Ambiguous duplicate quote: use context and page index; retain ambiguity if unresolved.
- Unknown entity ID or source year: null plus uncertainty; no guessed identity.
- Evidence crosses sources/figures: retain multiple locators and explain the inference; do not pretend it is direct text evidence.
- Missing requested field: preserve it using the contract's missing-value representation and explain why.
- Validation failure: keep a readable partial artifact, correct the actual issue, and report remaining errors.

## Method provenance and limits

The four-graph organization follows the community [Nanopublication Guidelines](https://nanopub.net/guidelines/working_draft/) and [nanopub-py's explanation of nanopublications](https://github.com/Nanopublication/nanopub-py/blob/main/docs/getting-started/what-are-nanopubs.md), consulted 2026-11-04. This package does not claim endorsement or a new RDF standard. It uses standard RDF reification and Web Annotation selectors for local, qualified records. UTF-8 JSON/JSONL are the default agent interfaces; TriG is an interoperable optional view, not a requirement to publish to a server.

Original contributions in this package are the decision procedure, strict quote offsets plus source hashes, ambiguity-preserving locator with explicit chosen/rejected selection, deterministic line-number/medium/role checks, explicit non-detection handling, and condition-preserving export with record-level review scope and content/publication identifier separation. Their implementation is reproducible via `scripts/selfcheck.py`; that check proves only local interface invariants, not platform performance. Improvement over a baseline is unmeasured until the platform runs its controlled evaluation. Quote checking cannot prove semantic entailment, atomicity, OCR accuracy, bibliographic truth or general scientific validity. These remain explicit agent review duties.

## Deterministic check boundaries

`scripts/nanopub.py check --verify-files` re-reads indexed sources and recomputes the extraction text hash and quote coordinates; it rejects altered quotes, wrong prefix/suffix, wrong `line_start`/`line_end`, invalid offsets/pages, missing/extra evidence roles, `supported` with a retained contradiction, and `contradicted` with support but no adjudication note. It warns on missing metadata, OCR-derived sources still labelled `text`, multiple spans without per-span explanations, `conflicting` without a conflict note, and `not_reported` notes that name no inspected source. These checks are deterministic and reproducible, but semantic entailment, atomicity, relationship direction and scientific truth still require agent/human review. `scripts/selfcheck.py` runs one synthetic positive record and negative mutations that test each check; it is a regression harness, not a benchmark against the platform's fixed cases.
