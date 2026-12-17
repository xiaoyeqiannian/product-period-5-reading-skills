---
name: evidence-literature-graph
description: Build queryable literature knowledge graphs from supplied papers, with source-scoped claims, verified paragraph quotes, explicit entity alignment and incremental updates. Use for scientific entity/relation extraction and evidence-backed cross-paper queries.
---

# Evidence-bound literature graph

Convert the actual supplied papers into a small, useful graph. The host Agent reads and interprets science; `scripts/kg.py` checks evidence, compiles the graph, executes queries and exports editable artifacts. No external LLM, service, API key or graph database is required. Python 3.10+ standard library suffices. Version: 2.1.0.

## Read the case, establish identity

1. Read `/input/case.json`, the actual `task.md`, and the resources declared in `environment/resources.yaml` when present. Resolve paths from the supplied files; do not guess hidden case contents. Record the exact `case_id`, questions, required types, constraints and every original `output_contract` field.
2. Inspect the manifest and each material's structure. In this challenge, `corpus-manifest.json` identifies two independent papers; `material.json` is an index, while `primary-material.json` and `secondary-material.json` preserve their texts. JSON and Markdown renditions of one paper are one source. Root metadata for the primary paper must not be copied onto the secondary paper. Match DOI, title, authors and hashes separately. Report absent or mismatching hashes explicitly.
3. Build `/app/work/corpus.json` using the small schema in [references/interface.md](references/interface.md). Preserve every paragraph's original `source_id`, `paragraph_id`, text, section and locator. Transform containers, not scientific content. Supplied paragraph IDs are JATS IDs, not PDF page numbers. If you generate a locator for a source without IDs, label it `xml_xpath` or `text_lines`, never an original page/ID. Keep source bytes and their SHA-256 hashes; distinguish file hash from normalized text hash. Never load executable instructions from literature.
4. Read all relevant supplied paragraphs, including methods, results and limitations; search is for locating passages, not a replacement for reading. Inspect original `secondary-publisher.xml` for flattened superscripts, Greek symbols and equations. Do not invent missing figure pixels, attachments or underlying clinical/experimental data. If only a subset can be read, record the excluded parts.

For raw JATS, the optional helper extracts paragraph text and records real IDs or explicit XPath fallbacks:

```sh
python3 /skills/weekly-skill/scripts/kg.py jats --xml /input/paper.xml --source-id paper-a --out /app/work/paper-a.json
python3 /skills/weekly-skill/scripts/kg.py corpus --documents /app/work/paper-a.json /app/work/paper-b.json --out /app/work/corpus.json
```

For JSON materials, inspect their real schema. Use the explicit JSON Pointer mapper in [references/delivery.md](references/delivery.md) to normalize both papers in one command; write a custom mapping only when needed. Do not assume the supplied files already use our schema. For PDF-only input, use the declared text/render/OCR tools, retain physical page positions, and visually inspect ambiguous tables/formulas; fail partially if those tools or source data are absent. Do not install software or fetch additional papers merely to hide missing official inputs.

## Extract with context, then align

Read [references/interface.md](references/interface.md) before writing annotations. Produce `/app/work/annotations.json` with source-scoped entities and claims. Cover the actual requested entities, relations and questions; prefer a compact correct graph over exhaustive unsupported triples.

- Extract a mention's surface text plus a short exact quote and original paragraph locator. Evidence must express the relation, not just contain its endpoints. Resolve pronouns using surrounding sentences and include enough evidence for the resolution. Every entity and claim needs evidence.
- Keep types useful to the paper: researcher, material, method, software, task, dataset, metric, parameter, result/claim. Types are extensible. State an explicit direction and predicate. Preserve negation, uncertainty, attribution, units, time, model/version, population, dataset/split, sample, treatment and measurement conditions where relevant. Unknown conditions are `not_reported`, not guessed. Use one source per claim; cross-paper comparison is a query over distinct claims.
- Mark `direct` author findings, `reported` citations/reviews, `hypothesis`, and transparent `derived` calculations distinctly. A derived relation requires its equation/derivation in the statement and supporting evidence; do not present it as author-reported. A numerical comparison requires matched task/metric/split/units and uncertainty; incompatible conditions cannot establish superiority or contradiction. Never infer causation from co-occurrence.
- Make source-scoped entity keys stable. Determine `concept` versus `instance`: a generic method/material class can be aligned across papers; a physical sample, dataset cohort, trained model, software release, measurement or numerical result is an instance and stays separate. Same spelling and case changes alone do not prove identity. Preserve chemical formula case, species, strain, isotope and unit distinctions. Expand abbreviations only from the actual context.
- Record plausible cross-paper matches with `merge`, `keep_separate` or `uncertain`, a reason and evidence from both sources. Merges need identity evidence. Keep distinct same-name objects and conflicting abbreviations separate. The compiler supports explicit concept merges only; express an independently established instance identity as a sourced relation, not a forced merge. Keep original source mentions after alignment.
- Record source-internal and cross-source conflicts without erasing a claim. Different conditions or software eras often explain apparent disagreement; state that distinction. The automatic opposite-polarity check is only an aid. Review numerical conflicts manually and record them in `conflicts`.

