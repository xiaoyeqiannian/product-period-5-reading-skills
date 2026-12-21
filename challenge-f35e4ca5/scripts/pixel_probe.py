#!/usr/bin/env python3
"""Measure chart axis geometry from image pixels.

Reads a JSON request with `image` (path) and optional half-open `roi`
`[x_min, y_min, x_max, y_max)` (default: whole image).  Detects long,
achromatic dark lines as axis-spine candidates, short perpendicular dark runs
attached to those spines as tick marks (classified major/minor by length;
`tick_direction="in"` scans short runs inward from the inner spine edge for
inward-pointing ticks, default "out" is unchanged), the most frequent opaque
foreground colours, and a plot-area candidate derived
from the outer spine lines.  Every coordinate is a zero-based image pixel
index (pixel (x, y) centre is (x, y), x increases right, y increases down);
`plot_bbox` is the spine-centre rectangle `[left, top, right, bottom]` in those
coordinates, not an inset interior region.

This module is pure pixel geometry: it never reads tick labels, maps pixels
to data values, or infers series identity.  Optionally, `labels` maps a side
(`left`/`right`/`top`/`bottom`) to its label strings in ascending pixel order;
each list must match the detected major-tick count exactly, and the output
then includes `labeled_ticks` (`[{pixel, label}]`) ready for `autoscale.py`.
Label counts that disagree with the measured major ticks, a side without
ticks, empty/non-string labels, invalid sides, or a non-answered probe are
refused with exit 2 and no partial mapping.  Requires Pillow; everything else
is Python 3 standard library.

Status/exit codes:
  0  answered: axis lines, plot bbox and at least one tick were measured.
  2  partial / insufficient_evidence: incomplete geometry or invalid input.
     - no axis-spine candidates -> insufficient_evidence (blank/photo/no-axis)
     - axis lines but no derivable plot bbox -> partial
     - axes but no ticks measured -> partial
Never fabricates ticks or values for invalid/blank/no-axis inputs.
"""
import argparse
import json
import math
from collections import Counter
from pathlib import Path


class ProbeRefusal(ValueError):
    pass


