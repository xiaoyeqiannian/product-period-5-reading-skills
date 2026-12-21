# 模块手册（30 个脚本的完整接口、参数、拒答语义与限制）

本文件是把完整模块说明从主提示 `SKILL.md` 分层迁出后的手册；主提示只保留真实图解析的最小可执行闭环、调用路由与停止条件。
逐项需要某模块时，先在下表确认触发条件与可跳过条件，再在本文件下半部分查完整调用示例、参数、输出字段与拒答语义。

## 30 模块索引

实心标记或带帽折线直写逐问答案见末节 feature_answer.py。


真实栅格图上轴脊、刻度线和系列主色未知时，先用同目录 `pixel_probe.py`（仅标准库 + Pillow）客观测量像素几何，不要靠肉眼估像素；它只测轴线/刻度像素位置、背景与前景主色、绘图区候选，不读刻度数值、不猜系列身份：

```bash
python3 /skills/weekly-skill/scripts/pixel_probe.py /app/work/pixel-probe-request.json --output-dir /app/output
```

请求示例 `{"image": "/app/work/figure.png", "roi": [x_min, y_min, x_max, y_max]}`（`roi` 为半开区间、默认整图，越界即拒答）。内向刻度（`direction="in"`，常见于 MATLAB/Origin 或 matplotlib `tick_params(direction="in")`）须显式传 `"tick_direction": "in"`：脚本从轴脊内缘向绘图区内扫描短暗中性段作为刻度，并用全跨度长度/对侧轴脊排除深色网格线；默认省略或 `"out"` 时内向分支完全不启用，旧请求的输出与行为逐字节不变；`tick_context` 只用于外向刻度，与 `in` 同用拒答。与垂直轴脊重合的角端刻度（刻度位置恰在轴脊上）与轴脊不可区分，不会也**不得**被计为独立刻度。输出仅在显式传入 `tick_direction` 时附加同名字段与内向扫描不确定性。输出 `pixel_probe.json`：`axis_lines`（`vertical`/`horizontal` 各轴线的 `position`、`span`、`coverage`）、`ticks`（`left`/`right`/`top`/`bottom` 的 `major`/`minor` 位置与 `length_pixels`，按外伸长度区分主次）、`main_colors`（精确 RGB、像素数与 `bbox`，用于给 `curve_trace.py`/`legend_match.py` 的 `series_color`）与 `plot_bbox`（轴脊中心矩形）。坐标是零基图像像素索引；按 ROI 运行时输出已换算回整图坐标。`plot_bbox` 是浮点轴脊中心坐标，交给只接受整数半开框的 `curve_trace.py`/`bars.py`/`panel_scope.py` 前必须转换：取严格位于轴脊内侧的整数范围（如 `x_min=ceil(left)+1`、`x_max=floor(right)`、`y_min=ceil(top)+1`、`y_max=floor(bottom)`，并按实际线宽确认不把轴脊像素纳入扫描区），同时排除刻度文字、图例与标注或另行传 `legend_masks`，不得把浮点坐标或轴脊本身当作扫描区。把 OCR/读图得到的刻度标签按原顺序写入请求的可选 `labels`（如 `"labels": {"left": ["160","140","120","100","80","60","40","20","0"]}`，仅字符串、按像素递增顺序，不接受坐标），探针会把标签逐位绑定到该侧主刻度并在输出 `labeled_ticks`（`[{"pixel": ..., "label": ...}]`）中给出，可直接填入下方 `autoscale-request.json` 对应轴的 `ticks`；标签数必须等于该侧实测主刻度数（把次刻度或漏/多标签当标签会计数不符），无刻度侧、空/非字符串标签、非法侧别或探针非 `answered` 时一律退出 2 且不输出部分映射；未传 `labels` 时旧输出不变。也可以按原方式手写 `pixel + 标签` 映射到 `ticks` 的 `position`；`status` 为 `insufficient_evidence`（空白/照片/无轴/损坏/越界 ROI）或 `partial` 时不得编造刻度或绘图区，退回人工核对或标 `not_reported`。探针是抗锯齿/线宽/网格/文字敏感的像素启发式，须在 `uncertainties` 记录估计残差。


**多面板像素发现（panel_probe.py）** 处理多子图/多面板图时，若没有可信的人工面板框，先用 `panel_probe.py`（仅标准库 + Pillow）从图像像素自身的长暗中性轴脊线段发现面板轴框，不要靠肉眼估框；它区别于"给框归属"工具——人工/ organizer 给定面板框做点归属与局部坐标仍由 `panel_scope.py` 完成。运行：

```bash
python3 /skills/weekly-skill/scripts/panel_probe.py /app/work/panel-probe-request.json --output-dir /app/output
```

请求为 `{"image": "figure.png", "roi": [x_min, y_min, x_max, y_max], "min_panel_px": 24, "labels": ["A", "B"]}`（仅允许 `image`/`roi`/`min_panel_px`/`labels` 四个键，未知键拒答）：`image` 必需，相对路径按请求文件所在目录解析，缺失/不可读/损坏即拒答；`roi` 可选，半开整数框、默认整图，非整数/倒置/越界拒答；`min_panel_px` 可选整数（默认 24，须 ≥4 且不超过 ROI 短边），面板宽高均须达到该最小值；`labels` 可选，必须是非空且逐项非空的字符串数组，仅在发现面板后按数量严格绑定。校验顺序固定：请求字段 → 图像路径与解码 → ROI → `min_panel_px` → `labels` 形状 → 像素发现 → `labels` 计数；任一步失败都以 `status="insufficient_evidence"`、`panels=[]`、退出 2 拒绝整请求，绝不输出部分面板。输出 `panel_probe.json`：`status`（`answered`/`insufficient_evidence`）、`reason`、`image_size`、`roi`、`panel_count`、`labels_bound`、`panels`、`note`、`uncertainties`。每个面板含 `id`（`panel-1`…）、`index`（0 基）、`order`（1 基，行优先阅读顺序）、`plot_bbox`（全图坐标的浮点轴脊中心矩形 `[left, top, right, bottom]`；非零 ROI 时已换算回整图坐标，与 `pixel_probe.py` 的 `plot_bbox` 同口径，单面板同图应在 1px 内一致（抗锯齿/线宽可能带来约 0.5–1px 差异））、`scope_bbox`（严格位于轴脊内侧的全图半开整数框 `[x_min, y_min, x_max, y_max)`，只供 `panel_scope.py` 做点归属，不等同也不得替代 `plot_bbox`，不得拿来标定）、`plot_bbox_space`/`scope_bbox_space` 与 `detected_sides`；传入 `labels` 时每项另含 `label` 及 `label_binding="positional_count_bound_not_text_ownership"`。`id`/`index`/`order` 只是像素几何的行优先阅读顺序编号，不证明印刷的子图字母、标题、图例或图注文字属于哪个面板；`labels` 只按数量位置绑定，不校验画面文字内容，不得把编号当作文字归属证据。发现规则：长暗中性轴脊线段配对为闭合四边轴框，或带附着短刻度线的三边/两边开口轴框（如公共堆叠柱图 80/160dpi 缺底轴但带左侧主刻度，仍按其轴脊范围发现单面板）；相邻面板共用边界时在垂直交叉处切分边界，四面板共点网格交点需四象限均有面板否则按重叠拒答。空白（无前景像素）、照片/无轴/仅短轴、缺边且无刻度、互相重叠或嵌套轴框、被 ROI 或图像边界截断的轴框（含任一长脊线贴边）、图像无法解码、非法 ROI、`min_panel_px`/`labels` 形状非法、`labels` 数量与实测面板数不符（含多/少标签）均 `status="insufficient_evidence"`、`panels=[]`、退出 2，不得猜布局或退回给框推断。所有坐标为零基图像像素索引（像素 (x,y) 中心在 (x,y)，x 向右、y 向下）；抗锯齿、线宽与刻度可带来约 ±1px 偏差，须在 `uncertainties` 记录。

| 脚本路径 | 用途与调用路由 |
|---|---|
| `/skills/weekly-skill/scripts/autoscale.py` | 从已观察刻度标签判别线性/log10/双轴/分段轴型并提取 anchors；标签不足或不唯一时拒猜 |
| `/skills/weekly-skill/scripts/calibrate.py` | 把已核对像素换算为带单位数据坐标（线性/log10/反向/断轴/双轴逐点侧别、1σ 误差传播、输出 calibration.json + digitized.csv） |
| `/skills/weekly-skill/scripts/curve_trace.py` | 按给定系列 RGB 与半开 plot_bbox 追踪纯色曲线像素；缺色/越界/遮挡按拒答或 partial |
| `/skills/weekly-skill/scripts/legend_match.py` | 按图例色块 RGB 最近邻匹配系列与图例标签；歧义/无图例拒猜 |
| `/skills/weekly-skill/scripts/errorbars.py` | 误差线 center/lower/upper 三端数字化的几何差与 1σ 传播；对数轴不强行对称 |
| `/skills/weekly-skill/scripts/scatter.py` | 散点标记像素提取（给定系列颜色/绘图区；默认精确实心圆/显式 hollow；可选 `antialiased=true` 软覆盖率抗锯齿实心圆并输出加权质心/等效直径）；无标记、裁切、粘连或形状可疑时拒答/记 ambiguous |
| `/skills/weekly-skill/scripts/bars.py` | 实心柱体像素几何提取（给定系列颜色/plot_bbox/baseline）；虚浮/堆叠/贴边记 refused |
| `/skills/weekly-skill/scripts/significance.py` | 显著性括号与比较组绑定；端点/组不唯一或遮挡时整体 insufficient_evidence |
| `/skills/weekly-skill/scripts/boxplot.py` | 箱线图五数概括、须定义与离群点；缺中位线/须端或定义未知拒答 |
| `/skills/weekly-skill/scripts/scale_bar.py` | 显微图/照片水平与垂直比例尺独立换算物理长度；缺纵向标定时纵向测量拒答 |
| `/skills/weekly-skill/scripts/scale_bar_probe.py` | 从像素定位唯一轴对齐实心比例尺并测 p1/p2/length/thickness；只做像素几何，拒猜透明/多尺/粘连/裁切/斜向/过厚 |
| `/skills/weekly-skill/scripts/morphology.py` | 显微图像不透明前景连通域计数/面积/质心/bbox 与方向比例尺物理尺寸换算；触边/过小不完整、缺纵向不报物理面积、各向异性等效直径 null |
| `/skills/weekly-skill/scripts/pixel_probe.py` | 单图轴脊/刻度（可选 `tick_direction="in"` 内向刻度）/主色/绘图区候选测量（给定 ROI）；不读标签、不猜系列；plot_bbox 为浮点轴脊中心 |
| `/skills/weekly-skill/scripts/panel_probe.py` | 从像素轴框自动发现多面板（不靠给框）；输出全图轴脊中心 plot_bbox 与 panel_scope 用半开 scope_bbox；异常图/重叠/裁切/标签计数不符拒答 |
| `/skills/weekly-skill/scripts/panel_scope.py` | 多面板 bbox 半开归属与局部像素；未知/越界/跨面板点记 refused |
| `/skills/weekly-skill/scripts/heatmap.py` | 沿连续色条采样把格内颜色换算为数值；离散/未标定色条只描述颜色 |
| `/skills/weekly-skill/scripts/stacked_bars.py` | 堆叠柱按声明系列色自基线向上自动分段像素边界；提供轴脊/底部刻度内缘基线解析（整数倍放大、粗轴脊）；缺色/断层/裁切/基线错/同色不可辨记 refused |
| scripts/stack_answers.py | 单图线性轴逐段回答；支持整数倍最近邻放大与粗轴脊的基线内缘校正 |
| `/skills/weekly-skill/scripts/stack.py` | 堆叠柱单段贡献（标定后 top−bottom）；缺边界记 insufficient_evidence |
| `/skills/weekly-skill/scripts/spectrum.py` | 光谱峰位/峰高/半高宽 FWHM（sample/reference/corrected 口径）；可选多峰列表与逐峰谷限半高宽；背景未知或非正峰不补 |
| `/skills/weekly-skill/scripts/trend.py` | 已标定点趋势/动力学拟合（linear/log10_y、half_life/doubling_time）与残差标准误 |
| `/skills/weekly-skill/scripts/integral.py` | 曲线覆盖区间有符号梯形积分（按断轴/遮挡/缺测分段，仅可见覆盖面积） |
| `/skills/weekly-skill/scripts/image_qc.py` | 图像过曝/高光饱和像素检查；只提示清洗风险，不推断传感器原因 |
| `/skills/weekly-skill/scripts/headers.py` | HTML 表显式表头/ID 关联解析或无 headers 属性时的隐式 HTML 表头网格恢复（thead/th/scope/rowspan/colspan；headers.json 零基 td 序号与完整表头路径） |
| `/skills/weekly-skill/scripts/cell_values.py` | 表格单元格字面值保真与数值/对称±不确定度/严格上界/严格下界/LOD/缺失语义分类（科学记数法上标/^、U+2212 前导负号、分组小数、下标拒解析） |
| `/skills/weekly-skill/scripts/legend_patches.py` | 图例色块像素提取与人工 labels 按布局绑定系列色（同色/近色/数量不符拒答） |
| `/skills/weekly-skill/scripts/units.py` | SI 前缀与复合单位换算（V/m 旧路径兼容；保留原单位与误差定义；拒答时不比较） |
| `/skills/weekly-skill/scripts/validate_result.py` | 结果契约与 coverage/claims 只读机械复核（最终完成闸门，不替代数值与证据核对） |
| `/skills/weekly-skill/scripts/build_result.py` | 从标定产物与表头/单元格产物组装 result.json（单图/多图 sources + 可选 tables；按原文复算表值/上限；原子替换） |

