# Portable dirty-data fixtures

Each file is a synthetic text fixture (not an official case or platform score).

| Fixture | Dirty pattern | Expected handling |
|---|---|---|
| `duplicate-keys.json` | same JSON object repeats `value` | last value remains in `raw`; all values listed in `changes[].reasons`; row reviewed and pairing blocked |
| `lone-surrogate.json` | lone UTF-16 surrogate `\ud800` in a note | replaced by U+FFFD, row reviewed, sibling row still serialized; output stays valid UTF-8 JSON |
| `parent-supplement.json` | top-level and supplement-level DOI/table metadata | missing row identifiers inherit parent values and are kept as `parent_*`; supplemental records are flattened with `input_row` |
| `malformed-contract.json` | truncated JSON carrying `case_id`/`output_contract` | returns `status=failed` with salvaged `case_id` and safe placeholder contract keys |

Run `python3 selftest.py` from the Skill directory to replay these fixtures.
