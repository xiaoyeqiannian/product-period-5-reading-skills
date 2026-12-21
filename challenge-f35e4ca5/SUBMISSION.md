# 科研图表解析 Skill —— 提交说明

## 好任务

科研论文中的图（曲线图、散点图、统计图、光谱图、显微图、多子图）与字面原表是结论的核心载体，但读图高度依赖人工核对：坐标轴类型（线性/对数/双轴/断轴）与刻度起点、单位量级（mV vs V）一旦读错，后续结论全错；误差线表示 SD、SEM、置信区间还是范围，图例与系列的对应关系，多子图之间的编号错配，显微图比例尺方向与目标形态，表格严格界值与缺失符号，都会把「无法确定」误写成「观测事实」。

本 Skill 解决的真实问题是：**让 Agent 把一张或一组科研图表与原表读成带单位、带精度、带误差范围、能指回原图位置的结构化结果**，并明确区分「图中直接可读 / 合理近似 / 推断 / 无法确定」，供研究者复核趋势与读数，而不是给出一段像总结的文字。

## 好作品

Skill 本体是 `SKILL.md`（≤8192 B 的最小可执行闭环与调用路由），随包提供 **30 个脚本**与完整接口手册 `references/modules.md`；公开仓库 <https://github.com/xiaoyeqiannian/product-period-5-reading-skills/tree/main/challenge-f35e4ca5> 为项目链接，版本待核对（`GITHUB_URL.txt`）。按 `/input/case.json` 的 `organizer_supplied_scope` 逐一解析必做原图与原表，写出 `result.json`（保留 `output_contract` 全部字段 + 真实 `case_id`）。

**依赖**：Python 3 + Pillow（`pip install Pillow`）。12 个图像/像素脚本需要 Pillow：`bars.py`、`build_result.py`（仅 original_pixels 模式）、`curve_trace.py`、`heatmap.py`、`image_qc.py`、`legend_patches.py`、`morphology.py`、`panel_probe.py`、`pixel_probe.py`、`scatter.py`、`significance.py`、`stacked_bars.py`；其余 16 个脚本仅用 Python 标准库（含 `autoscale.py`、`calibrate.py`、`legend_match.py`、`errorbars.py`、`headers.py`、`cell_values.py`、`validate_result.py`）。

核心能力：

1. **像素测量与面板归属**：`pixel_probe.py` 测轴脊/主次刻度位置、前景主色与绘图区候选并可按序绑定刻度标签；`panel_probe.py` 从像素轴框自动发现多面板；`panel_scope.py` 校验半开 bbox 归属并转局部像素坐标。
2. **轴型判别与标定**：`autoscale.py` 从观察到的刻度标签拟合判别 linear/`log10`/反向/双轴/分段轴型，解析上标指数（`10²`=100、`10⁻³`=0.001、`2×10⁻³`=0.002）、小数逗号/千位分隔，按轴端 `multiplier`/`offset` 还原锚点；支持 `axes.y` 的 `left/right` 与 `axes.x` 的 `bottom/top` 双轴及组合，证据不足或缺侧/错侧一律拒猜。`calibrate.py` 做像素→数据坐标换算（线性/`log10`/反向/断轴/双 y 与双 x 逐点显式侧别绑定），传播锚点残差与像素定位 1σ 误差，输出 `calibration.json` + `digitized.csv`；旧单轴与旧双 y 请求输出逐字节不变。`scale_bar.py` 分别换算水平/垂直比例尺，`units.py` 做同量纲单位/量级换算。
3. **曲线、散点、柱与统计图**：`curve_trace.py`、`legend_match.py`、`legend_patches.py`、`scatter.py`、`bars.py`、`stacked_bars.py`、`stack.py`、`stack_answers.py`、`errorbars.py`、`significance.py`、`boxplot.py`、`spectrum.py`、`heatmap.py`、`trend.py`、`integral.py`、`image_qc.py` 覆盖逐列追踪、图例匹配、三端误差线、显著性括号端点绑定、箱线图须定义、光谱 FWHM、热图色条反演、OLS 趋势/动力学拟合、可见区间积分与过曝 QC，无法可靠读取时按拒答/partial 保留已完成部分。
4. **显微形态**：`morphology.py` 按显式前景色与容差在 ROI 内做 4/8 连通域，报告不透明前景的 `area_px`/`centroid_px`/`bbox_px`/像素宽高，按方向比例尺换算物理尺寸；触 ROI/图像边界者列 `partial_objects`、低于 `min_area_px` 者列 `excluded_small_objects`，不计入完整对象；缺纵向标定且未显式声明 `isotropic=true` 时不报 `height_physical`/`area_physical`；x/y 各向异性时 `equivalent_diameter_physical=null`。明确不把连通域等同于细胞/颗粒。
5. **原表解析与复算**：`headers.py` 恢复显式 `headers`/`id` 关联与隐式 `thead`/`th`/`scope`/`rowspan`/`colspan` 表头网格；`cell_values.py` 保留字面值并区分实测/严格上界/严格下界/LOD/缺失（科学记数法、上下标、分组小数）；`build_result.py` 从标定产物与表头/单元格产物组装 `result.json`（可选原表 HTML `source_html` 逐格复核、`threshold_questions` 严格界值判断、源图 SHA-256 绑定），单图/多图与原表可联合组装，原子替换。
6. **契约与完成闸门**：`validate_result.py` 机械复核 `case_id`、`status`、coverage 缺/重、claims 证据/定位、逐问清单（`--check-questions`）与独立 `question_cells` 映射（`--check-cells`，检出同值错行/错列/错误 location 引用）；失败逐条点名并以 exit=1 退出。
7. **证据绑定与边界**：每条结论带 `kind / evidence / source_id / location`；未报告、不可读、材料冲突分别声明，不写成事实；误差线 `minus/plus` 不折算未报告 p 值，`*`/`ns` 不换算 p 值；表格 `<`/`>` 只报严格上下界并保持未决。

