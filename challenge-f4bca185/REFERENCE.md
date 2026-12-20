# literature-long-table 参考手册

本文件是 `SKILL.md` 的配套说明；规则实现以 `clean.py` 为准。`example.json` 与 `example-output.json` 仅为合成接口演练，不是平台正式案例或得分。

## 1. 运行

- 环境：Python 3.9+，仅标准库（`json`、`re`、`sys`、`math`、`fractions`、`pathlib`、`collections`）。
- 入口：`python3 /skills/weekly-skill/clean.py /input/case.json /app/output/result.json`（本地替换为实际路径）。
- 输入：UTF-8 JSON（允许 BOM）。顶层可为记录数组，或含 `records` 数组的对象；也接受 `rows`/`items`/`measurements`/`data`/`records_list` 作为记录容器。
- 输出：`case_id` 原值原类型、`rows`、`changes`、`relations`、`sources`、`rules`、`review`、`status`、`uncertainty`，并按 `output_contract` 补充映射字段与计数。输出不写 NaN/Infinity，不含时间戳或随机数。
- 失败：输入无法解析或处理异常时仍写出结构化 `status=failed`、`error` 与空结果，不崩溃、不伪造数值。

## 2. 字段与别名

脚本对常见字段按顺序取首个非空值；同一逻辑字段的多个非空别名写法不一致时进入复核并阻止配对。

| 逻辑字段 | 别名（首个非空优先） |
|---|---|
| `record_id` | `record_id`, `id`, `recordid`, `row_id`, `编号`, `记录编号` |
| `source` | `source`, `paper`, `来源`, `文献`, `论文`；均缺失时退回 `doi` |
| `doi` / `paper_id` / `source_id` / `table_id` | 对应字段；`table_id` 另认 `table`, `table_no`, `表号` |
| `entity` | `entity`, `analyte`, `compound`, `substance`, `sample`, `species`, `material`, `chemical`, `element`, 及对应中文 |
| `metric` | `metric`, `property`, `indicator`, `quantity`, `measurement_type`, `指标`, `属性` |
| `experiment_id` / `sample_id` / `condition` | 对应字段及常见短别名 |
| `value` | `value`, `val`, `result`, `reading`, `measured_value`, `amount`, `读数`, `数值`, `测量值` |
| `unit` | `unit`, `units`, `uom`, `unit_of_measure`, `单位`, `量纲` |
| `sd` / `se` | `sd`, `std`, `stdev`, `std_dev`, `standard_deviation`, `标准差` / `se`, `sem`, `standard_error`, `标准误` |
| 统计上下文 | `statistic`, `n`, `sample_size`, `replicate`, `timepoint`, `ci_level` 及常见中文 |

每行 `raw` 保留原始记录（含未识别列）。`changes[].id`、`review`、`relations` 均可回查 `rows.id`；缺失、重复、非法 `record_id` 按行序生成 `@i`（避开已有编号），并在 `changes` 记录 `input_row` 与原因。

## 3. 量纲与换算

本次实现只对三个明确量纲做数值换算；其他指标不猜换算关系，保留 raw 并进入复核。

| 指标（规范名） | 默认目标 | 支持的输入单位 | 换算 |
|---|---|---|---|
| `concentration` | `mg/L` | `mg/L`, `g/L`, `μg/L`, `ng/mL`, `μg/mL` | 比例换算 |
| `loading` | `g/m²` | `g/m²`, `mg/cm²`, `μg/cm²`, `mg/m²` | 比例换算 |
| `temperature` | `K` | `K`, `°C`, `°F` | 绝对温度带偏移；`sd`/`se` 只乘比例 |
| `delta_temperature` | `K` | 同 `temperature` | 温差只乘比例，不加偏移；`ΔT`/`ΔTemperature` 自动映射到该名 |

- 单位符号统一 `µ`/`μ`、`cm2`/`cm²`、`m2`/`m²` 后精确匹配。
- 计算使用 `fractions.Fraction`，输出时转 binary64；循环小数保留足够有效位。
- 未知单位、单位缺失、单位别名冲突、量纲不匹配（如浓度用 `mg`）均保留读数并复核，不换算。
- `sd`/`se` 必须与读数同量纲，只乘换算比例，不加温度偏移；负值或非法值复核。

