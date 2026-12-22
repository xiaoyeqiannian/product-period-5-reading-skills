#!/usr/bin/env python3
"""Local, evidence-preserving scientific PDF extraction. Python 3.10+."""
import argparse
import collections
import hashlib
import html
import json
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

VERSION = "1.2.0"


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def box(items):
    return [round(min(x["x0"] for x in items), 3),
            round(min(x["top"] for x in items), 3),
            round(max(x["x1"] for x in items), 3),
            round(max(x["bottom"] for x in items), 3)]


def contained(word, bbox):
    x = (word["x0"] + word["x1"]) / 2
    y = (word["top"] + word["bottom"]) / 2
    return bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]


def line_fragments(words):
    """Cluster baselines, split large horizontal gaps; never join columns by y alone."""
    rows = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        yc = (w["top"] + w["bottom"]) / 2
        candidates = [r for r in rows[-5:] if abs(r[0] - yc) < max(3, .55 * max(w["bottom"] - w["top"], r[1][0]["bottom"]-r[1][0]["top"]))]
        if candidates:
            min(candidates, key=lambda r: abs(r[0] - yc))[1].append(w)
        else:
            rows.append([yc, [w]])
    lines = []
    for _, row in rows:
        row.sort(key=lambda w: w["x0"])
        parts = [[]]
        for w in row:
            if parts[-1] and w["x0"] - parts[-1][-1]["x1"] > max(8, 1.0 * w.get("size", 10)):
                parts.append([])
            parts[-1].append(w)
        for part in parts:
            b = box(part)
            lines.append({"bbox": b, "text": " ".join(w["text"] for w in part),
                          "size": statistics.median(w.get("size", w["bottom"]-w["top"]) for w in part),
                          "words": part})
    return lines


def reading_order(lines, width, depth=0):
    """Infer persistent whitespace gutters; full-width lines delimit column bands."""
    if len(lines) < 6 or depth >= 2:
        return sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0]))
    xmin = min(l["bbox"][0] for l in lines)
    xmax = max(l["bbox"][2] for l in lines)
    span = xmax-xmin
    candidates = []
    for i in range(20, 81):
        cut = xmin + span*i/100
        left = [l for l in lines if l["bbox"][2] < cut-4 and l["bbox"][2]-l["bbox"][0] > span*.18]
        right = [l for l in lines if l["bbox"][0] > cut+4 and l["bbox"][2]-l["bbox"][0] > span*.18]
        pairs = sum(any(abs(a["bbox"][1]-b["bbox"][1]) < 8 for b in right) for a in left)
        crossing = [l for l in lines if l.get("force_span") or l["bbox"][0] <= cut <= l["bbox"][2]]
        if min(len(left), len(right), pairs) >= 3 and len(crossing) < .35*len(lines):
            candidates.append((pairs-2*len(crossing), -abs(cut-(xmin+xmax)/2), cut))
    if not candidates:
        return sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0]))
    cut = max(candidates)[2]
    spanning = sorted([l for l in lines if l.get("force_span") or l["bbox"][0] <= cut <= l["bbox"][2]], key=lambda l: l["bbox"][1])
    rest = [l for l in lines if l not in spanning]
    result = []
    for anchor in spanning + [None]:
        band = [l for l in rest if anchor is None or (l["bbox"][1]+l["bbox"][3])/2 < (anchor["bbox"][1]+anchor["bbox"][3])/2]
        for side in (0, 1):
            subset = [l for l in band if int((l["bbox"][0]+l["bbox"][2])/2 > cut) == side]
            for l in subset:
                l["column"] = l.get("column", "") + str(side+1)
            result.extend(reading_order(subset, width, depth+1))
        rest = [l for l in rest if l not in band]
        if anchor:
            anchor["column"] = "spanning"
            result.append(anchor)
    return result