> 依赖说明：除 Python 3 标准库外，以下 12 个图像/像素脚本需要 Pillow（`pip install Pillow`）：`bars.py`、`curve_trace.py`、`heatmap.py`、`image_qc.py`、`legend_patches.py`、`morphology.py`、`panel_probe.py`、`pixel_probe.py`、`scale_bar_probe.py`、`scatter.py`、`significance.py`、`stacked_bars.py`；其余 17 个脚本仅使用标准库。

> 底本全文保真附后（原 `SKILL.md` 43,242 B，sha256 `28db4a57586ed376c6ff069d170c990c8edc6f6d8272e61a1a90767d7b459842`）；全部脚本路径、调用示例、参数、拒答语义与限制均完整保留，未删改原脚本行为。

---

## 附：完整说明全文（来自底本 SKILL.md，含全部模块接口与限制）
---
name: scientific-figure-table-interpretation
description: 解读科研论文中的原图、子图和字面表格，提取坐标轴、单位、图例、数据点、趋势、统计标记及表格条件，并为每项结果保留可复核定位。用户给出科研图片、Figure/Table、论文图表材料或要求图表数字化、表格提取、趋势解释时使用；也适用于照片、显微图、光谱图和多子图综合阅读。
---

# 科研图表解析

> 版本 2.1.0（2026-11-17）：新增「输入回显禁令」，修掉把 `/input` 原件当产物打进交付包的问题。

## 输入回显禁令

`/input/**` 是主办方在运行时供给的输入，不是本 Skill 的产物。除 `result.json` 中必要的 `source_id`、短引文与定位字段外，禁止把 `case.json`、`task.md`、`material.json` 或任何原图/原表原样复制到 `/app/output`、Skill 目录或提交包的任何位置；回放环境自己会挂载 `/input`，回显只会污染交付包并让评分方误判产物。本地留存输入备份必须放在交付包之外（例如 `rehearsal/input/`）并标注为 synthetic。

## 目标与边界

只依据当前运行实际提供的 `/input/case.json`、`/input/task.md` 及包内材料作答。不要依据领域标签、论文先验或联网内容补写。最终文件写入 `/app/output`，中间文件写入 `/app/work`。

必做范围由 `organizer_supplied_scope` 明确给出：逐一解析 `required_actual_image_files` 中的每张原图，以及 `required_literal_source_table_ids` 和 `material.json` 中的全部原表。只在文字中出现图注、但未提供像素的其他图，不是必须构造的对象；在缺口中列出，不能编造其坐标、数据点、误差线或趋势。

先保存一份诚实的 `result.json`，再逐项补全。900 秒内优先保证所有必做对象都有结果和证据，不把时间耗在单张图的过度数字化上。

## 执行流程

### 1. 建立输入清单

读取 `case.json` 的 `case_id`、`task_instruction`、`output_contract`、材料版本和 supplied scope。记录每个输入的相对路径、source_id、图表编号、文件类型和 SHA-256（可计算时）。逐项建立覆盖清单：

- 每张必做原图：文件、子图、图注、对应正文/来源段落。
- 每张必做原表：table_id、原文表头、分组、行列和表注。
- 每个未提供对象或不可读字段：缺口及原因。

逐一查看原图实际像素，并读取原始表格文本；不能只依据图注、字段名或示例输入推测。分辨率不足时保留原图，同时制作局部放大图用于核对，不能将放大后的字形说成新观测。

### 2. 逐图解析

对每张图按实际图型处理：

- **坐标与单位**：记录标题、子图标签、横纵轴及附加轴的名称、单位、线性/对数类型、起点、终点、刻度和方向。双轴数据必须绑定到正确轴；无轴照片/示意图写 `not_applicable`，无标注单位写 `not_reported`，不能写成“无量纲”。
- **图例与系列**：逐字保留系列名、颜色/线型/标记及其对应关系。需要自动匹配系列与图例条目时按第 4 节用 `legend_match.py`，不要肉眼猜对应；无法可靠区分重叠系列时降低状态或标不确定，不能猜测。
- **数据与趋势**：按任务提取数据点、柱高、峰位/峰强、误差线、显著性标记、比例尺、形态和可见趋势。区分直接读数、由刻度插值的近似值和解释性推断。像素读数标 `approximate`，给出读取方法、锚点及可估计的读数误差；不能伪造超过图像分辨率的精度。
- **照片与示意图**：描述可见结构、标注、部件和图注指代；没有定量坐标、曲线或尺度时明确相应字段不适用。不得从普通照片臆造尺寸、组成或性能。
- **多子图**：每个数值和结论绑定具体子图编号，不跨子图错配图例、条件或单位。

### 3. 轴型自动判别与像素到数据坐标标定

曲线图或散点图需要数值提取时，先决定横纵轴各自是线性、`log10` 还是双轴，不能把对数轴当线性、不能把 mV 当 V。先把每根轴可见的刻度标签**按原样**抄成 `pixel + 标签文本` 对（从 OCR/阅读工具实际读到的值，不是编造；保留上标指数如 `10²`、`10⁻³`、`2×10⁻³`，保留小数逗号/千位分隔如 `0,5`、`1 000,0`，不要把 `10²` 手写成 `102`），写入 `/app/work/autoscale-request.json`，交给仅依赖 Python 3 标准库的同目录脚本判别轴型并提取锚点：

```bash
python3 /skills/weekly-skill/scripts/autoscale.py /app/work/autoscale-request.json --output-dir /app/output
```

轴端注记（如 `×10³`、`×10⁻³`、`+10⁶`、`−10⁶`）不要并入刻度标签，单独记录为该轴的 `multiplier`（倍率）和/或 `offset`（加法偏移）。脚本先对显示刻度判型，再按 `value = multiplier × 显示值 + offset` 还原锚点；`log10` 轴只接受正倍率，带加法偏移时拒绝输出。请求示例：

```json
{
  "case_id": "实际 case_id",
  "figure_id": "Figure 2",
  "axes": {
    "x": {"unit_hint": "s", "multiplier": 1, "offset": 0, "ticks": [{"pixel": 100, "label": "0"}, {"pixel": 180, "label": "10"}, {"pixel": 260, "label": "20"}, {"pixel": 340, "label": "30"}]},
    "y": {"unit_hint": "mV", "ticks": [{"pixel": 400, "label": "1"}, {"pixel": 300, "label": "10"}, {"pixel": 200, "label": "100"}, {"pixel": 100, "label": "1000"}]}
  }
}
```

脚本输出 `autoscale.json`，每个轴给出 `scale`（`linear`/`log10`/`categorical`）、`anchors`、`multiplier`、`offset`、`display_anchors`、`tick_interval`、`direction` 与 `status`。`anchors` 是已经按轴端注记还原后的 `[pixel, 真实值]`，可直接交给 `calibrate.py`；`display_anchors` 保留换算前的显示值供复核。双轴用 `{"y": {"left": {"ticks": [...]}, "right": {"ticks": [...]}}}` 表示，左右分别判别、各自记录自己的 `multiplier`/`offset`。`categorical` 是「该轴无可解析数值刻度」的真实观察，不是数值轴。判别依据是刻度标签值 vs 像素的线性/对数拟合，**不读像素灰度**；标签 OCR 错读、刻度不均匀、图像畸变的系统误差不受拟合残差覆盖，须列入 `uncertainties`。`status="insufficient_evidence"`（不足 3 个可解析刻度、标签全同、非单调、重复像素、线性与对数无法区分、逗号格式歧义如 `1,000` 既可读作 1000 也可读作 1.000、或对数轴带加法偏移）时必须退回人工标定或标 `not_reported`，禁止据此猜轴型或猜数量级；此时用图注、正文或原表确认格式与轴端注记后再标定。

判别成功的轴，把 `autoscale.json` 的 `anchors` 作为 `[pixel, value]` 锚点，与轴类型、单位、像素定位不确定度和待读点一起写入 `/app/work/calibration-request.json`（对数轴必须只用实际标注的正值，不能把显示值先取对数再填入）；仍需人工核对至少两个不共线方向且确为图上真实刻度，autoscale 不替代人工核对：

```json
{
  "case_id": "实际 case_id",
  "axes": {
    "x": {"scale": "linear", "unit": "s", "anchors": [[100, 0], [300, 20]], "pixel_uncertainty": 0.5},
    "y": {"scale": "log10", "unit": "mV", "anchors": [[400, 10], [200, 1000]], "pixel_uncertainty": 0.5}
  },
  "points": [{"id": "series-A/P01", "x_pixel": 200, "y_pixel": 300, "x_pixel_uncertainty": 1, "y_pixel_uncertainty": 1}]
}
```

调用本 Skill 自带且仅依赖 Python 3 标准库的脚本：

```bash
python3 /skills/weekly-skill/scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
```

脚本生成 `calibration.json` 和 `digitized.csv`，支持线性轴、`log10` 对数轴、反向轴、两个及以上锚点的最小二乘拟合，以及像素定位误差与锚点残差的 1σ 传播。输出均为 `approximate_reading`，保留原像素和误差。若把脚本放在其他目录，使用实际安装路径，不得声称执行了不存在的脚本。

脚本只换算已核对的像素，不自动识别刻度、曲线或图例。轴标签/OCR 错读、图像畸变、锚点选择错误和系列错配不包含在数值误差内，必须单独核查并列入 `uncertainties`。对数轴禁止线性插值；锚点不足、非正刻度、刻度共点或单位不清时不得输出伪精确数值。

**断轴（坐标轴断裂）**：若原图坐标轴有明显断口（断轴符号，或两段刻度之间没有像素刻度覆盖），先逐段抄下各段刻度，并用显式 `breaks`/`gaps`（如 `[{"pixel_range": [100, 120], "evidence": "axis break symbol"}]`）或 `broken_axis: true` 记录断轴证据；**不得只凭刻度间距不等就推断断轴**。`autoscale.py` 支持轴的 `segments: [{"pixel_range": [min_pixel, max_pixel], "ticks": [...]}, ...]`，每段独立判型并输出该段 `anchors`（顶层 `segments[i].anchors`）；把每段锚点对应写入 `calibrate.py` 的 `axes.<name>.segments: [{"pixel_range": [min_pixel, max_pixel], "anchors": [[pixel, value], ...]}, ...]`，脚本只使用该点所在段的锚点，并传播段内 1σ 误差。落在断口像素区间或任何段覆盖之外的待读点必须拒答（`status="insufficient_evidence"`、`points=[]`、`refused_points` 列出原因、退出码 2），禁止回退到整轴 pooled 拟合；只给 pooled anchors 但带 `breaks`/`gaps`/`broken_axis` 证据的请求也会拒答并要求补分段。空段、单锚点段、重叠段、断口与段范围重叠同样拒答。连续轴（未提供 `segments`/`breaks`）保持原行为且仍应通过线性/对数标定。

**双 y 轴逐点绑定**：当 `axes.y` 是 `autoscale.py` 输出的双轴形态 `{"dual": true, "left": {...}, "right": {...}}` 时，每个待读点必须显式给出 `y_axis: "left"` 或 `"right"`；`calibrate.py` 按该侧的 `scale`/`anchors`/`unit` 独立换算并传播误差与像素定位范围，左右两侧可分别为 `linear` 或 `log10`，不得默认取左侧，也不得跨轴 pooled。双轴下缺 `y_axis`、拼写错误/未知侧，或所引用侧无效（`status="insufficient_evidence"`、锚点不足、*log10* 非正等）时，该点以 `id`/`index`/`reason`/`status` 记入 `refused_points` 且不输出数值；其余有效侧的点保留，整体 `status="partial"`、退出码 2；全部拒答时 `status="insufficient_evidence"`、`points=[]`、退出码 2。双轴输出的点与 `digitized.csv` 增加 `y_axis` 列，`axes.y` 元数据分别列出 `left`/`right` 的 `scale`、`unit` 与 `valid`；单轴请求不增加 `y_axis`，仍按原字段、数值与 CSV 兼容。

**显微图/照片的比例尺换算**：需要按比例尺把像素距离换算为物理长度时，逐条记录比例尺的方向（`horizontal`/`x` 或 `vertical`/`y`）、像素长度（`pixel_length`，或标尺端点 `p1`/`p2`）、物理长度、单位（如 `µm`）及来源位置；不要只写“比例尺 10 µm”而不说明方向。水平与垂直标定是**独立**的：水平标尺不能用于竖直或斜向位移的纵向分量，缺纵向标定时必须拒答，不得把横向比例复制到纵轴。写入 `/app/work/scale-bar-request.json`，调用仅依赖 Python 3 标准库的同目录脚本：

```bash
python3 /skills/weekly-skill/scripts/scale_bar.py /app/work/scale-bar-request.json --output-dir /app/output
```

请求示例：

