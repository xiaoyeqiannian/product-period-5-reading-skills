#!/usr/bin/env python3
"""Detect solid single-colour bars from image pixels.

Reads a JSON request with `image`, a half-open `plot_bbox`
`[x_min, y_min, x_max, y_max)` that excludes axes/ticks/legend/text and leaves
a margin around the bars, the observed RGB `series_color`, an integer
`baseline_pixel` y coordinate (y_min < baseline_pixel <= y_max; the lowest
coloured bar row must be baseline_pixel - 1), and an optional
`color_tolerance` (default 24).

Opaque pixels inside the bbox within tolerance of series_color form
4-connected components.  A component is accepted as a bar only when it is a
solid axis-aligned rectangle, its bottom row is baseline_pixel - 1, it does
not touch the bbox edge (top/left/right clipping), its width and height are
both >= 2 pixels, and the row immediately above its top edge is not covered
across the full width by another non-background colour (stacked segment).

Each accepted bar reports outermost coloured pixel-centre coordinates
`x_left_pixel`/`x_right_pixel` and `top_pixel`/`bottom_pixel`, inclusive
`width_pixels`/`height_pixels`, `center_x_pixel = (x_left + x_right) / 2`,
and 0.5-pixel position uncertainties.  Pixel geometry only: axis conversion
stays in calibrate.py / stack.py.

Refused components carry only bbox and reason (no bar reading).  Status:
answered (all components accepted, exit 0); partial (at least one bar kept
and at least one component refused, exit 2); insufficient_evidence (no
accepted bar, no matching pixels or invalid request, exit 2).  Same-colour
adjacent bars without a pixel gap merge into one rectangle and cannot be
distinguished from a single wide bar; the output always says so in
`uncertainties`.
"""
import json
import math
import sys
from collections import Counter
from math import dist
from pathlib import Path
from PIL import Image
from curve_trace import parse_bbox, parse_color, parse_tolerance, TraceRefusal


def parse_baseline(value, y0, y1):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise TraceRefusal("baseline_pixel must be a finite number")
    if float(value) != int(value):
        raise TraceRefusal("baseline_pixel must be an integer pixel coordinate")
    baseline = int(value)
    if not (y0 < baseline <= y1):
        raise TraceRefusal("baseline_pixel must satisfy y_min < baseline_pixel <= y_max")
    return baseline


def extract(q):
    image_path = Path(sys.argv[1]).parent / q['image']
    im = Image.open(image_path).convert('RGBA')
    l, t, r, b = parse_bbox(q['plot_bbox'])
    if l < 0 or t < 0 or r > im.width or b > im.height:
        raise TraceRefusal('plot_bbox outside image')
    baseline = parse_baseline(q['baseline_pixel'], t, b)
    rgb = parse_color(q['series_color'])
    tol = parse_tolerance(q.get('color_tolerance'))
    bbox_pixels = [im.getpixel((x, y)) for y in range(t, b) for x in range(l, r)]
    background = Counter(bbox_pixels).most_common(1)[0][0] if bbox_pixels else (255, 255, 255, 255)
    bg_rgb = background[:3]
    bg_tol = max(tol, 24.0)
    mask = {(x, y) for y in range(t, b) for x in range(l, r)
            if im.getpixel((x, y))[3] == 255
            and dist(im.getpixel((x, y))[:3], rgb) <= tol}
    note = ("同一颜色的相邻柱体若在像素上相连无空隙，无法与单根宽柱或同色堆叠段区分；"
            "本输出只报告可见的连续实心矩形柱体，柱数须结合分组刻度、分界或图注确认。")
    if not mask:
        out = dict(bars=[], refused=[], status='insufficient_evidence',
                   reason='no_matching_pixels', uncertainties=[note])
        if 'fig_id' in q:
            out['fig_id'] = q['fig_id']
        if 'series_id' in q:
            out['series_id'] = q['series_id']
        return out
    bars, refused = [], []
    remaining = set(mask)
    while remaining:
        stack = [remaining.pop()]
        comp = set(stack)
        while stack:
            x, y = stack.pop()
            for u, v in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if (u, v) in remaining:
                    remaining.remove((u, v))
                    comp.add((u, v))
                    stack.append((u, v))
        xs = [p[0] for p in comp]
        ys = [p[1] for p in comp]
        c0, c1, r0, r1 = min(xs), max(xs), min(ys), max(ys)
        reason = None
        if r1 >= baseline:
            reason = 'extends_to_or_below_baseline'
        elif r1 != baseline - 1:
            reason = 'not_on_baseline'
        elif (c1 - c0 + 1) * (r1 - r0 + 1) != len(comp):
            reason = 'not_solid_rectangle'
        elif c0 <= l or c1 >= r - 1 or r0 <= t:
            reason = 'clipped_at_plot_bbox'
        elif c1 - c0 + 1 < 2 or r1 - r0 + 1 < 2:
            reason = 'too_small'
        else:
            above = r0 - 1
            other = 0
            for x in range(c0, c1 + 1):
                px = im.getpixel((x, above))
                if px[3] == 255 and dist(px[:3], rgb) > tol \
                        and dist(px[:3], bg_rgb) > bg_tol:
                    other += 1
            if other == (c1 - c0 + 1):
                reason = 'segment_above_may_be_stacked'
        if reason:
            refused.append({'reason': reason, 'bbox': [c0, r0, c1 + 1, r1 + 1]})
            continue
        bars.append({
            'x_left_pixel': float(c0),
            'x_right_pixel': float(c1),
            'width_pixels': c1 - c0 + 1,
            'center_x_pixel': (c0 + c1) / 2.0,
            'top_pixel': float(r0),
            'bottom_pixel': float(r1),
            'height_pixels': r1 - r0 + 1,
            'x_pixel_uncertainty': 0.5,
            'y_pixel_uncertainty': 0.5,
        })
    bars.sort(key=lambda item: (item['center_x_pixel'], item['top_pixel']))
    for index, bar in enumerate(bars, 1):
        bar['id'] = 'bar%d' % index
    if not bars:
        status = 'insufficient_evidence'
        if not refused:
            refused.append({'reason': 'no_valid_bar', 'bbox': None})
    elif refused:
        status = 'partial'
    else:
        status = 'answered'
    out = dict(bars=bars, refused=refused, status=status, uncertainties=[note])
    if 'fig_id' in q:
        out['fig_id'] = q['fig_id']
    if 'series_id' in q:
        out['series_id'] = q['series_id']
    return out


if __name__ == '__main__':
    try:
        result = extract(json.loads(Path(sys.argv[1]).read_text()))
    except (TraceRefusal, KeyError, TypeError, OSError, ValueError) as exc:
        result = dict(status='insufficient_evidence', bars=[], refused=[], reason=str(exc))
    print(json.dumps(result))
    sys.exit(0 if result['status'] == 'answered' else 2)