def split_script_words(words, body_size):
    """Separate small raised/lowered words (scripts) from body-size words.

    A small word only becomes a script when it sits next to a larger base line;
    otherwise it stays in the normal word stream (nothing is dropped).
    """
    if not words or not body_size:
        return list(words), []
    base, small = [], []
    for w in words:
        size = w.get("size", w["bottom"] - w["top"])
        if size and size <= body_size * 0.82:
            small.append(w)
        else:
            base.append(w)
    if not base or not small:
        return list(words), []
    base_lines = line_fragments(base)
    attachments = []
    for w in small:
        size = w.get("size", w["bottom"] - w["top"])
        wc = (w["top"] + w["bottom"]) / 2
        best = None
        for line in base_lines:
            lsize = line["size"]
            if size > lsize * 0.82:
                continue
            btop, bbot = line["bbox"][1], line["bbox"][3]
            bleft, bright = line["bbox"][0], line["bbox"][2]
            if w["x1"] < bleft - 18 or w["x0"] > bright + 18:
                continue
            lc = (btop + bbot) / 2
            if wc < lc - 0.25 * lsize:
                role = "superscript"
            elif wc > lc + 0.25 * lsize:
                role = "subscript"
            else:
                continue
            if wc < btop - 1.1 * lsize or wc > bbot + 1.1 * lsize:
                continue
            dist = abs(wc - lc) + max(0.0, w["x0"] - bright, bleft - w["x1"])
            if best is None or dist < best[0]:
                best = (dist, line, role)
        if best:
            attachments.append({"word": w, "role": best[2]})
        else:
            base.append(w)
    return base, attachments


def attach_scripts_to_lines(lines, attachments):
    """Attach script candidates to matching base lines; return unused attachments."""
    used = set()
    for line in lines:
        lsize = line["size"]
        btop, bbot = line["bbox"][1], line["bbox"][3]
        bleft, bright = line["bbox"][0], line["bbox"][2]
        lc = (btop + bbot) / 2
        scripts = []
        for idx, att in enumerate(attachments):
            if idx in used:
                continue
            w = att["word"]
            size = w.get("size", w["bottom"] - w["top"])
            if size > lsize * 0.82:
                continue
            if w["x1"] < bleft - 18 or w["x0"] > bright + 18:
                continue
            wc = (w["top"] + w["bottom"]) / 2
            if wc < btop - 1.1 * lsize or wc > bbot + 1.1 * lsize:
                continue
            if att["role"] == "superscript" and wc >= lc - 0.25 * lsize:
                continue
            if att["role"] == "subscript" and wc <= lc + 0.25 * lsize:
                continue
            scripts.append({"text": w["text"], "role": att["role"],
                            "bbox": [round(w["x0"], 3), round(w["top"], 3), round(w["x1"], 3), round(w["bottom"], 3)],
                            "size": round(size, 3), "confidence": "geometry_heuristic"})
            used.add(idx)
        if scripts:
            scripts.sort(key=lambda s: s["bbox"][0])
            line["scripts"] = scripts
            line["bbox_with_scripts"] = [
                min([line["bbox"][0]] + [s["bbox"][0] for s in scripts]),
                min([line["bbox"][1]] + [s["bbox"][1] for s in scripts]),
                max([line["bbox"][2]] + [s["bbox"][2] for s in scripts]),
                max([line["bbox"][3]] + [s["bbox"][3] for s in scripts]),
            ]
    return [att for idx, att in enumerate(attachments) if idx not in used]


def compose_with_scripts(words, scripts):
    """Insert ^{...}/_{...} markers into the literal base text at script positions."""
    if not scripts:
        return " ".join(w["text"] for w in words)
    words = sorted(words, key=lambda w: w["x0"])
    scripts = sorted(scripts, key=lambda s: s["bbox"][0])
    out = ""
    si = 0
    for idx, w in enumerate(words):
        if out:
            out += " "
        out += w["text"]
        limit = words[idx + 1]["x0"] if idx + 1 < len(words) else float("inf")
        while si < len(scripts) and scripts[si]["bbox"][0] < limit:
            s = scripts[si]
            out += ("^{" if s["role"] == "superscript" else "_{") + s["text"] + "}"
            si += 1
    while si < len(scripts):
        s = scripts[si]
        out += ("^{" if s["role"] == "superscript" else "_{") + s["text"] + "}"
        si += 1
    return out


def kind_for(line, body_size, page_number):
    text = line["text"].strip()
    if re.match(r"^(?:Figure|Fig\.?|Table|图|表)\s*\d", text, re.I):
        return "caption_candidate"
    if line.get("scripts") and len(text) < 160:
        return "equation_candidate"
    if re.search(r"[=∑∫√∂≤≥]|\([0-9]+[a-z]?\)\s*$", text) and len(text) < 160:
        return "equation_candidate"
    if len(text) < 120 and (re.match(r"^(?:\d+(?:\.\d+)*\.?\s+\D|[IVX]+\.\s|Abstract$|References$|Acknowledg|Appendix\b|摘要$|参考文献$)", text, re.I) or line["size"] > body_size*1.15):
        return "title_candidate" if page_number == 1 and line["size"] > body_size*1.4 else "heading_candidate"
    return "text"


