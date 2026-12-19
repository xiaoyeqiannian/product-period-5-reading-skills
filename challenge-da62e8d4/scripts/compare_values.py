#!/usr/bin/env python3
"""Unit normalization and tolerance comparison record for one claim.

Role binding: `paper` is the reference reported by the paper and `computed` is
the observed candidate value. Relative and percent errors use the absolute
reference (paper) as denominator unless the task explicitly names another
formula. Comparison is done on unrounded decimal values; rounding is display
only.
"""
import argparse
import hashlib
import json
from decimal import Decimal, InvalidOperation


def _decimal(value, name):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError, ValueError) as exc:
        raise ValueError(f'{name} is not a numeric value: {value!r}') from exc
    if not number.is_finite():
        raise ValueError(f'{name} must be finite: {value!r}')
    return number


def _text(number):
    if number is None:
        return None
    if number == 0:
        return '0'
    normalized = number.normalize()
    rendered = format(normalized, 'f')
    return rendered


def compare(paper, computed, unit, tolerance, mode, denominator, rounding, paper_unit, computed_unit, factor, normalization_id):
    paper_raw = _decimal(paper, 'paper')
    computed_raw = _decimal(computed, 'computed')
    factor_raw = _decimal(factor, 'factor')
    tolerance_raw = _decimal(tolerance, 'tolerance')
    if tolerance_raw < 0:
        raise ValueError('tolerance must be non-negative')
    paper_unit = paper_unit or unit
    computed_unit = computed_unit or unit
    normalized_computed = computed_raw * factor_raw
    unit_status = 'identical' if paper_unit == computed_unit else 'converted_by_factor'
    if paper_unit and computed_unit and paper_unit != computed_unit and factor_raw == 1:
        unit_status = 'assumed_identity'
    diff = abs(normalized_computed - paper_raw)
    denom_value = paper_raw if denominator == 'paper' else normalized_computed
    reference_role = (
        'paper_is_reference_computed_is_candidate'
        if denominator == 'paper'
        else 'computed_is_denominator_verify_task_formula'
    )
    zero_reference = None
    if mode == 'absolute':
        error = diff
        formula = '|computed - paper|'
    elif mode == 'relative':
        if denom_value == 0:
            if diff == 0:
                error = Decimal(0)
                zero_reference = 'both_equal_zero'
                formula = '|computed - paper| / |paper| (0/0 equal values -> 0)'
            else:
                error = None
                zero_reference = 'undefined_nonzero_difference'
                formula = f'|computed - paper| / |{denominator}| (undefined: zero reference)'
        else:
            error = diff / abs(denom_value)
            formula = f'|computed - paper| / |{denominator}|'
    elif mode == 'percent':
        if denom_value == 0:
            if diff == 0:
                error = Decimal(0)
                zero_reference = 'both_equal_zero'
                formula = f'100 * |computed - paper| / |{denominator}| (equal zero values -> 0)'
            else:
                error = None
                zero_reference = 'undefined_nonzero_difference'
                formula = f'100 * |computed - paper| / |{denominator}| (undefined: zero reference)'
        else:
            error = Decimal(100) * diff / abs(denom_value)
            formula = f'100 * |computed - paper| / |{denominator}|'
    else:
        raise ValueError(f'unsupported mode: {mode}')
    rounded_error = None
    if error is not None and rounding is not None:
        quant = Decimal(1).scaleb(-int(rounding))
        rounded_error = error.quantize(quant)
    within_tolerance = False if error is None else error <= tolerance_raw
    spec = json.dumps(
        [_text(paper_raw), _text(normalized_computed), unit, _text(tolerance_raw), mode, denominator, rounding],
        sort_keys=True,
    )
    record = {
        'normalization_id': normalization_id or 'norm-' + hashlib.sha256(spec.encode()).hexdigest()[:12],
        'raw_paper_value': float(paper_raw),
        'raw_computed_value': float(computed_raw),
        'raw_paper_text': _text(paper_raw),
        'raw_computed_text': _text(computed_raw),
        'normalized_paper_value': float(paper_raw),
        'normalized_computed_value': float(normalized_computed),
        'normalized_paper_text': _text(paper_raw),
        'normalized_computed_text': _text(normalized_computed),
        'formula': formula,
        'tolerance': float(tolerance_raw),
        'mode': mode,
        'denominator': denominator,
        'reference_role': reference_role,
        'error': None if error is None else float(error),
        'error_text': _text(error),
        'rounded_error': None if rounded_error is None else float(rounded_error),
        'rounding': rounding,
        'within_tolerance': within_tolerance,
        'unit': unit,
        'unit_status': unit_status,
        'zero_reference': zero_reference,
    }
    if denominator != 'paper':
        record['reference_role_warning'] = (
            'relative/percent error denominator is computed rather than the paper reference value; '
            'verify that the task formula defines this direction explicitly'
        )
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paper', required=True, help='paper reported value (reference)')
    parser.add_argument('--computed', required=True, help='computed value (candidate)')
    parser.add_argument('--unit', required=True, help='unit shared by both values')
    parser.add_argument('--tolerance', required=True, help='tolerance in the chosen mode')
    parser.add_argument('--mode', choices=['absolute', 'relative', 'percent'], default='relative')
    parser.add_argument('--denominator', choices=['paper', 'computed'], default='paper')
    parser.add_argument('--rounding', type=int, default=None, help='display rounding only; tolerance uses unrounded error')
    parser.add_argument('--paper-unit')
    parser.add_argument('--computed-unit')
    parser.add_argument('--factor', default='1.0', help='multiply computed value to paper unit')
    parser.add_argument('--normalization-id')
    args = parser.parse_args()
    record = compare(args.paper, args.computed, args.unit, args.tolerance, args.mode, args.denominator,
                     args.rounding, args.paper_unit, args.computed_unit, args.factor, args.normalization_id)
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
