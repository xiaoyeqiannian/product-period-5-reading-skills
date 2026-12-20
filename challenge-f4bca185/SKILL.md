---
name: literature-long-table
description: 将文献抽取长表中的浓度、面载量、温度与温差以及任务声明的其他同量纲指标转换到可比单位，追踪原文并列出重复、冲突和复核项。
---
先读取 `/input/case.json`，以及同目录的 `task.md`（若存在）。核对 `case_id`、任务和 `output_contract`。将长表映射到 `records`，每行保留原字段及定位，并提供唯一 `record_id`、`source`、`entity`、`metric`、`experiment_id`、`sample_id`、`condition`、`value`、`unit` 和可选 `sd`、`se`。宽表先按指标及时点拆行，保留原列名。仅按原文明确等价关系提供 `entity_aliases` 字典。默认目标为 `mg/L`、`g/m²`、`K`（`delta_temperature` 也用 K，但不加温度偏移）；其他指标由 task 声明的目标单位决定，必须同量纲，禁止跨量纲猜测。

运行 `python3 /skills/weekly-skill/clean.py /input/case.json /app/work/draft.json`（本地调试替换为实际绝对路径；脚本也会自动读取输入同目录的 `task.md`）。核对 `raw`、来源、上下界、统计量、`relations` 与 `review`，再按输入契约补全或映射输出。在 `/app/work` 下工作。`unsupported_fields` 中列出的字段以 null 标记，必须依据材料和契约逐项计算或填写，完成后移除已解决项。`source_count` 是去掉 DOI 链接前缀、忽略 ASCII 大小写与首尾空白后的非空来源数；若题目另有定义按题目重算。最终将结果写入 `/app/output/result.json`，其他交付物也放入 `/app/output`。重新读取最终文件，逐一比对原 `case_id` 的值及类型、契约字段、类型和行身份。未解决项保持 `partial` 并说明原因，不能把空占位当成完成。无依据时说明局限。不得删除原始冲突行。若契约要求字段映射信息，可读取脚本按需计算的 `field_mapping`、`unmapped_fields`、`input_fields`；`changes` 每项含 `input_row`、`source`、`original_value`/`original_unit`、`target_unit`、`normalized_value` 等追溯字段，可直接用于逐行回查，但 `rows[].raw` 仍需与输入逐行一致。

## 字段和复核
Python 3.9+，仅用标准库；`rules.json` 是规则与别名注册表（启动时合并 `extra_units`/`unit_aliases` 并重建大小写索引，`WT.%`、`mcg` 等可解析），`selftest.py` 是离线自检。若需预处理，在可写目录另存映射后的 JSON，再替换命令中的输入路径；原始列仍保留。脚本支持常见字段别名（`id`/`record_id`、`paper`/`source`、`analyte`/`entity`、`property`/`metric`、`val`/`value`、`units`/`unit`、`读数`/`量纲` 等）；别名值冲突时进入复核并阻止配对。数值可用 `value`、`val`、`result`、`读数`、`数值`，单位可用 `unit`、`units`、`单位`、`量纲`。忽略空别名，非空写法冲突交给复核。逗号小数或千分位须在 task 中明确声明（不要同时声明两种歧义写法）。单位支持 SI 前缀、复合单位（如 `mPa·s`、`kJ/mol`、`mg L-1`）、平方/立方写法、常见中文单位词；精确有理数换算，输出为 binary64。`wt%`/`vol%`/`mol%` 分数基准分开，同组缺基准或冲突进入复核。目标单位优先取 task 中的“统一/归一/换算/规范为…”“以…表示”“target unit: …”，按量纲匹配；无匹配时默认三族按上述目标，其余可解析单位保持原单位并保留原值。单位别名等价（如 `mg/L` 与 `mg L-1`）不判冲突。未知单位、量纲不匹配或缺单位进入复核，数值置 null。

对规范单位下的闭区间，在 task 中写“允许[0,20]”或“允许范围[0, 20]”并替换边界。一批仅适用一套范围，混合指标须分批或避免把范围套到其他指标。单侧界限仅在确定越界时复核。双端区间默认任一端越界即复核，`range_policy` 设为 `disjoint` 或 task 写“无交集/不相交”时仅在无交集时复核。

