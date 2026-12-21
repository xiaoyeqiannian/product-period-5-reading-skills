#!/usr/bin/env python3
"""Detect and measure a unique axis-aligned solid scale bar in an image ROI.

Pixel geometry only: no physical length or unit is inferred.  Zero-based
pixel indices, pixel centres at integer coordinates; p1/p2 are outer bar
boundaries (half a pixel beyond the extreme foreground pixel centres), so
hypot(p2-p1) is exactly the foreground pixel count along the bar axis and can
be passed unchanged to scale_bar.py as p1/p2 or pixel_length.
"""
import argparse
import json
import math
from collections import Counter
from pathlib import Path

from PIL import Image

ALLOWED_KEYS = {"image", "roi", "bar_color", "color_tolerance",
                "orientation", "min_length_px"}
DEFAULT_TOLERANCE = 24.0
MAX_TOLERANCE = math.sqrt(3.0) * 255.0
DEFAULT_MIN_LENGTH = 10
MIN_ASPECT = 3.0
ENDPOINT_UNCERTAINTY = 0.5
LENGTH_UNCERTAINTY = 1.0  # worst-case sum of two endpoint half-pixel intervals

UNCERTAINTIES = [
    "Zero-based pixel indices, pixel centre at integer coordinates; p1/p2 are outer boundary coordinates 0.5 px beyond the extreme foreground pixel centres.",
    "length_pixels = hypot(p2 - p1) = number of foreground pixels along the bar axis; endpoint uncertainty is +/-0.5 px and length worst-case uncertainty is +/-1.0 px (not a statistical confidence interval).",
    "Detection requires one isolated opaque axis-aligned solid rectangle (aspect ratio >= 3.0, length >= min_length_px, alpha=255); any transparent pixel in ROI, touching text/border, diagonal bar, clipped edge bar, multiple solid-bar candidates, or ambiguous background/bar colour causes refusal without any length.",
    "Only pixel geometry is reported; physical length, unit, magnification, printed scale-bar text and biological identity are not inferred or OCR-read. Convert via scale_bar.py with a separately verified physical label.",
    "Overexposure is not automatically judged; run image_qc.py separately when saturation risk matters. Validation order: request fields/whitelist -> image decode -> ROI -> options -> pixel component analysis.",
]


class ProbeError(Exception):
    pass


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_fields(req):
    if not isinstance(req, dict):
        raise ProbeError("request must be a JSON object")
    unknown = sorted(set(req) - ALLOWED_KEYS)
    if unknown:
        raise ProbeError("unknown request key: " + unknown[0])
    image = req.get("image")
    if not isinstance(image, str) or not image.strip():
        raise ProbeError("image must be a non-empty string")


def _decode_image(image, request_path):
    path = Path(image)
    if not path.is_absolute():
        path = Path(request_path).resolve().parent / path
    try:
        with Image.open(path) as handle:
            handle.load()
            rgba = handle.convert("RGBA")
    except Exception as exc:
        raise ProbeError("image could not be decoded: " + str(exc))
    if rgba.width <= 0 or rgba.height <= 0:
        raise ProbeError("image has no pixels")
    return rgba, path


def _validate_roi(raw, width, height):
    if raw is None:
        return [0, 0, width, height]
    if not isinstance(raw, list) or len(raw) != 4:
        raise ProbeError("roi must be [x_min, y_min, x_max, y_max]")
    if any(isinstance(v, bool) or not isinstance(v, int) for v in raw):
        raise ProbeError("roi coordinates must be integers")
    x0, y0, x1, y1 = raw
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ProbeError("roi must be a non-empty half-open box inside the image")
    return [x0, y0, x1, y1]


def _validate_options(req):
    bar_color = req.get("bar_color")
    if bar_color is not None:
        if (not isinstance(bar_color, list) or len(bar_color) != 3
                or any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255
                       for v in bar_color)):
            raise ProbeError("bar_color must be three integers in 0..255")
        bar_color = tuple(bar_color)
    raw_tol = req.get("color_tolerance", DEFAULT_TOLERANCE)
    if not _finite(raw_tol) or raw_tol < 0 or raw_tol > MAX_TOLERANCE + 1e-9:
        raise ProbeError("color_tolerance must be a finite number in [0, %.2f]" % MAX_TOLERANCE)
    tolerance = float(raw_tol)
    raw_orientation = req.get("orientation", "auto")
    if not isinstance(raw_orientation, str):
        raise ProbeError("orientation must be x, y, or auto")
    orientation = raw_orientation.strip().lower()
    if orientation not in ("x", "y", "auto"):
        raise ProbeError("orientation must be x, y, or auto")
    raw_min = req.get("min_length_px", DEFAULT_MIN_LENGTH)
    if isinstance(raw_min, bool) or not isinstance(raw_min, int) or raw_min < 1:
        raise ProbeError("min_length_px must be a positive integer")
    return bar_color, tolerance, orientation, raw_min


def _close(c1, c2, tolerance):
    r1, g1, b1 = c1[:3]
    r2, g2, b2 = c2[:3]
    limit = tolerance + 1e-9
    return (r1-r2)**2 + (g1-g2)**2 + (b1-b2)**2 <= limit * limit


