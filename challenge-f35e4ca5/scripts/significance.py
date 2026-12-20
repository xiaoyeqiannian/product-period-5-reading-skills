#!/usr/bin/env python3
"""Bind significance brackets to the groups under their endpoints (stdlib only).

Reads a JSON request with the observed group positions, bracket rows and
literal marker labels.  Each bracket endpoint is matched to the group whose
x pixel lies within `endpoint_tolerance_px`; a bracket is never assigned by its
midpoint, so a wide nested bracket (A-D) above a narrow one (B-C) keeps its own
comparison pair.  Asterisks / `ns` / p-value strings are preserved verbatim and
never converted into p values.

Brackets may give explicit `left_pixel`/`right_pixel`, or only `y_pixel` with
an `image` path: the row is scanned for the horizontal bracket line and both
endpoints must carry a visible vertical tick.  Missing, clipped, occluded or
off-group endpoints, missing labels and same-group endpoints refuse the whole
request (`status="insufficient_evidence"`, `comparisons=[]`, exit 2).
"""
import argparse
import json
import math
import sys
from pathlib import Path

try:
    from calibrate import SegmentRefusal, convert_axis, prepare_axis
except ImportError:  # pragma: no cover - scripts are shipped together
    SegmentRefusal = Exception
    convert_axis = None
    prepare_axis = None


