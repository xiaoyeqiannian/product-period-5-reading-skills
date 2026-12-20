#!/usr/bin/env python3
"""Extract stacked-bar segment pixel boundaries from a raster image.

Reads a JSON request with:
  image              path to the image (relative paths resolve next to the
                     request file first)
  plot_bbox          integer half-open [x_min, y_min, x_max, y_max] inset box
                     that excludes spines/ticks/legend frames; bars must not
                     touch its edges
  baseline_pixel     integer y row coordinate; the lowest coloured bar row
                     must be baseline_pixel - 1 and no bar pixel may lie at
                     or below baseline_pixel
  series_colors      >= 2 distinct RGB triples [[r,g,b], ...] observed from
                     the legend/probe main colours (bottom-to-top order is not
                     required; the measured order is reported)
  color_tolerance    optional matching tolerance (default 24)
  fig_id/series_id   optional passthrough identifiers

For every bar column group sitting on `baseline_pixel - 1`, the script scans
upward from the baseline row and records the contiguous runs of declared
series colours.  Bar columns must all share identical segment boundaries;
bars must contain every declared series exactly once, with no undeclared
colour, gap, transparency or bbox-edge contact.  Segment boundaries use the
coordinate convention needed by stack.py: `top_pixel` is the first coloured
row index and `bottom_pixel = last_coloured_row + 1`, so adjacent segments
share a boundary and `contribution = value(top_pixel) - value(bottom_pixel)`.
`first_row`/`last_row` keep the inclusive coloured rows as well.

Output status/exit code:
  0  answered: every bar contains all declared series with clean geometry.
  2  partial (valid bars kept, refused bars/cases listed) or
     insufficient_evidence (no valid bar or invalid request).

Pixel geometry only: axis calibration and numeric contributions stay in
calibrate.py / stack.py / autoscale.py.  This module never guesses colour
identities or boundaries for missing/ambiguous segments.
"""
import argparse
import json
import math
from collections import Counter
from math import dist
from pathlib import Path

from PIL import Image

UNCERTAINTIES = [
    "Segments are pixel-colour runs from the declared series_colors inside "
    "plot_bbox; anti-aliasing, colour remapping or overlapping markers can "
    "shift colours beyond color_tolerance and are refused rather than "
    "inferred.",
    "plot_bbox, baseline_pixel and series_colors must come from the observed "
    "figure (e.g. pixel_probe.py); a wrong baseline or bbox is not corrected "
    "here.",
    "Segments with the same colour separated by background or adjacent "
    "bars of the same colour without a pixel gap cannot be distinguished and "
    "are refused as ambiguous.",
]


class StackRefusal(ValueError):
    pass


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_bbox(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or not all(is_int(v) for v in value)):
        raise StackRefusal("plot_bbox must be four integers [x_min,y_min,x_max,y_max]")
    l, t, r, b = [int(v) for v in value]
    if not (0 <= l < r and 0 <= t < b):
        raise StackRefusal("plot_bbox must satisfy 0<=x_min<x_max and 0<=y_min<y_max")
    return l, t, r, b


def parse_baseline(value, y0, y1):
    if not is_int(value):
        raise StackRefusal("baseline_pixel must be an integer")
    if not (y0 < value <= y1):
        raise StackRefusal("baseline_pixel must satisfy y_min < baseline_pixel <= y_max")
    return value


def parse_color(value, name):
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or not all(is_int(v) and 0 <= v <= 255 for v in value)):
        raise StackRefusal(f"{name} must be an RGB triple of integers 0..255")
    return tuple(int(v) for v in value)


def parse_colors(value, tol):
    if not isinstance(value, list) or len(value) < 2:
        raise StackRefusal("series_colors must list at least two RGB triples")
    colors = []
    for index, item in enumerate(value):
        colors.append(parse_color(item, f"series_colors[{index}]"))
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            if dist(colors[i], colors[j]) <= max(1.0, tol):
                raise StackRefusal(
                    "series_colors are equal or within color_tolerance and "
                    "cannot be separated")
    return colors


def parse_tolerance(value):
    if value is None:
        return 24.0
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0):
        raise StackRefusal("color_tolerance must be a positive finite number")
    return float(value)


def resolve_image(raw, request_path):
    if not isinstance(raw, str) or not raw.strip():
        raise StackRefusal("image must be a non-empty path string")
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = Path(request_path).resolve().parent / path
    return candidate if candidate.exists() else path


def classify_pixel(px, colors, tol):
    """Return ('color', index), ('background', None), ('transparent', None),
    or ('other', rgb)."""
    r, g, b, a = px
    if a != 255:
        return "transparent", None
    best = None
    for index, color in enumerate(colors):
        d = dist((r, g, b), color)
        if d <= tol and (best is None or d < best[0]):
            best = (d, index)
    if best is not None:
        return "color", best[1]
    return "other", (r, g, b)


