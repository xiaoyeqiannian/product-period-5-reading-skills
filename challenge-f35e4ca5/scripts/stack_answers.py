"""Read complete zero-based linear stacks from one figure."""
import json, math, statistics, sys
from pathlib import Path
from pixel_probe import analyze
from stacked_bars import extract, resolve_inner_baseline
from build_result import build_tables

def require(ok):
    if not ok:
        raise ValueError("incomplete or inconsistent stack evidence")

def find_scope(case):
    present = []
    for key in ("organizer_supplied_scope", "supplied_scope"):
        if key in case:
            value = case[key]
            require(isinstance(value, dict))
            present.append((key, value))
    require(present)
    def canonical(scope):
        images = scope.get("required_actual_image_files", [])
        tables = scope.get("required_literal_source_table_ids", [])
        require(isinstance(images, list) and isinstance(tables, list))
        return images, tables
    if len(present) == 2:
        require(canonical(present[0][1]) == canonical(present[1][1]))
    return dict(present[0][1])

def clean(value):
    value = round(float(value), 6)
    return 0.0 if value == 0 else value


def axis_calibration(ticks):
    """Residuals of each labeled tick against the first-to-last straight line."""
    first, last = ticks[0], ticks[-1]
    p0, p1 = float(first["pixel"]), float(last["pixel"])
    v0, v1 = float(first["label"]), float(last["label"])
    require(p1 != p0 and v1 != v0)
    rows = []
    for tick in ticks:
        label, pixel = float(tick["label"]), float(tick["pixel"])
        expected = p0 + (label - v0) * (p1 - p0) / (v1 - v0)
        residual = pixel - expected
        rows.append(dict(label=tick["label"], pixel=clean(pixel),
                         expected_pixel=clean(expected),
                         residual_px=clean(residual)))
    maximum = max(abs(row["residual_px"]) for row in rows)
    return dict(reference="straight line through first and last labeled ticks",
                tick_count=len(rows), ticks=rows,
                max_abs_tick_deviation_px=clean(maximum), tolerance_px=1.0,
                folded_into_difference_range=False,
                note="Tick deviation is reported separately; difference_range and "
                     "order use only edge localization ±0.5 px per edge "
                     "(±1 px per segment, ±2 px per difference).")


def scale_bounds(ticks):
    require(len(ticks) >= 3)
    points = [(float(t["pixel"]), float(t["label"])) for t in ticks]
    require(all(math.isfinite(p) and math.isfinite(v) for p, v in points))
    require(all(p < q and v > w for (p, v), (q, w) in zip(points, points[1:])))
    span = points[-1][0] - points[0][0]
    height = points[0][1]
    require(points[-1][1] == 0 and span > 1 and height > 0)
    bounds = [height / (span + 1), height / (span - 1)]
    require(all(math.isfinite(s) and s > 0 for s in bounds))
    return bounds


def compare(answers, pair, scale, ticks):
    require(isinstance(pair, list) and len(pair)==2)
    require(all(isinstance(key, list) and len(key)==2 for key in pair))
    (g1,s1),(g2,s2) = pair
    require((g1==g2) != (s1==s2))
    index = {(a["group"],a["series"]):a for a in answers}
    left,right = [index[tuple(key)] for key in pair]
    # Each segment has two independently located edges, each within half a pixel.
    ranges = [[a["value"]-scale,a["value"]+scale] for a in (left,right)]
    delta = left["value"]-right["value"]
    pixels = left["height_pixels"]-right["height_pixels"]
    interval = [(pixels-2)*scale,(pixels+2)*scale]
    order = "greater" if pixels>2 else "less" if pixels < -2 else "unresolved"
    axis = axis_calibration(ticks)
    bounds = scale_bounds(ticks)
    corners = [(pixels + edge) * s for s in bounds for edge in (-2, 2)]
    axis["sensitivity"] = dict(endpoint_error_px=0.5, scale_range=bounds,
        scale_unit=left["unit"] + "/px", difference_unit=left["unit"],
        shared_scale_only_range=sorted(pixels * s for s in bounds),
        combined_difference_range=[min(corners), max(corners)])
    return dict(pair=pair,unit=left["unit"],segment_ranges=ranges,difference=delta,
                difference_range=interval,order=order,statistical_significance="not_determined",
                axis_calibration=axis,
                basis="±0.5 px per edge, fixed axis calibration; not a confidence interval")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def check_positions(req, bars):
    if not {"group_label_positions", "group_label_alignment"} & req.keys():
        return None
    positions = req["group_label_positions"]
    require(req["group_label_alignment"] == "horizontal_center")
    require(isinstance(positions, dict) and set(positions) == set(req["groups"]))
    for group, bar in zip(req["groups"], bars):
        x = positions[group]
        require(type(x) in (int, float) and math.isfinite(x))
        require(bar["x_left_pixel"] <= x <= bar["x_right_pixel"])
        require(abs(x - bar["center_x_pixel"]) <= 2)
    return positions


