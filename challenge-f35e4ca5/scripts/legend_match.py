#!/usr/bin/env python3
"""Deterministic legend <-> series matcher (stdlib only).

Reads a JSON request describing (a) the series the agent actually digitised from
a figure, each carrying the representative colour it observed at that series, and
(b) the legend entries it read, each carrying the swatch colour it observed.
Colour is the primary key (RGB Euclidean distance); line/marker style tags are
used only to break a near-tie between colour-identical swatches and to adjust
confidence. The matcher never invents a colour, label or pairing: when there is
no legend, when a series colour is missing/unparseable, when the nearest swatch
is too far away, or when two swatches are so close that the series cannot be
assigned uniquely, it reports ``insufficient_evidence`` instead of guessing.

Exit codes
----------
0   every supplied series was matched to a unique legend entry with evidence
2   at least one series unmatched / ambiguous / no legend (JSON still written)
"""
import argparse
import json
import math
import sys
from pathlib import Path

# RGB Euclidean distance can theoretically reach ~441.7.
MAX_COLOR_DIST = 40.0     # nearest swatch farther than this -> "too far", refuse
AMBIGUOUS_GAP = 6.0       # second-best within this of best -> colour-ambiguous
HIGH_DIST = 15.0          # considered a close colour match
HIGH_SEP = 20.0           # separation to second-best for "high" confidence


def parse_color(color):
    """Accept an RGB[A] list/tuple of 3-4 numbers 0..255; return 3 floats or None."""
    if not isinstance(color, (list, tuple)):
        return None
    if len(color) not in (3, 4):
        return None
    out = []
    for channel in color[:3]:
        if isinstance(channel, bool) or not isinstance(channel, (int, float)):
            return None
        c = float(channel)
        if not math.isfinite(c) or c < 0 or c > 255:
            return None
        out.append(c)
    return tuple(out)


def color_distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def top_k(distances, k):
    order = sorted(range(len(distances)), key=lambda i: distances[i])
    return order[:k]


# Style tags are split into two independent attribute families so that a
# matching line style can never hide a conflicting marker (or vice versa).
LINE_STYLES = {
    "solid": "solid", "-": "solid",
    "dashed": "dashed", "dash": "dashed", "--": "dashed",
    "long-dash": "dashed", "short-dash": "dashed",
    "dotted": "dotted", "dot": "dotted", ":": "dotted",
    "short-dotted": "dotted",
    "dashdot": "dashdot", "dash-dot": "dashdot", "-.": "dashdot",
    "dashed-dotted": "dashdot", "dash-dot-dot": "dashdot",
}
MARKERS = {
    "circle": "circle", "o": "circle", "round": "circle",
    "square": "square", "s": "square", "box": "square",
    "triangle": "triangle", "tri": "triangle",
    "^": "triangle", "v": "triangle", "<": "triangle", ">": "triangle",
    "diamond": "diamond", "d": "diamond",
    "star": "star", "*": "star",
    "cross": "cross", "x": "cross", "+": "cross", "plus": "plus",
    "pentagon": "pentagon", "hexagon": "hexagon",
}


def normalize_style_tag(tag):
    text = str(tag).strip().lower().replace("_", "-")
    return "-".join(text.split())


def style_profile(entry):
    """Split an entry's style tags into line/marker/other attribute sets."""
    tags = entry.get("style")
    if not isinstance(tags, (list, tuple)):
        return None
    profile = {"line": set(), "marker": set(), "other": set()}
    for raw in tags:
        tag = normalize_style_tag(raw)
        if not tag:
            continue
        if tag in LINE_STYLES:
            profile["line"].add(LINE_STYLES[tag])
        elif tag in MARKERS:
            profile["marker"].add(MARKERS[tag])
        else:
            profile["other"].add(tag)
    if not any(profile.values()):
        return None
    return profile