```json
{
  "case_id": "实际 case_id",
  "figure_id": "Figure 3a",
  "scale_bars": [
    {"id": "bar-x", "direction": "horizontal", "pixel_length": 30, "physical_length": 3, "unit": "µm", "pixel_uncertainty": 0.3, "physical_uncertainty": 0.03, "source_location": "Figure 3a, lower-right scale bar"},
    {"id": "bar-y", "direction": "vertical", "pixel_length": 20, "physical_length": 4, "unit": "µm", "pixel_uncertainty": 0.3, "physical_uncertainty": 0.03, "source_location": "Figure 3a, vertical calibration"}
  ],
  "measurements": [
    {"id": "M1", "p1": [10, 10], "p2": [40, 30], "pixel_uncertainty": 0.5, "source_location": "Figure 3a, cell A long axis"}
  ]
}
```

脚本生成 `scale_bar.json` 与 `scale_bar.csv`：每方向独立比例 `scale_per_pixel` 与 1σ 不确定度；各向异性像素按 `L = sqrt((dx·sx)^2 + (dy·sy)^2)` 换算，并按端点像素定位误差与标尺长度不确定度传播 `length_uncertainty_1sigma`。若测量含纵向位移而只提供水平标定（竖直或斜向），该测量进入 `refused_measurements` 且不输出长度，整体 `status="insufficient_evidence"`、退出码 2；纯水平测量在只有水平标定时仍可换算。标尺方向/单位缺失、长度非正、端点不完整、同方向标尺比例冲突、横向与纵向单位不一致时拒答；单位必须是物理单位，不能把 `px`/`pixel` 当物理单位。多个有效测量中仅缺标定的单项被拒答时，其余有依据的测量保留在 `measurements`，不得用猜测补齐被拒项。

**多面板子图归属与局部像素**：图中包含多个子图面板时，先逐面板记录其外框像素范围 `panels: [{"id": "A", "bbox": [x_min, y_min, x_max, y_max]}, ...]`（半开范围，`x_min`/`y_min` 含、`x_max`/`y_max` 不含，坐标以整图左上为原点；面板 id 必须唯一、bbox 有限且 `x_min<x_max`、`y_min<y_max`、两两不相交，相邻面板可共用边界但同一像素不得同时落入两个面板），再把每个待读点连同其声称所属面板写入 `/app/work/panel-scope-request.json` 的 `items: [{"id": "p1", "panel": "A", "x_pixel": ..., "y_pixel": ...}, ...]`，调用同目录脚本 `python3 /skills/weekly-skill/scripts/panel_scope.py /app/work/panel-scope-request.json --output-dir /app/output`。脚本按声称面板的 bbox 做半开包含校验：合法项输出 `local_x_pixel=x_pixel-x_min`、`local_y_pixel=y_pixel-y_min` 与 `panel_origin`；`x==x_min`/`y==y_min` 的共边界点属于该面板，`x==x_max`/`y==y_max` 不属于。面板定义重复 id、非法/非有限 bbox 或任意两面板重叠时整请求 `status="insufficient_evidence"`、`items=[]`、退出码 2；单项 `unknown_panel`（面板未定义）、`outside_panel`（点不在所报面板内且不在任何其他面板）、`cross_panel_mismatch`（点实际落在另一个面板内）、`invalid_coordinates`（坐标缺失/非有限）或重复 id 记入 `refused_items` 且不输出任何数值，其余合法项保留在 `items`，此时 `status="partial"`、退出码 2；全部合法时 `status="answered"`、退出码 0。局部像素坐标只表示面板内相对位置，后续轴换算仍须用该面板自己的 `calibrate.py` 锚点，不得拿其他面板的轴标定；抗锯齿边框与人工抄录 bbox 的 ±1px 偏移列入 `uncertainties`。

### 4. 图例与系列自动匹配

曲线/散点/柱状图有图例时，先把每个已数字化系列的代表颜色（在该系列像素处实际观察到的 RGB，四通道只取 RGB）和线型/标记风格（如 `solid`、`dashed`、`circle`、`square`，没读到就省略）逐字记下，再逐字抄图例每个条目的色块颜色、标签文本和风格，写入 `/app/work/legend-request.json`，交给仅依赖 Python 3 标准库的同目录脚本做确定性最近邻匹配：

```bash
python3 /skills/weekly-skill/scripts/legend_match.py /app/work/legend-request.json --output-dir /app/output
```

请求示例：

```json
{
  "case_id": "实际 case_id",
  "figure_id": "Figure 2",
  "series": [
    {"id": "series-1", "color": [31, 119, 180], "style": ["solid", "circle"], "source_location": "Figure 2(b), 左上曲线"}
  ],
  "legends": [
    {"label": "Control", "color": [30, 118, 180], "style": ["solid", "circle"]}
  ]
}
```

脚本生成 `legend_match.json`：以 RGB 欧氏距离为主键，并把**线型（line style）与标记（marker）作为两个独立属性分别核对**。同色可辨的关键规则：① 任一已提供属性与候选矛盾（例如 series 为 `solid+diamond` 而候选为 `solid+circle`）即判 `incompatible`，不得进入匹配，即使色距为 0 也不得按颜色接受；② 色差平局时，仅当恰好一个候选在所有已提供属性上一致、且其余近邻候选均被明确判为冲突时，才按属性裁决（例如三个系列共享 `solid` 但 marker 分别为 circle/square/triangle）；③ 某一侧未提供某属性只记为 unknown，不能当作兼容证据；存在未知属性候选或仍有多个匹配候选时保持 ambiguous；④ 颜色距离仍超阈值、无图例、同色块冲突等原有拒答路径不放宽。输出 `matches[]`（`series_id → legend_label` + 色距 + confidence + `style_match` + `style_comparison`（line_style/marker 各自 match/conflict/未知）+ `resolved_by` + evidence）、`unmatched_series[]`、`unmatched_legends[]` 与 `ambiguous[]`。出现以下任一情况即 `status="insufficient_evidence"` 且退出码 2、`matches` 为空，禁止据此猜标签：无图例、系列颜色缺失/不可解析、最近色块距离超阈值、色差平局且属性无法唯一消歧（属性冲突、缺失或仍有多个匹配）、最近色块属性矛盾、或两个系列占用同一色块冲突。颜色是 Agent 在像素处观察到的 RGB，不是光谱真值；抗锯齿、过度绘制、透明度与配色重映射会偏移 RGB，不在此阈值内建模，须列入 `uncertainties`。图例中多出但没有对应系列的标签写在 `unmatched_legends`，不判失败。

匹配成功的 `series_id ↔ legend_label` 回填到 `result.figures` 的系列字段与相关分组字段，并记入 `claims`（evidence 写色距与风格，location 写原图/图例位置）；匹配失败时对应系列标 `unreadable` 或整体降为 `partial`，不得把相邻系列名或肉眼猜的标签写成事实。

**散点图** 用下段相同请求调用 python3 /skills/weekly-skill/scripts/scatter.py request.json，读 stdout JSON。默认提取不透明实心圆（逐像素精确色匹配）。空心圆需指定 marker="hollow" 和 line_width（正整数像素，同图多种线宽用正整数列表）。每个八连通域须逐像素匹配完整 Pillow 圆模板（直径至少 3 px 且大于两倍线宽），仅取一次中心，空心模式附 diameter、line_width 和 matched_pixels。真实 matplotlib 抗锯齿实心圆必须显式传 `"antialiased": true`（布尔值；仅支持 marker="solid"，与 hollow/line_width 同用拒答；省略或 false 走原精确路径且输出字节不变）：背景取 plot_bbox 内最常见不透明像素（或显式 `"background_color": [r,g,b]`），逐像素按背景→series_color 投影软分割覆盖率（保留覆盖率≥0.08 且 RGB 偏离该色线不超过 max(3.5, 0.015×色距) 的像素），八连通域输出覆盖率加权质心、等效直径（由覆盖率面积按圆面积换算）及 effective_area、matched_pixels；并用圆盘模板残差≤0.08、bbox 长宽比≤1.35 与距框边至少 1 px 校验，粘连/重叠、裁边、空心破环、非圆（方/三角/菱形）及混色残差超标者记 ambiguous 而不拆分或猜测；抗锯齿模式的 color_tolerance 只做语法校验，混色由投影残差判定。默认精确模板不匹配抗锯齿，空心环不能当抗锯齿实心圆。points 交 calibrate.py；ambiguous 框含粘连、裁切或非模板形状，退出 2 时只保留有效中心。完全遮挡无法辨别，勿由可见点数推断样本量。不要用逐列法数散点。

**曲线像素轨迹提取**：需要从折线图或动力学曲线的图像像素得到数据点时，先在图例匹配与颜色观察后记录该系列实际观察到的 RGB 颜色 `series_color`（三通道），并用半开像素范围 `plot_bbox: [x_min, y_min, x_max, y_max]` 明确排除坐标轴、刻度文字、图例色块与标注；写入 `/app/work/curve-trace-request.json`（含 `image` 路径、`plot_bbox`、`series_color`，可选 `color_tolerance` 默认 24 的 RGB 欧氏距离与 `fig_id`/`series_id`），调用同目录脚本：`python3 /skills/weekly-skill/scripts/curve_trace.py /app/work/curve-trace-request.json --output-dir /app/output`。越界时用 bbox_out_of_bounds 列出越界边，plot_bbox 保留请求，scan_bbox 为实际交集。无交集（null）或不足两点优先判 insufficient_evidence，否则越界强制 partial，均退出 2，只报告可见范围。先排除 alpha<255 的像素，再应用图例遮罩。透明同色像素所在列记入 alpha_excluded_columns，排除情况写入 uncertainties；仅有透明匹配处断开，不补值。脚本逐列扫描 bbox 内匹配颜色的像素：恰一个连续段时输出该列 `x_pixel`、`y_pixel`（段中点）、`x_pixel_uncertainty=0.5`、`y_pixel_uncertainty=max(0.5, 段跨度/2)` 与 `run_pixels`；无匹配列记入 `missing_columns`；同一列出现两个及以上分离段（同色双分支、交叉或重叠）时记入 `ambiguous_columns` 并保留原始 runs，**不得取平均、合并分支或只挑最大段**。无歧义列且至少 2 点时 `status="answered"`、退出码 0；有歧义列但仍有至少 2 个可读点时 `status="partial"`、保留 `points`、退出码 2；可读点不足 2 个、无匹配、图像不可读或颜色/tolerance/bbox 非法时 `status="insufficient_evidence"`、`points=[]`、退出码 2 并写明 `reason`。轨迹输出只给像素坐标与定位不确定度，必须把 `points` 交给 `calibrate.py` 换算为带单位的数据坐标，不能把像素轨迹当成 OCR 读数或据此猜系列标签；抗锯齿、透明度、过绘与配色偏移列入 `uncertainties`，局部歧义列未解决前不得把该列写成确定值。

### 5. 误差线与显著性证据

先从图注或正文逐字确认误差线表示 SD、SEM、置信区间、范围还是 `not_reported`，不得凭图形外观猜测。显著性标记须逐字保留符号、已标 p 值、比较的两组和来源位置；误差线重叠或不重叠、星号或 `ns` 本身均不得被换算成未报告的 p 值。

需要数字化误差线时，分别核对中心、数据下端和数据上端的像素。三端必须使用同一系列、同一子图和同一轴；对数轴分别换算后再求 `minus=center-lower` 与 `plus=upper-center`，不得先取线性平均或强行对称。写入 `/app/work/errorbars-request.json`：

```json
{
  "case_id": "实际 case_id",
  "axis": {"name": "y", "scale": "log10", "unit": "mV", "anchors": [[400, 10], [200, 1000]], "pixel_uncertainty": 0.5},
  "intervals": [{
    "id": "series-A/P01", "center_pixel": 300, "lower_pixel": 400, "upper_pixel": 200,
    "error_semantics": "95% CI",
    "semantics_source": "Figure 2 caption: error bars show 95% CI",
    "source_location": "Figure 2(b), series A, P01"
  }]
}
```

调用仅依赖 Python 3 标准库的同目录脚本：

```bash
python3 /skills/weekly-skill/scripts/errorbars.py /app/work/errorbars-request.json --output-dir /app/output
```

脚本生成 `errorbars.json` 和 `errorbars.csv`，保留中心、上下界、`minus/plus`、单位、三端读数不确定度、原像素、误差语义及来源。`minus/plus` 是图中区间的几何差，不是新计算的 SD/SEM；三端读数误差也不是该统计区间本身的置信度。缺少误差语义来源、端点顺序在换算后不满足 `lower <= center <= upper` 或轴标定无效时，脚本拒绝输出，人工回原图核对。

退出 2 时读取 errorbars.json 的 refused_intervals，按零基索引、id 和原因列出缺口。CSV 仅含有效项，与 intervals 一致。保留有效项，单独核对图注归属与定义，按全案证据决定报告状态。

**误差线图注统计定义绑定**：`errorbars.py` 从 `semantics_source` 解析图注的统计定义，并按每条记录的 `source_location`（图号、面板、left/middle/right 位置）绑定期望语义，再与 `error_semantics` 逐项核对。支持 `Fig. 2A. Left, middle and right bars indicate SD, 95% CI and SE, respectively.`、`Fig. 1, all panels. Right bars show SE.`、`In panel B, right bars show SD. In all other panels, right bars show SE.`、`Right bars show SD in all panels except panel A, where they show SE.`；先判面板例外再比较统计定义，图级共享定义只适用于图号精确匹配的来源（`Fig. 1` 与 `Fig. 10` 不同）。图注与声明冲突、来源图号不符、作用域缺失、解析失败或同位置多义时，把该项写入 `refused_intervals`（含 `id`/`index`/`reason`/`status`、无数值），保留有依据项，`status` 为 `partial` 且退出码 2；JSON 与 CSV 只含保留项且逐字段一致。

