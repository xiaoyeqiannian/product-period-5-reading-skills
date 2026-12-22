# Formula Parse, Explain, and Verify

## 好任务 / The problem

科研论文里的公式是评审、复用和复现的核心，但通用 agent 读公式时常把结构压平成一行，丢
掉上下标、括号层级、希腊字母和单位；符号按常识补定义而不指回原文；把未给出的推导写成
作者结论；算数值时悄悄丢掉单位、甚至在分母为零或 `log(≤0)` 处照常给数值。更隐蔽的是，
当案例同时给出出版商 XML 原稿与派生的公式子集时，通用 agent 常按显示编号而非 `source_id`
对齐，把漏掉的、错位的、重复的公式当成一致。这些错误在文献阅读里不可接受，因为结论
必须能回到原文证据、能由他人复跑。

本 Skill 围绕一个真实、高频、输入输出明确的子场景：从论文文本 / 公式 XML/MathML /
LaTeX / 公式图像出发，做结构保真的公式转录、可指回原文的符号账本、带假设的推导说明，
以及对可计算公式的数值代入核验。目标是把「认得准、讲得清、推得顺、算得回」四件事变成
一套可复核、可重跑的步骤。

## 好作品 / How it works

Skill 本体是 `SKILL.md`（含用途、调用方式、输入输出、异常处理与固定开场纪律），核验脚本
为 `scripts/formula_check.py`（数值代入 + 量纲 + **定义域守卫**）与 `scripts/xml_check.py`
（MathML→LaTeX + **跨界 source_id 核对**），并附 `references/output-schema.json`、
`references/formula-checklist.md` 与 `examples/illustrative-walkthrough.md`。流程分六步：

1. **固定开场**：先读 `/input/case.json` 与 `/input/task.md` 的 `output_contract`，立刻写
   `/app/output/result.json` 的骨架（`status: partial` + 每个契约字段的空壳），此后每填一个
   对象就重写一次，保证任何时刻结果文件都是可解析 JSON——运行中途崩溃也不得零分。
2. **圈定范围**：先盘点材料，把每个请求对象归为 present / absent / unreadable，并记录
   artifact 与定位。
3. **结构保真转录**：按 MathML 结构（`mfrac`→`\frac`、`msup/msub`→`^/_`、`mtable`→矩阵）
   转 LaTeX，保留上下标、括号层级、分式、根式、求和/积分上下限、矩阵/向量、分段与编号，
   不做文本压平。当案例同时提供 `publisher-source.xml` 与 `source-formulas.xml` 时，两者都
   转换并保留 `source_id` / `xml_path` / 显示编号，再用 `xml_check.py crosscheck` 按
   `source_id` 逐一核对，把 matched / mismatched / missing 都写进结果。
4. **符号账本**：每个符号记录 symbol / role / definition / unit / domain_or_range /
   `first_definition`（含原文逐字引文）与 `provenance`（原文定义 / 上下文推断 / 常识），
   缺定义的标 `unknown` 而不是默认「显然」。
5. **推导说明**：只按原文给出的步骤拆解，每步记录 from / to / operation / 假设 / 近似 /
   边界条件 / `basis`（原文步骤 vs 推断步骤）/ 跨公式依赖；原文未给推导则标
   `insufficient_evidence`。
6. **数值核验 + 定义域守卫**：只代入有值且有单位的量，用 `formula_check.py` 算表达式、
   传播单位、检查量纲一致，并在代入**之前**检查定义域——分母为零、`log(≤0)`、`sqrt(<0)`、
   复数或溢出结果返回 `error` 并附 `domain_issues`，绝不当作「通过」；缺值标
   `not_computable` 而非填 0。

## 好效果 / Expected effect

相对不加 Skill 的基础 agent，本 Skill 针对六类已知失败模式做针对性反向：

| 基础 agent 常见失败 | 本 Skill 的对应处理 |
|-|-|
| 公式压平成一行，丢上下标/括号/单位 | 结构保真转录 + 逐项自检（括号配对、逐字符出现、项数一致、单位不吞进数字）|
| 符号按常识补定义，不回原文 | 符号账本带 `provenance` 与逐字引文，原文缺定义标 `unknown` |
| 把未给出的推导当作者结论 | 每步 `basis` 区分原文步骤与推断步骤，缺推导标 `insufficient_evidence` |
| 算数值时丢单位 / 未知填 0 | 单位传播 + 量纲/数量级检查，缺值标 `not_computable` 而非填 0 |
| 分母为零、`log(≤0)`、溢出仍报数值 | 定义域守卫在代入前检查，返回 `error` + `domain_issues` |
| 派生公式子集按显示编号对齐、漏号错位不报 | `xml_check.py` 按 `source_id` 交叉核对，mismatch/missing 全部写入结果 |
| 运行中途崩溃、无任何结果 | 固定开场保证结果文件从一开始存在并持续更新 |

质量增益与效率增益以平台固定 3 案例、基础 Agent / Skill Agent 同条件对照与可核验记录为准，
本说明不自报基准分数或预先答案。每个结论都附原文定位，可被评审者按记录复跑。