def compare_style(series, legend):
    """Compare line style and marker attributes independently.

    Returns a dict with ``status`` in ``match|conflict|unknown``. A known
    attribute on both sides that does not intersect is a conflict; a side that
    omits an attribute is unknown and is never treated as positive evidence.
    """
    result = {
        "status": "unknown",
        "compatible": None,
        "line_style": None,
        "marker": None,
        "other": None,
        "matches": [],
        "conflicts": [],
    }
    sp = style_profile(series)
    lp = style_profile(legend)
    if sp is None or lp is None:
        return result
    for category in ("line", "marker", "other"):
        a = sp[category]
        b = lp[category]
        if not a or not b:
            continue
        key = {"line": "line_style", "marker": "marker", "other": "other"}[category]
        if a & b:
            result["matches"].append(category)
            result[key] = "match"
        else:
            result["conflicts"].append(category)
            result[key] = "conflict"
    if result["conflicts"]:
        result["status"] = "conflict"
        result["compatible"] = False
    elif result["matches"]:
        result["status"] = "match"
        result["compatible"] = True
    return result


def style_compatible(series, legend):
    return compare_style(series, legend)["compatible"]


def style_summary(info):
    if not isinstance(info, dict) or info.get("status") == "unknown":
        return "style attributes unknown/not provided on both sides"
    parts = []
    if info.get("line_style"):
        parts.append("line_style=%s" % info["line_style"])
    if info.get("marker"):
        parts.append("marker=%s" % info["marker"])
    if info.get("other"):
        parts.append("other=%s" % info["other"])
    if info.get("conflicts"):
        parts.append("conflict=%s" % ",".join(info["conflicts"]))
    return "; ".join(parts)


