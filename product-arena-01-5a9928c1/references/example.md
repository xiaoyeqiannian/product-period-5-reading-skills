# Minimal complete example (synthetic)

> **Example only.** This synthetic three-block sample was created to show the interface and a complete run. It is not a platform fixed case, not a scientific result, and not a benchmark score. Real runs must read and translate the actual case files.

## Input text (extracted, with page breaks as needed)

```text
The diffusion coefficient did not increase at 300 K (Smith et al., 2020; Fig. 2b). Residual nets achieved 3.57% error on the ImageNet test set [1, 2]; p < 0.05, n = 12, temperature was 25 ± 2 °C.

## Results

| Cell | Capacity retention |
| --- | --- |
| A | 92% |
```

## Glossary used for this example

```json
{
  "version": 1,
  "entries": [
    {
      "source": "diffusion coefficient",
      "target": "扩散系数",
      "forbidden_targets": ["扩散常数"],
      "evidence": "synthetic example"
    },
    {
      "source": "residual net",
      "target": "残差网络",
      "evidence": "synthetic example; plural matching covers 'Residual nets'"
    }
  ]
}
```

## Commands

```bash
python3 "$SKILL_DIR/scripts/translate_guard.py" ingest \
  --text sample.txt --source-name sample.txt --out source.json

# In a real run, inspect source.json and compare it with the requested scope.
# Then set extraction_review to reviewed with a specific note.
python3 "$SKILL_DIR/scripts/translate_guard.py" prepare \
  --source source.json --glossary glossary.json \
  --out plan.json --batches batches

python3 "$SKILL_DIR/scripts/translate_guard.py" assemble \
  --plan plan.json --translations translations.json --out output
```

`ingest` produced three segments: paragraph `p0001-b0001` (lines 1–2), heading `p0001-b0002` (line 4), table `p0001-b0003` (lines 6–8, with `table_rows` cell/line metadata). The first paragraph's `locked_text` was:

```text
The [[KEEP_000001]] did not increase at [[KEEP_000002]] ([[KEEP_000003]]; [[KEEP_000004]]). [[KEEP_000005]] achieved [[KEEP_000006]] error on the ImageNet test set [[KEEP_000007]]; [[KEEP_000008]], [[KEEP_000009]], temperature was [[KEEP_000010]].
```

The locks were: term `diffusion coefficient`; quantity `300 K`; citation `Smith et al., 2020`; cross-reference `Fig. 2b`; plural term `Residual nets`; quantity `3.57%`; citation `[1, 2]`; statistic `p < 0.05`; statistic `n = 12`; quantity `25 ± 2 °C`. The table's `92%` became an 11th lock in its own segment.

## Agent translation and alignment

```json
{
  "plan_id": "42a17388ebe1f8e33c1177fb6592997e1febf3282f679d47bb0d912975f2a586",
  "segments": [
    {
      "id": "p0001-b0001",
      "source_sha256": "c85b49e941e404c122e73e77aff5068945b56b1dd11e6c024e4695f3d7cbe7b9",
      "translation": "在[[KEEP_000002]]下，[[KEEP_000001]]并未增加（[[KEEP_000003]]；[[KEEP_000004]]）。[[KEEP_000005]]在 ImageNet 测试集上取得 [[KEEP_000006]] 的错误率 [[KEEP_000007]]；[[KEEP_000008]]，[[KEEP_000009]]，温度为 [[KEEP_000010]]。",
      "status": "complete",
      "uncertainty": [],
      "semantic_review": {
        "status": "reviewed",
        "notes": "did not increase preserved; citation and figure stay attached to the claim; statistics and temperature preserved."
      },
      "sentence_alignment": [
        {
          "source": "The diffusion coefficient did not increase at 300 K (Smith et al., 2020; Fig. 2b).",
          "target": "在300 K下，扩散系数并未增加（Smith et al., 2020；Fig. 2b）。"
        },
        {
          "source": "Residual nets achieved 3.57% error on the ImageNet test set [1, 2]; p < 0.05, n = 12, temperature was 25 ± 2 °C.",
          "target": "残差网络在 ImageNet 测试集上取得 3.57% 的错误率 [1, 2]；p < 0.05，n = 12，温度为 25 ± 2 °C。"
        }
      ]
    },
    {
      "id": "p0001-b0002",
      "source_sha256": "003645d0bf6bb6adad9166f3b67dc4cb1c0e9a9407deaeaf7ffc1e23ec4d1ca4",
      "translation": "## 结果",
      "status": "complete",
      "uncertainty": [],
      "semantic_review": {"status": "reviewed", "notes": "heading translated directly."},
      "sentence_alignment": [
        {"source": "## Results", "target": "## 结果"}
      ]
    },
    {
      "id": "p0001-b0003",
      "source_sha256": "dbcee4c64b3673423a62ae77d7e00c74466b3736a3faf9c92d6ba75a99e89192",
      "translation": "| 单体电池 | 容量保持率 |\n| --- | --- |\n| A | [[KEEP_000001]] |",
      "status": "complete",
      "uncertainty": [],
      "semantic_review": {
        "status": "reviewed",
        "notes": "table shape and cell association preserved; table segments are checked by shape, so sentence_alignment is optional."
      }
    }
  ]
}
```

The other two segment `source_sha256` values above came from the same synthetic run. In a real run, always copy hashes and IDs from the generated plan; the plan ID and hashes will differ.

## Illustrative output excerpt (from the actual synthetic run)

`assemble` exited `0` and wrote `translation_result.json`, `bilingual.md`, `audit.json`. `audit.json` reported:

```json
{
  "version": "1.3.0",
  "status": "complete",
  "mechanical_status": "pass",
  "alignment_status": "pass",
  "semantic_status": "agent_review_declared",
  "error_count": 0
}
```

The rendered translation for `p0001-b0001` was:

```text
在300 K下，扩散系数并未增加（Smith et al., 2020；Fig. 2b）。残差网络在 ImageNet 测试集上取得 3.57% 的错误率 [1, 2]；p < 0.05，n = 12，温度为 25 ± 2 °C。
```

To see the failure path, delete one lock token from a translation and rerun `assemble`: it writes partial artifacts and exits `2` with a `lock_mismatch` issue. Delete a table cell or change a source sentence in alignment and the audit reports `table_structure_mismatch` or a `sentence_alignment_*` issue. Fix the translation, not the checker.
