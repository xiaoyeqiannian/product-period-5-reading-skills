# literature-long-table 参考手册

本文件是 `SKILL.md` 的配套说明；规则实现以 `clean.py` 为准，规则与别名注册表为 `rules.json`。`example.json` 与 `example-output.json` 仅为合成接口演练，不是平台正式案例或得分。

## 1. 运行与交付

- 环境：Python 3.9+，仅标准库（`json`、`re`、`sys`、`math`、`unicodedata`、`os`、`fractions`、`pathlib`、`collections`）。
- 入口：`python3 /skills/weekly-skill/clean.py /input/case.json /app/output/result.json`（本地替换为实际路径）。第三个参数可显式传 `task.md`；省略时脚本自动读取输入同目录的 `task.md`。只给输入路径时打印 JSON 到 stdout。
- 输入：UTF-8 JSON（允许 BOM），顶层可为记录数组，或含 `records` 数组的对象；也接受 `rows`/`items`/`measurements`/`data`/`records_list` 作为记录容器。`records` 之外可识别 `supplement`/`supplementary`/`supplemental`/`supplement_tables`/`tables`/`sheets`/`additional_records`/`extra_records`/`appendix`/`appendices`/`data` 表容器：元素为表对象（内含 `records` 等数组）时逐表展开，元素为记录字典数组时作为附加记录，并继承顶层 `source`/`doi`/`paper_id`/`table_id`。`task` 字段与同目录 `task.md` 会合并用于解析目标单位、范围与关系规则。
- 输出：`case_id` 原值原类型、`rows`、`changes`、`relations`、`sources`、`rules`、`review`、`status`、`uncertainty`，并按 `output_contract` 补充映射字段与计数。`change` 含 `id`、`rule_id`、`input_row`、`reasons`、`source`、`original_value`/`original_unit`、`target_unit`、`normalized_value`/`normalized_high`/`normalized_sd` 等追溯字段。若契约要求映射，可按需输出 `field_mapping`、`unmapped_fields`、`input_fields`。输出不写 NaN/Infinity，不含时间戳或随机数；写文件时自动创建父目录并以同目录临时文件原子替换。
- 失败：输入无法解析时仍写出结构化 `status=failed`、`error` 与空结果；单行异常只让该行保留原证据并复核，不中断整批。重复 JSON 键和孤立 Unicode 代理码均按行隔离审计（见第 8 节）。
- 自检：在 Skill 目录运行 `python3 selftest.py`。它通过真实 CLI 重放 `tests/cases.json` 的九个案例（三族量纲、task.md 规则与 se、通用量纲、格式与动态契约、父级来源与字段映射、中文单位、补充表、注册表单位别名、SI 前缀 `dag`），并用 `tests/fixtures/` 的可迁移脏数据夹具覆盖孤立代理码、重复键、父级/补充表来源、失败/空输入隔离与示例输出一致性。

## 2. 字段与别名

脚本对常见字段按顺序取首个非空值；同一逻辑字段的多个非空别名写法不一致时进入复核并阻止配对。单位别名若经量纲与精确系数解析后等价（如 `mg/L` 与 `mg L-1`），不视为冲突。`rules.json` 的 `field_aliases` 可在启动时追加别名，完整别名以 `rules.json` 与 `clean.py` 的 `FIELD_ALIASES` 为准。

| 逻辑字段 | 别名（首个非空优先） |
|---|---|
| `record_id` | `record_id`, `id`, `recordid`, `row_id`, `编号`, `记录编号`, `记录号`, `行号`, `record_no`, `record_key`, `uid` 及注册表扩展 |
| `source` | `source`, `paper`, `来源`, `文献`, `论文`, `publication`, `reference`, `ref`, `出处`, `来源文献`；均缺失时退回 `doi`/`paper_id`/父级来源 |
| `doi` | `doi`, `DOI`, `Doi`, `doi_url`, `文献DOI`, `论文DOI`, `DOI号`, `doi_id` |
| `paper_id` | `paper_id`, `paper_no`, `paper_number`, `paper_code`, `文献编号`, `论文编号`, `文献ID`, `论文ID`；旧字段 `paper` 亦兼容 |
| `entity` | `entity`, `analyte`, `compound`, `substance`, `sample`, `species`, `material`, `chemical`, `element`, `entity_name`, `analyte_name`, `chemical_name`, `material_name`, `实体`, `物质`, `化合物`, `分析物`, `成分` |
| `metric` | `metric`, `property`, `indicator`, `quantity`, `measurement_type`, `property_name`, `parameter`, `measure`, `指标`, `属性`, `指标名称` |
| `experiment_id` / `sample_id` / `condition` | 对应字段及 `experiment_no`/`exp_no`/`实验编号`、`sample_no`/`sample_code`/`specimen_id`/`样品编号`、`condition_name`/`treatment`/`条件` 等常见别名 |
| `value` | `value`, `val`, `result`, `reading`, `measured_value`, `amount`, `measurement_value`, `numerical_value`, `读数`, `数值`, `测量值`, `测定值` |
| `unit` | `unit`, `units`, `uom`, `unit_of_measure`, `unit_name`, `unit_label`, `单位`, `量纲` |
| `sd` / `se` | `sd`, `std`, `stdev`, `std_dev`, `stddev`, `sdev`, `standard_deviation`, `标准差`, `标准偏差` / `se`, `sem`, `standard_error`, `标准误`, `标准误差` |
| 统计上下文 | `statistic`/`stat`/`stat_type`, `n`/`sample_size`/`n_samples`, `replicate`, `timepoint`/`time_point`/`time`, `ci_level`/`confidence_level` 及常见中文 |
| `source_id` / `table_id` | `source_id`, `source_no`, `publication_id` / `table_id`, `table`, `table_no`, `table_name`, `表号`, `表编号` |