## 4. 数值、界限与允许范围

- 支持整数、小数、科学计数法、`value` 中的单侧界限 `<`/`≤`/`>`/`≥` 与等号，以及区间 `–`/`~`（两端均含）。
- `ND`/`—`/空/`NA`/`N/A` 分别归为 `ND`/`missing`，值保持 `null` 并复核，不补 0、不插补。
- `task` 中的逗号小数、英文千分位声明会改变解析规则；被否定的声明不生效。
- `task` 写 `允许[a,b]`（在规范单位下）时启用闭区间校验；越界保留读数并复核。双端区间默认任一端越界即复核，`range_policy=disjoint` 时仅在无交集时复核。
- 单侧界限只在确定越界时复核；严格不等号在端点处按开区间处理。
- 区间倒置、非有限数、非法数值表达式进入复核，不产生 NaN/Infinity。

## 5. 分组、重复与冲突

- 默认分组键：来源、实体、指标、实验、样本、条件、statistic、n、replicate、timepoint、ci_level 与换算后的 se，并区分 `paper_id` 与规范化 `doi`。
- 表号默认只作定位与证据，不进入默认分组键；仅当 `task` 明确要求“同表号/同一张表”比较时才纳入。`source_id` 始终参与身份区分。
- 同一分组内：同算符、同数值、同界限、同标准差 → `relations` 标 `duplicate`；精确值不同或 `same_measurement` 下区间严格分离 → `conflict` 并复核双方。
- 仅“同次测量/同一测量”声明启用互斥界限比较；检出限与报告值不默认判冲突。边界相邻或交叉区间不武断合并。
- 缺失或非法身份（实验、样本、条件等）不配对；实体别名冲突或来源标识冲突不配对，保留 raw 并复核。
- 不删除原始冲突行；`relations` 仅作为合并/回查建议。

## 6. 输出契约与追溯

- 始终输出规范字段；若 `output_contract` 为数组或对象，逐键映射：
  - `cleaned_records`/`records`/`cleaned` → `rows`
  - `change_log`/`audit`/`changelog` → `changes`
  - `review_queue`/`pending`/`reviews` → `review`
  - `result`/`summary` → `{case_id, status, row_count, review_count, source_count, sources, uncertainty, counts}` 摘要对象
  - `source_count`/`row_count`/`review_count`/`relation_count` → 真实计数
- 无法映射的契约键写 `null` 并列入 `unsupported_fields`，状态保持 `partial`；不应把空占位当作完成。
- 修改单位或别名时，编辑 `clean.py` 顶部的 `units` 与 `FIELD_ALIASES`，随后至少重跑 `example.json`、三个合成案例及 `measurement/contract-v2/negative/` 边界样例，并核对 `rows[].raw` 与输入逐行相等、`changes[].rule_id` 均存在于 `rules`、`review` 与计数一致、重复运行输出字节一致。

## 7. 边界案例

1. **空记录/空输入**：不造行，`status=partial` 并复核缺失身份；解析失败输出 `failed`。
2. **非对象记录**：隔离为复核行，保留 raw，不中断整批。
3. **未知单位/量纲错配**：`mg` 不能当浓度 `mg/L`；`deg?`、`a.u.` 保留原单位并复核。
4. **区间与单侧界限**：`>2` 与 `≥2` 在 `[0,20]` 均不越界且不合并；`<0`、`>20` 越界复核。
5. **同值不同上下文**：来源、实验、样本、条件或统计量不同不合并。
6. **别名冲突**：同行同一逻辑字段多个非空写法不一致时复核并阻止关系合并。
7. **动态契约**：`cleaned_records/change_log/review_queue/result` 与 `audit/pending` 契约均逐键填充；未知键保持 `null` 并标记 `unsupported_fields`。
8. **异常文件**：非法 JSON、非对象/非数组输入写出 `status=failed` 与 `error`，不产生非有限值。
