"""Invert a sampled, uniformly spaced color ramp at an opaque pixel."""
import json
import math
from pathlib import Path
import sys
from PIL import Image


def read(q):
    im = Image.open(Path(sys.argv[1]).parent / q['image']).convert('RGBA')

    def pixel(pair):
        x,y = pair
        if type(x)!=int or type(y)!=int or not (0<=x<im.width and 0<=y<im.height):
            raise ValueError('outside image')
        color = im.getpixel((x,y))
        if color[3]!=255:
            raise ValueError('transparent')
        return color[:3]

    lo,hi = q['limits']
    norm = q['norm']
    if any(type(v) not in (float,int) or not math.isfinite(v) for v in (lo,hi)) or lo==hi:
        raise ValueError('invalid limits')
    if norm not in ('linear','log10','twoslope') or norm=='log10' and min(lo,hi)<=0:
        raise ValueError('invalid norm')
    if q.get('masked',False) is not False:
        raise ValueError('masked')
    target = pixel(q['point'])
    ramp = [pixel(p) for p in q['bar']]
    hits = [i for i,c in enumerate(ramp) if target==c]
    if len(ramp)<2 or len(hits)!=1:
        raise ValueError('missing or ambiguous color')
    t = hits[0]/(len(ramp)-1)
    if norm=='twoslope':
        center = q['center']
        if (type(center) not in (int,float) or not math.isfinite(center)
                or not min(lo,hi)<center<max(lo,hi)):
            raise ValueError('invalid center')
        if len(ramp)%2==0:
            raise ValueError('odd sample count required for exact midpoint')
        if t<=0.5:
            return (1-2*t)*lo+2*t*center
        return (2-2*t)*center+(2*t-1)*hi
    if norm=='log10':
        return 10**((1-t)*math.log10(lo)+t*math.log10(hi))
    return (1-t)*lo+t*hi


if __name__=='__main__':
    try:
        value = read(json.loads(Path(sys.argv[1]).read_text()))
        print(json.dumps(dict(status='answered',value=value),allow_nan=False))
    except (KeyError,TypeError,ValueError,OSError,OverflowError) as exc:
        print(json.dumps(dict(status='insufficient_evidence',reason=str(exc))))
        sys.exit(2)