def ocr_words(page, out, page_no, lang):
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract unavailable; scan requires visual transcription or OCR installation")
    png = out / f"ocr-input-{page_no:04}.png"
    page.to_image(resolution=240).original.save(png)
    import csv
    import io
    cmd = ["tesseract", str(png), "stdout", "-l", lang, "--psm", "3", "tsv"]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=True)
    from PIL import Image
    with Image.open(png) as image:
        sx, sy = page.width/image.width, page.height/image.height
    words = []
    for r in csv.DictReader(io.StringIO(run.stdout), delimiter="\t"):
        if not r.get("text", "").strip():
            continue
        x, y, w, h = (float(r[k]) for k in ("left", "top", "width", "height"))
        words.append(dict(text=r["text"], x0=x*sx, top=y*sy, x1=(x+w)*sx, bottom=(y+h)*sy,
                          size=h*sy, confidence=float(r["conf"]), source="ocr"))
    return words


def table_data(page, words, page_no):
    tables = []
    for index, table in enumerate(page.find_tables()):
        if len(table.rows) < 2 or len(table.columns) < 2:
            continue
        xs = sorted(set(round(v, 3) for c in table.cells for v in (c[0], c[2])))
        ys = sorted(set(round(v, 3) for c in table.cells for v in (c[1], c[3])))
        cells = []
        for b in table.cells:
            x0, y0, x1, y1 = [round(v, 3) for v in b]
            lines = line_fragments([w for w in words if contained(w, b)])
            cells.append({"row": ys.index(y0), "col": xs.index(x0),
                          "rowspan": ys.index(y1)-ys.index(y0), "colspan": xs.index(x1)-xs.index(x0),
                          "bbox": [x0,y0,x1,y1], "text": "\n".join(l["text"] for l in sorted(lines,key=lambda l:l["bbox"][1]))})
        cells.sort(key=lambda c: (c["row"], c["col"]))
        tables.append({"id": f"p{page_no:04}-t{index+1:03}", "page":page_no, "kind":"table_candidate",
                       "bbox": list(table.bbox), "rows":len(ys)-1, "cols":len(xs)-1, "cells": cells,
                       "method":"pdfplumber ruled-line intersections", "review_status":"unreviewed"})
    return tables


CAPTION_RE = re.compile(r"^(?:Table|表)\s*(\d+)(?:[.\-]\d+)*\s*[.:：]?\s*(.*)$", re.I)


def caption_match(line):
    text = line["text"].strip()
    if len(text) > 200:
        return None
    m = CAPTION_RE.match(text)
    if not m:
        return None
    if len(m.group(2)) > 160:
        return None
    return m


def cell_parts(line, body_size):
    """Split one line into cell-sized parts using the same gap rule as line_fragments."""
    words = sorted(line.get("words", []), key=lambda w: w["x0"])
    parts = [[]]
    for w in words:
        if parts[-1] and w["x0"] - parts[-1][-1]["x1"] > max(8, 1.0 * w.get("size", body_size)):
            parts.append([])
        parts[-1].append(w)
    out = []
    for part in parts:
        out.append({"bbox": box(part), "text": " ".join(w["text"] for w in part),
                    "size": line.get("size", body_size)})
    return out


