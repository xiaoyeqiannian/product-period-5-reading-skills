"""Convert absolute values and absolute error magnitudes together."""
import argparse
import json
import math
from pathlib import Path

PREFIX = {'':0, 'k':3, 'M':6, 'm':-3, 'µ':-6, 'μ':-6, 'n':-9, 'p':-12}
UNITS = {p+b:(b,e) for p,e in PREFIX.items() for b in ('V','m')}

def convert(q):
    if not isinstance(q, dict):
        raise ValueError('expected object')
    src, dst = q.get('source'), q.get('target')
    if src not in UNITS or dst not in UNITS:
        raise ValueError('unknown unit')
    if UNITS[src][0] != UNITS[dst][0]:
        raise ValueError('incompatible dimensions')
    k = 10.0 ** (UNITS[src][1] - UNITS[dst][1])
    result = dict(status='answered', unit=dst)
    for key in ('value','error'):
        x = q.get(key)
        if type(x) not in (float,int) or not math.isfinite(x) or (key=='error' and x<0):
            raise ValueError('invalid '+key)
        if not math.isfinite(x*k) or (x and not x*k):
            raise ValueError('conversion outside numeric range')
        result[key] = x*k
    return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request',type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    args = parser.parse_args()
    try:
        result = convert(json.loads(args.request.read_text(encoding='utf8')))
    except (ValueError,TypeError,OverflowError,OSError) as exc:
        result = dict(status='insufficient_evidence',reason=str(exc))
    args.output_dir.mkdir(parents=True,exist_ok=True)
    (args.output_dir/'units.json').write_text(json.dumps(result,allow_nan=False))
    raise SystemExit(0 if result['status']=='answered' else 2)