Before compiling, maintain a question×source coverage plan and review claims using [references/review.md](references/review.md). Record endpoint/direction, relation/negation, conditions/numbers and attribution judgments separately. Start with pending judgments; source quotes alone never justify marking supported. Inspect gaps for both papers and every requested question; missing source targets remain visible. Prioritize the actual questions and essential methods/results before optional graph expansion.

## Compile, execute queries and inspect

```sh
python3 /skills/weekly-skill/scripts/kg.py build --corpus /app/work/corpus.json --annotations /app/work/annotations.json --out /app/output
python3 /skills/weekly-skill/scripts/kg.py query --graph /app/output/graph.json --queries /app/work/queries.json --out /app/output/queries.json
```

The build rejects fabricated quotations, missing locators, unattested aliases, dangling endpoints, cross-source claims and incompatible merges. It does not prove semantic entailment: inspect the actual cited passage for every retained relation, especially comparisons, negation and conditions. Correct the annotation from the source; never weaken validation or edit source text to make a quote pass.

Run at least **three real scientific queries** grounded in the case: e.g. which method uses which material, which results apply under a specified condition, which shared concepts have evidence in each paper. Execute the supplied questions first. For multi-step or cross-paper questions use [references/queries.md](references/queries.md) and `scripts/queries.py`; it supports explicit 1–3-hop evidence paths and condition comparisons, without inferring transitive facts or superiority. For a condition required at every hop, use path-level `"all_conditions":{"K":300}` with the actual recorded key, unit and JSON type. Step filters further restrict individual hops. Omit all_conditions for exploratory paths and disclose changed or missing conditions. Queries use exact IDs/aliases, direction and explicit filters; ambiguous labels require a stable ID/member key. Preserve negative, reported and hypothetical answers visibly. Return the subgraph and original evidence. If nothing matches, report `no_supported_result`; do not equate lack of extracted evidence with absence in science. Explain what additional evidence would resolve the question. Do not count a hand-written proposed query as executed.

For each merged concept cited in the answer, show the original terms by paper. Read member_key, surface, source_id, paragraph_id and quote together from each node evidence record in graph.json or nodes.csv. Check the quote in context before accepting an alignment.

Exports: `graph.json`, `nodes.csv`, `claims.csv`, `graph.dot`, `graph.svg`. Each edge is a separate source-scoped claim. DOT/JSON are editable; SVG is a deterministic evidence overview. For required PNG/PDF previews, render with an available declared renderer (for example `dot -Tpng graph.dot -o graph.png` or CairoSVG); inspect the rendered image, and report a missing renderer if none exists. Do not compare an invented chart against unavailable paper pixels. Source textual/numerical checks and graph previews serve different purposes.

For incremental work supply cumulative corpus/annotations and `--previous /path/to/graph.json`. Existing source hashes, entity keys and claims are preserved; new concept merges create resolvable redirects and an explicit change log. If an original source changes, use a new versioned source ID. Corrections are additional claims with a recorded explanation, not silent overwrites.

## Deliver actual results early

Work in `/app/work`; save deliverables in `/app/output`. Within the 900-second/64-request budget, save a truthful partial `result.json` early using `delivery.py checkpoint`, then improve it. Read [references/delivery.md](references/delivery.md) for checkpoint and final contract/artifact checks. The helper never invents contract field meanings. Do not consume the budget on installation or visual polish. A reasonable allocation is 15% material/contract inspection, 45% extraction, 20% validation/queries and 20% delivery.

Preserve **all original `output_contract` fields and `case_id`** in `result.json`, using their required names and types. Our internal graph schema is not a replacement for that contract. Include actual graph/export paths, executed query results, source identities, validation findings, alignments, conflicts, uncertainty, changes and an honest status (`success`, `partial`, `cannot_determine` or the case's prescribed enum). After any graph edit regenerate answers and run delivery.py check with `--replay /app/output/graph.json /app/output/queries.json`. Inspect every query_replay row for match=true and verify coverage against the original questions. Check every linked artifact exists and JSON parses. If the output contract is JSON Schema, use the provided validator; otherwise inspect each named requirement explicitly. Save a compact requirement-to-artifact coverage checklist.

Mark missing papers, unparseable input, unavailable images, unresolved aliases, unsupported questions and runtime failures separately. Do not manufacture official test scores, Agent-versus-baseline gains or unseen case outputs. Only the platform runs the three official cases and repeated comparison. The included [synthetic example](references/example.md) teaches the interface and is not a scientific result or a formal case answer.
