#!/usr/bin/env python3
"""Extract ordered solid legend color patches from a raster image.

The caller supplies the legend labels in reading order and either the exact
legend region (half-open integer bbox) or omits legend_bbox / sets it to
"auto" so the region is located purely from pixels.  Detection is pixel based
(stdlib + Pillow): solid monochrome rectangular components are swatches; text
strokes, borders and other noise are reported in ignored_components.  Refusal
exits 2 and never emits series_colors.
"""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

DEFAULT_COLOR_TOLERANCE = 24
DEFAULT_MIN_PATCH_PIXELS = 12
MAX_ASPECT_RATIO = 10.0


class LegendRefusal(Exception):
    """Raised when the legend image/request cannot be answered safely."""


def resolve_image(raw, request_path):
    if not isinstance(raw, str) or not raw.strip():
        raise LegendRefusal("image must be a non-empty path string")
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = Path(request_path).resolve().parent / path
    return candidate if candidate.exists() else path


def parse_request(request, request_path):
    if not isinstance(request, dict):
        raise LegendRefusal("request must be a JSON object")
    image_path = resolve_image(request.get("image"), request_path)
    has_bbox = "legend_bbox" in request
    bbox = request.get("legend_bbox")
    auto_bbox = (not has_bbox) or bbox is None or bbox == "auto"
    coords = None
    if not auto_bbox:
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            raise LegendRefusal("legend_bbox must be [x_min, y_min, x_max, y_max]")
        coords = []
        for value in bbox:
            if isinstance(value, bool) or not isinstance(value, int):
                raise LegendRefusal("legend_bbox must contain integers")
            coords.append(value)
    labels = request.get("labels")
    if not isinstance(labels, list) or not labels:
        raise LegendRefusal("labels must be a non-empty array")
    if any(not isinstance(label, str) or not label.strip() for label in labels):
        raise LegendRefusal("labels must be non-empty strings")
    if len(set(labels)) != len(labels):
        raise LegendRefusal("labels must be unique")
    tolerance = request.get("color_tolerance", DEFAULT_COLOR_TOLERANCE)
    if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float))
            or not math.isfinite(tolerance) or tolerance < 0):
        raise LegendRefusal("color_tolerance must be a finite non-negative number")
    min_pixels = request.get("min_patch_pixels", DEFAULT_MIN_PATCH_PIXELS)
    if isinstance(min_pixels, bool) or not isinstance(min_pixels, int) or min_pixels < 1:
        raise LegendRefusal("min_patch_pixels must be a positive integer")
    background = request.get("background")
    if background is not None:
        if (not isinstance(background, (list, tuple)) or len(background) != 3
                or any(isinstance(v, bool) or not isinstance(v, int)
                       or not 0 <= v <= 255 for v in background)):
            raise LegendRefusal("background must be [r, g, b] integers 0..255")
        background = tuple(background)
    return dict(image_path=image_path, bbox=coords, auto_bbox=auto_bbox,
                positions=request.get("label_positions", ...), labels=list(labels), tolerance=float(tolerance),
                min_pixels=min_pixels, background=background)


def refusal_payload(status, reason, ignored=None, uncertainties=None,
                    swatches=None):
    payload = {
        "status": status,
        "reason": reason,
        "swatches": swatches or [],
        "ignored_components": ignored or [],
        "uncertainties": uncertainties or [],
    }
    return payload