UNCERTAINTIES = [
    "Heuristic pixel geometry only: axis spines are long achromatic dark lines "
    "and ticks are short perpendicular dark runs attached to them; coloured "
    "curves, photographs, grids, legend frames or nearby text may be missed or "
    "misclassified.  No tick label, axis type or data value is inferred.",
    "Positions are zero-based image pixel indices with pixel centres at integer "
    "coordinates; anti-aliasing and line width can shift the weighted centre by "
    "a fraction of a pixel.  plot_bbox is the detected spine-centre rectangle "
    "[left, top, right, bottom]; it is not inset to exclude the spines.",
    "Major/minor tick classification uses the measured outward run length: when "
    "lengths span at least two pixels the midpoint of min/max separates major "
    "(longer) from minor (shorter); otherwise all detected ticks are reported as "
    "major.  tick_major_min_length overrides this if supplied.",
]


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_number(value, name, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProbeRefusal(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ProbeRefusal(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise ProbeRefusal(f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ProbeRefusal(f"{name} must be <= {maximum}")
    return number


def parse_int(value, name, minimum=None, maximum=None):
    if not is_int(value):
        raise ProbeRefusal(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise ProbeRefusal(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ProbeRefusal(f"{name} must be <= {maximum}")
    return value


def parse_roi(value, width, height):
    if value is None:
        return [0, 0, width, height]
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or not all(is_int(v) for v in value)):
        raise ProbeRefusal("roi must be four integers [x_min,y_min,x_max,y_max]")
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ProbeRefusal("roi must be inside the image with x_min<x_max and y_min<y_max")
    return [int(x0), int(y0), int(x1), int(y1)]


def resolve_image(raw, request_path):
    if not isinstance(raw, str) or not raw.strip():
        raise ProbeRefusal("image must be a non-empty path string")
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = Path(request_path).resolve().parent / path
    return candidate if candidate.exists() else path


def longest_run(indices, max_gap=1):
    """Return [first, last] of the longest run allowing gaps <= max_gap."""
    if not indices:
        return None
    best = [indices[0], indices[0]]
    start = indices[0]
    prev = indices[0]
    for item in indices[1:]:
        if item - prev <= max_gap + 1:
            prev = item
            continue
        if prev - start > best[1] - best[0]:
            best = [start, prev]
        start = item
        prev = item
    if prev - start > best[1] - best[0]:
        best = [start, prev]
    return best


def find_lines(mask, weight, roi_w, roi_h, orientation, min_fraction):
    """Find long line candidates along columns (vertical) or rows (horizontal)."""
    counts = [0] * roi_w
    weights = [0.0] * roi_w
    rows = [0] * roi_h
    row_weights = [0.0] * roi_h
    for y in range(roi_h):
        row = mask[y]
        wrow = weight[y]
        for x in range(roi_w):
            if row[x]:
                counts[x] += 1
                weights[x] += wrow[x]
                rows[y] += 1
                row_weights[y] += wrow[x]
    if orientation == "vertical":
        extent = roi_h
        min_count = max(10, int(math.ceil(min_fraction * extent)))
        active = [x for x in range(roi_w) if counts[x] >= min_count]
        groups = []
        for index in active:
            if groups and index == groups[-1][-1] + 1:
                groups[-1].append(index)
            else:
                groups.append([index])
        lines = []
        for group in groups:
            indices = [y for y in range(roi_h)
                       if any(mask[y][col] for col in group)]
            span = longest_run(indices)
            if span is None:
                continue
            total_weight = sum(weights[col] for col in group)
            if total_weight <= 0:
                continue
            position = sum(col * weights[col] for col in group) / total_weight
            active_rows = sum(1 for y in range(span[0], span[1] + 1)
                              if any(mask[y][col] for col in group))
            lines.append({
                "position": position,
                "span": [float(span[0]), float(span[1])],
                "pixel_count": sum(counts[col] for col in group),
                "coverage": round(active_rows / max(1, span[1] - span[0] + 1), 4),
                "edge": [group[0], group[-1]],
            })
        lines.sort(key=lambda item: (item["position"], item["edge"]))
        return lines
    extent = roi_w
    min_count = max(10, int(math.ceil(min_fraction * extent)))
    active = [y for y in range(roi_h) if rows[y] >= min_count]
    groups = []
    for index in active:
        if groups and index == groups[-1][-1] + 1:
            groups[-1].append(index)
        else:
            groups.append([index])
    lines = []
    for group in groups:
        indices = [x for x in range(roi_w)
                   if any(mask[y][x] for y in group)]
        span = longest_run(indices)
        if span is None:
            continue
        total_weight = sum(row_weights[row] for row in group)
        if total_weight <= 0:
            continue
        position = sum(row * row_weights[row] for row in group) / total_weight
        active_cols = sum(1 for x in range(span[0], span[1] + 1)
                          if any(mask[y][x] for y in group))
        lines.append({
            "position": position,
            "span": [float(span[0]), float(span[1])],
            "pixel_count": sum(rows[row] for row in group),
            "coverage": round(active_cols / max(1, span[1] - span[0] + 1), 4),
            "edge": [group[0], group[-1]],
        })
    lines.sort(key=lambda item: (item["position"], item["edge"]))
    return lines


def scan_vertical_ticks(line, side, mask, roi_w, roi_h, max_len, min_len,
                        context=None, inward=False, span_limit=None, line_totals=None):
    edge = line["edge"]
    if inward:
        start_x = edge[1] + 1 if side == "left" else edge[0] - 1
        step = 1 if side == "left" else -1
    else:
        start_x = edge[0] - 1 if side == "left" else edge[1] + 1
        step = -1 if side == "left" else 1
    y0 = int(round(line["span"][0]))
    y1 = int(round(line["span"][1]))
    hits = []
    for y in range(max(0, y0), min(roi_h - 1, y1) + 1):
        length = 0
        for offset in range(max_len):
            x = start_x + step * offset
            if x < 0 or x >= roi_w or not mask[y][x]:
                break
            length += 1
        # Require a visible end, including one look-ahead beyond max_len.
        end = start_x + step * length
        outside = not 0 <= end < roi_w
        if outside:
            if not length or context is None:
                continue
            while length < max_len and context(end, y) is True:
                length += 1
                end += step
            if context(end, y) is not False:
                continue
        elif mask[y][end]:
            continue
        if inward and span_limit is not None and length >= span_limit:
            continue
        if inward and line_totals is not None:
            total = line_totals[y]
            if total > max(2 * length + 4, length + 8):
                continue
        if length >= min_len:
            hits.append((y, length, outside))
    return group_ticks(hits)


def scan_horizontal_ticks(line, side, mask, roi_w, roi_h, max_len, min_len,
                          context=None, inward=False, span_limit=None, line_totals=None):
    edge = line["edge"]
    if inward:
        start_y = edge[1] + 1 if side == "top" else edge[0] - 1
        step = 1 if side == "top" else -1
    else:
        start_y = edge[0] - 1 if side == "top" else edge[1] + 1
        step = -1 if side == "top" else 1
    x0 = int(round(line["span"][0]))
    x1 = int(round(line["span"][1]))
    hits = []
    for x in range(max(0, x0), min(roi_w - 1, x1) + 1):
        length = 0
        for offset in range(max_len):
            y = start_y + step * offset
            if y < 0 or y >= roi_h or not mask[y][x]:
                break
            length += 1
        # Require a visible end, including one look-ahead beyond max_len.
        end = start_y + step * length
        outside = not 0 <= end < roi_h
        if outside:
            if not length or context is None:
                continue
            while length < max_len and context(x, end) is True:
                length += 1
                end += step
            if context(x, end) is not False:
                continue
        elif mask[end][x]:
            continue
        if inward and span_limit is not None and length >= span_limit:
            continue
        if inward and line_totals is not None:
            total = line_totals[x]
            if total > max(2 * length + 4, length + 8):
                continue
        if length >= min_len:
            hits.append((x, length, outside))
    return group_ticks(hits)


def group_ticks(hits):
    groups = []
    for index, length, outside in hits:
        if groups and index == groups[-1][-1][0] + 1:
            groups[-1].append((index, length, outside))
        else:
            groups.append([(index, length, outside)])
    ticks = []
    for group in groups:
        weight = sum(item[1] for item in group)
        position = sum(item[0] * item[1] for item in group) / weight
        ticks.append({
            "position": round(position, 3),
            "length_pixels": max(item[1] for item in group),
        })
        if any(item[2] for item in group):
            ticks[-1]["endpoint_source"] = "original_image"
    ticks.sort(key=lambda item: item["position"])
    return ticks


def classify_ticks(ticks, major_min_length=None):
    if not ticks:
        return {"major": [], "minor": []}
    if major_min_length is not None:
        major = [t for t in ticks if t["length_pixels"] >= major_min_length]
        minor = [t for t in ticks if t["length_pixels"] < major_min_length]
        return {"major": major, "minor": minor}
    lengths = [t["length_pixels"] for t in ticks]
    low, high = min(lengths), max(lengths)
    if high - low < 2:
        return {"major": ticks, "minor": []}
    cutoff = (low + high) / 2.0
    major = [t for t in ticks if t["length_pixels"] > cutoff]
    minor = [t for t in ticks if t["length_pixels"] <= cutoff]
    if not major:
        return {"major": ticks, "minor": []}
    return {"major": major, "minor": minor}


LABEL_SIDES = ("left", "right", "top", "bottom")


def parse_labels(value):
    if not isinstance(value, dict) or not value:
        raise ProbeRefusal("labels must be a non-empty object keyed by side")
    parsed = {}
    for side, labels in value.items():
        if side not in LABEL_SIDES:
            raise ProbeRefusal(f"labels has invalid side: {side!r}")
        if not isinstance(labels, list) or not labels:
            raise ProbeRefusal(f"labels[{side}] must be a non-empty list of strings")
        items = []
        for index, label in enumerate(labels):
            if not isinstance(label, str) or not label.strip():
                raise ProbeRefusal(
                    f"labels[{side}][{index}] must be a non-empty string")
            items.append(label)
        parsed[side] = items
    return parsed


def analyze(request, request_path):
    from PIL import Image

    if not isinstance(request, dict):
        raise ProbeRefusal("request must be a JSON object")
    labels = request.get("labels")
    if labels is not None:
        labels = parse_labels(labels)
    image_path = resolve_image(request.get("image"), request_path)
    try:
        im = Image.open(image_path)
        im.load()
    except OSError as exc:
        raise ProbeRefusal(f"image_unreadable: {exc}")
    image = im.convert("RGBA")
    width, height = image.size
    roi = parse_roi(request.get("roi"), width, height)
    dark_threshold = parse_number(request.get("dark_threshold", 160),
                                  "dark_threshold", 0, 255)
    neutral_tolerance = parse_number(request.get("neutral_tolerance", 24),
                                     "neutral_tolerance", 0, 255)
    background_tolerance = parse_number(request.get("background_tolerance", 24),
                                        "background_tolerance", 0, 255)
    max_colors = parse_int(request.get("max_colors", 8), "max_colors", 1, 64)
    min_spine_fraction = parse_number(
        request.get("min_spine_fraction", 0.25), "min_spine_fraction", 0.01, 1.0)
    max_tick_length = parse_int(
        request.get("max_tick_length", 20), "max_tick_length", 1, 200)
    min_tick_length = parse_int(
        request.get("min_tick_length", 2), "min_tick_length", 1, 200)
    if min_tick_length > max_tick_length:
        raise ProbeRefusal("min_tick_length must be <= max_tick_length")
    major_min_length = request.get("tick_major_min_length")
    if major_min_length is not None:
        major_min_length = parse_int(major_min_length,
                                     "tick_major_min_length", 1, 200)

    x0, y0, x1, y1 = roi
    roi_w, roi_h = x1 - x0, y1 - y0
    crop = image.crop((x0, y0, x1, y1))
    pixels = list(crop.getdata())

    opaque = [p for p in pixels if p[3] == 255]
    transparent_count = len(pixels) - len(opaque)
    if not opaque:
        raise ProbeRefusal("no_opaque_pixels")
    background_counter = Counter((p[0], p[1], p[2]) for p in opaque)
    background = sorted(background_counter.items(),
                        key=lambda item: (-item[1], item[0]))[0][0]
    bg_tol_sq = background_tolerance * background_tolerance

    use_context = request.get("tick_context", False)
    if not isinstance(use_context, bool):
        raise ProbeRefusal("tick_context must be boolean")
    tick_direction = request.get("tick_direction", "out")
    if tick_direction not in ("out", "in"):
        raise ProbeRefusal("tick_direction must be 'out' or 'in'")
    if tick_direction == "in" and use_context:
        raise ProbeRefusal("tick_context is only supported for tick_direction='out'")
    inward = tick_direction == "in"

    def outside_pixel(x, y):
        x, y = x + x0, y + y0
        if not (0 <= x < width and 0 <= y < height):
            return None
        r, g, b, a = image.getpixel((x, y))
        if a != 255:
            return None
        rgb = (r, g, b)
        return (sum((c - bg)**2 for c, bg in zip(rgb, background)) > bg_tol_sq
                and max(rgb) <= dark_threshold
                and max(rgb) - min(rgb) <= neutral_tolerance
                and 0.299*r + 0.587*g + 0.114*b <= dark_threshold)

    color_count = Counter()
    color_bbox = {}
    mask = [bytearray(roi_w) for _ in range(roi_h)]
    weight = [bytearray(roi_w) for _ in range(roi_h)]
    foreground_count = 0
    for yy in range(roi_h):
        base = yy * roi_w
        for xx in range(roi_w):
            r, g, b, a = pixels[base + xx]
            if a != 255:
                continue
            dr = r - background[0]
            dg = g - background[1]
            db = b - background[2]
            if dr * dr + dg * dg + db * db <= bg_tol_sq:
                continue
            foreground_count += 1
            key = (r, g, b)
            color_count[key] += 1
            box = color_bbox.get(key)
            if box is None:
                color_bbox[key] = [xx, yy, xx, yy]
            else:
                if xx < box[0]:
                    box[0] = xx
                if yy < box[1]:
                    box[1] = yy
                if xx > box[2]:
                    box[2] = xx
                if yy > box[3]:
                    box[3] = yy
            luminance = 0.299 * r + 0.587 * g + 0.114 * b
            if (max(r, g, b) <= dark_threshold
                    and max(r, g, b) - min(r, g, b) <= neutral_tolerance
                    and luminance <= dark_threshold):
                mask[yy][xx] = 1
                value = int(dark_threshold - luminance) + 1
                weight[yy][xx] = min(255, max(1, value))

    if foreground_count == 0:
        raise ProbeRefusal("no_foreground_pixels")

    main_colors = []
    for rgb, count in sorted(color_count.items(),
                             key=lambda item: (-item[1], item[0]))[:max_colors]:
        box = color_bbox[rgb]
        main_colors.append({
            "rgb": [rgb[0], rgb[1], rgb[2]],
            "pixel_count": count,
            "bbox": [x0 + box[0], y0 + box[1], x0 + box[2] + 1, y0 + box[3] + 1],
        })

    vertical = find_lines(mask, weight, roi_w, roi_h, "vertical", min_spine_fraction)
    horizontal = find_lines(mask, weight, roi_w, roi_h, "horizontal", min_spine_fraction)

    x_left = x_right = None
    if len(vertical) >= 2:
        x_left = vertical[0]["position"]
        x_right = vertical[-1]["position"]
    elif horizontal:
        x_left = min(line["span"][0] for line in horizontal)
        x_right = max(line["span"][1] for line in horizontal)
    y_top = y_bottom = None
    if len(horizontal) >= 2:
        y_top = horizontal[0]["position"]
        y_bottom = horizontal[-1]["position"]
    elif vertical:
        y_top = min(line["span"][0] for line in vertical)
        y_bottom = max(line["span"][1] for line in vertical)

    plot_bbox_internal = None
    bbox_reason = None
    if x_left is None or x_right is None or y_top is None or y_bottom is None:
        bbox_reason = "plot_bbox_incomplete"
    elif not (x_left < x_right and y_top < y_bottom):
        bbox_reason = "plot_bbox_invalid_extent"
    else:
        plot_bbox_internal = [x_left, y_top, x_right, y_bottom]

    ticks = {side: {"spine_position": None, "major": [], "minor": []}
             for side in ("left", "right", "top", "bottom")}

    inward_vertical_span = None
    inward_row_totals = None
    if len(vertical) >= 2:
        inner_left = vertical[0]["edge"][1] + 1
        inner_right = vertical[-1]["edge"][0] - 1
        if inner_right >= inner_left:
            inward_vertical_span = inner_right - inner_left + 1
            inward_row_totals = [
                sum(mask[y][inner_left:inner_right + 1]) for y in range(roi_h)]
    inward_horizontal_span = None
    inward_col_totals = None
    if len(horizontal) >= 2:
        inner_top = horizontal[0]["edge"][1] + 1
        inner_bottom = horizontal[-1]["edge"][0] - 1
        if inner_bottom >= inner_top:
            inward_horizontal_span = inner_bottom - inner_top + 1
            inward_col_totals = [
                sum(mask[y][x] for y in range(inner_top, inner_bottom + 1))
                for x in range(roi_w)]

    for line in vertical:
        side = None
        if x_left is not None and x_right is not None:
            if abs(line["position"] - x_left) <= 1.5:
                side = "left"
            elif abs(line["position"] - x_right) <= 1.5:
                side = "right"
        elif x_left is not None and abs(line["position"] - x_left) <= 1.5:
            side = "left"
        if side is None:
            continue
        found = scan_vertical_ticks(
            line, side, mask, roi_w, roi_h, max_tick_length, min_tick_length,
            outside_pixel if use_context else None, inward, inward_vertical_span,
            inward_row_totals if inward else None)
        if not found and ticks[side]["spine_position"] is not None:
            continue
        if found or ticks[side]["spine_position"] is None:
            ticks[side] = {
                "spine_position": round(x0 + line["position"], 3),
                **classify_ticks(found, major_min_length),
            }

    for line in horizontal:
        side = None
        if y_top is not None and y_bottom is not None:
            if abs(line["position"] - y_top) <= 1.5:
                side = "top"
            elif abs(line["position"] - y_bottom) <= 1.5:
                side = "bottom"
        elif y_top is not None and abs(line["position"] - y_top) <= 1.5:
            side = "top"
        if side is None:
            continue
        found = scan_horizontal_ticks(
            line, side, mask, roi_w, roi_h, max_tick_length, min_tick_length,
            outside_pixel if use_context else None, inward, inward_horizontal_span,
            inward_col_totals if inward else None)
        if not found and ticks[side]["spine_position"] is not None:
            continue
        if found or ticks[side]["spine_position"] is None:
            ticks[side] = {
                "spine_position": round(y0 + line["position"], 3),
                **classify_ticks(found, major_min_length),
            }

    # Convert tick positions from ROI-local to image coordinates.
    for side in ("left", "right"):
        for bucket in ("major", "minor"):
            ticks[side][bucket] = [
                {**tick, "position": round(y0 + tick["position"], 3),
                 "length_pixels": tick["length_pixels"]}
                for tick in ticks[side][bucket]
            ]
    for side in ("top", "bottom"):
        for bucket in ("major", "minor"):
            ticks[side][bucket] = [
                {**tick, "position": round(x0 + tick["position"], 3),
                 "length_pixels": tick["length_pixels"]}
                for tick in ticks[side][bucket]
            ]

    def export_lines(lines, orientation):
        exported = []
        for line in lines:
            position = line["position"] + (x0 if orientation == "vertical" else y0)
            if orientation == "vertical":
                span = [y0 + line["span"][0], y0 + line["span"][1]]
            else:
                span = [x0 + line["span"][0], x0 + line["span"][1]]
            exported.append({
                "position": round(position, 3),
                "span": span,
                "pixel_count": line["pixel_count"],
                "coverage": line["coverage"],
            })
        return exported

    axis_lines = {
        "vertical": export_lines(vertical, "vertical"),
        "horizontal": export_lines(horizontal, "horizontal"),
    }
    plot_bbox = None
    if plot_bbox_internal is not None:
        plot_bbox = [
            round(x0 + plot_bbox_internal[0], 3),
            round(y0 + plot_bbox_internal[1], 3),
            round(x0 + plot_bbox_internal[2], 3),
            round(y0 + plot_bbox_internal[3], 3),
        ]

    any_ticks = any(ticks[side]["major"] or ticks[side]["minor"]
                    for side in ticks)
    if not vertical and not horizontal:
        status = "insufficient_evidence"
        reason = "no_axis_lines_detected"
        plot_bbox = None
    elif plot_bbox is None:
        status = "partial"
        reason = bbox_reason or "plot_bbox_incomplete"
    elif not any_ticks:
        status = "partial"
        reason = "no_ticks_detected"
    else:
        status = "answered"
        reason = None

    labeled_ticks = None
    if labels is not None:
        if status != "answered":
            raise ProbeRefusal(
                f"labels require an answered probe, got {status}")
        labeled_ticks = {}
        for side in LABEL_SIDES:
            if side not in labels:
                continue
            major = ticks[side]["major"]
            supplied = labels[side]
            if len(supplied) != len(major):
                raise ProbeRefusal(
                    f"label count mismatch for side {side}: "
                    f"{len(supplied)} labels vs {len(major)} major ticks")
            labeled_ticks[side] = [
                {"pixel": tick["position"], "label": label}
                for tick, label in zip(major, supplied)
            ]

    payload = {
        "status": status,
        "image_size": [width, height],
        "roi": roi,
        "coordinate_system": (
            "zero-based image pixel indices; pixel (x,y) centre at (x,y); "
            "plot_bbox is the spine-centre rectangle [left,top,right,bottom]"
        ),
        "background": [background[0], background[1], background[2]],
        "transparent_pixel_count": transparent_count,
        "foreground_pixel_count": foreground_count,
        "main_colors": main_colors,
        "axis_lines": axis_lines,
        "ticks": {
            side: {
                "spine_position": ticks[side]["spine_position"],
                "major": ticks[side]["major"],
                "minor": ticks[side]["minor"],
            }
            for side in ("left", "right", "top", "bottom")
        },
        "plot_bbox": plot_bbox,
        "reason": reason,
        "uncertainties": list(UNCERTAINTIES),
    }
    if "tick_direction" in request:
        payload["tick_direction"] = tick_direction
        if inward:
            payload["uncertainties"].append(
                "Inward ticks are scanned from the inner spine edge into the "
                "plot; short dark neutral runs are ticks, while full-span grid "
                "lines and dark data strokes are excluded only by run length, "
                "neutrality and span heuristics."
            )
    if labeled_ticks is not None:
        payload["labeled_ticks"] = labeled_ticks
        payload["uncertainties"].append(
            "Label binding pairs major ticks in ascending pixel order with the "
            "supplied label order and never checks the rendered label text, "
            "axis type or side choice; verify labels and side against the image."
        )
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw = args.request.read_text(encoding="utf-8")
        request = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        payload = {"status": "insufficient_evidence",
                   "reason": f"request_json_invalid: {exc}"}
        code = 2
    else:
        try:
            payload = analyze(request, args.request)
        except (ProbeRefusal, ValueError, TypeError, KeyError, OSError) as exc:
            payload = {"status": "insufficient_evidence", "reason": str(exc)}
        code = 0 if payload.get("status") == "answered" else 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "pixel_probe.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    summary = {
        "status": payload.get("status"),
        "reason": payload.get("reason"),
        "plot_bbox": payload.get("plot_bbox"),
    }
    if "ticks" in payload:
        summary["tick_counts"] = {
            side: {
                "major": len(payload["ticks"][side]["major"]),
                "minor": len(payload["ticks"][side]["minor"]),
            }
            for side in ("left", "right", "top", "bottom")
        }
    if "labeled_ticks" in payload:
        summary["labeled_tick_counts"] = {
            side: len(payload["labeled_ticks"][side])
            for side in ("left", "right", "top", "bottom")
            if side in payload["labeled_ticks"]
        }
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
