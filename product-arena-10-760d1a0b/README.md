# evidence-literature-graph · v2.1.0

`product-arena-10-760d1a0b`（Reading 15 · Knowledge Graphs from Research Literature）参赛 Skill。

它将给定论文材料转为可查询、可回查原文的文献知识图谱：每个节点与边都保留 `source_id`、段落定位、短引和适用条件，支持显式实体对齐、增量更新、证据路径查询与交付检查。语义抽取由调用 Agent 完成；随包脚本只做可复核的确定性检查、导出与重放。

## 安装与调用

本包只包含 UTF-8 文本，无网络、无外部模型调用、无第三方 Python 依赖。运行时把本目录放到 Skill 加载路径（例如 `/skills/weekly-skill`），然后按 `SKILL.md` 执行：

```sh
SKILL_DIR=/skills/weekly-skill

# 1) 读取 /input/case.json 与真实论文材料后，写入 /app/work/corpus.json 与 annotations.json
# 2) 编译、检查并导出图谱
python3 "$SKILL_DIR/scripts/kg.py" build \
  --corpus /app/work/corpus.json \
  --annotations /app/work/annotations.json \
  --out /app/output

# 3) 执行实际查询（至少 3 个真实问题）
python3 "$SKILL_DIR/scripts/kg.py" query \
  --graph /app/output/graph.json \
  --queries /app/work/queries.json \
  --out /app/output/queries.json

# 4) 回填原始 output_contract 并检查交付物
python3 "$SKILL_DIR/scripts/delivery.py" check \
  --case /input/case.json \
  --result /app/output/result.json \
  --artifacts /app/output/graph.json /app/output/queries.json /app/output/graph.svg \
  --replay /app/output/graph.json /app/output/queries.json \
  --out /app/output/contract-check.json
```

最小合成示例（明确标为示例，不是正式案例答案）：

```sh
python3 -B "$SKILL_DIR/scripts/example.py" --out /tmp/kg-example
python3 -B "$SKILL_DIR/scripts/kg.py" build \
  --corpus /tmp/kg-example/corpus.json \
  --annotations /tmp/kg-example/annotations.json \
  --out /tmp/kg-example/output
python3 -B "$SKILL_DIR/scripts/kg.py" query \
  --graph /tmp/kg-example/output/graph.json \
  --queries /tmp/kg-example/queries.json \
  --out /tmp/kg-example/output/queries.json
```

## 输入与输出

- 输入：`case.json`、`task.md`、`corpus-manifest.json`、原始论文材料与 `environment/resources.yaml` 声明的资源。原题结构与定位符以实际文件为准。
- 中间件：`/app/work/corpus.json`、`/app/work/annotations.json`、`/app/work/queries.json`；schemas 与限制见 `references/interface.md`。
- 输出：`/app/output/graph.json`、`nodes.csv`、`claims.csv`、`graph.dot`、`graph.svg`、`queries.json`、`result.json`、`contract-check.json`（以及题面要求的其他合同字段/产物）。
- `result.json` 必须保留原始 `case_id` 与全部 `output_contract` 字段；`status` 如实取 `success` / `partial` / `cannot_determine` 或合同枚举。

## 关键行为

- **证据绑定**：引文必须能在指定段落原文中定位；拒绝编造引文、悬空端点、跨来源 claim 和不兼容合并。
- **成员级回查**：合并概念保留 `member_key`、原文 `surface` 与来源位置，便于按论文核对原始术语，不把合并当成同指证明。
- **条件化路径**：路径查询的每一步保留原始边和条件；`all_conditions` 强制同一条件在每个 hop 成立，分步过滤不会自动继承为全程条件。
- **交付重放**：`delivery.py check --replay` 用最终图谱重新执行每条 `executed_query` 并和已保存答案比对；支持标准文件名自动发现或显式指定两条路径。
- **增量更新**：`--previous graph.json` 保留既有来源、实体键和 claim；新合并通过 `redirects` 可解析，修正是追加 claim 并记录原因。
- **人工审阅边界**：检查器只证明结构、定位、哈希和重放一致，不证明语义蕴含、实体同指、数值可比性或原始问题完整覆盖。

## 验证

```sh
python3 -B scripts/example.py --out /tmp/kg-example
python3 -B scripts/delivery.py check \
  --case /tmp/kg-example/case.json \
  --result /tmp/kg-example/result.json \
  --artifacts /tmp/kg-example/output/graph.json /tmp/kg-example/output/queries.json \
  --replay /tmp/kg-example/output/graph.json /tmp/kg-example/output/queries.json \
  --out /tmp/kg-example/check.json
```

真实工作目录的本地对照与原始回执见 `SUBMISSION.md` 与工作台证据目录；这些是本地验证，不是平台官方成绩。

## 边界与已知限制

- 抽取质量取决于调用 Agent 是否真正阅读并正确标注原文；脚本不能替代科学语义判断。
- JATS 行内公式/上下标线性化后可能与原 XML 有差异，原 XML 才是数学符号的权威来源。
- 不内置图数据库、不联网、不伪造正式案例输入；材料缺失、解析失败或无法判断时保留诚实状态与可接管位置。
- SVG 仅作确定性证据概览，长标签可能截断；完整字段以 JSON/CSV 为准。
- 公开仓库：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/product-arena-10-760d1a0b>。
