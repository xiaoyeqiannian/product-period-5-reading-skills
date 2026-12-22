#!/usr/bin/env python3
"""Lean MathML/XML -> LaTeX converter and source-id cross-check.

Subcommands (no network, stdlib only):

  xml_check.py convert  <publisher|formulas>.xml                 -> LaTeX records
  xml_check.py crosscheck --publisher P.xml --formulas F.xml     -> match report

The two formula cases supply:
  publisher-source.xml  -- the original publisher XML (ground truth)
  source-formulas.xml   -- a derived subset of formula nodes, keeping MathML
                           fractions, sub/superscripts and source ids.

A derived subset is not a linearized answer: formulas are grouped by the owning
`source_id`, and one multi-row container is one formula, not one row per <mtr>.
This script converts MathML by tree structure (never by flattening text) and
cross-checks the subset against the publisher file by `source_id` / `xml:id`.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter

FORMULA_TAGS = {"disp-formula", "inline-formula", "formula", "equation"}
INLINE_MATH_TAGS = {"math"}

_GREEK = {
    "ρ": "\\rho", "σ": "\\sigma", "λ": "\\lambda", "μ": "\\mu", "π": "\\pi",
    "θ": "\\theta", "φ": "\\phi", "ψ": "\\psi", "ω": "\\omega", "Ω": "\\Omega",
    "α": "\\alpha", "β": "\\beta", "γ": "\\gamma", "δ": "\\delta",
    "ε": "\\varepsilon", "ϵ": "\\epsilon", "η": "\\eta", "ν": "\\nu",
    "τ": "\\tau", "κ": "\\kappa", "ξ": "\\xi", "ζ": "\\zeta",
    "Γ": "\\Gamma", "Δ": "\\Delta", "Σ": "\\Sigma", "Λ": "\\Lambda",
    "Π": "\\Pi", "Φ": "\\Phi", "Ψ": "\\Psi", "∞": "\\infty",
    "°": "{}^{\\circ}", "×": "\\times", "·": "\\cdot", "±": "\\pm",
    "≤": "\\le", "≥": "\\ge", "≠": "\\ne", "≈": "\\approx",
    "→": "\\to", "∇": "\\nabla", "∂": "\\partial", "∑": "\\sum", "∫": "\\int",
}


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else tag


def _text(node):
    return "".join(node.itertext()).strip()


def _id_of(node):
    for attr in ("id", "xml:id"):
        v = node.get(attr)
        if v:
            return v
    return None


def mi_map(glyph):
    if glyph in _GREEK:
        # trailing space ends the macro name so "\\rho v" is not "\\rhov"
        return _GREEK[glyph] + " "
    if len(glyph) == 1:
        return glyph
    # multi-char <mi> (rare): fall back to \mathrm so it survives as one symbol
    return "\\mathrm{%s}" % glyph


def to_latex(node, state):
    if node is None:
        return ""
    tag = local(node.tag)

    if tag == "mfrac":
        kids = list(node)
        num = to_latex(kids[0], state) if len(kids) > 0 else ""
        den = to_latex(kids[1], state) if len(kids) > 1 else ""
        return "\\frac{%s}{%s}" % (num, den)
    if tag == "msup":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        e = to_latex(kids[1], state) if len(kids) > 1 else ""
        return "%s^{%s}" % (b, e)
    if tag == "msub":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        s = to_latex(kids[1], state) if len(kids) > 1 else ""
        return "%s_{%s}" % (b, s)
    if tag == "msubsup":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        s = to_latex(kids[1], state) if len(kids) > 1 else ""
        e = to_latex(kids[2], state) if len(kids) > 2 else ""
        return "%s_{%s}^{%s}" % (b, s, e)
    if tag == "msqrt":
        return "\\sqrt{%s}" % "".join(to_latex(k, state) for k in node)
    if tag == "mroot":
        kids = list(node)
        body = "".join(to_latex(k, state) for k in kids[:-1])
        idx = to_latex(kids[-1], state) if len(kids) > 1 else ""
        return "\\sqrt[%s]{%s}" % (idx, body)
    if tag == "munderover":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        u = to_latex(kids[1], state) if len(kids) > 1 else ""
        o = to_latex(kids[2], state) if len(kids) > 2 else ""
        return "%s_{%s}^{%s}" % (b, u, o)
    if tag == "munder":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        u = to_latex(kids[1], state) if len(kids) > 1 else ""
        return "%s_{%s}" % (b, u)
    if tag == "mover":
        kids = list(node)
        b = to_latex(kids[0], state) if kids else ""
        o = to_latex(kids[1], state) if len(kids) > 1 else ""
        return "\\overline{%s}" % b
    if tag == "mtable":
        rows = []
        for tr in node:
            if local(tr.tag) in ("mtr", "mlabeledtr"):
                cells = [to_latex(td, state) for td in tr if local(td.tag) == "mtd"]
                rows.append(" & ".join(cells))
        return "\\begin{pmatrix}%s\\end{pmatrix}" % " \\\\ ".join(rows)
    if tag in ("mtr", "mtd", "mrow", "mfenced", "math"):
        return "".join(to_latex(c, state) for c in node)
    if tag == "semantics":
        kids = list(node)
        primary = to_latex(kids[0], state) if kids else ""
        for k in kids[1:]:
            if local(k.tag) in ("annotation", "annotation-xml"):
                ann = _text(k)
                if ann and _norm(ann) != _norm(primary):
                    state.setdefault("annotation_conflicts", []).append(
                        {"latex": primary, "annotation": ann})
        return primary
    if tag in ("annotation", "annotation-xml"):
        return _text(node)
    if tag == "mi":
        return mi_map(_text(node))
    if tag == "mn":
        return _text(node)
    if tag == "mo":
        return _text(node)
    if tag == "mtext":
        return "\\text{%s}" % _text(node)
    if tag == "mphantom":
        state["phantom_present"] = True
        return ""  # invisible content is excluded from visible LaTeX
    if tag in ("mspace", "menclose"):
        state.setdefault("unknown_tags", set()).add(tag)
        return ""  # layout-only; no change to the visible formula
    # default: recurse into children
    return "".join(to_latex(c, state) for c in node)


def _norm(s):
    s = str(s or "")
    for sp in ("\\,", "\\;", "\\!", "\\ "):
        s = s.replace(sp, "")
    s = "".join(s.split())
    return s.replace("{", "").replace("}", "")


def _formula_records(root, parent_map):
    """Yield one record per formula container / bare <math>, outermost only."""
    records = []
    state = {}
    handled = set()

    for node in root.iter():
        tag = local(node.tag)
        if tag not in FORMULA_TAGS and tag not in INLINE_MATH_TAGS:
            continue
        if id(node) in handled:
            continue
        # if any ancestor is a formula container, this node was already recorded
        anc = parent_map.get(id(node))
        covered = False
        while anc is not None:
            if local(anc.tag) in FORMULA_TAGS:
                covered = True
                break
            anc = parent_map.get(id(anc))
        if covered:
            continue
        # emit outermost formula; mark all descendants' formula/math as handled
        for d in node.iter():
            if local(d.tag) in FORMULA_TAGS or local(d.tag) in INLINE_MATH_TAGS:
                handled.add(id(d))
        sid = _id_of(node)
        # if the container has no id, look at the inner <math>
        if not sid:
            for m in node.iter():
                if local(m.tag) == "math":
                    sid = _id_of(m)
                    if sid:
                        break
        latex = to_latex(node, state)
        label = ""
        for child in node.iter():
            if local(child.tag) == "label":
                label = _text(child)
                break
        records.append({
            "formula_id": sid,
            "source_id": sid,
            "latex": latex.strip(),
            "xml_path": _index_path(node, parent_map),
            "display_number": label,
            "formula_status": "present" if latex.strip() else "absent",
        })

    dup = [k for k, v in Counter(r["source_id"] for r in records if r["source_id"]).items() if v > 1]
    return records, state, sorted(dup)


def _index_path(node, parent_map):
    """Stable tag[i] path from the document root down to node."""
    segs = []
    cur = node
    while cur is not None:
        parent = parent_map.get(id(cur))
        if parent is None:
            break
        idx = 1 + list(parent).index(cur)
        segs.append("%s[%d]" % (local(cur.tag), idx))
        cur = parent
    return "/" + "/".join(reversed(segs))


def _build_parent_map(root):
    m = {}
    for p in root.iter():
        for c in p:
            m[id(c)] = p
    return m


def convert_file(path):
    tree = ET.parse(path)
    root = tree.getroot()
    parent_map = _build_parent_map(root)
    records, state, dup = _formula_records(root, parent_map)
    return {
        "source_artifact": path,
        "formula_count": len(records),
        "formulas": records,
        "duplicate_source_ids": dup,
        "annotation_conflicts": state.get("annotation_conflicts", []),
        "phantom_present": state.get("phantom_present", False),
        "unknown_tags": sorted(state.get("unknown_tags", [])),
    }


def crosscheck(pub_path, fm_path):
    pub = convert_file(pub_path)
    fm = convert_file(fm_path)
    pub_by = {}
    for r in pub["formulas"]:
        pub_by.setdefault(r["source_id"], []).append(r)
    fm_by = {}
    for r in fm["formulas"]:
        fm_by.setdefault(r["source_id"], []).append(r)

    matched, mismatched, missing, extra = [], [], [], []
    for key in sorted(fm_by, key=lambda k: (k is None, k or "")):
        if key is None or key not in pub_by:
            missing.append({"source_id": key, "formula_count": len(fm_by[key]),
                            "latex": [r["latex"] for r in fm_by[key]]})
            continue
        for a in fm_by[key]:
            pub_rec = pub_by[key][0]
            a_n = _norm(a["latex"])
            if a_n == _norm(pub_rec["latex"]) or any(_norm(b["latex"]) == a_n for b in pub_by[key]):
                matched.append({"source_id": key, "xml_path": a["xml_path"],
                                "publisher_path": pub_rec["xml_path"]})
            else:
                mismatched.append({"source_id": key, "source_latex": a["latex"],
                                   "publisher_latex": [b["latex"] for b in pub_by[key]],
                                   "source_path": a["xml_path"]})
    for key in pub_by:
        if key not in fm_by:
            extra.append({"source_id": key, "formula_count": len(pub_by[key])})

    status = "match" if not mismatched and not missing else "mismatch"
    return {
        "status": status,
        "publisher_artifact": pub_path,
        "formulas_artifact": fm_path,
        "publisher_formula_count": pub["formula_count"],
        "source_formulas_count": fm["formula_count"],
        "matched": matched,
        "mismatched": mismatched,
        "missing_in_publisher": missing,
        "publisher_only_ids": extra,
        "source_duplicate_ids": fm["duplicate_source_ids"],
        "publisher_duplicate_ids": pub["duplicate_source_ids"],
        "annotation_conflicts": fm["annotation_conflicts"],
        "phantom_present": fm["phantom_present"],
        "unknown_tags": fm["unknown_tags"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="MathML/XML -> LaTeX and source-id cross-check")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert")
    c.add_argument("xml")
    c.add_argument("--out", "-o")
    x = sub.add_parser("crosscheck")
    x.add_argument("--publisher", required=True)
    x.add_argument("--formulas", required=True)
    x.add_argument("--out", "-o")
    args = parser.parse_args(argv)

    if args.cmd == "convert":
        result = convert_file(args.xml)
    else:
        result = crosscheck(args.publisher, args.formulas)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if getattr(args, "out", None):
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())