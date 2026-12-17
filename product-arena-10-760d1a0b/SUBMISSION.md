# SUBMISSION · product-arena-10-760d1a0b · evidence-literature-graph v2.1.0

- 赛道 / 题号：文献阅读（reading）· `product-arena-10-760d1a0b`（Reading 15 · Knowledge Graphs from Research Literature）
- Edition：`2026-12`（第 5 期）
- 继承基线：往期正式提交 `63674`，官方分 `73`（2026-11-06，来自 `work-64f1b28a84`；非本期分数）
- 本次优化 Attempt：`att-491deaab29`（父 `att-ecbfcd1e61`，基线 `63674`）
- 公开仓库：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/product-arena-10-760d1a0b>（`GITHUB_URL.txt` 第一行，第二行 `SKILL.md`）
- 评分口径：`human_review_only`。本文件不填写任何自评分；本期官方分由平台异步给出，未出分前不声称提分。

## 好任务：任务理解与完成难点

题面要求把给定论文材料转成可查询、可回查原文的文献知识图谱 Skill。三个固定科研案例由平台运行；Skill 自身不得预制正式答案。难点在于四件事同时成立：

1. **抽得准**：节点与关系必须来自论文实际表述，保留研究者、材料、方法、任务、指标、结论等对象及原文位置与短引。
2. **连得对**：关系类型、方向、极性、转述层级和适用条件不能由共现或常识补全；跨论文比较不得混合不同样品、数据集或实验条件。
3. **对得齐**：同一概念跨篇合并要有明确依据，同时保留每篇原文术语与来源；同名异物、别名歧义和不可合并对象必须可见。
4. **查得到、回得去**：至少执行三个真实查询，每个答案能回到最终图谱版本、原始边与段落证据，并诚实给出无法确定或无支持的项。

运行契约还要求纯文本资源（≤50 文件、单文件 ≤500KB、总量 ≤2MB、无软链接）、保留原始 `output_contract` 与 `case_id`、给出真实状态与不确定性，并在提交根目录提供 `SUBMISSION.md` 与 `GITHUB_URL.txt`。

## 好作品：v2.1.0 做了什么

### 1. 交付物

- `SKILL.md`（v2.1.0）：绑定真实输入/输出、证据提取、实体对齐、查询与交付流程；明确语义审阅边界，不把引文定位通过写成科学蕴含。
- `scripts/kg.py`：JATS/JSON 语料归一、证据编译、查询、图谱导出、增量更新；拒绝编造引文、悬空端点、跨来源 claim 和不兼容合并。
- `scripts/queries.py`：一跳、显式 1–3 跳路径、条件比较；保留每条原边、方向、极性与条件，歧义端点要求稳定键。
- `scripts/delivery.py`：JSON Pointer 映射、合同字段检查、产物存在性检查、按最终图谱重放答案并与已保存答案比对。
- `scripts/review.py`：问题×来源覆盖账本与四维语义审阅记录，审阅指纹绑定到 claim 内容。
- `scripts/example.py` + `references/*`：最小合成示例、接口/查询/交付/审阅说明。
- `README.md`、`SUBMISSION.md`、`GITHUB_URL.txt`：安装、调用、验证、边界与公开仓库链接。

### 2. 相对历史基线 `63674` 的三项确定性修复

| 修复 | 基线缺口 | v2.1.0 的处理 |
|---|---|---|
| 成员级原文映射 | 合并后的实体只保留 canonical 名称，查询答案不能逐篇说明原始术语与来源 | `kg.py` 在每条节点证据中保留 `member_key`、`surface`、`source_id`、`paragraph_id` 与 `quote`；节点合并结果不变，交换两篇论文术语归属后可准确回查 |
| 全路径条件约束 | 多跳路径只能逐步设条件，无法要求同一条件在所有 hop 成立，容易把不同温度/条件下的边拼成一条路径 | `queries.py` 支持显式 `all_conditions`，对每条边检查字段存在性与 JSON 类型；不设该字段时保留原探索行为，分步条件仍各自独立 |
| 交付重放校验 | 交付检查只查文件存在与 JSON 可解析，旧答案来自旧图谱也不会被发现 | `delivery.py check --replay` 用最终图谱重跑每条 `executed_query` 并比较完整答案；识别跨版本错配、同版放行、缺失文件告警，并核对 result 链接与重放路径 |
| 交付文档与公开链接 | 基线缺 `GITHUB_URL.txt`、`SUBMISSION.md`、`README.md` | 新增公开仓库链接与提交/使用说明；这是题面明确要求的人工可核对交付物 |

