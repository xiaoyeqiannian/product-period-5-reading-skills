#!/usr/bin/env python3
"""Trace a single-colour curve from image pixels column by column.

Reads a JSON request with the observed series colour, a half-open plot bbox
`[x_min, y_min, x_max, y_max)` that excludes axes/legend/text, and an optional
RGB colour tolerance.  Each column is scanned inside the bbox:

* no matching pixel            -> column recorded in `missing_columns`
* exactly one contiguous run   -> one point at the run midpoint with
                                   y_pixel_uncertainty = max(0.5, span / 2)
                                   unless `legend_masks` cuts the run short of
                                   the local unmasked line width (then the
                                   column is recorded in `mask_clipped_columns`
                                   with no numeric y)
* two or more separate runs    -> column recorded in `ambiguous_columns` with
                                   the raw runs; no midpoint is produced and
                                   branches are never averaged

The script only extracts pixel coordinates; axis calibration stays in
calibrate.py.  Exit 0 = answered (>=2 points, no ambiguous column);
exit 2 = partial (ambiguous columns but >=2 readable points) or
insufficient_evidence (<2 readable points, no match, unreadable image or
invalid request), in which case `points` is empty.
"""
import argparse
import json
import math
import sys
from pathlib import Path


class TraceRefusal(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise TraceRefusal(f"{label} must be a finite number")
    return float(value)


def parse_color(value):
    if not isinstance(value, (list, tuple)) or len(value) not in (3, 4):
        raise TraceRefusal("series_color must be [r, g, b] (or [r, g, b, a])")
    out = []
    for index, channel in enumerate(value[:3]):
        if isinstance(channel, bool) or not isinstance(channel, (int, float)) \
                or not math.isfinite(channel) or float(channel) != int(channel):
            raise TraceRefusal(f"series_color[{index}] must be an integer 0..255")
        ci = int(channel)
        if ci < 0 or ci > 255:
            raise TraceRefusal(f"series_color[{index}] must be in 0..255")
        out.append(ci)
    return out


def parse_bbox(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise TraceRefusal("plot_bbox must be [x_min, y_min, x_max, y_max]")
    vals = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)) \
                or not math.isfinite(item):
            raise TraceRefusal(f"plot_bbox[{index}] must be a finite number")
        if float(item) != int(item):
            raise TraceRefusal(f"plot_bbox[{index}] must be an integer pixel coordinate")
        vals.append(int(item))
    x0, y0, x1, y1 = vals
    if x0 >= x1 or y0 >= y1:
        raise TraceRefusal("plot_bbox must satisfy x_min < x_max and y_min < y_max")
    return [x0, y0, x1, y1]


def parse_tolerance(value):
    if value is None:
        return 24.0
    tolerance = finite_number(value, "color_tolerance")
    if tolerance < 0:
        raise TraceRefusal("color_tolerance must be non-negative")
    return tolerance


def contiguous_runs(ys):
    if not ys:
        return []
    runs = []
    start = prev = ys[0]
    for y in ys[1:]:
        if y == prev + 1:
            prev = y
        else:
            runs.append((start, prev))
            start = prev = y
    runs.append((start, prev))
    return runs


def resolve_image(raw_path, request_path):
    path = Path(raw_path)
    if not path.is_absolute() and not path.exists():
        candidate = request_path.parent / path
        if candidate.exists():
            path = candidate
    return path


UNCERTAINTIES = [
    "Points are pixel-column readings from the observed series RGB inside plot_bbox; "
    "y_pixel is the midpoint of the single contiguous colour run and "
    "y_pixel_uncertainty = max(0.5, run_span / 2), x_pixel_uncertainty = 0.5.",
    "Columns with multiple separate colour runs are recorded in ambiguous_columns "
    "and are never averaged or merged; if fewer than two unambiguous columns remain "
    "the whole request is insufficient_evidence with points=[].",
    "Anti-aliasing, alpha blending, overplotting and colour remapping can shift RGB or "
    "create extra runs; plot_bbox must exclude axes, legend keys, labels and markers "
    "of the same colour.  These effects are not modelled by color_tolerance.",
    "This script does not identify axes, tick labels, units or the series legend; "
    "convert points with calibrate.py and bind series labels with legend_match.py.",
]


def refusal_payload(case_id, reason):
    return {
        "case_id": case_id,
        "status": "insufficient_evidence",
        "reading_method": "pixel_color_column_scan",
        "points": [],
        "ambiguous_columns": [],
        "missing_columns": [],
        "reason": str(reason),
        "uncertainties": list(UNCERTAINTIES),
    }