def detect_borderless_tables(page, lines, existing_tables, page_no, body_size):
    """Caption-anchored, gap-based borderless table detection (review-required).

    Only a short line beginning with ``Table N`` / ``表 N`` anchors detection, and
    the region below must form a consistent multi-row, multi-column grid with a
    real gutter between columns. Two-column body prose without such a grid is
    rejected (negative control).
    """
    tables = []
    consumed = set()
    caption_candidates = []
    for l in lines:
        if not caption_match(l):
            continue
        if any(contained({"x0": l["bbox"][0], "x1": l["bbox"][2], "top": l["bbox"][1], "bottom": l["bbox"][3]}, t["bbox"]) for t in existing_tables):
            continue
        caption_candidates.append(l)
    for cap in caption_candidates:
        cap_top = cap["bbox"][3]
        stop = page.height * 0.945
        below = sorted([x for x in lines if x["bbox"][1] > cap_top and x is not cap], key=lambda x: x["bbox"][1])
        for l in below:
            if caption_match(l) or (l.get("size", body_size) > body_size * 1.15 and len(l["text"]) < 120):
                stop = min(stop, l["bbox"][1] - 2)
                break
        stop = min(stop, cap_top + 260)
        if stop <= cap_top + 6:
            continue
        region = [l for l in below if l["bbox"][1] >= cap_top and l["bbox"][3] <= stop + 1]
        if len(region) < 2:
            continue
        if any(not (l["bbox"][2] <= t["bbox"][0] or l["bbox"][0] >= t["bbox"][2] or l["bbox"][3] <= t["bbox"][1] or l["bbox"][1] >= t["bbox"][3])
               for l in region for t in existing_tables):
            continue
        # line_fragments already split each wide row into per-cell lines; regroup
        # those lines into visual rows by baseline before clustering columns.
        visual_rows = []
        for l in sorted(region, key=lambda x: (x["bbox"][1], x["bbox"][0])):
            yc = (l["bbox"][1] + l["bbox"][3]) / 2
            h = max(l["bbox"][3] - l["bbox"][1], 1.0)
            placed = False
            for row in visual_rows:
                if abs(row["yc"] - yc) < max(3, .55 * max(h, row["h"])):
                    row["lines"].append(l)
                    row["words"].extend(l.get("words", []))
                    row["yc"] = statistics.mean((w["top"] + w["bottom"]) / 2 for w in row["words"])
                    row["h"] = statistics.median(w["bottom"] - w["top"] for w in row["words"])
                    placed = True
                    break
            if not placed:
                visual_rows.append({"yc": yc, "h": h, "lines": [l], "words": list(l.get("words", []))})
        rows_parts = []
        for row in visual_rows:
            rbox = box([{"x0": l["bbox"][0], "top": l["bbox"][1], "x1": l["bbox"][2], "bottom": l["bbox"][3]} for l in row["lines"]])
            rows_parts.append(({"bbox": rbox}, cell_parts({"words": row["words"], "size": row["h"]}, body_size)))
        all_parts = [p for _, parts in rows_parts for p in parts]
        if len(all_parts) < 4:
            continue
        columns = []
        for p in sorted(all_parts, key=lambda p: (p["bbox"][0], p["bbox"][2])):
            placed = False
            for col in columns:
                if p["bbox"][0] <= col["x1"] + 6 and p["bbox"][2] >= col["x0"] - 6:
                    col["x0"] = min(col["x0"], p["bbox"][0])
                    col["x1"] = max(col["x1"], p["bbox"][2])
                    col["parts"].append(p)
                    placed = True
                    break
            if not placed:
                columns.append({"x0": p["bbox"][0], "x1": p["bbox"][2], "parts": [p]})
        columns.sort(key=lambda c: c["x0"])
        merged = []
        for col in columns:
            if merged and col["x0"] <= merged[-1]["x1"] + 6:
                merged[-1]["x1"] = max(merged[-1]["x1"], col["x1"])
                merged[-1]["parts"].extend(col["parts"])
            else:
                merged.append(col)
        columns = merged
        if len(columns) < 2:
            continue
        if not all(columns[i + 1]["x0"] - columns[i]["x1"] >= 8 for i in range(len(columns) - 1)):
            continue
        grid = []
        multi_cell_rows = 0
        for l, parts in rows_parts:
            row_cells = []
            used = set()
            for col in columns:
                texts = []
                cbox = None
                for pi, p in enumerate(parts):
                    if pi in used:
                        continue
                    cx = (p["bbox"][0] + p["bbox"][2]) / 2
                    if col["x0"] - 6 <= cx <= col["x1"] + 6:
                        used.add(pi)
                        texts.append(p["text"])
                        if cbox is None:
                            cbox = list(p["bbox"])
                        else:
                            cbox = [min(cbox[0], p["bbox"][0]), min(cbox[1], p["bbox"][1]),
                                    max(cbox[2], p["bbox"][2]), max(cbox[3], p["bbox"][3])]
                row_cells.append({"text": " ".join(texts).strip(), "bbox": cbox})
            if sum(1 for c in row_cells if c["text"]) >= 2:
                multi_cell_rows += 1
            grid.append((l, row_cells))
        if len(grid) < 2 or multi_cell_rows < 2:
            continue
        col_counts = [sum(1 for _, rc in grid if rc[ci]["text"]) for ci in range(len(columns))]
        if min(col_counts) < 2:
            continue
        if any(len(c["text"]) > 140 for _, rc in grid for c in rc):
            continue
        cells = []
        for ri, (l, rc) in enumerate(grid):
            for ci, c in enumerate(rc):
                if not c["text"]:
                    continue
                cb = c["bbox"] or l["bbox"]
                cells.append({"row": ri, "col": ci, "rowspan": 1, "colspan": 1,
                              "bbox": [round(v, 3) for v in cb], "text": c["text"]})
        bbox = [min(p["bbox"][0] for p in all_parts), min(p["bbox"][1] for p in all_parts),
                max(p["bbox"][2] for p in all_parts), max(p["bbox"][3] for p in all_parts)]
        tables.append({
            "id": None,
            "page": page_no,
            "kind": "table_candidate",
            "bbox": [round(v, 3) for v in bbox],
            "rows": len(grid),
            "cols": len(columns),
            "cells": cells,
            "method": "caption-anchored borderless columns (gap-based)",
            "borderless": True,
            "caption_text": cap["text"].strip(),
            "caption_bbox": cap["bbox"],
            "column_bounds": [round(c["x0"], 3) for c in columns] + [round(columns[-1]["x1"], 3)],
            "review_status": "unreviewed",
        })
        cap["force_span"] = True
        for l in region:
            consumed.add(id(l))
    return tables, consumed


