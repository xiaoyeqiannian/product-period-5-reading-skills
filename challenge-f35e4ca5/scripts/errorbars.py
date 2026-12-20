#!/usr/bin/env python3
import argparse
import csv
import json
import re
from pathlib import Path

from calibrate import convert, finite_number, fit_axis


SEMANTICS_SYNONYMS = {
    "sd": "SD",
    "standard deviation": "SD",
    "standard deviation (sd)": "SD",
    "std dev": "SD",
    "s.d.": "SD",
    "se": "SE",
    "sem": "SE",
    "standard error": "SE",
    "standard error (se)": "SE",
    "standard error of the mean": "SE",
    "s.e.": "SE",
    "95% confidence interval": "95% CI",
    "90% confidence interval": "90% CI",
    "99% confidence interval": "99% CI",
    "range": "range",
    "min-max": "range",
    "min\u2013max": "range",
    "not reported": "not_reported",
    "not_reported": "not_reported",
}
CI_VALUE = re.compile(r"^(\d+(?:\.\d+)?)\s*%\s*ci$", re.I)
SEMANTICS_TERM = re.compile(
    r"\b(standard deviation of the mean|standard deviation|standard error of the mean|"
    r"standard error|interquartile range|not reported|not_reported|SD|SE|SEM|IQR|range)\b",
    re.I,
)
SEMANTICS_CI = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:CI|confidence interval)\b", re.I)
FIGURE = re.compile(r"^\s*Fig(?:ure)?\.?\s*(\d+)([A-Za-z])?(?![A-Za-z])\s*(.*)$", re.I | re.S)
LOCATION = re.compile(
    r"^\s*Fig(?:ure)?\.?\s*(\d+)(?:\s*([A-Za-z])\b)?(?:\s+panel\s+([A-Za-z])\b)?(?:\s+(.*))?$",
    re.I | re.S,
)


def normalize_semantics(text):
    if not isinstance(text, str):
        return None
    value = " ".join(text.strip().rstrip(".").split())
    if not value:
        return None
    match = CI_VALUE.fullmatch(value)
    if match:
        return match.group(1) + "% CI"
    return SEMANTICS_SYNONYMS.get(value.casefold())


def parse_location(source_location):
    match = LOCATION.fullmatch(source_location.strip())
    if not match:
        return None
    panel = match.group(3) or match.group(2)
    rest = match.group(4) or ""
    pos = re.search(r"\b(left|middle|center|right)\b", rest, re.I)
    position = None
    if pos:
        position = "middle" if pos.group(1).casefold() == "center" else pos.group(1).casefold()
    return {"figure": int(match.group(1)), "panel": panel.upper() if panel else None,
            "position": position}