def trace(request, request_path):
    from PIL import Image

    if not isinstance(request, dict):
        raise TraceRefusal("request must be a JSON object")
    image_raw = request.get("image")
    if not isinstance(image_raw, str) or not image_raw.strip():
        raise TraceRefusal("image must be a non-empty path string")
    continuous = request.get("continuous_line", False)
    if not isinstance(continuous, bool):
        raise TraceRefusal("continuous_line must be boolean")
    color = parse_color(request.get("series_color"))
    blend = request.get("antialiased", False)
    if type(blend) is not bool:
        raise TraceRefusal("antialiased must be boolean")
    if blend:
        allowed = {"image", "case_id", "fig_id", "series_id", "plot_bbox", "series_color",
                   "background_color", "antialiased", "continuous_line", "legend_masks", "color_tolerance"}
        if request.keys() - allowed:
            raise TraceRefusal("unknown antialiased field")
        bg = request.get("background_color")
        for rgb_value in (bg, request["series_color"]):
            if not isinstance(rgb_value, list) or len(rgb_value) != 3 or not all(
                    type(v) is int and 0 <= v <= 255 for v in rgb_value):
                raise TraceRefusal("expected integer RGB")
        delta = tuple(a-b for a,b in zip(color, bg))
        norm = sum(v*v for v in delta)
        if not norm:
            raise TraceRefusal("identical colours")
        weights = {}
    bbox = parse_bbox(request.get("plot_bbox"))
    tolerance = parse_tolerance(request.get("color_tolerance"))
    image_path = resolve_image(image_raw, request_path)
    if not image_path.is_file():
        raise TraceRefusal(f"image not found: {image_raw}")
    try:
        with Image.open(image_path) as handle:
            rgb = handle.convert("RGBA")
            width, height = rgb.size
            pixels = rgb.load()
            x0, y0, x1, y1 = bbox
            sx0, sy0 = max(0, x0), max(0, y0)
            sx1, sy1 = min(width, x1), min(height, y1)
            outside = [edge for edge, bad in zip(
                ("left", "top", "right", "bottom"),
                (x0 < 0, y0 < 0, x1 > width, y1 > height)) if bad]
            if sx0 >= sx1 or sy0 >= sy1:
                result = refusal_payload(request.get("case_id", "not_reported"),
                                         "plot_bbox does not intersect the image")
                result.update(plot_bbox=bbox, scan_bbox=None, bbox_out_of_bounds=outside)
                return result, "insufficient_evidence"
            masks = request.get("legend_masks", [])
            if not isinstance(masks, list):
                raise TraceRefusal("legend_masks must be a list")
            masks = [parse_bbox(m) for m in masks]
            for left, top, right, bottom in masks:
                if not (sx0 <= left < right <= sx1 and sy0 <= top < bottom <= sy1):
                    raise TraceRefusal("legend mask outside scan")
            tol2 = tolerance * tolerance
            r0, g0, b0 = color
            points = []
            ambiguous = []
            missing = []
            clipped = []
            columns = []
            excluded = []
            for x in range(sx0, sx1):
                ys = []
                hidden = False
                for y in range(sy0, sy1):
                    r, g, b, alpha = pixels[x, y]
                    if alpha != 255:
                        if (r-r0)**2 + (g-g0)**2 + (b-b0)**2 <= tol2:
                            hidden = True
                        continue
                    if masks and any(l <= x < r and t <= y < b for l,t,r,b in masks):
                        continue
                    if blend:
                        diff = (r-bg[0], g-bg[1], b-bg[2])
                        c = min(1., sum(u*v for u,v in zip(diff, delta))/norm)
                        if c >= .02 and sum((u-c*v)**2 for u,v in zip(diff, delta)) <= 9:
                            ys.append(y)
                            weights[x,y] = c
                        continue
                    dr, dg, db = r - r0, g - g0, b - b0
                    if dr * dr + dg * dg + db * db <= tol2:
                        ys.append(y)
                if hidden:
                    excluded.append(x)
                    if not ys and not blend:
                        continue
                columns.append((x, contiguous_runs(ys)))

            def mask_contact(x, lo, hi):
                if not masks:
                    return None
                top = any(l <= x < r and t <= lo - 1 < b for l,t,r,b in masks)
                bottom = any(l <= x < r and t <= hi + 1 < b for l,t,r,b in masks)
                if top and bottom:
                    return "both"
                if top:
                    return "top"
                if bottom:
                    return "bottom"
                return None

            normal = {}
            for x, runs in columns:
                if len(runs) == 1:
                    lo, hi = runs[0]
                    if mask_contact(x, lo, hi) is None:
                        normal[x] = hi - lo + 1
            normal_xs = sorted(normal)
            global_ref = max(normal.values()) if normal else None

            for x, runs in columns:
                if not runs:
                    missing.append(x)
                    continue
                if len(runs) == 1:
                    lo, hi = runs[0]
                    run_width = hi - lo + 1
                    side = mask_contact(x, lo, hi)
                    if side is not None:
                        nearby = [normal[nx] for nx in normal_xs if abs(nx - x) <= 10]
                        ref = max(nearby) if nearby else global_ref
                        if ref is None or run_width < ref:
                            clipped.append({
                                "x_pixel": float(x),
                                "run_pixels": [lo, hi],
                                "run_length": run_width,
                                "clipped_side": side,
                                "reference_line_width": ref,
                                "reason": (
                                    "no_unmasked_reference_line_width" if ref is None
                                    else "legend_mask_boundary_clipped_run_shorter_than_reference_line_width"
                                ),
                            })
                            continue
                    points.append({
                        "id": f"x={x}",
                        "x_pixel": float(x),
                        "y_pixel": (lo + hi) / 2.0,
                        "x_pixel_uncertainty": 0.5,
                        "y_pixel_uncertainty": max(0.5, (hi - lo) / 2.0),
                        "run_pixels": [lo, hi],
                        "run_length": hi - lo + 1,
                    })
                    if blend:
                        rows = range(lo, hi+1)
                        mass = sum(weights[x,y] for y in rows)
                        center = sum(y*weights[x,y] for y in rows)/mass
                        points[-1].update(y_pixel=center, coverage_sum=mass,
                                          y_pixel_uncertainty=max(.5, center-lo, hi-center))
                else:
                    ambiguous.append({
                        "x_pixel": float(x),
                        "runs": [[lo, hi] for lo, hi in runs],
                        "run_count": len(runs),
                        "reason": "multiple_separate_color_runs_in_column",
                    })
    except TraceRefusal:
        raise
    except Exception as exc:  # unreadable/corrupt image, unsupported mode, etc.
        raise TraceRefusal(f"cannot read image: {exc}")

    if len(points) < 2:
        status = "insufficient_evidence"
        reason = "fewer_than_two_unambiguous_points"
        out_points = []
    elif masks and (missing or clipped):
        status = "partial"
        if missing and clipped:
            reason = "missing_and_mask_clipped_columns"
        elif missing:
            reason = "missing_columns_after_mask"
        else:
            reason = "mask_clipped_columns_present"
        out_points = points
    elif ambiguous:
        status = "partial"
        reason = "ambiguous_columns_present"
        out_points = points
    else:
        status = "answered"
        reason = None
        out_points = points
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "status": status,
        "reading_method": "pixel_color_column_scan",
        "series_color": color,
        "color_tolerance": tolerance,
        "plot_bbox": bbox,
        "image": image_raw,
        "image_size": [width, height],
        "scan_bbox": [sx0, sy0, sx1, sy1],
        "points": out_points,
        "ambiguous_columns": ambiguous,
        "missing_columns": missing,
        "unambiguous_point_count": len(points),
        "reason": reason,
        "uncertainties": list(UNCERTAINTIES),
    }
    if blend:
        payload.update(antialiased=True, background_color=bg, reading_method="coverage_centroid")
        payload["uncertainties"][0] = (
            "Integer pixel centres, coverage-weighted y. Geometric localization only: "
            "x ±0.5 px, y ±max(0.5, distance to furthest run centre), no confidence interval.")
    if excluded:
        payload["alpha_excluded_columns"] = excluded
        payload["uncertainties"].append("Excluded matching pixels with alpha < 255 before masking")
        if status == "answered" and len(points) < sx1-sx0:
            status = payload["status"] = "partial"
            payload["reason"] = "incomplete_scan_after_alpha_exclusion"
    if masks:
        payload["mask_clipped_columns"] = clipped
    for key in ("fig_id", "series_id"):
        value = request.get(key)
        if isinstance(value, str) and value.strip():
            payload[key] = value
    if continuous:
        # Half-open ranges index points, gaps are in original image columns.
        slices, gaps = [], []
        for i, point in enumerate(out_points):
            x = int(point["x_pixel"])
            if i == 0 or x != previous + 1:
                if i:
                    gaps.append([previous + 1, x])
                slices.append([i, i + 1])
            else:
                slices[-1][1] = i + 1
            previous = x
        payload.update(point_slices=slices, internal_gap_ranges=gaps)
        if gaps and status == "answered":
            status = payload["status"] = "partial"
            payload["reason"] = "internal_gap"
    if outside:
        payload["bbox_out_of_bounds"] = outside
        if out_points:
            status = payload["status"] = "partial"
        payload["reason"] = "bbox_out_of_bounds" + (": " + payload["reason"] if payload["reason"] else "")
    return payload, status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    case_id = "not_reported"
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        if isinstance(request, dict) and isinstance(request.get("case_id"), str):
            case_id = request["case_id"]
        payload, status = trace(request, args.request)
        code = 0 if status == "answered" else 2
    except (TraceRefusal, ValueError, OSError, TypeError) as exc:
        payload = refusal_payload(case_id, exc)
        status = "insufficient_evidence"
        code = 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "curve_trace.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    print(json.dumps({"status": payload["status"], "points": len(payload["points"]),
                      "ambiguous_columns": len(payload["ambiguous_columns"])},
                     ensure_ascii=False))
    sys.exit(code)


if __name__ == "__main__":
    main()
