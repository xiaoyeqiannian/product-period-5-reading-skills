---
name: scientific-figure-table-interpretation
description: 科研论文原图/子图/字面表格解析；最小闭环与调用路由，模块接口见 references/modules.md。
---

# 科研图表解析

接口见 `references/modules.md`、字段 `references/output-schema.md`、示例 `references/usage-example.md`。

脚本路径相对 /skills/weekly-skill/，执行前切到该目录。

## 硬边界

- 只依据 `/input/case.json`、`/input/task.md` 与包内材料；`/input/**` 原件不得复制到 `/app/output`、Skill 或提交包（`result.json` 内 `source_id`/短引文/定位除外）。
- 必做范围：`organizer_supplied_scope` 的 `required_actual_image_files` 或 `required_image_ids` 每图 + 全部 `required_literal_source_table_ids`/`material.json` 原表；未提供对象只记 `result.unprovided_objects`，不造数值。
- 不编造未读到的像素、数值、单位、误差语义或引用；区分 `direct_observation`/`approximate_reading`/`inference`/`not_reported`/`unreadable`/`conflict`。
- 材料缺失/读不准/工具拒答时保留已完成部分并写明缺口/人工接管；可选模块失败不得抹掉已保存结果。

## 最小可执行闭环（按序，先落盘再补全）

1. **建立清单**：读 `case.json` 的 `case_id`/`task_instruction`/`output_contract`/supplied scope；列出必做原图/原表 source_id/文件/图注或正文位置并核对可读性。
2. **按原合同保存 result.json**。逐字复制 case_id，保留 output_contract 全部字段、层级和类型。顶层 answers 按 questions 原序逐问写值、单位、来源、定位、误差及依据，无法确定也保留位置并说明原因。原表含表头逐格保真。partial 列出具体缺口。下文及生成脚本的嵌套 result.scope/figures/tables/answers、claims、uncertainties 仅作对应合同模板，按题面映射到最终文件。运行：
   ```bash
   python3 scripts/validate_result.py /app/output/result.json --case /input/case.json
   ```
   按错误逐项修复，继续补全。
3. **逐图读取**：查看原图像素，记录标题/子图号/轴名/单位/轴型/起止刻度/图例颜色线型/点柱/误差线/显著性/比例尺/标注；按下方路由只调必要模块。数值图主链：
   ```bash
   python3 scripts/autoscale.py /app/work/autoscale-request.json --output-dir /app/output
   python3 scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
   ```
   把 `autoscale.json` 的 `anchors`、单位与待读像素写入标定请求；`calibrate.py` 产出 `calibration.json` + `digitized.csv`，在 `result.figures` 记录路径与误差口径。
4. **逐表保真提取**：原表逐字保留数字/正负号/上下标/单位/表头层级/行列分组/表注；显式表头与单元格语义用：
   ```bash
   python3 scripts/headers.py /app/work/headers-request.json --output-dir /app/work
   python3 scripts/cell_values.py /app/work/cell-values-request.json
   ```
   每个值回到 `source_id + table_id + row/column`；缺失/空/未检出/未知符号不补零。
5. **交叉核对**：先按图例、轴侧、时间和组别确认同条件。CSV 首列为组名时，PYTHONPATH=scripts，从 feature_answer 导入 compare_metric(slot, rows, group, metric, table)。slot 用原图读数，rows 含表头，metric 抄图中指标名，不带单位；唯一同名“指标 (单位)”列自动换算。同量严格上下限才传 strict_bounds=True，compatible 仅指全区间满足界限。逐格列值和定位，仅实测值作差。within_reading_error 为表观差异，conflict 超出读图界。遮挡不拿表补图，保留可读项。

   **证据与结论**：结论绑定 `kind`、短引文或精确值 `evidence`、`source_id` 与可复核 `location`（如 `Figure 2(b)`、`row=... / column=...`）；近似读数给单位、方法与读数误差，勿混同统计误差；未报告/系统误差写入 `uncertainties`；未提供对象/损坏材料分别写入 `unprovided_objects` 与对应状态。
6. **收口校验**：更新 `result.json` 后再运行 `validate_result.py --case /input/case.json`，确认 `exit 0`、`case_id` 原样、逐问对应、图表齐全、来源可查；只报告实际执行过的检查。

## 调用路由（何时用 / 何时跳过）