def _analyze_region(cfg, image, width, height, bbox):
    bx0, by0, bx1, by1 = bbox
    if not (0 <= bx0 < bx1 <= width and 0 <= by0 < by1 <= height):
        raise LegendRefusal(
            "legend_bbox must satisfy 0 <= x_min < x_max <= width and "
            "0 <= y_min < y_max <= height")
    pixels = image.load()
    region = [pixels[x, y] for y in range(by0, by1) for x in range(bx0, bx1)]
    if cfg["background"] is not None:
        bg = (cfg["background"][0], cfg["background"][1], cfg["background"][2], 255)
    else:
        opaque = [px for px in region if px[3] == 255]
        if not opaque:
            raise LegendRefusal("no opaque background pixels in legend_bbox")
        bg = Counter(opaque).most_common(1)[0][0]

    nonbg = set()
    for y in range(by0, by1):
        for x in range(bx0, bx1):
            if pixels[x, y] != bg:
                nonbg.add((x, y))

    ignored = []
    swatches = []
    seen = set()
    for start in sorted(nonbg, key=lambda p: (p[1], p[0])):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        component = []
        while stack:
            cx, cy = stack.pop()
            component.append((cx, cy))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in nonbg and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
        bw, bh = x1 - x0, y1 - y0
        area = bw * bh
        count = len(component)
        fill_ratio = count / area
        colors = Counter(pixels[p] for p in component)
        opaque_ok = all(px[3] == 255 for px in colors)
        geometry_ok = (bw >= 2 and bh >= 2
                       and max(bw / bh, bh / bw) <= MAX_ASPECT_RATIO
                       and count >= cfg["min_pixels"])
        summary = {
            "bbox": [x0, y0, x1, y1],
            "pixel_count": count,
            "fill_ratio": round(fill_ratio, 4),
            "distinct_colors": len(colors),
        }
        if not geometry_ok:
            ignored.append(dict(summary,
                                reason="small_or_line_component"))
            continue
        if not opaque_ok:
            raise LegendRefusal("transparent_pixel_in_patch_candidate")
        if len(colors) == 1 and fill_ratio == 1.0:
            rgba = next(iter(colors))
            swatches.append({
                "label": None,
                "color_rgb": [rgba[0], rgba[1], rgba[2]],
                "bbox": [x0, y0, x1, y1],
                "pixel_count": count,
            })
            continue
        if len(colors) == 1:
            border = set()
            for x in range(x0, x1):
                border.add((x, y0))
                border.add((x, y1 - 1))
            for y in range(y0, y1):
                border.add((x0, y))
                border.add((x1 - 1, y))
            point_set = set(component)
            coverage = sum(1 for p in border if p in point_set) / len(border)
            if coverage >= 0.85 or fill_ratio >= 0.95:
                raise LegendRefusal("non_solid_patch_candidate")
            ignored.append(dict(summary, reason="non_rectangular_monochrome_component"))
            continue
        if (fill_ratio >= 0.9 and bw >= 5 and bh >= 5
                and count >= 2 * cfg["min_pixels"]):
            raise LegendRefusal("multicolor_or_noisy_patch_candidate")
        ignored.append(dict(summary, reason="text_or_multicolor_noise_component"))

    for swatch in swatches:
        x0, y0, x1, y1 = swatch["bbox"]
        if x0 == bx0 or y0 == by0 or x1 == bx1 or y1 == by1:
            raise LegendRefusal("patch_clipped_at_legend_bbox")
        if x0 == 0 or y0 == 0 or x1 == width or y1 == height:
            raise LegendRefusal("patch_clipped_at_image_edge")

    if not swatches:
        return refusal_payload(
            "insufficient_evidence", "no_solid_patch_candidates_found",
            ignored=ignored,
            uncertainties=["图例色块按 legend_bbox 内非背景实心单色连通域提取；"
                           "该区域未找到满足最小尺寸与矩形填充率的色块。"])
    if len(swatches) != len(cfg["labels"]):
        return refusal_payload(
            "refused",
            f"candidate_count_mismatch: found {len(swatches)} patches "
            f"but {len(cfg['labels'])} labels",
            ignored=ignored, swatches=swatches,
            uncertainties=["图例标签数必须与检测到的实心色块数一致，不猜测缺失标签或色块。"])
    for i in range(len(swatches)):
        for j in range(i + 1, len(swatches)):
            c1 = swatches[i]["color_rgb"]
            c2 = swatches[j]["color_rgb"]
            distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))
            if distance <= cfg["tolerance"]:
                return refusal_payload(
                    "refused",
                    f"patch_color_ambiguous: rgb distance {distance:.3f} <= "
                    f"color_tolerance {cfg['tolerance']:g}",
                    ignored=ignored, swatches=swatches,
                    uncertainties=["两个图例色块同色或 RGB 距离不超过容差，"
                                   "无法唯一绑定系列，拒绝猜测。"])

    def y_overlap(a, b):
        return max(a[1], b[1]) < min(a[3], b[3])

    parent = list(range(len(swatches)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(len(swatches)):
        for j in range(i + 1, len(swatches)):
            if y_overlap(swatches[i]["bbox"], swatches[j]["bbox"]):
                union(i, j)
    groups = {}
    for i, swatch in enumerate(swatches):
        groups.setdefault(find(i), []).append(swatch)
    rows = sorted(groups.values(),
                  key=lambda row: (min(s["bbox"][1] for s in row),
                                   min(s["bbox"][0] for s in row)))
    for row in rows:
        row.sort(key=lambda s: (s["bbox"][0], s["bbox"][1]))
    if len(rows) == 1:
        layout = "horizontal"
        ordered = rows[0]
    else:
        if any(len(row) != 1 for row in rows):
            return refusal_payload(
                "refused", "ambiguous_layout: mixed multi-patch rows and single rows",
                ignored=ignored, swatches=swatches,
                uncertainties=["色块既有同行并排又有单独行的混合布局，阅读顺序不唯一，拒绝猜测。"])
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i][0]["bbox"], rows[j][0]["bbox"]
                if not (max(a[0], b[0]) < min(a[2], b[2])):
                    return refusal_payload(
                        "refused",
                        "ambiguous_layout: vertical patches do not share one x column",
                        ignored=ignored, swatches=swatches,
                        uncertainties=["纵向色块不在同一列（可能为对角/混合布局），"
                                       "阅读顺序不唯一，拒绝猜测。"])
        layout = "vertical"
        ordered = [row[0] for row in rows]

    positions = cfg["positions"]
    if positions is not ...:
        if not isinstance(positions, dict) or positions.keys() != set(cfg["labels"]):
            raise LegendRefusal("label position keys mismatch")
        for i, label in enumerate(cfg["labels"]):
            point = positions[label]
            if not (isinstance(point, list) and len(point) == 2 and
                    all(type(v) in (int, float) and math.isfinite(v) for v in point)
                    and 0 <= point[0] < width and 0 <= point[1] < height):
                raise LegendRefusal("invalid text center")
            x, y = point
            matches = []
            for j, patch in enumerate(ordered):
                left, top, right, bottom = patch["bbox"]
                end = (ordered[j+1]["bbox"][0] if layout == "horizontal"
                       and j+1 < len(ordered) else width)
                if right <= x < end and abs(y - (top + bottom - 1)/2) <= 2:
                    matches.append(j)
            if matches != [i]:
                raise LegendRefusal("ambiguous or misplaced legend text")
    output_swatches = []
    series = []
    series_colors = []
    for label, swatch in zip(cfg["labels"], ordered):
        output_swatches.append({
            "label": label,
            "color_rgb": swatch["color_rgb"],
            "bbox": swatch["bbox"],
            "pixel_count": swatch["pixel_count"],
        })
        series.append(label)
        series_colors.append(list(swatch["color_rgb"]))
    uncertainties = [
        "图例色块由 legend_bbox 内非背景实心单色连通域检测，坐标为图像零基半开像素框。",
        "色块颜色为精确不透明 RGB；抗锯齿边缘、非矩形/渐变图例或与背景同色的色块可能改变检测结果。",
        "labels 是人工按阅读顺序抄录的图例文字，脚本不做 OCR；横向按左到右、纵向按上到下绑定。",
    ]
    return {
        "status": "answered",
        "swatches": output_swatches,
        "series": series,
        "series_colors": series_colors,
        "ignored_components": ignored,
        "uncertainties": uncertainties,
        "legend_bbox": [bx0, by0, bx1, by1],
        "image_size": [width, height],
        "background_rgb": [bg[0], bg[1], bg[2]],
        "layout": layout,
    }


def _component_components(image, bg):
    width, height = image.size
    pixels = image.load()
    nonbg = {(x, y) for y in range(height) for x in range(width)
             if pixels[x, y] != bg}
    comps = []
    seen = set()
    for start in sorted(nonbg, key=lambda p: (p[1], p[0])):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        pts = []
        while stack:
            cx, cy = stack.pop()
            pts.append((cx, cy))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in nonbg and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        x0, x1 = min(xs), max(xs) + 1
        y0, y1 = min(ys), max(ys) + 1
        bw, bh = x1 - x0, y1 - y0
        count = len(pts)
        colors = Counter(pixels[q] for q in pts)
        comps.append(dict(
            bbox=[x0, y0, x1, y1], count=count,
            fill=count / float(bw * bh), colors=colors,
            opaque=all(px[3] == 255 for px in colors),
            points=pts, ptset=set(pts)))
    return comps


def _border_coverage(comp):
    x0, y0, x1, y1 = comp["bbox"]
    border = set()
    for x in range(x0, x1):
        border.add((x, y0))
        border.add((x, y1 - 1))
    for y in range(y0, y1):
        border.add((x0, y))
        border.add((x1 - 1, y))
    return sum(1 for q in border if q in comp["ptset"]) / float(len(border))


def _is_solid_rect(comp, min_pixels):
    x0, y0, x1, y1 = comp["bbox"]
    bw, bh = x1 - x0, y1 - y0
    return (bw >= 2 and bh >= 2
            and max(bw / bh, bh / bw) <= MAX_ASPECT_RATIO
            and comp["count"] >= min_pixels and comp["opaque"]
            and len(comp["colors"]) == 1 and comp["count"] == bw * bh)


def _is_frame_like(comp):
    x0, y0, x1, y1 = comp["bbox"]
    bw, bh = x1 - x0, y1 - y0
    if max(bw, bh) >= 20 and min(bw, bh) <= 2:
        return True
    if bw < 2 or bh < 2:
        return False
    cov = _border_coverage(comp)
    if (max(bw, bh) >= 24 and bw >= 6 and bh >= 6
            and cov >= 0.85 and comp["fill"] < 0.5):
        return True
    if max(bw, bh) >= 20 and max(bw / bh, bh / bw) >= 8:
        return True
    return False


def _is_glyph(comp):
    x0, y0, x1, y1 = comp["bbox"]
    bw, bh = x1 - x0, y1 - y0
    if _is_solid_rect(comp, 1):
        return False
    if bw > 160 or bh > 48 or comp["count"] > 4000:
        return False
    if _is_frame_like(comp):
        return False
    if comp["fill"] >= 0.99 and bw >= 2 and bh >= 2:
        neutral = all(max(px[:3]) - min(px[:3]) <= 12
                      and max(px[:3]) <= 235 for px in comp["colors"])
        thin = min(bw, bh) <= 3 and max(bw, bh) <= 24
        if not (neutral and thin):
            return False
    return True


def _bbox_union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _bboxes_intersect(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _near_glyphs(patch, glyphs):
    px0, py0, px1, py1 = patch["bbox"]
    pw, ph = px1 - px0, py1 - py0
    max_h = max(24, 4 * ph, 2 * pw)
    max_v = max(16, 3 * ph, 2 * pw)
    rights, verticals, lefts = [], [], []
    for g in glyphs:
        gx0, gy0, gx1, gy1 = g["bbox"]
        row_overlap = min(py1, gy1) > max(py0, gy0) - max(2, ph // 2)
        if row_overlap:
            if gx0 >= px1 and 0 <= gx0 - px1 <= max_h:
                rights.append(g)
                continue
            if gx1 <= px0 and 0 <= px0 - gx1 <= max_h:
                lefts.append(g)
        col_overlap = min(px1, gx1) > max(px0, gx0)
        if col_overlap:
            if gy0 >= py1:
                gap = gy0 - py1
            elif gy1 <= py0:
                gap = py0 - gy1
            else:
                gap = -1
            if 0 <= gap <= max_v:
                verticals.append(g)
    # Prefer right-side labels/title; left-side glyphs are only labels when no
    # right-side or vertical label exists (avoids absorbing nearby y-axis ticks).
    return rights + verticals if (rights or verticals) else lefts


def _size_consistent(window):
    ws = [p["bbox"][2] - p["bbox"][0] for p in window]
    hs = [p["bbox"][3] - p["bbox"][1] for p in window]
    tw = max(2, int(0.25 * max(ws)))
    th = max(2, int(0.25 * max(hs)))
    return max(ws) - min(ws) <= tw and max(hs) - min(hs) <= th


def _frame_inner(comp):
    x0, y0, x1, y1 = comp["bbox"]
    pts = comp["ptset"]

    def rowfrac(y):
        return sum(1 for x in range(x0, x1) if (x, y) in pts) / float(x1 - x0)

    def colfrac(x):
        return sum(1 for y in range(y0, y1) if (x, y) in pts) / float(y1 - y0)

    top = y0
    while top < y1 and rowfrac(top) >= 0.5:
        top += 1
    bottom = y1
    while bottom > top and rowfrac(bottom - 1) >= 0.5:
        bottom -= 1
    left = x0
    while left < x1 and colfrac(left) >= 0.5:
        left += 1
    right = x1
    while right > left and colfrac(right - 1) >= 0.5:
        right -= 1
    return [left, top, right, bottom]


def _frame_side_coverages(frame):
    x0, y0, x1, y1 = frame["bbox"]
    pts = frame["ptset"]
    bw, bh = x1 - x0, y1 - y0
    top = sum(1 for x in range(x0, x1)
              if (x, y0) in pts or (x, y0 + 1) in pts) / float(bw)
    bottom = sum(1 for x in range(x0, x1)
                 if (x, y1 - 1) in pts or (x, y1 - 2) in pts) / float(bh)
    left = sum(1 for y in range(y0, y1)
               if (x0, y) in pts or (x0 + 1, y) in pts) / float(bh)
    right = sum(1 for y in range(y0, y1)
                if (x1 - 1, y) in pts or (x1 - 2, y) in pts) / float(bh)
    return (top, bottom, left, right)


def _grouped_enclosing_frame(comps, swatch_core, content_core, selected_ids):
    margin = 36
    mx0, my0 = content_core[0] - margin, content_core[1] - margin
    mx1, my1 = content_core[2] + margin, content_core[3] + margin
    members = []
    for c in comps:
        if id(c) in selected_ids:
            continue
        if _is_solid_rect(c, 1):
            continue
        x0, y0, x1, y1 = c["bbox"]
        bw, bh = x1 - x0, y1 - y0
        if not (x0 >= mx0 and y0 >= my0 and x1 <= mx1 and y1 <= my1):
            continue
        # Enclosing border pieces are outside the content box; this keeps
        # labels and any data line crossing the legend interior out of the
        # frame group.
        if any(content_core[0] <= x < content_core[2]
               and content_core[1] <= y < content_core[3]
               for x, y in c["ptset"]):
            continue
        thin_segment = c["fill"] >= 0.95 and len(c["colors"]) <= 4 \
            and min(bw, bh) <= 2 and max(bw, bh) >= 20
        if _is_glyph(c) and not thin_segment:
            continue
        if any(swatch_core[0] <= x < swatch_core[2]
               and swatch_core[1] <= y < swatch_core[3]
               for x, y in c["ptset"]):
            continue
        members.append(c)
    if len(members) < 2:
        return None
    ub = _bbox_union([m["bbox"] for m in members])
    if not (ub[0] <= swatch_core[0] and ub[1] <= swatch_core[1]
            and ub[2] >= swatch_core[2] and ub[3] >= swatch_core[3]
            and (ub[0] < swatch_core[0] or ub[1] < swatch_core[1]
                 or ub[2] > swatch_core[2] or ub[3] > swatch_core[3])):
        return None
    if not (ub[0] <= content_core[0] and ub[1] <= content_core[1]
            and ub[2] >= content_core[2] and ub[3] >= content_core[3]):
        return None
    ptset = set()
    points = []
    colors = Counter()
    count = 0
    opaque = True
    for m in members:
        ptset.update(m["ptset"])
        points.extend(m["points"])
        colors.update(m["colors"])
        count += m["count"]
        opaque = opaque and m["opaque"]
    bw, bh = ub[2] - ub[0], ub[3] - ub[1]
    frame = dict(bbox=ub, count=count, fill=count / float(bw * bh),
                 colors=colors, opaque=opaque, points=points, ptset=ptset,
                 grouped_members=[id(m) for m in members])
    if frame["fill"] >= 0.5:
        return None
    if min(_frame_side_coverages(frame)) < 0.5:
        return None
    return frame


def _enumerated_windows(patches, n):
    out = []
    if n == 1:
        for p in patches:
            out.append(("single", [p]))
        return out
    # vertical columns by x overlap
    for start in range(len(patches)):
        group = [patches[start]]
        for other in patches:
            if other is patches[start]:
                continue
            a, b = patches[start]["bbox"], other["bbox"]
            overlap = min(a[2], b[2]) - max(a[0], b[0])
            if overlap >= 0.5 * min(a[2] - a[0], b[2] - b[0]):
                group.append(other)
        # avoid duplicate groups processed multiple times
        if patches[start]["bbox"] != min(p["bbox"] for p in group):
            continue
        group.sort(key=lambda p: (p["bbox"][1], p["bbox"][0]))
        if len(group) < n:
            continue
        for i in range(len(group) - n + 1):
            win = group[i:i + n]
            if not _size_consistent(win):
                continue
            ok = True
            for j in range(1, n):
                gap = win[j]["bbox"][1] - win[j - 1]["bbox"][3]
                if not (1 <= gap <= max(8 * max(x["bbox"][3] - x["bbox"][1] for x in win), 80)):
                    ok = False
                    break
            if ok:
                out.append(("vertical", win))
    # horizontal rows by y overlap + alignment
    for start in range(len(patches)):
        group = [patches[start]]
        for other in patches:
            if other is patches[start]:
                continue
            a, b = patches[start]["bbox"], other["bbox"]
            overlap = min(a[3], b[3]) - max(a[1], b[1])
            if overlap >= 0.5 * min(a[3] - a[1], b[3] - b[1]):
                group.append(other)
        if patches[start]["bbox"] != min(p["bbox"] for p in group):
            continue
        group.sort(key=lambda p: (p["bbox"][0], p["bbox"][1]))
        if len(group) < n:
            continue
        for i in range(len(group) - n + 1):
            win = group[i:i + n]
            if not _size_consistent(win):
                continue
            tops = [p["bbox"][1] for p in win]
            bottoms = [p["bbox"][3] for p in win]
            if max(tops) - min(tops) > 2 or max(bottoms) - min(bottoms) > 2:
                continue
            ok = True
            for j in range(1, n):
                gap = win[j]["bbox"][0] - win[j - 1]["bbox"][2]
                if not (1 <= gap <= max(8 * max(x["bbox"][2] - x["bbox"][0] for x in win), 80)):
                    ok = False
                    break
            if ok:
                out.append(("horizontal", win))
    return out


def _discover_candidates(cfg, image, width, height):
    pixels = image.load()
    if cfg["background"] is not None:
        bg = (cfg["background"][0], cfg["background"][1], cfg["background"][2], 255)
    else:
        counts = Counter()
        for y in range(height):
            for x in range(width):
                px = pixels[x, y]
                if px[3] == 255:
                    counts[px] += 1
        if not counts:
            raise LegendRefusal("no opaque background pixels in image")
        bg = counts.most_common(1)[0][0]
    comps = _component_components(image, bg)
    min_pixels = cfg["min_pixels"]
    max_area = max(400, int(0.003 * width * height))
    frame_comps = [c for c in comps if _is_frame_like(c)
                   and not _is_solid_rect(c, min_pixels)]

    def axis_attached(patch):
        x0, y0, x1, y1 = patch["bbox"]
        pw = x1 - x0
        for c in frame_comps:
            cx0, cy0, cx1, cy1 = c["bbox"]
            if cx1 - cx0 < 0.8 * pw:
                continue
            for yy in (y1, y1 + 1):
                if cy0 <= yy < cy1:
                    cnt = sum(1 for x in range(x0, x1)
                              if (x, yy) in c["ptset"])
                    if cnt >= 0.8 * pw:
                        return True
        return False

    patches, glyphs = [], []
    edge_clipped = 0
    for c in comps:
        if _is_glyph(c):
            glyphs.append(c)
        elif _is_solid_rect(c, min_pixels):
            x0, y0, x1, y1 = c["bbox"]
            if x0 == 0 or y0 == 0 or x1 == width or y1 == height:
                edge_clipped += 1
                continue
            if ((x1 - x0) * (y1 - y0) <= max_area
                    and not axis_attached(c)):
                patches.append(c)
    n = len(cfg["labels"])
    windows = _enumerated_windows(patches, n)
    records = []
    seen_keys = set()
    for layout, ordered in windows:
        ordered = list(ordered)
        if layout == "vertical":
            ordered.sort(key=lambda p: (p["bbox"][1], p["bbox"][0]))
        elif layout == "horizontal":
            ordered.sort(key=lambda p: (p["bbox"][0], p["bbox"][1]))
        key = (layout, tuple(tuple(p["bbox"]) for p in ordered))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        selected_ids = {id(p) for p in ordered}
        near_glyphs = []
        near_keys = set()
        text_supported = 0
        for p in ordered:
            gs = _near_glyphs(p, glyphs)
            if gs:
                text_supported += 1
            for g in gs:
                gk = tuple(g["bbox"])
                if gk not in near_keys:
                    near_keys.add(gk)
                    near_glyphs.append(g)
        swatch_core = _bbox_union([p["bbox"] for p in ordered])
        # Expand nearby glyph components iteratively so whole labels (and a
        # title overlapping the swatch column) are covered by the region.
        included = {tuple(g["bbox"]): g for g in near_glyphs}
        content = _bbox_union([p["bbox"] for p in ordered]
                              + [g["bbox"] for g in included.values()])
        changed = True
        while changed:
            changed = False
            probe_box = [content[0] - 2, content[1] - 2,
                         content[2] + 2, content[3] + 2]
            for g in glyphs:
                gk = tuple(g["bbox"])
                if gk in included:
                    continue
                if _bboxes_intersect(g["bbox"], probe_box):
                    included[gk] = g
                    changed = True
            if changed:
                content = _bbox_union([p["bbox"] for p in ordered]
                                      + [g["bbox"] for g in included.values()])
        near_glyphs = list(included.values())
        # enclosing frame (smallest component whose bbox surrounds the swatches)
        frame = None
        for c in comps:
            if id(c) in selected_ids or _is_glyph(c):
                continue
            x0, y0, x1, y1 = c["bbox"]
            if (x0 <= swatch_core[0] and y0 <= swatch_core[1]
                    and x1 >= swatch_core[2] and y1 >= swatch_core[3]
                    and (x0 < swatch_core[0] or y0 < swatch_core[1]
                         or x1 > swatch_core[2] or y1 > swatch_core[3])
                    and _is_frame_like(c)):
                if frame is None or ((x1 - x0) * (y1 - y0)
                                     < (frame["bbox"][2] - frame["bbox"][0])
                                     * (frame["bbox"][3] - frame["bbox"][1])):
                    frame = c
        if frame is None:
            frame = _grouped_enclosing_frame(comps, swatch_core, content, selected_ids)
        frame_ids = set(frame.get("grouped_members", [])) if frame is not None else set()
        if frame is not None:
            frame_ids.add(id(frame))
        record = dict(
            layout=layout, swatch_count=n,
            swatch_bboxes=[p["bbox"] for p in ordered],
            swatch_colors=[[next(iter(p["colors"]))[0],
                            next(iter(p["colors"]))[1],
                            next(iter(p["colors"]))[2]] for p in ordered],
            text_supported=text_supported,
            enclosing_frame_bbox=(frame["bbox"] if frame is not None else None),
            status="refused", reason=None, bbox=None)
        # region bounds
        rx0, ry0, rx1, ry1 = content[0] - 2, content[1] - 2, content[2] + 2, content[3] + 2
        if frame is not None:
            inner = _frame_inner(frame)
            rx0, ry0 = max(rx0, inner[0]), max(ry0, inner[1])
            rx1, ry1 = min(rx1, inner[2]), min(ry1, inner[3])
            frame_touches = (frame["bbox"][0] == 0 or frame["bbox"][1] == 0
                             or frame["bbox"][2] == width or frame["bbox"][3] == height)
            if frame_touches:
                inner_w = max(1, inner[2] - inner[0])
                inner_h = max(1, inner[3] - inner[1])
                pads = [(content[0] - inner[0]) / float(inner_w),
                        (inner[2] - content[2]) / float(inner_w),
                        (content[1] - inner[1]) / float(inner_h),
                        (inner[3] - content[3]) / float(inner_h)]
                tight = all(pad <= 0.45 for pad in pads)
                if tight:
                    record["reason"] = "clipped_legend_frame"
                    records.append(record)
                    continue
            margin_needed = max(30, 3 * max(
                p["bbox"][2] - p["bbox"][0] for p in ordered) + 10,
                3 * max(p["bbox"][3] - p["bbox"][1] for p in ordered) + 10)
            tight = (swatch_core[0] - frame["bbox"][0] <= margin_needed
                     and swatch_core[1] - frame["bbox"][1] <= margin_needed
                     and frame["bbox"][2] - swatch_core[2] <= margin_needed
                     and frame["bbox"][3] - swatch_core[3] <= margin_needed)
            if tight and frame_touches:
                record["reason"] = "clipped_legend_frame"
                records.append(record)
                continue
        rx0, ry0 = max(rx0, 0), max(ry0, 0)
        rx1, ry1 = min(rx1, width), min(ry1, height)
        region = [int(rx0), int(ry0), int(rx1), int(ry1)]
        record["bbox"] = region
        bad = None
        if not (region[0] < region[2] and region[1] < region[3]):
            bad = "empty_legend_region"
        else:
            for p in ordered:
                x0, y0, x1, y1 = p["bbox"]
                if not (region[0] <= x0 - 1 and region[1] <= y0 - 1
                        and region[2] >= x1 + 1 and region[3] >= y1 + 1):
                    bad = "clipped_or_frame_interference"
                    break
        if bad is None:
            for g in near_glyphs:
                gx0, gy0, gx1, gy1 = g["bbox"]
                if gx0 == 0 or gy0 == 0 or gx1 == width or gy1 == height:
                    bad = "clipped_label_text_at_image_edge"
                    break
        if bad is None:
            selected_keys = {tuple(p["bbox"]) for p in ordered}
            for c in comps:
                ck = tuple(c["bbox"])
                if ck in selected_keys or ck in near_keys:
                    continue
                if frame is not None and (c is frame or id(c) in frame_ids):
                    continue
                if _is_glyph(c):
                    continue
                if not _bboxes_intersect(c["bbox"], region):
                    continue
                if any(region[0] <= q[0] < region[2] and region[1] <= q[1] < region[3]
                       for q in c["points"]):
                    bad = "line_or_frame_interference_in_region"
                    break
            if bad is None:
                # also refuse any extra solid patch that overlaps the region
                for p in patches:
                    if id(p) in selected_ids:
                        continue
                    if _bboxes_intersect(p["bbox"], region):
                        bad = "extra_solid_patch_in_region"
                        break
        if bad is not None:
            record["reason"] = bad
            records.append(record)
            continue
        try:
            payload = _analyze_region(cfg, image, width, height, region)
        except LegendRefusal as exc:
            record["reason"] = f"region_analysis_refused: {exc}"
            records.append(record)
            continue
        if (payload.get("status") != "answered"
                or [s["bbox"] for s in payload.get("swatches", [])]
                != [p["bbox"] for p in ordered]):
            record["reason"] = "region_analysis_refused: " + str(
                payload.get("reason", "mismatch"))
            records.append(record)
            continue
        record["status"] = "answered"
        record["payload"] = payload
        isolated = all(
            id(c) in selected_ids or id(c) in frame_ids
            for c in comps)
        record["isolated"] = isolated
        records.append(record)
    return records, edge_clipped


def analyze(request, request_path):
    cfg = parse_request(request, request_path)
    image_path = cfg["image_path"]
    try:
        with Image.open(image_path) as handle:
            handle.load()
            image = handle.convert("RGBA")
    except Exception as exc:
        raise LegendRefusal(f"image_unreadable: {type(exc).__name__}: {exc}")
    width, height = image.size
    if not cfg["auto_bbox"]:
        return _analyze_region(cfg, image, width, height, cfg["bbox"])
    records, edge_clipped = _discover_candidates(cfg, image, width, height)
    public = []
    for rec in records:
        public.append({k: rec[k] for k in (
            "bbox", "layout", "swatch_count", "swatch_bboxes",
            "swatch_colors", "text_supported", "enclosing_frame_bbox",
            "status", "reason") if k in rec})
    valid = [rec for rec in records if rec["status"] == "answered"]
    if not valid:
        if not records:
            reason = ("clipped_legend_patches_at_image_edge" if edge_clipped
                      else "no_legend_candidates_found")
        else:
            reason = "no_verifiable_legend_candidate: " + str(records[0].get("reason"))
        payload = refusal_payload(
            "insufficient_evidence", reason,
            uncertainties=["自动图例定位基于纯像素连通域与规则布局；未找到"
                           "唯一可验证的图例区域，不猜测色块或顺序。"])
        payload["legend_bbox_source"] = "auto"
        payload["auto_candidates"] = public
        return payload
    max_text = max(rec["text_supported"] for rec in valid)
    top = [rec for rec in valid if rec["text_supported"] == max_text]
    if max_text == 0:
        top = [rec for rec in top if rec.get("isolated")]
    if len(top) != 1:
        reason = ("ambiguous_multiple_legend_regions: "
                  f"{len(top)} equally supported candidates"
                  if len(top) > 1 else "no_legend_candidates_found")
        payload = refusal_payload(
            "refused", reason,
            uncertainties=["存在多个等价图例区域或缺少可核验的标签邻接证据，"
                           "不猜测所选色块。"])
        payload["legend_bbox_source"] = "auto"
        payload["auto_candidates"] = public
        return payload
    chosen = top[0]
    payload = dict(chosen["payload"])
    payload["legend_bbox_source"] = "auto"
    payload["auto_selected"] = {
        "bbox": chosen["bbox"], "layout": chosen["layout"],
        "swatch_count": chosen["swatch_count"],
        "text_supported": chosen["text_supported"],
        "enclosing_frame_bbox": chosen["enclosing_frame_bbox"],
        "chosen_by": ("adjacent_label_text" if max_text > 0
                      else "isolated_legend_only_image"),
    }
    payload["auto_candidates"] = public
    payload["uncertainties"] = list(payload.get("uncertainties", [])) + [
        "legend_bbox 由纯像素自动定位（实心色块簇+布局/标签邻接/外框边界），"
        "请核对 auto_selected 与 auto_candidates。"]
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        payload = refusal_payload("insufficient_evidence",
                                  f"request_json_invalid: {exc}")
        code = 2
    else:
        try:
            payload = analyze(request, args.request)
        except (LegendRefusal, ValueError, TypeError, KeyError, OSError,
                ArithmeticError) as exc:
            payload = refusal_payload("insufficient_evidence", str(exc))
        code = 0 if payload.get("status") == "answered" else 2
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output_dir is not None:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "legend_patches.json").write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
