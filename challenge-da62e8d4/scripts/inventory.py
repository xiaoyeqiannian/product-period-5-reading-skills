#!/usr/bin/env python3
"""Deterministic input inventory: relative path, size, media type, SHA-256, readability."""
import argparse
import hashlib
import json
import mimetypes
from pathlib import Path

MEDIA_TYPES = {
    '.json': 'application/json',
    '.md': 'text/markdown',
    '.txt': 'text/plain',
    '.py': 'text/x-python',
    '.yaml': 'application/yaml',
    '.yml': 'application/yaml',
    '.csv': 'text/csv',
    '.toml': 'application/toml',
}


def build_inventory(root):
    root = Path(root)
    rows = []
    files = sorted((p for p in root.rglob('*') if p.is_file()), key=lambda p: p.relative_to(root).as_posix())
    for path in files:
        rel = path.relative_to(root).as_posix()
        data = path.read_bytes()
        media_type = MEDIA_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        try:
            path.read_text(encoding='utf-8')
            readable = True
        except Exception:
            readable = False
        rows.append({
            'relative_path': rel,
            'path': rel,
            'size_bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest(),
            'media_type': media_type,
            'readable': readable,
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default='/input', help='read-only input directory')
    parser.add_argument('--output', help='write JSON inventory to this file instead of stdout')
    args = parser.parse_args()
    text = json.dumps(build_inventory(args.input), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding='utf-8')
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
