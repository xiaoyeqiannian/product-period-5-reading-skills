# 最小调用示例（示意，非正式案例结果）

以下为接口示意，输入与数值均为编造，用于说明接口与完整流程，**不冒充正式案例结果**。

## 输入：`/input/case.json`

```json
{
  "case_id": "EXAMPLE-C01",
  "task_instruction": "读取 Figure 1(b) 中 series A 在时间点 P01 处的 y 值及其误差线。",
  "output_contract": {
    "case_id": "string",
    "status": "string",
    "result": {},
    "claims": [],
    "uncertainties": []
  },
  "organizer_supplied_scope": {
    "required_actual_image_files": ["artifacts/EXAMPLE-fig1.png"],
    "required_literal_source_table_ids": []
  }
}
```

## 步骤 1：建立输入清单并核对锚点

在 `/app/work/calibration-request.json` 写入人工核对的锚点与待读点：

```json
{
  "case_id": "EXAMPLE-C01",
  "axes": {
    "x": {"scale": "linear", "unit": "s", "anchors": [[100, 0], [300, 20]], "pixel_uncertainty": 0.5},
    "y": {"scale": "linear", "unit": "mV", "anchors": [[400, 0], [200, 1000]], "pixel_uncertainty": 0.5}
  },
  "points": [{"id": "series-A/P01", "x_pixel": 200, "y_pixel": 250}]
}
```

## 步骤 2：桩读数

```bash
python3 /skills/weekly-skill/scripts/calibrate.py /app/work/calibration-request.json --output-dir /app/output
```

产出 `calibration.json` 与 `digitized.csv`，example 中 series-A/P01 的 `x∈[0,20] s`、`y∈[0,1000] mV`，`kind=approximate_reading` 并带 1σ 不确定度。

## 步骤 3：误差线数字化

```bash
python3 /skills/weekly-skill/scripts/errorbars.py /app/work/errorbars-request.json --output-dir /app/output
```

## 步骤 4：机械复核并保存

```bash
python3 /skills/weekly-skill/scripts/validate_result.py /app/output/result.json --case /input/case.json
```

核查通过（exit 0）后，`result.json` 中 `case_id` 原样保留、五个顶层字段齐全、`status∈{answered,partial,insufficient_evidence,input_error}`，coverage 覆盖必做对象、claims 指向实际定位。