适用条件与限制：输入 `case.json` + 材料图片/原表，输出 `result.json`（+ 可选 CSV/JSON）。脚本做确定性换算与判别，不做端到端 OCR 读图；轴标签、图例文字等须由 Agent 从原图读到再写入请求。双 x 轴目前只保证标定层（`autoscale`/`calibrate`）；`build_result.py` 仍按 `id` 与 `y_axis` 索引并读取单 x 轴标定，双 x 产物需先指定用于组装的单侧或补充映射。`threshold_questions` 的标签核对沿用表头链末级标签等于 `metric (unit)` 的约定，行表头位于末级时需人工核对指针对齐，脚本不猜列。抗锯齿、线宽、压缩噪声、裁切、遮挡、缺图例、表格乱码等系统误差列入 `uncertainties`，不声称执行过未实际执行的渲染/OCR/计算/校验。

## 好效果

与基础 Agent 的直接对照（本地合成夹具与机械复核，机器可复算）：

- 基础 Agent 容易把「对数轴当作线性轴」、把未报告误差语义的误差线当成 SD、跨子图错配图例/系列、把严格界值 `>5` 当作精确值、把同值单元格读成另一行，或把透明背景/触边连通域当作完整目标——本 Skill 分别用 `autoscale.py` 判型拒猜、`legend_match.py` 最近邻匹配、`calibrate.py`/`errorbars.py` 强制标定与三端换算、`headers.py`/`cell_values.py`/`build_result.py` 原表复核与严格界值、`validate_result.py --check-cells` 独立 `question_cells` 核对、`morphology.py` 触边/透明/阈值分流与方向标定来约束。
- 轴型固定夹具 12/12、标签/轴端注记 22/22（旧版 v3 仅 4/22）、图例夹具 12/12 均通过，含 `1,000` 逗号歧义、对数轴加法偏移等负例 exit=2 拒答（`run/autoscale-fixture.py`、`run/label-robustness-fixture.py`、`run/legend-fixture.py`，机器可复算）。
- 第 26 轮三项原表/校验机制独立复核 308/308 通过（`evidence/verify-r26-20261220T191420Z/summary.json`）：`source_html` 原表复核、`threshold_questions` 严格界值、`validate_result --check-cells` 同值异行六种排列仅正确对应通过。
- 第 27 轮新增固定夹具（本地提交工作区机器可复算，复核回执与逐文件哈希保存在工作区证据目录）：`morphology.py` 覆盖 4/8 连通、非零 ROI、透明同色、触边、最小面积、各向异性/缺纵向/isotropic 与非法请求拒答；双 x 轴覆盖 bottom/top 独立线性/对数、双 x+双 y 组合、逐点 `x_axis` 缺失/未知/无效侧拒答与旧单轴/旧双 y 输出逐字节不变；同一多级表头原表联合夹具同时开启 `source_html` + `threshold_questions` + `--check-cells`，验证实测/严格上下界判断、`>5` 对阈值 6 保持 unresolved、同值错行被拒。
- 负例验证：污染 `result.json` 或原表/表头产物时，`validate_result.py` 以 exit=1 点名缺陷，`build_result.py` 以 exit=2 拒绝并保持旧 `result.json` 字节不变。
- 合成夹具只证明可复现性与零编造，不冒充真实期刊泛化；真实案例正确性由平台固定案例对照判定。公开仓库内容经本地提交与匿名 HTTPS 取回逐文件哈希核验（结果见本轮 `fixed_case_replay.json`）。

无可观察的本地官方分；本说明只描述机械复核与合成夹具的实测行为，不声称未经平台验证的真实增益。
