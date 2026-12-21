"""Connected components of opaque, solid or hollow circular markers."""
import json
import math
import sys
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw
from curve_trace import parse_bbox, parse_color, parse_tolerance, TraceRefusal
from math import dist


def extract_exact(q):
    im = Image.open(image_path(q)).convert('RGBA')
    l,t,r,b = parse_bbox(q['plot_bbox'])
    if l < 0 or t < 0 or r > im.width or b > im.height:
        raise ValueError('outside image')
    rgb = parse_color(q['series_color'])
    tol = parse_tolerance(q.get('color_tolerance'))
    marker = q.get('marker','solid')
    if marker == 'hollow':
        widths = q['line_width']
        if type(widths) is int:
            widths = [widths]
        if not isinstance(widths,list) or not widths or any(type(w) is not int or w<1 for w in widths):
            raise ValueError('expected positive integer line width(s)')
    elif marker != 'solid' or 'line_width' in q:
        raise ValueError('line_width requires marker=hollow')
    mask = {(x,y) for y in range(t,b) for x in range(l,r)
            if im.getpixel((x,y))[3] == 255 and dist(im.getpixel((x,y))[:3],rgb) <= tol}
    points, ambiguous = [], []
    while mask:
        stack = [mask.pop()]
        region = set(stack)
        while stack:
            x,y = stack.pop()
            for u in range(x-1,x+2):
                for v in range(y-1,y+2):
                    if (u,v) in mask:
                        mask.remove((u,v))
                        region.add((u,v))
                        stack.append((u,v))
        xs,ys = zip(*region)
        a,h,z,k = min(xs),min(ys),max(xs),max(ys)
        n = z-a+1
        if n >= 3 and z-a == k-h and l<a and t<h and z<r-1 and k<b-1:
            for width in (sorted(set(widths)) if marker=='hollow' else [0]):
                if 2*width>=n:
                    continue
                disk = Image.new('1',(n,n))
                draw = ImageDraw.Draw(disk)
                if width:
                    draw.ellipse((0,0,n-1,n-1),outline=1,width=width)
                else:
                    draw.ellipse((0,0,n-1,n-1),fill=1)
                if sum(disk.getdata()) == len(region) and all(disk.getpixel((x-a,y-h)) for x,y in region):
                    point = dict(x_pixel=(a+z)/2,y_pixel=(h+k)/2)
                    if width:
                        point.update(line_width=width,diameter=n,matched_pixels=len(region))
                    points.append(point)
                    break
            else:
                ambiguous.append([a,h,z+1,k+1])
            continue
        ambiguous.append([a,h,z+1,k+1])
    points.sort(key=lambda p:(p['x_pixel'],p['y_pixel']))
    return dict(points=points, ambiguous=sorted(ambiguous),
                status='insufficient_evidence' if not points else 'partial' if ambiguous else 'answered')


def image_path(q):
    path = Path(q['image'])
    return path if path.is_absolute() else Path(sys.argv[1]).parent / path


def visible_disk(region, weights, px, colors, a, h, z, k):
    # Fit only small disks with all four extrema substantially preserved.
    w, height = z-a+1, k-h+1
    if not (9 <= min(w,height) and max(w,height) <= 48 and abs(w-height) <= 2):
        return
    mx, my = (a+z)/2, (h+k)/2
    samples, mask = [], set()
    for y in range(h-1,k+2):
        for x in range(a-1,z+2):
            if (x,y) in region:
                samples.append((x,y,weights[x,y]))
            elif px[x,y][3] == 255 and any(dist(px[x,y][:3],c) <= 5 for c in colors):
                mask.add((x,y))
            else:
                samples.append((x,y,0))
    if not mask:
        return
    area = sum(weights[p] for p in region)
    fits = []
    for dx in (-.5,0,.5):
        for dy in (-.5,0,.5):
            cx, cy = mx+dx, my+dy
            radial = [(math.hypot(x-cx,y-cy),v) for x,y,v in samples]
            for step in range(-4,3):
                radius = (w+height)/4 + step/4
                if not .78 <= area/(math.pi*radius**2) <= 1:
                    continue
                err = sum(abs(v-min(1,max(0,radius+.5-d))) for d,v in radial)
                if err > .082*area:
                    continue
                hidden = sum(math.hypot(x-cx,y-cy)<radius-.5 for x,y in mask)
                if hidden >= 3:
                    fits.append((err,cx,cy,radius,hidden))
    if fits:
        _,cx,cy,radius,hidden = min(fits)
        return dict(x_pixel=cx,y_pixel=cy,diameter=2*radius,effective_area=round(area,4),
                    matched_pixels=len(region),occluded_pixels=hidden)


