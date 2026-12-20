"""Signed trapezoidal areas over explicitly continuous segments."""
import argparse
import json
import math
from pathlib import Path

def integrate(q):
    if not isinstance(q,dict):
        raise ValueError('expected object')
    units = [q.get(k) for k in ('y_unit','x_unit')]
    if not all(isinstance(u,str) and u.strip() for u in units):
        raise ValueError('missing unit')
    segments = q.get('segments')
    if not isinstance(segments,list) or not segments:
        raise ValueError('missing segments')
    areas, ranges = [], []
    for points in segments:
        if not isinstance(points,list) or len(points)<2:
            raise ValueError('need two or more points per segment')
        for pair in points:
            if not isinstance(pair,list) or len(pair)!=2 or not all(
                    type(x) in (int,float) and math.isfinite(x) for x in pair):
                raise ValueError('invalid point; split at gaps')
        if points[0][0] > points[-1][0]:
            points = points[::-1]
        terms = []
        for (x,y),(xx,yy) in zip(points,points[1:]):
            if xx <= x:
                raise ValueError('nonmonotonic or duplicate x')
            terms.append((xx-x)*(y+yy)/2)
        ranges.append((points[0][0],points[-1][0]))
        areas.append(math.fsum(terms))
    ordered = sorted(ranges)
    if any(b>c for (_,b),(c,_) in zip(ordered,ordered[1:])):
        raise ValueError('overlapping segments')
    total = math.fsum(areas)
    if not math.isfinite(total):
        raise ValueError('nonfinite integral')
    return dict(status='answered',areas=areas,ranges=ranges,covered_area=total,
                unit='·'.join(u.strip() for u in units))
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request',type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    args = parser.parse_args()
    try:
        result = integrate(json.loads(args.request.read_text(encoding='utf8')))
    except (ValueError,TypeError,OverflowError,OSError) as exc:
        result = dict(status='insufficient_evidence',reason=str(exc))
    args.output_dir.mkdir(parents=True,exist_ok=True)
    (args.output_dir/'integral.json').write_text(json.dumps(result,allow_nan=False))
    raise SystemExit(0 if result['status']=='answered' else 2)