def compare_panels(result, pair):
    from units import convert
    require(isinstance(pair, list) and len(pair) == 2)
    keys = {"panel_id", "group", "series"}
    require(all(isinstance(k, dict) and set(k) == keys for k in pair))
    require(pair[0]["panel_id"] != pair[1]["panel_id"])
    sides = []
    for key in pair:
        a, = [a for a in result["answers"] if all(a[k] == key[k] for k in keys)]
        fig, = [f for f in result["figures"] if f["panel_id"] == key["panel_id"]]
        if not sides:
            target = a["unit"]
        def converted(value):
            return convert(dict(source=a["unit"], target=target, value=value, error=0))["value"]
        ticks = fig["ticks"]
        low, high = map(converted, scale_bounds(ticks))
        axis = axis_calibration(ticks)
        axis.update(note="Independent endpoint and edge bounds; residuals reported separately.",
                    scale_range=[low, high], scale_unit=target+"/px", endpoint_error_px=0.5)
        h = a["height_pixels"]
        sides.append(dict(**key, frame=fig["frame"], source_unit=a["unit"],
                          value=converted(a["value"]), edge_error=converted(a["scale"]),
                          reading_range=[(h-1)*low, (h+1)*high], axis_calibration=axis))
    first, second = sides
    x, y = first["reading_range"], second["reading_range"]
    lo, hi = x[0]-y[1], x[1]-y[0]
    delta = first["value"]-second["value"]
    require(all(math.isfinite(t) for t in (lo, hi, delta)))
    # Normalize only floating-point arithmetic rounding residuals.  Each
    # endpoint is a division, a unit-factor multiply and an edge multiply, so
    # 8*machine_epsilon*magnitude covers their rounding (no absolute floor)
    # without swallowing real gaps between O(1) values.
    magnitude = max(abs(v) for v in (lo, hi, delta, x[0], x[1], y[0], y[1]))
    tolerance = 8.0 * sys.float_info.epsilon * magnitude
    lo = 0.0 if abs(lo) <= tolerance else lo
    hi = 0.0 if abs(hi) <= tolerance else hi
    delta = 0.0 if abs(delta) <= tolerance else delta
    order = "greater" if lo > 0 else "less" if hi < 0 else "unresolved"
    return dict(pair=pair, sides=sides, unit=target, difference=delta,
                difference_range=[lo, hi], order=order,
                statistical_significance="not_determined",
                basis="Independent ±0.5 px per edge and tick endpoint; not a confidence interval")