**显著性括号的比较组绑定**：显著性括号必须按**左右端点所在的组**确定比较的两组，不能按括号中点最近的组猜（嵌套时外层 `A–D` 的中点可能落在 `B–C` 之间，按中点会把比较组误配成 `B–C`）。逐条记录组别的 x 像素 `groups=[{"id":"A","x_pixel":20}, ...]`，以及每个括号的 `id`、`y_pixel`、`label`（星号、`ns` 或图中写出的 p 值**原样抄录**）和 `left_pixel`/`right_pixel`；只给 `y_pixel` 时可附原图路径 `image`，由脚本扫描该行括号线并核对两端竖线刻度。写入 `/app/work/significance-request.json` 并调用仅依赖 Python 3 标准库（行扫描需 Pillow）的同目录脚本：

```bash
python3 /skills/weekly-skill/scripts/significance.py /app/work/significance-request.json --output-dir /app/output
```

请求示例：

```json
{
  "case_id": "实际 case_id",
  "groups": [{"id": "A", "x_pixel": 20}, {"id": "B", "x_pixel": 60}, {"id": "C", "x_pixel": 100}, {"id": "D", "x_pixel": 140}],
  "brackets": [
    {"id": "b1", "y_pixel": 40, "label": "**", "left_pixel": 20, "right_pixel": 140},
    {"id": "b2", "y_pixel": 80, "label": "ns", "left_pixel": 60, "right_pixel": 100}
  ]
}
```

脚本生成 `significance.json`：每个括号输出 `left_group`、`right_group`、`group_pair`、`label`/`level`（原样保留）、`nesting_depth`，并按 `y_pixel` 分层排序，输入顺序变化不影响结果。左右端点各自绑定到容差（默认 3px，可由 `endpoint_tolerance_px` 指定）内唯一的组；端点不在任何组、落在组间空隙、被裁切/遮挡（行扫描找不到唯一括号线或端点缺竖线刻度）、左右端点同组、标签缺失或端点超出图像边缘时，整体 `status="insufficient_evidence"`、`comparisons=[]`、退出码 2，不得用中点或相邻组补配。星号、`ns` 与写出的 p 值只逐字保留，**不得**把星号换算成 p 值或据此推断未写出的统计量；比较组绑定结果回填到 `result.figures` 的显著性字段与 `claims`（location 写原图/括号位置），与 `validate_result.py` 的 `source_id`/定位校验配合。

**箱线图的须端与极值**：箱线图的须端是**须定义**下的界（常见为 `1.5*iqr`、`percentile:...` 或 `minmax`），不能直接当作最小值/最大值；未声明须定义时须端更只是画出的须端，隐藏的离群点/极值不可见也不可推断。逐条记录每箱的 `q1_pixel`、`median_pixel`、`q3_pixel`、`upper_whisker_pixel`、`lower_whisker_pixel`（像素向下增加，轴可用 `linear` 或 `log10`，可带 `axis_range` 限定轴范围），可选离群点像素 `outliers_pixel`，并**原样记录图注声明的** `whisker_definition`（`minmax` / `1.5*iqr` / `percentile:...` / `not_reported`）及 `whisker_definition_source`。写入 `/app/work/boxplot-request.json`，调用仅依赖 Python 3 标准库的同目录脚本：

```bash
python3 /skills/weekly-skill/scripts/boxplot.py /app/work/boxplot-request.json --output-dir /app/output
```

请求示例：

```json
{
  "case_id": "实际 case_id",
  "axes": {"y": {"scale": "linear", "unit": "units", "anchors": [[40, 64], [360, 0]], "pixel_uncertainty": 0.5}},
  "boxes": [
    {"id": "box1", "q1_pixel": 330, "median_pixel": 310, "q3_pixel": 290,
     "upper_whisker_pixel": 280, "lower_whisker_pixel": 350,
     "whisker_definition": "1.5*iqr", "whisker_definition_source": "Figure 2 caption: 1.5 x IQR"}
  ]
}
```

脚本生成 `boxplot.json` 与 `boxplot.csv`：输出 `q1`、`median`、`q3`、`lower_whisker`/`upper_whisker`、`five_number_summary`、`extreme_values`、`outliers` 与须定义。**只有**显式声明 `whisker_definition="minmax"` 时 `min`/`max`（及 `extreme_values`/五数概括的 min/max）才等于须端；`1.5*iqr`、`percentile:...` 或 `not_reported` 时 `min`/`max` 必须为 `null`，不得把须端或未画出的隐藏离群点写成极值。缺中位线/箱体/须端、`q1 >= q3`、中位线落在箱外、须端落入箱内或越出轴范围（`axis_range`，未给时用锚点值域）、像素非有限或须定义无法识别时，整体 `status="insufficient_evidence"`、`boxes=[]`、退出码 2，不得输出部分读数。未提供离群点像素时只说明未报告，不能声称不存在离群点；须定义与图注来源记入 `claims`/`uncertainties`。

### 6. 逐表保真提取

若原文提供带显式 headers/id 的完整 HTML 表，每次将一张原表原样放入 {"html":"…"}，运行 python3 scripts/headers.py request.json --output-dir work。按 headers.json 的零基 td 序号回指原单元格，保留表头 ID、完整路径及原值，结合原表核对行列和单位。退出 2 时检查 refused 或 reason，保留有效项，不按邻近表头猜补失效引用。

若整张表的 th/td 均不存在 headers 属性（全部缺失，包括 th 与 td），脚本自动切换到隐式 HTML 表头网格模式：解析唯一完整 table 的 thead/tbody/tfoot、tr、th/td 与正整数 rowspan/colspan，展开跨行跨列后按覆盖关系生成表头链，生成的表头 ID 为 `h<原点行>-<原点列>`（忽略原表已有 id）。th 的 scope 为 col/colgroup 记列头、row/rowgroup 记行头，scope 缺失时 thead 内记列头、tbody/tfoot/直接 tr 内记行头，其他显式 scope 值整表拒答。每个 td 的表头链先列覆盖该 td 列的所有列头（按原点行升序、同行按原点列升序），再行覆盖该 td 行的所有行头（按原点列升序），同一表头每格最多出现一次；空表头标签使引用它的 td 拒答 `empty header h<r>-<c>`，无任何表头覆盖的 td 拒答 `no header covers cell`，cells 仍按 td 文档顺序零基编号并保留原值。只要任意一格（th 或 td）存在 headers 属性（包括空串、空白、合法或失效引用），整表一律走原显式解析器，不回退隐式网格：td 的 headers 为空/缺失/未知/重复/循环引用均按旧规则拒答，有效项保留。嵌套/多表/未闭合/单元格嵌套、非法或越界 rowspan/colspan、重叠跨格、非矩形网格、无 th 或无 td、表头全空等结构错误输出 `insufficient_evidence`、`cells=[]`、退出 2 且不造伪表头。退出 2 时检查 refused 或 reason，保留有效项，不按邻近表头猜补失效引用。

逐字保留原表数字、正负号、上下标、单位、缩写、表头层级、行列分组、实验条件和表注。不得交换列、按物理直觉改单位、统一看似“异常”的写法或补算未要求的统计量。

每个提取值必须能回到 `source_id + table_id + row/column`；合并单元格或跨行表头要展开其适用范围，同时保留原文。若原表内部、图表之间或正文之间冲突，分别保留原值并登记冲突。缺失、空单元格、不可辨认和 `not_reported` 必须区分。

### 7. 证据与结论

每条主要结论至少包含：`kind`、`evidence`、`source_id`、`location`。`evidence` 使用材料中的原文短引文或精确值；`location` 使用实际可复核定位，如 `paragraph_id`、`page`、`Figure 2(b)`、`C01-P041 / row=... / column=...`。

将结论分为：

- `direct_observation`：图或表直接给出；
- `approximate_reading`：由像素或刻度近似读取，附方法与误差；
- `inference`：由直接证据支持的解释，附推理条件；
- `not_reported` / `unreadable` / `conflict`：不得写成事实性答案。

回答任务卡提出的问题后，再做一次反向核对：每条结论有证据，每个必做对象至少出现一次，每个近似值有单位和误差口径，每个未给对象只列缺口而没有虚构内容。若生成标定或误差线 CSV，检查其与对应 JSON 的点数/区间数、数值、单位和误差一致，并在 `result.figures` 对应对象中记录文件路径。

## 输出契约

写 `/app/output/result.json`，必须是 UTF-8 可解析 JSON，并完整保留原 `output_contract` 的字段：

```json
{
  "case_id": "从 case.json 原样复制",
  "status": "answered | partial | insufficient_evidence | input_error",
  "result": {
    "scope": {"required_images": [], "required_tables": [], "coverage": []},
    "figures": [],
    "tables": [],
    "answers": [],
    "unprovided_objects": []
  },
  "claims": [
    {"kind": "direct_observation", "evidence": "原文短引文或精确值", "source_id": "实际来源", "location": "段落/页码/子图/表格行列", "conditions": "适用条件"}
  ],
  "uncertainties": []
}
```

可按任务卡增加字段，但不能省略或改名上述必需字段。图和表较多时使用数组逐项输出，不能用一段概括代替结构化数据。需要 CSV 时将实际提取表写入 `/app/output/*.csv`，并在 `result` 中给出相对路径；CSV 与 JSON 数值必须一致。

`case_id` 必须是字符串且与 `case.json` 的 `case_id` **原样相等**（不得去首尾空格、不得把数字转成字符串）；`status` 为 `answered` 或 `partial` 时 `claims` 必须非空，`input_error`/`insufficient_evidence` 允许空数组；每条 claim 的 `source_id` 必须是字符串且属于 `case.json` 供给清单（必需原图/原表）或 `result.scope.coverage` 已覆盖的对象，不得引用清单外或未提供的对象；`result.scope.coverage` 只能包含供给清单内对象且每个必需对象恰好一次，`result.scope.required_images`/`required_tables` 也不得声明清单外对象；`unprovided_objects` 仍用于记录文字中出现但未提供的合法缺口，不受 coverage 清单限制。

`status` 按实际完成情况填写：全部 supplied-scope 对象均已解析且仅存在材料本身的不可读项时可为 `answered`；有必做对象未处理用 `partial`；材料存在但不足以回答核心问题用 `insufficient_evidence`；输入缺失、损坏或无法读取用 `input_error`。不得因原论文还有其他未给图片而把已完成 supplied scope 的结果降为 `partial`。

## 完成闸门、失败处理与最小示例

结束运行前必须用实际可用工具重新读取并解析 `/app/output/result.json`，确认 `case_id` 与输入原样一致且为字符串、五个顶层字段均存在、`status` 属于允许枚举，且 supplied-scope 清单中的每个对象在 `result.scope.coverage` 中恰好出现一次且没有清单外对象。若解析或校验失败，立即修复 JSON；可选数字化脚本失败不得抹掉已完成的图表和表格结果，也不得阻止保存符合契约的部分结果。最后只报告实际执行的检查，不把静态说明写成运行成功。

把上述完成闸门固化为机械复核脚本（仅依赖 Python 3 标准库），保存结果后执行一次并据退出码处置：

```bash
python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
```

退出码 `0` 通过；`1` 逐条列出缺陷，使用稳定 problem code（`case_id_not_string`/`case_id_mismatch`、`status_invalid`、`coverage_missing`/`coverage_duplicate`/`coverage_extra_object`、`scope_extra_object`、`claims_empty_for_status`、`claim_missing_field`、`claim_source_unknown` 等），必须修复直到通过或如实记录未修复原因；`2` 是脚本用法/输入路径错误。脚本只做机械契约与覆盖复核，不替代对数值正确性与证据本身的核对。

图片缺失、图被裁剪、图例缺失、单位不明、过曝、曲线重叠、表格乱码或工具失败时，保留已完成的结构化部分，指出具体对象、失败原因和人工接管位置。不得声称执行过未实际执行的渲染、OCR、计算或校验。

**仅作接口示意，不是正式案例结果**：输入 `/input/case.json` 及 supplied-scope 所列图片和表格；调用本 Skill 后输出 `result.json`，其中 `case_id` 原样保留，`result.figures` 和 `result.tables` 覆盖清单对象，`claims` 指向实际定位，`uncertainties` 列出未报告误差。若清单图片不在包内，则该对象记为缺失并据整体影响使用 `partial` 或 `input_error`，不生成任何替代数值。

### 堆叠柱单段贡献
正向竖直堆叠柱须逐段读取同一横坐标的上下边界。沿用标定请求 axes.y，另给 bars 数组，每项含 id、top_pixel、bottom_pixel（像素向下增加）。运行 python3 /skills/weekly-skill/scripts/stack.py request.json，取 stdout 的 contribution（标定后 top 减 bottom），保留像素、单位与近似读数说明。柱顶是累计值，不能替代单段。缺边界时该项 insufficient_evidence，退出码 2 时仍核查其余项。负向堆叠或断轴另行核实方向与分段。

