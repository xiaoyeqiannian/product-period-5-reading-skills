#!/usr/bin/env python3
"""OLS trend and log10-y kinetic fits on calibrated numeric points.

Reads a JSON request:
  * `points`: at least 3 objects with finite numeric `x` and `y` (optional
    non-empty `id`), distinct x values, non-constant response;
  * `model`: "linear" (y = intercept + slope*x) or "log10_y"
    (log10(y) = intercept + slope*x; every y must be > 0);
  * `x_unit`, `y_unit`: non-empty unit strings (required);
  * optional `kinetic`: "half_life" (log10_y only, requires slope < 0,
    value = log10(2)/(-slope) in x_unit) or "doubling_time" (log10_y only,
    requires slope > 0, value = log10(2)/slope in x_unit).

Outputs the OLS slope/intercept, residual standard error
sqrt(SSE/(n-2)), SSE, R^2, strict monotonicity along increasing x, residuals
in canonical increasing-x order, and optional kinetic time.  Points may be
given in any order; every reported quantity is computed after sorting by x.

Refusals (exit 2, status insufficient_evidence, no fit numbers): fewer than
3 points, non-finite/non-numeric coordinates, duplicate x, duplicate point
id, constant response, non-positive y for log10_y, missing units, invalid
model/kinetic, kinetic on linear model, or kinetic sign mismatch.

The result only reports deterministic OLS summaries.  It never converts
residual standard error or reading uncertainties into significance tests,
p values or confidence intervals, and does not propagate x/y reading
uncertainties into the slope.
"""
import json
import math
import sys
from pathlib import Path


