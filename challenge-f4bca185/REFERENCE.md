# literature-long-table 参考手册

本文件是 `SKILL.md` 的配套说明；规则实现以 `clean.py` 为准，规则与别名注册表为 `rules.json`。`example.json` 与 `example-output.json` 仅为合成接口演练，不是平台正式案例或得分。

## 1. 运行与交付

- 环境：Python 3.9+，仅标准库（`json`、`re`、`sys`、`math`、`unicodedata`、`fractions`、`pathlib`、`collections`）。
- 入口：`python3 /skills/weekly-skill/clean.py /input/case.json /app/output/result.json`（本地替换为实际路径）。第三个参数可显式传 `task.md`；省略时脚本自动读取输入同目录的 `task.md`。只给输入路径时打印 JSON 到 stdout。
- 输入：UTF-8 JSON（允许 BOM），顶层可为记录数组，或含 `records` 数组的对象；也接受 `rows`/`items`/`measurements`/`data`/`records_list` 作为记录容器。`task` 字段与同目录 `task.md` 会合并用于解析目标单位、范围与关系规则。
- 输出：`case_id` 原值原类型、`rows`、`changes`、`relations`、`sources`、`rules`、`review`、`status`、`uncertainty`，并按 `output_contract` 补充映射字段与计数。输出不写 NaN/Infinity，不含时间戳或随机数；写文件时自动创建父目录。
- 失败：输入无法解析时仍写出结构化 `status=failed`、`error` 与空结果；单行异常只让该行保留原证据并复核，不中断整批。
- 自检：在 Skill 目录运行 `python3 selftest.py`。它通过真实 CLI 重放 `tests/cases.json` 的五个案例（三族量纲、task.md 规则与 se、通用量纲、格式与动态契约、失败/空输入隔离）并检查示例输出一致性。

## 2. 字段与别名

脚本对常见字段按顺序取首个非空值；同一逻辑字段的多个非空别名写法不一致时进入复核并阻止配对。单位别名若经量纲与精确系数解析后等价（如 `mg/L` 与 `mg L-1`），不视为冲突。`rules.json` 的 `field_aliases` 可在启动时追加别名。

| 逻辑字段 | 别名（首个非空优先） |
|---|---|
| `record_id` | `record_id`, `id`, `recordid`, `row_id`, `编号`, `记录编号` 及注册表扩展 |
| `source` | `source`, `paper`, `来源`, `文献`, `论文`；均缺失时退回 `doi` |
| `doi` / `paper_id` / `source_id` / `table_id` | 对应字段；`table_id` 另认 `table`, `table_no`, `表号` |
| `entity` | `entity`, `analyte`, `compound`, `substance`, `sample`, `species`, `material`, `chemical`, `element` 及对应中文 |
| `metric` | `metric`, `property`, `indicator`, `quantity`, `measurement_type`, `指标`, `属性` |
| `experiment_id` / `sample_id` / `condition` | 对应字段及常见短别名 |
| `value` | `value`, `val`, `result`, `reading`, `measured_value`, `amount`, `读数`, `数值`, `测量值` |
| `unit` | `unit`, `units`, `uom`, `unit_of_measure`, `单位`, `量纲` |
| `sd` / `se` | `sd`, `std`, `stdev`, `std_dev`, `standard_deviation`, `标准差` / `se`, `sem`, `standard_error`, `标准误` |
| 统计上下文 | `statistic`, `n`, `sample_size`, `replicate`, `timepoint`, `ci_level` 及常见中文 |

每行 `raw` 保留原始记录（含未识别列）；非有限浮点 token 在 raw 中保留为字符串并复核，保证输出仍是合法 JSON。`changes[].id`、`review`、`relations` 均可回查 `rows.id`；缺失、重复、非法 `record_id` 按行序生成 `@i`（避开已有编号），并在 `changes` 记录 `input_row` 与原因。

## 3. 量纲与换算