def resolve_inner_baseline(image_path, plot_bbox, box, series_colors,
                           color_tolerance=None):
    """Return the innermost baseline row for integer-scaled / thick-spine plots.

    The probe reports spine geometry as a weighted centre (or the outer span
    of a thick spine).  For nearest-neighbour upscaled or multi-pixel spines
    the bar bottom rests on the *inner* edge of the bottom spine band (or on
    the top row of the bottom tick marks when no bottom spine is drawn), not
    on the rounded/outer centre.  This helper locates that geometric edge.
    It never relaxes the bar-on-baseline check: extraction still requires a
    declared colour at baseline_pixel - 1, so genuinely detached bars remain
    refused.  Native 1-px fixtures return the probe baseline unchanged.
    """
    try:
        with Image.open(image_path) as handle:
            handle.load()
            image = handle.convert("RGBA")
    except Exception:
        return box[3]
    width, height = image.size
    pixels = image.load()
    l, t, r, b = [int(v) for v in box]
    l, r = max(0, min(width, l)), max(0, min(width, r))
    t, b = max(0, min(height, t)), max(0, min(height, b))
    old = int(box[3])
    if not (l < r and t < b):
        return old
    try:
        tol = parse_tolerance(color_tolerance)
        colors = parse_colors(series_colors, tol)
    except StackRefusal:
        return old

    def axis_like(x, y):
        r_, g_, b_, a_ = pixels[x, y]
        if a_ != 255:
            return False
        hi = max(r_, g_, b_)
        lo = min(r_, g_, b_)
        return hi <= 160 and hi - lo <= 24

    def dark_fraction(y):
        return sum(1 for x in range(l, r) if axis_like(x, y)) / float(r - l)

    def last_color_row():
        for yy in range(min(height - 1, old), t - 1, -1):
            for x in range(l, r):
                kind, _ = classify_pixel(pixels[x, yy], colors, tol)
                if kind == "color":
                    return yy
        return None

    # 1) Contiguous dark bottom spine band ending at/around the probe bottom.
    start = min(height - 1, b)
    top = None
    y = start
    while y >= t and dark_fraction(y) >= 0.5:
        top = y
        y -= 1
    if top is not None:
        if top == old:
            return old
        if t <= top < old:
            last = last_color_row()
            if last is not None and top > last:
                return top
        return old

    # 2) No bottom spine: the top row of the bottom tick marks (vertical dark
    #    runs starting below the lowest coloured bar row).
    last = last_color_row()
    if last is None:
        return old
    limit = min(height - 2, old, b)
    for yy in range(last + 1, limit + 1):
        if yy - 1 < 0:
            continue
        for x in range(l, r):
            if (axis_like(x, yy) and axis_like(x, yy + 1)
                    and not axis_like(x, yy - 1)):
                return yy if yy <= old else old
    return old


