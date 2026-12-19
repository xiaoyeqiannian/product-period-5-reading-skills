#!/usr/bin/env python3
"""Local contract check for result.json plus artifact SHA-256 registry."""
import argparse
import hashlib
import json
import re
from pathlib import Path

DEFAULT_FIELDS = [
    'case_id', 'status', 'input_inventory', 'source_snapshots', 'results',
    'evidence_resolution', 'uncertainties', 'conflicts', 'scores', 'aggregate',
    'failure_ledger', 'change_record',
]
ROW_FIELDS = [
    'case_id', 'claim_id', 'paper_reported', 'computed', 'status', 'source',
    'exit_code', 'artifact', 'error', 'tolerance', 'method', 'explanation',
]
AGGREGATE_FIELDS = [
    'case_count', 'case_ids', 'completed_cases', 'partial_cases',
    'failed_cases', 'not_evaluable_cases',
]
PLACEHOLDER = re.compile(r'^(runtime[-_ ]?assigned|case[-_ ]?id|unknown|placeholder|tbd|n/?a|none|null|example|sample|synthetic|dummy)$', re.I)
LOCATOR = re.compile(r'([A-Za-z0-9_./-]+\.(?:txt|py|md|json|yaml|yml|csv))(?::|\s+line\s+)(\d+)', re.I)


def check(result_path, output_dir, input_dir, contract_path, write_registry=True):
    errors, warnings = [], []
    try:
        result = json.loads(Path(result_path).read_text(encoding='utf-8'))
    except Exception as exc:
        return {'ok': False, 'errors': [f'result.json is not valid JSON: {exc}'], 'warnings': [], 'registry': None}
    if not isinstance(result, dict):
        return {'ok': False, 'errors': ['result.json must be a JSON object'], 'warnings': [], 'registry': None}

    expected_fields = list(DEFAULT_FIELDS)
    expected_cases = None
    if contract_path and Path(contract_path).is_file():
        try:
            contract = json.loads(Path(contract_path).read_text(encoding='utf-8'))
            if isinstance(contract.get('output_contract'), list):
                expected_fields = contract['output_contract']
            if isinstance(contract.get('case_ids'), list):
                expected_cases = contract['case_ids']
        except Exception as exc:
            errors.append(f'contract not readable: {exc}')
    actual_fields = list(result.keys())
    if set(actual_fields) != set(expected_fields):
        errors.append(f'top-level fields mismatch: missing={sorted(set(expected_fields) - set(actual_fields))} extra={sorted(set(actual_fields) - set(expected_fields))}')

    case_ids = result.get('case_id')
    if not isinstance(case_ids, list) or not case_ids or not all(isinstance(c, str) and not PLACEHOLDER.match(c) for c in case_ids):
        errors.append('case_id must be a non-empty ordered list of observed case ids (no placeholders)')
    elif expected_cases is not None and case_ids != expected_cases:
        errors.append(f'case_id order mismatch: expected {expected_cases}')

    rows = result.get('results')
    if not isinstance(rows, list) or not rows:
        errors.append('results must be a non-empty list')
        rows = []
    text_blob = json.dumps(result, ensure_ascii=False)
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f'results[{index}] is not an object')
            continue
        missing = [key for key in ROW_FIELDS if key not in row]
        if missing:
            errors.append(f'results[{index}] missing fields: {missing}')
        if expected_cases and row.get('case_id') not in expected_cases:
            errors.append(f'results[{index}] unknown case_id: {row.get("case_id")!r}')
        source = row.get('source')
        if isinstance(source, str) and source.strip() and input_dir:
            match = LOCATOR.search(source)
            if match:
                rel = match.group(1).lstrip('./')
                line_no = int(match.group(2))
                target = Path(input_dir) / rel
                if not target.is_file():
                    errors.append(f'results[{index}] locator file missing: {rel}')
                else:
                    total = len(target.read_text(encoding='utf-8', errors='replace').splitlines())
                    if not 1 <= line_no <= total:
                        errors.append(f'results[{index}] locator line out of range: {source} (file has {total} lines)')
        artifact = row.get('artifact')
        if artifact:
            out_root = Path(output_dir).resolve()
            target = (out_root / str(artifact).lstrip('/')).resolve()
            if out_root not in target.parents or not target.is_file():
                errors.append(f'results[{index}] artifact missing or outside output: {artifact}')

    aggregate = result.get('aggregate')
    if not isinstance(aggregate, dict):
        errors.append('aggregate must be an object')
    else:
        for key in AGGREGATE_FIELDS:
            if key not in aggregate:
                errors.append(f'aggregate missing {key}')
        if expected_cases is not None and aggregate.get('case_ids') != expected_cases:
            errors.append(f'aggregate.case_ids mismatch: expected {expected_cases}')
        if expected_cases is not None and aggregate.get('case_count') != len(expected_cases):
            errors.append(f'aggregate.case_count mismatch: expected {len(expected_cases)}')

    for key in ('input_inventory', 'source_snapshots', 'evidence_resolution', 'uncertainties', 'conflicts', 'failure_ledger', 'change_record'):
        if not isinstance(result.get(key), list):
            errors.append(f'{key} must be a list')
    if not result.get('input_inventory'):
        errors.append('input_inventory must not be empty')
    if not result.get('evidence_resolution'):
        errors.append('evidence_resolution must not be empty')

    out_root = Path(output_dir)
    zero_files = []
    if out_root.is_dir():
        for path in sorted(p for p in out_root.rglob('*') if p.is_file()):
            if path.stat().st_size == 0:
                zero_files.append(path.relative_to(out_root).as_posix())
    if zero_files and not re.search(r'empty[_ -]?artifact|空产物|zero-byte', text_blob, re.I):
        errors.append(f'zero-byte output files are not marked as empty_artifact: {zero_files}')

    registry = None
    if write_registry and out_root.is_dir():
        registry_path = out_root / 'artifact_registry.json'
        entries = []
        for path in sorted(p for p in out_root.rglob('*') if p.is_file()):
            if path.resolve() == registry_path.resolve():
                continue
            data = path.read_bytes()
            entries.append({
                'path': path.relative_to(out_root).as_posix(),
                'size_bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest(),
            })
        registry = {'artifacts': entries, 'registry': 'artifact_registry.json', 'algorithm': 'sha256'}
        registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'registry': {
        'path': 'artifact_registry.json' if registry else None,
        'entries': len(registry['artifacts']) if registry else 0,
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--input')
    parser.add_argument('--contract')
    parser.add_argument('--no-registry', action='store_true')
    args = parser.parse_args()
    report = check(args.result, args.output, args.input, args.contract, write_registry=not args.no_registry)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['ok'] else 1)


if __name__ == '__main__':
    main()
