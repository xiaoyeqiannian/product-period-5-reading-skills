---
name: scientific-figure-table-interpretation
description: 科研论文原图/子图/字面表格解析；最小闭环与调用路由，完整模块接口见 references/modules.md。
---

# 科研图表解析

接口见 `references/modules.md`，字段见 `references/output-schema.md`，示例见 `references/usage-example.md`。

## 硬边界

- 只依据 `/input/case.json`、`/input/task.md` 与包内材料；`/input/**` 原件不得复制到 `/app/output`、Skill 或提交包（`result.json` 内 `source_id`/短引文/定位除外）。
- 必做范围为 `organizer_supplied_scope` 中 `required_actual_image_files` 的每张原图 + 全部 `required_literal_source_table_ids`/`material.json` 原表；文字提到但未提供的对象只记 `result.unprovided_objects`，不造数值。
- 不编造未实际读到的像素、数值、单位、误差语义或引用；区分 `direct_observation`/`approximate_reading`/`inference`/`not_reported`/`unreadable`/`conflict`。
- 材料缺失、读不准或工具拒答时保留已完成部分并写明缺口/人工接管；可选模块失败不得抹掉已保存结果。

## 最小可执行闭环（按序，先落盘再补全）

1. **建立清单**：读 `case.json` 的 `case_id`/`task_instruction`/`output_contract`/supplied scope；列出必做原图/原表 source_id、文件、图注/正文位置并核对可读性。
2. **先保存最小诚实 `result.json`**：立即写出 `case_id`（从 `case.json` 逐字复制）、`status`、`result.scope`（`required_images`/`required_tables`/`coverage` 每个必做对象恰好一次、无清单外对象）、最小 `figures`/`tables`/`answers`/`unprovided_objects`、`claims`（`answered`/`partial` 时非空，每条含 `kind`/`evidence`/`source_id`/`location`）与 `uncertainties`；先跑机械复核（调用 #1）：
   ```bash
   python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
   ```
   退出 `1` 按 problem code 修复，`0` 才继续补全；每次更新后保持契约可校验。
3. **逐图读取**：直接查看原图像素，记录标题/子图号/轴名/单位/轴型/起止刻度/图例颜色线型/点柱/误差线/显著性/比例尺/标注；按下方路由只调用必要模块。数值图通用主链：
   ```bash
   python3 /skills/weekly-skill/scripts/autoscale.py /app/work/autoscale-request.json --output-dir /app/output
   python3 /skills/weekly-skill/scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
   ```
   把 `autoscale.json` 的 `anchors`、单位与待读像素写入标定请求；`calibrate.py` 产出 `calibration.json` + `digitized.csv`，在 `result.figures` 记录路径与误差口径。
4. **逐表保真提取**：原表逐字保留数字/正负号/上下标/单位/表头层级/行列分组/表注；显式表头与单元格语义用：
   ```bash
   python3 /skills/weekly-skill/scripts/headers.py /app/work/headers-request.json --output-dir /app/work
   python3 /skills/weekly-skill/scripts/cell_values.py /app/work/cell-values-request.json
   ```
   每个值回到 `source_id + table_id + row/column`；缺失/空/未检出/未知符号不补零。
5. **证据与结论**：每条结论绑定 `kind`、材料短引文或精确值 `evidence`、`source_id` 与可复核 `location`（如 `Figure 2(b)`、`row=... / column=...`）；近似读数给单位、方法与 1σ 口径；未报告误差/系统误差写入 `uncertainties`；未提供对象与损坏材料分别写入 `unprovided_objects` 与对应状态。
6. **收口校验**：更新 `result.json` 后再运行 `validate_result.py --case /input/case.json`，确认 `exit 0`、`case_id` 原样、五顶层字段、coverage 精确、claims 来源与证据合法；只报告实际执行过的检查。固定小案例验收目标为 **≤8 次 Skill 脚本调用、≤120 秒**（固定夹具验收线）。

## 调用路由（何时用 / 何时跳过）

