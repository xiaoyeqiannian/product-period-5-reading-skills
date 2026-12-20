#!/usr/bin/env python3
"""Pixel-level highlight-saturation QC for a chart image region.

This is a heuristic risk flag, not a diagnosis: near-white foreground pixels
may come from sensor saturation, specular reflection, white overlays, JPEG or
colour-management clipping, or anti-aliasing.  The tool never infers the cause.
"""
import argparse
import json
import math
from pathlib import Path

DEFAULT_TOLERANCE = 24.0
DEFAULT_MAX_CLIPPED_FRACTION = 0.05
CLIPPED_MIN_CHANNEL = 250
UNCERTAINTIES = [
    "Pixel-level heuristic risk flag only: near-white foreground pixels may "
    "result from sensor saturation, specular reflection, white overlays, "
    "JPEG/colour-management clipping or anti-aliasing; this check does not "
    "prove overexposure or identify its cause.",
    "Clipped fraction is computed only over opaque foreground pixels whose RGB "
    "distance from the estimated or supplied background exceeds "
    "background_tolerance inside the half-open ROI; transparent pixels "
    "(alpha<255) are excluded from background and foreground.  The default "
    "background is the ROI opaque mode, except that a uniformly near-white "
    "ROI whose color differs from the whole-image opaque mode uses the "
    "whole-image mode so the saturated patch is not mistaken for background.",
    "Near-white is thresholded on min(r,g,b)>=250 after RGBA conversion; alpha "
    "compositing, gamma, colour profiles and resampling are not modelled.",
]


class QCRefusal(ValueError):
    pass


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_number(value, name, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise QCRefusal(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise QCRefusal(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise QCRefusal(f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise QCRefusal(f"{name} must be <= {maximum}")
    return number


def parse_rgb(value, name):
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or not all(is_int(channel) for channel in value)):
        raise QCRefusal(f"{name} must be an RGB triple of integers 0..255")
    if any(channel < 0 or channel > 255 for channel in value):
        raise QCRefusal(f"{name} channels must be 0..255")
    return tuple(int(channel) for channel in value)


def parse_roi(value, width, height):
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or not all(is_int(v) for v in value)):
        raise QCRefusal("roi must be four integers [x_min,y_min,x_max,y_max]")
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise QCRefusal("roi must be inside the image with x_min<x_max and y_min<y_max")
    return [int(x0), int(y0), int(x1), int(y1)]


def resolve_image(raw, request_path):
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = Path(request_path).resolve().parent / path
    return candidate if candidate.exists() else path


def analyze(request, request_path):
    from PIL import Image

    if not isinstance(request, dict):
        raise QCRefusal("request must be a JSON object")
    image_raw = request.get("image")
    if not isinstance(image_raw, str) or not image_raw.strip():
        raise QCRefusal("image must be a non-empty path string")
    image_path = resolve_image(image_raw, request_path)
    if not image_path.is_file():
        raise QCRefusal(f"image not found: {image_raw}")
    tolerance = parse_number(request.get("background_tolerance", DEFAULT_TOLERANCE),
                             "background_tolerance", minimum=0.0)
    max_fraction = parse_number(request.get("max_clipped_fraction",
                                            DEFAULT_MAX_CLIPPED_FRACTION),
                                "max_clipped_fraction", minimum=0.0, maximum=1.0)
    try:
        with Image.open(image_path) as handle:
            rgba = handle.convert("RGBA")
            width, height = rgba.size
            pixels = rgba.load()
            roi_raw = request.get("roi")
            roi = ([0, 0, width, height] if roi_raw is None
                   else parse_roi(roi_raw, width, height))
            explicit_background = request.get("background")
            background = (None if explicit_background is None
                          else parse_rgb(explicit_background, "background"))
            x0, y0, x1, y1 = roi
            counts = {}
            transparent = 0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    r, g, b, alpha = pixels[x, y]
                    if alpha < 255:
                        transparent += 1
                        continue
                    key = (r, g, b)
                    counts[key] = counts.get(key, 0) + 1
            if background is None and counts:
                background = sorted(counts.items(),
                                    key=lambda item: (-item[1], item[0]))[0][0]
                # A uniformly near-white ROI on a darker chart may be the
                # saturated patch itself; using it as its own background would
                # hide the clipping.  Fall back to the whole-image opaque mode
                # only in that specific case so uniform images/ROIs stay
                # insufficient_evidence.
                if (len(counts) == 1 and min(background) >= CLIPPED_MIN_CHANNEL):
                    global_counts = {}
                    for y in range(height):
                        for x in range(width):
                            r, g, b, alpha = pixels[x, y]
                            if alpha < 255:
                                continue
                            key = (r, g, b)
                            global_counts[key] = global_counts.get(key, 0) + 1
                    if global_counts:
                        global_background = sorted(
                            global_counts.items(),
                            key=lambda item: (-item[1], item[0]))[0][0]
                        if global_background != background:
                            background = global_background
            foreground = 0
            clipped = 0
            tol2 = tolerance * tolerance
            for y in range(y0, y1):
                for x in range(x0, x1):
                    r, g, b, alpha = pixels[x, y]
                    if alpha < 255 or background is None:
                        continue
                    dr, dg, db = r - background[0], g - background[1], b - background[2]
                    if dr * dr + dg * dg + db * db <= tol2:
                        continue
                    foreground += 1
                    if min(r, g, b) >= CLIPPED_MIN_CHANNEL:
                        clipped += 1
    except QCRefusal:
        raise
    except Exception as exc:
        raise QCRefusal(f"cannot read image: {exc}")

    if foreground == 0:
        return {
            "status": "insufficient_evidence",
            "image_size": [width, height],
            "roi": roi,
            "background": list(background) if background is not None else None,
            "foreground_pixel_count": 0,
            "clipped_highlight_pixels": 0,
            "clipped_fraction": None,
            "max_clipped_fraction": max_fraction,
            "overexposed": None,
            "flags": [],
            "transparent_pixel_count": transparent,
            "reason": "no_foreground_pixels_against_background",
            "uncertainties": list(UNCERTAINTIES),
        }, "insufficient_evidence"

    fraction = clipped / foreground
    if fraction > max_fraction:
        status = "partial"
        overexposed = True
        flags = ["highlight_clipping"]
        reason = "highlight_saturation_exceeds_threshold"
    else:
        status = "answered"
        overexposed = False
        flags = []
        reason = None
    return {
        "status": status,
        "image_size": [width, height],
        "roi": roi,
        "background": list(background),
        "foreground_pixel_count": foreground,
        "clipped_highlight_pixels": clipped,
        "clipped_fraction": fraction,
        "max_clipped_fraction": max_fraction,
        "overexposed": overexposed,
        "flags": flags,
        "transparent_pixel_count": transparent,
        "reason": reason,
        "uncertainties": list(UNCERTAINTIES),
    }, status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    request = None
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        payload, status = analyze(request, args.request)
        code = 0 if status == "answered" else 2
        if isinstance(request, dict):
            fig_id = request.get("fig_id")
            if isinstance(fig_id, str) and fig_id.strip():
                payload["fig_id"] = fig_id
    except (QCRefusal, ValueError, TypeError, OSError) as exc:
        payload = {
            "status": "insufficient_evidence",
            "overexposed": None,
            "flags": [],
            "reason": str(exc),
        }
        status = "insufficient_evidence"
        code = 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "image_qc.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    print(json.dumps({"status": payload["status"],
                      "overexposed": payload.get("overexposed"),
                      "flags": payload.get("flags", [])}, ensure_ascii=False))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
