# 文献文档解析 Skill —— 提交说明

## 好任务

科研 PDF 的解析难点不在「能不能抽出一段文字」，而在**抽得全、排得对、拆得清、核得回**：双栏与多栏论文的串栏错行、页眉页脚混入正文、有框/无框参数表与跨页续表丢失行列结构、公式上下标与希腊字母失真、扫描页无文字层，都会让后续翻译、问答、参数比对读到错误依据。本题的 3 个固定案例由平台在相同输入上对比基础 Agent 与加载本 Skill 的 Agent，要求交付**可复核、可回源**的结构化结果。

本 Skill 解决的真实问题是：**让 Agent 把科研 PDF 读成带物理页、bbox 与原始字符证据的结构化结果，并如实区分「机器候选」「已人工核对」「读不出/不确定」**，而不是给一段看起来像全文的文本，或凭上下文猜测补齐缺失的数值与单位。

## 好作品

Skill 本体是 `SKILL.md`，核心是可执行、只读的解析器 `scripts/parse_pdf.py`（v1.1.0），输入为 `/input` 下的 PDF 与 `case.json`，输出 `/app/output/result.json`（保留 `case_id` 与 `output_contract` 全部字段）及逐文档证据目录。关键流程：

1. **字面提取与证据**：每块文字保留物理页、bbox、阅读顺序；每页另存 `pNNNN-characters.json`（字体、字号、坐标）与 `pNNNN-words.json`，不静默删除内容、不展开连字。
2. **阅读顺序**：单词按基线与水平沟槽聚成视觉行，识别持续空白沟槽判定双栏/多栏，全宽锚点（标题、题注）切分栏带，递归读取列带；不把相邻栏拼成一句，行级块保留原文换行。
3. **页眉页脚与参考文献**：跨页重复或纯页码的边缘行标记为 `running_header` / `running_footer`，原样保留在 `marginalia_candidate`；`references` / 章节标题仅整行匹配，摘要里的散文 `references` 不误判。行级块是「候选」，层级与段落由 Agent 按复核后的 block ID 构建。
4. **复杂表格**：有框表用 pdfplumber 线交点还原合并单元格与多级表头，导出 HTML/JSON（带 `row`/`col`、`rowspan`/`colspan`、页与 bbox）；无框表不做全页猜测，而是先目视圈定题注与区域，用 `scripts/region_table.py --page --bbox`（可 `--columns` 给定列界）在局部运行 pdfplumber 文本策略，逐格对照裁剪图，避免把双栏正文误判成表。空单元格文本是「观察到的空」，不是 `0`；缺失列界是未决，不是「合并单元格」。
5. **跨页续表**：仅在题注/续接词、列几何与表头语义都一致时才提示连接，始终保留逐页片段并标记 `verified=false`；仅重复表头不足以判定为同一张表。
6. **公式与特殊字符**：`pNNNN-characters.json` 保留原始字符的字体/字号/上下边界，用较小字号、高于/低于相邻基线的字形区分上下标；输出可读符号或忠实裁剪图，不确定时标 `unreadable`/`uncertain`，不凭空发明符号、不从上下文重建推导。
7. **图片与矢量图**：PDF 可含无嵌入图片的矢量图；保留图框/图注 bbox、标签与源裁剪图。`images` 数组只是嵌入图片区域，不是完整图目录（仅当 case 明确要求时才复现科学图）。
8. **OCR 与回退**：仅对无原生词页面尝试 Tesseract（`--ocr --lang`，按已安装语言选），OCR 结果与置信度分开保存、单独标注，不作为原生文本；单页 OCR 上限 90 秒。pdfplumber 不可用时用 Poppler（`pdfinfo`/`pdftotext -bbox-layout`/`pdftoppm`）做人工复核回退。
9. **异常与边界**：加密/损坏 PDF、缺库、非法页码返回退出码 2 并留诊断 JSON；页级错误保留其余页并报部分文档；零文本触发扫描/空白告警；页数截断显式报告。`scripts/check_contract.py` 机械核对结果契约（含 JSON Schema 与 `json_schema` 包装），`manual_review_required`/退出码 2 不是通过，仍需逐字段人工核对。

适用条件：科研论文/报告的 PDF 结构化解析、参数与表格提取、原文证据核对；不承诺自动公式理解、完整图目录或端到端 OCR 精度。依赖 `requirements.txt` 固定版本（pdfplumber 0.11.9、jsonschema），无需任何 API 凭证，全部离线运行。

## 好效果

**与基础 Agent 的对照设计**：平台在相同 3 个固定案例上分别运行基础 Agent 与加载本 Skill 的 Agent。本 Skill 强制解析器先产出逐页字面证据与候选结构，再要求 Agent 对每个候选做视觉/语义复核；相比直接让模型「读 PDF 写总结」，它把物理页、bbox、原始字符、表格单元格和公式上下标固定在可回查的文件里，减少漏行、串栏、表格错列与符号失真，也减少人工重新打开 PDF 逐页校对和格式转换的成本。

**本地可复算的增量对照（合成夹具，仅诊断，非官方分）**：`scripts/make_example.py` 生成两栏 + 合并单元格的合成 PDF，`scripts/parse_pdf.py` 输出 `document.json` / `document.md` / `review.html` / 字符与单词 JSON / 原图与编号覆盖图，作为可重复的最小可复现示例。合成夹具只证明确定性行为、零编造与负控不误报，不冒充真实期刊泛化；真实案例的正确性与相对白板的增益由平台固定 3 案例对照判定。

**交付完整性**：本包为纯文本 Skill 资源（无二进制、无符号链接、无凭证），含 `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`references/review.md`、`requirements.txt` 与 4 个脚本；公开 GitHub 链接见 `GITHUB_URL.txt` 第一行，指向本作品目录（第二行 `SKILL.md` 为该链接下的相对路径）。