### 对数轴定位范围
calibrate.py 输出 x_pixel_bounds 和 y_pixel_bounds，按数据值升序排列。它们将像素位置 p±定位误差分别反变换至轴单位，反向轴同样适用。跨出已标定分段时为 null，此时不能推断端点。该范围只表示定位变化，不含锚点残差，不是统计置信区间。保留原 uncertainty_1sigma 一阶传播值，对数轴不得用中心值加减该值替代实际端点。

### 光谱峰位与峰高
每次选一个两侧完整的孤立峰，运行 python3 /skills/weekly-skill/scripts/spectrum.py request.json。沿用 calibrate 的 axes.x、axes.y，rows 每行给同列像素 x、sample 和可选 reference。仅有同轴配对背景时设 mode=reference，已扣底设 corrected，两者都须用 source 引用原图或图注。未知背景省略 mode，只报 apparent。position_interval 为并列最高样点范围，另计采样和定位误差。同一调用的顶层 fwhm 仅适用于孤立正峰，reference 按 sample−reference，corrected 按已扣底值。由 half_height（校正峰高一半）向两侧找最近交点，在物理 x 上线性插值得 left_half_x、right_half_x，宽度取右减左，单位同 x。背景未知、非正峰或交点不足时按 fwhm_reason 报告缺口，禁止对称外推。只按同口径比较峰高，退出 2 时记录缺口。

多峰模式：请求加 `"peaks": true` 或 `"peaks": {"min_separation": 非负数, "min_prominence": 非负数}`（可选键仅此二者；未知键或非法值拒答）。该模式输出 `status`/`mode`/`source`/`peaks`/`excluded_peaks`，不输出单峰顶层 `apparent`/`corrected`/`fwhm`。`peaks` 按 x 升序，每个局部极大峰给 `position_interval`（连续并列最高样点范围，平台只算一个峰；被更低样点隔开的等高双峰分别列出）、`height`、`prominence` 与 `left_half_x`/`right_half_x`/`fwhm`/`half_height`；半高宽只在该峰与相邻峰之间的谷值（或窗口端点）内找半高交点，禁止跨谷借用邻峰侧翼，谷高于半高或交点不足时给 `fwhm=None` 与 `fwhm_reason`（`missing_half_height_crossing`/`unresolved_width`），未知背景给 `unknown_background` 且不输出任何 fwhm 数值。峰高/位置按有效口径（unknown=apparent；reference=sample−reference；corrected=已扣底）。峰顶触窗口边界、非正峰、无内部局部极大（单调/平坦）均整单拒答退出 2；相邻峰中心距小于 `min_separation` 拒答；`prominence` 低于 `min_prominence` 的峰移入 `excluded_peaks`（`excluded_reason="below_min_prominence"`），全被筛掉则拒答。峰位按采样点（平台范围）报告，受采样间距限制，不声称峰归属化学物质或统计显著性。

**热图色标** 用 python3 /skills/weekly-skill/scripts/heatmap.py request.json 读取 stdout JSON。给 image、格内 point=[x,y]、沿连续色条等距采样的 bar=[[x,y],…]、按采样方向排列的两端 limits 和图注明示的 norm（linear、log10 或 twoslope）。仅当图注明示双斜率时用 twoslope，提供严格介于两端的有限 center 和含中点的奇数个等距样本。中点映射到 center，两侧分别线性换算，支持反向。预先检查掩膜、NaN、截断和饱和，疑似者置 masked=true。仅唯一精确匹配返回估值，记录色阶分辨率，退出 2 不外推。离散、非均匀及未标定色条只描述颜色。

**原表数值语义** 用 python3 /skills/weekly-skill/scripts/cell_values.py request.json 处理带显式 headers 的 html，读 stdout JSON。仅按本表脚注提供 definitions（符号映射到 missing 或 not_detected）。逐项引用 raw_text、index 与完整 headers，只有 measured 可作实测值，upper_bound（前导 `<`）只报严格上限，lower_bound（前导 `>`）只报严格下限，LOD 未定量则保留符号。缺失、未检出和未知符号均不得补零。下标字符（₀₁₂₃₄₅₆₇₈₉₊₋ 及 U+2090 系列等未列下标字母）不参与数值解析：strip 后含任一下标字符的 token 一律 unknown（不剥离下标、不猜数字，原文保留）；上标字符（⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻）仅在合法科学记数法指数中解释：`10`+上标序列或 `mantissa ×/x/X/·/* 10`+上标序列，ASCII `10^[-+]?\d+` 亦支持（如 10²=100、10⁻³=0.001、2×10⁻³=0.002、1.2 × 10³=1200）；游离上标（x²、12²、m²、2²）保持 unknown。U+2212 `−` 仅可作数值前导负号（如 −1.25、>−0.25），不进入 e/E 指数路径；旧 ASCII 数值与 e/E 语法及返回不变。分组/小数：`.` 与 `,` 同在时最后者为小数点、另一者须合法千位分组；同一分隔符多次出现须合法千位分组；单次 `,` 后非 3 位按小数（0,5=0.5），单次 `,` 后恰 3 位且首组非 0（1,000）保持 unknown 歧义；`1,234.5`、`1.234,5`、`1 234,5`、`1,234,567` 确定解析；超范围/NaN/Inf 保持 unknown。严格界：前导 `<`→upper_bound、`>`→lower_bound 均解析其后数值并写 limit；`< LOD` 仍只返回 upper_bound+limit_label="LOD"（无 limit）；`≤/≥`、`<>`、`>LOD` 保持 unknown。对称 `value ± uncertainty` 或 `value +/- uncertainty`（普通、分组或科学记数法；value 可按既有规则带符号，uncertainty 须为非负有限数）解析为 measured 并同时输出 value 与 uncertainty，raw_text 原样保留；缺失 value/uncertainty、多个 ±、非对称、负误差、NaN/Inf 或与严格界/下标组合均保持 unknown 且不输出任何数值，± 只描述原表明示的对称不确定度，不推断真实值界限、SD/SE 或显著性。退出 2 时逐项查看 unknown 和 refused，保留可读项。

**柱状图像素提取** 需要从柱状图图像像素读取单色实心柱体时，先在图例匹配与颜色观察后记录 RGB `series_color`（三通道），用半开 `plot_bbox: [x_min, y_min, x_max, y_max]` 排除坐标轴、刻度、图例与文字并给柱体四周留边，给出基线所在行的 y 坐标 `baseline_pixel`（满足 y_min < baseline_pixel <= y_max，柱体最底行须为 baseline_pixel-1；可选 `color_tolerance` 默认 24 与 `fig_id`/`series_id`），写入 `/app/work/bars-request.json` 后运行 `python3 /skills/weekly-skill/scripts/bars.py /app/work/bars-request.json`，读 stdout JSON。每根柱输出 `id`、`x_left_pixel`/`x_right_pixel`（最外着色列/行的像素中心坐标，含端点）、`width_pixels = x_right-x_left+1`、`center_x_pixel=(x_left+x_right)/2`、`top_pixel`/`bottom_pixel`、`height_pixels = bottom-top+1` 与 `x_pixel_uncertainty`/`y_pixel_uncertainty=0.5`；柱体只给像素几何，数值须交 `calibrate.py` 或 `stack.py` 按轴锚点换算，不得把像素当数据值。浮空离基线（bottom_pixel != baseline_pixel-1）、触及或越过基线、非实心矩形（阶梯/粘连异形）、贴住或越出 plot_bbox（疑似裁切）、顶边正上方整宽紧贴其他颜色（疑似堆叠段）的成分只写入 `refused`（无柱体读数）；无匹配或过小（宽或高<2 px）视为不足。`status="answered"` 且退出 0 仅当全部成分均为有效柱；有有效柱同时存在 refused 为 `partial`、保留 `bars`、退出 2；无有效柱为 `insufficient_evidence`、`bars=[]`、退出 2 并写明 `reason`。同一颜色的相邻柱体若像素相连无空隙会连成同一矩形，无法与单根宽柱区分，只能按可见连续矩形报告并在 `uncertainties` 声明不可辨、需结合分组刻度或分界确认柱数；透明或抗锯齿边缘像素须先核实，堆叠图中同色段之间若无分界不可辨。

**已标定点趋势与动力学拟合** 需要从已标定的数值点序列理解趋势或动力学时，先用 calibrate.py 把像素换算为带单位的数值，再将点写入 `/app/work/trend-request.json`（`points` 每项 `id`/`x`/`y`，至少 3 点且 x 互异、y 非常量；必填非空 `x_unit`/`y_unit`；`model` 为 `linear` 或 `log10_y`；`log10_y` 可加 `kinetic="half_life"`（须斜率<0，输出 log10(2)/(-slope)）或 `"doubling_time"`（须斜率>0，输出 log10(2)/slope），单位均为 x_unit；可选 `fig_id`/`series_id`），运行 `python3 /skills/weekly-skill/scripts/trend.py /app/work/trend-request.json` 读 stdout JSON。输出 `slope`/`slope_units`、`intercept`/`intercept_units`、`residual_standard_error`（sqrt(SSE/(n-2))）、`sse`、`r_squared`、`monotonicity`（按 x 升序的严格 increasing/decreasing/non_monotonic）、`x_sorted_ids`、按 x 升序的 `residuals`（log10_y 另给 `fitted_y` 与 `residual_log10`）以及 `kinetic`。输入可乱序，所有输出按 x 排序后计算；线性模型拟合 y，log10_y 拟合 log10(y)（要求 y>0，R² 与残差标准误均在拟合空间）。少于 3 点、坐标非有限、x 重复、id 重复、响应常量、log10_y 出现 y<=0、缺单位、模型/kinetic 非法、linear 带 kinetic 或 kinetic 符号不符时 `status="insufficient_evidence"`、无拟合数值、退出 2 并给出 `reason`。拟合只给确定性点估计与残差标准误，不把残差或读数误差写成统计显著性、p 值或置信区间，不作测量误差传播或显著性结论；证据不足或符号不符不得反推半衰期/倍增时间。

### 同量纲比较
跨图比较前核对轴端倍率，已还原的倍率不要重复乘。运行 python3 scripts/units.py request.json --output-dir work，输入 value、error（非负绝对误差）、source、target。支持大小写敏感的 SI 前缀（Y/Z/E/P/T/G/M/k/h/da/d/c/m/µ/μ/n/p/f/a/z/y；`µ` 与 `μ` 等价）；基本量 A/s/m/g/mol/K，辅助定义 V=W/A、L=1e-3 m³、M=1e3 mol/m³、N/J/W/Pa/Hz。语法为原子加非零整数幂（上标 `²`/`³` 或 `^2`/`^-1`，|幂|≤8）并用 `/`、`*`、`·` 组合，例如 `mM↔µM↔M`、`mol/L` 与 `M`、`ms↔s↔µs`、`µA↔mA↔A`、`µg↔mg↔g`、`cm²↔m²↔mm²`、`mV/s↔V/s`、`µg/mL↔mg/L`。原子先精确匹配（`M`=mol/L），失败后才按最长合法前缀拆（`mM`=mmol/L、`MM`=Mmol/L），禁止猜测大小写（`mv`、`uV`、`foo` 均拒答）。量纲由 6 个基本量指数签名核对，跨量纲（V 与 m、mol/L 与 mg/mL 且无摩尔质量）拒答；`°C`/`°F`/`degC`/`degF`（以及无说明的 C/F）是仿射温标，明确拒答，不做纯比例换算；非法幂次/空串拒答。换算因子是 10 的整数次幂，value 与 error 同乘，零保持零；非对象、非数值/布尔/NaN/±Inf、负 error、溢出或下溢到 0 均拒答；旧 V/m 请求输出字节与错误串不变。读取 units.json，保留原单位与误差定义；不推算摩尔质量、温度偏移或不确定度合成，拒答时不比较。

### 图内图例遮挡
图例在绘图区内时，给 scripts/curve_trace.py 的原请求增加 legend_masks，逐个填写图例覆盖的半开矩形 [left,top,right,bottom]，均用原图坐标并限制在扫描区内。只用可见点，missing_columns 与 ambiguous_columns 处断开，不补值。脚本会比对邻列未遮挡的正常线宽：残留段被遮罩边界截断且短于正常线宽时，不写入 points 数值 y，改记入 mask_clipped_columns（含 clipped_side、run_pixels，无数值 y），整体 partial 并退出 2；仅紧贴遮罩但线宽完整的列保留，邻列与完整细线不受影响。

### 曲线覆盖区间的有符号积分
先将像素还原为物理量，按断轴、遮挡、缺测处分段。运行 python3 scripts/integral.py request.json --output-dir work，提供 x_unit、y_unit（单一单位符号）和 segments（三层数组，每段至少两个 [x,y]，段内严格单调指 x，段间范围不重叠）。integral.json 的 areas 按输入段顺序列出，统一沿 x 递增，以 y=0 为基准。covered_area 仅为可见段梯形近似之和，列明缺口与采样限制，不能当作全域面积。

