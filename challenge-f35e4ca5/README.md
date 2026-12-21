# scientific-figure-table-interpretation

把科研论文中的原图、子图和字面表格读成结构化、可复核、带单位与精度的结果。

- 公开仓库：<https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/challenge-f35e4ca5>
- 入口：`SKILL.md`（≤8192 B 的最小可执行闭环与调用路由）
- 完整接口手册：`references/modules.md`（30 个脚本的参数、输出、拒答语义与限制）

## 输入 / 输出

- 输入：`/input/case.json`（含 `case_id`、`task_instruction`、`output_contract`、`organizer_supplied_scope`）、`/input/task.md`，以及 supplied scope 指定的原图文件与原表（PNG/JPEG 图片、HTML 原表或文本）。
- 输出：`/app/output/result.json`（必选）；按图型可选产出 `autoscale.json`、`calibration.json`、`digitized.csv`、`legend_match.json`、`errorbars.json`/`errorbars.csv`、`pixel_probe.json`、`panel_probe.json`、`stacked_bars.json`、`morphology.json`/`morphology.csv` 等；中间请求与产物在 `/app/work` 与 `/app/output`。

## 依赖与运行

- Python 3（建议 3.9+）。
- 标准库之外仅依赖 **Pillow**（图像读写与像素扫描）：`pip install Pillow`。
- 需要 Pillow 的 14 个脚本：`feature_answer.py`、`scale_bar_probe.py`、`bars.py`、`build_result.py`（仅 original_pixels 模式）、`curve_trace.py`、`heatmap.py`、`image_qc.py`、`legend_patches.py`、`morphology.py`、`panel_probe.py`、`pixel_probe.py`、`scatter.py`、`significance.py`、`stacked_bars.py`。
- 其余 16 个脚本只用 Python 3 标准库：`autoscale.py`、`boxplot.py`、`calibrate.py`、`cell_values.py`、`errorbars.py`、`headers.py`、`integral.py`、`legend_match.py`、`panel_scope.py`、`scale_bar.py`、`spectrum.py`、`stack.py`、`stack_answers.py`、`trend.py`、`units.py`、`validate_result.py`。

最小流程（完整步骤与参数见 `SKILL.md` 与 `references/modules.md`）：

```bash
# 单图：轴判别 -> 像素标定 -> 按图型可选解析 -> 组装 -> 校验
python3 /skills/weekly-skill/scripts/autoscale.py /app/work/autoscale-request.json --output-dir /app/output
python3 /skills/weekly-skill/scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
python3 /skills/weekly-skill/scripts/build_result.py /input/case.json /app/work/result-request.json /app/output
python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
```

`validate_result.py` 退出码：`0` 通过，`1` 有缺陷（逐条输出），`2` 用法错误；可选 `--check-questions` 与 `--check-cells`（需 case 提供 `question_ids` / `question_cells`）。可选数字化脚本失败不得抹掉已完成的图表/表格结果。

## 脚本清单（30 个）

