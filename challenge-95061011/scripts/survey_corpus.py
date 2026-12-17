"""Build a deterministic inventory of corpus documents and paragraphs.

Usage:
  python3 scripts/survey_corpus.py [input_dir] > inventory.json

The script reads JSON, JSONL, Markdown and plain-text files, skips the known
case metadata files, and emits:
  {"input_dir": str,
   "documents": {doc_id: {"path": str, "paragraphs": {pid: text},
                          "locator_kind": "original"|"assigned"|"unreadable"}},
   "inventory": [doc_id, ...],
   "warnings": [str, ...]}

It never invents content: JSON structures are mapped only when document and
paragraph identifiers are discoverable; otherwise raw text is preserved under
locally assigned paragraph IDs and a warning is recorded.  PDFs are listed as
unreadable-by-this-script so a PDF reader can be used on the actual file.
"""
import json
import os
import re
import sys
from pathlib import Path

SKIP_FILES = {
    'case.json', 'comparison-workorder.json', 'task.md', 'workorder.json',
    'environment/resources.yaml', 'resources.yaml',
}
DOC_ID_KEYS = ('source_document_id', 'document_id', 'doc_id', 'paper_id',
               'paperId', 'source_id', 'id', 'doi', 'name', 'title')
PARA_KEYS = ('paragraphs', 'sections', 'passages', 'chunks', 'content', 'text', 'body')


def split_text(text):
    text = str(text).replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text:
        return []
    parts = re.split(r'\n\s*\n+', text)
    return [part.strip() for part in parts if part.strip()]


def paragraph_map(value, prefix='p'):
    """Return (mapping, original_ids_flag) for a paragraph-like value."""
    if isinstance(value, str):
        parts = split_text(value)
        return {f'{prefix}{i + 1}': text for i, text in enumerate(parts)}, False
    if isinstance(value, list):
        result = {}
        original = True
        for index, item in enumerate(value):
            pid = None
            text = None
            if isinstance(item, dict):
                for key in ('paragraph_id', 'para_id', 'pid', 'id', 'key'):
                    if isinstance(item.get(key), (str, int)) and str(item[key]).strip():
                        pid = str(item[key]).strip()
                        break
                for key in ('text', 'content', 'quote', 'sentence', 'paragraph', 'value'):
                    if isinstance(item.get(key), str):
                        text = item[key].strip()
                        break
                if text is None:
                    text = json.dumps(item, ensure_ascii=False)
            elif isinstance(item, str):
                text = item.strip()
            if text:
                if not pid:
                    pid = f'{prefix}{index + 1}'
                    original = False
                base, suffix = pid, 1
                while pid in result:
                    suffix += 1
                    pid = f'{base}~{suffix}'
                result[pid] = text
        return result, original
    if isinstance(value, dict):
        if not value:
            return {}, True
        looks_like_map = all(
            isinstance(k, str) and (isinstance(v, str) or isinstance(v, dict))
            for k, v in value.items()
        )
        if looks_like_map:
            result = {}
            original = True
            for key, item in value.items():
                if isinstance(item, str):
                    result[str(key)] = item
                elif isinstance(item, dict):
                    text = None
                    for field in ('text', 'content', 'quote', 'sentence', 'paragraph', 'value'):
                        if isinstance(item.get(field), str):
                            text = item[field].strip()
                            break
                    if text is None:
                        text = json.dumps(item, ensure_ascii=False)
                    result[str(key)] = text
                else:
                    result[str(key)] = json.dumps(item, ensure_ascii=False)
                    original = False
            return result, original
        return paragraph_map(json.dumps(value, ensure_ascii=False), prefix)
    return {}, False


def doc_from_object(obj, fallback_id, index):
    doc_id = None
    if isinstance(obj, dict):
        for key in DOC_ID_KEYS:
            if isinstance(obj.get(key), (str, int)) and str(obj[key]).strip():
                doc_id = str(obj[key]).strip()
                break
    if not doc_id:
        doc_id = fallback_id or f'doc{index + 1}'
    paragraphs = {}
    original = False
    kind = 'assigned'
    if isinstance(obj, dict):
        for key in PARA_KEYS:
            if key in obj and obj[key] is not None:
                paragraphs, original = paragraph_map(obj[key])
                kind = 'original' if original else 'assigned'
                break
        if not paragraphs:
            paragraphs, original = paragraph_map(json.dumps(obj, ensure_ascii=False))
    elif isinstance(obj, list):
        paragraphs, original = paragraph_map(obj)
        kind = 'original' if original else 'assigned'
    else:
        paragraphs, original = paragraph_map(str(obj))
    return doc_id, {'path': '', 'paragraphs': paragraphs, 'locator_kind': kind}


