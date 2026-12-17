# scientific-figure-table-interpretation

把科研论文中的原图、子图和字面表格读成结构化、可复核、带单位与精度的结果。

## 输入 / 输出

- 输入：`/input/case.json`（含 `case_id`、`task_instruction`、`output_contract`、`organizer_supplied_scope`）、`/input/task.md`，以及 supplied scope 指定的原图文件与原表（PDF/图片/文本）。
- 输出：`/app/output/result.json`（必选）；需要数字化时另有 `calibration.json`、`digitized.csv`、`errorbars.json`、`errorbars.csv`；中间文件在 `/app/work`。

## 目录结构

```
SKILL.md                     # 入口与完整流程
SUBMISSION.md                # 好任务/好作品/好效果
README.md                    # 本文件
scripts/calibrate.py         # 像素→数据坐标标定（线性/log10/反向轴，1σ 误差传播）
scripts/errorbars.py         # 误差线三端数字化（对数轴不强行对称）
scripts/validate_result.py   # result.json 契约与覆盖机械复核
references/output-schema.md  # result.json 字段定义与取值
references/usage-example.md  # 最小调用示例（示意输出，非正式案例）
```

## 依赖与运行

只用 Python 3 标准库（`argparse`/`csv`/`json`/`math`/`pathlib`），无第三方依赖。

```bash
python3 /skills/weekly-skill/scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
python3 /skills/weekly-skill/scripts/errorbars.py /app/work/errorbars-request.json --output-dir /app/output
python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
```

`validate_result.py` 退出码：`0` 通过，`1` 有缺陷（逐条输出），`2` 用法错误。可选数字化脚本失败不得抹掉已完成的图表/表格结果。

## 字段与误差口径

- `status ∈ {answered, partial, insufficient_evidence, input_error}`。
- 数值为像素读数的标 `kind=approximate_reading`，带单位与 1σ 不确定度；不确定度只组合像素定位与锚点残差，不含轴标签 OCR 错读、畸变、系列错配等系统误差。
- 误差线 `minus/plus` 是换算后中心与下/上端的几何差，不是新计算的 SD/SEM；误差线重叠/不重叠、`*`/`ns` 均不折算成未报告的 p 值。
- 未报告/不可辨/冲突分别写 `not_reported` / `unreadable` / `conflict`，不写成事实。

## 限制与失败处理

- 需人工核对刻度锚点后由脚本换算，脚本不做自动刻度/曲线/图例识别。
- 图被裁剪、图例缺失、单位不明、过曝、曲线重叠、表格乱码或工具失败时，保留已完成的结构化部分，指出具体对象、失败原因与人工接管位置，不声称执行过未实际执行的渲染/OCR/计算/校验。