每行 `raw` 保留原始记录（含未识别列）；非有限浮点 token 在 raw 中保留为字符串并复核；孤立代理码替换为 U+FFFD 并在该行 reasons 标注；重复 JSON 键的所有取值记录在 reasons、`raw` 保持标准 JSON 末值对象，均保证输出仍是合法 JSON。`changes` 的每项含 `id`、`rule_id`、`input_row`（1 起始）、`reasons`、`source`，并在可得时附 `paper_id`/`doi`、`original_value`、`original_unit`、`target_unit`、`normalized_value`、`normalized_high`、`normalized_sd`，便于逐行追溯。`changes[].id`、`review`、`relations` 均可回查 `rows.id`；缺失、重复、非法 `record_id` 按行序生成 `@i`（避开已有编号）。父级来源存在时行上另存 `parent_source`/`parent_doi`/`parent_paper_id`/`parent_table_id`；父子 DOI 或来源冲突进入复核且不配对。

## 3. 量纲与换算

- **默认三族**：`concentration → mg/L`、`loading → g/m²`、`temperature → K`、`delta_temperature → K`。`ΔT`、`ΔTemperature`、`temperature_difference`、`温差` 等映射到 `delta_temperature`；中文指标名也映射到规范名。
- **通用精确换算**：内置 g/m/s/mol/K 基本单位、SI 前缀（Y…a，含 μ/u）、复合乘除与括号（如 `J/(mol·K)`、`mPa·s`、`kJ/mol`、`mg L-1`、`cm2`/`cm²`），以及 `Pa/bar/atm/torr/mmHg`、`J/cal/eV/Wh`、`N`、`W`、`Hz`、`P`/poise (Pa·s)、`Å`、`d`/day、`M`（mol/L）、`%`/`wt%`/`vol%`/`ppm`/`ppb`/`ppt` 等；`mcg` 作为 μg 的常见别名由注册表 `extra_units` 提供（`ug` 也可由 u+g 前缀解析）。`Fraction` 精确比较，仅输出时转 binary64。
- **任务目标单位**：从 task/task.md 中读取“统一/归一/换算/转换/规范（为/到/成/至）…”“以/用…表示”“target unit: …”，按量纲匹配。某指标没有默认目标时，使用同量纲的 task 目标；若 task 未给目标，则接受可解析的原单位并保持原值。未知单位、缺单位、量纲不匹配（如浓度用 `mg`）保留读数并复核，数值置 null。常见中文单位词会规范化，支持 `毫克/升`、`毫克每升`、`克/平方米`、`mg/升`、`摄氏度`、`千帕` 等组合；`wt%`/`重量%`/`质量%` 保留质量分数基准，`vol%`/`体积%` 保留体积分数基准，`mol%` 为摩尔分数，均不并入裸 `%`；同组缺失或冲突的分数基准进入复核且不合并。
- **温度**：绝对温度走仿射换算（°C/°F/K）；`delta_temperature` 只乘度差比例，不加 273.15。`sd` 只乘比例、不加偏移。
- **`se` 语义**：`se` 只保留在 raw，不写入 rows，也绝不写成 `sd`。若 task 明确 `se` 已按目标单位表示，则不缩放；否则 se 仅乘与 sd 相同的比例用于分组比较。`se` 缺失与已知不同，任一不同不列关系。
- 单位表可扩展：在 `clean.py` 的 `UNIT_BASES` 增加 `(dim, factor, prefixable)`，或在 `rules.json` 写 `extra_units`（`dim`/`factor`/`prefixable`）与 `unit_aliases`；`extra_units` 先于别名合并，别名目标须是已存在的单位 token。合并后会重建大小写与前后缀索引，因此 `WT.%`、`MCG` 等大小写写法可解析；`dag` 不设别名，按 SI 前缀 da+g=10 g 处理。改动后重跑 `selftest.py`。

