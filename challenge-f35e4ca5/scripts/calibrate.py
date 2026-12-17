#!/usr/bin/env python3
import argparse
import csv
import json
import math
from pathlib import Path


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def fit_axis(axis, name):
    scale = axis.get("scale", "linear")
    if scale not in ("linear", "log10"):
        raise ValueError(f"{name}.scale must be linear or log10")
    anchors = axis.get("anchors", [])
    if len(anchors) < 2:
        raise ValueError(f"{name}.anchors requires at least two [pixel, value] pairs")
    pixels = []
    transformed = []
    original = []
    for index, anchor in enumerate(anchors):
        if not isinstance(anchor, list) or len(anchor) != 2:
            raise ValueError(f"{name}.anchors[{index}] must be [pixel, value]")
        pixel = finite_number(anchor[0], f"{name}.anchors[{index}][0]")
        value = finite_number(anchor[1], f"{name}.anchors[{index}][1]")
        if scale == "log10" and value <= 0:
            raise ValueError(f"{name} log10 anchor values must be positive")
        pixels.append(pixel)
        original.append(value)
        transformed.append(math.log10(value) if scale == "log10" else value)
    mean_x = sum(pixels) / len(pixels)
    mean_y = sum(transformed) / len(transformed)
    denominator = sum((value - mean_x) ** 2 for value in pixels)
    if denominator == 0:
        raise ValueError(f"{name} anchor pixels must not all be identical")
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(pixels, transformed)) / denominator
    intercept = mean_y - slope * mean_x
    if slope == 0:
        raise ValueError(f"{name} calibration has zero scale")
    residuals = [actual - (slope * pixel + intercept) for pixel, actual in zip(pixels, transformed)]
    rmse = math.sqrt(sum(value * value for value in residuals) / len(residuals))
    default_uncertainty = finite_number(axis.get("pixel_uncertainty", 0.5), f"{name}.pixel_uncertainty")
    if default_uncertainty < 0:
        raise ValueError(f"{name}.pixel_uncertainty must be non-negative")
    unit = str(axis.get("unit", "not_reported"))
    return {
        "scale": scale,
        "unit": unit,
        "slope": slope,
        "intercept": intercept,
        "rmse": rmse,
        "default_uncertainty": default_uncertainty,
        "anchor_count": len(anchors),
    }


def convert(pixel, pixel_uncertainty, axis):
    transformed = axis["slope"] * pixel + axis["intercept"]
    transformed_uncertainty = math.hypot(axis["slope"] * pixel_uncertainty, axis["rmse"])
    if axis["scale"] == "log10":
        value = 10 ** transformed
        uncertainty = abs(value * math.log(10) * transformed_uncertainty)
    else:
        value = transformed
        uncertainty = abs(transformed_uncertainty)
    return value, uncertainty


def main():
    parser = argparse.ArgumentParser(description="Convert chart pixel coordinates to linear or log10 data coordinates")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    axes = request.get("axes")
    if not isinstance(axes, dict) or "x" not in axes or "y" not in axes:
        raise ValueError("axes.x and axes.y are required")
    x_axis = fit_axis(axes["x"], "axes.x")
    y_axis = fit_axis(axes["y"], "axes.y")
    points = request.get("points")
    if not isinstance(points, list) or not points:
        raise ValueError("points must be a non-empty array")
    results = []
    for index, point in enumerate(points):
        point_id = str(point.get("id", f"P{index + 1}"))
        x_pixel = finite_number(point.get("x_pixel"), f"points[{index}].x_pixel")
        y_pixel = finite_number(point.get("y_pixel"), f"points[{index}].y_pixel")
        x_pixel_uncertainty = finite_number(point.get("x_pixel_uncertainty", x_axis["default_uncertainty"]), f"points[{index}].x_pixel_uncertainty")
        y_pixel_uncertainty = finite_number(point.get("y_pixel_uncertainty", y_axis["default_uncertainty"]), f"points[{index}].y_pixel_uncertainty")
        if x_pixel_uncertainty < 0 or y_pixel_uncertainty < 0:
            raise ValueError("point pixel uncertainties must be non-negative")
        x, x_uncertainty = convert(x_pixel, x_pixel_uncertainty, x_axis)
        y, y_uncertainty = convert(y_pixel, y_pixel_uncertainty, y_axis)
        results.append({
            "id": point_id,
            "x": x,
            "x_uncertainty_1sigma": x_uncertainty,
            "x_unit": x_axis["unit"],
            "y": y,
            "y_uncertainty_1sigma": y_uncertainty,
            "y_unit": y_axis["unit"],
            "source_pixel": [x_pixel, y_pixel],
            "pixel_uncertainty": [x_pixel_uncertainty, y_pixel_uncertainty],
            "kind": "approximate_reading",
        })
    args.output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "status": "answered",
        "reading_method": "least_squares_pixel_calibration_with_1sigma_error_propagation",
        "axes": {
            name: {
                "scale": axis["scale"],
                "unit": axis["unit"],
                "anchor_count": axis["anchor_count"],
                "transformed_slope": axis["slope"],
                "transformed_intercept": axis["intercept"],
                "anchor_residual_rmse": axis["rmse"],
                "residual_unit": axis["unit"] if axis["scale"] == "linear" else "log10(value)",
            }
            for name, axis in (("x", x_axis), ("y", y_axis))
        },
        "points": results,
        "uncertainties": [
            "Values are approximate readings; uncertainty combines pixel localization and anchor residuals at 1 sigma.",
            "Systematic errors from axis-label OCR, tick selection, distortion, and curve-to-series assignment are not included.",
        ],
    }
    (args.output_dir / "calibration.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = ["id", "x", "x_uncertainty_1sigma", "x_unit", "y", "y_uncertainty_1sigma", "y_unit", "source_pixel", "pixel_uncertainty", "kind"]
    with (args.output_dir / "digitized.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)
    print(json.dumps({"points": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
