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
- **图例与系列**：逐字保留系列名、颜色/线型/标记及其对应关系。无法可靠区分重叠系列时降低状态或标不确定，不能猜测。
- **数据与趋势**：按任务提取数据点、柱高、峰位/峰强、误差线、显著性标记、比例尺、形态和可见趋势。区分直接读数、由刻度插值的近似值和解释性推断。像素读数标 `approximate`，给出读取方法、锚点及可估计的读数误差；不能伪造超过图像分辨率的精度。
- **照片与示意图**：描述可见结构、标注、部件和图注指代；没有定量坐标、曲线或尺度时明确相应字段不适用。不得从普通照片臆造尺寸、组成或性能。
- **多子图**：每个数值和结论绑定具体子图编号，不跨子图错配图例、条件或单位。

### 3. 像素到数据坐标标定

曲线图或散点图需要数值提取时，先人工核对至少两个不共线方向的真实刻度锚点；对数轴必须使用实际标注的正值，不能把显示值先取对数再填入。将锚点 `[pixel, value]`、轴类型、单位、像素定位不确定度和待读点写入 `/app/work/calibration-request.json`：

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

### 4. 误差线与显著性证据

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

### 5. 逐表保真提取

逐字保留原表数字、正负号、上下标、单位、缩写、表头层级、行列分组、实验条件和表注。不得交换列、按物理直觉改单位、统一看似“异常”的写法或补算未要求的统计量。

每个提取值必须能回到 `source_id + table_id + row/column`；合并单元格或跨行表头要展开其适用范围，同时保留原文。若原表内部、图表之间或正文之间冲突，分别保留原值并登记冲突。缺失、空单元格、不可辨认和 `not_reported` 必须区分。

### 6. 证据与结论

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

`status` 按实际完成情况填写：全部 supplied-scope 对象均已解析且仅存在材料本身的不可读项时可为 `answered`；有必做对象未处理用 `partial`；材料存在但不足以回答核心问题用 `insufficient_evidence`；输入缺失、损坏或无法读取用 `input_error`。不得因原论文还有其他未给图片而把已完成 supplied scope 的结果降为 `partial`。

## 完成闸门、失败处理与最小示例

结束运行前必须用实际可用工具重新读取并解析 `/app/output/result.json`，确认 `case_id` 与输入完全一致、五个顶层字段均存在、`status` 属于允许枚举，且 supplied-scope 清单中的每个对象在 `result.scope.coverage` 中恰好出现一次。若解析或校验失败，立即修复 JSON；可选数字化脚本失败不得抹掉已完成的图表和表格结果，也不得阻止保存符合契约的部分结果。最后只报告实际执行的检查，不把静态说明写成运行成功。

把上述完成闸门固化为机械复核脚本（仅依赖 Python 3 标准库），保存结果后执行一次并据退出码处置：

```bash
python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
```

退出码 `0` 通过；`1` 逐条列出缺陷（缺 `case_id`、status 非法、coverage 缺/重、claims 无 evidence/source_id/location 等），必须修复直到通过或如实记录未修复原因；`2` 是脚本用法/输入路径错误。脚本只做机械契约与覆盖复核，不替代对数值正确性与证据本身的核对。

图片缺失、图被裁剪、图例缺失、单位不明、过曝、曲线重叠、表格乱码或工具失败时，保留已完成的结构化部分，指出具体对象、失败原因和人工接管位置。不得声称执行过未实际执行的渲染、OCR、计算或校验。

**仅作接口示意，不是正式案例结果**：输入 `/input/case.json` 及 supplied-scope 所列图片和表格；调用本 Skill 后输出 `result.json`，其中 `case_id` 原样保留，`result.figures` 和 `result.tables` 覆盖清单对象，`claims` 指向实际定位，`uncertainties` 列出未报告误差。若清单图片不在包内，则该对象记为缺失并据整体影响使用 `partial` 或 `input_error`，不生成任何替代数值。