### 图像过曝与高光饱和检查
怀疑图像过曝或高光饱和时，先确认图像未被裁剪且明确需要检查的区域。运行 python3 scripts/image_qc.py request.json --output-dir work，输入 image 与可选 roi（半开 [x_min,y_min,x_max,y_max]，默认整图）、background（RGB 0..255，缺省取 ROI 内不透明像素最频 RGB；若 ROI 全为同一近白 RGB 且整图主背景不同，则改用整图最频 RGB 以免把饱和块自身当背景）、background_tolerance（默认 24）、max_clipped_fraction（默认 0.05）。脚本只做像素级启发式质检：前景中 min(r,g,b)>=250 的近白像素占比超阈值时 image_qc.json 给 status="partial"、overexposed=true、flags=["highlight_clipping"]、退出 2，仅提示高光饱和风险，不推断是传感器过曝、反光、叠加还是压缩/色彩管理造成；foreground_pixel_count=0（均匀或全透明 ROI）给 insufficient_evidence、overexposed=null、退出 2，不得当作未过曝；白底黑线等深色前景不误报。flagged 区域不得据此推断数值，需人工复核或换用未过曝数据源。

**堆叠柱自动分段** 需要读取多系列堆叠柱时，不用手填每段上下边界：用 `pixel_probe.py` 得到 `plot_bbox`（按上文规则内缩为整数半开框）与 `main_colors` 主色后，记录 ≥2 个不同 RGB 的 `series_colors`（顺序任意，脚本按实测报告自底向上 `stack_order_bottom_to_top`）、整数 `baseline_pixel`（柱体最底行须为 baseline_pixel−1；若图为整数倍最近邻放大或底部轴脊线宽 >1 px，用 `stacked_bars.resolve_inner_baseline` 或 `stack_answers.py` 自动取轴脊带最上行/无横脊时底部刻度顶行为内缘基线，真实脱底仍按 not_on_baseline 拒答，不靠放宽容差）及可选 `color_tolerance`（默认 24）、`fig_id`/`series_id`，写入请求后运行 `python3 /skills/weekly-skill/scripts/stacked_bars.py /app/work/stacked-bars-request.json --output-dir /app/output`（不加 `--output-dir` 时读 stdout JSON）。脚本从基线行向上逐列识别每根柱的声明系列色连续段；每段输出 `series_index`/`series_color`/`top_pixel`/`bottom_pixel`（边界约定：`top_pixel` 为首个着色行，`bottom_pixel` 为最后着色行 +1，相邻段共享边界，可直接喂 `stack.py` 的 `top_pixel`/`bottom_pixel` 求 `top−bottom` 贡献）以及 `first_row`/`last_row`/`height_pixels`；每柱给出 x 范围、中心、总上下边界与 `segments`。只有全部柱都含全部声明系列、各柱分段边界一致且同序时才 `answered` 退出 0；缺声明系列（`missing_declared_series`/`missing_series`）、未声明颜色（`undeclared_color_in_bar`）、段间背景断层（`gap_between_segments`）、贴/越 bbox 或顶部裁切（`clipped_at_plot_bbox`）、基线错位（`extends_to_or_below_baseline`/`not_on_baseline`）、柱内透明像素（`transparent_pixel_in_bar`）、声明色重复或间距≤容差（同色不可分）、列间不一致/异序（`non_rectangular_or_inconsistent_segments`/`inconsistent_stack_order`）均写入 `refused` 且绝不猜边界；无有效柱 `insufficient_evidence`、部分有效 `partial` 均退出 2。与轴对齐的小型孤立色块（如图内图例色块）只记入 `ignored_components` 不当作段；与某柱同宽对齐的悬浮色块按 `gap_between_segments` 拒答。输出仅像素几何，数据坐标仍由 `autoscale.py`/`calibrate.py`/`stack.py` 换算。

单图、零起点线性左轴、等间隔主刻度、每柱系列齐全时运行 python3 -B scripts/stack_answers.py case.json request.json result.json。case 的 `organizer_supplied_scope.required_actual_image_files` 唯一文件名须匹配；旧夹具兼容 `supplied_scope`，两者同时存在且必做图像/原表清单不一致时拒答，两者都缺失也拒答。request 提供 image、labels.left（自上而下数字字符串，属于刻度标签，与图例文字标签分开）、groups（从左至右）、series（按颜色顺序的图例名）、series_colors、unit。先核实颜色与轴型；放大图/粗轴脊按轴脊带内缘或底部刻度顶行校正基线（记录 uncertainty），柱体仍须止于基线−1，脱底/缺段/混色仍退出 2 且不覆盖旧文件。result.answers 每项含 group、series、value、unit、原图横坐标和上下边界，按像素高度乘每像素刻度差估算。退出2时不要使用旧文件，改为逐柱核实并说明缺口。仅适用于标准字段合约。

**点值/多图与表格组装** 用 `build_result.py` 从已核对产物生成 `result.json`（单图与多图共用同一套表格组装；全部校验通过后经临时文件 `os.replace` 原子替换，任何拒答均保留旧文件）。单图请求 `{"source_id":"图文件名","refs":[{"folder":"calib","id":"p","side":null}],"extras":{}}`，folder 是请求目录下相对路径，须含同次 calibrate 生成的 calibration.json 和 digitized.csv；双轴 side 用 left/right；extras 只填契约另需的顶层字段；先核实图与标定的对应关系，勿传手写读数。多图读点时在标定阶段按原图独立保存请求同目录 `sources.json`（case 声明的原图 source_id 到唯一相对子目录的映射，禁止按答案倒推或改写）；请求用 `sources` 数组（每项 `source_id` 与 `refs`，每条 refs 仍写 folder、id、side）加 `extras`，按 `case.json` 题面顺序组装且请求顺序不影响输出字节。需要同时把必做原表组装进 `result.json` 时，给同一请求增加可选 `tables`（单图/多图均可；不传 `tables` 时保持旧行为与字节输出；多图请求提供 `tables` 时须为非空数组，无必做原表时省略该键）：`"tables":[{"source_id":"必做表 id","headers":"output/table1_headers/headers.json","cell_values":"output/table1_cell_values.json"}]`。`tables` 必须按 `case.json` 的 `organizer_supplied_scope.required_literal_source_table_ids` 恰好一一覆盖（缺表、重复、额外表 id 均拒答）；headers/cell_values 都是请求目录下相对路径（绝对路径、`..` 越界或符号链接逃逸均拒答），分别来自同表同次 `headers.py` 与 `cell_values.py` 输出（后者把 stdout JSON 存成文件）。构建器读取两端 JSON 互核：`status` 必须为 `answered` 且 `refused` 为空、单元格数一致且 `index` 逐位连续 `0..n-1`、表头链每项含非空 `id`/`label`、`cell_values.raw_text` 与 `headers.value` 逐字一致、数值/上限均为有限数（拒绝 NaN/Infinity），并按 raw_text 用 `cell_values.classify` 复算 kind/value/uncertainty/limit/limit_label 后全字段比对（单改实测值、不确定度、上限、类别或 injected 字段均拒答；uncertainty 须有限非负）；按原表顺序生成每表 `source_id`/`table_id`/`header_paths`（`id:label` 链）/`cells`（保留 `index`/`raw_text`/`kind`，仅 `measured` 写 `value`、带 ± 的 `measured` 另写 `uncertainty`，`upper_bound` 与 `lower_bound` 写 `limit`、`lower_bound` 不写 `value`/`limit_label`、`< LOD` 的 `upper_bound` 原样写 `limit_label="LOD"` 且不写 `limit`，`—`/未检出的 `missing`/`not_detected` 不补零；不含 `limit_label` 的单元格不输出该键，保持旧输出逐字节不变）/`headers_json`，并逐格追加 `direct_observation`（measured/upper_bound/lower_bound）或 `not_reported`（missing/not_detected）claim。每个 tables 项可附 definitions 映射原表脚注中的 missing 或 not_detected 符号，兼容旧请求默认仅 — 表示缺失；若无脚注依据请显式传空对象，未知符号拒写。全部表齐备且图/表均有效时最终 `status="answered"`，scope.coverage 恰为必做图像 + 必做原表（按 scope 顺序各一次）；缺任一图/表、表与图 source_id 交叉冲突、清单未知/重复/越界或 CSV 不一致均退出 2 且旧 `result.json` 字节不变。多图清单是信任起点，仅证明目录与请求一致，不证明标定内容与源图字节对应。结果说明以是否出现 `lower_bound` 分支：没有任何 `lower_bound` 的旧表保持原 has_missing 判定与原说明字符串逐字节不变；出现 `lower_bound` 时按实际存在的类别生成说明且绝不出现未存在的类别——仅 lower_bound 写「表格单元格按原文字面保留：lower_bound 只作严格下限、不补零；完整表头链、原文本与语义见 result.tables。」，同时有 missing/not_detected 追加「；missing/not_detected 不补零」，同时有 upper_bound 改写为「表格单元格按原文字面保留：upper_bound 只作严格上限、lower_bound 只作严格下限，均不补零」再按需追加缺失说明（单独下界表不得含 upper_bound 或严格上限字样）。出现带 uncertainty 的 measured 单元格时仅在 uncertainties 追加「表格 ± 仅转述原表明示的对称不确定度，其范围仅用于阈值比较。」，无 ± 旧表输出逐字节不变。

**源图内容身份（SHA-256）**：多图时每张原图的 calibrate 请求必须显式带 `source_image`（请求文件相对路径或绝对路径，须为可读常规文件；字段非法/缺失文件/不可读则 calibrate 退出 2 且不写 calibration.json 与 digitized.csv；未提供时旧输出逐字节不变），calibrate 把该文件原始字节的 SHA-256 小写十六进制写入 calibration.json 顶层 `source_image_sha256`。build_result.py 多图模式要求每个 source 的 calibration.json 含合法 64 位小写 hex `source_image_sha256`，并始终以 `case.json` 所在目录 + 题面 `source_id` 定位真实源图（不信任 sources.json 的 folder 路径），重新计算真实图像字节 SHA-256 后逐一比对；缺字段/格式非法/缺源图/source_id 绝对路径或含 `..`/越出 case 目录/内容不符（如互换 A/B 图像字节、互换标定目录或清单路径、用 B 图生成 A 标定）均退出 2 且在 `os.replace` 前失败，旧 result.json 字节不变。该哈希只证明「标定产物与 case 指定的真实源图文件字节一致」，不证明像素坐标确实从该图量出、不防同图内读数篡改；不得据此声称人工复核通过。多图正例需真实源图文件与带 `source_image` 的标定产物。

### 图例色块像素提取（legend_patches.py）
已知图例所在区域、不想逐块肉眼看 RGB 时，运行 `python3 -B /skills/weekly-skill/scripts/legend_patches.py /app/work/legend-patches-request.json --output-dir /app/output`（省略 `--output-dir` 时读 stdout JSON）。请求为 `{"image": "figure.png", "legend_bbox": [x_min, y_min, x_max, y_max], "labels": ["按阅读顺序的图例文字"], "color_tolerance": 24, "min_patch_pixels": 12, "background": [r, g, b]}`：`legend_bbox` 是零基半开整数框，必须完整包含色块并留边距，越界/倒置/非整数即拒答；也可缺省 / 传 `"auto"` / `null` 启用纯像素自动定位（返回 `legend_bbox_source:"auto"`、`auto_selected` 与 `auto_candidates` 候选来源），自动模式要求色块尺寸一致且按单行/单列规则排列、有相邻文字标签或全图仅含单一图例簇，外框仅用于求内缘并记入 `auto_candidates.enclosing_frame_bbox`，自动选出的区域不含框线但坐标与显式内框逐块一致；圆角抗锯齿框或分段细边可拆成多个连通域，自动模式把内容框之外、包围同色块簇的边框分量成组识别为同一 enclosing frame，并从干扰检查排除（真实 matplotlib round/square/frameless/title/ncol=2/框外图例与多段合成框均按此处理；纯色抗锯齿文字细笔画如字母 l/I 归文字而非框线，标签邻接优先取色块右侧/上下方以避免轴刻度文字混入）；数据线、额外实色色块、裁切外框、多等价区域与混色补丁仍拒答。显式 `legend_bbox` 旧请求与旧输出保持逐字节不变；`image` 相对路径按请求文件所在目录解析；`labels` 为人工按阅读顺序抄录的图例文字（非空、唯一）；`background` 可选，缺省取框内不透明像素最频色；`color_tolerance` 为两色块 RGB 欧氏距离判歧义阈值（默认 24，同色或距离≤容差拒答）；`min_patch_pixels` 为色块最小像素数（默认 12）。脚本只在 `legend_bbox` 内找非背景实心单色矩形连通域；文字笔画、细边框等记入 `ignored_components`；透明像素、非实心/多色噪声补丁、色块贴/越框或图像边缘、候选数≠labels 数、混合/对角布局、同色或近色歧义一律拒答。输出 `legend_patches.json`：`status`、`swatches`（每项含 `label`/`color_rgb`/`bbox`/`pixel_count`）、`series`、`series_colors`（与 `labels` 同序）、`ignored_components`、`uncertainties` 及 `layout`、`image_size`、`background_rgb`；拒答退出 2 且不输出 `series`/`series_colors`。布局为一列时按上到下、单行时按左到右绑定；补丁位置或标签顺序改变时映射随之改变。**labels 分开约定**：本脚本的 `labels` 是图例文字（系列名）的人工抄录，`stack_answers.py` 的 `labels.left` 是 y 轴主刻度标签（自上而下数字字符串），两者是独立人工输入，不得互相替代或把图例名当刻度标签。提取出的 `series`/`series_colors` 可直接填入 `stack_answers.py` 请求，免除人工逐色块取 RGB；图例文字本身仍需人工读图确认，脚本不做 OCR，色块色调也可能受抗锯齿/压缩影响，须在 `uncertainties` 核对。