def build(case, req, path):
    if "panels" not in req:
        return single(case, req, path)
    from panel_probe import analyze as discover
    joint = "tables" in req
    scope = find_scope(case)
    if joint:
        require(set(req) - {"compare"} == {"image", "panels", "tables"})
        require(isinstance(req["tables"], list) and req["tables"])
        required_tables = scope["required_literal_source_table_ids"]
        require(isinstance(required_tables, list) and required_tables)
        table_objs, table_claims, table_uncertainties = build_tables(
            req["tables"], required_tables, path.resolve().parent)
    else:
        require(set(req) - {"compare"} == {"image", "panels"})
        require(not scope.get("required_literal_source_table_ids"))
    info = discover({"image": req["image"]}, path)
    panels, specs = info["panels"], req["panels"]
    require(info["status"] == "answered" and len(panels) >= 2)
    require(isinstance(specs, dict) and set(specs) == {p["id"] for p in panels})
    width, height = info["image_size"]
    doc = None
    for panel in panels:
        key = panel["id"]
        spec = specs[key]
        require(isinstance(spec, dict) and set(spec) <= {
            "groups", "series", "series_colors", "axis",
            "group_label_positions", "group_label_alignment"})
        axis = spec["axis"]
        require(isinstance(axis, dict) and set(axis) == {"source_panel", "left", "unit"})
        require(axis["source_panel"] == key)
        local = dict(spec, image=req["image"], labels={"left":axis["left"]}, unit=axis["unit"])
        x,y,r,b = panel["plot_bbox"]
        # Include tick marks outside the frame, never scan these margins for bars.
        roi = [max(0, math.floor(x)-16), max(0, math.floor(y)-8),
               min(width, math.ceil(r)+9), min(height, math.ceil(b)+17)]
        for other in panels:
            left, top, right, bottom = other["plot_bbox"]
            if max(x, left) < min(r, right):
                if bottom == y:
                    roi[1] = math.floor(y)
                if top == b:
                    roi[3] = math.ceil(b) + 1
        part = single(case, local, path, panel, roi, allow_tables=joint)
        result = part["result"]
        for claim in part["claims"]:
            claim["location"] = f"{key} {panel['plot_bbox']} " + claim["location"]
        part["uncertainties"] = [key + " " + t for t in part["uncertainties"]]
        if doc is None:
            doc = part
        else:
            for field in ("claims", "uncertainties"):
                doc[field].extend(part[field])
            for field in ("figures", "answers"):
                doc["result"][field].extend(result[field])
    doc["uncertainties"].append("Panel IDs follow geometric reading order only. Check printed names and tick transcriptions independently.")
    if joint:
        src, = scope["required_actual_image_files"]
        doc["result"]["tables"] = table_objs
        doc["claims"].extend(table_claims)
        doc["uncertainties"].extend(table_uncertainties)
        doc["result"]["scope"] = dict(
            required_images=[src], required_tables=list(required_tables),
            coverage=[src] + list(required_tables))
    if "compare" in req:
        item = compare_panels(doc["result"], req["compare"])
        doc["result"]["comparison"] = item
        doc["claims"].append(dict(kind="inference", source_id=scope["required_actual_image_files"][0],
            location=str(item["pair"]),
            evidence=f'first minus second ≈ {item["difference"]:g} {item["unit"]}, '
                     f'{item["difference_range"]} {item["unit"]}, {item["order"]}. ' + item["basis"]))
    return doc