| 脚本 | 作用 |
|---|---|
| `scripts/autoscale.py` | 从观察到的刻度标签判别 linear/log10/反向/双轴/分段轴型并产出 anchors；轴端倍率/偏移还原；上标指数、小数逗号/千位分隔解析；证据不足拒猜（双轴支持 `axes.y` 的 left/right 与 `axes.x` 的 bottom/top） |
| `scripts/calibrate.py` | 像素→数据坐标标定（线性/log10/反向/断轴/双 y 与双 x 逐点侧别绑定、1σ 误差传播），输出 `calibration.json` + `digitized.csv` |
| `scripts/pixel_probe.py` | 单图轴脊/主次刻度像素位置、前景主色与绘图区候选测量；支持刻度标签按序绑定与上下侧水平轴终点检查 |
| `scripts/panel_probe.py` | 从像素轴框自动发现多面板并输出 plot/scope 两种坐标框 |
| `scripts/panel_scope.py` | 多面板 bbox 半开归属校验与局部像素坐标转换 |
| `scripts/curve_trace.py` | 按系列 RGB 在半开 plot_bbox 内逐列追踪曲线像素；透明像素排除、图例遮罩、歧义列/越界/遮罩截断拒答；可选连续实线缺口模式 |
| `scripts/legend_match.py` | 图例色块与系列颜色/线型/标记的确定性最近邻匹配 |
| `scripts/legend_patches.py` | 从图例区域图像提取有序实心色块并绑定人工标签（支持自动发现图例区域与位置核验） |
| `scripts/feature_answer.py` | 从系列掩码直接生成带单位及定位误差的答案 |
| `scripts/scale_bar_probe.py` | 测量比例尺像素长度 |
| `scripts/errorbars.py` | 误差线 center/lower/upper 三端数字化与对数轴非对称误差；图注统计定义绑定；可选像素端点探测 |
| `scripts/scatter.py` | 不透明实心圆散点标记连通域中心提取（粘连/裁切歧义拒答） |
| `scripts/bars.py` | 单色实心柱体像素几何提取（浮空/粘连/裁切拒答） |
| `scripts/stacked_bars.py` | 堆叠柱按声明系列色自基线向上自动分段像素边界（轴脊/刻度内缘基线校正） |
| `scripts/stack.py` | 堆叠柱单段贡献（标定后 top−bottom 换算） |
| `scripts/stack_answers.py` | 单图/多面板堆叠柱逐段答案生成与跨面板比较（可联合组装必做原表） |
| `scripts/significance.py` | 显著性括号按左右端点所在组绑定比较组（嵌套/缺失拒答，不换算 p 值） |
| `scripts/boxplot.py` | 箱线图五数概括、须定义与离群点（须端不当作极值，缺定义不推断 min/max） |
| `scripts/spectrum.py` | 光谱峰位/峰高/校正峰高与基线校正半高宽 FWHM（未知背景不补） |
| `scripts/heatmap.py` | 沿连续色条采样把格内颜色换算为数值（离散/未标定色条拒答） |
| `scripts/scale_bar.py` | 显微图/照片水平与垂直比例尺独立物理长度换算（缺纵向拒答纵向测量） |
| `scripts/morphology.py` | 显微图像不透明前景连通域计数/面积/质心/bbox 与方向比例尺物理尺寸换算；触边/过小不完整、缺纵向不报物理面积、各向异性等效直径 null |
| `scripts/trend.py` | 已标定点 OLS 线性/log10-y 动力学拟合（斜率/截距/R²/残差标准误/单调性/半衰期/倍增时间），不声称统计显著性 |
| `scripts/integral.py` | 曲线可见覆盖区间的有符号梯形积分（不跨缺口/遮挡） |
| `scripts/units.py` | 同量纲单位与量级换算，数值与误差同步换算（跨量纲拒答） |
| `scripts/image_qc.py` | ROI 前景高光饱和/过曝像素占比检查与风险提示 |
| `scripts/headers.py` | HTML 表头解析：显式 headers/id 关联与隐式 thead/th/scope/rowspan/colspan 网格恢复 |
| `scripts/cell_values.py` | 表格单元格字面值保真与数值/严格上下界/LOD/缺失语义分类（科学记数法、上下标、分组小数） |
| `scripts/build_result.py` | 从标定产物与表头/单元格产物（含原表 HTML 复核、严格界值判断）组装 `result.json`；单图/多图 + 原表；原子替换 |
| `scripts/validate_result.py` | `result.json` 契约、coverage、claims、逐问清单（`--check-questions`）与问题-单元格映射（`--check-cells`）机械复核 |

## 字段与误差口径

- `status ∈ {answered, partial, insufficient_evidence, input_error}`；各脚本另有自身的 `answered`/`partial`/`insufficient_evidence` 约定并以退出码 0/2 表示。
- 像素读数标 `kind=approximate_reading`，带单位与 1σ 不确定度；不确定度只组合像素定位与锚点残差，不含轴标签 OCR 错读、畸变、系列错配等系统误差。
- 误差线 `minus/plus` 是换算后中心与下/上端的几何差，不是新计算的 SD/SEM；误差线重叠/不重叠、`*`/`ns` 均不折算成未报告的 p 值。
- 表格只有 `measured` 可作为实测值；`<` 只报严格上限、`>` 只报严格下限（`< LOD` 保留 `limit_label="LOD"` 不写数值），缺失/未检出/未知符号不补零。
- 未报告/不可辨/冲突分别写 `not_reported` / `unreadable` / `conflict`，不写成事实。

## 限制与失败处理

- 脚本做确定性换算与判别，不做端到端 OCR 读图：轴刻度标签、图例文字、组名等须先由 Agent 从原图实际读到并写入请求；任何脚本只报告它实际计算或校验过的内容。
- 轴型/双轴/分段轴：证据不足（<3 刻度、标签全同、非单调、重复像素、线性与对数无法区分、逗号格式歧义如 `1,000`、对数轴带加法偏移、缺侧/错侧）一律拒答或逐项拒答，不默认另一轴、不跨段 pooled。
- 双 x 轴标定目前只保证标定层（`autoscale`/`calibrate`）；`build_result.py` 仍按 `id` 与 `y_axis` 索引并读取单 x 轴标定，双 x 结果需先明确指定用于组装的单侧或补充映射后再组装。
- `source_html`（原表 HTML 快照）会与表头/单元格产物核对，快照不一致时 `build_result.py` 拒答并保留旧结果；`threshold_questions` / `--check-cells` 会核对问题到单元格的引用，防止同值异行误引用。`threshold_questions` 的标签核对逐段解析完整表头链并只在该链恰有一段精确等于 `metric (unit)` 时采用；零次或多次命中判未决，脚本不猜列、不推断行列语义。
- 抗锯齿、线宽、压缩噪声、重叠曲线、缺失图例或裁切会带来系统误差；相关情况写入 `uncertainties`，无法可靠读取的对象记入拒绝/未报告项并保留已完成部分。
- 图被裁剪、图例缺失、单位不明、过曝、曲线重叠、表格乱码或工具失败时，保留已完成的结构化部分，指出具体对象、失败原因与人工接管位置，不声称执行过未实际执行的渲染/OCR/计算/校验。
