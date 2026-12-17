# SUBMISSION · product-arena-09-0e8befd4 · nanopub-evidence v1.1.0

- 赛道 / 题号：文献阅读（reading）· `product-arena-09-0e8befd4`（Nanopublication）
- Edition：`2026-12`（第 5 期）
- 继承基线：历史提交 `92146`，历史官方分 `70.3333`（来自 `work-a4fa55ceaa`，非本期分数）
- 本次优化 Attempt：`att-646eed57e2`（父 `att-e6218da0b2`，基线 `92146`）
- 公开仓库：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/product-arena-09-0e8befd4>（`GITHUB_URL.txt` 第一行，第二行 `SKILL.md`）
- 评分口径：`human_review_only`。本文件不填写任何自评分；本期官方分由平台异步给出，未出分前不声称提分。

## 好任务：任务理解与完成难点

题面要求把真实文献材料转成可独立复核的原子 claim：每条要有精确证据（原文 quote、页码/行号/偏移）、明确的认识状态（supported/contradicted/conflicting/insufficient/not_reported 等）、不确定性、检索覆盖与变更记录，并同时满足运行时 `result.json` 的 `output_contract`，额外导出 `claims.jsonl` 与 `nanopublications.trig`。任务还限制 Skill 为纯 UTF-8 文本（≤50 文件、单文件 ≤500KB、总量 ≤2MB、无软链接），并要求有公开 GitHub 链接、SUBMISSION 说明以及 20 例合成示例与可执行 demo。

真正的难点不是“写一段摘要”，而是三件事同时成立：

1. **可复核性**：引用必须逐字符可验，行号/页号/源文件哈希不能只靠模型口算；多证据 span 要能分别说明作用。
2. **诚实的状态判断**：纠错/矛盾/未报告/假设/非显著结果不能混成 supported；补充证据不能只对 `supported` 单向检查，`contradicted` 保留支持证据时必须有裁决说明。
3. **运行时可用性**：在 64 次请求、900 秒、16384 token 预算内，让运行时 Agent 能照着 `SKILL.md` 真正执行工具、通过检查并交付机器可读产物，而不是只读一份“方法论”。

## 好作品：v1.1.0 做了什么

### 1. 交付物与边界

- 入口 `SKILL.md`（v1.1.0）按真实运行时契约组织：先读 `/input/case.json` / `task.md`，再索引、定位、审核、校验、导出；明确区分“结构/位置校验通过”和“语义蕴含仍需 Agent/人工复核”。
- `scripts/nanopub.py`：Python 3.9+ 标准库实现 `index / locate / check / export`；支持文本/Markdown/PDF（`pdftotext` 或 PyMuPDF）、源哈希与文本哈希、精确/空白归一化定位、显式角色/介质、自动行号校验、状态对称检查、局部四图 TriG 导出。
- `scripts/demo.py`：可执行两 claim 合成演示，演示多 span 各自 `explanation` 与 context 角色。
- `scripts/selfcheck.py`（新增）：1 份合成正例 + 29 项确定性断言，覆盖错误行号、跨行 quote 的 end 行、quote 篡改、缺 support 角色、supported 携带 contradiction、conflicting 缺 contradiction、contradicted 携带 support 无裁决说明、非法 medium/offset/prefix、OCR 介质警告、多 span 缺解释警告、not_reported 无来源引用警告、源文件被改、导出一致性与内容/发布 IRI 分离等。
- `references/record-format.md`、`method.md`、`examples.md`：同步 v1.1.0 字段、状态规则、校验边界与 20 例合成示例。
- `README.md`、`SUBMISSION.md`、`GITHUB_URL.txt`：安装/快速开始、字段/退出码语义、限制、提交说明与公开链接。
- `references/ab-evidence.md`（新增）：本地合成 A/B 的过程、原始数据与诚实限制。

### 2. 相对历史基线 `92146` 的修复与增益

历史 `92146` 的硬门禁 6/7 通过，唯一失败项是缺少 `GITHUB_URL.txt`；此外其候选包存在多处内容缺口（下列均来自对旧 `scripts/nanopub.py` / `SKILL.md` 的静态阅读和本地复现）：

| 旧版缺口 | v1.1.0 的处理 |
|---|---|
| `GITHUB_URL.txt` 缺失，`SUBMISSION.md` / `README.md` 缺失 | 新增公开仓库链接、提交说明与使用文档；删除与本期无关的 period-4 `REPLAY.md` |
| `locate` 硬编码 `'role': 'support'`、`medium: 'text'`，与 `SKILL.md` 的 OCR/矛盾证据说明冲突 | 增加 `--role support|contradiction|context`、`--medium text|ocr|manual-transcription|table|figure`，并让 `check` 校验 role/medium；OCR 派生却标 `text` 时告警 |
| 定位结果只返回全部匹配，无显式选择记录 | 增加 `--select N --reason`，输出 `chosen`、`rejected`、`selection_reason`、`all_matches`、`ambiguous`，便于人工审计“为什么选了第二次出现” |
| 只输出 `line_start`/`line_end` 不校验，跨行 quote 的结束行可能被误填成起始行 | `check` 按 offsets 重算并拒绝不一致；`selfcheck.py` 含跨行负例 |
| 状态检查只对 `supported` 额外检查，`contradicted` 保留 support 时可通过；`conflicting` 缺说明只静默通过 | 三种状态对称校验：`supported` 不得带未解决 contradiction；`contradicted` + support 必须有 `review_notes`；`conflicting` 缺说明或矛盾角色分别告警/报错；`not_reported` 有界检索说明建议点名 source_id |
| 多 span 只有整体 `entailment`，逐 span `explanation` 可选且未在 demo 展示 | 多 span 缺逐 span 解释时告警；demo/AB 均示范逐 span 解释；`check` 校验非空 |
| `not_reported` 空证据在 JSONL/TriG 中无来源痕迹 | 建议 `review_notes` 点名已检 `source_id` 并告警；导出附 `record-summary.json` 与记录级字段 |
| JSONL 行只含 `case_id/claim/sources`；TriG 只有单 claim 的 `reviewStatus`，缺记录级状态/不确定性/覆盖/变更 | JSONL 行增加 `record_status/uncertainty/coverage/change_records`；新增 `record-summary.json`；TriG 发布信息图增加 `ne:runStatus/ne:coverage/ne:uncertainty/ne:changeRecords` |
| TriG 中 assertion/provenance 与 publication 共用同一个由 claim+sources 计算的 `urn:np:` 基址，但 publication 写入 `created_at`，同一 ID 可对应不同创建时间 | 分离内容 IRI（`assertion/provenance/evidence` 仅由内容哈希，跨导出稳定）与发布 IRI（nanopublication/head/pubinfo 含 `created_at`，再次导出成为新版本而非改写同一 ID）；`selfcheck.py` 断言该性质 |