def match_one(series, legends):
    """Return a per-series decision dict; never raises."""
    color = parse_color(series.get("color"))
    decision = {
        "series_id": str(series.get("id", "")),
        "state": None,          # matched | unmatched | ambiguous
        "legend_label": None,
        "color_distance": None,
        "confidence": None,
        "candidates": [],
        "reason": "",
        "style_match": None,
        "style_comparison": None,
        "resolved_by": None,
    }
    if color is None:
        decision["state"] = "unmatched"
        decision["reason"] = "series has no parseable RGB colour"
        return decision

    valid_legends = []
    for legend in legends:
        lc = parse_color(legend.get("color"))
        if lc is None:
            continue
        valid_legends.append({
            "legend": legend,
            "distance": color_distance(color, lc),
            "style": compare_style(series, legend),
        })

    if not valid_legends:
        decision["state"] = "unmatched"
        decision["reason"] = "no legend entry with a parseable RGB colour"
        return decision

    distances = [v["distance"] for v in valid_legends]
    order = top_k(distances, min(2, len(valid_legends)))
    best = valid_legends[order[0]]
    second = valid_legends[order[1]] if len(order) > 1 else None

    if best["distance"] > MAX_COLOR_DIST:
        decision["state"] = "unmatched"
        decision["color_distance"] = round(best["distance"], 2)
        decision["reason"] = (
            "nearest legend swatch is %.2f > %.1f distant; no credible colour match"
            % (best["distance"], MAX_COLOR_DIST)
        )
        return decision

    d1 = best["distance"]
    d2 = second["distance"] if second else math.inf
    if (d2 - d1) < AMBIGUOUS_GAP:
        # Colour is not decisive. Resolve only when exactly one near candidate
        # matches every provided style attribute and every other candidate is
        # explicitly conflicting (no unknown/missing style left to guess from).
        near = [v for v in valid_legends if (v["distance"] - d1) < AMBIGUOUS_GAP]
        matched = [v for v in near if v["style"]["status"] == "match"]
        unknown = [v for v in near if v["style"]["status"] == "unknown"]
        conflicts = [v for v in near if v["style"]["status"] == "conflict"]
        if len(matched) == 1 and not unknown:
            best = matched[0]
            second = None
            d1 = best["distance"]
            d2 = math.inf
            decision["resolved_by"] = "style_attributes"
        else:
            decision["state"] = "ambiguous"
            decision["color_distance"] = round(d1, 2)
            decision["candidates"] = [
                {
                    "label": v["legend"].get("label"),
                    "distance": round(v["distance"], 2),
                    "style_status": v["style"]["status"],
                    "style_evidence": style_summary(v["style"]),
                }
                for v in near
            ]
            if len(matched) > 1:
                decision["reason"] = (
                    "colour tie and style attributes match %d legend swatches; "
                    "line style and marker must identify a unique entry" % len(matched)
                )
            elif matched and unknown:
                decision["reason"] = (
                    "colour tie: one style-matched swatch and %d swatch(es) with "
                    "unknown/missing style attributes; cannot exclude them" % len(unknown)
                )
            elif conflicts:
                decision["reason"] = (
                    "colour tie: style attributes conflict with all %d near legend "
                    "swatches (%s)" % (len(near), "; ".join(
                        style_summary(v["style"]) for v in near))
                )
            else:
                decision["reason"] = (
                    "colour tie: style attributes are missing/unknown and cannot "
                    "identify a unique legend swatch"
                )
            return decision
    else:
        # Colour is decisive, but a known style contradiction still vetoes a
        # colour-only match instead of silently accepting a mismatched style.
        if best["style"]["status"] == "conflict":
            decision["state"] = "ambiguous"
            decision["color_distance"] = round(best["distance"], 2)
            decision["style_match"] = False
            decision["style_comparison"] = best["style"]
            decision["candidates"] = [{
                "label": best["legend"].get("label"),
                "distance": round(best["distance"], 2),
                "style_status": best["style"]["status"],
                "style_evidence": style_summary(best["style"]),
            }]
            decision["reason"] = (
                "nearest colour swatch %r has conflicting style attributes (%s); "
                "refusing a colour-only match"
                % (best["legend"].get("label"), style_summary(best["style"]))
            )
            return decision
        decision["resolved_by"] = "colour"

    # Confidence from colour closeness and separation to second-best.
    sep = (d2 - d1) if second else HIGH_SEP
    if d1 <= HIGH_DIST and sep >= HIGH_SEP:
        confidence = "high"
    elif d1 <= 25.0:
        confidence = "medium"
    else:
        confidence = "low"

    decision["state"] = "matched"
    decision["legend_label"] = str(best["legend"].get("label"))
    decision["color_distance"] = round(d1, 2)
    decision["confidence"] = confidence
    decision["style_match"] = best["style"]["compatible"]
    decision["style_comparison"] = best["style"]
    return decision