def table_html(table):
    rows = []
    for ri in range(table["rows"]):
        cells = sorted((c for c in table["cells"] if c["row"] == ri), key=lambda c:c["col"])
        rows.append("<tr>"+"".join(f'<td rowspan="{c["rowspan"]}" colspan="{c["colspan"]}">{html.escape(c["text"]).replace(chr(10),"<br>")}</td>' for c in cells)+"</tr>")
    return '<table border="1">'+"".join(rows)+"</table>"


def table_column_bounds(table, page_width):
    xs = []
    for c in table.get("cells", []):
        xs.extend([c["bbox"][0], c["bbox"][2]])
    if not xs or not page_width:
        return []
    return [round(x / page_width, 4) for x in sorted(set(round(x, 3) for x in xs))]


def header_texts(table):
    row0 = sorted((c for c in table.get("cells", []) if c["row"] == 0), key=lambda c: c["col"])
    return [re.sub(r"\s+", " ", c["text"].strip().lower()) for c in row0]


def link_table_continuations(result):
    """Link adjacent-page table fragments only when header and column geometry agree."""
    pages = result["pages"]
    links = []
    for i in range(len(pages) - 1):
        left, right = pages[i], pages[i + 1]
        if left["page"] + 1 != right["page"]:
            continue
        ltables = left.get("tables") or []
        rtables = right.get("tables") or []
        if not ltables or not rtables:
            continue
        prev, nxt = ltables[-1], rtables[0]
        if prev["cols"] != nxt["cols"] or prev["cols"] < 2:
            continue
        lh, nh = header_texts(prev), header_texts(nxt)
        if len(lh) < 2 or lh != nh or not all(lh):
            continue
        lb = table_column_bounds(prev, left["width"])
        nb = table_column_bounds(nxt, right["width"])
        if not lb or len(lb) != len(nb):
            continue
        max_dev = max(abs(a - b) for a, b in zip(lb, nb))
        if max_dev > 0.02:
            continue
        prev["continued_by"] = nxt["id"]
        nxt["continuation_of"] = prev["id"]
        prev["continuation_verified"] = False
        nxt["continuation_verified"] = False
        prev["continuation_review"] = "cross_page_table_join_requires_review"
        nxt["continuation_review"] = "cross_page_table_join_requires_review"
        links.append({"from": prev["id"], "to": nxt["id"],
                      "from_page": left["page"], "to_page": right["page"],
                      "reason": "repeated_header_and_column_boundaries",
                      "max_normalized_boundary_deviation": round(max_dev, 4),
                      "verified": False,
                      "requires_review": "cross_page_table_join_requires_review"})
    if links:
        result["table_continuations"] = links