build_result 用标定参数、轴侧和原始像素复算 x/y、1σ 与端点读数。定位范围越过分段边界时对应 bounds 必须为 null。该检查仅证明元数据自洽，图上选点、刻度与来源仍需对照原图。

stack_answers.py 可选请求字段 `"compare":[["组A","系列甲"],["组B","系列甲"]]`。按图中的组序和正确图例填写，仅限同系列跨组或同组跨系列。result.comparison 为前者减后者（保留 pair/unit/segment_ranges/difference/difference_range/order/statistical_significance/basis），并新增 `axis_calibration`：以首末刻度标签的像素直线为参照，逐刻度给出 `residual_px`、`expected_pixel` 与最大绝对残差 `max_abs_tick_deviation_px`（固定等距刻度为 0.0）；内部主刻度相对该直线偏移不超过 1 px 时仍标定，残差单独报告且不并入 `difference_range`/`order`，超过 1 px 拒答退出 2。固定刻度标定，每条边定位 ±0.5 px，段高 ±1 px，差值 ±2 px。范围含零时 order=unresolved，否则 greater 或 less。范围不含刻度系统误差，不能当作置信区间，统计显著性一律 not_determined。比较结论 claim 沿用现有六类结论类型中的 `inference`（不新增 kind、不扩大 `validate_result.py` 的六类集合，未知类型仍被拒绝）。

横排居中组名可同时提供 `group_label_alignment="horizontal_center"` 和 `group_label_positions={"A":120,"B":240}`。从原图文字独立读取中心横坐标，禁止用柱中心代填。每个位置须在对应柱宽内且距中心≤2 px。只核对顺序，不验证文本抄录。未提供两字段时沿用人工顺序。

比较时另见 `comparison.axis_calibration.sensitivity`。首末刻度各 ±0.5 px，跨度 D>1，数值跨度 V，比例尺范围为 [V/(D+1),V/(D−1)]。shared_scale_only_range 只变动共同尺度，combined_difference_range 再计差值 ±2 px 的边缘误差，二者不改变原差值方向判定。

多面板堆叠图使用 stack_answers.py，请求含 image 与 panels（基线同样按各面板轴脊/刻度内缘校正）。以 panel_probe 几何行序 panel-1、panel-2 等为键，每个值独立提供 groups、series、series_colors、可选组名位置与对齐，以及 axis（例 {"source_panel":"panel-1","left":["100","50","0"],"unit":"mV"}）。从各自面板抄录刻度并保留来源。缺项、来源错位、轴框与刻度不符均整单拒答。面板编号不证明印刷字母，脚本无法识别来源标对但数字抄错的情况。按 panel_id 区分答案，scale 为单位每像素。跨面板可加顶层 compare，传两个仅含 panel_id、group、series 的对象，必须来自不同面板且物理量可比。仅支持 units.py 的电压或长度单位。第一项减第二项，以第一项单位输出 result.comparison。sides 分列轴框、标定及读数范围，柱段高度 ±1 px 与各轴首末刻度各 ±0.5 px 独立取极值，区间触零即 unresolved，不推断统计显著性。零边界只按浮点运算舍入尺度归一：取差值/范围端点/读数端点的最大绝对值为幅度，tol=8×machine_epsilon×幅度（不设绝对下限），仅当 |difference|/|lo|/|hi| ≤ tol 时归一为 0.0（避免 -0.0），否则保持原值；单面板 compare 不变，不新增输出字段。多面板与必做原表联合组装时，顶层请求可为 {"image","panels","tables"}（仅增加可选 tables 键，纯面板请求不传 tables 时保持旧行为与输出字节不变）：tables 为非空数组，每项同 build_result.py 表请求（source_id、headers、cell_values、可选 definitions），相对路径按请求文件所在目录解析；复用 build_result.build_tables 对每个必做原表逐一核验 source_id 属于 case 的 required_literal_source_table_ids、无缺表/多表/重复表、headers 与 cell_values 表头链及 raw_text 逐字一致、按 cell_values.classify 复算 kind/value/limit/limit_label（LOD 保留 limit_label="LOD" 且不写 limit，missing/not_detected 不补零）、拒绝路径穿越/绝对路径/符号链接逃逸；结果 result.tables 按原表顺序写入表对象，逐格追加 direct_observation/not_reported claims 与表格 LOD 说明 uncertainties，result.scope 写为 required_images=[src]、required_tables=必做原表清单、coverage=[src]+必做原表（各一次），并可用 validate_result.py 核验。缺表、多表、篡改、路径逃逸、任一坏面板或表校验失败均在写出前退出 2 且旧 result.json 字节不变；全部通过才输出 answered，面板答案仍保留各自 panel_id/panel_order/scale/unit 与来源，不把跨面板数值混算。

legend_patches.py 可传 label_positions（标签名到原图文字中心 [x,y] 的映射）。独立抄录，不用色块坐标代填。仅支持右侧文字，中心纵向距色块像素中心 ≤2 px，横向从右边界到同行下一块左边界前或图像末尾。须唯一匹配 labels 阅读顺序，不做 OCR 或改写标签。

pixel_probe.py 在竖轴外侧（left/right）与水平轴外侧（top/bottom）都要求短刻度有可见终点，额外检查上限后一像素。贯穿扫描窗或被 ROI 边缘截断的线不作刻度。共边时分别给左右或上下面板 ROI 和本侧完整标签，数量冲突拒答。

pixel_probe.py 使用原图 image 和半开 roi 时可传 tick_context=true，仅沿框内已经起始的外向暗线继续检查至 max_tick_length 后一像素。借助框外可见终点的刻度标 endpoint_source=original_image。物理裁剪、透明终点或贯穿线无法恢复。坐标仍相对原图。

curve_trace.py 仅对确认连续的实线传 continuous_line=true。internal_gap_ranges 是原图缺读列半开区间（含歧义），不含两端留白。按 point_slices 的 [i,j) 分别取 points[i:j] 送 calibrate.py，逐段检查无拒读后将标定点对列表分段传 integral.py 的 segments。单点不能积分，拒读处须再拆分，禁止补点或跨段相连。

validate_result.py result.json --case case.json --check-questions 要求 case 明确提供非空唯一字符串列表 question_ids。result.answers 按 question_id 各一次。status=answered 要求非空文本 answer、source_id 和从 0 起指向同来源 claims 的整数 claim_index。status=insufficient_evidence 只允许 question_id、status、非空文本 reason 三键。仅检查结构和引用，不判断内容真伪，不自行编造题号。未显式传 flag 但 --case 且 case 声明 question_ids 或 question_cells 时自动运行本组检查：自动模式下仅 result.status=answered 时缺问报 question_missing，partial/insufficient_evidence 只豁免缺问，已有错引、重复、未知或悬空引用仍失败；显式传 --check-questions/--check-cells 保持原严格语义与 stdout 输出不变。

build_result.py 可选 case.source_html={"表ID":"materials/table.html"}，须一表一文件覆盖全部必做表。仅限 case 目录内相对路径、UTF-8 单表。按 headers.py 逐格复核完整表头链与原文，再核对分类。失败退出 2，保留旧结果。只验证与指定原表一致。

仅在问题清单全为表值严格大于判断时启用 case.threshold_questions 数组。每项给 question_id、source_id、从零起的 cell_index、metric、unit、有限数字 threshold。完整表头链各段中须有且仅有一段标签精确为 metric (unit)（零次或多次命中判未决，不猜列）。result.answers 逐问输出 judgment 布尔值或 unresolved 和 reason，后者表示已回答可判定性但总体 partial。原图答案在 result.point_answers。限值保留原义，未知符号保留原文。对带 uncertainty 的 measured 单元格按 reported ± range 保守判断严格大于：value−uncertainty > threshold 才 True，value+uncertainty ≤ threshold 才 False，其余（含下端点恰等 threshold）为 unresolved；上端点恰等 threshold 为 False；该区间只转述原表明示的 ± 范围，不推断真实值界限、SD/SE 或显著性。

仅对每问都须引用单元格的清单使用 validate_result.py result.json --case case.json --check-cells。包含 --check-questions，另须从题目独立提供 case.question_cells={"问题ID":{"source_id":"表ID","cell_index":0}}，覆盖 question_ids。禁止从答案反填。答案和所指 claim 都带 source_id、cell_index，claim.location 为「表ID / cell_index=0 / row_or_col」。单元格 index 从零起，按原表固定，不随声明顺序改变。只核对引用身份，不验证结论语义。仅传 --case 且 case 声明 question_cells 时也自动运行本检查（无需 --check-cells）；自动模式跳过 status=insufficient_evidence 的拒答答案（其 payload 仍由逐问检查核验），已有 answered 答案引错单元格仍报 question_cell_reference；显式 --check-cells 保持旧语义与输出不变。

### 显微图像目标连通域形态（morphology.py）
需要从显微/照片图像中按已知前景色统计目标结构数量、面积、质心或尺寸时，运行 `python3 /skills/weekly-skill/scripts/morphology.py request.json --output-dir /app/output`（同时写 `morphology.json` 与 `morphology.csv`）。请求字段：`image`（请求文件相对路径或绝对路径）、`target_color`（[r,g,b] 0..255 整数，来自图例/肉眼核对的前景色）、可选 `color_tolerance`（RGB 欧氏距离，默认 24）、`connectivity`（4 或 8，默认 8）、`roi`（半开整数框 [x_min,y_min,x_max,y_max]，默认整图，越界/倒置/非整数拒答）、`min_area_px`（整数 ≥1，默认 1）、`isotropic`（布尔，默认 false；仅当明确声明方像素/等比例放大时，才可用单一方向比例尺补齐另一方向）。只有不透明（alpha=255）且与 `target_color` 距离≤容差的像素算前景，透明同色像素不计。连通域只在 ROI 内计算，`bbox_px` 用整图坐标、`centroid_px` 取像素坐标均值；触 ROI/图像边界者写入 `partial_objects`（`touches_roi_edge=true`），面积 < `min_area_px` 者写入 `excluded_small_objects`，二者均不计入 `objects`/`count`。可选 `scale_bars` 为数组，每项给 `direction`（x/horizontal 或 y/vertical）、`physical_length`、`unit`、`pixel_length` 或 `p1`/`p2`，可选 `pixel_uncertainty`/`physical_uncertainty`；同方向多条须在不确定度内一致，x/y 单位冲突拒答。输出 `objects` 每项含 `area_px`/`centroid_px`/`bbox_px`/`width_px`/`height_px` 及 `width_physical`/`height_physical`/`area_physical`/`equivalent_diameter_physical`（无标定方向保持 null；缺纵向且未声明 isotropic 时不报 `height_physical`/`area_physical`；x/y 各向异性时 `equivalent_diameter_physical=null`）。无匹配前景或没有完整对象给 `insufficient_evidence`、退出 2；存在 `partial_objects`/`excluded_small_objects` 或仅有单向标定时给 `partial`、保留 `objects`、退出 2。脚本只报告像素连通域几何，不把连通域等同于细胞/颗粒，不做统计显著性；抗锯齿/阈值/染色变化需人工核对。

**双 x 轴（bottom/top）**：`autoscale.py` 的 `axes.x` 可写 `{"bottom":{"ticks":[...],"unit_hint":"s"},"top":{"ticks":[...],"unit_hint":"ms"}}`（每侧独立 `ticks` 标签/像素，可选 `unit_hint` 与轴端 `multiplier`/`offset`，各自独立判别 linear/log10/反向并给 anchors；缺侧/判型失败只标记该侧 insufficient_evidence，不改单轴请求行为）。`calibrate.py` 检测 `axes.x` 含 `bottom`/`top`（或 `dual`）后进入双 x 模式：每个点必须显式给 `x_axis` 为 `"bottom"` 或 `"top"`，按该侧 anchors/单位/分段换算并输出 `x_axis` 列与字段；缺失、未知或标记无效的侧进入 `refused_points` 不默认另一侧，全部有效才 `answered` 退出 0，部分有效 `partial`/全无效 `insufficient_evidence` 退出 2。可与双 y（`axes.y` 的 `left`/`right` + 每点 `y_axis`）同时使用，输出 CSV 同时含 `x_axis`、`y_axis` 列；旧单轴与旧双 y 请求的 JSON/CSV/退出码逐字节不变。双 x 产物交给 build_result.py 时每条 refs 必填 x_axis（bottom 或 top），side 仍表示 y 侧，单 y 填 null。按 id 和两侧联合定位，单 x 省略 x_axis。

显微图封闭孔统计可在 morphology.py 请求中启用 `measure_holes: true`。逐个完整目标统计不通向其外框边界的背景区，前景 8 连通时背景用 4 连通，反之亦然。JSON 和 CSV 的 hole_count、hole_area_px、filled_area_px 表示孔数、孔面积、前景加孔面积。双向标定齐全才给 hole_area_physical 和 filled_area_physical，单位为标尺单位的平方。内部其他前景岛不计入孔面积。透明像素按非前景处理，存在遮挡或嵌套环时勿汇总为整幅图的孔隙率。