def single(case, req, path, panel=None, roi=None, allow_tables=False):
    scope = find_scope(case)
    src, = scope["required_actual_image_files"]
    require(Path(req["image"]).name == src
            and (allow_tables or not scope.get("required_literal_source_table_ids")))
    groups, names, unit = req["groups"], req["series"], req["unit"]
    for seq in (groups, names):
        require(isinstance(seq, list) and seq and len(set(seq)) == len(seq)
                and all(isinstance(s, str) and s.strip() for s in seq))
    require(isinstance(unit, str) and unit.strip() and len(names)==len(req["series_colors"]))
    request = dict(image=req["image"], labels=req["labels"])
    if panel:
        request["roi"] = roi
    probe = analyze(request, path)
    require(probe["status"]=="answered")
    ticks = probe["labeled_ticks"]["left"]
    x,y,r,b = probe["plot_bbox"]
    require(len(ticks)>=3 and float(ticks[-1]["label"])==0)
    box = [round(x)+1, math.floor(y)+1, math.floor(r), round(b)]
    if panel:
        require(all(abs(a-b_) <= 1 for a,b_ in zip(probe["plot_bbox"], panel["plot_bbox"])))
        box = list(panel["scope_bbox"])
    old_baseline = box[-1]
    baseline = resolve_inner_baseline(
        req["image"], probe["plot_bbox"], box, req["series_colors"],
        req.get("color_tolerance"))
    require(abs(ticks[-1]["pixel"] - baseline) <= 1
            or abs(ticks[-1]["pixel"] - float(b)) <= 1)
    scale_bounds(ticks)
    scale = float(ticks[0]["label"])/(ticks[-1]["pixel"]-ticks[0]["pixel"])
    require(math.isfinite(scale) and scale>0)
    for tick in ticks:
        require(abs(ticks[-1]["pixel"]-tick["pixel"]-float(tick["label"])/scale)<=1)
    box = list(box)
    box[3] = baseline
    data = extract(dict(image=req["image"], series_colors=req["series_colors"],
                        plot_bbox=box, baseline_pixel=baseline,
                        color_tolerance=req.get("color_tolerance")), path)
    require(data["status"]=="answered" and len(data["bars"])==len(groups))
    positions = check_positions(req, data["bars"])
    answers, claims = [], []
    for group, bar in zip(groups, data["bars"]):
        require(sorted(z["series_index"] for z in bar["segments"])==list(range(len(names))))
        for z in bar["segments"]:
            series = names[z["series_index"]]
            value = z["height_pixels"]*scale
            require(math.isfinite(value))
            answers.append(dict(source_id=src,group=group,series=series,value=value,unit=unit,
                                center_x_pixel=bar["center_x_pixel"],**z))
            claims.append(dict(kind="approximate_reading",source_id=src,
                location=f"{group} {series} x={bar['center_x_pixel']} y=[{z['top_pixel']},{z['bottom_pixel']})",
                evidence=f"{z['height_pixels']} px × {scale:g} {unit}/px ≈ {value:g} {unit}"))
            if positions:
                answers[-1]["label_x_pixel"] = positions[group]
                claims[-1]["location"] += f" label_x={positions[group]}"
    scope["coverage"]=[src]
    uncertain = data["uncertainties"]+[f"1 px ≈ {scale:g} {unit}"]
    if baseline != old_baseline:
        uncertain.append(
            f"Baseline pixel adjusted inward from {old_baseline} to {baseline} "
            "using the axis spine/tick inner edge; bars still must end at "
            "baseline-1.")
    doc = dict(case_id=case["case_id"],status="answered",claims=claims,
                uncertainties=uncertain,
                result=dict(scope=scope,figures=[dict(source_id=src,ticks=ticks,plot_bbox=box)],
                            tables=[],answers=answers,unprovided_objects=[]))

    if positions:
        doc["uncertainties"].append("Horizontal centered labels within 2 px of bar centers: order only, transcription unverified.")
    if panel:
        meta = dict(panel_id=panel["id"], panel_order=panel["order"], scale=scale, unit=unit)
        doc["result"]["figures"][0].update(meta, frame=panel["plot_bbox"], scope_bbox=box)
        for answer in answers:
            answer.update(meta)
    if "compare" in req:
        item = compare(answers,req["compare"],scale,ticks)
        doc["result"]["comparison"] = item
        claims.append(dict(kind="inference",source_id=src,location=str(item["pair"]),
                           evidence=f'first minus second ≈ {item["difference"]:g} {unit}, '
                                    f'{item["difference_range"]} {unit}, {item["order"]}. '
                                    + item["basis"]))
    return doc

if __name__=="__main__":
    try:
        case, req, out = map(Path,sys.argv[1:])
        result = build(json.loads(case.read_text()),json.loads(req.read_text(), object_pairs_hook=unique),req)
        out.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError) as exc:
        sys.exit(2)