class TrendRefusal(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise TrendRefusal("invalid_coordinate: %s must be a finite number" % label)
    return float(value)


def unit_string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise TrendRefusal("missing_units: %s must be a non-empty string" % label)
    return value.strip()


def parse_points(raw):
    if not isinstance(raw, list) or len(raw) < 3:
        raise TrendRefusal("insufficient_points: at least 3 points are required")
    points = []
    ids = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise TrendRefusal("invalid_points: points[%d] must be an object" % index)
        if "x" not in item or "y" not in item:
            raise TrendRefusal("invalid_coordinate: points[%d] needs x and y" % index)
        x = finite_number(item["x"], "points[%d].x" % index)
        y = finite_number(item["y"], "points[%d].y" % index)
        if "id" in item:
            ident = item["id"]
            if not isinstance(ident, str) or not ident.strip():
                raise TrendRefusal("invalid_point_id: points[%d].id must be a non-empty string" % index)
            ident = ident.strip()
        else:
            ident = "p%d" % (index + 1)
        if ident in ids:
            raise TrendRefusal("duplicate_point_id: %s" % ident)
        ids.add(ident)
        points.append({"id": ident, "x": x, "y": y})
    ordered = sorted(points, key=lambda p: p["x"])
    for left, right in zip(ordered, ordered[1:]):
        scale = max(1.0, abs(left["x"]), abs(right["x"]))
        if abs(right["x"] - left["x"]) <= 1e-12 * scale:
            raise TrendRefusal("duplicate_x: ids %s and %s share x" % (left["id"], right["id"]))
    return points, ordered


def extract(q):
    model = q.get("model")
    if model not in ("linear", "log10_y"):
        raise TrendRefusal("invalid_model: model must be 'linear' or 'log10_y'")
    x_unit = unit_string(q.get("x_unit"), "x_unit")
    y_unit = unit_string(q.get("y_unit"), "y_unit")
    kinetic = q.get("kinetic")
    if kinetic is not None:
        if model != "log10_y":
            raise TrendRefusal("kinetic_requires_log10_y: kinetic fits need model 'log10_y'")
        if kinetic not in ("half_life", "doubling_time"):
            raise TrendRefusal("invalid_kinetic: kinetic must be 'half_life' or 'doubling_time'")
    points, ordered = parse_points(q.get("points"))
    if model == "log10_y":
        bad = [p["id"] for p in ordered if p["y"] <= 0]
        if bad:
            raise TrendRefusal("non_positive_y_for_log10: ids %s" % ",".join(bad[:5]))
    fit_values = [p["y"] if model == "linear" else math.log10(p["y"]) for p in ordered]
    if max(fit_values) == min(fit_values):
        raise TrendRefusal("constant_y: response is constant; slope and R^2 are undefined")
    n = len(ordered)
    xs = [p["x"] for p in ordered]
    x_mean = sum(xs) / n
    v_mean = sum(fit_values) / n
    sxx = sum((x - x_mean) ** 2 for x in xs)
    sxy = sum((x - x_mean) * (v - v_mean) for x, v in zip(xs, fit_values))
    slope = sxy / sxx
    intercept = v_mean - slope * x_mean
    residuals = [v - (intercept + slope * x) for x, v in zip(xs, fit_values)]
    sse = sum(r * r for r in residuals)
    df = n - 2
    residual_standard_error = math.sqrt(sse / df)
    sst = sum((v - v_mean) ** 2 for v in fit_values)
    r_squared = 1.0 - sse / sst
    if all(b > a for a, b in zip(fit_values, fit_values[1:])):
        monotonicity = "increasing"
    elif all(b < a for a, b in zip(fit_values, fit_values[1:])):
        monotonicity = "decreasing"
    else:
        monotonicity = "non_monotonic"
    kinetic_out = None
    if kinetic == "half_life":
        if slope >= 0:
            raise TrendRefusal("kinetic_sign_mismatch: half_life requires a negative log10-y slope")
        kinetic_out = {"type": "half_life", "value": math.log10(2) / (-slope),
                       "unit": x_unit}
    elif kinetic == "doubling_time":
        if slope <= 0:
            raise TrendRefusal("kinetic_sign_mismatch: doubling_time requires a positive log10-y slope")
        kinetic_out = {"type": "doubling_time", "value": math.log10(2) / slope,
                       "unit": x_unit}
    residual_rows = []
    for p, v, r in zip(ordered, fit_values, residuals):
        fitted_v = intercept + slope * p["x"]
        if model == "linear":
            residual_rows.append({
                "id": p["id"], "x": p["x"], "y": p["y"],
                "fitted_y": fitted_v, "residual": r,
            })
        else:
            residual_rows.append({
                "id": p["id"], "x": p["x"], "y": p["y"],
                "log10_y": v, "fitted_y": 10 ** fitted_v,
                "fitted_log10_y": fitted_v, "residual_log10": r,
            })
    fit_label = y_unit if model == "linear" else "log10(%s)" % y_unit
    out = {
        "status": "answered",
        "model": model,
        "fit_space": "y" if model == "linear" else "log10_y",
        "n": n,
        "x_unit": x_unit,
        "y_unit": y_unit,
        "slope": slope,
        "slope_units": "%s per %s" % (fit_label, x_unit),
        "intercept": intercept,
        "intercept_units": fit_label,
        "residual_standard_error": residual_standard_error,
        "residual_standard_error_units": fit_label,
        "r_squared": r_squared,
        "sse": sse,
        "monotonicity": monotonicity,
        "x_sorted_ids": [p["id"] for p in ordered],
        "residuals": residual_rows,
        "kinetic": kinetic_out,
        "uncertainties": [
            "本结果只给确定性的 OLS 点估计、残差标准误与 R^2，不把残差标准误、像素定位误差或读数误差写成统计显著性、p 值或置信区间。",
            "x 或 y 若含读数误差，当前斜率/截距未做测量误差校正或不确定性传播；需要误差区间时另行报告原始读数误差。",
        ],
    }
    if "fig_id" in q:
        out["fig_id"] = q["fig_id"]
    if "series_id" in q:
        out["series_id"] = q["series_id"]
    return out


if __name__ == "__main__":
    try:
        result = extract(json.loads(Path(sys.argv[1]).read_text()))
    except (TrendRefusal, KeyError, TypeError, ValueError, OSError) as exc:
        result = dict(status="insufficient_evidence", reason=str(exc))
    except Exception as exc:  # defensive: never emit a partial fit on unexpected input
        result = dict(status="insufficient_evidence",
                      reason="unexpected_input_error: %s: %s" % (type(exc).__name__, exc))
    try:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except ValueError as exc:
        result = dict(status="insufficient_evidence", reason="non_finite_result: %s" % exc)
        print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result.get("status") == "answered" else 2)
