# Minimal invocation: synthetic illustration only

This is a fabricated interface demonstration with two short sentences. It is not a paper, benchmark, formal case answer or evidence of scientific quality. The same generic buffer is aligned, identically named physical samples are kept separate, and temperatures remain attached to their own claims.

Run from any directory, replacing `SKILL_DIR` with the installed skill folder:

```sh
SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/example.py" --out /app/work/example
python3 "$SKILL_DIR/scripts/kg.py" build --corpus /app/work/example/corpus.json --annotations /app/work/example/annotations.json --out /app/work/example/output
python3 "$SKILL_DIR/scripts/kg.py" query --graph /app/work/example/output/graph.json --queries /app/work/example/queries.json --out /app/work/example/output/queries.json
```

Input: `Method A uses buffer P on sample S at 20 C.` and `Method B uses buffer P on sample S at 30 C.`, explicitly attributed to synthetic sources a and b. The example script constructs the complete normalized corpus, source-scoped annotations, explicit alignments and queries; inspect those JSON files for a minimal working schema.

Illustrative expected output: 2 sources, 5 canonical entities, 2 independent source-scoped claims. Query 1 returns two buffer-use claims with distinct conditions. Query 2 returns the 20 C claim. Query 3 returns `no_supported_result` for clinical efficacy. These are expectations; actually execute the commands to obtain and inspect results. Both sample S entities remain addressable by distinct keys. Removing a source, inventing a quote or merging the physical samples should fail validation.

For your actual task, replace the example inputs with evidence extracted from the real papers and execute new queries. Do not copy these scientific-looking sentences into official results.
