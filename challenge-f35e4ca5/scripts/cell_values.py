"""Preserve literal cell evidence and separate bounds from observations."""
import json
import math
import re
import sys
from pathlib import Path
from headers import extract


MINUS = '\u2212'
SUBSCRIPTS = (set('₀₁₂₃₄₅₆₇₈₉₊₋')
              | {chr(code) for code in range(0x2090, 0x209D)}
              | {chr(code) for code in range(0x1D62, 0x1D6C)}
              | {'ⱼ'})
SUPERSCRIPT_DIGITS = dict(zip('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789'))
SUPERSCRIPT_SIGNS = {'⁺': '+', '⁻': '-'}
SUP_EXP = '[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+'
MANT = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)'
PLAIN = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
SUP_BARE = re.compile(r'10(?P<exp>' + SUP_EXP + r')')
SUP_MANT = re.compile(r'(?P<mant>' + MANT + r')\s*[×xX·*]\s*10'
                      r'(?P<exp>' + SUP_EXP + r')')
CARET_BARE = re.compile(r'10\^(?P<exp>[+-]?[0-9]+)')
CARET_MANT = re.compile(r'(?P<mant>' + MANT + r')\s*[×xX·*]\s*10\^'
                        r'(?P<exp>[+-]?[0-9]+)')


def superscript_exponent(sequence):
    sign = ''
    if sequence and sequence[0] in SUPERSCRIPT_SIGNS:
        sign = SUPERSCRIPT_SIGNS[sequence[0]]
        sequence = sequence[1:]
    if not sequence:
        return None
    digits = []
    for char in sequence:
        if char not in SUPERSCRIPT_DIGITS:
            return None
        digits.append(SUPERSCRIPT_DIGITS[char])
    return sign + ''.join(digits)


def scientific_value(mantissa, exponent):
    if exponent is None:
        return None
    digits = exponent.lstrip('+-')
    if not digits.isdigit() or len(digits) > 6:
        return None
    try:
        value = float(f"{mantissa}e{int(exponent)}")
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    if value == 0 and re.search('[1-9]', mantissa):
        return None
    return value


def grouped_float(sign, text, digits):
    try:
        value = float(sign + text)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    if value == 0 and re.search('[1-9]', digits):
        return None
    return value


def valid_grouping(text, separator):
    return re.fullmatch(
        r'[1-9][0-9]{0,2}(?:' + re.escape(separator) + r'[0-9]{3})+',
        text) is not None


def parse_grouped(sign, unsigned):
    if not unsigned or not re.fullmatch(r'[0-9., ]+', unsigned):
        return None
    if unsigned != unsigned.strip() or '  ' in unsigned:
        return None
    has_dot, has_comma, has_space = '.' in unsigned, ',' in unsigned, ' ' in unsigned
    if has_dot and has_comma and not has_space:
        decimal = '.' if unsigned.rfind('.') > unsigned.rfind(',') else ','
        grouping = ',' if decimal == '.' else '.'
        if unsigned.count(decimal) != 1:
            return None
        integer_part, decimal_part = unsigned.split(decimal)
        if not decimal_part.isdigit() or grouping not in integer_part:
            return None
        if not valid_grouping(integer_part, grouping):
            return None
        integer = integer_part.replace(grouping, '')
        return grouped_float(sign, integer + '.' + decimal_part,
                             integer + decimal_part)
    if has_space:
        match = re.fullmatch(
            r'([1-9][0-9]{0,2}(?: [0-9]{3})+)(?:([.,])([0-9]+))?', unsigned)
        if not match:
            return None
        integer = match.group(1).replace(' ', '')
        if match.group(2):
            return grouped_float(sign, integer + '.' + match.group(3),
                                 integer + match.group(3))
        return grouped_float(sign, integer, integer)
    if has_comma:
        if unsigned.count(',') >= 2:
            if not valid_grouping(unsigned, ','):
                return None
            integer = unsigned.replace(',', '')
            return grouped_float(sign, integer, integer)
        before, after = unsigned.split(',')
        if not before.isdigit() or not after.isdigit():
            return None
        if len(after) == 3 and before[0] != '0':
            return None
        return grouped_float(sign, before + '.' + after, before + after)
    if has_dot:
        if not valid_grouping(unsigned, '.'):
            return None
        integer = unsigned.replace('.', '')
        return grouped_float(sign, integer, integer)
    return None