按来源（DOI URL 前缀与 ASCII 大小写忽略）、实体、指标、实验、样本、条件分组，区分 `statistic`、`n`、`replicate`、`timepoint`、`ci_level` 和 `se`。`sd` 按读数比例换算；`se` 仅保留在 raw、不写作 `sd`。若 task 明确 `se` 已按目标单位表示，则不再缩放；否则 `se` 仅按读数比例缩放用于分组比较。`se` 缺失与已知不同，任一不同不列关系。task 说“只比较同 op / 任一端点或 SD 不同即 conflict”时，同运算符的已知值只要端点或 SD 不同即判 conflict；精确相同（同 op、同上下界、同 SD）判 duplicate。缺失身份不配对，`relations` 仅作建议。检查 `rows` 的 `raw` 与输入逐行相等，`changes` 的 `rule_id` 均能在 `rules` 查到，`review` 和计数与契约要求一致。

示例命令（在 Skill 目录执行）为 `python3 clean.py example.json demo-result.json`。示例输出节选为 `{"case_id":"demo","review":["a"],"row_count":2,"review_count":1}`。两条阈值均为 20 g/m²，只有严格大于的记录确定越界。运行 `python3 selftest.py` 可重放语法、换算、关系、契约、父级/补充表来源、重复键、孤立代理码、注册表单位别名与失败隔离用例。

输入若含顶层 `source`/`doi`/`paper_id`/`table_id`，缺失行级标识会继承该父级来源，行上保留 `parent_*` 字段；父子 DOI/来源冲突进入复核并阻止配对。若 `records` 之外还有 `supplement`/`tables`/`sheets` 等表容器，脚本按表对象或补充容器展开为 rows 并保留父级表/来源定位；记录容器缺失、不是数组或某表为空时在 `uncertainty` 与状态中说明。重复 JSON 键不再静默丢失：受影响行进入复核，`changes[].reasons` 列出所有重复键值，配对被阻止，`raw` 保持末值覆盖后的 JSON 等价对象。孤立 Unicode 代理码会被替换为 U+FFFD 并复核该行，其他行照常写出；写文件采用同目录临时文件原子替换，序列化失败不会留下半截文件。

行引用采用唯一的非空字符串或整数编号。重复、缺失、空白或其他类型的编号均进入复核，raw 保留原始记录，`input_row` 从 1 开始。生成的 `@行号` 遇原编号占用时追加下划线。`changes`、`relations` 和 `review` 均使用 `rows.id` 回查，确认来源后再处理合并建议。

映射时将论文编号和 DOI 分别保留为 `paper_id` 和 `doi`。配对须同时匹配 source、区分大小写的 `paper_id` 和去前缀的小写 doi。`source_count` 只统计 source 标签。source 为 DOI 且与 doi 不一致时，保留读数并复核，禁止配对。

另有来源编号或表号时，分别映射到 `source_id` 和 `table_id`。两行对应编号须同类型且逐字相等，单边缺失时不配对。表号默认只作定位，不切断重复关系；仅当 task 明确要求“同表号”比较时才纳入分组键。跨表重复刊载须回看原文确认。

实验与样本编号接受非空文本或整数（含 0）。条件可用非空文本、数字或由它们组成的非空对象和数组。对象忽略键序，数组保留顺序。空容器、空白键、缺值或布尔值使条件无法确认，保留读数并复核，不配对。

同组读数先换算再比较。精确相同可建议重复；两个精确值不一致或同 op 端点/SD 不同时复核。检出限可能独立于实测值，默认不据此判冲突。仅当原文确认各组内都是同次测量的重复摘录时，设置顶层 `same_measurement` 为 true；task 中独立的“同次测量”或“同一测量”短句也会启用此检查，显式 false 优先。混合来源先分批。双端区间含两端，单侧按原不等号判断。启用后，`<2` 与 `≥2` 互斥，标 conflict 并复核双方；`≤2` 与 `≥2` 在 2 相交，仅凭相交不能合并。回查原表和实验批次后再裁决。

实体别名以原表为准，保留大小写、数字和括号。task 中独立的“A为Fe2O3”会映射到完整化学式（也支持 `A等同B`）；文字与 `entity_aliases` 冲突时保留原名并复核，暂不配对。复杂名称请使用字典，核对映射后再汇总。

若隐藏案例出现脚本未收录但原文给出明确换算依据的量纲，先按 `REFERENCE.md` 在 `/app/work` 中准备映射输入或在副本中扩充 `clean.py` 的单位表（保持 `raw` 不变），重跑并自检，不要把无依据的猜测写入结果。所有输出必须为合法 JSON，不能包含 `NaN`/`Infinity`。
