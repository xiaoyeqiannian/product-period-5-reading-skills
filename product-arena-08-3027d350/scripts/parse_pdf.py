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

VERSION = "1.1.0"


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


def kind_for(line, body_size, page_number):
    text = line["text"].strip()
    if re.match(r"^(?:Figure|Fig\.?|Table|图|表)\s*\d", text, re.I):
        return "caption_candidate"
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
        tables.append({"id": f"p{page_no:04}-t{index+1:03}", "page":page_no, "kind":"table_candidate",
                       "bbox": list(table.bbox), "rows":len(ys)-1, "cols":len(xs)-1, "cells": cells,
                       "method":"pdfplumber ruled-line intersections", "review_status":"unreviewed"})
    return tables


def table_html(table):
    rows = []
    for ri in range(table["rows"]):
        cells = sorted((c for c in table["cells"] if c["row"] == ri), key=lambda c:c["col"])
        rows.append("<tr>"+"".join(f'<td rowspan="{c["rowspan"]}" colspan="{c["colspan"]}">{html.escape(c["text"]).replace(chr(10),"<br>")}</td>' for c in cells)+"</tr>")
    return '<table border="1">'+"".join(rows)+"</table>"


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
                     "rotation":page.rotation, "status":"partial", "blocks":[], "tables":[], "images":[], "warnings":[]}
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
                if native:
                    try:
                        entry["tables"] = table_data(page, words, pn)
                    except Exception as exc:
                        entry["warnings"].append({"code":"table_extraction_failed", "reason":(str(exc) or type(exc).__name__)[:300]})
                body = [w for w in words if not any(contained(w,t["bbox"]) for t in entry["tables"])]
                lines = line_fragments(body)
                # The edge region is retained independently; repeated items become marginalia below.
                edge = [l for l in lines if l["bbox"][3] < page.height*.055 or l["bbox"][1] > page.height*.945]
                main = [l for l in lines if l not in edge]
                for t in entry["tables"]:
                    wide = t["bbox"][2]-t["bbox"][0] > page.width*.6
                    for l in main:
                        if wide and re.match(r"^(?:Table|表)\s*\d",l["text"],re.I) and 0 <= t["bbox"][1]-l["bbox"][3] < 40:
                            l["force_span"] = True
                    main.append({"bbox":t["bbox"],"text":"", "size":10,"table_id":t["id"],"force_span":wide})
                ordered = reading_order(main, page.width) + sorted(edge, key=lambda l:l["bbox"][1])
                body_size = statistics.median(w.get("size",10) for w in words) if words else 10
                entry["reading_sequence"] = []
                for index, line in enumerate(ordered):
                    if "table_id" in line:
                        entry["reading_sequence"].append(line["table_id"])
                        continue
                    block = {k:v for k,v in line.items() if k != "words"}
                    block.update(id=f"p{pn:04}-b{index+1:04}", page=pn, order=index+1,
                                 kind=kind_for(line,body_size,pn), review_status="unreviewed", source=entry["source"])
                    if line in edge:
                        block["edge_candidate"] = True
                    entry["blocks"].append(block)
                    entry["reading_sequence"].append(block["id"])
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
    repeated = collections.defaultdict(set)
    for p in result["pages"]:
        for b in p["blocks"]:
            if b.get("edge_candidate"):
                key = re.sub(r"\d+", "#", b["text"].strip())
                repeated[key].add(p["page"])
    for p in result["pages"]:
        for b in p["blocks"]:
            key = re.sub(r"\d+", "#", b["text"].strip())
            if b.get("edge_candidate") and (len(repeated[key]) >= 2 or re.fullmatch(r"\d+",b["text"].strip())):
                b["kind"] = "marginalia_candidate"
                result["changes"].append({"action":"separate_marginalia", "block_id":b["id"], "raw_text_preserved":True})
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
        view.append(f'<section><h2>Physical page {p["page"]}</h2><div class="pair">')
        for key in ("original_preview","order_preview"):
            if key in p: view.append(f'<img src="{p[key]}" alt="{key}">')
        view.append('</div>')
        for t in p["tables"]:
            view.append(f'<h3>{t["id"]}</h3>'+table_html(t))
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