### 3. 设计取舍

- 只做可判定、可复现的检查：脚本验证引文位置、结构、哈希、查询重放与交付完整性，不自动判断语义蕴含或科学优劣。
- 不新增外部依赖或服务；Python 标准库实现，避免运行期安装与网络失败。
- `all_conditions` 仅在显式提供时生效；缺省仍保留逐步查询语义，避免破坏已有调用。
- 不修改冻结的基线答案，也不隐藏无法确定/冲突项；新检查只让错配可见。

## 好效果：可复现的本地证据（非官方分）

以下均为本机实际运行，不是平台官方评测结果，也不能折算为官方分数：

| 检查 | 结果 |
|---|---|
| 成员映射五组对照 | `splitA`/`splitB`/`control`/`left`/`right` 五组中，`member_key`、`surface`、来源与段落逐项可回查；交换 P 与 buffer P 归属后映射随论文交换；去除新增字段后 `graph.json` 与基线一致 |
| 温度路径五组对照 | 全程 `all_conditions={"K":300}` 仅返回 `P1→P3`；不限条件仍返回三条路径；分步 300/350 K 仅命中相应边；全程 350 K 无命中；旧五条查询结果逐项相同 |
| 交付版本配对 | 20-20、25-25 同版通过；25-20、20-25 均报 `needs_attention`（q1 内容差异、q2 状态差异，退出码 2）；25-missing 保留 missing/empty 告警；路径问题的 5 条 `query_replay` 全 `match=true` |
| 示例与静态约束 | `example.py` 可生成合成示例；候选 14 个 UTF-8 文本文件、无符号链接、最大文件约 25KB，满足文件数与体积限制 |

原始回执：`attempts/att-3dfe189bff/run/20261217T143427Z/members-receipt.json`、`attempts/att-5adaeea1eb/run/20261217T143430Z/paths-receipt.json` 与 `results.json`、`attempts/att-ecbfcd1e61/run/20261217T143436Z/delivery-receipt.json`；三条假设的独立复核由非作者席位执行。

## 可核验入口

公开包：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/product-arena-10-760d1a0b>

在 Skill 包目录执行：

```sh
python3 -B scripts/example.py --out /tmp/kg-example
python3 -B scripts/delivery.py check \
  --case /tmp/kg-example/case.json \
  --result /tmp/kg-example/result.json \
  --artifacts /tmp/kg-example/output/graph.json /tmp/kg-example/output/queries.json \
  --replay /tmp/kg-example/output/graph.json /tmp/kg-example/output/queries.json \
  --out /tmp/kg-example/check.json
```

## 诚实声明与限制

- 本期尚未获得官方评分；本文件、README 与验证回执中的数字均为本地检查/合成对照结果，不是官方成绩。
- 确定性检查不证明实体同指、科学蕴含、数值可比性或原始问题被完整覆盖；这些仍需调用 Agent 与人工审阅。
- `delivery.py check` 自动重放比较的是已保存答案与其嵌入查询；不检查遗漏题目或题意改写，人工须对照原始问题清单。
- 路径条件要求字段存在且 JSON 类型一致；缺失或异类型条件不会被当作匹配。
- 运行期只使用给定材料；不联网、不抓取额外论文、不补造图像/附件/底层数据。
- 本期正式提交由平台异步评测；在获得官方分之前，不把任何本地自评当作完成分数，也不重复提交旧 `63674`。