| 脚本路径 | 触发与路由 | 可跳过条件 |
|---|---|---|
| scripts/pixel_probe.py | 先测轴。轴心框按线宽严格内缩为整数半开框再扫描 | 无轴 |
| `/skills/weekly-skill/scripts/autoscale.py` | 有可解析刻度标签，判线性/log10/双轴/分段轴型并产 `anchors` | 无坐标轴/照片；标签 <3 或歧义时拒猜并标 `not_reported` |
| `/skills/weekly-skill/scripts/calibrate.py` | 已核对像素→带单位数值；支持线性/log10/反向/断轴/双轴逐点侧别 | 无数值坐标读数、仅分类/示意内容 |
| `/skills/weekly-skill/scripts/curve_trace.py` | 纯色曲线像素追踪，需系列 RGB 与半开 `plot_bbox` | 非纯色/照片/无曲线，或 RGB/bbox 不确定 |
| `/skills/weekly-skill/scripts/legend_match.py` | 按图例色块 RGB 自动绑定系列与图例标签 | 无图例，或系列标签已由原文明确逐字给出 |
| `/skills/weekly-skill/scripts/errorbars.py` | 误差线 center/lower/upper 三端几何差与 1σ | 无误差线，或误差语义/端点不可辨 |
| `/skills/weekly-skill/scripts/scatter.py` | 散点图按系列颜色提取标记像素 | 无散点标记或点密集重叠无法分辨 |
| `/skills/weekly-skill/scripts/bars.py` | 实心柱体按 RGB/`plot_bbox`/baseline 提取几何 | 非实心柱、无柱图或颜色/基线不确定 |
| `/skills/weekly-skill/scripts/significance.py` | 配对显著性括号与比较组，保留原标签 | 无括号，或端点/组配对不唯一 |
| `/skills/weekly-skill/scripts/boxplot.py` | 箱线图五数概括、须定义与离群点 | 无箱线图，或缺中位线/须端/须定义未知 |
| `/skills/weekly-skill/scripts/scale_bar.py` | 显微/照片按水平与垂直比例尺独立换算长度 | 无比例尺；缺纵向标定时纵向/斜向测量拒答 |
| `/skills/weekly-skill/scripts/panel_scope.py` | 多面板图 bbox 半开归属与局部像素 | 单面板或无需子图归属 |
| `/skills/weekly-skill/scripts/heatmap.py` | 热图沿连续色条把格内颜色换算为数值 | 无热图，或色条离散/未标定（只描述颜色） |
| `/skills/weekly-skill/scripts/stack.py` | legend_patches.py→stacked_bars.py/stack_answers.py；build_result.py | 非堆叠柱，或缺同横坐标上下边界 |
| `/skills/weekly-skill/scripts/spectrum.py` | 光谱峰位、峰高、FWHM 及背景口径 | 无峰，或背景/正峰条件不满足（报缺口） |
| `/skills/weekly-skill/scripts/trend.py` | 已标定点趋势/动力学拟合与残差标准误 | 点数 <3、无趋势问题或 x 不互异 |
| `/skills/weekly-skill/scripts/integral.py` | 曲线可见覆盖区间的有符号积分 | 无积分/面积问题，或区间无法分段 |
| `/skills/weekly-skill/scripts/image_qc.py` | 怀疑过曝/高光饱和时做像素级清洗风险检查 | 图像正常、未裁剪或无需质检；结果仅作提示 |
| `/skills/weekly-skill/scripts/headers.py` | HTML 原表显式表头/ID 关联与零基单元格定位 | 原表为无表头结构的纯文本且字段明确 |
| `/skills/weekly-skill/scripts/cell_values.py` | 原表单元格字面值、数值/上限/LOD/缺失/未知语义分类 | 不提取表格单元格，或表头未明确 |
| `/skills/weekly-skill/scripts/units.py` | 跨图比较需 V/m 前缀换算并保留原误差定义 | 单位相同、无法确认或拒答时不比较 |
| `/skills/weekly-skill/scripts/validate_result.py` | 每次落盘/更新后的契约、coverage、claims 只读复核 | 交付前不可跳过；不替代数值与证据核对 |

## 停止与拒答

- 所有必做对象有结果与证据且 `validate_result.py` 通过即可收口；固定小案例只调必要模块，控制 ≤8 次调用、≤120 秒。
- 脚本 `exit 2`/`status` 为 `partial`/`insufficient_evidence` 时保留有效项与原有 `result.json`，把 refused/缺口、原因和人工接管位置写入 `claims`/`uncertainties`/`unprovided_objects`；不得默认双轴左侧、不得对对数轴线性插值、不得把未报告误差当零。
- 输入缺失/损坏用 `input_error`，材料存在但证据不足用 `insufficient_evidence`，有必做对象未处理用 `partial`；只报告实际执行过的检查，不把计划写成成功。
