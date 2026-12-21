#!/usr/bin/env python3
"""Connected-component morphology for micrographs (Python stdlib + Pillow).

Finds opaque pixels whose RGB is within a stated tolerance of an explicit
target colour inside a half-open ROI, groups them with 4- or 8-connectivity,
and reports pixel-geometry (count, area_px, centroid, bbox). Optional
directional scale bars convert widths/heights and (only when both directions
or an explicit isotropic declaration are available) areas to physical units.

A connected component is a pixel-geometry object, never asserted to be a cell
or particle. Components touching the ROI/image boundary or below min_area_px
are not treated as complete objects.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

from PIL import Image

PIXEL_UNITS = {"", "not_reported", "unknown", "px", "pixel", "pixels"}
CSV_FIELDS = [
    "id", "area_px", "centroid_x_px", "centroid_y_px",
    "bbox_x_min", "bbox_y_min", "bbox_x_max", "bbox_y_max",
    "width_px", "height_px", "width_physical", "height_physical",
    "area_physical", "equivalent_diameter_physical", "physical_unit",
]


class MorphError(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise MorphError(f"{label} must be a finite number")
    return float(value)


def parse_rgb(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise MorphError(f"{label} must be [r, g, b]")
    out = []
    for i, channel in enumerate(value):
        if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255:
            raise MorphError(f"{label}[{i}] must be an integer in 0..255")
        out.append(int(channel))
    return out


def parse_roi(raw, width, height):
    if raw is None:
        return [0, 0, width, height]
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise MorphError("roi must be [x_min, y_min, x_max, y_max]")
    vals = []
    for i, item in enumerate(raw):
        if isinstance(item, bool) or not isinstance(item, int):
            raise MorphError(f"roi[{i}] must be an integer pixel coordinate")
        vals.append(int(item))
    x0, y0, x1, y1 = vals
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise MorphError(
            f"roi {vals} must satisfy 0 <= x_min < x_max <= {width} and "
            f"0 <= y_min < y_max <= {height} (half-open)")
    return vals


def normalize_direction(raw, label):
    if not isinstance(raw, str) or not raw.strip():
        raise MorphError(f"{label} direction is required")
    value = raw.strip().lower()
    if value in ("x", "horizontal", "h"):
        return "x"
    if value in ("y", "vertical", "v"):
        return "y"
    raise MorphError(f"{label} direction must be horizontal/x or vertical/y, got {raw!r}")


def validate_unit(raw, label):
    if not isinstance(raw, str) or not raw.strip():
        raise MorphError(f"{label} unit is required")
    unit = raw.strip()
    if unit.lower() in PIXEL_UNITS:
        raise MorphError(f"{label} unit must be a physical unit, got {raw!r}")
    return unit


def parse_point(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise MorphError(f"{label} must be [x_pixel, y_pixel]")
    return [finite_number(value[0], f"{label}[0]"),
            finite_number(value[1], f"{label}[1]")]


def parse_bar(bar, index):
    label = f"scale_bars[{index}]"
    if not isinstance(bar, dict):
        raise MorphError(f"{label} must be an object")
    bar_id = str(bar.get("id", f"bar-{index + 1}"))
    direction = normalize_direction(bar.get("direction"), f"{label} ({bar_id})")
    unit = validate_unit(bar.get("unit"), f"{label} ({bar_id})")
    if bar.get("physical_length") is None:
        raise MorphError(f"{label} ({bar_id}) missing physical_length")
    physical_length = finite_number(bar.get("physical_length"), f"{label}.physical_length")
    if physical_length <= 0:
        raise MorphError(f"{label} ({bar_id}) physical_length must be positive")
    pixel_uncertainty = finite_number(bar.get("pixel_uncertainty", 0.0),
                                      f"{label}.pixel_uncertainty")
    physical_uncertainty = finite_number(bar.get("physical_uncertainty", 0.0),
                                         f"{label}.physical_uncertainty")
    if pixel_uncertainty < 0 or physical_uncertainty < 0:
        raise MorphError(f"{label} ({bar_id}) uncertainties must be non-negative")
    if bar.get("pixel_length") is not None:
        pixel_length = finite_number(bar.get("pixel_length"), f"{label}.pixel_length")
    elif "p1" in bar or "p2" in bar:
        if "p1" not in bar or "p2" not in bar:
            raise MorphError(f"{label} ({bar_id}) scale-bar endpoints incomplete: both p1 and p2 required")
        p1 = parse_point(bar.get("p1"), f"{label}.p1")
        p2 = parse_point(bar.get("p2"), f"{label}.p2")
        pixel_length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    else:
        raise MorphError(f"{label} ({bar_id}) missing pixel_length (or pixel endpoints p1/p2)")
    if pixel_length <= 0:
        raise MorphError(f"{label} ({bar_id}) pixel_length must be positive")
    scale = physical_length / pixel_length
    relative = math.hypot(physical_uncertainty / physical_length,
                          pixel_uncertainty / pixel_length)
    return {
        "id": bar_id,
        "direction": direction,
        "pixel_length": pixel_length,
        "physical_length": physical_length,
        "unit": unit,
        "scale_per_pixel": scale,
        "scale_uncertainty_1sigma": abs(scale) * relative,
        "source_location": str(bar.get("source_location", "not_reported")),
    }


def combine_direction(direction, bars):
    units = {bar["unit"] for bar in bars}
    if len(units) != 1:
        raise MorphError(f"conflicting units for {direction} scale bars: {sorted(units)}")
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
            tolerance = (3.0 * math.hypot(sigma, mean_sigma) if (sigma > 0 or mean_sigma > 0)
                         else 1e-9 * max(1.0, abs(mean)))
            if abs(ratio - mean) > tolerance:
                raise MorphError(
                    f"conflicting scale bars for direction {direction}: ratios "
                    f"{ratios} differ beyond uncertainty")
        combined = {
            "id": "+".join(bar["id"] for bar in bars),
            "direction": direction,
            "pixel_length": sum(bar["pixel_length"] for bar in bars),
            "physical_length": sum(bar["physical_length"] for bar in bars),
            "unit": bars[0]["unit"],
            "scale_per_pixel": mean,
            "scale_uncertainty_1sigma": mean_sigma,
            "source_location": bars[0]["source_location"],
            "bars": bars,
        }
    combined["unit_direction_scope"] = direction
    return combined


def parse_scales(raw):
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise MorphError("scale_bars must be an array")
    bars = [parse_bar(bar, index) for index, bar in enumerate(raw)]
    groups = {}
    for bar in bars:
        groups.setdefault(bar["direction"], []).append(bar)
    scales = {}
    for direction in sorted(groups):
        scales[direction] = combine_direction(direction, groups[direction])
    return scales


HOLE_FIELDS = ["hole_count", "hole_area_px", "filled_area_px",
               "hole_area_physical", "filled_area_physical"]


def enclosed_background(region, mask, bbox, connectivity):
    """Flood background with connectivity complementary to the object."""
    left, top, right, bottom = bbox
    unseen = {(x, y) for y in range(top, bottom + 1)
              for x in range(left, right + 1)}
    unseen.difference_update(region)
    steps = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    if connectivity == 4:
        steps.extend([(1, 1), (-1, 1), (1, -1), (-1, -1)])
    count = area = 0
    while unseen:
        stack = [unseen.pop()]
        exterior = False
        size = 0
        while stack:
            x, y = stack.pop()
            if x in (left, right) or y in (top, bottom):
                exterior = True
            if (x, y) not in mask:
                size += 1
            for dx, dy in steps:
                point = x + dx, y + dy
                if point in unseen:
                    unseen.remove(point)
                    stack.append(point)
        if not exterior and size:
            count += 1
            area += size
    return count, area


def build_components(mask, connectivity, roi, measure_holes=False):
    x0, y0, x1, y1 = roi
    remaining = set(mask)
    components = []
    if connectivity == 4:
        neighbours = ((1, 0), (-1, 0), (0, 1), (0, -1))
    else:
        neighbours = ((1, 0), (-1, 0), (0, 1), (0, -1),
                      (1, 1), (1, -1), (-1, 1), (-1, -1))
    while remaining:
        start = min(remaining, key=lambda p: (p[1], p[0]))
        remaining.remove(start)
        stack = [start]
        region = [start]
        while stack:
            x, y = stack.pop()
            for dx, dy in neighbours:
                point = (x + dx, y + dy)
                if point in remaining:
                    remaining.remove(point)
                    region.append(point)
                    stack.append(point)
        xs = [p[0] for p in region]
        ys = [p[1] for p in region]
        x_min, x_max, y_min, y_max = min(xs), max(xs), min(ys), max(ys)
        components.append({
            "area_px": len(region),
            "centroid_px": [sum(xs) / len(xs), sum(ys) / len(ys)],
            "bbox_px": [x_min, y_min, x_max, y_max],
            "width_px": x_max - x_min + 1,
            "height_px": y_max - y_min + 1,
            "touches_roi_edge": (x_min == x0 or y_min == y0
                                 or x_max == x1 - 1 or y_max == y1 - 1),
        })
        obj = components[-1]
        if measure_holes and not obj["touches_roi_edge"]:
            count, area = enclosed_background(region, mask, obj["bbox_px"], connectivity)
            obj.update(hole_count=count, hole_area_px=area, filled_area_px=len(region)+area)
    components.sort(key=lambda c: (c["bbox_px"][1], c["bbox_px"][0], -c["area_px"]))
    return components


def write_outputs(output_dir, payload):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "morphology.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output_dir / "morphology.csv").open("w", encoding="utf-8", newline="") as handle:
        extra = HOLE_FIELDS if payload.get("measure_holes") else []
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS + extra)
        writer.writeheader()
        for item in payload.get("objects", []):
            bbox = item["bbox_px"]
            row = {
                "id": item["id"],
                "area_px": item["area_px"],
                "centroid_x_px": item["centroid_px"][0],
                "centroid_y_px": item["centroid_px"][1],
                "bbox_x_min": bbox[0], "bbox_y_min": bbox[1],
                "bbox_x_max": bbox[2], "bbox_y_max": bbox[3],
                "width_px": item["width_px"], "height_px": item["height_px"],
                "width_physical": item.get("width_physical"),
                "height_physical": item.get("height_physical"),
                "area_physical": item.get("area_physical"),
                "equivalent_diameter_physical": item.get("equivalent_diameter_physical"),
                "physical_unit": item.get("physical_unit"),
            }
            row.update({k: item[k] for k in extra})
            writer.writerow(row)


def refusal_payload(case_id, figure_id, reason, extra=None):
    payload = {
        "case_id": case_id,
        "figure_id": figure_id,
        "status": "insufficient_evidence",
        "reading_method": "connected_component_morphology_with_directional_scale_bars",
        "objects": [],
        "count": 0,
        "partial_objects": [],
        "excluded_small_objects": [],
        "scales": {},
        "reason": reason,
        "uncertainties": [
            "Connected components are pixel-geometry regions, not identified cells or particles.",
            "Centroids use integer pixel coordinates as centres; boundary anti-aliasing and threshold choice are not modelled.",
        ],
    }
    if extra:
        payload.update(extra)
    return payload


def main():
    parser = argparse.ArgumentParser(description="Measure connected foreground components in a micrograph")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        payload = refusal_payload("not_reported", "not_reported",
                                  f"invalid request: {exc}")
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "insufficient_evidence", "reason": payload["reason"]},
                         ensure_ascii=False))
        sys.exit(2)
    if not isinstance(request, dict):
        payload = refusal_payload("not_reported", "not_reported", "request must be an object")
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "insufficient_evidence", "reason": payload["reason"]},
                         ensure_ascii=False))
        sys.exit(2)
    case_id = request.get("case_id", "not_reported")
    figure_id = request.get("figure_id", "not_reported")
    try:
        if not isinstance(request, dict):
            raise MorphError("request must be an object")
        image_raw = request.get("image")
        if not isinstance(image_raw, str) or not image_raw.strip():
            raise MorphError("image must be a non-empty path string")
        image_path = Path(image_raw)
        if not image_path.is_absolute():
            image_path = args.request.parent / image_path
        try:
            with Image.open(image_path) as handle:
                im = handle.convert("RGBA")
        except (OSError, ValueError) as exc:
            raise MorphError(f"image unreadable: {exc}")
        width, height = im.size
        roi = parse_roi(request.get("roi"), width, height)
        target = parse_rgb(request.get("target_color"), "target_color")
        tolerance = finite_number(request.get("color_tolerance", 24), "color_tolerance")
        if tolerance < 0:
            raise MorphError("color_tolerance must be non-negative")
        measure_holes = request.get("measure_holes", False)
        if not isinstance(measure_holes, bool):
            raise MorphError("measure_holes must be boolean")
        connectivity = request.get("connectivity", 8)
        if isinstance(connectivity, bool) or connectivity not in (4, 8):
            raise MorphError("connectivity must be 4 or 8")
        min_area = request.get("min_area_px", 1)
        if isinstance(min_area, bool) or not isinstance(min_area, int) or min_area < 1:
            raise MorphError("min_area_px must be an integer >= 1")
        isotropic = request.get("isotropic", False)
        if not isinstance(isotropic, bool):
            raise MorphError("isotropic must be a boolean")
        probe = None
        if "scale_probe" in request:
            from scale_bar_probe import analyze, ProbeError
            spec = request["scale_probe"]
            if not isotropic or "scale_bars" in request or not isinstance(spec, dict):
                raise MorphError("scale_probe requires isotropic=true and no manual bars")
            if "image" in spec or not {"physical_length", "unit", "roi"} <= spec.keys():
                raise MorphError("provide an independent ROI and label on the same image")
            left, top, right, bottom = parse_roi(spec["roi"], width, height)
            if left < roi[2] and roi[0] < right and top < roi[3] and roi[1] < bottom:
                raise MorphError("scale and target ROIs overlap")
            options = {k: v for k, v in spec.items() if k not in ("physical_length", "unit")}
            try:
                probe = analyze(dict(options, image=image_raw), args.request)
            except ProbeError as exc:
                raise MorphError(str(exc)) from exc
            scales = parse_scales([dict(direction=probe["orientation"], unit=spec["unit"],
                                        pixel_length=probe["length_pixels"],
                                        physical_length=spec["physical_length"])])
        else:
            scales = parse_scales(request.get("scale_bars"))
        if isotropic and not scales:
            raise MorphError("isotropic=true requires at least one scale bar")
        if "x" in scales and "y" in scales and scales["x"]["unit"] != scales["y"]["unit"]:
            raise MorphError(
                f"conflicting units for x/y scale bars: {scales['x']['unit']!r} vs "
                f"{scales['y']['unit']!r}")
        if isotropic:
            if "x" in scales and "y" in scales:
                sx0 = scales["x"]["scale_per_pixel"]
                sy0 = scales["y"]["scale_per_pixel"]
                if not math.isclose(sx0, sy0, rel_tol=1e-12, abs_tol=0.0):
                    raise MorphError(
                        "isotropic=true declared but x and y scale bars differ: "
                        f"{sx0} vs {sy0}")
            elif "x" in scales and "y" not in scales:
                filled = dict(scales["x"])
                filled["axis_filled_by_isotropic"] = True
                scales["y"] = filled
            elif "y" in scales and "x" not in scales:
                filled = dict(scales["y"])
                filled["axis_filled_by_isotropic"] = True
                scales["x"] = filled
    except MorphError as exc:
        payload = refusal_payload(case_id, figure_id, str(exc))
        write_outputs(args.output_dir, payload)
        print(json.dumps({"status": "insufficient_evidence", "reason": str(exc)},
                         ensure_ascii=False))
        sys.exit(2)

    x0, y0, x1, y1 = roi
    tolerance_sq = tolerance * tolerance
    mask = set()
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b, a = im.getpixel((x, y))
            if a != 255:
                continue
            if (r - target[0]) ** 2 + (g - target[1]) ** 2 + (b - target[2]) ** 2 <= tolerance_sq:
                mask.add((x, y))
    components = build_components(mask, connectivity, roi, measure_holes)

    sx = scales.get("x", {}).get("scale_per_pixel")
    sy = scales.get("y", {}).get("scale_per_pixel")
    unit = None
    if "x" in scales:
        unit = scales["x"]["unit"]
    elif "y" in scales:
        unit = scales["y"]["unit"]
    channel_scales = {}
    for key in ("x", "y"):
        if key in scales:
            channel_scales[key] = {
                "unit": scales[key]["unit"],
                "scale_per_pixel": scales[key]["scale_per_pixel"],
                "scale_uncertainty_1sigma": scales[key]["scale_uncertainty_1sigma"],
                "pixel_length": scales[key]["pixel_length"],
                "physical_length": scales[key]["physical_length"],
                "source_location": scales[key]["source_location"],
            }
            if scales[key].get("axis_filled_by_isotropic"):
                channel_scales[key]["axis_filled_by_isotropic"] = True
            if probe:
                length = probe["length_pixels"]
                bound = probe["length_uncertainty_px"]
                scale_bounds = [scales[key]["physical_length"] / d
                                for d in (length + bound, length - bound)]
                channel_scales[key].update(scale_uncertainty_1sigma=None,
                                           scale_range=scale_bounds)

    isotropic_scale = False
    if sx is not None and sy is not None and math.isclose(sx, sy, rel_tol=1e-12, abs_tol=0.0):
        isotropic_scale = True
    physical_complete = sx is not None and sy is not None
    objects, partial_objects, excluded = [], [], []
    for component in components:
        item = dict(component)
        item["width_physical"] = None
        item["height_physical"] = None
        item["area_physical"] = None
        item["equivalent_diameter_physical"] = None
        item["physical_unit"] = unit
        if sx is not None:
            item["width_physical"] = component["width_px"] * sx
        if sy is not None:
            item["height_physical"] = component["height_px"] * sy
        if physical_complete:
            area_physical = component["area_px"] * sx * sy
            item["area_physical"] = area_physical
            if probe:
                item["area_scale_range"] = [component["area_px"] * v * v for v in scale_bounds]
            if isotropic_scale:
                item["equivalent_diameter_physical"] = 2.0 * math.sqrt(area_physical / math.pi)
        if "hole_count" in component:
            for key in ("hole_area", "filled_area"):
                item[key + "_physical"] = (item[key + "_px"] * sx * sy
                                            if sx is not None and sy is not None else None)
                if probe and physical_complete:
                    item[key + "_scale_range"] = [item[key + "_px"] * v * v for v in scale_bounds]
        if component["touches_roi_edge"]:
            partial_objects.append(dict(item, exclusion_reason="touches_roi_or_image_boundary"))
        elif component["area_px"] < min_area:
            excluded.append(dict(item, exclusion_reason="below_min_area_px"))
        else:
            objects.append(item)

    for index, item in enumerate(objects):
        item["id"] = f"obj-{index + 1}"
    for index, item in enumerate(partial_objects):
        item["id"] = f"partial-{index + 1}"
    for index, item in enumerate(excluded):
        item["id"] = f"small-{index + 1}"

    warnings = []
    missing_dirs = [d for d in ("x", "y") if d not in scales]
    missing_scale_msg = None
    if scales and not physical_complete:
        if missing_dirs == ["y"]:
            missing_scale_msg = (
                "vertical scale missing and isotropic not declared: physical height and area not reported")
        elif missing_dirs == ["x"]:
            missing_scale_msg = (
                "horizontal scale missing and isotropic not declared: physical width and area not reported")
        else:
            missing_scale_msg = (
                "scale bars missing for direction(s) %s and isotropic not declared: "
                "physical area not reported" % ",".join(missing_dirs))
        warnings.append(missing_scale_msg)
    elif scales and physical_complete and not isotropic_scale:
        warnings.append("anisotropic x/y scales: equivalent_diameter_physical not reported")
    if isotropic and physical_complete and isotropic_scale and not (
            scales.get("x", {}).get("axis_filled_by_isotropic")
            or scales.get("y", {}).get("axis_filled_by_isotropic")):
        warnings.append("isotropic=true declared; equal x/y scales observed")
    if isotropic and (scales.get("x", {}).get("axis_filled_by_isotropic")
                      or scales.get("y", {}).get("axis_filled_by_isotropic")):
        warnings.append("isotropic=true declared; missing direction filled from the supplied scale bar")

    status = "answered"
    reason = None
    if not components:
        status = "insufficient_evidence"
        reason = ("no foreground pixels match target_color within color_tolerance inside roi "
                  "(opaque pixels only)")
    elif not objects:
        status = "insufficient_evidence"
        reason = "no complete objects: all components touch the boundary or fall below min_area_px"
    elif partial_objects or excluded or (scales and not physical_complete):
        status = "partial"
        if partial_objects or excluded:
            reason = "some components are touching the boundary or below min_area_px and are not complete objects"
        else:
            reason = missing_scale_msg
    payload = {
        "case_id": case_id,
        "figure_id": figure_id,
        "status": status,
        "reading_method": "connected_component_morphology_with_directional_scale_bars",
        "image_size": [width, height],
        "roi": roi,
        "target_color": target,
        "color_tolerance": tolerance,
        "connectivity": connectivity,
        "min_area_px": min_area,
        "isotropic": isotropic,
        **({"measure_holes": True} if measure_holes else {}),
        "foreground_pixel_count": len(mask),
        "component_count": len(components),
        "count": len(objects),
        "objects": objects,
        "partial_objects": partial_objects,
        "excluded_small_objects": excluded,
        "scales": channel_scales,
        **({"scale_probe": probe} if probe else {}),
        "physical_complete": physical_complete,
        "isotropic_scale": isotropic_scale,
        "warnings": warnings,
        "uncertainties": [
            "Connected components are pixel-geometry regions, not identified cells or particles.",
            "Centroids use integer pixel coordinates as centres; boundary anti-aliasing and threshold choice are not modelled.",
            "Physical sizes are approximate: only the calibrated directions are converted; missing directions are null, never extrapolated unless isotropic=true is explicitly declared.",
            "Components touching the ROI or image boundary are listed under partial_objects and excluded from count because their full extent is unknown.",
        ],
    }
    if probe and measure_holes:
        payload["uncertainties"].append(
            "Hole and filled area ranges propagate scale endpoints ±0.5 px each "
            "(worst-case length ±1.0 px) at fixed segmentation. Geometric bounds only, "
            "no standard error, confidence interval, biological identity or significance inferred.")
    if reason:
        payload["reason"] = reason
    write_outputs(args.output_dir, payload)
    print(json.dumps({
        "status": status,
        "count": len(objects),
        "partial": len(partial_objects),
        "excluded_small": len(excluded),
        "reason": reason,
    }, ensure_ascii=False))
    sys.exit(0 if status == "answered" else 2)


if __name__ == "__main__":
    main()
