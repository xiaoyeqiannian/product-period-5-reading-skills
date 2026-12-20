#!/usr/bin/env python3
import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path


class SegmentRefusal(Exception):
    """Raised when a broken/segmented axis cannot be calibrated safely."""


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


def parse_break_ranges(axis, name):
    """Read explicit break/gap evidence. Never infer a break from tick spacing."""
    ranges = []
    for key in ("breaks", "gaps"):
        value = axis.get(key)
        if value is None:
            continue
        if not isinstance(value, list):
            raise SegmentRefusal(f"{name}.{key} must be an array of pixel ranges")
        for index, item in enumerate(value):
            if isinstance(item, dict):
                pixel_range = item.get("pixel_range", item.get("range"))
                evidence = item.get("evidence")
            else:
                pixel_range = item
                evidence = None
            if not isinstance(pixel_range, (list, tuple)) or len(pixel_range) != 2:
                raise SegmentRefusal(f"{name}.{key}[{index}] must be [pixel_min, pixel_max]")
            try:
                a = finite_number(pixel_range[0], f"{name}.{key}[{index}][0]")
                b = finite_number(pixel_range[1], f"{name}.{key}[{index}][1]")
            except ValueError as exc:
                raise SegmentRefusal(str(exc))
            lo, hi = (a, b) if a <= b else (b, a)
            if lo == hi:
                raise SegmentRefusal(f"{name}.{key}[{index}] pixel_range has zero width")
            ranges.append({
                "pixel_range": [lo, hi],
                "source_key": key,
                "index": index,
                "evidence": evidence,
            })
    if axis.get("broken_axis") is True:
        ranges.append({
            "pixel_range": None,
            "source_key": "broken_axis",
            "index": None,
            "evidence": "broken_axis=true",
        })
    return ranges


def prepare_axis(axis, name):
    """Return a continuous or explicitly segmented axis calibration object."""
    breaks = parse_break_ranges(axis, name)
    if "segments" in axis and axis.get("segments") is not None:
        segments = axis.get("segments")
        if not isinstance(segments, list) or not segments:
            raise SegmentRefusal(f"{name}.segments must be a non-empty array")
        parsed = []
        for index, segment in enumerate(segments):
            label = f"{name}.segments[{index}]"
            if not isinstance(segment, dict):
                raise SegmentRefusal(f"{label} must be an object")
            pixel_range = segment.get("pixel_range")
            if not isinstance(pixel_range, (list, tuple)) or len(pixel_range) != 2:
                raise SegmentRefusal(f"{label}.pixel_range must be [pixel_min, pixel_max]")
            try:
                a = finite_number(pixel_range[0], f"{label}.pixel_range[0]")
                b = finite_number(pixel_range[1], f"{label}.pixel_range[1]")
            except ValueError as exc:
                raise SegmentRefusal(str(exc))
            lo, hi = (a, b) if a <= b else (b, a)
            if lo == hi:
                raise SegmentRefusal(f"{label}.pixel_range is empty (zero width)")
            anchors = segment.get("anchors")
            if not isinstance(anchors, list) or not anchors:
                raise SegmentRefusal(f"{label} has no anchors (empty segment)")
            if len(anchors) < 2:
                raise SegmentRefusal(f"{label} has only one anchor; at least two are required")
            for j, anchor in enumerate(anchors):
                if not isinstance(anchor, list) or len(anchor) != 2:
                    raise SegmentRefusal(f"{label}.anchors[{j}] must be [pixel, value]")
                try:
                    pixel = finite_number(anchor[0], f"{label}.anchors[{j}][0]")
                except ValueError as exc:
                    raise SegmentRefusal(str(exc))
                if pixel < lo or pixel > hi:
                    raise SegmentRefusal(
                        f"{label}.anchors[{j}] pixel {pixel} is outside pixel_range [{lo}, {hi}]")
            spec = dict(segment)
            spec["scale"] = segment.get("scale", axis.get("scale", "linear"))
            spec["unit"] = segment.get("unit", axis.get("unit", "not_reported"))
            if "pixel_uncertainty" not in spec and "pixel_uncertainty" in axis:
                spec["pixel_uncertainty"] = axis["pixel_uncertainty"]
            try:
                fit = fit_axis(spec, label)
            except ValueError as exc:
                raise SegmentRefusal(str(exc))
            parsed.append({
                "index": index,
                "pixel_range": [lo, hi],
                "fit": fit,
            })

        ordered = sorted(parsed, key=lambda seg: seg["pixel_range"][0])
        for left, right in zip(ordered, ordered[1:]):
            if right["pixel_range"][0] <= left["pixel_range"][1]:
                raise SegmentRefusal(
                    "overlapping segment pixel ranges: [%s, %s] and [%s, %s]"
                    % (left["pixel_range"][0], left["pixel_range"][1],
                       right["pixel_range"][0], right["pixel_range"][1]))

        for break_range in breaks:
            pixel_range = break_range["pixel_range"]
            if pixel_range is None:
                continue
            blo, bhi = pixel_range
            for segment in parsed:
                slo, shi = segment["pixel_range"]
                if max(blo, slo) < min(bhi, shi):
                    raise SegmentRefusal(
                        "break evidence range [%s, %s] overlaps calibrated segment [%s, %s]"
                        % (blo, bhi, slo, shi))

        units = {segment["fit"]["unit"] for segment in parsed}
        top_unit = next(iter(units)) if len(units) == 1 else "mixed"
        return {
            "segmented": True,
            "unit": top_unit,
            "segments": parsed,
            "breaks": breaks,
        }

    if breaks:
        raise SegmentRefusal(
            f"{name} declares break/gap evidence but supplies only pooled anchors; "
            "refusing a cross-gap fit -- supply explicit segments with pixel_range and anchors")
    return {
        "segmented": False,
        "fit": fit_axis(axis, name),
        "breaks": [],
    }


