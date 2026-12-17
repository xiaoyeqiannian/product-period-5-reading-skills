# result.json 字段定义

`/app/output/result.json` 必须是 UTF-8 可解析 JSON，并完整保留 `output_contract` 的字段。

## 顶层字段（五个，缺一不可）

- `case_id`（string）：从 `case.json` 原样复制。
- `status`（string）：`answered` | `partial` | `insufficient_evidence` | `input_error`。
  - 全部 supplied-scope 对象已解析且仅存在材料本身不可读项 → `answered`；
  - 有必做对象未处理 → `partial`；
  - 材料存在但不足以回答核心问题 → `insufficient_evidence`；
  - 输入缺失、损坏或无法读取 → `input_error`。
- `result`（object）：见下。
- `claims`（array）：每条结论对象。
- `uncertainties`（array）：未报告误差与系统误差口径说明。

## result 对象

- `scope`：`{ required_images: [...], required_tables: [...], coverage: [...] }`，coverage 中每个必做对象恰好出现一次。
- `figures`：数组，每图含 `source_id`、`location`、轴（类型/单位/起点/终点/刻度）、图例与系列、数据点/趋势、误差线/显著性/比例尺/子图编号。
- `tables`：数组，每表含 `source_id`、`table_id`、表头层级、行列、分组、表注，每个提取值可回到 `source_id + table_id + row/column`。
- `answers`：任务卡问题的结构化答案。
- `unprovided_objects`：文字中出现但未提供像素/原表的对象，列缺口，不构造数值。

## claims 元素

- `kind`（string，必填）：`direct_observation` | `approximate_reading` | `inference` | `not_reported` | `unreadable` | `conflict`。
- `evidence`（string，必填）：材料中的原文短引文或精确值。
- `source_id`（string，必填）：实际来源对象。
- `location`（string，必填）：可复核定位，如 `paragraph_id`、`page`、`Figure 2(b)`、`C01-P041 / row=... / column=...`。
- `conditions`（string，可选）：适用条件。

## 一致性

- 生成标定/误差线 CSV 时，CSV 点数/区间数与对应 JSON 一致，数值/单位/误差口径一致，并在 `result.figures` 对应对象中记录文件路径。