### 3. 设计取舍

- 不引入外部依赖或网络调用；PDF 优先使用运行时已有 `pdftotext`/PyMuPDF，扫描页仍要求渲染/OCR 并把派生信息写入 `source.metadata.derivation`。
- 校验器只做可判定、可复现的事（结构、哈希、偏移、行号、枚举、状态一致性），不在代码里“自动判断语义真假”；这避免把模型该做的语义裁决写死成硬规则。
- `result.json` 与内部 `claims.json` 分离：运行时先满足真实 `output_contract`，内部规范记录作为旁路证据，不互相覆盖。

## 好效果：可复现的本地证据（非官方分）

以下结果均来自本机实际执行，可由第 4 节命令复现；它们是本地确定性和合成对照证据，**不是**平台官方评测结果，不能折算成官方分数。

| 检查 | 结果 |
|---|---|
| `python3 -B scripts/selfcheck.py` | **29/29 通过，exit 0**（正例 + 上述负例全部按预期被接受/拒绝/告警） |
| `python3 -B scripts/demo.py --out-dir ...` + `check --verify-files` | demo 生成成功，`check` exit 0，`valid=true`，0 errors；仅 1 条预期警告（合成源无作者/年份/DOI） |
| CLI 端到端（`locate --select --role --medium` / `check --report` / `export`） | 均 exit 0；`claims.jsonl`、`record-summary.json`、`nanopublications.trig` 均生成；`locate` 正确返回 chosen/rejected/selection_reason |
| 候选包静态审计 | 11 个 UTF-8 文本文件，总量约 103 KB（103,302 字节），最大文件约 33.7 KB（`scripts/nanopub.py`），无符号链接，无 `__pycache__`/二进制，满足 ≤50 文件/≤500KB/≤2MB 限制 |
| 本地合成 A/B（1 例、同题双 Agent、2026-12-17） | 两臂均覆盖 4/4 目标事实、quote 100% 精确、行号 100% 正确。Skill 臂在**规范结构一致性**上为 6/6（schema、状态枚举、角色/介质、逐 span 解释、结构化 confidence），基线臂为 0/7；Skill 另通过 `check --verify-files` 并产出 JSONL/TriG/summary。代价是该小例上 Skill 约 102s、基线约 12s。完整表与限制见 `references/ab-evidence.md` |

A/B 的结论必须克制表述：在小合成例上，普通 Agent 也能抽对主要事实和 quote；v1.1.0 的**可测增益**集中在“机器可核验的记录一致性、状态对称检查、可审计定位与可复现导出”，而不是宣称语义抽取全面胜出，更不宣称官方提分。真实增益仍需平台固定 case 的对照评测来判定。

## 可核验入口

公开包：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/product-arena-09-0e8befd4>

在 Skill 包目录执行：

```sh
python3 -B scripts/selfcheck.py
TMPD=$(mktemp -d)
python3 -B scripts/demo.py --out-dir "$TMPD/demo"
python3 -B scripts/nanopub.py check "$TMPD/demo/claims.json" --verify-files
python3 -B scripts/nanopub.py locate --index "$TMPD/demo/index.json" --quote 'exposure A' --select 1 --reason 'local check'
python3 -B scripts/nanopub.py export "$TMPD/demo/claims.json" --out-dir "$TMPD/out"
```

本地 A/B 原始产物（不在 Skill 包内，供复核）位于工作目录 `attempts/att-646eed57e2/run/ab/`：

```sh
python3 -B attempts/att-646eed57e2/run/ab/eval/evaluate.py
```

## 诚实声明与限制

- 本期尚未获得官方评分；本文件、README 与 A/B 报告中的数字均为本地检查/合成对照数字，不是官方成绩。
- 确定性工具不判断语义蕴含、原子性、OCR 数字是否正确或文献元数据真伪；这些仍需 Agent/人工审核，`SKILL.md` 与 `references/method.md` 已明确写出。
- PDF 文本提取质量取决于运行时 `pdftotext`/PyMuPDF 与源文件；扫描件必须渲染/OCR 并保留派生信息，本包不内置 OCR 引擎。
- 导出为本地未签名 Nanopublication（四图 TriG），不是 trusty URI、签名或联网发布；`ne:` 词表为本地术语，不冒充标准本体映射。
- 本期正式提交由平台异步评测；在获得官方分之前，不把任何本地自评当作完成分数，也不重复提交旧 `92146`。