- **默认三族**：`concentration → mg/L`、`loading → g/m²`、`temperature → K`、`delta_temperature → K`。`ΔT`、`ΔTemperature`、`temperature_difference`、`温差` 等映射到 `delta_temperature`；中文指标名也映射到规范名。
- **通用精确换算**：内置 g/m/s/mol/K 基本单位、SI 前缀（Y…a，含 μ/u）、复合乘除与括号（如 `J/(mol·K)`、`mPa·s`、`kJ/mol`、`mg L-1`、`cm2`/`cm²`），以及 `Pa/bar/atm/torr/mmHg`、`J/cal/eV/Wh`、`N`、`W`、`Hz`、`M`（mol/L）、`%`/`ppm`/`ppb` 等。`Fraction` 精确比较，仅输出时转 binary64。
- **任务目标单位**：从 task/task.md 中读取“统一/归一/换算/转换/规范（为/到/成/至）…”“以/用…表示”“target unit: …”，按量纲匹配。某指标没有默认目标时，使用同量纲的 task 目标；若 task 未给目标，则接受可解析的原单位并保持原值。未知单位、缺单位、量纲不匹配（如浓度用 `mg`）保留读数并复核，数值置 null。常见中文单位词（毫克/升、摄氏度、千帕等）会规范化。
- **温度**：绝对温度走仿射换算（°C/°F/K）；`delta_temperature` 只乘度差比例，不加 273.15。`sd` 只乘比例、不加偏移。
- **`se` 语义**：`se` 只保留在 raw，不写入 rows，也绝不写成 `sd`。若 task 明确 `se` 已按目标单位表示，则不缩放；否则 se 仅乘与 sd 相同的比例用于分组比较。`se` 缺失与已知不同，任一不同不列关系。
- 单位表可扩展：在 `clean.py` 的 `UNIT_BASES` 增加 `(dim, factor, prefixable)`，或在 `rules.json` 写 `extra_units`（`dim`/`factor`/`prefixable`）；别名目标须是已存在的基本单位 token。改动后重跑 `selftest.py`。

## 4. 数值、界限与允许范围

- 支持整数、小数、科学计数法、`value` 中的单侧界限 `<`/`≤`/`>`/`≥` 与等号，以及区间 `–`/`~`（两端均含）；支持 `±` 不确定度（无独立 `sd` 时使用，冲突则复核）、上标指数（`1.2×10⁻³`）和 Unicode 负号。
- `ND`/`n.d.`/`BDL` 等归为 `ND`；`—`/`–`/`-`/空/`NA`/`N/A`/`missing` 等归为 `missing`；值保持 `null` 并复核，不补 0、不插补。
- `task` 中的逗号小数、英文千分位声明会改变解析规则；被否定的声明不生效。逗号小数与千分位同时声明时不做有歧义的自动猜测。
- `task` 写 `允许[a,b]`、`允许范围[0, 20]` 或 `有效范围[0,20]`（规范单位下）时启用闭区间校验；越界保留读数并复核。双端区间默认任一端越界即复核，`range_policy=disjoint` 或 task 写“无交集/不相交”时仅在无交集时复核。
- 单侧界限只在确定越界时复核；严格不等号在端点处按开区间处理。布尔值、对象、非法表达式、区间倒置、负离散度进入复核，不产生 NaN/Infinity。

## 5. 分组、重复与冲突

- 默认分组键：来源（忽略 DOI URL 前缀及 ASCII 大小写）、实体、指标、实验、样本、条件、`statistic`、`n`、`replicate`、`timepoint`、`ci_level` 与换算后的 `se`，并区分 `paper_id` 与规范化 `doi`。
- 表号默认只作定位与证据，不进入默认分组键；仅当 `task` 明确要求“同表号/同一张表”比较时才纳入。`source_id` 始终参与身份区分。
- **任务驱动的同 op 策略**：task 写“只比较同 op / 同运算符 / 任一端点 / 端点或 SD / 标准差不同即 conflict”时，同一分组内同 op 且已知值的任一端点或 SD 不同即 `conflict` 并复核双方；同 op、同上下界、同 SD 为 `duplicate`。不同 op 默认不比较；缺失值与已知值不列关系。
- 仅“同次测量/同一测量”声明（或顶层 `same_measurement=true`，显式 false 优先）启用互斥界限比较；检出限与报告值不默认判冲突。`disjoint` 策略只对无交集区间判冲突。
- 缺失或非法身份（实验、样本、条件等）不配对；实体别名冲突或来源标识冲突不配对，保留 raw 并复核。
- 不删除原始冲突行；`relations` 为全部可判无序对，仅作为合并/回查建议。`review` 为行序去重 id（冲突双方、未知单位、缺测、ND、越界、别名/身份异常），不含普通限值和精确重复；有复核、无行或存在未知契约键时 `status=partial`。

