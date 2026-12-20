#!/usr/bin/env python3
"""Validate multi-panel figure geometry and convert points to panel-local pixels.

Reads a JSON request with `panels` and `items`:

* every panel has a unique non-empty id and a finite legal half-open bbox
  `[x_min, y_min, x_max, y_max)` with x_min < x_max and y_min < y_max;
  panel bboxes must be pairwise disjoint (touching edges are allowed because
  the ranges are half-open);
* each item names the panel it claims and an integer/float pixel position;
  a point is inside a panel when x_min <= x < x_max and y_min <= y < y_max.
  Valid items get `local_x_pixel = x_pixel - x_min` and
  `local_y_pixel = y_pixel - y_min`.

Refused items carry only id/panel/reason/status and never a numeric reading.
Reasons: unknown_panel, outside_panel (in no panel at all),
cross_panel_mismatch (inside another panel), invalid_coordinates,
duplicate_item_id, invalid_item/invalid_item_id.  Invalid panel definitions
refuse the whole request.  Exit 0 = answered (all items valid), exit 2 =
partial (some valid items kept) or insufficient_evidence (none valid or
request-level error).
"""
import argparse
import json
import math
import sys
from pathlib import Path


class ScopeRefusal(Exception):
    pass


def finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise ScopeRefusal(f"{label} must be a finite number")
    return float(value)


def parse_panels(raw):
    if not isinstance(raw, list) or not raw:
        raise ScopeRefusal("panels must be a non-empty array")
    panels = []
    by_id = {}
    for index, item in enumerate(raw):
        label = f"panels[{index}]"
        if not isinstance(item, dict):
            raise ScopeRefusal(f"{label} must be an object")
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip():
            raise ScopeRefusal(f"{label}.id must be a non-empty string")
        if ident in by_id:
            raise ScopeRefusal(f"{label}.id duplicates panel {ident!r}")
        bbox = item.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            raise ScopeRefusal(f"{label}.bbox must be [x_min, y_min, x_max, y_max]")
        x0, y0, x1, y1 = [finite_number(bbox[i], f"{label}.bbox[{i}]") for i in range(4)]
        if not (x0 < x1 and y0 < y1):
            raise ScopeRefusal(
                f"{label}.bbox must satisfy x_min < x_max and y_min < y_max")
        for other in panels:
            ox0, oy0, ox1, oy1 = other["bbox"]
            if ox0 < x1 and x0 < ox1 and oy0 < y1 and y0 < oy1:
                raise ScopeRefusal(
                    f"panels {other['id']!r} and {ident!r} overlap; panel bboxes must be disjoint")
        panel = {
            "id": ident,
            "bbox": [x0, y0, x1, y1],
            "origin": [x0, y0],
            "width": x1 - x0,
            "height": y1 - y0,
        }
        panels.append(panel)
        by_id[ident] = panel
    return panels, by_id


def contains(bbox, x, y):
    return bbox[0] <= x < bbox[2] and bbox[1] <= y < bbox[3]


UNCERTAINTIES = [
    "Panel bboxes are half-open pixel ranges [x_min, y_min, x_max, y_max): x_min/y_min "
    "are inclusive and x_max/y_max are exclusive, so a point on a shared edge belongs "
    "only to the panel whose x_min or y_min equals that coordinate.",
    "Panel bboxes must be pairwise disjoint; touching edges are allowed, overlapping "
    "panels or duplicate ids refuse the whole request.",
    "local_x_pixel/local_y_pixel are relative to the claimed panel origin only; they "
    "are not data values.  Axis calibration must use that panel's own calibrate.py "
    "anchors and never another panel's axes.",
    "Anti-aliased panel borders and manual bbox transcription can shift the frame by "
    "about 1 pixel; refused items never receive numeric coordinates.",
]


def refusal_payload(case_id, reason):
    return {
        "case_id": case_id,
        "status": "insufficient_evidence",
        "reading_method": "panel_bbox_half_open_scope",
        "panels": [],
        "items": [],
        "refused_items": [],
        "reason": str(reason),
        "uncertainties": list(UNCERTAINTIES),
    }


def scope(request):
    if not isinstance(request, dict):
        raise ScopeRefusal("request must be a JSON object")
    panels, by_id = parse_panels(request.get("panels"))
    raw_items = request.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ScopeRefusal("items must be a non-empty array")
    valid = []
    refused = []
    seen_ids = set()
    for index, item in enumerate(raw_items):
        fallback = f"items[{index}]"
        if not isinstance(item, dict):
            refused.append({"id": fallback, "panel": None,
                            "reason": "invalid_item", "status": "refused"})
            continue
        ident = item.get("id")
        panel_claim = item.get("panel")
        panel_out = panel_claim if isinstance(panel_claim, str) and panel_claim.strip() else None
        if not isinstance(ident, str) or not ident.strip():
            refused.append({"id": fallback, "panel": panel_out,
                            "reason": "invalid_item_id", "status": "refused"})
            continue
        if panel_out is None or panel_claim not in by_id:
            refused.append({"id": ident, "panel": panel_out,
                            "reason": "unknown_panel", "status": "refused"})
            continue
        if ident in seen_ids:
            refused.append({"id": ident, "panel": panel_out,
                            "reason": "duplicate_item_id", "status": "refused"})
            continue
        try:
            x = finite_number(item.get("x_pixel"), f"items[{index}].x_pixel")
            y = finite_number(item.get("y_pixel"), f"items[{index}].y_pixel")
        except ScopeRefusal:
            refused.append({"id": ident, "panel": panel_out,
                            "reason": "invalid_coordinates", "status": "refused"})
            continue
        seen_ids.add(ident)
        panel = by_id[panel_claim]
        if contains(panel["bbox"], x, y):
            valid.append({
                "id": ident,
                "panel": panel_claim,
                "x_pixel": x,
                "y_pixel": y,
                "panel_bbox": panel["bbox"],
                "panel_origin": panel["origin"],
                "local_x_pixel": x - panel["bbox"][0],
                "local_y_pixel": y - panel["bbox"][1],
                "coordinate_space": "panel_local_pixel",
            })
        elif any(contains(other["bbox"], x, y)
                 for other in panels if other["id"] != panel_claim):
            refused.append({"id": ident, "panel": panel_out,
                            "reason": "cross_panel_mismatch", "status": "refused"})
        else:
            refused.append({"id": ident, "panel": panel_out,
                            "reason": "outside_panel", "status": "refused"})

    if not valid:
        status = "insufficient_evidence"
        reason = "all_items_refused"
    elif refused:
        status = "partial"
        reason = "some_items_refused"
    else:
        status = "answered"
        reason = None
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "status": status,
        "reading_method": "panel_bbox_half_open_scope",
        "panels": panels,
        "items": valid,
        "refused_items": refused,
        "reason": reason,
        "uncertainties": list(UNCERTAINTIES),
    }
    fig_id = request.get("fig_id")
    if isinstance(fig_id, str) and fig_id.strip():
        payload["fig_id"] = fig_id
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
        payload, status = scope(request)
        code = 0 if status == "answered" else 2
    except (ScopeRefusal, ValueError, OSError, TypeError) as exc:
        payload = refusal_payload(case_id, exc)
        status = "insufficient_evidence"
        code = 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "panel_scope.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    print(json.dumps({"status": payload["status"], "items": len(payload["items"]),
                      "refused_items": len(payload["refused_items"])},
                     ensure_ascii=False))
    sys.exit(code)


if __name__ == "__main__":
    main()
