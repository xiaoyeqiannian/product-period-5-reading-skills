# Evidence paths and condition comparisons

Use `scripts/queries.py --graph graph.json --queries queries.json --out queries.json` when the case needs joined paths or a source-by-source comparison. The original `kg.py query` and its exact one-hop schema remain supported (`mode: one_hop` here). Actual entity keys come from the newly built graph, never from example names.

A path spec adds `mode: path`, an exact `entity`, optional exact `end`, and 1–3 explicit `steps`. Each step accepts `predicate`, `direction` (out/in/both), source_id, polarity, evidence_kind and conditions. Example shape:

```json
{"id":"q-path","question":"Which input formats are associated with a method's reported example?","mode":"path","entity":"actual-source:dataset","steps":[{"predicate":"evaluated_on","direction":"in"},{"predicate":"processes_format","direction":"out"}],"max_paths":50}
```

Paths keep each original edge and its separate source/conditions. They do not assert that the dataset used every format, nor infer a causal or transitive relation. Repeated nodes are excluded; maximum three hops and 200 partial paths per step. `truncated=true` discloses incompleteness. Ambiguous endpoints require IDs. An unaligned same-name instance is never traversed merely because its label matches.

A comparison spec adds `mode: compare`, `sources` (exactly two IDs), `compare_keys` (explicit relevant condition names), and optional predicate/direction. It pairs original claims connected to the selected entity. Different endpoints, versions, conditions, units or qualifiers yield `not_established_comparable`. Missing conditions remain unknown. Matching specified keys yields only `matched_on_declared_keys_only`; inspect omitted confounders before any scientific comparison. No automatic superiority/contradiction claim is generated. At least three actual queries must address the actual case, with subgraphs, short quotes, source IDs, conditions and unsupported items. Empty answers are not evidence of scientific absence.
