"""Connected components of opaque, solid circular markers."""
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw
from curve_trace import parse_bbox, parse_color, parse_tolerance, TraceRefusal
from math import dist


def extract(q):
    im = Image.open(Path(sys.argv[1]).parent / q['image']).convert('RGBA')
    l,t,r,b = parse_bbox(q['plot_bbox'])
    if l < 0 or t < 0 or r > im.width or b > im.height:
        raise ValueError('outside image')
    rgb = parse_color(q['series_color'])
    tol = parse_tolerance(q.get('color_tolerance'))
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
            disk = Image.new('1',(n,n))
            ImageDraw.Draw(disk).ellipse((0,0,n-1,n-1),fill=1)
            if sum(disk.getdata()) == len(region) and all(disk.getpixel((x-a,y-h)) for x,y in region):
                points.append(dict(x_pixel=(a+z)/2,y_pixel=(h+k)/2))
                continue
        ambiguous.append([a,h,z+1,k+1])
    points.sort(key=lambda p:(p['x_pixel'],p['y_pixel']))
    return dict(points=points, ambiguous=sorted(ambiguous),
                status='insufficient_evidence' if not points else 'partial' if ambiguous else 'answered')


if __name__ == '__main__':
    try:
        result = extract(json.loads(Path(sys.argv[1]).read_text()))
    except (TraceRefusal, KeyError, TypeError, OSError, ValueError) as exc:
        result = dict(status='insufficient_evidence',points=[],reason=str(exc))
    print(json.dumps(result))
    sys.exit(0 if result['status']=='answered' else 2)
