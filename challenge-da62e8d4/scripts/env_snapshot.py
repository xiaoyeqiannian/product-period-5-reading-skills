#!/usr/bin/env python3
"""Deterministic runtime snapshot and optional declared-resource reconciliation.

Only a whitelisted set of runtime facts is recorded; environment variables and
credentials are never dumped. Generated timestamps are omitted unless
--timestamp is passed so identical runs share one content_sha256.
"""
import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 'env-snapshot.v1'


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def _content_sha(payload):
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _parse_scalar(text):
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
        return value[1:-1]
    low = value.lower()
    if low in ('true', 'false'):
        return low == 'true'
    if low in ('null', '~', ''):
        return None
    if value.startswith('[') and value.endswith(']'):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            inner = value[1:-1].strip()
            if not inner:
                return []
            return [item.strip().strip('\'"') for item in inner.split(',') if item.strip()]
    if value.startswith('{') and value.endswith('}'):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return value


def parse_resources(path):
    raw_bytes = Path(path).read_bytes()
    text = raw_bytes.decode('utf-8', errors='replace')
    declared = {}
    for raw_line in text.splitlines():
        line = raw_line.split('#', 1)[0].rstrip()
        if not line.strip() or line[:1] in (' ', '\t', '-'):
            continue
        match = re.match(r'^([A-Za-z0-9_.-]+)\s*:\s*(.*)$', line)
        if not match:
            continue
        declared[match.group(1)] = _parse_scalar(match.group(2))
    return {
        'path': str(path),
        'sha256': hashlib.sha256(raw_bytes).hexdigest(),
        'size_bytes': len(raw_bytes),
        'declared': declared,
    }


def _version_tuple(text):
    match = re.match(r'^([><=!]+)?\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?$', str(text).strip())
    if not match:
        return None
    op = match.group(1) or '=='
    parts = tuple(int(x) if x is not None else 0 for x in match.groups()[1:])
    return op, parts


def _check_python(constraint):
    observed = platform.python_version()
    parsed = _version_tuple(constraint)
    if parsed is None:
        return {'key': 'python', 'declared': constraint, 'observed': observed, 'satisfied': None,
                'note': 'constraint format not parsed; compare manually'}
    op, wanted = parsed
    current = tuple(sys.version_info[:3])
    ops = {
        '>=': current >= wanted,
        '>': current > wanted,
        '<=': current <= wanted,
        '<': current < wanted,
        '==': current == wanted,
        '=': current == wanted,
        '!=': current != wanted,
    }
    return {'key': 'python', 'declared': constraint, 'observed': observed,
            'satisfied': bool(ops.get(op, False)), 'note': f'python {op} {wanted}'}


def _package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None
    except Exception:
        return None


def _check_packages(declared):
    if not isinstance(declared, list):
        return {'key': 'third_party_packages', 'declared': declared, 'observed': None,
                'satisfied': None, 'note': 'declared value is not a list'}
    observed = {str(name): _package_version(str(name)) for name in declared}
    satisfied = all(version is not None for version in observed.values())
    return {'key': 'third_party_packages', 'declared': declared, 'observed': observed,
            'satisfied': satisfied,
            'note': 'only declared packages are checked; an empty list does not prove absence of other packages'}


def build_snapshot(resource_path=None, packages=None, seed=None, cwd=None, include_timestamp=False):
    packages = sorted(set(packages or []))
    runtime = {
        'python_version': platform.python_version(),
        'python_version_info': list(sys.version_info[:3]),
        'python_build': platform.python_build(),
        'python_implementation': platform.python_implementation(),
        'compiler': platform.python_compiler(),
        'platform': platform.platform(),
        'system': platform.system(),
        'release': platform.release(),
        'machine': platform.machine(),
        'executable': sys.executable,
        'cwd': str(Path(cwd).resolve()) if cwd else str(Path.cwd()),
        'seed': None if seed is None else str(seed),
        'requested_packages': {name: _package_version(name) for name in packages},
    }
    payload = {
        'schema_version': SCHEMA,
        'runtime': runtime,
        'declared_resources': None,
        'resource_checks': [],
    }
    if resource_path:
        resources = parse_resources(resource_path)
        payload['declared_resources'] = resources
        checks = []
        declared = resources['declared']
        if 'python' in declared:
            checks.append(_check_python(declared['python']))
        if 'third_party_packages' in declared:
            checks.append(_check_packages(declared['third_party_packages']))
        for key in sorted(declared):
            if key in ('python', 'third_party_packages'):
                continue
            value = declared[key]
            if key == 'network':
                checks.append({'key': key, 'declared': value, 'observed': None, 'satisfied': None,
                               'note': 'network access cannot be proven from a snapshot; record observed failures'})
            else:
                checks.append({'key': key, 'declared': value, 'observed': None, 'satisfied': None,
                               'note': 'recorded as declared only; reconcile manually'})
        payload['resource_checks'] = checks
    payload['content_sha256'] = _content_sha(payload)
    if include_timestamp:
        payload['generated_at_utc'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return payload


def verify_snapshot(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    expected = data.get('content_sha256')
    body = {key: value for key, value in data.items() if key not in ('content_sha256', 'generated_at_utc')}
    actual = _content_sha(body)
    return {'ok': isinstance(expected, str) and expected == actual, 'expected': expected, 'actual': actual}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', help='write snapshot JSON to this file instead of stdout')
    parser.add_argument('--resource', help='optional declared resource manifest (simple key: value file)')
    parser.add_argument('--package', action='append', default=[], help='package name to record (repeatable)')
    parser.add_argument('--seed', help='seed value used by the run, if any')
    parser.add_argument('--cwd', help='working directory to record (default: current directory)')
    parser.add_argument('--timestamp', action='store_true', help='include volatile generated_at_utc (off by default)')
    parser.add_argument('--verify', help='verify content_sha256 of an existing snapshot and exit')
    args = parser.parse_args()
    if args.verify:
        result = verify_snapshot(args.verify)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result['ok'] else 1)
    snapshot = build_snapshot(args.resource, args.package, args.seed, args.cwd, args.timestamp)
    text = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding='utf-8')
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
