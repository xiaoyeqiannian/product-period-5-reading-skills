#!/usr/bin/env python3
import argparse
import csv
import json
from pathlib import Path

from calibrate import convert, finite_number, fit_axis


def read_interval(interval, index, axis):
    if not isinstance(interval, dict):
        raise ValueError(f"intervals[{index}] must be an object")
    prefix = f"intervals[{index}]"
    interval_id = str(interval.get("id", f"I{index + 1}"))
    semantics = str(interval.get("error_semantics", "")).strip()
    semantics_source = str(interval.get("semantics_source", "")).strip()
    source_location = str(interval.get("source_location", "")).strip()
    if not semantics:
        raise ValueError(f"{prefix}.error_semantics is required; use not_reported when the source does not define it")
    if not semantics_source:
        raise ValueError(f"{prefix}.semantics_source is required")
    if not source_location:
        raise ValueError(f"{prefix}.source_location is required")
    pixels = {}
    uncertainties = {}
    readings = {}
    for name in ("center", "lower", "upper"):
        pixels[name] = finite_number(interval.get(f"{name}_pixel"), f"{prefix}.{name}_pixel")
        uncertainties[name] = finite_number(
            interval.get(f"{name}_pixel_uncertainty", axis["default_uncertainty"]),
            f"{prefix}.{name}_pixel_uncertainty",
        )
        if uncertainties[name] < 0:
            raise ValueError(f"{prefix}.{name}_pixel_uncertainty must be non-negative")
        value, uncertainty = convert(pixels[name], uncertainties[name], axis)
        readings[name] = value
        readings[f"{name}_uncertainty_1sigma"] = uncertainty
    if not readings["lower"] <= readings["center"] <= readings["upper"]:
        raise ValueError(f"{prefix} must satisfy lower <= center <= upper after axis conversion")
    return {
        "id": interval_id,
        "axis": str(axis["name"]),
        "center": readings["center"],
        "lower": readings["lower"],
        "upper": readings["upper"],
        "minus": readings["center"] - readings["lower"],
        "plus": readings["upper"] - readings["center"],
        "unit": axis["unit"],
        "center_uncertainty_1sigma": readings["center_uncertainty_1sigma"],
        "lower_uncertainty_1sigma": readings["lower_uncertainty_1sigma"],
        "upper_uncertainty_1sigma": readings["upper_uncertainty_1sigma"],
        "error_semantics": semantics,
        "semantics_source": semantics_source,
        "source_location": source_location,
        "source_pixels": pixels,
        "pixel_uncertainties": uncertainties,
        "kind": "approximate_reading",
    }


def main():
    parser = argparse.ArgumentParser(description="Digitize error-bar centers and bounds without symmetrizing log-axis intervals")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    axis_input = request.get("axis")
    if not isinstance(axis_input, dict):
        raise ValueError("axis must be an object")
    axis_name = str(axis_input.get("name", "")).strip()
    if axis_name not in ("x", "y"):
        raise ValueError("axis.name must be x or y")
    axis = fit_axis(axis_input, "axis")
    axis["name"] = axis_name
    intervals = request.get("intervals")
    if not isinstance(intervals, list) or not intervals:
        raise ValueError("intervals must be a non-empty array")
    results = [read_interval(interval, index, axis) for index, interval in enumerate(intervals)]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "status": "answered",
        "reading_method": "per_endpoint_axis_calibration_without_interval_symmetrization",
        "axis": {
            "name": axis["name"],
            "scale": axis["scale"],
            "unit": axis["unit"],
            "anchor_count": axis["anchor_count"],
            "anchor_residual_rmse": axis["rmse"],
            "residual_unit": axis["unit"] if axis["scale"] == "linear" else "log10(value)",
        },
        "intervals": results,
        "uncertainties": [
            "Centers and bounds are approximate readings; their 1-sigma uncertainties combine pixel localization and anchor residuals.",
            "Minus and plus are geometric differences between converted readings, not newly reported statistical uncertainties.",
            "Error semantics are copied from the supplied source location; overlap, non-overlap, and significance marks do not establish a p-value.",
            "Systematic errors from axis-label OCR, endpoint selection, distortion, and series assignment are not included.",
        ],
    }
    (args.output_dir / "errorbars.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = [
        "id", "axis", "center", "lower", "upper", "minus", "plus", "unit",
        "center_uncertainty_1sigma", "lower_uncertainty_1sigma", "upper_uncertainty_1sigma",
        "error_semantics", "semantics_source", "source_location", "source_pixels", "pixel_uncertainties", "kind",
    ]
    with (args.output_dir / "errorbars.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)
    print(json.dumps({"intervals": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
