#!/usr/bin/env python3
"""Run one command and separate exit code, streams, artifact existence, and numeric check."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from compare_values import compare


def _sha(path):
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data), len(data) == 0


def _artifact_info(path, cwd):
    resolved = path if path.is_absolute() else cwd / path
    if not resolved.is_file():
        return {'path': str(path), 'exists': False, 'size_bytes': None, 'sha256': None, 'empty_artifact': None}
    digest, size, empty = _sha(resolved)
    return {'path': str(path), 'exists': True, 'size_bytes': size, 'sha256': digest, 'empty_artifact': empty}


def _lookup(obj, dotted):
    current = obj
    for part in dotted.split('.'):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            raise KeyError(part)
    return current


def _numeric_check(args, cwd):
    if not args.numeric_file:
        return {'performed': False, 'reason': 'no numeric check requested'}
    target = Path(args.numeric_file)
    if not target.is_absolute():
        target = cwd / target
    if not target.is_file():
        return {'performed': False, 'reason': f'numeric file missing: {args.numeric_file}'}
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except Exception as exc:
        return {'performed': False, 'reason': f'numeric file is not valid JSON: {exc}'}
    try:
        observed = _lookup(data, args.numeric_key or '')
    except KeyError:
        return {'performed': False, 'reason': f'key not found: {args.numeric_key}'}
    if isinstance(observed, bool) or not isinstance(observed, (int, float, str)):
        return {'performed': False, 'reason': f'observed value is not numeric: {observed!r}'}
    try:
        record = compare(args.expected, observed, 'dimensionless', args.tolerance, args.numeric_mode,
                         'paper', None, None, None, '1.0', None)
    except ValueError as exc:
        return {'performed': False, 'reason': str(exc)}
    return {
        'performed': True,
        'file': args.numeric_file,
        'key': args.numeric_key,
        'expected': args.expected,
        'observed': observed,
        'mode': args.numeric_mode,
        'tolerance': args.tolerance,
        'error': record['error'],
        'within_tolerance': record['within_tolerance'],
        'zero_reference': record['zero_reference'],
    }


def classify(exit_code, stdout_empty, stderr_empty, artifacts, numeric, timed_out=False):
    missing = [row['path'] for row in artifacts if not row['exists']]
    empty = [row['path'] for row in artifacts if row['exists'] and row['empty_artifact']]
    if timed_out:
        return 'timeout', 'failed', 'command exceeded the configured timeout'
    if exit_code is None:
        return 'launch_failed', 'not_evaluable', 'command could not be launched'
    if exit_code != 0:
        if stdout_empty and stderr_empty:
            return 'silent_failure', 'failed', f'non-zero exit {exit_code} with empty stdout/stderr'
        return 'nonzero_exit', 'failed', f'non-zero exit {exit_code}'
    if missing or empty:
        detail = []
        if missing:
            detail.append(f'missing artifact(s): {missing}')
        if empty:
            detail.append(f'empty artifact(s): {empty} (empty_artifact)')
        return 'success_missing_artifact', 'failed', '; '.join(detail)
    if numeric.get('performed') and numeric.get('within_tolerance') is False:
        return 'artifact_value_mismatch', 'not_reproduced', 'exit 0 and artifact present but numeric check outside tolerance'
    if numeric.get('performed') and numeric.get('within_tolerance') is True:
        if stdout_empty and stderr_empty:
            return 'silent_success', 'reproduced', 'exit 0, expected artifact non-empty, numeric check within tolerance'
        return 'success_numeric_match', 'reproduced', 'exit 0, artifact and numeric check pass'
    return 'success_unverified_value', 'partial', 'exit 0 and artifacts present but numeric check not performed'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--case-id', default='batch')
    parser.add_argument('--cwd', default='.')
    parser.add_argument('--log-dir', default='/app/output/logs')
    parser.add_argument('--artifact', action='append', default=[], help='expected artifact path (repeatable)')
    parser.add_argument('--numeric-file', help='artifact JSON file to inspect')
    parser.add_argument('--numeric-key', help='dot path to numeric field in numeric-file')
    parser.add_argument('--expected', help='expected reference value for numeric check')
    parser.add_argument('--tolerance', default='0', help='numeric tolerance')
    parser.add_argument('--numeric-mode', choices=['absolute', 'relative', 'percent'], default='absolute')
    parser.add_argument('--timeout', type=float, default=600, help='wall-clock timeout in seconds (default: 600)')
    parser.add_argument('--output', help='also write the JSON record to this file')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('command is required after --')
    cwd = Path(args.cwd).resolve()
    logs = Path(args.log_dir)
    if not logs.is_absolute():
        logs = cwd / logs
    logs.mkdir(parents=True, exist_ok=True)
    stdout_path = logs / f'{args.run_id}.stdout.txt'
    stderr_path = logs / f'{args.run_id}.stderr.txt'
    launch_error = None
    timed_out = False
    try:
        completed = subprocess.run(command, cwd=str(cwd), capture_output=True, timeout=args.timeout)
        exit_code = completed.returncode
        stdout_bytes, stderr_bytes = completed.stdout, completed.stderr
    except subprocess.TimeoutExpired as exc:
        exit_code = None
        timed_out = True
        launch_error = f'TimeoutExpired: command exceeded {args.timeout} seconds'
        stdout_bytes = exc.stdout or b''
        stderr_bytes = exc.stderr or b''
        if isinstance(stdout_bytes, str):
            stdout_bytes = stdout_bytes.encode('utf-8', errors='replace')
        if isinstance(stderr_bytes, str):
            stderr_bytes = stderr_bytes.encode('utf-8', errors='replace')
    except Exception as exc:
        exit_code = None
        launch_error = f'{type(exc).__name__}: {exc}'
        stdout_bytes = b''
        stderr_bytes = b''
    stdout_path.write_bytes(stdout_bytes)
    stderr_path.write_bytes(stderr_bytes)
    stdout_info = {'path': str(stdout_path), 'size_bytes': len(stdout_bytes),
                   'sha256': hashlib.sha256(stdout_bytes).hexdigest(), 'empty': len(stdout_bytes) == 0}
    stderr_info = {'path': str(stderr_path), 'size_bytes': len(stderr_bytes),
                   'sha256': hashlib.sha256(stderr_bytes).hexdigest(), 'empty': len(stderr_bytes) == 0}
    artifacts = [_artifact_info(Path(item), cwd) for item in args.artifact]
    numeric = _numeric_check(args, cwd) if args.expected is not None else {'performed': False, 'reason': 'no expected value'}
    kind, suggested_status, explanation = classify(
        exit_code, stdout_info['empty'], stderr_info['empty'], artifacts, numeric, timed_out
    )
    record = {
        'run_id': args.run_id,
        'case_id': args.case_id,
        'command': command,
        'cwd': str(cwd),
        'exit_code': exit_code,
        'timed_out': timed_out,
        'timeout_seconds': args.timeout,
        'launch_error': launch_error,
        'stdout': stdout_info,
        'stderr': stderr_info,
        'artifacts': artifacts,
        'numeric_check': numeric,
        'silent_execution': {
            'stdout_empty': stdout_info['empty'],
            'stderr_empty': stderr_info['empty'],
            'silent': stdout_info['empty'] and stderr_info['empty'],
        },
        'classification': kind,
        'suggested_status': suggested_status,
        'explanation': explanation,
    }
    text = json.dumps(record, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8')
    sys.stdout.write(text)


if __name__ == '__main__':
    main()