def split_definitions(text):
    return [part.strip() for part in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", text.strip()) if part.strip()]


def legacy_expected(source):
    tokens = set()
    for match in SEMANTICS_CI.finditer(source):
        tokens.add(match.group(1) + "% CI")
    for match in SEMANTICS_TERM.finditer(source):
        canonical = normalize_semantics(match.group(1))
        if canonical:
            tokens.add(canonical)
    if len(tokens) == 1:
        return next(iter(tokens))
    if not tokens:
        raise ValueError("semantics_parse_failed: no recognized statistical definition in semantics_source")
    raise ValueError("semantics_ambiguous: legacy caption mentions multiple definitions without a figure/position binding: %s" % sorted(tokens))


def resolve_caption_semantics(semantics_source, source_location):
    source = " ".join(semantics_source.strip().split())
    refs = list(re.finditer(r"\bfig(?:ure)?s?\.?\s*\d+", source, re.I))
    if len(refs) > 1 or (refs and re.match(r"\s*(?:[,/&–-]|and)\s*\d+", source[refs[0].end():], re.I)):
        raise ValueError("semantics_ambiguous: multiple figure references")
    figure = FIGURE.match(source[refs[0].start():] if refs else source)
    if refs and not figure:
        raise ValueError("semantics_scope_missing: malformed figure reference")
    if not figure:
        return legacy_expected(source), "legacy_single_definition"
    fig = int(figure.group(1))
    caption_panel = figure.group(2).upper() if figure.group(2) else None
    rest = figure.group(3).lstrip(" .,:;-").strip()
    rest = re.sub(r"\.\s*$", "", rest).strip()
    target = parse_location(source_location)
    if target is None:
        raise ValueError("semantics_scope_missing: source_location does not identify a figure/panel/position: %s" % source_location)
    if target["figure"] != fig:
        raise ValueError("source_mismatch: caption figure %d does not match source_location figure %d (%s)" % (fig, target["figure"], source_location))

    def require_panel(required):
        if required:
            if not target["panel"]:
                raise ValueError("semantics_scope_missing: caption is scoped to panel %s but source_location has no panel (%s)" % (required, source_location))
            if target["panel"] != required:
                raise ValueError("semantics_scope_mismatch: caption is scoped to panel %s but source_location is panel %s (%s)" % (required, target["panel"], source_location))

    def require_position(expected_position):
        if not target["position"]:
            raise ValueError("semantics_scope_missing: source_location has no bar position (%s)" % source_location)
        if target["position"] != expected_position:
            raise ValueError("semantics_scope_mismatch: caption defines %s bars but source_location is %s (%s)" % (expected_position, target["position"], source_location))

    # Fig. 2A. Left, middle and right bars indicate SD, 95% CI and SE, respectively.
    m = re.fullmatch(
        r"left\s*,\s*middle\s+and\s+right\s+bars?\s+(?:indicate|show|represent|denote|are)\s+(.+?)\s*,\s*respectively",
        rest, re.I)
    if m:
        definitions = split_definitions(m.group(1))
        if len(definitions) != 3:
            raise ValueError("semantics_parse_failed: expected three position definitions, got %d" % len(definitions))
        values = [normalize_semantics(item) for item in definitions]
        if any(value is None for value in values):
            raise ValueError("semantics_parse_failed: unrecognized statistical definition in %r" % definitions)
        mapping = {"left": values[0], "middle": values[1], "right": values[2]}
        require_panel(caption_panel)
        if not target["position"]:
            raise ValueError("semantics_scope_missing: source_location has no bar position (%s)" % source_location)
        if target["position"] not in mapping:
            raise ValueError("semantics_scope_mismatch: caption does not define %s bars (%s)" % (target["position"], source_location))
        return mapping[target["position"]], "position_mapping"

    # Fig. 1. In panel B, right bars show SD. In all other panels, right bars show SE.
    m = re.fullmatch(
        r"in\s+panel\s+([A-Za-z])\s*,\s*(left|middle|right)\s+bars?\s+(?:show|indicate|represent|denote|are)\s+([^.;]+?)\s*\.\s*"
        r"in\s+all\s+other\s+panels\s*,\s*(left|middle|right)\s+bars?\s+(?:show|indicate|represent|denote|are)\s+([^.;]+)",
        rest, re.I)
    if m:
        exception_panel = m.group(1).upper()
        exception_pos = m.group(2).lower()
        default_pos = m.group(4).lower()
        exception_value = normalize_semantics(m.group(3))
        default_value = normalize_semantics(m.group(5))
        if exception_value is None or default_value is None:
            raise ValueError("semantics_parse_failed: unrecognized statistical definition in panel-exception caption")
        if exception_pos != default_pos:
            raise ValueError("semantics_ambiguous: panel exception and default clauses refer to different bar positions")
        require_panel(caption_panel)
        if not target["panel"]:
            raise ValueError("semantics_scope_missing: panel-specific caption requires a panel in source_location (%s)" % source_location)
        require_position(exception_pos)
        expected = exception_value if target["panel"] == exception_panel else default_value
        return expected, "panel_exception_first"

    # Fig. 1. Right bars show SD in all panels except panel A, where they show SE.
    m = re.fullmatch(
        r"(left|middle|right)\s+bars?\s+(?:show|indicate|represent|denote|are)\s+([^.;]+?)\s+"
        r"in\s+all\s+panels\s+except\s+(?:in\s+)?panel\s+([A-Za-z])\s*,?\s*where\s+they\s+"
        r"(?:show|indicate|represent|denote|are)\s+([^.;]+)",
        rest, re.I)
    if m:
        position = m.group(1).lower()
        base_value = normalize_semantics(m.group(2))
        exception_panel = m.group(3).upper()
        exception_value = normalize_semantics(m.group(4))
        if base_value is None or exception_value is None:
            raise ValueError("semantics_parse_failed: unrecognized statistical definition in except-panel caption")
        require_panel(caption_panel)
        if not target["panel"]:
            raise ValueError("semantics_scope_missing: panel exception caption requires a panel in source_location (%s)" % source_location)
        require_position(position)
        expected = exception_value if target["panel"] == exception_panel else base_value
        return expected, "panel_except_clause"

    # Fig. 1, all panels. Right bars show SE. / Fig. 1 panel A only. ... / Fig. 1. Right bars show SD.
    m = re.fullmatch(
        r"(?:(all\s+panels)\s*[.,]?\s*)?(?:(panel\s+([A-Za-z])\s+only)\s*[.,]?\s*)?"
        r"(left|middle|right)\s+bars?\s+(?:show|indicate|represent|denote|are)\s+(.+)",
        rest, re.I)
    if m:
        all_panels, only_scope, only_panel, position, raw_value = (
            m.group(1), m.group(2), m.group(3), m.group(4).lower(), m.group(5))
        if all_panels and only_scope:
            raise ValueError("semantics_ambiguous: caption declares both all-panels and single-panel scope")
        value = normalize_semantics(raw_value)
        if value is None:
            raise ValueError("semantics_parse_failed: unrecognized statistical definition %r" % raw_value)
        required_panel = only_panel.upper() if only_panel else caption_panel
        require_panel(required_panel)
        require_position(position)
        return value, "figure_scope_clause"

    raise ValueError("semantics_parse_failed: unrecognized caption structure: %s" % semantics_source)


def bind_interval_semantics(declared, semantics_source, source_location):
    expected, rule = resolve_caption_semantics(semantics_source, source_location)
    declared_value = normalize_semantics(declared) or " ".join(declared.strip().rstrip(".").split()).casefold()
    if declared_value != expected:
        raise ValueError(
            "semantics_conflict: caption (%s) defines '%s' for %s but error_semantics is '%s'"
            % (rule, expected, source_location, declared))
    return expected, rule


def read_interval(interval, index, axis):
    if not isinstance(interval, dict):
        raise ValueError(f"intervals[{index}] must be an object")
    prefix = f"intervals[{index}]"
    interval_id = str(interval.get("id", f"I{index + 1}"))
    for key in ("error_semantics", "semantics_source", "source_location"):
        if not isinstance(interval.get(key), str):
            raise ValueError(f"{prefix}.{key} requires text")
    semantics = str(interval.get("error_semantics", "")).strip()
    semantics_source = str(interval.get("semantics_source", "")).strip()
    source_location = str(interval.get("source_location", "")).strip()
    if not semantics:
        raise ValueError(f"{prefix}.error_semantics is required; use not_reported when the source does not define it")
    if not semantics_source:
        raise ValueError(f"{prefix}.semantics_source is required")
    if not source_location:
        raise ValueError(f"{prefix}.source_location is required")
    bound_semantics, binding_rule = bind_interval_semantics(semantics, semantics_source, source_location)
    pixels = {}
    uncertainties = {}
    readings = {}
    for name in ("center", "lower", "upper"):
        pixels[name] = finite_number(interval.get(f"{name}_pixel"), f"{prefix}.{name}_pixel")
        uncertainties[name] = finite_number(
            interval.get(f"{name}_pixel_uncertainty", axis["default_uncertainty"]),
            f"{prefix}.{name}_pixel_uncertainty",
        )
        if uncertainties[name] < 0:
            raise ValueError(f"{prefix}.{name}_pixel_uncertainty must be non-negative")
        value, uncertainty = convert(pixels[name], uncertainties[name], axis)
        readings[name] = value
        readings[f"{name}_uncertainty_1sigma"] = uncertainty
    if not readings["lower"] <= readings["center"] <= readings["upper"]:
        raise ValueError(f"{prefix} must satisfy lower <= center <= upper after axis conversion")
    return {
        "id": interval_id,
        "axis": str(axis["name"]),
        "center": readings["center"],
        "lower": readings["lower"],
        "upper": readings["upper"],
        "minus": readings["center"] - readings["lower"],
        "plus": readings["upper"] - readings["center"],
        "unit": axis["unit"],
        "center_uncertainty_1sigma": readings["center_uncertainty_1sigma"],
        "lower_uncertainty_1sigma": readings["lower_uncertainty_1sigma"],
        "upper_uncertainty_1sigma": readings["upper_uncertainty_1sigma"],
        "error_semantics": bound_semantics,
        "semantics_source": semantics_source,
        "source_location": source_location,
        "source_pixels": pixels,
        "pixel_uncertainties": uncertainties,
        "kind": "approximate_reading",
    }


def main():
    parser = argparse.ArgumentParser(description="Digitize error-bar centers and bounds without symmetrizing log-axis intervals")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    axis_input = request.get("axis")
    if not isinstance(axis_input, dict):
        raise ValueError("axis must be an object")
    axis_name = str(axis_input.get("name", "")).strip()
    if axis_name not in ("x", "y"):
        raise ValueError("axis.name must be x or y")
    axis = fit_axis(axis_input, "axis")
    axis["name"] = axis_name
    intervals = request.get("intervals")
    if not isinstance(intervals, list) or not intervals:
        raise ValueError("intervals must be a non-empty array")
    results, refused = [], []
    for index, item in enumerate(intervals):
        try:
            results.append(read_interval(item, index, axis))
        except (ValueError, ArithmeticError) as exc:
            refused.append({"index": index, "id": item.get("id", f"I{index+1}") if isinstance(item, dict) else None,
                            "reason": str(exc), "status": "insufficient_evidence"})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "status": "answered" if not refused else ("partial" if results else "insufficient_evidence"),
        "refused_intervals": refused,
        "reading_method": "per_endpoint_axis_calibration_without_interval_symmetrization",
        "axis": {
            "name": axis["name"],
            "scale": axis["scale"],
            "unit": axis["unit"],
            "anchor_count": axis["anchor_count"],
            "anchor_residual_rmse": axis["rmse"],
            "residual_unit": axis["unit"] if axis["scale"] == "linear" else "log10(value)",
        },
        "intervals": results,
        "uncertainties": [
            "Centers and bounds are approximate readings; their 1-sigma uncertainties combine pixel localization and anchor residuals.",
            "Minus and plus are geometric differences between converted readings, not newly reported statistical uncertainties.",
            "Error semantics are bound to the supplied semantics_source and source_location and checked against error_semantics; conflicting, unparsed, or ambiguous definitions are refused.",
            "Systematic errors from axis-label OCR, endpoint selection, distortion, and series assignment are not included.",
        ],
    }
    (args.output_dir / "errorbars.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = [
        "id", "axis", "center", "lower", "upper", "minus", "plus", "unit",
        "center_uncertainty_1sigma", "lower_uncertainty_1sigma", "upper_uncertainty_1sigma",
        "error_semantics", "semantics_source", "source_location", "source_pixels", "pixel_uncertainties", "kind",
    ]
    with (args.output_dir / "errorbars.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)
    print(json.dumps({"intervals": len(results), "output_dir": str(args.output_dir)}, ensure_ascii=False))

    if refused:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
