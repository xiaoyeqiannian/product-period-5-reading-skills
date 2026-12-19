#!/usr/bin/env python3
"""Unit normalization and tolerance comparison record for one claim."""
import argparse
import hashlib
import json


def compare(paper, computed, unit, tolerance, mode, denominator, rounding, paper_unit, computed_unit, factor, normalization_id):
    paper_raw = float(paper)
    computed_raw = float(computed)
    factor = float(factor)
    paper_unit = paper_unit or unit
    computed_unit = computed_unit or unit
    normalized_computed = computed_raw * factor
    unit_status = 'identical' if paper_unit == computed_unit else 'converted_by_factor'
    if paper_unit and computed_unit and paper_unit != computed_unit and factor == 1.0:
        unit_status = 'assumed_identity'
    diff = abs(normalized_computed - paper_raw)
    denom_value = paper_raw if denominator == 'paper' else normalized_computed
    if mode == 'absolute':
        error = diff
        formula = '|computed - paper|'
    elif mode == 'relative':
        if denom_value == 0:
            error = None
            formula = f'|computed - paper| / |{denominator}| (undefined: zero reference)'
        else:
            error = diff / abs(denom_value)
            formula = f'|computed - paper| / |{denominator}|'
    elif mode == 'percent':
        if denom_value == 0:
            error = None
            formula = f'100 * |computed - paper| / |{denominator}| (undefined: zero reference)'
        else:
            error = 100.0 * diff / abs(denom_value)
            formula = f'100 * |computed - paper| / |{denominator}|'
    else:
        raise ValueError(f'unsupported mode: {mode}')
    displayed_error = None if error is None else (round(error, rounding) if rounding is not None else error)
    spec = json.dumps([paper_raw, normalized_computed, unit, tolerance, mode, denominator, rounding], sort_keys=True)
    return {
        'normalization_id': normalization_id or 'norm-' + hashlib.sha256(spec.encode()).hexdigest()[:12],
        'raw_paper_value': paper_raw,
        'raw_computed_value': computed_raw,
        'normalized_paper_value': paper_raw,
        'normalized_computed_value': normalized_computed,
        'formula': formula,
        'tolerance': float(tolerance),
        'error': displayed_error,
        'within_tolerance': False if displayed_error is None else displayed_error <= float(tolerance),
        'unit': unit,
        'unit_status': unit_status,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paper', required=True, type=float, help='paper reported value (reference)')
    parser.add_argument('--computed', required=True, type=float, help='computed value')
    parser.add_argument('--unit', required=True, help='unit shared by both values')
    parser.add_argument('--tolerance', required=True, type=float, help='tolerance in the chosen mode')
    parser.add_argument('--mode', choices=['absolute', 'relative', 'percent'], default='relative')
    parser.add_argument('--denominator', choices=['paper', 'computed'], default='paper')
    parser.add_argument('--rounding', type=int, default=None)
    parser.add_argument('--paper-unit')
    parser.add_argument('--computed-unit')
    parser.add_argument('--factor', type=float, default=1.0, help='multiply computed value to paper unit')
    parser.add_argument('--normalization-id')
    args = parser.parse_args()
    record = compare(args.paper, args.computed, args.unit, args.tolerance, args.mode, args.denominator,
                     args.rounding, args.paper_unit, args.computed_unit, args.factor, args.normalization_id)
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