def axis_metadata(axis_obj):
    if axis_obj["segmented"]:
        return {
            "segmented": True,
            "unit": axis_obj["unit"],
            "segment_count": len(axis_obj["segments"]),
            "segments": [
                {
                    "index": segment["index"],
                    "pixel_range": segment["pixel_range"],
                    "scale": segment["fit"]["scale"],
                    "unit": segment["fit"]["unit"],
                    "anchor_count": segment["fit"]["anchor_count"],
                    "transformed_slope": segment["fit"]["slope"],
                    "transformed_intercept": segment["fit"]["intercept"],
                    "anchor_residual_rmse": segment["fit"]["rmse"],
                    "residual_unit": segment["fit"]["unit"]
                    if segment["fit"]["scale"] == "linear" else "log10(value)",
                }
                for segment in axis_obj["segments"]
            ],
            "break_evidence": axis_obj["breaks"],
        }
    fit = axis_obj["fit"]
    return {
        "scale": fit["scale"],
        "unit": fit["unit"],
        "anchor_count": fit["anchor_count"],
        "transformed_slope": fit["slope"],
        "transformed_intercept": fit["intercept"],
        "anchor_residual_rmse": fit["rmse"],
        "residual_unit": fit["unit"] if fit["scale"] == "linear" else "log10(value)",
    }


def convert_axis(pixel, pixel_uncertainty, axis_obj, name):
    if axis_obj["segmented"]:
        for segment in axis_obj["segments"]:
            lo, hi = segment["pixel_range"]
            if lo <= pixel <= hi:
                value, uncertainty = convert(pixel, pixel_uncertainty, segment["fit"])
                return value, uncertainty, segment["index"], segment["fit"]["unit"]
        raise SegmentRefusal(
            f"{name} pixel {pixel} falls inside an axis break or outside all calibrated "
            "segment pixel_range values; refusing to emit a reading")
    value, uncertainty = convert(pixel, pixel_uncertainty, axis_obj["fit"])
    return value, uncertainty, None, axis_obj["fit"]["unit"]


def pixel_bounds(axis, pixel, radius, index):
    if index is None:
        fit = axis["fit"]
    else:
        segment = next(s for s in axis["segments"] if s["index"] == index)
        low, high = segment["pixel_range"]
        if pixel-radius < low or pixel+radius > high:
            return None
        fit = segment["fit"]
    return sorted(convert(p, 0, fit)[0] for p in (pixel-radius, pixel+radius))


FIELDS = ["id", "x", "x_uncertainty_1sigma", "x_unit", "y", "y_uncertainty_1sigma",
          "y_unit", "source_pixel", "pixel_uncertainty", "kind", "x_pixel_bounds", "y_pixel_bounds"]


def dual_y_requested(spec):
    return isinstance(spec, dict) and (spec.get("dual") is True or "left" in spec or "right" in spec)


def dual_x_requested(spec):
    return isinstance(spec, dict) and ("bottom" in spec or "top" in spec)