## 6. 输出契约与追溯

- 始终输出规范字段；若 `output_contract` 为数组、对象或分隔字符串，逐键映射。对象 `summary`/`result` 含 `case_id`、`status`、`row_count`、`review_count`、`source_count`、`sources`、`uncertainty` 与 `counts`。
- 直接映射：`cleaned_records`/`records`/`cleaned`/`tidy_records`/`clean_records`/`standardized_records` → `rows`；`change_log`/`audit`/`audit_log`/`changelog`/`change_records`/`modifications` → `changes`；`review_queue`/`pending`/`reviews`/`manual_review`/`issues`/`quarantine` → `review`；`relations`/`dedup`/`duplicates`/`duplicate_suggestions`/`conflicts` → `relations`；`rules`/`formulas`/`conversions` → `rules`；`sources`/`references`/`citations` → `sources`；`uncertainty`/`limitations` → 局限文本。
- 计数：`source_count`、`row_count`、`review_count`、`relation_count`、`change_count` 按真实结果计算。其余键按规范化名称做语义匹配（row/record/clean → rows，change/audit/log → changes，review/pending/issue → review，relation/dedup/duplicate → relations 等）。
- 无法映射的契约键写 `null` 并列入 `unsupported_fields`，状态保持 `partial`；不应把空占位当作完成。`case_id` 缺失时可从顶层 `id`/`caseId`/`case` 回退。

## 7. 维护与回归

- `rules.json` 是规则优先级、字段别名、单位族与契约别名的机器可读清单；`clean.py` 启动时合并其中的 `field_aliases`、`unit_aliases`、`extra_units`，缺失或损坏时回退内置表。
- 修改单位、别名或关系规则后至少运行：`python3 selftest.py`、`python3 clean.py example.json demo-result.json`、本地 measurement 固定案例（三族 + transfer + 负例），并核对 `rows[].raw` 与输入逐行相等、`changes[].rule_id` 均存在于 `rules`、`review` 与计数一致、重复运行输出字节一致。
- 本地合成测量与自检不是官方得分；只有 `playground submit` 成功回执与最终官方分数才代表平台结果。

## 8. 边界案例

1. **空记录/空输入**：不造行，`status=partial`；解析失败输出 `failed`。
2. **非对象记录**：隔离为复核行，保留 raw，不中断整批。
3. **未知单位/量纲错配**：`mg` 不能当浓度 `mg/L`；`deg?`、`a.u.`、`furlong/L` 保留原单位并复核。
4. **区间与单侧界限**：`>2` 与 `≥2` 在 `[0,20]` 均不越界且不合并；`<0`、`>20` 越界复核。
5. **同值不同上下文**：来源、实验、样本、条件、统计量或 se 不同不合并。
6. **别名冲突**：同行同一逻辑字段多个非空写法不一致时复核并阻止关系合并；数值等价或单位等价不误报。
7. **动态契约**：`cleaned_records/change_log/review_queue/result`、`audit/pending`、`tidy_records/audit_log/summary` 契约均逐键填充；未知键保持 `null` 并标记 `unsupported_fields`。
8. **异常文件**：非法 JSON、非对象/非数组输入写出 `status=failed` 与 `error`；raw 中的非有限 token 被安全字符串化。
9. **任务规则**：同 op 端点/SD 不同即 conflict 与精确相同 duplicate 并存时，`relations` 列全无序对，冲突双方进入 review；即使存在重复，冲突仍保留。
10. **通用单位**：`mPa·s`、`kJ/mol`、`g/cm³`、`mL`、`MPa`、`µg/L`、`mg L-1`、°C/°F 与温差均用精确有理数换算；没有依据的目标单位不会猜测。