def add_document(documents, doc_id, payload, warnings):
    candidate = doc_id
    suffix = 1
    while candidate in documents:
        suffix += 1
        candidate = f'{doc_id}~{suffix}'
        warnings.append(f'duplicate document id {doc_id}; renamed to {candidate}')
    documents[candidate] = payload


def extract_json(root, rel_path, warnings):
    documents = {}
    container = None
    if isinstance(root, dict):
        for key in ('documents', 'docs', 'papers', 'sources', 'corpus'):
            if isinstance(root.get(key), (list, dict)):
                container = root[key]
                break
    if container is None:
        container = root
    if isinstance(container, list):
        for index, item in enumerate(container):
            doc_id, payload = doc_from_object(item, None, index)
            payload['path'] = rel_path
            add_document(documents, doc_id, payload, warnings)
    elif isinstance(container, dict):
        if 'paragraphs' in container or 'text' in container or 'content' in container:
            doc_id, payload = doc_from_object(container, Path(rel_path).stem, 0)
            payload['path'] = rel_path
            add_document(documents, doc_id, payload, warnings)
        else:
            for index, (key, item) in enumerate(container.items()):
                if str(key).startswith('_'):
                    continue
                if isinstance(item, (dict, list)):
                    doc_id, payload = doc_from_object(item, str(key), index)
                    if doc_id == f'doc{index + 1}':
                        doc_id = str(key)
                    payload['path'] = rel_path
                    add_document(documents, doc_id, payload, warnings)
                elif isinstance(item, str):
                    paragraphs, original = paragraph_map(item)
                    add_document(documents, str(key), {
                        'path': rel_path, 'paragraphs': paragraphs,
                        'locator_kind': 'original' if original else 'assigned',
                    }, warnings)
                else:
                    warnings.append(f'{rel_path}: ignored non-document key {key!r}')
    else:
        warnings.append(f'{rel_path}: unsupported JSON document container')
    return documents


def survey(input_dir):
    root = Path(input_dir)
    if not root.exists():
        raise ValueError(f'input directory not found: {input_dir}')
    warnings = []
    documents = {}
    files = []
    if root.is_file():
        files = [root]
        base = root.parent
    else:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith('.'))
            for filename in sorted(filenames):
                if filename.startswith('.'):
                    continue
                files.append(Path(dirpath) / filename)
        base = root
    for path in files:
        rel = str(path.relative_to(base)) if base in path.parents or path == base else path.name
        if path.name in SKIP_FILES or rel in SKIP_FILES:
            continue
        if '__pycache__' in path.parts:
            continue
        suffix = path.suffix.casefold()
        if suffix == '.pdf':
            doc_id = path.stem
            add_document(documents, doc_id, {
                'path': rel, 'paragraphs': {}, 'locator_kind': 'unreadable',
            }, warnings)
            warnings.append(f'{rel}: PDF not parsed by survey_corpus; read the actual PDF and fill locators')
            continue
        try:
            raw = path.read_text(encoding='utf-8')
        except (UnicodeDecodeError, OSError) as exc:
            warnings.append(f'{rel}: unreadable text ({exc})')
            continue
        if suffix == '.json':
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                warnings.append(f'{rel}: invalid JSON ({exc}); treated as text')
                paragraphs, _ = paragraph_map(raw)
                add_document(documents, path.stem, {
                    'path': rel, 'paragraphs': paragraphs, 'locator_kind': 'assigned',
                }, warnings)
                continue
            for doc_id, payload in extract_json(parsed, rel, warnings).items():
                add_document(documents, doc_id, payload, warnings)
        elif suffix == '.jsonl':
            lines = [line.strip() for line in raw.splitlines() if line.strip()]
            paragraphs = {f'p{i + 1}': line for i, line in enumerate(lines)}
            add_document(documents, path.stem, {
                'path': rel, 'paragraphs': paragraphs, 'locator_kind': 'assigned',
            }, warnings)
            warnings.append(f'{rel}: JSONL lines treated as assigned paragraphs; verify record ids')
        else:
            paragraphs, original = paragraph_map(raw)
            add_document(documents, path.stem, {
                'path': rel, 'paragraphs': paragraphs,
                'locator_kind': 'original' if original else 'assigned',
            }, warnings)
    return {
        'input_dir': str(root.resolve()),
        'documents': documents,
        'inventory': sorted(documents),
        'warnings': warnings,
    }


if __name__ == '__main__':
    directory = sys.argv[1] if len(sys.argv) > 1 else '/input'
    print(json.dumps(survey(directory), ensure_ascii=False, indent=2))
