import hashlib
"""Build a point-reading report from checked calibration pairs and tables."""
from cell_values import classify
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_source_digest(data, case_root, source_id, required):
    if not required and "source_image_sha256" not in data:
        return
    digest = data.get("source_image_sha256")
    require(isinstance(digest, str) and len(digest) == 64
            and all(ch in "0123456789abcdef" for ch in digest),
            "source_image_sha256 missing or invalid")
    require(case_root is not None and isinstance(source_id, str) and source_id.strip()
            and not Path(source_id).is_absolute() and ".." not in Path(source_id).parts,
            "source image path")
    base = case_root.resolve()
    image_path = (base / source_id).resolve()
    image_path.relative_to(base)
    require(image_path.is_file(), "source image missing")
    try:
        actual = hashlib.sha256(image_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"source image unreadable: {exc}")
    require(actual == digest, "source_image_sha256 mismatch")


def verify_reading(point, axis, spec):
    index = "xy".index(axis)
    for field in ("source_pixel", "pixel_uncertainty"):
        pair = point[field]
        require(isinstance(pair, list) and len(pair) == 2 and all(map(finite_number, pair)), field)
    pixel = point["source_pixel"][index]
    radius = point["pixel_uncertainty"][index]
    require(radius >= 0, "negative radius")
    clipped = False
    if spec.get("segmented"):
        matches = []
        for segment in spec["segments"]:
            lo, hi = segment["pixel_range"]
            require(finite_number(lo) and finite_number(hi) and lo < hi, "segment range")
            if lo <= pixel <= hi:
                matches.append(segment)
                clipped = pixel-radius < lo or pixel+radius > hi
        require(len(matches) == 1 and matches[0]["unit"] == spec["unit"], "ambiguous segment")
        spec = matches[0]
    slope = spec["transformed_slope"]
    offset = spec["transformed_intercept"]
    residual = spec["anchor_residual_rmse"]
    require(all(map(finite_number, (slope, offset, residual))) and residual >= 0
            and spec["scale"] in ("linear", "log10"), "invalid fit")
    log = spec["scale"] == "log10"
    def invert(position):
        t = slope * position + offset
        return 10.0 ** t if log else t
    def equal(actual, expected):
        return finite_number(actual) and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=0)
    value = invert(pixel)
    sigma = math.hypot(slope * radius, residual)
    if log:
        sigma *= value * math.log(10)
    require(equal(point[axis], value) and equal(point[axis+"_uncertainty_1sigma"], sigma),
            axis + " inconsistent reading or uncertainty")
    bounds = point[axis+"_pixel_bounds"]
    if clipped:
        require(bounds is None, "bounds cross break")
    else:
        ends = sorted((invert(pixel-radius), invert(pixel+radius)))
        require(isinstance(bounds, list) and len(bounds)==2 and all(map(equal, bounds, ends)),
                axis + " inconsistent bounds")