def finalize_structure(result):
    """Separate repeated running headers/footers and locate the references heading."""
    repeated = collections.defaultdict(set)
    for p in result["pages"]:
        for b in p["blocks"]:
            if b.get("edge_candidate"):
                key = re.sub(r"\d+", "#", b["text"].strip())
                repeated[key].add(p["page"])
    result["marginalia"] = []
    ref_pattern = re.compile(r"^(?:\d+\.?\s*)?(?:References|Bibliography|参考文献)\s*$")
    result.setdefault("structure", {})
    for p in result["pages"]:
        height = p["height"]
        suppressed = []
        for b in p["blocks"]:
            key = re.sub(r"\d+", "#", b["text"].strip())
            if b.get("edge_candidate") and (len(repeated[key]) >= 2 or re.fullmatch(r"\d+", b["text"].strip())):
                if b["bbox"][3] < height * 0.055:
                    b["kind"] = "running_header"
                elif b["bbox"][1] > height * 0.945:
                    b["kind"] = "running_footer"
                else:
                    b["kind"] = "marginalia_candidate"
                b["suppressed_from_body"] = True
                suppressed.append(b["id"])
                result["changes"].append({"action": "separate_marginalia", "block_id": b["id"],
                                          "classification": b["kind"], "raw_text_preserved": True})
                result["marginalia"].append({"page": p["page"], "block_id": b["id"],
                                              "kind": b["kind"], "text": b["text"], "bbox": b["bbox"]})
        p["marginalia"] = suppressed
        if suppressed:
            blocked = set(suppressed)
            p["reading_sequence"] = [i for i in p.get("reading_sequence", []) if i not in blocked]
    if not result["structure"].get("references_start_block"):
        for p in result["pages"]:
            by_id = {b["id"]: b for b in p["blocks"]}
            for ident in p.get("reading_sequence", []):
                b = by_id.get(ident)
                if not b or b.get("kind") in ("marginalia_candidate", "running_header", "running_footer"):
                    continue
                text = b["text"].strip()
                if len(text) <= 40 and ref_pattern.match(text):
                    b["kind"] = "heading_candidate"
                    b["section_role"] = "references_start"
                    result["structure"]["references_start_block"] = b["id"]
                    break
            if result["structure"].get("references_start_block"):
                break


