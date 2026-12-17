# 多文档比较与整合 Skill 提交说明

## 好任务

本题解决的是科研阅读中“多篇论文放在一起却对不齐”的真实问题：同一结局在不同论文里可能使用不同的平均口径、单位、量表方向、研究人群或预算/污染物条件；重复报告和共享对照组又会让样本数被重复计算；文字结论往往脱离原文定位，无法逐格复核。本作品针对这些问题，把一个可被 Agent 调用的多文档阅读与整合流程做成可复用 Skill，而不是提供预制答案或正式测试输出。

## 好作品

`SKILL.md` 是入口，描述用途、适用条件、调用方式、输入输出、增量交付和异常处理。核心流程分三步：

1. **先清点、再抽取**：读取实际 `/input/case.json`、`task.md`、`comparison-workorder.json` 和全部语料文件，用实际文件内容而非领域标签；保留 `source_document_id` 与 `paragraph_id`，无原编号时生成可复现的本地定位符并披露。字段字典 `references/fields.md` 覆盖对象、数据、方法、条件、指标、结论、局限；缺失区分 `not_reported` / `unreadable` / `ambiguous` / `inapplicable`，绝不把缺失写成 0。
2. **先对齐六道门槛、再比较**：逐对检查 task、metric、units、material、pollutant、budget 以及工作单附加条件，三值判定 `comparable` / `not_comparable` / `undetermined`；只有在条件相容、有正证据且数据独立时才有资格合并，否则在匹配子组内做对照。`scripts/compare.py` 处理 F1 别名与平均方式、量表方向和十进制反向计分，未知或越界一律不判优。
3. **带证据综合与复核**：`references/claim.md` 模板要求每条结论记录支持、反例、缺失、未解决冲突和适用范围；`scripts/audit.py` 用独立抽取的登记表核对引文、角色、文档清单、研究/终点身份、冲突对和数值/方向冲突；`scripts/validate_result.py` 检查 `result.json` 的契约字段、`case_id` 与定位符。`scripts/survey_corpus.py` 提供确定性的文档/段落清点，`scripts/count.py` 处理重复报告、缺失/冲突分母和已知研究交集。

交付资源均为 Python 3 标准库文本脚本，无网络依赖；`references/usage.md` 给出完整调用步骤、依赖、输入输出、限制和失败处理，`references/checklist.md` 给出自查评分表，`references/minimal-example.md` 给出**明确标注为合成示例**的最小调用与示意输出，`references/result-template.json` 提供缺失契约时的回退结构。

## 好效果

本作品主要减少四类常见返工：把不同定义的同名指标（如 micro/macro F1）误判成可比、把重复报告/共享对照样本重复计数、把缺失或不可读数据写成事实、以及结论脱离原文定位。它通过同一套字段定义、显式比较条件和本地可复跑的计数/比较/审计脚本，使每条结论都能回到具体文档与段落；相比无结构的通用提示，结果更适合抽样核对和加入新论文后增量更新。本地合成案例复核覆盖 F1 排序反转、反向量表/十进制精度、未知研究身份、文献角色、重复引文、越界范围和已知交集计数，脚本均给出预期的保守结果。正式案例得分以平台外部 Harbor 评测机实际运行与评分为准；本说明不声称任何官方分数。

## 文件清单与范围

- `SKILL.md`：Skill 入口与工作流。
- `README.md`：目录导航与最小运行说明。
- `references/fields.md`：字段字典、六 gate 规则与审计输入说明。
- `references/claim.md`：综合结论、比较表与门控输出模板。
- `references/checklist.md`：自查/评分维度核对表。
- `references/usage.md`：调用、依赖、输入输出、异常处理和限制。
- `references/minimal-example.md`：合成最小调用示例（非正式案例）。
- `references/result-template.json`：回退输出结构模板。
- `scripts/survey_corpus.py`、`count.py`、`compare.py`、`audit.py`、`validate_result.py`：可复用文本脚本。
- `GITHUB_URL.txt`：公开作品目录链接。

本说明及全部提交文件不含账号凭证或 API Key；提交包只含文本文件，不包含正式测试答案或正式测试输出。