def load_pair(folder, case_id, case_root=None, source_id=None, require_digest=False):
    data = json.loads((folder / "calibration.json").read_text())
    require(data["case_id"] == case_id and data["status"] == "answered", "case or status")
    check_source_digest(data, case_root, source_id, require_digest)
    with (folder / "digitized.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    points = {}
    for point in data["points"]:
        key = point["id"], point.get("y_axis")
        require(key not in points and key[0], "duplicate or empty point")
        axes = data["axes"]
        y = axes["y"]
        if y.get("dual"):
            require(key[1] in ("left", "right"), "missing side")
            y = y[key[1]]
        else:
            require(key[1] is None, "unexpected side")
        for axis, spec in (("x", axes["x"]), ("y", y)):
            require(point[axis + "_unit"] == spec["unit"], "unit conflict")
            verify_reading(point, axis, spec)
            require(type(point[axis]) in (int, float) and math.isfinite(point[axis]), "invalid value")
        points[key] = point
    pending = points.copy()
    for row in rows:
        point = pending.pop((row["id"], row.get("y_axis")))
        require(len(reader.fieldnames) == len(point) and set(row) == set(point), "columns")
        for name, value in point.items():
            expected = "" if value is None else str(value)
            require(row[name] == expected, "CSV mismatch " + name)
    require(not pending, "missing CSV rows")
    return points


def load_artifact(path, label):
    def reject_constant(token):
        raise ValueError(f"non-finite JSON constant in {label}")
    try:
        data = json.loads(path.read_text(), parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid {label}: {exc}")
    require(isinstance(data, dict), f"{label} must be a JSON object")
    return data


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def table_artifact_path(root, raw, label):
    require(isinstance(raw, str) and raw.strip() and not Path(raw).is_absolute(),
            f"{label} must be a relative path")
    require(".." not in Path(raw).parts, f"{label} path traversal")
    try:
        path = (root / raw).resolve()
        path.relative_to(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"{label} outside request folder: {exc}")
    require(path.is_file(), f"{label} missing")
    return path


def checked_headers(payload, label):
    require(payload.get("status") == "answered", f"{label} status not answered")
    refused = payload.get("refused")
    require(isinstance(refused, list) and not refused, f"{label} refused non-empty")
    cells = payload.get("cells")
    require(isinstance(cells, list) and cells, f"{label} cells missing")
    checked = []
    for position, cell in enumerate(cells):
        require(isinstance(cell, dict), f"{label} cell not object")
        require(type(cell.get("index")) is int and cell["index"] == position,
                f"{label} index not contiguous")
        value = cell.get("value")
        require(isinstance(value, str), f"{label} value not text")
        chain = cell.get("headers")
        require(isinstance(chain, list) and chain, f"{label} headers missing")
        normalized = []
        for item in chain:
            require(isinstance(item, dict) and set(item) == {"id", "label"},
                    f"{label} header fields")
            require(isinstance(item["id"], str) and item["id"].strip()
                    and isinstance(item["label"], str) and item["label"].strip(),
                    f"{label} header id/label")
            normalized.append(dict(id=item["id"], label=item["label"]))
        checked.append(dict(index=position, value=value, headers=normalized))
    return checked


def checked_cell_values(payload, label, definitions, thresholds=False):
    status = payload.get("status")
    require(status == "answered" or (thresholds and status == "partial"), "cell status")
    require(payload.get("refused") == [], "refused cells")
    cells = payload.get("cells")
    require(isinstance(cells, list) and cells, "cells missing")
    checked = []
    for position, cell in enumerate(cells):
        require(isinstance(cell, dict) and type(cell.get("index")) is int
                and cell["index"] == position, "cell index")
        raw_text = cell.get("raw_text")
        require(isinstance(raw_text, str), f"{label} raw_text not text")
        expected = classify(raw_text, definitions)
        require(thresholds or expected["kind"] != "unknown", "unknown symbol")
        require(set(cell) == {"index", "headers", "raw_text"} | set(expected),
                "unexpected cell fields")
        for key, value in expected.items():
            if key in ("value", "limit"):
                require(finite_number(cell[key]), "invalid numeric field")
            require(cell[key] == value, f"{label} {key} conflicts with raw_text")
        checked.append(cell)
    if thresholds:
        require((status == "partial") == any(x["kind"] == "unknown" for x in checked),
                "unknown status mismatch")
    return checked


def build_tables(table_requests, required, root, thresholds=False):
    require(isinstance(table_requests, list), "tables must be a list")
    by_id = {}
    for entry in table_requests:
        require(isinstance(entry, dict)
                and set(entry) - {"definitions"} == {"source_id", "headers", "cell_values"},
                "table request fields")
        source_id = entry["source_id"]
        require(isinstance(source_id, str) and source_id in required,
                "unexpected table source_id")
        require(source_id not in by_id, "duplicate table source_id")
        headers_path = table_artifact_path(root, entry["headers"], "headers path")
        values_path = table_artifact_path(root, entry["cell_values"], "cell_values path")
        headers = checked_headers(
            load_artifact(headers_path, "headers artifact"), "headers")
        definitions = entry.get("definitions", {"—": "missing"})
        require(isinstance(definitions, dict) and all(
            classify(k, {})["kind"] == "unknown" and v in ("missing", "not_detected")
            for k, v in definitions.items()), "invalid symbol definitions")
        values = checked_cell_values(
            load_artifact(values_path, "cell_values artifact"), "cell_values", definitions, thresholds)
        require(len(headers) == len(values), "cell count mismatch")
        for head, cell in zip(headers, values):
            require(head["headers"] == cell["headers"], "header mismatch")
            require(head["value"] == cell["raw_text"], "raw_text mismatch")
        cells = []
        for cell in values:
            item = dict(index=cell["index"], raw_text=cell["raw_text"],
                        kind=cell["kind"])
            if "value" in cell:
                item["value"] = cell["value"]
            if "limit" in cell:
                item["limit"] = cell["limit"]
            if "limit_label" in cell:
                item["limit_label"] = cell["limit_label"]
            cells.append(item)
        by_id[source_id] = dict(
            source_id=source_id,
            table_id=source_id,
            header_paths=[[f"{h['id']}:{h['label']}" for h in cell["headers"]]
                          for cell in headers],
            cells=cells,
            headers_json=entry["headers"])
    require(len(by_id) == len(required), "missing table source_id")
    ordered = [by_id[source_id] for source_id in required]
    table_claims = []
    for table in ordered:
        for cell in table["cells"]:
            claim_kind = ("direct_observation"
                          if cell["kind"] in ("measured", "upper_bound", "lower_bound")
                          else "not_reported")
            table_claims.append(dict(
                kind=claim_kind,
                source_id=table["source_id"],
                location=f"{table['source_id']} / cell_index={cell['index']} / row_or_col",
                evidence=(cell["raw_text"] if not thresholds or cell["raw_text"].strip() else "[blank]")))
    kinds = {cell["kind"] for table in ordered for cell in table["cells"]}
    if "lower_bound" in kinds:
        if "upper_bound" in kinds:
            text = ("表格单元格按原文字面保留：upper_bound 只作严格上限、"
                    "lower_bound 只作严格下限，均不补零")
        else:
            text = "表格单元格按原文字面保留：lower_bound 只作严格下限、不补零"
        if kinds & {"missing", "not_detected"}:
            text += "；missing/not_detected 不补零"
        uncertainties = [text + "；完整表头链、原文本与语义见 result.tables。"]
    else:
        has_missing = any(cell["kind"] in ("upper_bound", "missing", "not_detected")
                          for table in ordered for cell in table["cells"])
        uncertainties = (["表格单元格按原文字面保留：upper_bound 只作严格上限、"
                          "missing/not_detected 不补零；完整表头链、原文本与语义见 result.tables。"]
                         if has_missing else [])
    return ordered, table_claims, uncertainties


def point_entries(case_id, source, refs, root, case_root, multi):
    require(isinstance(refs, list) and refs, "request fields")
    cache, answers, claims, points = {}, [], [], []
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {"folder", "id", "side"},
                "references only")
        folder = ref["folder"]
        require(isinstance(folder, str) and folder.strip()
                and not Path(folder).is_absolute(), "references only")
        path = (root / folder).resolve()
        path.relative_to(root)
        if path not in cache:
            cache[path] = load_pair(path, case_id, case_root, source, multi)
        point = cache[path][ref["id"], ref["side"]]
        loc = f"{ref['folder']}/calibration.json #{point['id']} ({ref['side'] or 'single'})"
        text = f"{point['id']}: x≈{point['x']} {point['x_unit']}, y≈{point['y']} {point['y_unit']}"
        points.append(dict(point, reference=ref))
        answers.append(dict(answer=text, reference=ref, source_id=source))
        claims.append(dict(kind="approximate_reading", source_id=source, location=loc,
                           evidence=f"{text}, pixel={point['source_pixel']}"))
    return points, answers, claims


def threshold_answers(questions, result, claims):
    require(isinstance(questions, list) and questions, "threshold_questions")
    tables = {t["source_id"]: t for t in result["tables"]}
    seen, answers = set(), []
    for q in questions:
        key, src, idx, t = (q[k] for k in ("question_id", "source_id", "cell_index", "threshold"))
        require(isinstance(key, str) and key.strip() and key not in seen and finite_number(t),
                "invalid question or threshold")
        seen.add(key)
        table = tables[src]
        require(type(idx) is int and 0 <= idx < len(table["cells"]), "cell index")
        cell = table["cells"][idx]
        metric, unit = q.get("metric"), q.get("unit")
        label = table["header_paths"][idx][-1].partition(":")[2]
        kind, limit = cell["kind"], cell.get("limit")
        judgment, reason = "unresolved", "insufficient information: " + kind
        if not (all(isinstance(x, str) and x.strip() for x in (metric, unit))
                and label == f"{metric} ({unit})"):
            reason = "metric or unit missing or mismatched"
        elif kind == "measured":
            judgment = cell["value"] > t
        elif limit is not None and kind == "lower_bound" and limit >= t:
            judgment = True
        elif limit is not None and kind == "upper_bound" and limit <= t:
            judgment = False
        text = f"{metric} ({unit}) > {t}? {judgment}"
        answer = dict(question_id=key, source_id=src, cell_index=idx, metric=metric,
                      unit=unit, threshold=t, judgment=judgment, claim_index=len(claims),
                      status="answered", answer=text)
        if judgment == "unresolved":
            answer["reason"] = reason
            answer["answer"] += " (" + reason + ")"
        claims.append(dict(kind="inference", source_id=src, cell_index=idx,
                           location=f"{src} / cell_index={idx} / row_or_col",
                           evidence=f"{label} [{cell['raw_text']}] {answer['answer']}"))
        answers.append(answer)
    result["point_answers"] = result["answers"]
    result["answers"] = answers


def build(case, req, root, case_root):
    scope = case["organizer_supplied_scope"]
    images = scope["required_actual_image_files"]
    tables = scope.get("required_literal_source_table_ids", [])
    require(isinstance(images, list) and images
            and all(isinstance(s, str) and s for s in images), "required images")
    has_tables = "tables" in req
    if "source_html" in case:
        from headers import extract
        mapping = case["source_html"]
        require(has_tables and isinstance(mapping, dict) and set(mapping) == set(tables),
                "incomplete source_html")
        seen = set()
        for entry in req["tables"]:
            path = table_artifact_path(case_root, mapping[entry["source_id"]], "source_html")
            identity = path.stat()
            key = (identity.st_dev, identity.st_ino)
            require(key not in seen, "shared source_html")
            seen.add(key)
            original = checked_headers(extract(path.read_text(encoding="utf-8")), "source_html")
            artifact = table_artifact_path(root, entry["headers"], "headers")
            require(original == checked_headers(load_artifact(artifact, "headers"), "headers"),
                    "source_html mismatch")
    if "sources" in req:
        allowed = {"sources", "extras"} | ({"tables"} if has_tables else set())
        require(set(req) == allowed and isinstance(req["sources"], list), "request fields")
        require(not has_tables or (isinstance(req["tables"], list) and req["tables"]),
                "tables must be a non-empty list")
        manifest = json.loads((root / "sources.json").read_text())
        require(isinstance(manifest, dict) and len(images) == len(set(images)) > 1
                and set(manifest) == set(images), "source manifest")
        entries = {}
        used = set()
        for item in req["sources"]:
            require(isinstance(item, dict) and set(item) == {"source_id", "refs"}
                    and isinstance(item["refs"], list) and item["refs"], "source fields")
            source = item["source_id"]
            require(source in manifest and source not in entries, "duplicate or unknown source")
            folder = manifest[source]
            require(isinstance(folder, str) and folder.strip() and not Path(folder).is_absolute(),
                    "relative folder required")
            require(".." not in Path(folder).parts, "relative folder required")
            path = (root / folder).resolve()
            path.relative_to(root)
            require(path != root and path not in used, "shared folder")
            used.add(path)
            for filename in ("calibration.json", "digitized.csv"):
                require((path / filename).resolve().parent == path, "artifact escaped folder")
            require(all(ref["folder"] == manifest[source] for ref in item["refs"]),
                    "source conflict")
            entries[source] = item
        require(set(entries) == set(images), "missing source")
        figures, answers, claims = [], [], []
        for source in images:
            points, ans, cls = point_entries(
                case["case_id"], source, entries[source]["refs"], root, case_root, True)
            figures.append(dict(source_id=source, points=points))
            answers.extend(ans)
            claims.extend(cls)
    else:
        allowed = {"source_id", "refs", "extras"} | ({"tables"} if has_tables else set())
        require(set(req) == allowed and req["refs"], "request fields")
        source = req["source_id"]
        require(images == [source], "point mode requires one image")
        points, answers, claims = point_entries(
            case["case_id"], source, req["refs"], root, case_root, False)
        figures = [dict(source_id=source, points=points)]
    if has_tables:
        table_objs, table_claims, table_uncertainties = build_tables(
            req["tables"], tables, root, "threshold_questions" in case)
        claims.extend(table_claims)
        result = dict(scope=dict(required_images=images, required_tables=tables,
                                 coverage=images + tables),
                      figures=figures, answers=answers,
                      tables=table_objs, unprovided_objects=[])
        doc = dict(case_id=case["case_id"], status="answered",
                   result=result, claims=claims, uncertainties=table_uncertainties)
    else:
        result = dict(scope=dict(required_images=images, required_tables=tables,
                                 coverage=images + tables),
                      figures=figures, answers=answers,
                      tables=[dict(source_id=t, status="not_reported") for t in tables],
                      unprovided_objects=[])
        doc = dict(case_id=case["case_id"], status="partial" if tables else "answered",
                   result=result, claims=claims,
                   uncertainties=["表格需另行读取"] if tables else [])
    if "threshold_questions" in case:
        require(has_tables, "thresholds require tables")
        threshold_answers(case["threshold_questions"], result, claims)
        if any(a["judgment"] == "unresolved" for a in result["answers"]):
            doc["status"] = "partial"
    require(set(req["extras"]) == set(case["output_contract"]) - set(doc), "contract extras")
    doc.update(req["extras"])
    return doc


def main(casefile, request, output):
    doc = build(json.loads(casefile.read_text()), json.loads(request.read_text()), request.resolve().parent, casefile.resolve().parent)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        p = Path(temp) / "result.json"
        p.write_text(json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2))
        subprocess.run([sys.executable, "-B", Path(__file__).with_name("validate_result.py"),
                        p, "--case", casefile], check=True, timeout=10)
        os.replace(p, output / "result.json")


if __name__ == "__main__":
    try:
        main(*map(Path, sys.argv[1:]))
    except (ArithmeticError, ValueError, KeyError, TypeError, OSError, AttributeError, csv.Error, subprocess.SubprocessError) as exc:
        sys.exit(print("refused", exc, file=sys.stderr) or 2)