def write_outputs(output_dir, payload, dual=False, dual_x=False):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "calibration.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = FIELDS + (["x_axis"] if dual_x else []) + (["y_axis"] if dual else [])
    with (output_dir / "digitized.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        if payload.get("status") == "answered" or (
                (dual or dual_x) and payload.get("status") == "partial"):
            writer.writerows(payload.get("points", []))


DUAL_NOTE = (
    "Dual y-axis points are bound per point to the explicit y_axis side (left or right); "
    "missing, unknown, or invalid sides are refused and never default to the left axis "
    "or a cross-axis pooled fit."
)
DUAL_X_NOTE = (
    "Dual x-axis points are bound per point to the explicit x_axis side (bottom or top); "
    "missing, unknown, or invalid sides are refused and never default to the bottom axis "
    "or a cross-axis pooled fit."
)
SEGMENT_NOTE = (
    "Segmented axes use only the anchors of the segment covering each point pixel; "
    "gaps are refused and never bridged by a pooled fit."
)


def main():
    parser = argparse.ArgumentParser(description="Convert chart pixel coordinates to linear or log10 data coordinates")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    source_digest = None
    if "source_image" in request:
        source_image = request["source_image"]
        if not isinstance(source_image, str) or not source_image.strip():
            print("refused: source_image must be a non-empty path string", file=sys.stderr)
            sys.exit(2)
        source_path = Path(source_image)
        if not source_path.is_absolute():
            source_path = args.request.parent / source_path
        try:
            if not source_path.is_file():
                raise OSError("not a regular file")
            source_digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
        except OSError as exc:
            print(f"refused: source_image unreadable: {exc}", file=sys.stderr)
            sys.exit(2)

    def emit(payload, dual=False, dual_x=False):
        if source_digest is not None:
            payload["source_image_sha256"] = source_digest
        write_outputs(args.output_dir, payload, dual, dual_x)

    axes = request.get("axes")
    if not isinstance(axes, dict) or "x" not in axes or "y" not in axes:
        raise ValueError("axes.x and axes.y are required")
    points = request.get("points")
    if not isinstance(points, list) or not points:
        raise ValueError("points must be a non-empty array")

    case_id = request.get("case_id", "not_reported")
    base_reading_method = "least_squares_pixel_calibration_with_1sigma_error_propagation"
    base_uncertainties = [
        "Values are approximate readings; uncertainty combines pixel localization and anchor residuals at 1 sigma.",
        "Systematic errors from axis-label OCR, tick selection, distortion, and curve-to-series assignment are not included.",
    ]
    dual_y = dual_y_requested(axes.get("y"))
    dual_x = dual_x_requested(axes.get("x"))
    axes_out = {}
    axes_meta = {}
    dual_sides = {}
    dual_errors = {}
    dual_x_sides = {}
    dual_x_errors = {}
    try:
        if not dual_x:
            x_axis = prepare_axis(axes["x"], "x")
            axes_out["x"] = x_axis
            axes_meta["x"] = axis_metadata(x_axis)
        if not dual_y:
            y_axis = prepare_axis(axes["y"], "y")
            axes_out["y"] = y_axis
            axes_meta["y"] = axis_metadata(y_axis)
    except SegmentRefusal as exc:
        payload = {
            "case_id": case_id,
            "status": "insufficient_evidence",
            "reading_method": base_reading_method,
            "axes": axes_meta,
            "points": [],
            "refused_points": [],
            "reason": str(exc),
            "uncertainties": base_uncertainties + [
                "Segmented axes require explicit non-overlapping segments and anchors; breaks are never inferred from tick spacing alone.",
            ],
        }
        emit(payload, dual=dual_y, dual_x=dual_x)
        print(json.dumps({"status": payload["status"], "reason": str(exc)}, ensure_ascii=False))
        sys.exit(2)

    if dual_x:
        dual_x_meta = {"dual": True}
        for side in ("bottom", "top"):
            raw = axes["x"].get(side)
            if not isinstance(raw, dict):
                reason = f"axes.x.{side} is missing or not an object"
                dual_x_errors[side] = reason
                dual_x_meta[side] = {"valid": False, "reason": reason}
                continue
            if raw.get("status") == "insufficient_evidence":
                reason = "axes.x.%s is insufficient_evidence: %s" % (
                    side, raw.get("note", "axis classification refused"))
                dual_x_errors[side] = reason
                dual_x_meta[side] = {"valid": False, "reason": reason}
                continue
            try:
                side_obj = prepare_axis(raw, f"axes.x.{side}")
            except (SegmentRefusal, ValueError) as exc:
                reason = str(exc)
                dual_x_errors[side] = reason
                dual_x_meta[side] = {"valid": False, "reason": reason}
            else:
                dual_x_sides[side] = side_obj
                meta = axis_metadata(side_obj)
                meta["valid"] = True
                dual_x_meta[side] = meta
        axes_meta["x"] = dual_x_meta

    if dual_y:
        dual_meta = {"dual": True}
        for side in ("left", "right"):
            raw = axes["y"].get(side)
            if not isinstance(raw, dict):
                reason = f"axes.y.{side} is missing or not an object"
                dual_errors[side] = reason
                dual_meta[side] = {"valid": False, "reason": reason}
                continue
            if raw.get("status") == "insufficient_evidence":
                reason = "axes.y.%s is insufficient_evidence: %s" % (
                    side, raw.get("note", "axis classification refused"))
                dual_errors[side] = reason
                dual_meta[side] = {"valid": False, "reason": reason}
                continue
            try:
                side_obj = prepare_axis(raw, f"axes.y.{side}")
            except (SegmentRefusal, ValueError) as exc:
                reason = str(exc)
                dual_errors[side] = reason
                dual_meta[side] = {"valid": False, "reason": reason}
            else:
                dual_sides[side] = side_obj
                meta = axis_metadata(side_obj)
                meta["valid"] = True
                dual_meta[side] = meta
        axes_meta["y"] = dual_meta

    any_segmented = False
    if dual_x:
        any_segmented = any(axis_obj["segmented"] for axis_obj in dual_x_sides.values())
    else:
        any_segmented = axes_out["x"]["segmented"]
    if dual_y:
        any_segmented = any_segmented or any(
            axis_obj["segmented"] for axis_obj in dual_sides.values())
    else:
        any_segmented = any_segmented or axes_out["y"]["segmented"]
    dual_mode = dual_x or dual_y
    results = []
    refused_points = []
    for index, point in enumerate(points):
        point_id = str(point.get("id", f"P{index + 1}"))
        x_pixel = finite_number(point.get("x_pixel"), f"points[{index}].x_pixel")
        y_pixel = finite_number(point.get("y_pixel"), f"points[{index}].y_pixel")
        x_side = None
        if dual_x:
            x_side = point.get("x_axis")
            if x_side not in ("bottom", "top"):
                refused_points.append({
                    "id": point_id,
                    "index": index,
                    "reason": "dual x-axis point requires x_axis explicitly set to 'bottom' or 'top'",
                    "status": "insufficient_evidence",
                })
                continue
            if x_side not in dual_x_sides:
                refused_points.append({
                    "id": point_id,
                    "index": index,
                    "reason": dual_x_errors.get(x_side, f"axes.x.{x_side} is invalid"),
                    "status": "insufficient_evidence",
                })
                continue
            x_axis_obj = dual_x_sides[x_side]
        else:
            x_axis_obj = axes_out["x"]
        if "x_pixel_uncertainty" in point:
            x_pixel_uncertainty = finite_number(
                point.get("x_pixel_uncertainty"), f"points[{index}].x_pixel_uncertainty")
        elif not x_axis_obj["segmented"]:
            x_pixel_uncertainty = x_axis_obj["fit"]["default_uncertainty"]
        else:
            x_pixel_uncertainty = x_axis_obj["segments"][0]["fit"]["default_uncertainty"]
        if dual_y:
            side = point.get("y_axis")
            if side not in ("left", "right"):
                refused_points.append({
                    "id": point_id,
                    "index": index,
                    "reason": "dual y-axis point requires y_axis explicitly set to 'left' or 'right'",
                    "status": "insufficient_evidence",
                })
                continue
            if side not in dual_sides:
                refused_points.append({
                    "id": point_id,
                    "index": index,
                    "reason": dual_errors.get(side, f"axes.y.{side} is invalid"),
                    "status": "insufficient_evidence",
                })
                continue
            y_axis_obj = dual_sides[side]
            if not y_axis_obj["segmented"]:
                y_default = y_axis_obj["fit"]["default_uncertainty"]
            else:
                y_default = y_axis_obj["segments"][0]["fit"]["default_uncertainty"]
            if "y_pixel_uncertainty" not in point:
                y_pixel_uncertainty = y_default
            else:
                y_pixel_uncertainty = finite_number(
                    point.get("y_pixel_uncertainty"), f"points[{index}].y_pixel_uncertainty")
        else:
            if not axes_out["y"]["segmented"]:
                y_default = axes_out["y"]["fit"]["default_uncertainty"]
            else:
                y_default = axes_out["y"]["segments"][0]["fit"]["default_uncertainty"]
            if "y_pixel_uncertainty" not in point:
                y_pixel_uncertainty = y_default
            else:
                y_pixel_uncertainty = finite_number(
                    point.get("y_pixel_uncertainty"), f"points[{index}].y_pixel_uncertainty")
            y_axis_obj = axes_out["y"]
        if x_pixel_uncertainty < 0 or y_pixel_uncertainty < 0:
            raise ValueError("point pixel uncertainties must be non-negative")
        try:
            x, x_uncertainty, x_segment, x_unit = convert_axis(
                x_pixel, x_pixel_uncertainty, x_axis_obj,
                "axes.x" if not dual_x else f"axes.x.{x_side}")
            y, y_uncertainty, y_segment, y_unit = convert_axis(
                y_pixel, y_pixel_uncertainty, y_axis_obj,
                "axes.y" if not dual_y else f"axes.y.{side}")
        except SegmentRefusal as exc:
            if dual_mode:
                refused_points.append({
                    "id": point_id,
                    "index": index,
                    "reason": str(exc),
                    "status": "insufficient_evidence",
                })
            else:
                refused_points.append({
                    "id": point_id,
                    "x_pixel": x_pixel,
                    "y_pixel": y_pixel,
                    "reason": str(exc),
                })
            continue
        reading = {
            "id": point_id,
            "x_pixel_bounds": pixel_bounds(x_axis_obj, x_pixel, x_pixel_uncertainty, x_segment),
            "y_pixel_bounds": pixel_bounds(y_axis_obj, y_pixel, y_pixel_uncertainty, y_segment),
            "x": x,
            "x_uncertainty_1sigma": x_uncertainty,
            "x_unit": x_unit,
            "y": y,
            "y_uncertainty_1sigma": y_uncertainty,
            "y_unit": y_unit,
            "source_pixel": [x_pixel, y_pixel],
            "pixel_uncertainty": [x_pixel_uncertainty, y_pixel_uncertainty],
            "kind": "approximate_reading",
        }
        if dual_x:
            reading["x_axis"] = x_side
        if dual_y:
            reading["y_axis"] = side
        results.append(reading)

    if dual_mode:
        reading_method = base_reading_method + ("_segmented" if any_segmented else "")
        uncertainties = list(base_uncertainties)
        if dual_x:
            uncertainties.append(DUAL_X_NOTE)
        if dual_y:
            uncertainties.append(DUAL_NOTE)
        if any_segmented:
            uncertainties.append(SEGMENT_NOTE)
        if refused_points:
            status = "partial" if results else "insufficient_evidence"
            payload = {
                "case_id": case_id,
                "status": status,
                "reading_method": reading_method,
                "axes": axes_meta,
                "points": results if status == "partial" else [],
                "refused_points": refused_points,
                "reason": refused_points[0]["reason"],
                "uncertainties": uncertainties,
            }
            emit(payload, dual=dual_y, dual_x=dual_x)
            print(json.dumps({"status": status, "points": len(payload["points"]),
                              "refused_points": len(refused_points)}, ensure_ascii=False))
            sys.exit(2)
        payload = {
            "case_id": case_id,
            "status": "answered",
            "reading_method": reading_method,
            "axes": axes_meta,
            "points": results,
            "uncertainties": uncertainties,
        }
        emit(payload, dual=dual_y, dual_x=dual_x)
        print(json.dumps({"points": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False))
        return

    if refused_points:
        payload = {
            "case_id": case_id,
            "status": "insufficient_evidence",
            "reading_method": base_reading_method,
            "axes": axes_meta,
            "points": [],
            "refused_points": refused_points,
            "reason": refused_points[0]["reason"],
            "uncertainties": base_uncertainties + [
                "A point inside an axis break or outside all calibrated segments is refused with no numeric reading.",
            ],
        }
        emit(payload)
        print(json.dumps({"status": payload["status"], "refused_points": len(refused_points)}, ensure_ascii=False))
        sys.exit(2)

    uncertainties = list(base_uncertainties)
    if any_segmented:
        uncertainties.append(
            "Segmented axes use only the anchors of the segment covering each point pixel; gaps are refused and never bridged by a pooled fit.")
    payload = {
        "case_id": case_id,
        "status": "answered",
        "reading_method": (base_reading_method + "_segmented" if any_segmented
                           else base_reading_method),
        "axes": axes_meta,
        "points": results,
        "uncertainties": uncertainties,
    }
    emit(payload)
    print(json.dumps({"points": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
