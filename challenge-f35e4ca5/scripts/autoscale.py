#!/usr/bin/env python3
"""Automatic axis-scale discrimination and tick extraction (stdlib only).

Reads a JSON request of observed tick labels (each with a pixel coordinate and
its rendered label text), classifies each numeric axis as ``linear`` or
``log10``, and emits the detected anchors that can be fed straight into
``calibrate.py``. It refuses to guess when the evidence is insufficient.

Label handling
--------------
* Superscript powers are evaluated instead of flattened: ``10²`` is 100,
  ``10⁻³`` is 0.001 and ``2×10⁻³`` is 0.002.
* Decimal commas and thousands separators are parsed by format convention:
  ``0,5`` is 0.5 while ``1 000,0`` is 1000.0. When the same text can be read
  both as a decimal comma and as thousands grouping (``1,000``), both readings
  are kept; if the axis cannot disambiguate them the axis is reported as
  ``insufficient_evidence`` rather than silently picking a magnitude.
* Axis-end multiplier/offset notes (``×10³``, ``+10⁶``) are supplied separately
  as ``multiplier`` and ``offset`` on the axis request. Scale classification is
  done on the displayed tick values and the note is applied afterwards:
  ``value = multiplier × displayed + offset``. For a log10 axis an offset is
  rejected (a multiplicative factor is a valid log-axis shift; an additive one
  is not).

Exit codes
----------
0   every supplied axis was classified with sufficient evidence
2   at least one axis lacked sufficient evidence (partial JSON still written)

The classifier never invents values: a label it cannot parse is skipped, and an
axis with too few parseable ticks, identical labels/pixels, ambiguous comma
format, or a non-monotonic value sequence is reported as
``insufficient_evidence`` rather than assigned a scale on faith. A non-numeric
(categorical) axis is reported as ``categorical`` — it is a real observation,
not a numeric scale.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

SUP_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUP_MAP = {ch: str(index) for index, ch in enumerate(SUP_DIGITS)}
SUP_MAP["⁺"] = "+"
SUP_MAP["⁻"] = "-"
SUP_RUN = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+")

SIMPLE_NUMBER = re.compile(r"^[+-]?[\d.,]+(?:[eE][+-]?\d+)?$")
POWER_FORM = re.compile(
    r"^([+-]?)(?:(.+?)\s*[×xX·*⋅]\s*)?10\s*\^\s*([+-]?\d+)$"
)


def _expand_superscripts(text):
    """Turn superscript exponent runs into ``^<digits>`` without flattening.

    ``10²`` -> ``10^2`` (never ``102``), ``10⁻³`` -> ``10^-3``.
    """
    def replace(match):
        mapped = "".join(SUP_MAP[ch] for ch in match.group(0))
        return "^" + mapped

    return SUP_RUN.sub(replace, text)


def _normalize_text(text):
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not s:
        return None
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = _expand_superscripts(s)
    # Whitespace (including narrow/thin no-break spaces) is grouping only.
    s = re.sub(r"[\s\u00a0\u2009\u202f]+", "", s)
    return s


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _grouped_to_plain(digits, separator):
    """Validate thousands grouping (1-3 leading digits, then groups of 3)."""
    if not digits:
        return None
    groups = digits.split(separator)
    if len(groups) < 2 or any(not group.isdigit() for group in groups):
        return None
    if not (1 <= len(groups[0]) <= 3):
        return None
    if any(len(group) != 3 for group in groups[1:]):
        return None
    return "".join(groups)


def _parse_simple(s):
    """Parse a plain numeric string into (mode -> value) candidates.

    Returns {} when the text is not numeric. Mode keys are ``decimal`` and
    ``grouping``; plain numbers yield the same value under both. An ambiguous
    single comma followed by three digits yields two different values.
    """
    if not SIMPLE_NUMBER.match(s):
        return {}
    mantissa = s
    exponent = 0
    exp_match = re.match(r"^(.*?)[eE]([+-]?\d+)$", s)
    if exp_match:
        mantissa, exponent = exp_match.group(1), int(exp_match.group(2))
    body = mantissa
    sign = 1.0
    if body[:1] in ("+", "-"):
        sign = -1.0 if body[0] == "-" else 1.0
        body = body[1:]
    if not body:
        return {}

    candidates = {}
    if "." in body and "," in body:
        # The last separator is the decimal mark; the other one is grouping.
        if body.rfind(",") > body.rfind("."):
            integer_part, fraction = body.rsplit(",", 1)
            plain = _grouped_to_plain(integer_part, ".") if "." in integer_part else integer_part
            if plain is None or not plain.isdigit() or not fraction.isdigit():
                return {}
            value = float(plain + "." + fraction)
        else:
            integer_part, fraction = body.rsplit(".", 1)
            plain = _grouped_to_plain(integer_part, ",") if "," in integer_part else integer_part
            if plain is None or not plain.isdigit() or not fraction.isdigit():
                return {}
            value = float(plain + "." + fraction)
        value *= sign
        if not math.isfinite(value):
            return {}
        candidates = {"decimal": value, "grouping": value}
    elif "," in body:
        if body.count(",") > 1:
            plain = _grouped_to_plain(body, ",")
            if plain is None:
                return {}
            value = sign * float(plain)
        else:
            left, right = body.split(",", 1)
            left = left or "0"
            if not right.isdigit() or not left.isdigit():
                return {}
            if len(right) == 3 and 1 <= len(left) <= 3:
                # "1,000": either 1000 (grouping) or 1.000 (decimal comma).
                grouping = sign * float(left + right)
                decimal = sign * float(left + "." + right)
                candidates = {"grouping": grouping, "decimal": decimal}
            elif right:
                candidates = {"decimal": sign * float(left + "." + right)}
            else:
                return {}
    else:
        # Plain integer or dot-decimal; multiple dots may be thousands grouping.
        if body.count(".") > 1:
            plain = _grouped_to_plain(body, ".")
            if plain is None:
                return {}
            value = sign * float(plain)
        elif "." in body:
            left, right = body.split(".", 1)
            left = left or "0"
            right = right or "0"
            if not left.isdigit() or not right.isdigit():
                return {}
            value = sign * float(left + "." + right)
        else:
            if not body.isdigit():
                return {}
            value = sign * float(body)
        if not math.isfinite(value):
            return {}
        candidates = {"decimal": value, "grouping": value}

    if exponent:
        factor = 10.0 ** exponent
        candidates = {mode: value * factor for mode, value in candidates.items()}
    return {mode: value for mode, value in candidates.items() if math.isfinite(value)}


def parse_candidates(label):
    """Parse an observed tick label into scale-independent value candidates."""
    s = _normalize_text(label)
    if not s:
        return {}
    power = POWER_FORM.match(s)
    if power:
        sign = -1.0 if power.group(1) == "-" else 1.0
        mantissa_text = power.group(2)
        exponent = int(power.group(3))
        if mantissa_text is None:
            value = sign * (10.0 ** exponent)
            return {"decimal": value, "grouping": value} if math.isfinite(value) else {}
        mantissa_candidates = _parse_simple(mantissa_text)
        factor = 10.0 ** exponent
        out = {}
        for mode, value in mantissa_candidates.items():
            result = sign * value * factor
            if math.isfinite(result):
                out[mode] = result
        return out
    return _parse_simple(s)


def normalize_label(text):
    """Compatibility helper: return a single canonical string when unambiguous."""
    candidates = parse_candidates(text)
    if not candidates:
        return None
    values = set(candidates.values())
    if len(values) != 1:
        return None
    return repr(next(iter(values)))


def parse_value(label):
    candidates = parse_candidates(label)
    if not candidates:
        return None
    values = set(candidates.values())
    if len(values) != 1:
        return None
    return next(iter(values))


def linregress(xs, ys):
    """Least-squares fit y = slope*x + intercept; return slope, intercept, r2."""
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return None, None, None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
    intercept = mean_y - slope * mean_x
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot != 0 else 1.0
    return slope, intercept, r2


def _read_note_number(spec, key, default):
    value = spec.get(key, default)
    if not _finite(value):
        raise ValueError(f"{key} must be a finite number")
    return float(value)


def classify_ticks(ticks):
    """Classify one ordered tick list. Returns a per-axis result dict."""
    parsed = []
    for tick in ticks:
        if not isinstance(tick, dict):
            continue
        candidates = parse_candidates(tick.get("label"))
        pixel = tick.get("pixel")
        if not candidates or not _finite(pixel):
            continue
        parsed.append([float(pixel), candidates, tick.get("label")])

    result = {
        "scale": None,
        "status": "answered",
        "parsed_tick_count": len(parsed),
        "anchors": [],
        "note": "",
    }

    if len(parsed) == 0:
        result["scale"] = "categorical"
        result["status"] = "answered"
        result["note"] = "no numeric tick labels; treated as a categorical axis (not digitizable)"
        return result

    if len(parsed) < 3:
        result["status"] = "insufficient_evidence"
        result["note"] = "fewer than 3 parseable ticks; cannot distinguish linear from log10"
        return result

    # Resolve comma-format convention across the whole axis. A label such as
    # "1,000" carries both readings; only an axis where every label agrees can
    # pick one. If both conventions fit and produce different values, refuse.
    mode_values = {}
    for mode in ("decimal", "grouping"):
        values = []
        complete = True
        for _, candidates, _ in parsed:
            if mode not in candidates:
                complete = False
                break
            values.append(candidates[mode])
        if complete:
            mode_values[mode] = values
    if not mode_values:
        result["status"] = "insufficient_evidence"
        result["note"] = "tick labels mix decimal-comma and thousands-grouping conventions; cannot resolve a single numeric scale"
        return result
    if len(mode_values) == 2:
        decimal_values = mode_values["decimal"]
        grouping_values = mode_values["grouping"]
        same = all(
            math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)
            for a, b in zip(decimal_values, grouping_values)
        )
        if not same:
            result["status"] = "insufficient_evidence"
            result["note"] = (
                "ambiguous tick labels: decimal comma and thousands grouping both fit with different magnitudes; "
                "check the caption or source table before reading values"
            )
            return result
    chosen_values = next(iter(mode_values.values()))
    resolved = [(pixel, value, label) for (pixel, _, label), value
                in zip(parsed, chosen_values)]

    pixels = [p for p, _, _ in resolved]
    values = [v for _, v, _ in resolved]
    if len(set(pixels)) != len(pixels):
        result["status"] = "insufficient_evidence"
        result["note"] = "duplicate pixel coordinates across ticks"
        return result
    if len(set(values)) == 1:
        result["status"] = "insufficient_evidence"
        result["note"] = "all tick labels are identical (zero value range)"
        return result

    ordered = sorted(resolved, key=lambda t: t[0])
    op = [t[0] for t in ordered]
    ov = [t[1] for t in ordered]
    increasing = all(b > a for a, b in zip(ov, ov[1:]))
    decreasing = all(b < a for a, b in zip(ov, ov[1:]))
    if not (increasing or decreasing):
        result["status"] = "insufficient_evidence"
        result["note"] = "tick values are non-monotonic along pixel axis"
        return result

    lin_slope, _, lin_r2 = linregress(op, ov)
    all_positive = all(v > 0 for v in ov)
    log_possible = all_positive
    log_r2 = None
    if log_possible:
        _, _, log_r2 = linregress(op, [math.log10(v) for v in ov])

    anchors = [[p, v] for p, v in zip(op, ov)]

    if log_possible and lin_r2 is not None and log_r2 is not None:
        if log_r2 > lin_r2 + 0.001:
            scale = "log10"
        elif lin_r2 > log_r2 + 0.001:
            scale = "linear"
        else:
            result["status"] = "insufficient_evidence"
            result["note"] = (
                "linear and log10 fits are indistinguishable "
                "(r2_linear=%.4f, r2_log10=%.4f)" % (lin_r2, log_r2)
            )
            return result
    else:
        if log_possible is False and (lin_r2 is None or lin_r2 >= 0.9):
            scale = "linear"
        elif log_possible is False:
            scale = "linear"
        else:
            scale = "log10" if (log_r2 is not None and log_r2 >= 0.9) else "linear"

    chosen_r2 = lin_r2 if scale == "linear" else log_r2
    if chosen_r2 is None or chosen_r2 < 0.9:
        result["status"] = "insufficient_evidence"
        result["note"] = (
            "chosen scale %s fit (r2=%.4f) below 0.9; ticks do not form a regular numeric axis"
            % (scale, chosen_r2 if chosen_r2 is not None else -1)
        )
        return result

    result["scale"] = scale
    result["anchors"] = anchors
    result["direction"] = "increasing" if increasing else "decreasing"
    result["tick_start"] = ov[0]
    result["tick_end"] = ov[-1]
    result["fit_r2"] = round(chosen_r2, 6)

    if scale == "log10":
        decades = [math.log10(b / a) for a, b in zip(ov, ov[1:])]
        result["tick_interval"] = "log10 ratio %.4f" % abs(sum(decades) / len(decades))
    else:
        diffs = [b - a for a, b in zip(ov, ov[1:])]
        spread = max(diffs) - min(diffs)
        result["tick_interval"] = abs(diffs[0]) if spread <= 1e-9 else "varying (min %s, max %s)" % (min(diffs), max(diffs))

    result["confidence"] = "high" if len(parsed) >= 3 else "low"
    return result


def apply_axis_note(result, spec):
    """Apply the axis-end multiplier/offset note to classified anchors."""
    multiplier = _read_note_number(spec, "multiplier", 1.0)
    offset = _read_note_number(spec, "offset", 0.0)
    result["multiplier"] = multiplier
    result["offset"] = offset
    result["display_anchors"] = [list(pair) for pair in result.get("anchors", [])]
    if multiplier == 1.0 and offset == 0.0:
        return result
    if result.get("status") != "answered" or result.get("scale") == "categorical":
        return result
    if result["scale"] == "log10":
        if offset != 0.0:
            result["status"] = "insufficient_evidence"
            result["anchors"] = []
            result["note"] = (
                "axis offset is additive and cannot be applied to a log10 axis; "
                "use only a multiplicative factor or supply already-restored anchors"
            )
            return result
        if multiplier <= 0:
            result["status"] = "insufficient_evidence"
            result["anchors"] = []
            result["note"] = "log10 axis multiplier must be positive"
            return result
    elif multiplier == 0:
        result["status"] = "insufficient_evidence"
        result["anchors"] = []
        result["note"] = "axis multiplier must not be zero"
        return result
    result["anchors"] = [
        [pixel, value * multiplier + offset] for pixel, value in result["anchors"]
    ]
    result["tick_start"] = result["anchors"][0][1]
    result["tick_end"] = result["anchors"][-1][1]
    if multiplier < 0 and result.get("direction"):
        result["direction"] = (
            "decreasing" if result["direction"] == "increasing" else "increasing"
        )
    result["anchors_restored"] = True
    return result


class SegmentRefusal(Exception):
    """Raised when an explicit segmented-axis request cannot be classified safely."""


def parse_break_ranges(axis, name):
    """Read explicit break/gap evidence. Never infer a break from tick spacing."""
    ranges = []
    for key in ("breaks", "gaps"):
        value = axis.get(key)
        if value is None:
            continue
        if not isinstance(value, list):
            raise SegmentRefusal(f"{name}.{key} must be an array of pixel ranges")
        for index, item in enumerate(value):
            if isinstance(item, dict):
                pixel_range = item.get("pixel_range", item.get("range"))
                evidence = item.get("evidence")
            else:
                pixel_range = item
                evidence = None
            if not isinstance(pixel_range, (list, tuple)) or len(pixel_range) != 2:
                raise SegmentRefusal(f"{name}.{key}[{index}] must be [pixel_min, pixel_max]")
            if not (_finite(pixel_range[0]) and _finite(pixel_range[1])):
                raise SegmentRefusal(f"{name}.{key}[{index}] must contain two finite pixels")
            a, b = float(pixel_range[0]), float(pixel_range[1])
            lo, hi = (a, b) if a <= b else (b, a)
            if lo == hi:
                raise SegmentRefusal(f"{name}.{key}[{index}] pixel_range has zero width")
            ranges.append({
                "pixel_range": [lo, hi],
                "source_key": key,
                "index": index,
                "evidence": evidence,
            })
    if axis.get("broken_axis") is True:
        ranges.append({
            "pixel_range": None,
            "source_key": "broken_axis",
            "index": None,
            "evidence": "broken_axis=true",
        })
    return ranges


def refusal_axis(name, reason, breaks=None):
    return {
        "scale": None,
        "status": "insufficient_evidence",
        "segmented": bool(breaks),
        "segments": [],
        "break_evidence": breaks or [],
        "anchors": [],
        "note": f"{name}: {reason}",
    }


def classify_segmented_axis(spec, name, breaks):
    segments_spec = spec.get("segments")
    if not isinstance(segments_spec, list) or not segments_spec:
        return refusal_axis(name, "segments must be a non-empty array", breaks)
    results = []
    parsed_ranges = []
    for index, segment in enumerate(segments_spec):
        label = f"{name}.segments[{index}]"
        if not isinstance(segment, dict):
            return refusal_axis(name, f"{label} must be an object", breaks)
        pixel_range = segment.get("pixel_range")
        if not isinstance(pixel_range, (list, tuple)) or len(pixel_range) != 2:
            return refusal_axis(name, f"{label}.pixel_range must be [pixel_min, pixel_max]", breaks)
        if not (_finite(pixel_range[0]) and _finite(pixel_range[1])):
            return refusal_axis(name, f"{label}.pixel_range must contain two finite pixels", breaks)
        a, b = float(pixel_range[0]), float(pixel_range[1])
        lo, hi = (a, b) if a <= b else (b, a)
        if lo == hi:
            return refusal_axis(name, f"{label}.pixel_range is empty (zero width)", breaks)
        ticks = segment.get("ticks")
        if not isinstance(ticks, list):
            return refusal_axis(name, f"{label} requires a ticks array", breaks)
        r = classify_ticks(ticks)
        r["index"] = index
        r["pixel_range"] = [lo, hi]
        r["unit"] = str(segment.get("unit_hint", spec.get("unit_hint", "not_reported")))
        note_spec = dict(spec)
        note_spec.update(segment)
        r = apply_axis_note(r, note_spec)
        if r.get("status") == "answered":
            if r.get("scale") == "categorical":
                r["status"] = "insufficient_evidence"
                r["note"] = "categorical segment cannot be numerically calibrated"
                r["anchors"] = []
            else:
                outside = [p for p, _ in r.get("anchors", []) if p < lo or p > hi]
                if outside:
                    r["status"] = "insufficient_evidence"
                    r["anchors"] = []
                    r["note"] = (f"tick pixel(s) {outside[:3]} outside segment pixel_range "
                                 f"[{lo}, {hi}]")
        results.append(r)
        parsed_ranges.append((index, lo, hi))

    ordered = sorted(parsed_ranges, key=lambda item: item[1])
    for left, right in zip(ordered, ordered[1:]):
        if right[1] <= left[2]:
            return refusal_axis(
                name, f"overlapping segment pixel ranges: [{left[1]}, {left[2]}] and "
                      f"[{right[1]}, {right[2]}]", breaks)

    for break_range in breaks:
        pixel_range = break_range["pixel_range"]
        if pixel_range is None:
            continue
        blo, bhi = pixel_range
        for _, slo, shi in parsed_ranges:
            if max(blo, slo) < min(bhi, shi):
                return refusal_axis(
                    name, f"break evidence range [{blo}, {bhi}] overlaps calibrated segment "
                          f"[{slo}, {shi}]", breaks)

    insufficient = any(r.get("status") != "answered" for r in results)
    scales = {r.get("scale") for r in results if r.get("status") == "answered"}
    if len(scales) == 1:
        scale = next(iter(scales))
    elif len(scales) > 1:
        scale = "mixed"
    else:
        scale = None
    return {
        "scale": scale,
        "status": "insufficient_evidence" if insufficient else "answered",
        "segmented": True,
        "unit": str(spec.get("unit_hint", "not_reported")),
        "segments": results,
        "break_evidence": breaks,
        "note": ("each segment is classified and anchored independently; "
                 "break pixels must not be bridged by a pooled fit"),
    }


def main():
    parser = argparse.ArgumentParser(description="Classify chart axis scale (linear/log10) from observed tick labels")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    request = json.loads(args.request.read_text(encoding="utf-8"))
    axes_spec = request.get("axes")
    if not isinstance(axes_spec, dict):
        raise ValueError("axes must be an object")

    axes_out = {}
    insufficient = []
    for name, spec in axes_spec.items():
        if not isinstance(spec, dict):
            raise ValueError("axes.%s must be an object" % name)

        sides_order = None
        if name == "x" and ("bottom" in spec or "top" in spec):
            sides_order = ("bottom", "top")
        elif "left" in spec or "right" in spec:
            sides_order = ("left", "right")
        if sides_order is not None:
            sides = {}
            for side in sides_order:
                side_spec = spec.get(side)
                if isinstance(side_spec, dict) and isinstance(side_spec.get("ticks"), list):
                    r = classify_ticks(side_spec["ticks"])
                    r["unit"] = str(side_spec.get("unit_hint", "not_reported"))
                    r = apply_axis_note(r, side_spec)
                    if r["status"] == "insufficient_evidence":
                        insufficient.append("%s.%s" % (name, side))
                    sides[side] = r
                elif side_spec is not None:
                    raise ValueError("axes.%s.%s requires a ticks array" % (name, side))
            axes_out[name] = {"dual": True, **sides}
            continue

        try:
            breaks = parse_break_ranges(spec, name)
        except SegmentRefusal as exc:
            r = refusal_axis(name, str(exc))
            axes_out[name] = r
            insufficient.append(name)
            continue
        if "segments" in spec and spec.get("segments") is not None:
            try:
                r = classify_segmented_axis(spec, name, breaks)
            except SegmentRefusal as exc:
                r = refusal_axis(name, str(exc), breaks)
            axes_out[name] = r
            if r["status"] == "insufficient_evidence":
                insufficient.append(name)
            continue
        if breaks:
            r = refusal_axis(
                name,
                "declares break/gap evidence but supplies only pooled ticks; refusing a "
                "pooled cross-gap classification -- supply explicit segments with "
                "pixel_range and ticks", breaks)
            axes_out[name] = r
            insufficient.append(name)
            continue

        ticks = spec.get("ticks")
        if not isinstance(ticks, list):
            raise ValueError("axes.%s requires a ticks array (or bottom/top for a dual x axis, left/right for a dual y axis)" % name)
        r = classify_ticks(ticks)
        r["unit"] = str(spec.get("unit_hint", "not_reported"))
        r = apply_axis_note(r, spec)
        if r["status"] == "insufficient_evidence":
            insufficient.append(name)
        axes_out[name] = r

    status = "insufficient_evidence" if insufficient else "answered"
    payload = {
        "case_id": request.get("case_id", "not_reported"),
        "figure_id": request.get("figure_id", "not_reported"),
        "status": status,
        "reading_method": "tick_label_scale_fit_linear_vs_log10",
        "axes": axes_out,
        "insufficient_axes": insufficient,
        "uncertainties": [
            "Scale classification is inferred from observed tick label values and pixels, not from pixel gray-scale image analysis.",
            "Label OCR errors, axis distortion, and non-uniform tick spacing introduce systematic error beyond the fit residual.",
            "Axis multipliers and offsets are applied only when supplied from the axis-end note; verify the note belongs to this axis and that its sign is copied correctly.",
            "A comma followed by three digits (e.g. 1,000) is ambiguous between thousands grouping and a decimal comma; such an axis is refused unless the caption or table resolves the convention.",
            "Broken axes require explicit segment pixel_range/ticks or break evidence; non-uniform tick spacing alone is never treated as proof of a break, and pixels inside a gap are refused rather than interpolated.",
        ],
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "autoscale.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "axes": {k: v.get("scale") for k, v in axes_out.items()}, "insufficient_axes": insufficient}, ensure_ascii=False))
    sys.exit(2 if insufficient else 0)


if __name__ == "__main__":
    main()