def extract(request, request_path):
    if not isinstance(request, dict):
        raise StackRefusal("request must be a JSON object")
    image_path = resolve_image(request.get("image"), request_path)
    try:
        im = Image.open(image_path)
        im.load()
    except OSError as exc:
        raise StackRefusal(f"image_unreadable: {exc}")
    image = im.convert("RGBA")
    width, height = image.size
    l, t, r, b = parse_bbox(request.get("plot_bbox"))
    if r > width or b > height:
        raise StackRefusal("plot_bbox outside image")
    baseline = parse_baseline(request.get("baseline_pixel"), t, b)
    tol = parse_tolerance(request.get("color_tolerance"))
    colors = parse_colors(request.get("series_colors"), tol)
    pixels = image.load()

    # Background is the most frequent opaque colour inside the bbox.
    counts = Counter()
    opaque_count = 0
    for y in range(t, b):
        for x in range(l, r):
            px = pixels[x, y]
            if px[3] == 255:
                counts[px[:3]] += 1
                opaque_count += 1
    if opaque_count == 0:
        raise StackRefusal("no_opaque_pixels_in_plot_bbox")
    background = counts.most_common(1)[0][0]
    bg_tol = max(tol, 24.0)

    def pixel_kind(x, y):
        r_, g_, b_, a_ = pixels[x, y]
        if a_ != 255:
            return "transparent", None
        rgb = (r_, g_, b_)
        if dist(rgb, background) <= bg_tol:
            return "background", None
        return classify_pixel((r_, g_, b_, a_), colors, tol)

    # Any declared colour at/below the baseline means the baseline is wrong
    # (bar extends through it) or a bar is not resting on the baseline.
    for y in range(baseline, b):
        for x in range(l, r):
            kind, idx = pixel_kind(x, y)
            if kind == "color":
                raise StackRefusal("extends_to_or_below_baseline")

    # Candidate bar columns: declared colour at baseline - 1.
    row = baseline - 1
    active = []
    for x in range(l, r):
        kind, idx = pixel_kind(x, row)
        active.append(kind == "color")
    groups = []
    for x in range(l, r):
        if active[x - l]:
            if groups and x == groups[-1][-1] + 1:
                groups[-1].append(x)
            else:
                groups.append([x])

    # If nothing touches the baseline, report whether declared colours exist
    # inside the bbox at all (misaligned baseline vs empty plot).
    if not groups:
        any_declared = any(
            pixel_kind(x, y)[0] == "color"
            for y in range(t, b) for x in range(l, r))
        if any_declared:
            raise StackRefusal("not_on_baseline")
        raise StackRefusal("no_bar_pixels_on_baseline")

    # Collect declared-colour connected components inside the bbox to find
    # disconnected fragments (legend patches vs floating gap segments).
    declared_mask = set()
    for y in range(t, b):
        for x in range(l, r):
            if pixel_kind(x, y)[0] == "color":
                declared_mask.add((x, y))
    components = []
    remaining = set(declared_mask)
    while remaining:
        start = remaining.pop()
        stack = [start]
        comp = {start}
        while stack:
            cx, cy = stack.pop()
            for u, v in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                if (u, v) in remaining:
                    remaining.remove((u, v))
                    comp.add((u, v))
                    stack.append((u, v))
        xs = [p[0] for p in comp]
        ys = [p[1] for p in comp]
        components.append({
            "pixels": comp,
            "bbox": [min(xs), min(ys), max(xs) + 1, max(ys) + 1],
            "touches_baseline": any(y == row for _, y in comp),
        })
    floating = [c for c in components if not c["touches_baseline"]]

    bars = []
    refused = []
    ignored_components = []
    bar_spans = []

    # Floating fragments: a wide fragment aligned with a candidate bar span
    # is a gap segment (refuse that bar without guessing boundaries); small
    # fragments are reported as ignored legend/annotation candidates and
    # never become segments.
    gap_groups = {}
    for comp_index, comp in enumerate(floating):
        bx0, by0, bx1, by1 = comp["bbox"]
        comp_width = bx1 - bx0
        matched = None
        for g_index, group in enumerate(groups):
            gx0, gx1 = group[0], group[-1] + 1
            overlap = max(0, min(bx1, gx1) - max(bx0, gx0))
            group_width = gx1 - gx0
            if overlap > 0 and overlap >= 0.5 * comp_width and comp_width >= 0.5 * group_width:
                matched = g_index
                break
        if matched is not None:
            gap_groups[matched] = {
                "bbox": [bx0, by0, bx1, by1],
                "component_index": comp_index,
            }
        else:
            ignored_components.append({
                "bbox": [bx0, by0, bx1, by1],
                "pixel_count": len(comp["pixels"]),
                "reason": "disconnected_component_likely_legend_or_annotation",
            })

    for g_index, group in enumerate(groups):
        x0, x1 = group[0], group[-1]
        bbox = [x0, None, x1 + 1, None]
        if g_index in gap_groups:
            comp_bottom = gap_groups[g_index]["bbox"][3]
            has_transparent = any(
                pixels[x, y][3] != 255
                for x in group
                for y in range(comp_bottom, baseline))
            refused.append({
                "reason": ("transparent_pixel_in_bar" if has_transparent
                           else "gap_between_segments"),
                "bbox": gap_groups[g_index]["bbox"],
                "bar_columns": [x0, x1 + 1],
            })
            continue
        reason = None
        segments_by_column = []
        if x0 <= l or x1 >= r - 1:
            reason = "clipped_at_plot_bbox"
        if reason is None:
            for x in group:
                runs = []
                y = row
                current = None
                start_row = None
                seen = set()
                while y >= t:
                    kind, idx = pixel_kind(x, y)
                    if kind == "color":
                        if current == idx:
                            pass
                        else:
                            if current is not None:
                                runs.append((current, y + 1, start_row + 1))
                            if idx in seen:
                                reason = "same_color_repeated_segment"
                                break
                            seen.add(idx)
                            current = idx
                            start_row = y
                    elif kind == "background":
                        if current is not None:
                            runs.append((current, y + 1, start_row + 1))
                            current = None
                        break
                    elif kind == "transparent":
                        reason = "transparent_pixel_in_bar"
                        break
                    else:
                        # Opaque pixel that is neither background nor a
                        # declared series colour: undeclared colour / text /
                        # mixed anti-aliased colour inside the bar column.
                        reason = "undeclared_color_in_bar"
                        break
                    y -= 1
                if reason is not None:
                    break
                if current is not None:
                    runs.append((current, t, start_row + 1))
                if not runs:
                    reason = "empty_bar_column"
                    break
                first_top = min(run[1] for run in runs)
                if first_top <= t:
                    reason = "clipped_at_plot_bbox"
                    break
                present = {run[0] for run in runs}
                if present != set(range(len(colors))):
                    reason = "missing_declared_series"
                    break
                segments_by_column.append(runs)
        if reason is None:
            first = segments_by_column[0]
            if any(runs != first for runs in segments_by_column[1:]):
                reason = "non_rectangular_or_inconsistent_segments"
        if reason is not None:
            refused.append({"reason": reason,
                            "bbox": [x0, t, x1 + 1, baseline],
                            "column_count": len(group)})
            continue
        segments = []
        for index, (color_index, top_row, bottom_row) in enumerate(first):
            segments.append({
                "id": f"bar{len(bars) + 1}-seg{index + 1}",
                "series_index": color_index,
                "series_color": list(colors[color_index]),
                "top_pixel": float(top_row),
                "bottom_pixel": float(bottom_row),
                "first_row": top_row,
                "last_row": bottom_row - 1,
                "height_pixels": bottom_row - top_row,
            })
        top_pixel = min(seg["top_pixel"] for seg in segments)
        bottom_pixel = max(seg["bottom_pixel"] for seg in segments)
        bar = {
            "id": f"bar{len(bars) + 1}",
            "x_left_pixel": float(x0),
            "x_right_pixel": float(x1),
            "width_pixels": x1 - x0 + 1,
            "center_x_pixel": (x0 + x1) / 2.0,
            "top_pixel": top_pixel,
            "bottom_pixel": bottom_pixel,
            "height_pixels": int(bottom_pixel - top_pixel),
            "x_pixel_uncertainty": 0.5,
            "y_pixel_uncertainty": 0.5,
            "stack_order_bottom_to_top": [seg["series_index"] for seg in segments],
            "segments": segments,
        }
        bars.append(bar)
        bar_spans.append((x0, x1 + 1))

    # Renumber bars/segments deterministically.
    bars.sort(key=lambda item: (item["center_x_pixel"], item["top_pixel"]))
    for b_index, bar in enumerate(bars, 1):
        bar["id"] = f"bar{b_index}"
        for s_index, seg in enumerate(bar["segments"], 1):
            seg["id"] = f"bar{b_index}-seg{s_index}"

    # All bars must share the same bottom-to-top series order.
    orders = {tuple(bar["stack_order_bottom_to_top"]) for bar in bars}
    order_conflict = len(orders) > 1
    if order_conflict:
        for bar in bars:
            refused.append({"reason": "inconsistent_stack_order",
                            "bbox": [int(bar["x_left_pixel"]),
                                     int(bar["top_pixel"]),
                                     int(bar["x_right_pixel"]) + 1,
                                     baseline],
                            "bar_id": bar["id"]})
        bars = []

    # Declared series colours that never appear in accepted bars.
    present_colors = set()
    for bar in bars:
        for seg in bar["segments"]:
            present_colors.add(seg["series_index"])
    missing_series = [index for index in range(len(colors))
                      if index not in present_colors]

    if not bars:
        status = "insufficient_evidence"
        if not refused:
            refused.append({"reason": "no_valid_stacked_bar", "bbox": None})
    elif refused or missing_series:
        status = "partial"
    else:
        status = "answered"

    out = {
        "status": status,
        "image_size": [width, height],
        "plot_bbox": [l, t, r, b],
        "baseline_pixel": baseline,
        "series_colors": [list(c) for c in colors],
        "background": list(background),
        "coordinate_system": (
            "zero-based image pixel indices; x increases right, y increases "
            "down; segment top_pixel is the first coloured row and "
            "bottom_pixel is last coloured row + 1 (stack.py boundary "
            "convention)"
        ),
        "bars": bars,
        "refused": refused,
        "missing_series": missing_series,
        "ignored_components": ignored_components,
        "uncertainties": list(UNCERTAINTIES),
    }
    for key in ("fig_id", "series_id"):
        if key in request:
            out[key] = request[key]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    try:
        raw = args.request.read_text(encoding="utf-8")
        request = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        payload = {"status": "insufficient_evidence",
                   "reason": f"request_json_invalid: {exc}"}
    else:
        try:
            payload = extract(request, args.request)
        except (StackRefusal, ValueError, TypeError, KeyError, OSError) as exc:
            payload = {"status": "insufficient_evidence", "reason": str(exc)}
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    if args.output_dir is not None:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "stacked_bars.json").write_text(
            text + "\n", encoding="utf-8")
    print(text)
    raise SystemExit(0 if payload.get("status") == "answered" else 2)


if __name__ == "__main__":
    main()