def analyze(req, request_path):
    _validate_fields(req)
    rgba, image_path = _decode_image(req["image"], request_path)
    width, height = rgba.size
    roi = _validate_roi(req.get("roi"), width, height)
    bar_color, tolerance, orientation, min_length = _validate_options(req)
    x0, y0, x1, y1 = roi
    pixels = rgba.load()

    counts = Counter()
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b, a = pixels[x, y]
            if a != 255:
                raise ProbeError("transparent pixels in ROI are not supported (alpha != 255)")
            counts[(r, g, b)] += 1
    if not counts:
        raise ProbeError("no pixels in ROI")

    if bar_color is None:
        most = counts.most_common(2)
        background = most[0][0]
        if len(most) > 1 and most[1][1] == most[0][1]:
            raise ProbeError("ambiguous dominant background colour in ROI (tie)")
        background_for_output = list(background)
        color_source = "dominant_background_contrast"

        def is_foreground(rgb):
            return not _close(rgb, background, tolerance)
    else:
        background = bar_color
        background_for_output = None
        color_source = "explicit_bar_color"

        def is_foreground(rgb):
            return _close(rgb, background, tolerance)

    foreground = set()
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b, a = pixels[x, y]
            if is_foreground((r, g, b)):
                foreground.add((x, y))
    if not foreground:
        raise ProbeError("no foreground pixels in ROI match the scale-bar colour rule")

    remaining = set(foreground)
    components = []
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        points = []
        while stack:
            cx, cy = stack.pop()
            points.append((cx, cy))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    q = (cx + dx, cy + dy)
                    if q in remaining:
                        remaining.remove(q)
                        stack.append(q)
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        w = xmax - xmin + 1
        h = ymax - ymin + 1
        solid = len(points) == w * h
        length = max(w, h)
        thickness = min(w, h)
        if w > h:
            long_axis = "x"
        elif h > w:
            long_axis = "y"
        else:
            long_axis = "square"
        components.append({
            "xmin": xmin, "xmax": xmax, "ymin": ymin, "ymax": ymax,
            "w": w, "h": h, "area": len(points), "solid": solid,
            "length": length, "thickness": thickness, "long_axis": long_axis,
            "aspect": length / thickness if thickness else 0.0,
        })

    bar_like = [c for c in components
                if c["solid"] and c["length"] >= min_length
                and c["aspect"] >= MIN_ASPECT - 1e-12]
    if orientation != "auto":
        wrong = [c for c in bar_like if c["long_axis"] != orientation]
        if wrong:
            raise ProbeError("scale bar orientation does not match requested orientation")
        bar_like = [c for c in bar_like if c["long_axis"] == orientation]
    if not bar_like:
        solid_long = [c for c in components
                      if c["solid"] and c["length"] >= min_length]
        if solid_long:
            raise ProbeError("solid rectangle is too thick or ambiguous (aspect ratio below %.1f)" % MIN_ASPECT)
        solid_any = [c for c in components if c["solid"]]
        if solid_any:
            if any(c["length"] < min_length for c in solid_any):
                raise ProbeError("no solid scale bar reaches min_length_px")
        if components:
            raise ProbeError("no solid axis-aligned scale-bar rectangle (possible touching, diagonal, or non-solid component)")
        raise ProbeError("no foreground component found in ROI")
    if len(bar_like) > 1:
        raise ProbeError("multiple solid scale bar candidates in ROI; refusing to select one")

    c = bar_like[0]
    if (c["xmin"] <= x0 or c["xmax"] >= x1 - 1
            or c["ymin"] <= y0 or c["ymax"] >= y1 - 1):
        raise ProbeError("scale bar touches ROI or image edge (possible clipping)")

    color_counts = Counter()
    for y in range(c["ymin"], c["ymax"] + 1):
        for x in range(c["xmin"], c["xmax"] + 1):
            r, g, b, a = pixels[x, y]
            color_counts[(r, g, b)] += 1
    most_colors = color_counts.most_common(2)
    if len(most_colors) > 1 and most_colors[1][1] == most_colors[0][1]:
        raise ProbeError("ambiguous bar colour (tie between distinct RGB values)")
    color = list(most_colors[0][0])

    if c["long_axis"] == "x":
        orientation_out = "x"
        mid = (c["ymin"] + c["ymax"]) / 2.0
        p1 = [c["xmin"] - 0.5, mid]
        p2 = [c["xmax"] + 0.5, mid]
        length_pixels = c["w"]
        thickness_pixels = c["h"]
    else:
        orientation_out = "y"
        mid = (c["xmin"] + c["xmax"]) / 2.0
        p1 = [mid, c["ymin"] - 0.5]
        p2 = [mid, c["ymax"] + 0.5]
        length_pixels = c["h"]
        thickness_pixels = c["w"]

    return {
        "status": "answered",
        "reason": None,
        "measurement_kind": "pixel_geometry_only",
        "image_size": [width, height],
        "roi": roi,
        "orientation": orientation_out,
        "p1": p1,
        "p2": p2,
        "length_pixels": length_pixels,
        "thickness_pixels": thickness_pixels,
        "bbox_px": [c["xmin"], c["ymin"], c["xmax"] + 1, c["ymax"] + 1],
        "aspect_ratio": c["aspect"],
        "color": color,
        "background_color": background_for_output,
        "color_source": color_source,
        "color_tolerance": tolerance,
        "min_length_px": min_length,
        "endpoint_uncertainty_px": ENDPOINT_UNCERTAINTY,
        "length_uncertainty_px": LENGTH_UNCERTAINTY,
        "note": "Pixel geometry only; no physical length or unit inferred. Feed p1/p2 or pixel_length to scale_bar.py together with a separately verified physical scale label.",
        "uncertainties": UNCERTAINTIES,
    }


def refusal(reason):
    return {
        "status": "insufficient_evidence",
        "reason": reason,
        "uncertainties": UNCERTAINTIES,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        result = analyze(request, args.request)
    except Exception as exc:
        result = refusal(str(exc))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "scale_bar_probe.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    raise SystemExit(0 if result["status"] == "answered" else 2)