def parse_number(body):
    if PLAIN.fullmatch(body):
        try:
            number = float(body)
        except (ValueError, OverflowError):
            return None
        if math.isfinite(number) and (number or not re.search(
                '[1-9]', body.lower().split('e')[0])):
            return number
        return None
    match = SUP_BARE.fullmatch(body)
    if match:
        return scientific_value('1', superscript_exponent(match.group('exp')))
    match = SUP_MANT.fullmatch(body)
    if match:
        return scientific_value(match.group('mant'),
                                superscript_exponent(match.group('exp')))
    match = CARET_BARE.fullmatch(body)
    if match:
        return scientific_value('1', match.group('exp'))
    match = CARET_MANT.fullmatch(body)
    if match:
        return scientific_value(match.group('mant'), match.group('exp'))
    if body.startswith(('+', '-')):
        sign, unsigned = body[0], body[1:]
    else:
        sign, unsigned = '', body
    if MINUS in unsigned:
        return None
    return parse_grouped(sign, unsigned)


def parse_signed_part(text):
    text = text.strip()
    if not text:
        return None
    if text.startswith(MINUS):
        text = '-' + text[1:]
    return parse_number(text)


def symmetric_measurement(token):
    if token.count('±') == 1 and '+/-' not in token:
        left, right = token.split('±')
    elif token.count('+/-') == 1 and '±' not in token:
        left, right = token.split('+/-')
    else:
        return None
    left, right = left.strip(), right.strip()
    if not left or not right or right[0] in ('-', MINUS):
        return None
    value = parse_signed_part(left)
    uncertainty = parse_signed_part(right)
    if value is None or uncertainty is None or uncertainty < 0:
        return None
    return value, uncertainty


def classify(text, definitions):
    token = text.strip()
    if not token:
        return dict(kind='missing')
    if any(char in SUBSCRIPTS for char in token):
        return dict(kind='unknown')
    if token in definitions:
        meaning = definitions[token]
        if meaning in ('missing', 'not_detected'):
            return dict(kind=meaning)
        return dict(kind='unknown')
    if re.fullmatch(r'<\s*LOD', token, re.I):
        return dict(kind='upper_bound', limit_label='LOD')
    bound, body = None, token
    match = re.match(r'^(<|>)\s*', body)
    if match:
        bound, body = match.group(1), body[match.end():]
    if body.startswith(MINUS):
        body = '-' + body[1:]
    symmetric = symmetric_measurement(body)
    if symmetric is not None:
        if bound is not None:
            return dict(kind='unknown')
        value, uncertainty = symmetric
        return dict(kind='measured', value=value, uncertainty=uncertainty)
    value = parse_number(body)
    if value is None:
        return dict(kind='unknown')
    if bound is None:
        return dict(kind='measured', value=value)
    if bound == '<':
        return dict(kind='upper_bound', limit=value)
    return dict(kind='lower_bound', limit=value)


if __name__=='__main__':
    try:
        q = json.loads(Path(sys.argv[1]).read_text())
        result = extract(q['html'])
        for cell in result['cells']:
            raw = cell.pop('value')
            cell.update(raw_text=raw,**classify(raw,q.get('definitions',{})))
            if cell['kind']=='unknown':
                result['status']='partial'
    except (KeyError,TypeError,ValueError,OSError) as exc:
        result = dict(status='insufficient_evidence',cells=[],reason=str(exc))
    print(json.dumps(result,ensure_ascii=False))
    sys.exit(0 if result['status']=='answered' else 2)
