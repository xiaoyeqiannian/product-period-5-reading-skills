#!/usr/bin/env python3
"""Discover chart panels from axis-frame pixels, independent of supplied boxes.

Reads a JSON request `{image, roi?, min_panel_px?, labels?}`.  Unlike
`panel_scope.py`, which validates organizer/user-supplied panel bboxes and
converts points to panel-local coordinates, this module finds panel frames
from the image pixels themselves: long dark neutral axis-spine segments are
paired into closed four-sided frames (or open three-sided / two-sided frames
that carry attached tick marks), then ordered row-major.

Every coordinate is zero-based image pixel indices (pixel (x, y) centre is
(x, y), x right, y down).  For each panel:

* `plot_bbox` is `[left, top, right, bottom]` in full-image spine-centre
  coordinates (floats), also when a non-zero `roi` was used.  It is the same
  convention as `pixel_probe.py`'s `plot_bbox`;
* `scope_bbox` is `[x_min, y_min, x_max, y_max]`, a half-open integer pixel
  rectangle strictly inside the spines suitable for `panel_scope.py` point
  membership.  It is never equal to the float `plot_bbox` and must not be
  used for axis calibration.

Panel ids/index/order are pixel reading order only: they do not prove which
printed panel letter, title, axis text or caption belongs to a panel.  If
`labels` is supplied it must be a non-empty list of non-empty strings whose
length equals the number of detected panels; labels are then attached
positionally in reading order and are not checked against rendered text.

Status/exit codes:
  0  answered: at least one panel frame found and all optional labels bound.
  2  insufficient_evidence: invalid request/image/roi/min_panel_px/labels
     shape, blank/photo/no-axis/short-axis image, overlapping or nested
     frames, cropped frame touching the ROI boundary, or label count mismatch.
     Never emits partial panels (`panels` is []).
"""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path


class PanelRefusal(ValueError):
    pass


ALLOWED_KEYS = {"image", "roi", "min_panel_px", "labels"}
SIDES = ("left", "right", "top", "bottom")
TOL_POS = 1.5
CORNER_EXT = 12.0
MIN_COVERAGE = 0.8
DEDUP_TOL = 1.0
OVERLAP_TOL = 1.0
ROI_EDGE_MARGIN = 1.5

