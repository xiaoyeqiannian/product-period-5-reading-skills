---
name: literature-long-table
description: 将文献抽取长表中的浓度、面载量、温度与温差转换到可比单位，追踪原文并列出重复、冲突和复核项。
---
先读取 case_id、任务和 output_contract。将长表映射到 records，每行保留原字段及定位，并提供唯一 record_id、source、entity、metric、experiment_id、sample_id、condition、value、unit 和可选 sd。宽表先按指标及时点拆行，保留原列名。仅按原文明确等价关系提供 entity_aliases 字典。默认目标为 mg/L、g/m²、K；其他指标先查证换算关系，禁止跨量纲猜测。
运行 python3 /skills/weekly-skill/clean.py /input/case.json /app/work/draft.json （本地替换为实际绝对路径）。核对 raw、来源、上下界、统计量及 review，再按输入契约补全或映射输出。在 /app/work 下工作。unsupported_fields 中列出的字段以 null 标记，必须依据材料和契约逐项计算或填写，完成后移除已解决项。source_count 是去掉 DOI 链接前缀、忽略大小写与首尾空白后的非空来源数，若题目另有定义按题目重算。最终将结果写入 /app/output/result.json，其他交付物也放入 /app/output。重新读取最终文件，逐一比对原 case_id 的值及类型、契约字段、类型和行身份。未解决项保持 partial 并说明原因，不能把空占位当成完成。无依据时说明局限。不得删除原始冲突行。

## 字段和复核
Python 3.9+，仅用标准库。若需预处理，在可写目录另存映射后的 JSON，以它替换命令中的输入路径。原始列仍保留。脚本直接识别常见字段别名（如 id/record_id、paper/source、analyte/entity、property/metric、val/value、units/unit）以及 output_contract 中的 cleaned_records、change_log、review_queue、audit、pending、result 等契约键；别名值冲突时进入复核并阻止配对。数值可用 value、val、result、读数、数值，单位可用 unit、units、单位、量纲。忽略空别名，非空写法冲突则交给复核。逗号小数或千分位须在 task 中指明。单位表见 clean.py 的 units，仅添加有依据的同量纲比例，温度偏移另行处理。
对规范单位下的闭区间，在 task 中写“允许[0,20]”并替换边界。一批仅适用一套范围，混合指标须分批。单侧界限仅在确定越界时复核。双端区间默认任一端越界即复核，range_policy 设为 disjoint 时仅在无交集时复核。
按来源、实体、指标、实验、样本、条件分组，区分 statistic、n、replicate、timepoint、ci_level 和换算后的 se。sd 和 se 与读数同单位，均只乘比例。缺失身份不配对，relations 仅作建议。检查 rows 的 raw 与输入逐行相等，changes 的 rule_id 均能在 rules 查到，review 和 rows 的长度与契约要求的计数一致。

示例命令（在 Skill 目录执行）为 `python3 clean.py example.json demo-result.json`。示例输出节选为 `{"case_id":"demo","review":["a"],"row_count":2,"review_count":1}`。两条阈值均为 20 g/m²，只有严格大于的记录确定越界。

行引用采用唯一的非空字符串或整数编号。重复、缺失、空白或其他类型的编号均进入复核，raw 保留原始记录，input_row 从 1 开始。生成的 @行号 遇原编号占用时追加下划线。changes、relations 和 review 均使用 rows.id 回查，确认来源后再处理合并建议。

映射时将论文编号和 DOI 分别保留为 paper_id 和 doi。配对须同时匹配 source、区分大小写的 paper_id 和去前缀的小写 doi。source_count 只统计 source 标签。source 为 DOI 且与 doi 不一致时，保留读数并复核，禁止配对。

另有来源编号或表号时，分别映射到 source_id 和 table_id。两行对应编号须同类型且逐字相等，单边缺失时不配对。表号默认只作定位，不切断重复关系；仅当 task 明确要求“同表号”比较时才纳入分组键。跨表重复刊载须回看原文确认。

实验与样本编号接受非空文本或整数（含 0）。条件可用非空文本、数字或由它们组成的非空对象和数组。对象忽略键序，数组保留顺序。空容器、空白键、缺值或布尔值使条件无法确认，保留读数并复核，不配对。

同组读数先换算再比较。相同读数及界限可建议重复，两个精确值不一致时复核。检出限可能独立于实测值，默认不据此判冲突。仅当原文确认各组内都是同次测量的重复摘录时，设置顶层 same_measurement 为 true。task 中独立的“同次测量”或“同一测量”短句也会启用此检查，显式 false 优先。混合来源先分批。双端区间含两端，单侧按原不等号判断。启用后，<2 与 ≥2 互斥，标 conflict 并复核双方。≤2 与 ≥2 在 2 相交，仅凭相交不能合并。回查原表和实验批次后再裁决。

实体别名以原表为准，保留大小写、数字和括号。task 中独立的“A为Fe2O3”会映射到完整化学式。文字与 entity_aliases 冲突时保留原名并复核，暂不配对。复杂名称请使用字典，核对映射后再汇总。