无 question_cells 的逐问原文读取可在 build_result 请求内加 label_questions 数组，每项如 {"question_id":"q","source_id":"Table V","labels":["A","D (mg)","Row 1"]}。按题意给出表 ID 和完整 headers 标签链（隐式网格先列后行，显式按引用顺序），必须有 case.source_html 原表映射，不改 case。可与 threshold_questions 同时使用：result.answers 先按 case 顺序列阈值答案、再按请求顺序列标签答案；跨两类问题的 question_id 必须全局唯一，重复即整单拒答；仅阈值或仅标签请求保持旧行为。仅唯一精确匹配可返回原文及引用，需自行核对题意与标签。

threshold_questions 可显式指定 target 为 reported_mean（仅题干明确所报均值时比较中心值；measured 单值/± 格均可比较，非实测格逐问未决）、reported_range（整个报告范围严格大于阈值才为真，上端不超过为假；measured 无 ± 或非实测格逐问未决）或 population（单凭 ± 或其他格一律未决）。definition 仅按表注明示填 SD、SE、CI，否则 undefined。非法枚举、仅 definition 无 target 或向问题注入数值字段仍整单拒答。不推断显著性。省略两字段沿用旧范围逻辑。

build_result 请求可加 "original_pixels":true，仅适用于原图像素坐标。calibrate 须传 source_image，逐来源 SHA-256 核对后用 Pillow 解码同一份原图字节，检查所有点 0≤x<W 且 0≤y<H。裁剪或缩放坐标先还原。界内不证明读到了目标曲线。

### 比例尺像素探测（scale_bar_probe.py）
当显微图/照片比例尺尚无手工端点、但图中可见唯一实心轴对齐比例尺时，可先运行 `python3 /skills/weekly-skill/scripts/scale_bar_probe.py /app/work/scale-bar-probe-request.json --output-dir /app/output`。请求字段仅允许 `image`（必需，相对路径按请求文件所在目录解析）、`roi`（可选半开整数框，默认整图）、`bar_color`（可选 RGB 0..255 整数；省略时以 ROI 内不透明像素精确 RGB 众数为背景、距离背景 > 容差者为前景，众数并列拒答；给出时距离 bar_color ≤ 容差者为前景）、`color_tolerance`（可选，默认 24，范围 0..√3·255）、`orientation`（可选 `x`/`y`/`auto`，默认 auto）、`min_length_px`（可选正整数，默认 10）；未知键拒答。固定校验顺序：请求字段与键白名单 → `image` 路径与解码 → ROI 范围 → 选项 → 像素成分。像素约定为零基像素索引、像素中心在整数坐标；`p1`/`p2` 为外边界（最外前景像素中心外 0.5 px）：横向 `p1=[xmin-0.5,(ymin+ymax)/2]`、`p2=[xmax+0.5,(ymin+ymax)/2]`、`length_pixels=xmax-xmin+1`，纵向同理；`bbox_px=[xmin,ymin,xmax+1,ymax+1]` 为半开框；`thickness_pixels` 为短边像素数；`endpoint_uncertainty_px=0.5`、`length_uncertainty_px=1.0`（两端半像素最坏和，不是统计置信区间）。仅当不透明（alpha=255）8 连通前景成分是实心轴对齐矩形、长度 ≥ `min_length_px` 且长宽比 ≥ 3.0 时才算候选；必须唯一，指定 orientation 时须匹配。ROI 内有任何 alpha≠255 像素（透明）、无候选、多候选、斜向/非实心、过短、过厚（长宽比 <3）、背景或尺色众数并列、与文字/边框/图元素粘连致非实心、贴/越 ROI 或图像边缘（裁切）均整单 `status="insufficient_evidence"`、退出 2 且不输出任何长度/端点/bbox；不得自动挑最大成分。输出 `scale_bar_probe.json`（同时打印 stdout）：`status`/`reason`/`measurement_kind="pixel_geometry_only"`/`image_size`/`roi`/`orientation`/`p1`/`p2`/`length_pixels`/`thickness_pixels`/`bbox_px`/`aspect_ratio`/`color`（矩形内众数精确 RGB）/`background_color`/`color_source`/`color_tolerance`/`min_length_px`/`endpoint_uncertainty_px`/`length_uncertainty_px`/`note`/`uncertainties`。只做像素几何，不推断物理长度/单位、不 OCR 比例尺文字、不自动判定过曝（另用 `image_qc.py`）；把 `p1`/`p2` 或 `pixel_length` 交给 `scale_bar.py` 并另附人工核实的物理标尺标签与来源。合成渲染只验证像素几何与拒答规则，真实照片/显微图泛化未验证时须明示。

突出度向两侧越过等高峰和平台，遇严格更高点或窗口边界停止，峰高减去两侧最低值中较高者。半高宽仍受邻谷限制，即使次峰被过滤也不跨峰。

单位换算按 V = W/A 处理，质量基准为 g，W 与 V 的基准倍率均含 10³。面板比较仍须确认相同物理指标和可比条件。

### morphology 同图标尺
仅在已确认像素等比例时给 isotropic=true，目标 roi 外另给 "scale_probe":{"roi":[0,40,80,60],"physical_length":8,"unit":"nm","bar_color":[0,0,0]}。从原图读取，标签须人工核实，可用 scale_bar_probe 的探测选项。两框半开、不得重叠，不得同时给 scale_bars。双尺、截断、方向冲突或证据不足整单退出 2，不回退。JSON 保留探测端点与长度，端点 ±0.5 px、长度最坏 ±1 px，scale_range 和 area_scale_range 仅计标尺定位误差，面积共用同一尺度的平方，非统计 1σ（该字段为 null），未含目标分割及标签误差。默认仍用原有手填模式。

图表混问可在 build_result 请求加非空 point_questions，如 [{"question_id":"P1","source_id":"fig.png","folder":"cal","id":"P","side":"left"}]。只允许示例五键，双 x 轴还须加 x_axis (bottom/top)，单 y 轴 side 用 null。除题号与来源外须与该图唯一 refs 项全等。题号与标签问、阈值问全局唯一，与 case.question_ids（如有）一致。answers 逐问引用原 claim，point_answers 保留所有原图读数含未问点。与整表逐格映射 case.question_cells 同用时拒写。

curve_trace 细线模式显式加 "antialiased":true 与 "background_color":[255,255,255]。已知均匀背景 B 与系列 F 为不同整数 RGB。仅使用不透明且未遮罩像素 P，d=F−B，c=min(1,(P−B)·d/|d|²)，要求 c≥0.02、RGB 欧氏残差 |P−B−cd|≤3。color_tolerance 只用于透明排除记录。整数索引为像素中心，单段 coverage_sum=Σc，y=Σcy/Σc，误差为距最远段内中心的距离（至少0.5px），仅几何定位。多段、遮罩截断、缺列沿用原规则，不插值。返回 antialiased、background_color 与 coverage_centroid 方法。不能区分同混色轨迹干扰，不适用 JPEG、未知背景、渐变、过曝。仅验证合成与 Agg 渲染，期刊图泛化未知。

morphology 仅 scale_probe、isotropic=true、measure_holes=true 联用时对非触边且可换算的孔及填充区域在 JSON 加 hole_area_scale_range、filled_area_scale_range。对固定分割像素数 N、物理长度 S、探测长度 L 与界 b，范围为 [N(S/(L+b))², N(S/(L−b))²]。两端点各 ±0.5px，长度最坏界 ±1.0px。开口孔为 [0,0]，标尺区双尺拒答，手工标尺与 CSV 无新增列。仅几何界，不代表 1σ、标准误或置信区间，不推断生物结构或显著性。仅 Pillow 合成验证，真实显微图、文字 OCR 与抗锯齿未验证。

### feature_answer.py
将 scripts 加入 Python 模块路径。按图例分色生成原图大小的二值 PIL 掩码（非目标为零），从主刻度或 x 标定取整得到 x，按图注选轴。直接按题序追加返回对象，禁止转填数值。

```python
from feature_answer import answer
answers.append(answer(source, label, axes, side, mask, x, (top,end),
                      part='marker', radius=3, target=None, allowance=1.5))
```

axes 按侧存 calibrate.prepare_axis 的返回值。窗口行上界不含 end。仅用于孤立实心标记或折线穿过连续竖棒且上下帽清晰的图。marker 取中心列中点，radius 取标记内部半宽。center 用左右两对列估算折线交点，lower/upper 按标定值排序，radius 取帽内半宽且超过线宽。target 指定换算单位。按分辨率设置 allowance，返回两侧像素扰动的最大绝对偏差。拒读或遮挡、粗线混入时逐问回看原图，不能确认则写明缺口。

若合同允许 unknown 和 partial，用 read_slot 替代 answer，额外传 limitations=gaps（每例新建空列表）。缺像素、截断或遮挡会保留题位、来源、原因，不填数值。gaps 非空时将其并入 limitations 并置 partial。对依赖这些读数的比较先核查各操作数，证据不足则写 unknown，不能把缺值算成否。轴侧、参数等配置错误仍须修正。二值掩码不能识别所有遮挡。

求同一系列采样最大值时，先按题意列全预期位置（含遮挡点），每处调用 read_slot，保留列表 rows。用 feature_answer.maximum_slot(rows, limitations=gaps) 回答最大值，其余问题仍引用各自读数。不得先筛可见点或对空像素列取极值。返回最大估计值，误差覆盖其他点可能更高的情况，不证明唯一峰位或采样间的极值。

完整且孤立的带帽折线可用 radius='auto'。从中心列两端向左右量取最短连续半宽的 80%，用作探测半径，避免固定像素宽度随分辨率失效。仅适用于中心列贯穿两帽且帽宽明显大于线宽的二值图，先排除相邻图元粘连。

若确认每个采样位置都有实心标记、x 穿过中心、窗口包含全部可能高度，且中心像素只能是系列色或已知遮挡色，可向 read_slot 传 occluder=同尺寸遮挡色二值图。仅对单段轴且中心残片两侧都有支持时，按该列两色并集的完整行范围外扩 allowance 换算上界。未知点仍为 unknown，marker_bound 仅供 maximum_slot 内部比较，严格低于可读最大值下界才可排除。保留遮挡说明。若可能缺测、另有遮挡、仅有连线或无法确认上述假设，省略 occluder。

自动半径模式会用两帽中点校正横向取整，要求两侧折线各有约三个帽半宽的独立直线段。分别拟合两段并外推到帽中心，取两次预测均值。两侧相差超过 2 px、断线或帽与折线难区分时拒读。locator 的 x 是输入采样列。短线段请放大原图核查，不要用对称列平均估算明显转折。

自动模式在两帽之间发现一段额外横线时，核对两侧折线的预测位置和笔画宽度。仅在两侧均与单一折线吻合时读取。若有同色重叠系列，先人工分离。像素坐标以左上角像素中心为 (0,0)，绘图边界坐标转为像素索引时减 0.5，默认不再平移。

仅当原始 Agg 图的刻度吸附到像素网格、折线未吸附且轴由这些实测刻度拟合时，可给 answer/read_slot 传 agg_tick_px（刻度笔画宽度按渲染器取整后的正整数像素数，非刻度长度）。奇数宽时仅将 center 的换算位置加 0.5 px，locator 保留原位置。帽端与标记不变。吸附仍有舍入误差，保留读数范围。未知渲染设置、重采样图、已校正轴或理论坐标轴请省略。

### 按题给 x 查散点（scatter.py 与 feature_answer.py）
单框、实心圆、系列颜色明确时，用
`feature_answer.scatter_slots(image, labels, color, xs, x_unit, y_unit, limitations=gaps, side='left')`。
image 为原图路径，labels 按像素顺序抄录 bottom 从左到右及所选纵轴从上到下的全部主刻度字符串，color 为图例 RGB 列表。xs 用题序和原轴单位，无需点位或框坐标。复核轴型与单位，轴端有倍率或偏移时先还原刻度与问题值。默认 ±1.5 px 仅估读图定位误差。无匹配、多个圆心或歧义色块覆盖目标列时保留 unknown 并合并 gaps；探针失败改为分步标定。只适用于离散采样，不插值，完全重合的点无法区分。

图内图例须另传 legend_bbox=[左,上,右,下]（原图像素，右下不含），框住全部图例并核实范围。完整落框的色块剔除，跨界色块所在列未决。同列仍可读可见圆，保留 gaps，不能据此判断遮挡区内的点或总数。框不清或透明图例与数据重叠时改为局部人工核对。

类别、大小等图例分散时，传 legend_bbox=[框1,框2,...]，逐框标注，勿用覆盖中间数据的大框。仅用于 scatter_slots 或 scatter 的 antialiased=true。任一框完整包含的连通域排除，仅部分相交的保留歧义。核对框间可见点并在答案中记录遮挡区域。
同一系列的采样位置一次传全。一个圆若同时匹配不同 x，相关答案均未决。相同 x 可重复问。分批或只问一个位置时无法检出跨问题误配，若邻近点可能被遮挡，须人工核对。

若实心圆局部被其他已确认系列覆盖，可给 scatter_slots 传 occluder_colors=[[R,G,B],...]。仅凭图例指定前景遮挡色。检查返回的拟合点及其原图，保留定位误差和遮挡说明。仅支持边界大部分可见的小圆，不能还原被图例或同色点遮盖的位置。