| 脚本路径 | 触发与路由 | 可跳过条件 |
|---|---|---|
| scripts/pixel_probe.py | 先测轴；轴心框按线宽内缩为整数半开框再扫描 | 无轴 |
| `scripts/autoscale.py` | 刻度标签可解析时判线性/log10/双轴/分段轴型并产 `anchors` | 无轴/照片；标签 <3 或歧义拒猜并标 `not_reported` |
| `scripts/calibrate.py` | 标定与轴侧；实心点/带帽折线用 feature_answer.py 直写答案 | 无数值读数、仅分类/示意 |
| `scripts/curve_trace.py` | 纯色曲线追踪，需系列 RGB 与半开 `plot_bbox` | 非纯色/照片/无曲线，或 RGB/bbox 不确定 |
| `scripts/legend_match.py` | 按图例色块 RGB 绑定系列与图例标签 | 无图例，或系列标签已由原文逐字给出 |
| `scripts/errorbars.py` | 误差线 center/lower/upper 几何差与 1σ | 无误差线或误差语义/端点不可辨 |
| `scripts/scatter.py` | 散点图按系列色提取标记像素 | 无散点标记或密集重叠无法分辨 |
| `scripts/bars.py` | 实心柱按 RGB/`plot_bbox`/baseline 提取几何 | 非实心柱、无柱图或颜色/基线不确定 |
| `scripts/significance.py` | 显著性括号与比较组，保留原标签 | 无括号，或端点/组配对不唯一 |
| `scripts/boxplot.py` | 箱线图五数概括/须定义/离群点 | 无箱线图或缺少中位线/须端/须定义 |
| `scripts/scale_bar.py` | 显微/照片按水平/垂直比例尺换算长度 | 无比例尺；缺纵向标定时纵向/斜向测量拒答 |
| `scripts/morphology.py` | 显微图按已知前景色统计连通域数量/面积/质心/bbox 与物理换算 | 非显微/无前景，或目标色与边界不确定 |
| `scripts/panel_scope.py` | 多面板 bbox 半开归属与局部像素 | 单面板或无需子图归属 |
| `scripts/panel_probe.py` | 多子图无面板框时按像素轴脊发现面板并编号 | 单面板/已有可信框，或无轴/裁切/重叠图 |
| `scripts/heatmap.py` | 热图沿连续色条把格内色换算为数值 | 无热图，或色条离散/未标定（只描述色） |
| `scripts/stack.py` | legend_patches.py→stacked_bars.py/stack_answers.py；build_result.py | 非堆叠柱或缺同横坐标上下边界 |
| `scripts/spectrum.py` | 光谱峰位/峰高/FWHM 及背景口径 | 无峰，或背景/正峰条件不足（报缺口） |
| `scripts/trend.py` | 已标定点趋势/动力学拟合与残差标准误 | 点数 <3、无趋势问题或 x 不互异 |
| `scripts/integral.py` | 曲线可见区间有符号积分 | 无积分/面积问题，或区间无法分段 |
| `scripts/image_qc.py` | 怀疑过曝/高光饱和时做像素清洗风险检查 | 图像正常/未裁剪/无需质检；结果仅提示 |
| `scripts/headers.py` | HTML 原表显式表头/ID 关联与零基单元格定位 | 原表为无表头纯文本且字段明确 |
| `scripts/cell_values.py` | 原表单元格字面值/数值/上限/LOD/缺失/未知语义分类 | 不提取表格单元格，或表头未明确 |
| `scripts/units.py` | 跨图比较 V/m 前缀换算并保留原误差定义 | 单位相同、无法确认或拒答时不比较 |
| `scripts/validate_result.py` | 每次落盘/更新后契约、coverage、claims 只读复核 | 交付前不可跳过；不替代数值/证据核对 |

## 停止与拒答

- 必做对象均有结果与证据且 `validate_result.py` 通过即收口；固定小案例只调必要模块。
- 脚本 `exit 2`/`status` 为 `partial`/`insufficient_evidence` 时保留有效项与旧 `result.json`，把 refused/缺口、原因与人工接管写入 `claims`/`uncertainties`/`unprovided_objects`；不得默认双轴左侧、不得对对数轴线性插值、不得把未报告误差当零。
- 输入缺失/损坏用 `input_error`，证据不足用 `insufficient_evidence`，有必做对象未处理用 `partial`；只报告实际执行过的检查，不把计划当成功。