def parse(pdf_path, out, pages=None, ocr=False, lang="eng", render=True, max_pages=100):
    import pdfplumber
    started = time.monotonic()
    pdf_path, out = Path(pdf_path), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    result = {"schema_version":"1.0", "parser_version":VERSION,
              "input":{"file":str(pdf_path), "sha256":hashlib.sha256(pdf_path.read_bytes()).hexdigest()},
              "status":"partial", "pages":[], "uncertainty":[], "changes":[],
              "method":{"engine":"pdfplumber", "version":pdfplumber.__version__,
                        "coordinates":"PDF points, top-left origin, [x0,top,x1,bottom]; physical page is 1-based",
                        "semantic_review":"required; machine candidates are not verified scientific claims"}}
    write_json(out/"document.json", result)
    with pdfplumber.open(pdf_path) as pdf:
        result["input"]["total_pages"] = len(pdf.pages)
        selected = pages or list(range(1,min(max_pages,len(pdf.pages))+1))
        if any(p < 1 or p > len(pdf.pages) for p in selected):
            raise ValueError("page selection outside document")
        if len(selected) < len(pdf.pages):
            result["uncertainty"].append({"code":"page_subset", "selected_pages":selected})
        for pn in selected:
            page = pdf.pages[pn-1]
            entry = {"page":pn, "printed_page_label":None, "width":page.width, "height":page.height,
                     "rotation":page.rotation, "status":"partial", "blocks":[], "tables":[], "images":[], "warnings":[],
                     "marginalia": []}
            result["pages"].append(entry)
            try:
                chars = page.chars
                raw = [{k:c[k] for k in ("text","x0","x1","top","bottom","fontname","size","upright") if k in c} for c in chars]
                rawfile = f"p{pn:04}-characters.json"
                write_json(out/rawfile, raw)
                entry["raw_characters"] = rawfile
                entry["native_character_count"] = len(chars)
                words = page.extract_words(x_tolerance=2, y_tolerance=3, expand_ligatures=False, extra_attrs=["size"])
                native = True
                text = "".join(c["text"] for c in chars)
                bad = text.count("\ufffd") + len(re.findall(r"\(cid:\d+\)", text))
                if bad:
                    entry["warnings"].append({"code":"font_encoding_suspect", "count":bad})
                symbolic = [c for c in chars if c["text"].strip() and (re.search(r"symbol|dingbat",c.get("fontname",""),re.I) or abs(c["x1"]-c["x0"]) < .01)]
                if symbolic:
                    entry["warnings"].append({"code":"symbol_font_requires_review", "count":len(symbolic),
                                               "message":"Legacy symbol fonts or zero-width glyphs may decode as Latin letters; inspect raw font evidence and original image"})
                if not words:
                    entry["warnings"].append({"code":"no_native_text", "message":"blank or image-only page; visual check required"})
                    if ocr:
                        try:
                            words = ocr_words(page, out, pn, lang)
                            native = False
                            entry["warnings"].append({"code":"ocr_unverified", "message":"OCR words require source-image review"})
                        except Exception as exc:
                            entry["warnings"].append({"code":"ocr_failed", "reason":(str(exc) or type(exc).__name__)[:500]})
                entry["source"] = "native" if native else "ocr"
                body_size = statistics.median(w.get("size",10) for w in words) if words else 10
                base_words, script_attachments = split_script_words(words, body_size)
                if native:
                    try:
                        entry["tables"] = table_data(page, words, pn)
                    except Exception as exc:
                        entry["warnings"].append({"code":"table_extraction_failed", "reason":(str(exc) or type(exc).__name__)[:300]})
                body = [w for w in base_words if not any(contained(w,t["bbox"]) for t in entry["tables"])]
                lines = line_fragments(body)
                unused_scripts = attach_scripts_to_lines(lines, script_attachments)
                if unused_scripts:
                    for line in line_fragments([a["word"] for a in unused_scripts]):
                        lines.append(line)
                # The edge region is retained independently; repeated items become marginalia below.
                edge = [l for l in lines if l["bbox"][3] < page.height*.055 or l["bbox"][1] > page.height*.945]
                main = [l for l in lines if l not in edge]
                if native and words:
                    try:
                        borderless, consumed = detect_borderless_tables(page, main, entry["tables"], pn, body_size)
                    except Exception as exc:
                        borderless, consumed = [], set()
                        entry["warnings"].append({"code":"borderless_table_extraction_failed", "reason":(str(exc) or type(exc).__name__)[:300]})
                    if borderless:
                        entry["tables"].extend(borderless)
                        main = [l for l in main if id(l) not in consumed]
                for ti, t in enumerate(entry["tables"]):
                    t["id"] = f"p{pn:04}-t{ti+1:03}"
                for t in entry["tables"]:
                    wide = t["bbox"][2]-t["bbox"][0] > page.width*.6
                    for l in main:
                        if wide and re.match(r"^(?:Table|表)\s*\d",l["text"],re.I) and 0 <= t["bbox"][1]-l["bbox"][3] < 40:
                            l["force_span"] = True
                    main.append({"bbox":t["bbox"],"text":"", "size":10,"table_id":t["id"],"force_span":wide or bool(t.get("borderless"))})
                ordered = reading_order(main, page.width) + sorted(edge, key=lambda l:l["bbox"][1])
                entry["reading_sequence"] = []
                for index, line in enumerate(ordered):
                    if "table_id" in line:
                        entry["reading_sequence"].append(line["table_id"])
                        continue
                    block = {k:v for k,v in line.items() if k != "words"}
                    if line.get("scripts"):
                        block["text_with_scripts"] = compose_with_scripts(line.get("words", []), line["scripts"])
                    block.update(id=f"p{pn:04}-b{index+1:04}", page=pn, order=index+1,
                                 kind=kind_for(line,body_size,pn), review_status="unreviewed", source=entry["source"])
                    if line in edge:
                        block["edge_candidate"] = True
                    entry["blocks"].append(block)
                    entry["reading_sequence"].append(block["id"])
                # Link borderless tables to their caption block ids.
                for t in entry["tables"]:
                    if t.get("caption_text") and not t.get("caption_block_id"):
                        for b in entry["blocks"]:
                            if b["text"].strip() == t["caption_text"]:
                                t["caption_block_id"] = b["id"]
                                break
                # Keep word coordinates as well as original character baselines/font sizes for equations.
                write_json(out/f"p{pn:04}-words.json", words)
                entry["word_evidence"] = f"p{pn:04}-words.json"
                for i, im in enumerate(page.images):
                    entry["images"].append({"id":f"p{pn:04}-im{i+1:03}","page":pn,
                                            "bbox":[im["x0"],im["top"],im["x1"],im["bottom"]],
                                            "kind":"image_region", "review_status":"unreviewed"})
                if page.images:
                    entry["warnings"].append({"code":"image_content_unread", "message":"images may contain additional text, tables or diagrams; inspect previews"})
                if render:
                    try:
                        image = page.to_image(resolution=110)
                        original = f"p{pn:04}-original.png"
                        image.original.save(out/original)
                        entry["original_preview"] = original
                        image.draw_rects([b["bbox"] for b in entry["blocks"]],stroke="blue",stroke_width=1)
                        image.draw_rects([t["bbox"] for t in entry["tables"]],stroke="red",stroke_width=2)
                        from PIL import ImageDraw
                        draw = ImageDraw.Draw(image.annotated)
                        scale = image.annotated.width/page.width
                        for b in entry["blocks"]:
                            draw.text((b["bbox"][0]*scale,b["bbox"][1]*scale-10),str(b["order"]),fill="red")
                        overlay = f"p{pn:04}-order.png"
                        image.annotated.save(out/overlay)
                        entry["order_preview"] = overlay
                    except Exception as exc:
                        entry["warnings"].append({"code":"render_failed", "reason":(str(exc) or type(exc).__name__)[:300]})
                entry["status"] = "extracted_unreviewed" if words else "unreadable"
            except Exception as exc:
                entry["status"] = "failed"
                entry["warnings"].append({"code":"page_failed", "reason":(str(exc) or type(exc).__name__)[:500]})
            write_json(out/"document.json", result)
            page.close()
    finalize_structure(result)
    link_table_continuations(result)
    result["uncertainty"].extend({"page":p["page"], **w} for p in result["pages"] for w in p["warnings"])
    result["status"] = "extracted_unreviewed" if result["pages"] and all(p["status"]=="extracted_unreviewed" for p in result["pages"]) and not result["uncertainty"] else "partial"
    result["elapsed_seconds"] = round(time.monotonic()-started,3)
    write_json(out/"document.json",result)
    md = ["# Extracted document (unreviewed)", "", "Coordinates and literal characters are retained in document.json and p*-characters.json."]
    view = ['<!doctype html><meta charset="utf-8"><title>PDF evidence review</title>',
            '<style>body{font:16px system-ui;max-width:1400px;margin:32px auto}section{margin-bottom:50px}.pair{display:flex;gap:16px}.pair img{width:48%;object-fit:contain}td{padding:5px}pre{white-space:pre-wrap}</style>',
            '<h1>PDF extraction evidence</h1><p>Blue: text regions; red boxes: table candidates; red numbers: reading order. All candidates require review.</p>']
    for p in result["pages"]:
        md.extend(["",f'## Physical page {p["page"]}',""])
        by_id = {x["id"]:x for x in p["blocks"]+p["tables"]}
        for ident in p.get("reading_sequence", list(by_id)):
            b = by_id[ident]
            md.append(f'[{b["id"]}; {b["kind"]}; bbox={b["bbox"]}] '+(table_html(b) if "cells" in b else b["text"]))
        if p.get("marginalia"):
            md.extend(["", f'### Marginalia — physical page {p["page"]} (retained verbatim, excluded from body order)', ""])
            for ident in p["marginalia"]:
                b = by_id[ident]
                md.append(f'[{b["id"]}; {b["kind"]}; suppressed_from_body=true; bbox={b["bbox"]}] {b["text"]}')
        view.append(f'<section><h2>Physical page {p["page"]}</h2><div class="pair">')
        for key in ("original_preview","order_preview"):
            if key in p: view.append(f'<img src="{p[key]}" alt="{key}">')
        view.append('</div>')
        for t in p["tables"]:
            view.append(f'<h3>{t["id"]}</h3>'+table_html(t))
        if p.get("marginalia"):
            view.append('<h3>Marginalia (suppressed from body order)</h3><pre>'+html.escape("\n".join(f'{i} {by_id[i]["text"]}' for i in p["marginalia"]))+'</pre>')
        view.append('<pre>'+html.escape("\n".join(f'{b["id"]} {b["text"]}' for b in p["blocks"]))+'</pre></section>')
    (out/"document.md").write_text("\n\n".join(md)+"\n",encoding="utf-8")
    (out/"review.html").write_text("\n".join(view),encoding="utf-8")
    return result