### 3.1 常用单位换算表（精确因子，输出 binary64）

| 族 | 规范目标 | 输入单位 → 规范值因子 | 备注 |
|---|---|---|---|
| 质量浓度 | `mg/L` | `mg/L` ×1；`g/L` ×1000；`µg/mL` ×1；`µg/L`/`mg/m³` ×0.001；`ng/L`/`µg/m³` ×1e-6；`mg/mL` ×1000 | SI 前缀与复合写法（`mg L-1`、`g·L−1`、`毫克每升`）等价；质量浓度与摩尔浓度（`mol/L`/`mM`/`µM`）量纲不同，不擅自换算，进入复核 |
| 面载量 | `g/m²` | `g/m²` ×1；`mg/cm²` ×10；`mg/m²` ×0.001；`µg/cm²` ×0.01；`kg/m²` ×1000；`g/cm²` ×10000 | 复合面积单位 `cm2`/`cm²`/`m-2` 均可解析；`mg m−2` 已按面积指数处理 |
| 温度 | `K` | `K` ×1 + 0；`°C`/`℃` ×1 + 273.15；`°F`/`℉` ×5/9 + 255.372222…；`delta_temperature`/`ΔT` 只乘比例（`°C`、`K` ×1，`°F` ×5/9），不加偏移 | `sd`/`se` 只乘比例不加偏移 |
| 压力 | 保持/任务指定 | `Pa` ×1；`kPa` ×1000；`MPa` ×1e6；`bar` ×1e5；`atm` ×101325；`torr` ×101325/760；`mmHg` ×133.322387415（内部按 g/(m·s²) 基单位换算） | 默认无压力目标时保留原单位；任务声明目标后按同量纲转换 |
| 能量 | 保持/任务指定 | `J` ×1；`kJ` ×1000；`cal` ×4.184；`eV` ×1.602176634e-19；`Wh` ×3600 | `mWh`/`kWh` 由前缀展开 |
| 力 / 功率 / 频率 | 保持/任务指定 | `N`（kg·m/s²）；`W`（J/s）；`Hz`（1/s） | 支持 `mN`、`mW`、`kHz` 等 SI 前缀 |
| 体积 / 长度 / 时间 / 物质的量 | 保持/任务指定 | `L` ×0.001 m³；`mL` ×1e-6 m³；`µL` ×1e-9 m³；`m`/`cm`/`mm`/`Å`；`s`/`min`/`h`/`d`/`day`；`mol`/`mmol`/`µmol` | 密度、速率等复合单位由乘除与括号解析；`da` 前缀为 ×10（如 `dag/m²`=10 g/m²） |
| 无量纲/分数 | 保持/任务指定 | `%`/`percent` ×0.01；`wt%`（质量分数）与 `vol%`（体积分数）各按自身基准 ×0.01、不互并为裸 `%`；`ppm` ×1e-6；`ppb` ×1e-9；`ppt` ×1e-12；`1`/`fraction` ×1；`mcg`=µg（×1e-6 g） | 无量纲指标（pH、count、ratio 等）保留原值；不同分数基准不合并，同组缺基准或基准冲突进入复核 |

换算公式写入 `rules[rule_id]`，采用 `Fraction` 精确比较并在输出时转 binary64；原始值始终保留在 `rows[].raw`，变更记录保存 `original_value`/`original_unit` 与 `normalized_value`/`target_unit`。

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
- 直接映射：`cleaned_records`/`records`/`cleaned`/`tidy_records`/`clean_records`/`standardized_records` → `rows`；`change_log`/`audit`/`audit_log`/`changelog`/`change_records`/`modifications`/`provenance`/`traceability`/`evidence` → `changes`；`review_queue`/`pending`/`reviews`/`manual_review`/`issues`/`quarantine` → `review`；`relations`/`dedup`/`duplicates`/`duplicate_suggestions`/`conflicts` → `relations`；`rules`/`formulas`/`conversions` → `rules`；`sources`/`references`/`citations` → `sources`；`uncertainty`/`limitations` → 局限文本。映射信息可用 `field_mapping`/`column_mapping`/`mapping`/`field_dictionary`、`unmapped_fields`/`unmapped`/`extra_fields`、`input_fields`/`input_columns`；键名含中文时也支持“清洗结果/变更记录/待确认清单/字段映射/未映射字段”等常见写法。
- 计数：`source_count`、`row_count`、`review_count`、`relation_count`、`change_count` 按真实结果计算。其余键按规范化名称做语义匹配（row/record/clean → rows，change/audit/log → changes，review/pending/issue → review，relation/dedup/duplicate → relations 等）。
- `field_mapping` 将每个输入列映射到逻辑字段名（多个候选时为列表，未识别为 null）；`unmapped_fields` 单列未映射列且不丢弃 raw；`input_fields` 列出实际观察到的列。无法映射的契约键写 `null` 并列入 `unsupported_fields`，状态保持 `partial`；不应把空占位当作完成。`case_id` 缺失时可从顶层 `id`/`caseId`/`case` 回退。

