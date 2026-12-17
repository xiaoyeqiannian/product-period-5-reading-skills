# Input mapping and delivery helper (v2)

Read actual input schemas first. `scripts/delivery.py` uses explicit RFC6901 JSON pointers, never guesses a source's metadata from the other paper. Example mapping (illustrative only):

```json
{"documents":[{"file":"/input/primary-material.json","source_id":"paper-a","root":"/article","metadata":{"title":"/title","doi":"/doi","authors":"/authors","license":"/license"},"paragraphs":"/paragraphs","paragraph_id":"/id","text":"/text","section":"/section","locator_kind":"jats_id"}]}
```

Add an independent entry for the second paper using its actual pointers and identity. `locator_kind=jats_id` only when the input explicitly establishes original JATS IDs; default is `source_paragraph`. If locators are objects in paragraphs, use `locator` pointer instead. Do not map `material.json` index as a third paper. Unknown layouts require inspection, not guessing. Paths resolve from the current working directory.

```sh
python3 /skills/weekly-skill/scripts/delivery.py map --mapping /app/work/mapping.json --out /app/work/corpus.json
```

Before extraction, write an honest partial draft with original case_id, prescribed status and correctly typed original contract fields. Do not fill absent science with fabricated placeholders. Persist even incomplete drafts early:

```sh
python3 /skills/weekly-skill/scripts/delivery.py checkpoint --case /input/case.json --result /app/work/partial.json --out /app/output/result.json
```

This writes result.json and its separate check report; checkpoint may be incomplete. Improve it in place after actual build/query. Final check:

```sh
python3 /skills/weekly-skill/scripts/delivery.py check --case /input/case.json --result /app/output/result.json --artifacts /app/output/graph.json /app/output/queries.json /app/output/graph.svg --replay /app/output/graph.json /app/output/queries.json --out /app/output/contract-check.json
```

The checker supports only the documented JSON Schema keywords in `SUPPORTED` (types, properties, required, items, enum/const, length/count/numeric bounds and additionalProperties). Unsupported keywords are explicit `unsupported`, never a pass. Descriptive/list contracts need a manual requirement-to-field/type/artifact checklist; use a provided full validator if available. Preserve original field names/types and contract in the report. The helper neither invents field meanings nor turns its graph into the case's output schema. Explicit `--artifacts` checks actual files; inspect every other linked resource manually. A structural pass is not a scientific success score.

Use --replay with the final graph and raw answer array, including when filenames differ. With one graph.json and one queries.json or answers.json among artifacts, check also selects them automatically. Inspect query_replay (null means no replay). Each row compares the entire saved answer against executing its embedded query again. This does not check for omitted questions. Reconcile IDs and intent against the original questions separately.

Replay checks path agreement for conventional artifact names and local .json links in result fields graph and answers. Resolve relative paths from the working directory. For other field names or multiple file pairs, manually reconcile the delivery links with the replay inputs.