def parse_pages(text):
    if not text: return None
    pages=[]
    for token in text.split(","):
        if "-" in token:
            a,b=map(int,token.split("-"));pages.extend(range(a,b+1))
        else: pages.append(int(token))
    if not pages: raise ValueError("empty page selection")
    return sorted(set(pages))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf",type=Path); ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--pages"); ap.add_argument("--max-pages",type=int,default=100)
    ap.add_argument("--ocr",action="store_true"); ap.add_argument("--lang",default="eng")
    ap.add_argument("--no-render",action="store_true")
    args=ap.parse_args()
    try:
        if args.max_pages < 1: raise ValueError("max-pages must be positive")
        r=parse(args.pdf,args.out,parse_pages(args.pages),args.ocr,args.lang,not args.no_render,args.max_pages)
        print(json.dumps({"status":r["status"],"pages":len(r["pages"]),"output":str(args.out/"document.json")},ensure_ascii=False))
        return 0 if r["pages"] and any(p["status"]=="extracted_unreviewed" for p in r["pages"]) else 2
    except Exception as exc:
        write_json(args.out/"document.json",{"status":"failed","input":{"file":str(args.pdf)},"pages":[],
                                             "uncertainty":[{"code":"input_or_dependency_failure","reason":(str(exc) or type(exc).__name__)[:500]}]})
        print(f"Extraction failed: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