## 7. 维护与回归

- `rules.json` 是规则优先级、字段别名、指标别名、单位族与契约别名的机器可读清单（当前 schema 5.1，18 条编号规则）；`clean.py` 启动时合并其中的 `field_aliases`、`metric_aliases`、`unit_aliases`、`extra_units` 与 `output_contract_aliases`（先 `extra_units` 后 `unit_aliases`，随后重建单位大小写索引），缺失或损坏时回退内置表。
- 修改单位、别名或关系规则后至少运行：`python3 selftest.py`（九案例 + `tests/fixtures` 原始代理码/重复键/父级/残缺 JSON 夹具）、`python3 clean.py example.json demo-result.json`、本地 measurement 固定案例（三族 + transfer + 负例），并核对 `rows[].raw` 与输入逐行相等、`changes[].rule_id` 均存在于 `rules`、`review` 与计数一致、重复运行输出字节一致。
- 本地合成测量与自检不是官方得分；只有 `playground submit` 成功回执与最终官方分数才代表平台结果。

## 8. 边界案例

1. **空记录/空输入**：不造行，`status=partial`；解析失败输出 `failed`。
2. **非对象记录**：隔离为复核行，保留 raw，不中断整批。
3. **未知单位/量纲错配**：`mg` 不能当浓度 `mg/L`；`deg?`、`a.u.`、`furlong/L` 保留原单位并复核。
4. **区间与单侧界限**：`>2` 与 `≥2` 在 `[0,20]` 均不越界且不合并；`<0`、`>20` 越界复核。
5. **同值不同上下文**：来源、实验、样本、条件、统计量或 se 不同不合并。
6. **别名冲突**：同行同一逻辑字段多个非空写法不一致时复核并阻止关系合并；数值等价或单位等价不误报。
7. **动态契约**：`cleaned_records/change_log/review_queue/result`、`audit/pending`、`tidy_records/audit_log/summary` 契约均逐键填充；未知键保持 `null` 并标记 `unsupported_fields`。
8. **异常文件**：非法 JSON、非对象/非数组输入写出 `status=failed` 与 `error`；能从残缺文本中读出的 `case_id`/`output_contract` 字段仍会以安全空值补齐并保留失败状态；raw 中的非有限 token 被安全字符串化。
9. **任务规则**：同 op 端点/SD 不同即 conflict 与精确相同 duplicate 并存时，`relations` 列全无序对，冲突双方进入 review；即使存在重复，冲突仍保留。
10. **通用单位**：`mPa·s`、`kJ/mol`、`g/cm³`、`mL`、`MPa`、`µg/L`、`mg L-1`、°C/°F 与温差均用精确有理数换算；没有依据的目标单位不会猜测。
11. **重复 JSON 键**：同一对象重复出现 `value` 等键时不会静默覆盖；受影响行复核，reasons 列出所有取值（如 `value=[1, 9]`），`raw` 保留末值，禁止配对。
12. **孤立代理码**：字符串/键中的孤立 UTF-16 代理码（如 `\ud800`）替换为 U+FFFD 并复核该行，其他行继续输出且文件为合法 UTF-8 JSON；写盘使用临时文件原子替换。
13. **父级来源/补充表**：顶层 `doi`/`source`/`paper_id` 由缺省行继承并另存 `parent_*`；父子 DOI 冲突复核且不配对；`supplement`/`tables` 中的表对象按顺序展开，行身份和 `input_row` 连续。
14. **字段映射/未映射列**：`field_mapping` 标注每个输入列对应的逻辑字段或 `null`，`unmapped_fields` 列出未识别列，原始列仍完整保留在 `raw` 中。
15. **注册表单位别名与 SI 前缀**：`WT.%` 经合并后的别名索引解析为质量分数 `%`；`mcg/L` 按 `extra_units` 的 μg 因子换算为 `mg/L`；`dag/m²` 按 SI 前缀 `da`=×10 换算为 `g/m²`，不误当成 `g`。
16. **分数基准**：`wt%`/`重量%`/`质量%`、`vol%`/`体积%` 与 `mol%` 基准不同，不合并；同组缺失或基准冲突进入复核并阻止配对。