def extract_antialiased(q):
    """Soft coverage segmentation between inferred background and series colour.

    Requires the explicit request flag ``antialiased: true`` with the default
    solid circular marker.  Each kept pixel receives its projection coverage
    onto the background -> series-colour segment; pixels whose RGB residual
    from that segment exceeds the 8-bit tolerance are discarded.  Components
    are accepted only when their weighted coverage fits a filled disk template,
    so touching/overlapped, clipped, hollow, non-circular and mixed-colour
    marks are reported as ambiguous rather than split or guessed.
    """
    im = Image.open(image_path(q)).convert('RGBA')
    l,t,r,b = parse_bbox(q['plot_bbox'])
    if l < 0 or t < 0 or r > im.width or b > im.height:
        raise ValueError('outside image')
    if q.get('marker','solid') != 'solid':
        raise ValueError("antialiased mode requires marker='solid'")
    if 'line_width' in q:
        raise ValueError('line_width requires marker=hollow')
    rgb = parse_color(q['series_color'])
    parse_tolerance(q.get('color_tolerance'))
    px = im.load()
    if 'background_color' in q:
        bg = parse_color(q['background_color'])
    else:
        counts = Counter()
        for y in range(t,b):
            for x in range(l,r):
                p = px[x,y]
                if p[3] == 255:
                    counts[p[:3]] += 1
        if not counts:
            raise ValueError('no opaque background pixels in plot_bbox')
        bg = list(counts.most_common(1)[0][0])
    dvec = [rgb[i] - bg[i] for i in range(3)]
    dd = sum(v*v for v in dvec)
    if dd < 24*24:
        raise ValueError('series_color too close to background')
    colors = [parse_color(c) for c in (q.get('occluder_colors') or [])]
    if any(min(dist(c,bg),dist(c,rgb)) < 24 for c in colors):
        raise ValueError('occluder must differ from background and series')
    residual_limit = max(3.5, 0.015 * math.sqrt(dd))
    weights = {}
    for y in range(t,b):
        for x in range(l,r):
            p = px[x,y]
            if p[3] != 255:
                continue
            v = [p[i] - bg[i] for i in range(3)]
            a = sum(v[i]*dvec[i] for i in range(3)) / dd
            if a < 0.08:
                continue
            if a > 1.0:
                a = 1.0
            recon = [bg[i] + a*dvec[i] for i in range(3)]
            res = math.sqrt(sum((p[i]-recon[i])**2 for i in range(3)))
            if res > residual_limit:
                continue
            weights[(x,y)] = a
    remaining = set(weights)
    legend = q.get('legend_bbox')
    boxes = []
    if legend is not None:
        if not isinstance(legend, (list, tuple)) or not legend:
            raise ValueError('expected a box or nonempty list of boxes')
        boxes = [parse_bbox(box) for box in legend] if isinstance(legend[0], (list, tuple)) else [parse_bbox(legend)]
    for left, top, right, bottom in boxes:
        if not (0 <= left < right <= im.width and 0 <= top < bottom <= im.height):
            raise ValueError('legend outside image')
    points, ambiguous = [], []
    while remaining:
        stack = [remaining.pop()]
        region = set(stack)
        while stack:
            x,y = stack.pop()
            for u in range(x-1,x+2):
                for v in range(y-1,y+2):
                    if (u,v) in remaining:
                        remaining.remove((u,v))
                        region.add((u,v))
                        stack.append((u,v))
        xs = [p[0] for p in region]
        ys = [p[1] for p in region]
        a,h,z,k = min(xs),min(ys),max(xs),max(ys)
        # Mask whole components only. Cutting before segmentation can create a false circle.
        if any(left <= a and z < right and top <= h and k < bottom
               for left, top, right, bottom in boxes):
            continue
        if any(a < right and z >= left and h < bottom and k >= top
               for left, top, right, bottom in boxes):
            ambiguous.append([a,h,z+1,k+1])
            continue
        if not (l < a and t < h and z < r-1 and k < b-1):
            ambiguous.append([a,h,z+1,k+1])
            continue
        area = sum(weights[p] for p in region)
        if area <= 0:
            ambiguous.append([a,h,z+1,k+1])
            continue
        cx = sum(p[0]*weights[p] for p in region) / area
        cy = sum(p[1]*weights[p] for p in region) / area
        radius = math.sqrt(area / math.pi)
        ww, hh = z-a+1, k-h+1
        valid = ww >= 3 and hh >= 3 and radius >= 1.5
        if valid and max(ww,hh) / min(ww,hh) > 1.35:
            valid = False
        if valid:
            err = 0.0
            x0, x1 = max(l, a-1), min(r, z+2)
            y0, y1 = max(t, h-1), min(b, k+2)
            for yy in range(y0,y1):
                for xx in range(x0,x1):
                    actual = weights[(xx,yy)] if (xx,yy) in region else 0.0
                    pred = radius + 0.5 - math.hypot(xx-cx, yy-cy)
                    if pred < 0.0:
                        pred = 0.0
                    elif pred > 1.0:
                        pred = 1.0
                    err += abs(actual - pred)
            if err / area > 0.08:
                valid = False
        if not valid:
            if colors:
                fit = visible_disk(region, weights, px, colors, a,h,z,k)
                if fit:
                    points.append(fit)
                    continue
            ambiguous.append([a,h,z+1,k+1])
            continue
        points.append(dict(x_pixel=round(cx,4), y_pixel=round(cy,4),
                           diameter=round(2*radius,4),
                           effective_area=round(area,4),
                           matched_pixels=len(region)))
    points.sort(key=lambda p:(p['x_pixel'],p['y_pixel']))
    return dict(points=points, ambiguous=sorted(ambiguous),
                status='insufficient_evidence' if not points else 'partial' if ambiguous else 'answered',
                mode='antialiased', background_color=list(bg))


def extract(q):
    if 'antialiased' in q:
        flag = q['antialiased']
        if type(flag) is not bool:
            raise ValueError('antialiased must be boolean true or false')
        if flag:
            return extract_antialiased(q)
    if q.get('legend_bbox') is not None:
        raise ValueError('legend exclusion requires antialiased=true')
    return extract_exact(q)


if __name__ == '__main__':
    try:
        result = extract(json.loads(Path(sys.argv[1]).read_text()))
    except (TraceRefusal, KeyError, TypeError, OSError, ValueError) as exc:
        result = dict(status='insufficient_evidence',points=[],reason=str(exc))
    print(json.dumps(result))
    sys.exit(0 if result['status']=='answered' else 2)