class BracketRefusal(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise BracketRefusal(f"{label} must be a finite number")
    return float(value)


def parse_groups(raw):
    if not isinstance(raw, list) or not raw:
        raise BracketRefusal("groups must be a non-empty array")
    groups = []
    seen_ids = set()
    for index, item in enumerate(raw):
        label = f"groups[{index}]"
        if not isinstance(item, dict):
            raise BracketRefusal(f"{label} must be an object")
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip():
            raise BracketRefusal(f"{label}.id must be a non-empty string")
        if ident in seen_ids:
            raise BracketRefusal(f"{label}.id duplicates group {ident!r}")
        seen_ids.add(ident)
        x_pixel = finite_number(item.get("x_pixel"), f"{label}.x_pixel")
        groups.append({"id": ident, "x_pixel": x_pixel})
    groups.sort(key=lambda g: (g["x_pixel"], g["id"]))
    for left, right in zip(groups, groups[1:]):
        if left["x_pixel"] == right["x_pixel"]:
            raise BracketRefusal(
                f"groups {left['id']!r} and {right['id']!r} share x_pixel {left['x_pixel']}")
    return groups


def dark_runs(image, y_pixel):
    """Return contiguous dark runs on the bracket row."""
    from PIL import Image  # Pillow is available in the runner; scan is optional.

    y = int(round(y_pixel))
    if y < 0 or y >= image.height:
        raise BracketRefusal(f"bracket y_pixel {y_pixel} is outside the image height")
    xs = []
    for x in range(image.width):
        r, g, b = image.getpixel((x, y))[:3]
        if (r + g + b) / 3.0 < 100:
            xs.append(x)
    runs = []
    if xs:
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
            else:
                runs.append((start, prev))
                start = prev = x
        runs.append((start, prev))
    return runs


def has_tick(image, x_pixel, y_pixel):
    x = int(round(x_pixel))
    if x < 0 or x >= image.width:
        return False
    y0 = int(round(y_pixel))
    for y in range(y0 + 1, min(y0 + 9, image.height)):
        r, g, b = image.getpixel((x, y))[:3]
        if (r + g + b) / 3.0 < 100:
            return True
    return False


def scan_endpoints(image_path, y_pixel, label):
    if not image_path:
        raise BracketRefusal(
            f"{label} has no left_pixel/right_pixel and no image path for row scanning")
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise BracketRefusal(f"{label} row scanning requires Pillow: {exc}")
    path = Path(image_path)
    if not path.exists():
        raise BracketRefusal(f"{label} image does not exist: {image_path}")
    image = Image.open(path).convert("RGB")
    runs = [run for run in dark_runs(image, y_pixel) if run[1] - run[0] >= 2]
    if len(runs) != 1:
        raise BracketRefusal(
            f"{label} row y={y_pixel} has {len(runs)} dark line runs; cannot identify one bracket")
    left, right = runs[0]
    if left <= 0 or right >= image.width - 1:
        raise BracketRefusal(f"{label} bracket is clipped at the image edge")
    if not has_tick(image, left, y_pixel) or not has_tick(image, right, y_pixel):
        raise BracketRefusal(
            f"{label} bracket endpoint tick is missing or occluded (clipped/covered)")
    return float(left), float(right)


def bind_endpoint(pixel, side, groups, tolerance):
    matches = [g for g in groups if abs(g["x_pixel"] - pixel) <= tolerance]
    if not matches:
        raise BracketRefusal(
            f"{side} endpoint pixel {pixel:g} is not within {tolerance:g}px of any group")
    if len(matches) > 1:
        ids = ", ".join(g["id"] for g in matches)
        raise BracketRefusal(
            f"{side} endpoint pixel {pixel:g} is within tolerance of multiple groups ({ids})")
    return matches[0]


def parse_brackets(raw, image_path, groups, tolerance):
    if not isinstance(raw, list) or not raw:
        raise BracketRefusal("brackets must be a non-empty array")
    seen_ids = set()
    parsed = []
    for index, item in enumerate(raw):
        label = f"brackets[{index}]"
        if not isinstance(item, dict):
            raise BracketRefusal(f"{label} must be an object")
        ident = str(item.get("id", f"bracket-{index + 1}"))
        if ident in seen_ids:
            raise BracketRefusal(f"{label}.id duplicates bracket {ident!r}")
        seen_ids.add(ident)
        y_pixel = finite_number(item.get("y_pixel"), f"{label}.y_pixel")
        marker = item.get("label")
        if not isinstance(marker, str) or not marker.strip():
            raise BracketRefusal(f"{label} ({ident}) label is missing or empty")
        has_left = item.get("left_pixel") is not None
        has_right = item.get("right_pixel") is not None
        if has_left != has_right:
            raise BracketRefusal(f"{label} ({ident}) must give both left_pixel and right_pixel")
        if has_left and has_right:
            left = finite_number(item.get("left_pixel"), f"{label}.left_pixel")
            right = finite_number(item.get("right_pixel"), f"{label}.right_pixel")
        else:
            left, right = scan_endpoints(image_path, y_pixel, f"{label} ({ident})")
        if left > right:
            raise BracketRefusal(f"{label} ({ident}) left_pixel exceeds right_pixel")
        if left == right:
            raise BracketRefusal(f"{label} ({ident}) endpoints are identical")
        left_group = bind_endpoint(left, "left", groups, tolerance)
        right_group = bind_endpoint(right, "right", groups, tolerance)
        if left_group["id"] == right_group["id"]:
            raise BracketRefusal(
                f"{label} ({ident}) binds both endpoints to the same group {left_group['id']!r}")
        parsed.append({
            "id": ident,
            "y_pixel": y_pixel,
            "left_pixel": left,
            "right_pixel": right,
            "left_group": left_group,
            "right_group": right_group,
            "label": marker,
            "p_value_reported": item.get("p_value"),
        })
    parsed.sort(key=lambda b: (b["y_pixel"], b["left_pixel"], b["right_pixel"], b["id"]))
    return parsed


def nesting_depth(bracket, parsed):
    lx, rx = bracket["left_group"]["x_pixel"], bracket["right_group"]["x_pixel"]
    depth = 0
    for other in parsed:
        if other is bracket:
            continue
        olx, orx = other["left_group"]["x_pixel"], other["right_group"]["x_pixel"]
        if olx <= lx and orx >= rx and (olx < lx or orx > rx):
            depth += 1
    return depth


def y_value_for(y_pixel, axes):
    if not isinstance(axes, dict) or "y" not in axes or prepare_axis is None:
        return None, None
    axis = prepare_axis(axes["y"], "axes.y")
    value, _uncertainty, _segment, unit = convert_axis(y_pixel, 0, axis, "axes.y")
    return value, unit


def build_payload(case_id, groups, comparisons, refused, reason, uncertainties):
    return {
        "case_id": case_id,
        "status": "answered" if not refused else "insufficient_evidence",
        "reading_method": "endpoint_pixel_group_binding_with_literal_markers",
        "groups": groups,
        "comparisons": comparisons if not refused else [],
        "refused_brackets": refused,
        "reason": reason,
        "uncertainties": uncertainties,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Bind significance brackets to endpoint groups without converting markers")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    base_uncertainties = [
        "Comparison groups are bound from the supplied group x pixels and bracket endpoint pixels; midpoint proximity is never used.",
        "Marker text (asterisks, ns, or a reported p value) is preserved verbatim and is not converted into a p value.",
        "Group x pixels and bracket endpoints must be read from the actual figure; OCR/geometry errors are not covered.",
    ]
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        if not isinstance(request, dict):
            raise BracketRefusal("request must be a JSON object")
        case_id = request.get("case_id", "not_reported")
        groups = parse_groups(request.get("groups"))
        tolerance = finite_number(
            request.get("endpoint_tolerance_px", 3.0), "endpoint_tolerance_px")
        if tolerance <= 0:
            raise BracketRefusal("endpoint_tolerance_px must be positive")
        image_path = request.get("image")
        if image_path is not None and not isinstance(image_path, str):
            raise BracketRefusal("image must be a path string")
        parsed = parse_brackets(request.get("brackets"), image_path, groups, tolerance)
        axes = request.get("axes")
        comparisons = []
        for bracket in parsed:
            y_value, y_unit = (None, None)
            if axes is not None:
                y_value, y_unit = y_value_for(bracket["y_pixel"], axes)
            comparisons.append({
                "id": bracket["id"],
                "y_pixel": bracket["y_pixel"],
                "y_value": y_value,
                "y_unit": y_unit,
                "left_pixel": bracket["left_pixel"],
                "right_pixel": bracket["right_pixel"],
                "left_group": bracket["left_group"]["id"],
                "right_group": bracket["right_group"]["id"],
                "group_pair": f"{bracket['left_group']['id']}-{bracket['right_group']['id']}",
                "label": bracket["label"],
                "level": bracket["label"],
                "p_value_reported": bracket["p_value_reported"],
                "marker_interpretation": "literal_only_no_conversion",
                "nesting_depth": nesting_depth(bracket, parsed),
            })
        payload = build_payload(case_id, groups, comparisons, [], None, base_uncertainties)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "significance.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({"status": payload["status"], "comparisons": len(comparisons)},
                         ensure_ascii=False))
        return 0
    except (BracketRefusal, SegmentRefusal, ValueError, OSError) as exc:
        case_id = "not_reported"
        try:
            case_id = request.get("case_id", "not_reported") if isinstance(request, dict) else "not_reported"
        except Exception:
            pass
        payload = build_payload(
            case_id, [], [], [{"id": "request", "reason": str(exc)}], str(exc), base_uncertainties)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "significance.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({"status": "insufficient_evidence", "reason": str(exc)},
                         ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
