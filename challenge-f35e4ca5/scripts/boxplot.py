#!/usr/bin/env python3
"""Read box-plot geometry without turning whisker ends into extremes (stdlib only).

Reads a JSON request with a calibrated y axis (linear or log10, via
calibrate.prepare_axis/convert_axis) and box geometry in pixels: q1, median,
q3, upper/lower whisker ends and optional outlier pixels.  It reports the
five-number summary, the declared whisker definition, the whisker-end values
and any explicitly supplied outliers.

Only an explicit `whisker_definition: "minmax"` allows min/max to be reported
from the whisker ends.  For `1.5*iqr`, `percentile:...` or `not_reported`, the
whisker ends are statistical fences, not extrema: min/max stay null and hidden
outliers are never inferred.  Incomplete or inconsistent geometry (missing
median/whisker, q1 >= q3, median outside the box, whiskers inside the box,
whisker outside the axis range, non-finite pixels) refuses the request with
`status="insufficient_evidence"`, `boxes=[]`, exit 2.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

from calibrate import SegmentRefusal, convert_axis, finite_number, prepare_axis


class BoxRefusal(Exception):
    pass


def parse_whisker_definition(raw, label):
    if raw is None:
        return "not_reported"
    if not isinstance(raw, str):
        raise BoxRefusal(f"{label}.whisker_definition must be a string")
    value = raw.strip()
    if not value:
        return "not_reported"
    compact = value.lower().replace(" ", "")
    if compact in ("not_reported", "unknown", "notreported"):
        return "not_reported"
    if compact in ("minmax", "min-max", "min_max"):
        return "minmax"
    if compact in ("1.5*iqr", "1.5xiqr", "1.5iqr", "1.5×iqr", "1.5xiqr"):
        return "1.5*iqr"
    if compact.startswith("percentile:"):
        body = value.split(":", 1)[1].strip()
        if not body:
            raise BoxRefusal(f"{label}.whisker_definition percentile range is empty")
        return "percentile:" + body
    raise BoxRefusal(f"{label}.whisker_definition is not recognised: {raw!r}")


def explicit_range(request, axis, box, label):
    candidates = []
    for source_name, obj in (("box", box), ("axis", axis), ("request", request)):
        if isinstance(obj, dict):
            for key in ("axis_range", "range", "limits"):
                value = obj.get(key)
                if value is not None:
                    candidates.append((f"{source_name}.{key}", value))
    if not candidates:
        return None
    name, value = candidates[0]
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise BoxRefusal(f"{name} must be [min, max]")
    lo = finite_number(value[0], f"{name}[0]")
    hi = finite_number(value[1], f"{name}[1]")
    if lo > hi:
        lo, hi = hi, lo
    if lo == hi:
        raise BoxRefusal(f"{name} has zero width")
    return lo, hi


def anchor_range(axis_spec):
    anchors = []
    if isinstance(axis_spec, dict):
        if isinstance(axis_spec.get("anchors"), list):
            anchors.extend(axis_spec["anchors"])
        if isinstance(axis_spec.get("segments"), list):
            for segment in axis_spec["segments"]:
                if isinstance(segment, dict) and isinstance(segment.get("anchors"), list):
                    anchors.extend(segment["anchors"])
    values = []
    for index, anchor in enumerate(anchors):
        if isinstance(anchor, (list, tuple)) and len(anchor) == 2:
            values.append(finite_number(anchor[1], f"axes.y.anchors[{index}][1]"))
    if not values:
        return None
    return min(values), max(values)


def parse_outliers(raw, axis_obj, label):
    if raw is None:
        return [], False
    if not isinstance(raw, list):
        raise BoxRefusal(f"{label}.outliers_pixel must be an array")
    converted = []
    for index, item in enumerate(raw):
        item_label = f"{label}.outliers_pixel[{index}]"
        if isinstance(item, dict):
            pixel = finite_number(item.get("pixel", item.get("y_pixel")),
                                  f"{item_label}.pixel")
            entry = {k: v for k, v in item.items() if k not in ("pixel", "y_pixel")}
        else:
            pixel = finite_number(item, item_label)
            entry = {}
        value, uncertainty, segment, unit = convert_axis(pixel, 0, axis_obj, "axes.y")
        record = {
            "pixel": pixel,
            "value": value,
            "value_uncertainty_1sigma": uncertainty,
            "unit": unit,
            "segment": segment,
            "kind": "approximate_reading",
        }
        record.update(entry)
        converted.append(record)
    return converted, True


def parse_box(box, index, axis_obj, axis_spec, request, axis_range):
    label = f"boxes[{index}]"
    if not isinstance(box, dict):
        raise BoxRefusal(f"{label} must be an object")
    box_id = str(box.get("id", f"box-{index + 1}"))
    fields = {
        "q1_pixel": "q1_pixel",
        "median_pixel": "median_pixel",
        "q3_pixel": "q3_pixel",
        "upper_whisker_pixel": "upper_whisker_pixel",
        "lower_whisker_pixel": "lower_whisker_pixel",
    }
    pixels = {}
    for key in fields:
        if box.get(key) is None:
            raise BoxRefusal(f"{label} ({box_id}) missing {key}")
        pixels[key] = finite_number(box.get(key), f"{label}.{key}")
    definition = parse_whisker_definition(box.get("whisker_definition"), label)
    source = box.get("whisker_definition_source")
    if source is not None and not isinstance(source, str):
        raise BoxRefusal(f"{label}.whisker_definition_source must be a string")

    converted = {}
    for key, pixel in pixels.items():
        value, uncertainty, segment, unit = convert_axis(pixel, 0, axis_obj, "axes.y")
        converted[key] = {
            "pixel": pixel,
            "value": value,
            "uncertainty_1sigma": uncertainty,
            "unit": unit,
            "segment": segment,
        }
    q1 = converted["q1_pixel"]["value"]
    median = converted["median_pixel"]["value"]
    q3 = converted["q3_pixel"]["value"]
    upper_whisker = converted["upper_whisker_pixel"]["value"]
    lower_whisker = converted["lower_whisker_pixel"]["value"]
    unit = converted["q1_pixel"]["unit"]

    if not (q1 < q3):
        raise BoxRefusal(
            f"{label} ({box_id}) requires q1 < q3, got q1={q1:g}, q3={q3:g}")
    if not (q1 <= median <= q3):
        raise BoxRefusal(
            f"{label} ({box_id}) median {median:g} lies outside the box [{q1:g}, {q3:g}]")
    if upper_whisker < q3:
        raise BoxRefusal(
            f"{label} ({box_id}) upper whisker {upper_whisker:g} is inside/below q3 {q3:g}")
    if lower_whisker > q1:
        raise BoxRefusal(
            f"{label} ({box_id}) lower whisker {lower_whisker:g} is inside/above q1 {q1:g}")

    box_range = explicit_range(request, axis_spec, box, label)
    if box_range is None:
        box_range = axis_range
    if box_range is not None:
        lo, hi = box_range
        for name, value in (("q1", q1), ("median", median), ("q3", q3),
                            ("upper_whisker", upper_whisker),
                            ("lower_whisker", lower_whisker)):
            if value < lo or value > hi:
                raise BoxRefusal(
                    f"{label} ({box_id}) {name} value {value:g} is outside axis range [{lo:g}, {hi:g}]")

    outliers, outliers_reported = parse_outliers(box.get("outliers_pixel"), axis_obj, label)

    if definition == "minmax":
        min_value = lower_whisker
        max_value = upper_whisker
        extremes_basis = "whisker_definition:minmax (whisker ends are the declared extremes)"
        extremes_note = None
    else:
        min_value = None
        max_value = None
        extremes_basis = f"whisker_definition:{definition}"
        extremes_note = (
            "Whisker definition is not minmax: whisker ends are fences, not observed "
            "extremes; min/max are not inferred from whiskers or hidden outliers.")

    return {
        "id": box_id,
        "status": "answered",
        "unit": unit,
        "whisker_definition": definition,
        "whisker_definition_source": source,
        "pixel_geometry": {key: converted[key]["pixel"] for key in converted},
        "q1": q1,
        "median": median,
        "q3": q3,
        "lower_whisker": lower_whisker,
        "upper_whisker": upper_whisker,
        "whiskers": {"lower": lower_whisker, "upper": upper_whisker},
        "five_number_summary": {
            "min": min_value,
            "q1": q1,
            "median": median,
            "q3": q3,
            "max": max_value,
        },
        "extreme_values": {
            "min": min_value,
            "max": max_value,
            "basis": extremes_basis,
            "note": extremes_note,
        },
        "min": min_value,
        "max": max_value,
        "outliers": outliers,
        "outliers_reported": outliers_reported,
        "outliers_note": None if outliers_reported else (
            "No outlier pixels were supplied; absence of drawn outliers does not prove "
            "that no observations lie beyond the whiskers."),
        "readings": {
            key: {
                "pixel": converted[key]["pixel"],
                "value": converted[key]["value"],
                "value_uncertainty_1sigma": converted[key]["uncertainty_1sigma"],
                "segment": converted[key]["segment"],
                "kind": "approximate_reading",
            }
            for key in converted
        },
    }


def write_outputs(output_dir, payload):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "boxplot.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    fields = ["id", "unit", "whisker_definition", "min", "lower_whisker", "q1",
              "median", "q3", "upper_whisker", "max", "outlier_count"]
    with (output_dir / "boxplot.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        if payload.get("status") == "answered":
            for box in payload.get("boxes", []):
                writer.writerow({
                    "id": box["id"],
                    "unit": box["unit"],
                    "whisker_definition": box["whisker_definition"],
                    "min": "" if box["min"] is None else box["min"],
                    "lower_whisker": box["lower_whisker"],
                    "q1": box["q1"],
                    "median": box["median"],
                    "q3": box["q3"],
                    "upper_whisker": box["upper_whisker"],
                    "max": "" if box["max"] is None else box["max"],
                    "outlier_count": len(box.get("outliers", [])),
                })


def main():
    parser = argparse.ArgumentParser(
        description="Read box-plot five-number summary without treating whiskers as extremes")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    base_uncertainties = [
        "Values are approximate pixel readings converted with the supplied y-axis calibration; anchor residuals and pixel localization contribute to the 1 sigma uncertainty.",
        "Whisker ends are reported as drawn; unless whisker_definition is explicitly minmax they are fences, not the minimum/maximum of the data.",
        "Hidden outliers are not visible in the figure and cannot be inferred from whisker ends; drawn outlier pixels are listed only when supplied.",
    ]
    request = None
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        if not isinstance(request, dict):
            raise BoxRefusal("request must be a JSON object")
        case_id = request.get("case_id", "not_reported")
        axes = request.get("axes")
        if not isinstance(axes, dict) or "y" not in axes:
            raise BoxRefusal("axes.y is required")
        axis_obj = prepare_axis(axes["y"], "axes.y")
        axis_range = anchor_range(axes["y"])
        boxes_raw = request.get("boxes")
        if not isinstance(boxes_raw, list) or not boxes_raw:
            raise BoxRefusal("boxes must be a non-empty array")
        boxes = []
        for index, box in enumerate(boxes_raw):
            boxes.append(parse_box(box, index, axis_obj, axes["y"], request, axis_range))
        payload = {
            "case_id": case_id,
            "status": "answered",
            "reading_method": "axis_calibrated_box_geometry_with_declared_whisker_definition",
            "boxes": boxes,
            "refused_boxes": [],
            "reason": None,
            "uncertainties": base_uncertainties,
        }
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "answered", "boxes": len(boxes)}, ensure_ascii=False))
        return 0
    except (BoxRefusal, SegmentRefusal, ValueError, OSError) as exc:
        case_id = "not_reported"
        if isinstance(request, dict):
            case_id = request.get("case_id", "not_reported")
        payload = {
            "case_id": case_id,
            "status": "insufficient_evidence",
            "reading_method": "axis_calibrated_box_geometry_with_declared_whisker_definition",
            "boxes": [],
            "refused_boxes": [{"id": "request", "reason": str(exc)}],
            "reason": str(exc),
            "uncertainties": base_uncertainties,
        }
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "insufficient_evidence", "reason": str(exc)},
                         ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
