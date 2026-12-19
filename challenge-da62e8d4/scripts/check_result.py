#!/usr/bin/env python3
"""Validate result.json against the task contract and write artifact_registry.json.

The contract may describe one fixed case (scalar case_id or one case object) or
an ordered batch (case_ids list or cases array). Expected fields and case ids
are always derived from the contract that is actually supplied.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

DEFAULT_FIELDS = [
    'case_id',
    'status',
    'input_inventory',
    'source_snapshots',
    'results',
    'evidence_resolution',
    'uncertainties',
    'conflicts',
    'scores',
    'aggregate',
    'failure_ledger',
    'change_record',
]
ROW_FIELDS = [
    'case_id',
    'claim_id',
    'paper_reported',
    'computed',
    'status',
    'source',
    'exit_code',
    'artifact',
    'error',
    'tolerance',
    'method',
    'explanation',
]
AGGREGATE_FIELDS = [
    'case_count',
    'case_ids',
    'completed_cases',
    'partial_cases',
    'failed_cases',
    'not_evaluable_cases',
]
PLACEHOLDER = re.compile(
    r'^(runtime[-_ ]?assigned|case[-_ ]?id|unknown|placeholder|tbd|n/?a|none|null|example|sample|synthetic|dummy)$',
    re.I,
)
LOCATOR = re.compile(r'([A-Za-z0-9_./-]+\.(?:txt|py|md|json|yaml|yml|csv))(?::|\s+line\s+)(\d+)', re.I)


def _json_pairs(path):
    duplicates = []

    def hook(pairs):
        seen = {}
        for key, value in pairs:
            if key in seen:
                duplicates.append(key)
            seen[key] = value
        return seen

    data = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=hook)
    return data, duplicates


def _collect_duplicates(value, prefix='', out=None):
    if out is None:
        out = []
    if isinstance(value, dict):
        for key, child in value.items():
            _collect_duplicates(child, f'{prefix}.{key}' if prefix else key, out)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _collect_duplicates(child, f'{prefix}[{index}]', out)
    return out


def _is_placeholder(value):
    return not isinstance(value, str) or not value.strip() or bool(PLACEHOLDER.match(value.strip()))


def _contract_info(contract, errors, warnings):
    if not isinstance(contract, dict):
        return None, None
    fields = contract.get('output_contract')
    expected_fields = None
    if isinstance(fields, list) and fields and all(isinstance(x, str) for x in fields):
        expected_fields = list(fields)
    expected_cases = None
    raw_ids = contract.get('case_ids')
    cases = contract.get('cases')
    if isinstance(raw_ids, list) and raw_ids:
        candidates = raw_ids
        if not all(isinstance(x, str) and x.strip() for x in candidates):
            errors.append('contract.case_ids must contain non-empty strings')
        elif any(_is_placeholder(x) for x in candidates):
            errors.append('contract.case_ids contains placeholder case id')
        else:
            expected_cases = list(candidates)
            if len(set(expected_cases)) != len(expected_cases):
                warnings.append('duplicate_case_ids_in_contract: ' + json.dumps(expected_cases, ensure_ascii=False))
    elif isinstance(cases, list) and cases:
        extracted = []
        for case in cases:
            if isinstance(case, dict) and isinstance(case.get('case_id'), str) and case['case_id'].strip():
                extracted.append(case['case_id'])
        if extracted:
            if any(_is_placeholder(x) for x in extracted):
                errors.append('contract.cases contains placeholder case id')
            else:
                expected_cases = extracted
                if len(set(expected_cases)) != len(expected_cases):
                    warnings.append('duplicate_case_ids_in_contract: ' + json.dumps(expected_cases, ensure_ascii=False))
    elif isinstance(contract.get('case_id'), str) and contract['case_id'].strip():
        if _is_placeholder(contract['case_id']):
            errors.append('contract.case_id is a placeholder')
        else:
            expected_cases = [contract['case_id']]
    elif isinstance(contract.get('case'), dict):
        value = contract['case'].get('case_id')
        if isinstance(value, str) and value.strip():
            if _is_placeholder(value):
                errors.append('contract.case.case_id is a placeholder')
            else:
                expected_cases = [value]
    if expected_fields is None:
        expected_fields = list(DEFAULT_FIELDS)
    return expected_fields, expected_cases


def _normalize_result_case_ids(value, expected_cases, errors):
    if isinstance(value, str):
        if _is_placeholder(value):
            errors.append('result.case_id is a placeholder or empty')
            return [], 'scalar'
        if expected_cases is not None and len(expected_cases) > 1:
            errors.append(
                f'result.case_id is scalar but contract expects {len(expected_cases)} cases: '
                f'{expected_cases}'
            )
        return [value], 'scalar'
    if isinstance(value, list):
        if not value:
            errors.append('result.case_id list is empty')
            return [], 'list'
        normalized = []
        for item in value:
            if _is_placeholder(item):
                errors.append(f'result.case_id contains placeholder or empty item: {item!r}')
            else:
                normalized.append(item)
        return normalized, 'list'
    errors.append('result.case_id must be a non-empty string or ordered list of strings')
    return [], 'invalid'


def check(result_path, output_dir, input_dir, contract_path, write_registry=True):
    errors = []
    warnings = []
    result_path = Path(result_path)
    out_root = Path(output_dir).resolve()
    in_root = Path(input_dir).resolve()
    try:
        result, top_duplicates = _json_pairs(result_path)
    except Exception as exc:
        return {'ok': False, 'errors': [f'result.json is not valid JSON: {exc}'], 'warnings': []}
    if not isinstance(result, dict):
        return {'ok': False, 'errors': ['result.json top level must be an object'], 'warnings': []}
    if top_duplicates:
        errors.append('duplicate JSON keys in result object: ' + ', '.join(sorted(set(top_duplicates))))
    contract = {}
    contract_file = Path(contract_path) if contract_path else None
    if contract_file and contract_file.is_file():
        try:
            contract, contract_duplicates = _json_pairs(contract_file)
            if contract_duplicates:
                errors.append('duplicate JSON keys in contract object: ' + ', '.join(sorted(set(contract_duplicates))))
        except Exception as exc:
            errors.append(f'contract is not valid JSON: {exc}')
            contract = {}
    else:
        contract = {}
    expected_fields, expected_cases = _contract_info(contract, errors, warnings)
    expected_fields = expected_fields or DEFAULT_FIELDS
    if set(result.keys()) != set(expected_fields):
        missing = sorted(set(expected_fields) - set(result.keys()))
        extra = sorted(set(result.keys()) - set(expected_fields))
        errors.append(f'top-level fields mismatch: missing={missing} extra={extra}')
    result_case_ids, shape = _normalize_result_case_ids(result.get('case_id'), expected_cases, errors)
    if expected_cases is not None and result_case_ids:
        if result_case_ids != expected_cases:
            missing = [x for x in expected_cases if result_case_ids.count(x) < expected_cases.count(x)]
            extra = [x for x in result_case_ids if expected_cases.count(x) < result_case_ids.count(x)]
            if missing or extra:
                errors.append(
                    f'case_id coverage mismatch: missing={missing} extra={extra} '
                    f'expected={expected_cases} observed={result_case_ids}'
                )
            else:
                errors.append(f'case_id order mismatch: expected={expected_cases} observed={result_case_ids}')
    effective_cases = expected_cases if expected_cases is not None else result_case_ids
    batch_mode = len(result_case_ids) > 1 or (expected_cases is not None and len(expected_cases) > 1)
    rows = result.get('results')
    if not isinstance(rows, list) or not rows:
        errors.append('results must be a non-empty list')
        rows = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f'results[{index}] must be an object')
            continue
        missing = [field for field in ROW_FIELDS if field not in row]
        if missing:
            errors.append(f'results[{index}] missing fields: {missing}')
        row_case = row.get('case_id')
        if effective_cases and isinstance(row_case, str) and row_case not in effective_cases:
            errors.append(f'results[{index}].case_id not in contract case ids: {row_case!r}')
        if row.get('source') is not None:
            match = LOCATOR.search(str(row.get('source')))
            if match:
                rel, line_text = match.group(1), match.group(2)
                source_path = in_root / rel
                if not source_path.is_file():
                    errors.append(f'results[{index}].source file not found: {rel}')
                else:
                    line_no = int(line_text)
                    line_count = len(source_path.read_text(encoding='utf-8', errors='replace').splitlines())
                    if line_no < 1 or line_no > line_count:
                        errors.append(f'results[{index}].source line out of range: {rel}:{line_no} (lines={line_count})')
        artifact = row.get('artifact')
        if artifact:
            target = (out_root / str(artifact).lstrip('/')).resolve()
            if out_root not in target.parents or not target.is_file():
                errors.append(f'results[{index}].artifact missing or outside output dir: {artifact}')
        exit_code = row.get('exit_code')
        status = row.get('status')
        if isinstance(exit_code, int) and exit_code != 0 and status in ('reproduced', 'success'):
            explanation = str(row.get('explanation') or '')
            if not re.search(r'exit|return|code|退出|返回码|非零', explanation, re.I):
                warnings.append(
                    f'results[{index}] exit_code={exit_code} but status={status}; explain the non-zero exit context'
                )
        if status in ('reproduced', 'success') and not artifact:
            warnings.append(f'results[{index}] status={status} but artifact is empty')
        if status in ('reproduced', 'success') and artifact:
            target = (out_root / str(artifact).lstrip('/')).resolve()
            if target.is_file() and target.stat().st_size == 0:
                text = result_path.read_text(encoding='utf-8', errors='replace')
                if not re.search(r'empty[_ -]?artifact|空产物|zero-byte', text, re.I):
                    errors.append(f'results[{index}] points to zero-byte artifact without empty_artifact marking')
    aggregate = result.get('aggregate')
    if not isinstance(aggregate, dict):
        errors.append('aggregate must be an object')
        aggregate = {}
    if batch_mode:
        missing = [field for field in AGGREGATE_FIELDS if field not in aggregate]
        if missing:
            errors.append(f'aggregate missing fields: {missing}')
        if effective_cases:
            if aggregate.get('case_ids') != effective_cases:
                errors.append(
                    f'aggregate.case_ids mismatch: expected={effective_cases} observed={aggregate.get("case_ids")}'
                )
            if aggregate.get('case_count') != len(effective_cases):
                errors.append(
                    f'aggregate.case_count mismatch: expected={len(effective_cases)} observed={aggregate.get("case_count")}'
                )
    else:
        if effective_cases and 'case_ids' in aggregate and aggregate.get('case_ids') != effective_cases:
            errors.append(
                f'aggregate.case_ids mismatch: expected={effective_cases} observed={aggregate.get("case_ids")}'
            )
        if effective_cases and 'case_count' in aggregate and aggregate.get('case_count') != len(effective_cases):
            errors.append(
                f'aggregate.case_count mismatch: expected={len(effective_cases)} observed={aggregate.get("case_count")}'
            )
    if 'case_id' in result and shape == 'list' and expected_cases is None and not result_case_ids:
        errors.append('result.case_id could not be derived and is empty')
    list_fields = ['input_inventory', 'source_snapshots', 'evidence_resolution', 'uncertainties', 'conflicts',
                   'failure_ledger', 'change_record']
    for field in list_fields:
        if field in result and not isinstance(result[field], list):
            errors.append(f'{field} must be a list')
    for field in ('input_inventory', 'evidence_resolution'):
        if isinstance(result.get(field), list) and not result[field]:
            errors.append(f'{field} must not be empty')
    if 'scores' in result and not isinstance(result['scores'], (dict, list)):
        errors.append('scores must be an object or list')
    registry = None
    if write_registry:
        entries = []
        if out_root.is_dir():
            registry_path = (out_root / 'artifact_registry.json').resolve()
            for path in sorted(out_root.rglob('*')):
                if not path.is_file() or path.resolve() == registry_path:
                    continue
                data = path.read_bytes()
                entries.append({
                    'path': path.relative_to(out_root).as_posix(),
                    'size_bytes': len(data),
                    'sha256': hashlib.sha256(data).hexdigest(),
                })
            registry_path.write_text(
                json.dumps({'artifacts': entries, 'algorithm': 'sha256'}, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )
            registry = {'path': str(registry_path), 'entries': len(entries)}
    return {
        'ok': not errors,
        'errors': errors,
        'warnings': warnings,
        'registry': registry,
        'contract_shape': {
            'expected_fields': expected_fields,
            'expected_case_ids': expected_cases,
            'result_case_id_shape': shape,
            'batch_mode': batch_mode,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--input', default='/input')
    parser.add_argument('--contract', default=None)
    parser.add_argument('--no-registry', action='store_true')
    args = parser.parse_args()
    report = check(args.result, args.output, args.input, args.contract, write_registry=not args.no_registry)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report['ok'] else 1)


if __name__ == '__main__':
    main()
