"""Convert absolute values and absolute error magnitudes together.

Deterministic SI-prefix and compound-unit grammar over base dimensions
A, s, m, g, mol, K, plus V (W/A), L (1e-3 m^3), M (1e3 mol/m^3) and N/J/W/Pa/Hz.
All scale factors are exact integer powers of ten; conversion only multiplies
value and non-negative absolute error by 10**(source_exp - target_exp).
Affine temperature scales (degree C/F) are refused, not converted by ratio.
"""
import argparse
import json
import math
from pathlib import Path

PREFIX = {'':0, 'k':3, 'M':6, 'm':-3, 'µ':-6, 'μ':-6, 'n':-9, 'p':-12}
UNITS = {p+b:(b,e) for p,e in PREFIX.items() for b in ('V','m')}
PREFIXES = {
    'Y':24, 'Z':21, 'E':18, 'P':15, 'T':12, 'G':9, 'M':6, 'k':3, 'h':2,
    'da':1, '':0, 'd':-1, 'c':-2, 'm':-3, 'µ':-6, 'μ':-6, 'n':-9, 'p':-12,
    'f':-15, 'a':-18, 'z':-21, 'y':-24,
}
DIMENSIONS = ('A', 's', 'm', 'g', 'mol', 'K')
ZERO_DIMS = (0,) * len(DIMENSIONS)
# symbol -> (dimension exponents, power-of-ten scale relative to coherent base)
BASE_UNITS = {
    'V': ((-1, -3, 2, 1, 0, 0), 3),
    'A': ((1, 0, 0, 0, 0, 0), 0),
    's': ((0, 1, 0, 0, 0, 0), 0),
    'm': ((0, 0, 1, 0, 0, 0), 0),
    'g': ((0, 0, 0, 1, 0, 0), 0),
    'mol': ((0, 0, 0, 0, 1, 0), 0),
    'K': ((0, 0, 0, 0, 0, 1), 0),
    'L': ((0, 0, 3, 0, 0, 0), -3),
    'M': ((0, 0, -3, 0, 1, 0), 3),
    'N': ((0, -2, 1, 1, 0, 0), 3),
    'J': ((0, -2, 2, 1, 0, 0), 3),
    'W': ((0, -3, 2, 1, 0, 0), 3),
    'Pa': ((0, -2, -1, 1, 0, 0), 3),
    'Hz': ((0, -1, 0, 0, 0, 0), 0),
}
SUP_DIGITS = {'⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4',
              '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9'}
SUPERSCRIPTS = set(SUP_DIGITS) | {'⁻', '⁺'}
AFFINE_NAMES = {'°c', '°f', 'degc', 'degf', 'celsius', 'fahrenheit', 'c', 'f'}
MAX_EXPONENT = 8


def _skip_ws(text, i):
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def _atom(atom):
    if atom in BASE_UNITS:
        return BASE_UNITS[atom]
    for plen in (2, 1):
        if len(atom) <= plen:
            continue
        pref, rest = atom[:plen], atom[plen:]
        if pref in PREFIXES and rest in BASE_UNITS:
            dims, exp = BASE_UNITS[rest]
            return dims, exp + PREFIXES[pref]
    raise ValueError('unknown unit')


def _parse_unit(text):
    if not isinstance(text, str):
        raise ValueError('unknown unit')
    s = text.strip()
    if not s:
        raise ValueError('unknown unit')
    low = s.lower()
    if '°' in s or low in AFFINE_NAMES or 'celsius' in low or 'fahrenheit' in low:
        raise ValueError('affine temperature scale is not supported')
    n = len(s)
    i = _skip_ws(s, 0)
    if i >= n:
        raise ValueError('unknown unit')
    dims = ZERO_DIMS
    exp10 = 0
    sign = 1
    while True:
        j = i
        while j < n and (s[j].isalpha() or s[j] in 'µμ'):
            j += 1
        if j == i:
            raise ValueError('unknown unit')
        atom = s[i:j]
        i = j
        power = 1
        if i < n and s[i] == '^':
            i += 1
            esign = 1
            if i < n and s[i] in '+-':
                if s[i] == '-':
                    esign = -1
                i += 1
            start = i
            while i < n and s[i].isdigit():
                i += 1
            if i == start:
                raise ValueError('invalid unit exponent')
            if i < n and (s[i] in '.^+-' or s[i].isdigit() or s[i] in SUPERSCRIPTS):
                raise ValueError('invalid unit exponent')
            power = esign * int(s[start:i])
        elif i < n and s[i] in SUPERSCRIPTS:
            start = i
            while i < n and s[i] in SUPERSCRIPTS:
                i += 1
            seq = s[start:i]
            esign = 1
            k = 0
            if seq[0] in '⁻⁺':
                esign = -1 if seq[0] == '⁻' else 1
                k = 1
            body = seq[k:]
            if not body or any(ch not in SUP_DIGITS for ch in body):
                raise ValueError('invalid unit exponent')
            power = esign * int(''.join(SUP_DIGITS[ch] for ch in body))
        elif i < n and (s[i].isdigit() or s[i] in '.^'):
            raise ValueError('invalid unit exponent')
        if power == 0 or abs(power) > MAX_EXPONENT:
            raise ValueError('invalid unit exponent')
        adims, aexp = _atom(atom)
        fdims = tuple(v * power for v in adims)
        fexp = aexp * power
        if sign < 0:
            dims = tuple(a - b for a, b in zip(dims, fdims))
            exp10 -= fexp
        else:
            dims = tuple(a + b for a, b in zip(dims, fdims))
            exp10 += fexp
        i = _skip_ws(s, i)
        if i >= n:
            break
        ch = s[i]
        if ch in '*·':
            sign = 1
            i += 1
        elif ch == '/':
            sign = -1
            i += 1
        elif ch.isdigit():
            raise ValueError('invalid unit exponent')
        else:
            raise ValueError('unknown unit')
        i = _skip_ws(s, i)
        if i >= n:
            raise ValueError('unknown unit')
    return dims, exp10


def conversion_exponent(src, dst):
    sdims, sexp = _parse_unit(src)
    ddims, dexp = _parse_unit(dst)
    if sdims != ddims:
        raise ValueError('incompatible dimensions')
    return sexp - dexp


def convert(q):
    if not isinstance(q, dict):
        raise ValueError('expected object')
    src, dst = q.get('source'), q.get('target')
    k = 10.0 ** conversion_exponent(src, dst)
    result = dict(status='answered', unit=dst)
    for key in ('value', 'error'):
        x = q.get(key)
        if type(x) not in (float, int) or not math.isfinite(x) or (key == 'error' and x < 0):
            raise ValueError('invalid ' + key)
        if not math.isfinite(x * k) or (x and not x * k):
            raise ValueError('conversion outside numeric range')
        result[key] = x * k
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request', type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    try:
        result = convert(json.loads(args.request.read_text(encoding='utf8')))
    except (ValueError, TypeError, OverflowError, OSError) as exc:
        result = dict(status='insufficient_evidence', reason=str(exc))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'units.json').write_text(json.dumps(result, allow_nan=False))
    raise SystemExit(0 if result['status'] == 'answered' else 2)
