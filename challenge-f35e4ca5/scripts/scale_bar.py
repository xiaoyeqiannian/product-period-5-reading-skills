#!/usr/bin/env python3
"""Directional scale-bar calibration for micrographs/photos (stdlib only).

Reads a JSON request with observed scale bars and pixel measurements, converts
each measurement to physical length using only the calibrated direction(s), and
propagates 1-sigma uncertainty. Refuses measurements that need an uncalibrated
direction (e.g. an oblique or vertical vector when only a horizontal bar was
supplied) instead of applying the horizontal scale to the vertical component.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

PIXEL_UNITS = {"", "not_reported", "unknown", "px", "pixel", "pixels"}


class BarError(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise BarError(f"{label} must be a finite number")
    return float(value)


def parse_point(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise BarError(f"{label} must be [x_pixel, y_pixel]")
    return [finite_number(value[0], f"{label}[0]"),
            finite_number(value[1], f"{label}[1]")]


def normalize_direction(raw, label):
    if not isinstance(raw, str) or not raw.strip():
        raise BarError(f"{label} direction is required")
    value = raw.strip().lower()
    if value in ("x", "horizontal", "h"):
        return "x"
    if value in ("y", "vertical", "v"):
        return "y"
    raise BarError(f"{label} direction must be horizontal/x or vertical/y, got {raw!r}")


def validate_unit(raw, label):
    if not isinstance(raw, str) or not raw.strip():
        raise BarError(f"{label} unit is required")
    unit = raw.strip()
    if unit.lower() in PIXEL_UNITS:
        raise BarError(f"{label} unit must be a physical unit, got {raw!r}")
    return unit


def parse_bar(bar, index):
    label = f"scale_bars[{index}]"
    if not isinstance(bar, dict):
        raise BarError(f"{label} must be an object")
    bar_id = str(bar.get("id", f"bar-{index + 1}"))
    direction = normalize_direction(bar.get("direction"), f"{label} ({bar_id})")
    unit = validate_unit(bar.get("unit"), f"{label} ({bar_id})")
    if bar.get("physical_length") is None:
        raise BarError(f"{label} ({bar_id}) missing physical_length")
    physical_length = finite_number(bar.get("physical_length"), f"{label}.physical_length")
    if physical_length <= 0:
        raise BarError(f"{label} ({bar_id}) physical_length must be positive")
    pixel_uncertainty = finite_number(bar.get("pixel_uncertainty", 0.0),
                                      f"{label}.pixel_uncertainty")
    physical_uncertainty = finite_number(bar.get("physical_uncertainty", 0.0),
                                         f"{label}.physical_uncertainty")
    if pixel_uncertainty < 0 or physical_uncertainty < 0:
        raise BarError(f"{label} ({bar_id}) uncertainties must be non-negative")

    endpoints = None
    if bar.get("pixel_length") is not None:
        pixel_length = finite_number(bar.get("pixel_length"), f"{label}.pixel_length")
    elif "p1" in bar or "p2" in bar:
        if "p1" not in bar or "p2" not in bar:
            raise BarError(f"{label} ({bar_id}) scale-bar endpoints incomplete: both p1 and p2 required")
        p1 = parse_point(bar.get("p1"), f"{label}.p1")
        p2 = parse_point(bar.get("p2"), f"{label}.p2")
        endpoints = {"p1": p1, "p2": p2}
        pixel_length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    else:
        raise BarError(f"{label} ({bar_id}) missing pixel_length (or pixel endpoints p1/p2)")
    if pixel_length <= 0:
        raise BarError(f"{label} ({bar_id}) pixel_length must be positive")

    scale_per_pixel = physical_length / pixel_length
    relative = math.hypot(physical_uncertainty / physical_length,
                          pixel_uncertainty / pixel_length)
    summary = {
        "id": bar_id,
        "direction": direction,
        "pixel_length": pixel_length,
        "physical_length": physical_length,
        "unit": unit,
        "pixel_uncertainty": pixel_uncertainty,
        "physical_uncertainty": physical_uncertainty,
        "scale_per_pixel": scale_per_pixel,
        "scale_uncertainty_1sigma": abs(scale_per_pixel) * relative,
        "source_location": str(bar.get("source_location", "not_reported")),
    }
    if endpoints is not None:
        summary["endpoints"] = endpoints
    return summary


def combine_direction(direction, bars):
    units = {bar["unit"] for bar in bars}
    if len(units) != 1:
        raise BarError(f"conflicting units for {direction} scale bars: {sorted(units)}")
    if len(bars) == 1:
        combined = dict(bars[0])
    else:
        ratios = [bar["scale_per_pixel"] for bar in bars]
        sigmas = [bar["scale_uncertainty_1sigma"] for bar in bars]
        if all(sigma > 0 for sigma in sigmas):
            weights = [1.0 / (sigma * sigma) for sigma in sigmas]
            total_weight = sum(weights)
            mean = sum(r * w for r, w in zip(ratios, weights)) / total_weight
            mean_sigma = math.sqrt(1.0 / total_weight)
        else:
            mean = sum(ratios) / len(ratios)
            mean_sigma = max(sigmas) if any(sigmas) else 0.0
        for ratio, sigma in zip(ratios, sigmas):
            if sigma > 0 or mean_sigma > 0:
                tolerance = 3.0 * math.hypot(sigma, mean_sigma)
            else:
                tolerance = 1e-9 * max(1.0, abs(mean))
            if abs(ratio - mean) > tolerance:
                raise BarError(
                    f"conflicting scale bars for direction {direction}: ratios "
                    f"{ratios} differ beyond uncertainty")
        combined = {
            "id": "+".join(bar["id"] for bar in bars),
            "direction": direction,
            "pixel_length": sum(bar["pixel_length"] for bar in bars),
            "physical_length": sum(bar["physical_length"] for bar in bars),
            "unit": bars[0]["unit"],
            "pixel_uncertainty": max(bar["pixel_uncertainty"] for bar in bars),
            "physical_uncertainty": max(bar["physical_uncertainty"] for bar in bars),
            "scale_per_pixel": mean,
            "scale_uncertainty_1sigma": mean_sigma,
            "source_location": bars[0]["source_location"],
            "bars": bars,
        }
    combined["unit_direction_scope"] = direction
    return combined


CSV_FIELDS = ["id", "length", "length_uncertainty_1sigma", "unit", "dx_pixel",
              "dy_pixel", "directions_used", "kind", "source_location"]


def write_outputs(output_dir, payload):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "scale_bar.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output_dir / "scale_bar.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for item in payload.get("measurements", []):
            row = {key: item.get(key) for key in CSV_FIELDS}
            row["directions_used"] = "+".join(item.get("directions_used", []))
            writer.writerow(row)


def refusal_payload(case_id, figure_id, reason, calibrations, refused):
    return {
        "case_id": case_id,
        "figure_id": figure_id,
        "status": "insufficient_evidence",
        "reading_method": "scale_bar_directional_calibration_with_1sigma_uncertainty",
        "calibrations": calibrations,
        "measurements": [],
        "refused_measurements": refused,
        "reason": reason,
        "uncertainties": [
            "Physical lengths are approximate pixel readings; 1 sigma uncertainty combines endpoint pixel localization and scale-bar length uncertainties.",
            "A directional scale bar calibrates only its own axis; vertical or oblique components without an independent vertical calibration are refused rather than scaled with the horizontal factor.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description="Convert pixel measurements to physical lengths using directional scale bars")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    case_id = request.get("case_id", "not_reported")
    figure_id = request.get("figure_id", "not_reported")
    bars_request = request.get("scale_bars")
    measurements_request = request.get("measurements")

    errors = []
    calibrations = {}
    if not isinstance(bars_request, list) or not bars_request:
        errors.append("scale_bars must be a non-empty array")
    else:
        bars = []
        for index, bar in enumerate(bars_request):
            try:
                bars.append(parse_bar(bar, index))
            except BarError as exc:
                errors.append(str(exc))
        if not errors:
            groups = {}
            for bar in bars:
                groups.setdefault(bar["direction"], []).append(bar)
            for direction in sorted(groups):
                try:
                    calibrations[direction] = combine_direction(direction, groups[direction])
                except BarError as exc:
                    errors.append(str(exc))

    if not isinstance(measurements_request, list) or not measurements_request:
        errors.append("measurements must be a non-empty array")

    if errors:
        reason = "; ".join(errors)
        refused = []
        if isinstance(measurements_request, list):
            for index, item in enumerate(measurements_request):
                item_id = (str(item.get("id", f"M{index + 1}"))
                           if isinstance(item, dict) else f"M{index + 1}")
                refused.append({
                    "id": item_id,
                    "reason": "invalid scale bar request: " + reason,
                })
        payload = refusal_payload(case_id, figure_id, reason,
                                  calibrations if isinstance(bars_request, list) else {},
                                  refused)
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "insufficient_evidence",
                          "measurements": 0, "refused": len(refused),
                          "reason": reason}, ensure_ascii=False))
        sys.exit(2)

    measurements = []
    refused = []
    for index, item in enumerate(measurements_request):
        measurement_id = (str(item.get("id", f"M{index + 1}"))
                          if isinstance(item, dict) else f"M{index + 1}")
        try:
            if not isinstance(item, dict):
                raise BarError("measurement must be an object")
            p1 = parse_point(item.get("p1"), f"measurements[{index}].p1")
            p2 = parse_point(item.get("p2"), f"measurements[{index}].p2")
            pixel_uncertainty = finite_number(item.get("pixel_uncertainty", 0.0),
                                              f"measurements[{index}].pixel_uncertainty")
            if pixel_uncertainty < 0:
                raise BarError("measurement pixel_uncertainty must be non-negative")
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            tolerance = 1e-12 * max(1.0, abs(dx), abs(dy))
            use_x = abs(dx) > tolerance
            use_y = abs(dy) > tolerance
            if not use_x and not use_y:
                raise BarError("measurement has zero pixel length")
            if use_x and "x" not in calibrations:
                raise BarError(
                    f"measurement requires horizontal calibration (dx={dx:g}px) "
                    "but no horizontal/x scale bar was supplied")
            if use_y and "y" not in calibrations:
                raise BarError(
                    f"measurement requires vertical calibration (dy={dy:g}px) "
                    "but no vertical/y scale bar was supplied; refusing to apply the "
                    "horizontal scale to a vertical or oblique component")
            used = []
            if use_x:
                used.append("x")
            if use_y:
                used.append("y")
            units = {calibrations[key]["unit"] for key in used}
            if len(units) != 1:
                raise BarError(
                    f"incompatible units between calibrated directions used: {sorted(units)}")
            unit = next(iter(units))
            scale_x = calibrations["x"]["scale_per_pixel"] if use_x else 0.0
            scale_y = calibrations["y"]["scale_per_pixel"] if use_y else 0.0
            sigma_scale_x = (calibrations["x"]["scale_uncertainty_1sigma"]
                             if use_x else 0.0)
            sigma_scale_y = (calibrations["y"]["scale_uncertainty_1sigma"]
                             if use_y else 0.0)
            physical_dx = dx * scale_x
            physical_dy = dy * scale_y
            length = math.hypot(physical_dx, physical_dy)
            if length <= 0 or not math.isfinite(length):
                raise BarError("derived physical length is not positive/finite")
            endpoint_sigma = math.sqrt(2.0) * pixel_uncertainty
            sigma_dx = endpoint_sigma if use_x else 0.0
            sigma_dy = endpoint_sigma if use_y else 0.0
            pixel_term_x = (dx * scale_x * scale_x / length) * sigma_dx
            pixel_term_y = (dy * scale_y * scale_y / length) * sigma_dy
            scale_term_x = (dx * dx * scale_x / length) * sigma_scale_x
            scale_term_y = (dy * dy * scale_y / length) * sigma_scale_y
            length_uncertainty = math.hypot(
                math.hypot(pixel_term_x, pixel_term_y),
                math.hypot(scale_term_x, scale_term_y))
            measurements.append({
                "id": measurement_id,
                "p1": p1,
                "p2": p2,
                "dx_pixel": dx,
                "dy_pixel": dy,
                "length": length,
                "length_uncertainty_1sigma": length_uncertainty,
                "unit": unit,
                "directions_used": used,
                "scale_per_pixel_used": {
                    key: calibrations[key]["scale_per_pixel"] for key in used},
                "scale_uncertainty_1sigma_used": {
                    key: calibrations[key]["scale_uncertainty_1sigma"] for key in used},
                "calibration_sources": [
                    {"direction": key, "bar_ids": (
                        [bar["id"] for bar in calibrations[key].get("bars", [])]
                        or [calibrations[key]["id"]]),
                     "source_location": calibrations[key]["source_location"]}
                    for key in used],
                "kind": "approximate_reading",
                "source_location": str(item.get("source_location", "not_reported")),
            })
        except BarError as exc:
            refused.append({
                "id": measurement_id,
                "reason": str(exc),
                "source_location": (str(item.get("source_location", "not_reported"))
                                    if isinstance(item, dict) else "not_reported"),
            })

    status = "answered" if not refused else "insufficient_evidence"
    payload = {
        "case_id": case_id,
        "figure_id": figure_id,
        "status": status,
        "reading_method": "scale_bar_directional_calibration_with_1sigma_uncertainty",
        "calibrations": calibrations,
        "measurements": measurements,
        "refused_measurements": refused,
        "reason": None if not refused else refused[0]["reason"],
        "uncertainties": [
            "Physical lengths are approximate pixel readings; 1 sigma uncertainty combines endpoint pixel localization (independent per coordinate per endpoint) and scale-bar length uncertainties.",
            "A directional scale bar calibrates only its own axis; vertical or oblique components without an independent vertical calibration are refused rather than scaled with the horizontal factor.",
            "Scale bar identity, direction, and unit must be read from the figure; magnification metadata, image rotation and resampling are not modelled.",
            "Duplicate scale bars for one direction are combined only when their ratios agree within uncertainty; conflicting bars or incompatible x/y units are refused.",
        ],
    }
    write_outputs(args.output_dir, payload)
    print(json.dumps({"status": status, "measurements": len(measurements),
                      "refused": len(refused)}, ensure_ascii=False))
    sys.exit(2 if refused else 0)


if __name__ == "__main__":
    main()