def main():
    parser = argparse.ArgumentParser(
        description="Match observed series to legend entries by colour (nearest-neighbour)")
    parser.add_argument("request", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    request = json.loads(args.request.read_text(encoding="utf-8"))
    series = request.get("series")
    legends = request.get("legends")
    if not isinstance(series, list):
        raise ValueError("series must be a list")
    if not isinstance(legends, list):
        raise ValueError("legends must be a list")

    uncertainties = [
        "Colours are the agent-observed RGB values at a series, not spectral ground truth.",
        "Anti-aliasing, over-plotting, opacity and colour-blind-safe remapping can shift observed RGB and are not modelled in the distance threshold.",
        "Line style and marker are checked as separate attribute families; a known conflict on either attribute vetoes a colour-only match.",
        "An attribute omitted on either side is treated as unknown, never as positive evidence; style cannot resolve a colour tie unless exactly one candidate matches and every other candidate is explicitly conflicting.",
        "A genuinely ambiguous figure must be escalated to manual review.",
    ]

    def write_payload(payload, exit_code):
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "legend_match.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": payload["status"],
            "matches": {m.get("series_id"): m.get("legend_label") for m in payload["matches"]},
            "unmatched_series": [u.get("series_id") for u in payload["unmatched_series"]],
            "ambiguous": [a.get("series_id") for a in payload["ambiguous"]],
        }, ensure_ascii=False))
        sys.exit(exit_code)

    if not series:
        write_payload({
            "case_id": request.get("case_id", "not_reported"),
            "figure_id": request.get("figure_id", "not_reported"),
            "status": "insufficient_evidence",
            "reading_method": "series_legend_rgb_nearest_neighbour_dual_style_attributes",
            "matches": [], "unmatched_series": [], "unmatched_legends": [],
            "ambiguous": [],
            "note": "no digitised series supplied; nothing to match against the legend",
            "uncertainties": uncertainties,
        }, 2)

    if not legends:
        write_payload({
            "case_id": request.get("case_id", "not_reported"),
            "figure_id": request.get("figure_id", "not_reported"),
            "status": "insufficient_evidence",
            "reading_method": "series_legend_rgb_nearest_neighbour_dual_style_attributes",
            "matches": [],
            "unmatched_series": [
                {"series_id": str(s.get("id", "")),
                 "reason": "no legend supplied; series-label mapping is impossible"}
                for s in series
            ],
            "unmatched_legends": [], "ambiguous": [],
            "note": "no legend supplied; cannot map series to labels without a legend",
            "uncertainties": uncertainties,
        }, 2)

    decisions = [match_one(s, legends) for s in series]

    # One legend label <=> one series. If several series pick the same swatch,
    # keep the closest and refuse the rest rather than silently reassigning them
    # to a second-best swatch (that is exactly the guessing we must avoid).
    winner_by_label = {}
    for d in decisions:
        if d["state"] == "matched":
            label = d["legend_label"]
            cur = winner_by_label.get(label)
            if cur is None or d["color_distance"] < cur["color_distance"]:
                winner_by_label[label] = d

    winner_ids = {id(d) for d in winner_by_label.values()}

    final_matched = []
    ambiguous = []
    unmatched_series = []
    for d in decisions:
        if d["state"] == "matched":
            if id(d) in winner_ids:
                final_matched.append(d)
            else:
                d["state"] = "conflict"
                d["reason"] = (
                    "legend %r also claimed by a closer series; swatch not unique" % d["legend_label"]
                )
                ambiguous.append(d)
        elif d["state"] == "ambiguous":
            ambiguous.append(d)
        else:
            unmatched_series.append(d)

    claimed_labels = {d["legend_label"] for d in final_matched}
    unmatched_legends = [
        str(l.get("label")) for l in legends
        if str(l.get("label")) not in claimed_labels
    ]

    series_by_id = {str(s.get("id", "")): s for s in series}
    matches_out = [
        {
            "series_id": d["series_id"],
            "legend_label": d["legend_label"],
            "color_distance": d["color_distance"],
            "confidence": d["confidence"],
            "style_match": d["style_match"],
            "style_comparison": d.get("style_comparison"),
            "resolved_by": d.get("resolved_by"),
            "evidence": (
                "series colour distance %.2f to legend swatch %r; %s; resolved_by=%s"
                % (d["color_distance"], d["legend_label"],
                   style_summary(d.get("style_comparison")), d.get("resolved_by"))
            ),
            "source_location": str(
                series_by_id.get(d["series_id"], {}).get("source_location", "not_reported")),
        }
        for d in final_matched
    ]

    status = ("answered" if (not ambiguous and not unmatched_series
                             and len(final_matched) == len(series))
              else "insufficient_evidence")

    write_payload({
        "case_id": request.get("case_id", "not_reported"),
        "figure_id": request.get("figure_id", "not_reported"),
        "status": status,
        "reading_method": "series_legend_rgb_nearest_neighbour_dual_style_attributes",
        "matches": matches_out,
        "unmatched_series": [
            {"series_id": d["series_id"], "reason": d["reason"]}
            for d in unmatched_series
        ],
        "unmatched_legends": unmatched_legends,
        "ambiguous": [
            {"series_id": d["series_id"], "reason": d["reason"],
             "candidates": d.get("candidates", []),
             "style_comparison": d.get("style_comparison")}
            for d in ambiguous
        ],
        "uncertainties": uncertainties,
    }, 0 if status == "answered" else 2)


if __name__ == "__main__":
    main()