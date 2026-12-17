"""Compare two point estimates conditional on verified matching contexts.

Input JSON (stdin):
  {"matched": bool|null, "raw": [A, B], "metric": str,
   "averaging": [methodA, methodB],       # required for F1 aliases
   "higher_is_better": [boolA, boolB],    # required for non-F1 metrics
   "exact_inverse": bool|null, "range": [min, max]}

The comparison is descriptive only: it never infers significance, causality or
permission to pool. Reverse coding and equality use decimal arithmetic so
reported precision is preserved and document order does not change the result.
"""
import json
import sys
from decimal import Decimal, InvalidOperation

F1_NAMES = {
    'f1', 'f-1', 'f1score', 'f1-score', 'f1measure', 'f1-measure',
    'f1value', 'f1-value',
}
AVERAGING = {
    'micro': 'micro', 'micro-average': 'micro', 'micro-averaged': 'micro',
    'micro-avg': 'micro', 'microaverage': 'micro',
    'macro': 'macro', 'macro-average': 'macro', 'macro-averaged': 'macro',
    'macro-avg': 'macro', 'macroaverage': 'macro',
    'weighted': 'weighted', 'weighted-average': 'weighted',
    'weighted-averaged': 'weighted', 'weighted-avg': 'weighted',
    'binary': 'binary', 'samples': 'samples', 'sample': 'samples',
}
TOL = Decimal('1e-12')


def _norm_label(value):
    if not isinstance(value, str):
        return None
    s = value.strip().casefold().replace('_', '-').replace(' ', '-')
    s = s.replace('₁', '1').replace('–', '-').replace('−', '-')
    while '--' in s:
        s = s.replace('--', '-')
    return s


def is_f1(metric):
    return _norm_label(metric) in F1_NAMES


def norm_averaging(value):
    s = _norm_label(value)
    if s is None:
        return None
    return AVERAGING.get(s)


def as_decimal(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def out_number(d):
    if d == d.to_integral_value():
        return int(d)
    return float(d)


def close(a, b):
    if a == b:
        return True
    scale = max(Decimal(1), abs(a), abs(b))
    return abs(a - b) <= TOL * scale


def compare(x):
    def result(reason, winner='undetermined', aligned=None, formula=None):
        return dict(input=x, winner=winner, aligned=aligned, formula=formula, reason=reason)

    raw = x.get('raw')
    if not isinstance(raw, list) or len(raw) != 2:
        return result('missing or invalid point estimate')
    a0, b0 = (as_decimal(v) for v in raw)
    if a0 is None or b0 is None:
        return result('missing or invalid point estimate')

    if is_f1(x.get('metric')):
        methods = x.get('averaging')
        if not isinstance(methods, list) or len(methods) != 2:
            return result('unknown averaging')
        left, right = (norm_averaging(m) for m in methods)
        if left is None or right is None:
            return result('unknown averaging')
        if left != right:
            return result('different averaging', 'not_comparable')
        if not (Decimal(0) <= a0 <= Decimal(1) and Decimal(0) <= b0 <= Decimal(1)):
            return result('require proportions')
        if x.get('matched') is False:
            return result('context mismatch', 'not_comparable')
        if x.get('matched') is not True:
            return result('context not verified')
        a, b, higher, formula = a0, b0, True, 'identity'
    else:
        directions = x.get('higher_is_better')
        if not isinstance(directions, list) or len(directions) != 2:
            return result('unknown direction')
        higher, other = directions
        if type(higher) is not bool or type(other) is not bool:
            return result('unknown direction')
        a, b, formula = a0, b0, 'identity'
        if higher != other:
            if x.get('exact_inverse') is False:
                return result('different directions', 'not_comparable')
            if x.get('exact_inverse') is not True:
                return result('unverified inverse')
            scale = x.get('range')
            if not isinstance(scale, list) or len(scale) != 2:
                return result('missing or invalid range')
            lo, hi = (as_decimal(v) for v in scale)
            if lo is None or hi is None or not lo < hi:
                return result('invalid scale')
            if not (lo <= a <= hi and lo <= b <= hi):
                return result('values outside range')
            b = lo + hi - b
            formula = 'B = min + max - raw_B'
        else:
            scale = x.get('range')
            if scale is not None:
                if not isinstance(scale, list) or len(scale) != 2:
                    return result('invalid scale')
                lo, hi = (as_decimal(v) for v in scale)
                if lo is None or hi is None or not lo < hi:
                    return result('invalid scale')
                if not (lo <= a <= hi and lo <= b <= hi):
                    return result('values outside range')
        if x.get('matched') is False:
            return result('context mismatch', 'not_comparable')
        if x.get('matched') is not True:
            return result('context not verified')

    winner = 'tie' if close(a, b) else ('A' if (a > b) == higher else 'B')
    return result('descriptive point estimates only', winner,
                  [out_number(a), out_number(b)], formula)


if __name__ == '__main__':
    print(json.dumps(compare(json.load(sys.stdin)), ensure_ascii=False))