UNCERTAINTIES = [
    "Heuristic pixel geometry only: panel frames are long dark neutral "
    "axis-spine segments (same dark/neutral/background thresholds as "
    "pixel_probe.py); coloured data, pale or grid-style lines, photographs, "
    "text, legends and anti-aliased edges may be missed or misclassified.",
    "plot_bbox is the float spine-centre rectangle [left, top, right, bottom] "
    "in full-image pixel coordinates restored from any non-zero roi; it is not "
    "inset to exclude spines.  scope_bbox is a derived half-open integer range "
    "[x_min, y_min, x_max, y_max) strictly inside the spines for panel_scope.py "
    "point ownership only; never substitute one for the other or calibrate "
    "with scope_bbox.",
    "A frame side that coincides with the roi/image boundary is refused as "
    "possibly cropped; panels outside the requested roi are not discovered.  "
    "Adjacent panels may share a frame edge, but any positive-area overlap "
    "(including nested frames) refuses the whole request.",
    "Open three-sided or two-sided frames are accepted only when at least one "
    "attached tick mark is measured on a spine of that frame; incomplete "
    "frames without tick evidence are refused.",
    "Panel id/index/order is row-major pixel reading order only and does not "
    "prove which printed panel letter, title, legend or caption belongs to a "
    "panel.  Optional labels are bound positionally by count and are never "
    "checked against rendered text; numbering does not establish text ownership.",
    "Anti-aliasing, line width and tick marks can shift a spine centre by "
    "about 1 pixel; frame edges within 1 px of a manual expectation are the "
    "expected tolerance, not a guarantee.",
]


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_int(value, name, minimum=None, maximum=None):
    if not is_int(value):
        raise PanelRefusal(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise PanelRefusal(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise PanelRefusal(f"{name} must be <= {maximum}")
    return value


def parse_roi(value, width, height):
    if value is None:
        return [0, 0, width, height]
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or not all(is_int(v) for v in value)):
        raise PanelRefusal("roi must be four integers [x_min,y_min,x_max,y_max]")
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise PanelRefusal("roi must be inside the image with x_min<x_max and y_min<y_max")
    return [int(x0), int(y0), int(x1), int(y1)]


def parse_labels(value):
    if not isinstance(value, list) or not value:
        raise PanelRefusal("labels must be a non-empty list of non-empty strings")
    parsed = []
    for index, label in enumerate(value):
        if not isinstance(label, str) or not label.strip():
            raise PanelRefusal(f"labels[{index}] must be a non-empty string")
        parsed.append(label)
    return parsed


def resolve_image(raw, request_path):
    if not isinstance(raw, str) or not raw.strip():
        raise PanelRefusal("image must be a non-empty path string")
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = Path(request_path).resolve().parent / path
    return candidate if candidate.exists() else path


def build_mask(image, roi):
    x0, y0, x1, y1 = roi
    crop = image.crop((x0, y0, x1, y1))
    roi_w, roi_h = crop.size
    pixels = list(crop.getdata())
    opaque = [p for p in pixels if p[3] == 255]
    if not opaque:
        raise PanelRefusal("no_opaque_pixels")
    counts = Counter((p[0], p[1], p[2]) for p in opaque)
    background = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
    bg_tol_sq = 24 * 24
    mask = [bytearray(roi_w) for _ in range(roi_h)]
    weight = [bytearray(roi_w) for _ in range(roi_h)]
    foreground = 0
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
            foreground += 1
            luminance = 0.299 * r + 0.587 * g + 0.114 * b
            if (max(r, g, b) <= 160 and max(r, g, b) - min(r, g, b) <= 24
                    and luminance <= 160):
                mask[yy][xx] = 1
                weight[yy][xx] = min(255, max(1, int(160 - luminance) + 1))
    if foreground == 0:
        raise PanelRefusal("no_foreground_pixels")
    return mask, weight, roi_w, roi_h, background


def extract_segments(mask, weight, w, h, orientation, min_len):
    if orientation == "vertical":
        n_lines, n_along = w, h
    else:
        n_lines, n_along = h, w
    raw = []
    for p in range(n_lines):
        hits = []
        for q in range(n_along):
            if (mask[q][p] if orientation == "vertical" else mask[p][q]):
                hits.append(q)
        if not hits:
            continue
        runs = []
        for q in hits:
            if runs and q - runs[-1][-1] <= 2:
                runs[-1].append(q)
            else:
                runs.append([q])
        for run in runs:
            start, end = run[0], run[-1]
            span = end - start + 1
            if span < min_len:
                continue
            coverage = len(run) / float(span)
            if coverage < MIN_COVERAGE:
                continue
            if orientation == "vertical":
                wsum = sum(weight[q][p] for q in run)
            else:
                wsum = sum(weight[p][q] for q in run)
            raw.append(dict(line=p, start=start, end=end, weight=wsum,
                            count=len(run)))
    raw.sort(key=lambda s: (s["line"], s["start"]))
    merged = []
    for seg in raw:
        target = None
        for item in merged:
            if not (item["line_min"] - 1 <= seg["line"] <= item["line_max"] + 1):
                continue
            overlap = min(seg["end"], item["end"]) - max(seg["start"], item["start"]) + 1
            min_span = min(seg["end"] - seg["start"] + 1,
                           item["end"] - item["start"] + 1)
            if overlap >= 0.7 * min_span:
                target = item
                break
        if target is None:
            merged.append(dict(line_min=seg["line"], line_max=seg["line"],
                               start=seg["start"], end=seg["end"],
                               members=[(seg["line"], seg["weight"])],
                               count=seg["count"]))
        else:
            target["line_min"] = min(target["line_min"], seg["line"])
            target["line_max"] = max(target["line_max"], seg["line"])
            target["start"] = min(target["start"], seg["start"])
            target["end"] = max(target["end"], seg["end"])
            target["members"].append((seg["line"], seg["weight"]))
            target["count"] += seg["count"]
    segments = []
    for item in merged:
        total_weight = sum(w for _, w in item["members"] if w > 0)
        if total_weight <= 0:
            continue
        position = sum(line * weight_ for line, weight_ in item["members"]) / total_weight
        span = item["end"] - item["start"] + 1
        width_px = item["line_max"] - item["line_min"] + 1
        coverage = min(1.0, item["count"] / float(span * max(1, width_px)))
        segments.append({
            "pos": position,
            "start": item["start"],
            "end": item["end"],
            "length": span,
            "coverage": round(coverage, 4),
            "edge": [item["line_min"], item["line_max"]],
        })
    segments.sort(key=lambda s: s["pos"])
    return segments


def attached_tick_count(mask, w, h, seg, orientation,
                        max_tick_len=12, min_tick_len=2):
    hits = set()
    if orientation == "vertical":
        c0, c1 = seg["edge"]
        for y in range(max(0, seg["start"]), min(h - 1, seg["end"]) + 1):
            for start_x, step in ((c0 - 1, -1), (c1 + 1, 1)):
                run = 0
                x = start_x
                while (0 <= x < w and run < max_tick_len
                       and mask[y][x]):
                    run += 1
                    x += step
                # a run stopped by the length cap is a long line (frame side,
                # gridline, etc.), not a short tick mark
                if min_tick_len <= run < max_tick_len:
                    hits.add(y)
                    break
    else:
        r0, r1 = seg["edge"]
        for x in range(max(0, seg["start"]), min(w - 1, seg["end"]) + 1):
            for start_y, step in ((r0 - 1, -1), (r1 + 1, 1)):
                run = 0
                y = start_y
                while (0 <= y < h and run < max_tick_len
                       and mask[y][x]):
                    run += 1
                    y += step
                if min_tick_len <= run < max_tick_len:
                    hits.add(x)
                    break
    if not hits:
        return 0
    groups = []
    for q in sorted(hits):
        if groups and q - groups[-1][-1] <= 1:
            groups[-1].append(q)
        else:
            groups.append([q])
    return len(groups)


def has_ticks(mask, w, h, segs, orientation):
    return any(attached_tick_count(mask, w, h, seg, orientation) > 0
               for seg in segs)


def h_covers(h, left, right):
    return (h["start"] <= left + TOL_POS and h["end"] >= right - TOL_POS
            and left - h["start"] <= CORNER_EXT
            and h["end"] - right <= CORNER_EXT)


def v_covers(v, top, bottom):
    return (v["start"] <= top + TOL_POS and v["end"] >= bottom - TOL_POS
            and top - v["start"] <= CORNER_EXT
            and v["end"] - bottom <= CORNER_EXT)


def split_segments(segments, cutters, orientation, min_panel):
    """Split long lines at perpendicular long-line crossings.

    Adjacent panels may share a frame edge, so a top/left spine can continue
    into the neighbouring panel.  Splitting at perpendicular spine segments
    (and dropping short stubs such as outward tick extensions) recovers the
    per-panel sides while keeping unrelated long lines untouched.
    """
    out = []
    source_axis = "x" if orientation == "horizontal" else "y"
    for seg in segments:
        cuts = {int(round(seg["start"])), int(round(seg["end"]))}
        for cutter in cutters:
            if orientation == "horizontal":
                covers = (cutter["start"] - TOL_POS <= seg["pos"]
                          <= cutter["end"] + TOL_POS)
                inside = (seg["start"] - TOL_POS <= cutter["pos"]
                          <= seg["end"] + TOL_POS)
            else:
                covers = (cutter["start"] - TOL_POS <= seg["pos"]
                          <= cutter["end"] + TOL_POS)
                inside = (seg["start"] - TOL_POS <= cutter["pos"]
                          <= seg["end"] + TOL_POS)
            if covers and inside:
                cuts.add(int(round(cutter["pos"])))
        if len(cuts) <= 2:
            out.append(seg)
            continue
        ordered = sorted(cuts)
        for a, b in zip(ordered, ordered[1:]):
            if a == seg["start"] and b == seg["end"]:
                out.append(seg)
                continue
            length = b - a + 1
            if length < min_panel:
                continue
            piece = dict(seg)
            piece["start"] = a
            piece["end"] = b
            piece["length"] = length
            out.append(piece)
    # drop exact duplicates, keep order
    deduped = []
    seen = set()
    for seg in out:
        key = (round(seg["pos"], 2), seg["start"], seg["end"],
               tuple(seg.get("edge", [])))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(seg)
    deduped.sort(key=lambda s: s["pos"])
    return deduped


def discover_panels(mask, weight, roi_w, roi_h, min_panel):
    vertical0 = extract_segments(mask, weight, roi_w, roi_h, "vertical", min_panel)
    horizontal0 = extract_segments(mask, weight, roi_w, roi_h, "horizontal", min_panel)
    if not vertical0 and not horizontal0:
        raise PanelRefusal("no_axis_lines_detected")
    # a long spine clipped by the ROI/image edge means the frame is cropped,
    # even if another complete panel is also visible
    for seg in vertical0:
        if (seg["start"] <= ROI_EDGE_MARGIN
                or seg["end"] >= roi_h - 1 - ROI_EDGE_MARGIN):
            raise PanelRefusal("cropped_or_boundary_panel")
    for seg in horizontal0:
        if (seg["start"] <= ROI_EDGE_MARGIN
                or seg["end"] >= roi_w - 1 - ROI_EDGE_MARGIN):
            raise PanelRefusal("cropped_or_boundary_panel")
    vertical = split_segments(vertical0, horizontal0, "vertical", min_panel)
    horizontal = split_segments(horizontal0, vertical0, "horizontal", min_panel)
    candidates = []

    def add(left, top, right, bottom, sides):
        if right - left < min_panel or bottom - top < min_panel:
            return
        candidates.append(dict(left=float(left), top=float(top),
                               right=float(right), bottom=float(bottom),
                               sides=set(sides)))

    # 1) closed four-sided frames
    for i in range(len(vertical)):
        for j in range(i + 1, len(vertical)):
            lv, rv = vertical[i], vertical[j]
            if rv["pos"] - lv["pos"] < min_panel:
                continue
            cover_h = [h for h in horizontal if h_covers(h, lv["pos"], rv["pos"])]
            for a in range(len(cover_h)):
                for b in range(a + 1, len(cover_h)):
                    th, bh = cover_h[a], cover_h[b]
                    if bh["pos"] - th["pos"] < min_panel:
                        continue
                    if not v_covers(lv, th["pos"], bh["pos"]):
                        continue
                    if not v_covers(rv, th["pos"], bh["pos"]):
                        continue
                    add(lv["pos"], th["pos"], rv["pos"], bh["pos"],
                        ("left", "right", "top", "bottom"))

    # 2) open three-sided frames (accepted only with attached tick evidence)
    for i in range(len(vertical)):
        for j in range(i + 1, len(vertical)):
            lv, rv = vertical[i], vertical[j]
            if rv["pos"] - lv["pos"] < min_panel:
                continue
            if abs(lv["end"] - rv["end"]) > 2.0 or abs(lv["start"] - rv["start"]) > 2.0:
                continue
            bottom = (lv["end"] + rv["end"]) / 2.0
            top = (lv["start"] + rv["start"]) / 2.0
            # missing bottom: top horizontal present
            for th in horizontal:
                if not h_covers(th, lv["pos"], rv["pos"]):
                    continue
                if not (v_covers(lv, th["pos"], bottom)
                        and v_covers(rv, th["pos"], bottom)):
                    continue
                if has_ticks(mask, roi_w, roi_h, (lv, rv, th), "vertical") or \
                        has_ticks(mask, roi_w, roi_h, (th,), "horizontal"):
                    add(lv["pos"], th["pos"], rv["pos"], bottom,
                        ("left", "right", "top"))
            # missing top: bottom horizontal present
            for bh in horizontal:
                if not h_covers(bh, lv["pos"], rv["pos"]):
                    continue
                if not (v_covers(lv, top, bh["pos"])
                        and v_covers(rv, top, bh["pos"])):
                    continue
                if has_ticks(mask, roi_w, roi_h, (lv, rv, bh), "vertical") or \
                        has_ticks(mask, roi_w, roi_h, (bh,), "horizontal"):
                    add(lv["pos"], top, rv["pos"], bh["pos"],
                        ("left", "right", "bottom"))

    for i in range(len(horizontal)):
        for j in range(i + 1, len(horizontal)):
            th, bh = horizontal[i], horizontal[j]
            if bh["pos"] - th["pos"] < min_panel:
                continue
            if abs(th["start"] - bh["start"]) > 2.0 or abs(th["end"] - bh["end"]) > 2.0:
                continue
            left = (th["start"] + bh["start"]) / 2.0
            right = (th["end"] + bh["end"]) / 2.0
            # missing right: left vertical present
            for lv in vertical:
                if not v_covers(lv, th["pos"], bh["pos"]):
                    continue
                if not (h_covers(th, lv["pos"], right)
                        and h_covers(bh, lv["pos"], right)):
                    continue
                if has_ticks(mask, roi_w, roi_h, (th, bh), "horizontal") or \
                        has_ticks(mask, roi_w, roi_h, (lv,), "vertical"):
                    add(lv["pos"], th["pos"], right, bh["pos"],
                        ("left", "top", "bottom"))
            # missing left: right vertical present
            for rv in vertical:
                if not v_covers(rv, th["pos"], bh["pos"]):
                    continue
                if not (h_covers(th, left, rv["pos"])
                        and h_covers(bh, left, rv["pos"])):
                    continue
                if has_ticks(mask, roi_w, roi_h, (th, bh), "horizontal") or \
                        has_ticks(mask, roi_w, roi_h, (rv,), "vertical"):
                    add(left, th["pos"], rv["pos"], bh["pos"],
                        ("right", "top", "bottom"))

    # 3) open two-sided L frames (accepted only with attached tick evidence)
    def far_end_has_vertical(vertical_list, far_x):
        return any(abs(vv["pos"] - far_x) <= CORNER_EXT for vv in vertical_list)

    for v in vertical:
        for h in horizontal:
            # corner at bottom of vertical
            if h["pos"] - v["end"] <= TOL_POS and v["end"] - h["pos"] <= CORNER_EXT:
                left_arm = (h["start"] <= v["pos"] + TOL_POS
                            and v["pos"] - h["start"] <= CORNER_EXT
                            and h["end"] - v["pos"] >= min_panel)
                right_arm = (h["end"] >= v["pos"] - TOL_POS
                             and h["end"] - v["pos"] <= CORNER_EXT
                             and v["pos"] - h["start"] >= min_panel)
                if left_arm != right_arm:
                    top = v["start"]
                    bottom = h["pos"]
                    far_x = h["end"] if left_arm else h["start"]
                    if (bottom - top >= min_panel
                            and not far_end_has_vertical(vertical, far_x)
                            and (has_ticks(mask, roi_w, roi_h, (v,), "vertical") or has_ticks(mask, roi_w, roi_h, (h,), "horizontal"))):
                        if left_arm:
                            add(v["pos"], top, h["end"], bottom, ("left", "bottom"))
                        else:
                            add(h["start"], top, v["pos"], bottom, ("right", "bottom"))
            # corner at top of vertical
            if v["start"] - h["pos"] <= TOL_POS and h["pos"] - v["start"] <= CORNER_EXT:
                left_arm = (h["start"] <= v["pos"] + TOL_POS
                            and v["pos"] - h["start"] <= CORNER_EXT
                            and h["end"] - v["pos"] >= min_panel)
                right_arm = (h["end"] >= v["pos"] - TOL_POS
                             and h["end"] - v["pos"] <= CORNER_EXT
                             and v["pos"] - h["start"] >= min_panel)
                if left_arm != right_arm:
                    top = h["pos"]
                    bottom = v["end"]
                    far_x = h["end"] if left_arm else h["start"]
                    if (bottom - top >= min_panel
                            and not far_end_has_vertical(vertical, far_x)
                            and (has_ticks(mask, roi_w, roi_h, (v,), "vertical") or has_ticks(mask, roi_w, roi_h, (h,), "horizontal"))):
                        if left_arm:
                            add(v["pos"], top, h["end"], bottom, ("left", "top"))
                        else:
                            add(h["start"], top, v["pos"], bottom, ("right", "top"))

    if not candidates:
        raise PanelRefusal("no_panel_frames_detected")

    # deduplicate the same geometric frame discovered via several side subsets
    candidates.sort(key=lambda c: (-len(c["sides"]), c["top"], c["left"]))
    deduped = []
    for cand in candidates:
        match = None
        for kept in deduped:
            if (abs(cand["left"] - kept["left"]) <= DEDUP_TOL
                    and abs(cand["right"] - kept["right"]) <= DEDUP_TOL
                    and abs(cand["top"] - kept["top"]) <= DEDUP_TOL
                    and abs(cand["bottom"] - kept["bottom"]) <= DEDUP_TOL):
                match = kept
                break
        if match is None:
            deduped.append(cand)
        else:
            match["sides"] = set(match["sides"]) | set(cand["sides"])

    # A perpendicular crossing strictly inside both original long lines means
    # two frames intersect.  It is only legitimate when it is a four-panel
    # shared grid junction (all four quadrants hold a detected panel); an
    # overlapping pair of frames otherwise collapses into a false interior box.
    for v in vertical0:
        for h in horizontal0:
            if (v["start"] + 2.0 < h["pos"] < v["end"] - 2.0
                    and h["start"] + 2.0 < v["pos"] < h["end"] - 2.0):
                if not crossing_is_shared_junction(v["pos"], h["pos"], deduped):
                    raise PanelRefusal("overlapping_or_nested_panels")

    # refuse any positive-area overlap (includes nested frames)
    for i in range(len(deduped)):
        for j in range(i + 1, len(deduped)):
            a, b = deduped[i], deduped[j]
            ox = min(a["right"], b["right"]) - max(a["left"], b["left"])
            oy = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
            if ox > OVERLAP_TOL and oy > OVERLAP_TOL:
                raise PanelRefusal("overlapping_or_nested_panels")

    # refuse frames flush with / clipped by the ROI boundary
    for panel in deduped:
        if (panel["left"] <= ROI_EDGE_MARGIN or panel["top"] <= ROI_EDGE_MARGIN
                or panel["right"] >= roi_w - 1 - ROI_EDGE_MARGIN
                or panel["bottom"] >= roi_h - 1 - ROI_EDGE_MARGIN):
            raise PanelRefusal("cropped_or_boundary_panel")
    return deduped


def crossing_is_shared_junction(cx, cy, panels, tol=2.0):
    """True when four detected panels meet at (cx, cy), one per quadrant."""
    quadrants = set()
    for panel in panels:
        x_hit = None
        if abs(panel["left"] - cx) <= tol:
            x_hit = 1
        elif abs(panel["right"] - cx) <= tol:
            x_hit = -1
        y_hit = None
        if abs(panel["top"] - cy) <= tol:
            y_hit = 1
        elif abs(panel["bottom"] - cy) <= tol:
            y_hit = -1
        if x_hit is not None and y_hit is not None:
            quadrants.add((x_hit, y_hit))
    return len(quadrants) == 4


def reading_order(panels):
    rows = []
    for panel in sorted(panels, key=lambda p: (p["top"], p["left"])):
        placed = False
        for row in rows:
            rtop = min(p["top"] for p in row)
            rbot = max(p["bottom"] for p in row)
            overlap = min(panel["bottom"], rbot) - max(panel["top"], rtop)
            if overlap >= 0.5 * min(panel["bottom"] - panel["top"], rbot - rtop):
                row.append(panel)
                placed = True
                break
        if not placed:
            rows.append([panel])
    rows.sort(key=lambda row: min(p["top"] for p in row))
    ordered = []
    for row in rows:
        row.sort(key=lambda p: p["left"])
        ordered.extend(row)
    return ordered


def analyze(request, request_path):
    from PIL import Image

    # strict validation order: request fields -> image path/decode -> roi ->
    # min_panel_px -> labels shape -> frame discovery -> label count binding
    if not isinstance(request, dict):
        raise PanelRefusal("request must be a JSON object")
    extra = sorted(set(request) - ALLOWED_KEYS)
    if extra:
        raise PanelRefusal(f"request_fields: unexpected keys {extra}")
    image_path = resolve_image(request.get("image"), request_path)
    try:
        im = Image.open(image_path)
        im.load()
    except Exception as exc:  # Pillow raises several decode error types
        raise PanelRefusal(f"image_unreadable: {exc}")
    image = im.convert("RGBA")
    width, height = image.size
    if width < 2 or height < 2:
        raise PanelRefusal("image_too_small")
    roi = parse_roi(request.get("roi"), width, height)
    roi_w, roi_h = roi[2] - roi[0], roi[3] - roi[1]
    min_panel = parse_int(request.get("min_panel_px", 24), "min_panel_px",
                          minimum=4, maximum=min(roi_w, roi_h))
    labels = request.get("labels")
    if labels is not None:
        labels = parse_labels(labels)

    mask, weight, roi_w, roi_h, _background = build_mask(image, roi)
    panels = discover_panels(mask, weight, roi_w, roi_h, min_panel)
    panels = reading_order(panels)

    if labels is not None and len(labels) != len(panels):
        raise PanelRefusal(
            f"label_count_mismatch: {len(labels)} labels vs {len(panels)} panels")

    exported = []
    x0, y0 = roi[0], roi[1]
    for index, panel in enumerate(panels):
        plot_bbox = [
            round(x0 + panel["left"], 3),
            round(y0 + panel["top"], 3),
            round(x0 + panel["right"], 3),
            round(y0 + panel["bottom"], 3),
        ]
        scope_bbox = [
            int(math.floor(plot_bbox[0])) + 1,
            int(math.floor(plot_bbox[1])) + 1,
            int(math.floor(plot_bbox[2])),
            int(math.floor(plot_bbox[3])),
        ]
        entry = {
            "id": f"panel-{index + 1}",
            "index": index,
            "order": index + 1,
            "plot_bbox": plot_bbox,
            "scope_bbox": scope_bbox,
            "plot_bbox_space": "spine-centre floats in full-image pixel coordinates",
            "scope_bbox_space": (
                "half-open integer [x_min,y_min,x_max,y_max) strictly inside "
                "spines, full-image coordinates, for panel_scope.py only"),
            "detected_sides": [side for side in SIDES if side in panel["sides"]],
        }
        if labels is not None:
            entry["label"] = labels[index]
            entry["label_binding"] = "positional_count_bound_not_text_ownership"
        exported.append(entry)

    payload = {
        "status": "answered",
        "reason": None,
        "image_size": [width, height],
        "roi": roi,
        "discovery_method": "pixel_axis_frame_discovery",
        "panel_count": len(exported),
        "labels_bound": labels is not None,
        "panels": exported,
        "note": (
            "Panel id/index/order is pixel row-major reading order only; it "
            "does not prove which printed panel letter, title, legend or "
            "caption belongs to a panel.  Optional labels are attached "
            "positionally by count and are not checked against rendered text."),
        "uncertainties": list(UNCERTAINTIES),
    }
    return payload


def refusal_payload(reason):
    return {
        "status": "insufficient_evidence",
        "reason": str(reason),
        "discovery_method": "pixel_axis_frame_discovery",
        "panel_count": 0,
        "labels_bound": False,
        "panels": [],
        "uncertainties": list(UNCERTAINTIES),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw = args.request.read_text(encoding="utf-8")
        request = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        payload = refusal_payload(f"request_json_invalid: {exc}")
    else:
        try:
            payload = analyze(request, args.request)
        except (PanelRefusal, ValueError, TypeError, KeyError, OSError) as exc:
            payload = refusal_payload(exc)
    code = 0 if payload.get("status") == "answered" else 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "panel_probe.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    summary = {
        "status": payload.get("status"),
        "reason": payload.get("reason"),
        "panel_count": len(payload.get("panels", [])),
        "panels": [
            {"id": p["id"], "plot_bbox": p["plot_bbox"],
             "scope_bbox": p["scope_bbox"]}
            for p in payload.get("panels", [])
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    sys.exit(code)


if __name__ == "__main__":
    main()
