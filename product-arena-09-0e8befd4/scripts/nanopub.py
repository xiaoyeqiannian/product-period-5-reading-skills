#!/usr/bin/env python3
"""Local evidence indexing, exact quote verification and qualified TriG export.

Python 3.9+, standard library. PDF extraction uses an available local backend.
This program does not perform semantic extraction or call a language model.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote as urlquote, urlsplit

VERSION = '1.1.0'
PREDICATES = {'associated_with', 'increases', 'decreases', 'causes', 'predicts',
              'interacts_with', 'measured_as', 'located_in', 'part_of', 'defined_as',
              'no_detected_effect_on', 'observed_with', 'other'}
STATUSES = {'supported', 'contradicted', 'conflicting', 'insufficient', 'not_reported'}
ROLES = {'support', 'contradiction', 'context'}
MEDIA = {'text', 'ocr', 'manual-transcription', 'table', 'figure'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def reject_constant(value):
    raise ValueError('non-finite JSON number: ' + value)


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate JSON key: ' + key)
        obj[key] = value
    return obj


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'),
                      parse_constant=reject_constant, object_pairs_hook=unique_object)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def extract(path):
    path = Path(path).resolve()
    data = path.read_bytes()
    warnings = []
    if path.suffix.lower() == '.pdf':
        if shutil.which('pdftotext'):
            p = subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', str(path), '-'],
                               capture_output=True, timeout=90, check=True)
            text = p.stdout.decode('utf-8')
            pages = text.split('\f')
            if pages and not pages[-1].strip():
                pages.pop()
            method = 'pdftotext-layout'
            if p.stderr.strip():
                warnings.append(p.stderr.decode('utf-8', errors='replace')[:2000])
        else:
            try:
                import fitz
            except ImportError as exc:
                raise ValueError('PDF requires installed pdftotext or PyMuPDF; no extraction performed') from exc
            with fitz.open(path) as doc:
                pages = [page.get_text('text', sort=True) for page in doc]
            method = 'pymupdf-text-sort'
    elif path.suffix.lower() in {'.txt', '.md', '.markdown'}:
        text = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
        pages = text.split('\f')
        method = 'utf8-text-newline-normalized'
    else:
        raise ValueError('unsupported input format; convert with provenance to UTF-8 .txt/.md first')
    if not pages:
        pages = ['']
    empty = [i + 1 for i, t in enumerate(pages) if not t.strip()]
    if empty:
        warnings.append('No extracted text on pages: ' + ', '.join(map(str, empty)) + '; inspect rendered pages/OCR')
    return {'source_id': 'src-' + digest(data)[:20], 'path': str(path), 'sha256': digest(data),
            'format': path.suffix.lower().lstrip('.'),
            'extraction': {'method': method, 'text_sha256': digest(canonical(pages).encode('utf-8'))},
            'metadata': {'title': None, 'authors': [], 'year': None, 'doi': None, 'version': None},
            'pages': [{'page': i + 1, 'text': t} for i, t in enumerate(pages)], 'warnings': warnings}


def normalized_with_map(text):
    """Collapse whitespace only, preserving a raw start/end for each character."""
    chars, starts, ends = [], [], []
    for i, char in enumerate(text):
        if char.isspace():
            if chars and chars[-1] == ' ':
                ends[-1] = i + 1
            else:
                chars.append(' '); starts.append(i); ends.append(i + 1)
        else:
            chars.append(char); starts.append(i); ends.append(i + 1)
    return ''.join(chars), starts, ends


def occurrences(text, term):
    start = 0
    while True:
        start = text.find(term, start)
        if start < 0:
            break
        yield start
        start += 1


def locate(index, quote, source_id=None, page=None, role='support', medium='text'):
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError('quote must be nonempty')
    if role not in ROLES:
        raise ValueError('unknown evidence role: ' + str(role))
    if medium not in MEDIA:
        raise ValueError('unknown evidence medium: ' + str(medium))
    matches = []
    for source in index['sources']:
        if source_id and source['source_id'] != source_id:
            continue
        for p in source['pages']:
            if page is not None and p['page'] != page:
                continue
            text = p['text']
            # Include normalized occurrences as well as exact ones, not just a
            # first exact match that could hide an ambiguous wrapped duplicate.
            spans = {(i, i + len(quote)): 'exact' for i in occurrences(text, quote)}
            norm, starts, ends = normalized_with_map(text)
            needle = normalized_with_map(quote)[0].strip()
            for i in occurrences(norm, needle):
                spans.setdefault((starts[i], ends[i + len(needle) - 1]), 'whitespace-normalized')
            for (start, end), mode in sorted(spans.items()):
                matches.append({'source_id': source['source_id'], 'page': p['page'],
                                'start': start, 'end': end, 'quote': text[start:end],
                                'prefix': text[max(0, start - 100):start],
                                'suffix': text[end:end + 100],
                                'line_start': text.count('\n', 0, start) + 1,
                                'line_end': text.count('\n', 0, end - 1) + 1,
                                'match_mode': mode, 'medium': medium, 'role': role})
    return {'match_count': len(matches), 'ambiguous': len(matches) > 1, 'matches': matches}


def select_match(result, selected_index, reason=None):
    """Return an explicit chosen/rejected view over locate() matches.

    The caller remains responsible for choosing by context; this helper records
    which occurrence was chosen and which were set aside for later review.
    """
    total = result['match_count']
    if not integer(selected_index) or not 1 <= selected_index <= total:
        raise ValueError('selected match index must be within 1..' + str(total))
    chosen = result['matches'][selected_index - 1]
    rejected = []
    for i, match in enumerate(result['matches']):
        if i == selected_index - 1:
            continue
        rejected.append({'index': i + 1, 'page': match['page'], 'start': match['start'], 'end': match['end'],
                         'line_start': match['line_start'], 'line_end': match['line_end'],
                         'prefix': match['prefix'], 'suffix': match['suffix']})
    return {'match_count': total, 'ambiguous': total > 1, 'chosen': chosen, 'rejected': rejected,
            'selection_reason': reason if nonempty(reason) else None, 'all_matches': result['matches']}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def choice(value, values):
    return isinstance(value, str) and value in values


def valid_uri(value):
    if not nonempty(value) or re.search(r'[\s<>"{}|\\^`\x00-\x1f]', value):
        return False
    try:
        return bool(urlsplit(value).scheme)
    except ValueError:
        return False


def derivation_text(source):
    metadata = source.get('metadata')
    if not isinstance(metadata, dict):
        return ''
    derivation = metadata.get('derivation')
    if isinstance(derivation, str):
        return derivation.lower()
    if isinstance(derivation, dict):
        return ' '.join(str(derivation.get(k, '')) for k in
                        ('kind', 'method', 'tool', 'note', 'source_format', 'visual_review')).lower()
    return ''


def validate(record, verify_files=False):
    errors, warnings = [], []
    if not isinstance(record, dict):
        return {'valid': False, 'errors': ['record must be an object'], 'warnings': []}
    for key in ('schema_version', 'case_id', 'status', 'sources', 'claims', 'uncertainty', 'coverage', 'change_records'):
        if key not in record:
            errors.append('missing field: ' + key)
    if record.get('schema_version') != '1.0':
        errors.append('schema_version must be 1.0')
    if not nonempty(record.get('case_id')):
        errors.append('case_id must be a nonempty string')
    if not choice(record.get('status'), {'success', 'partial', 'unable_to_determine', 'failed'}):
        errors.append('invalid run status')
    for key in ('sources', 'claims', 'uncertainty', 'change_records'):
        if not isinstance(record.get(key), list):
            errors.append(key + ' must be an array')
    if errors:
        return {'valid': False, 'errors': errors, 'warnings': warnings}
    if any(not nonempty(x) for x in record['uncertainty']):
        errors.append('uncertainty must contain nonempty strings')
    coverage = record['coverage']
    if not isinstance(coverage, dict) or not all(k in coverage for k in ('requested_scope', 'reviewed_scope', 'omissions')):
        errors.append('coverage must contain requested_scope, reviewed_scope, omissions')
    elif (not nonempty(coverage['requested_scope']) or not nonempty(coverage['reviewed_scope'])
          or not isinstance(coverage['omissions'], list) or any(not nonempty(x) for x in coverage['omissions'])):
        errors.append('coverage scope fields must be strings and omissions an array of nonempty strings')
    for change in record['change_records']:
        if not isinstance(change, dict) or not nonempty(change.get('action')) or not nonempty(change.get('reason')):
            errors.append('each change record needs action and reason')
    sources = {}
    for i, s in enumerate(record['sources']):
        tag = 'source[' + str(i) + ']'
        if not isinstance(s, dict):
            errors.append(tag + ' must be an object'); continue
        sid = s.get('source_id')
        if not nonempty(sid) or sid in sources:
            errors.append(tag + ' missing/duplicate source_id'); continue
        sources[sid] = s
        if not re.fullmatch(r'[a-f0-9]{64}', str(s.get('sha256', ''))):
            errors.append(tag + ' invalid sha256')
        if not nonempty(s.get('path')) or not nonempty(s.get('format')):
            errors.append(tag + ' missing path or format')
        if verify_files and nonempty(s.get('path')):
            try:
                if digest(Path(s['path']).read_bytes()) != s['sha256']:
                    errors.append(tag + ' source file changed since indexing')
            except (OSError, KeyError):
                errors.append(tag + ' source file unavailable for verification')
        pages = s.get('pages')
        if not isinstance(pages, list) or not pages:
            errors.append(tag + ' pages must be a nonempty array'); continue
        if any(not isinstance(p, dict) or not integer(p.get('page')) or not isinstance(p.get('text'), str) for p in pages):
            errors.append(tag + ' malformed page'); continue
        if [p['page'] for p in pages] != list(range(1, len(pages) + 1)):
            errors.append(tag + ' pages must be consecutive one-based indices')
        extraction = s.get('extraction')
        if not isinstance(extraction, dict) or not nonempty(extraction.get('method')) or extraction.get('text_sha256') != digest(canonical([p['text'] for p in pages]).encode('utf-8')):
            errors.append(tag + ' missing extraction metadata or altered indexed text')
        metadata = s.get('metadata')
        if not isinstance(metadata, dict) or any(k not in metadata for k in ('title', 'authors', 'year', 'doi', 'version')):
            errors.append(tag + ' incomplete metadata object')
        else:
            if not isinstance(metadata['authors'], list) or any(not nonempty(a) for a in metadata['authors']):
                errors.append(tag + ' authors must be an array of names')
            if metadata['year'] is not None and not integer(metadata['year']):
                errors.append(tag + ' year must be integer or null')
            for k in ('title', 'doi', 'version'):
                if metadata[k] is not None and not nonempty(metadata[k]):
                    errors.append(tag + ' metadata.' + k + ' must be nonempty string or null')
            if metadata['doi'] is not None and isinstance(metadata['doi'], str) and not re.fullmatch(r'(?:https?://doi\.org/)?10\.\d{4,9}/\S+', metadata['doi'], re.I):
                errors.append(tag + ' malformed DOI; verify or use null')
            missing = [k for k in ('title', 'authors', 'year', 'doi', 'version') if not metadata[k]]
            if missing:
                warnings.append(tag + ' unreported metadata: ' + ', '.join(missing))
    seen = set()
    for i, c in enumerate(record['claims']):
        validate_claim(c, i, sources, seen, errors, warnings)
    if record['status'] == 'success' and not record['claims']:
        warnings.append('success with zero claims: confirm task genuinely requires no claim records')
    if record['status'] != 'success' and not record['uncertainty']:
        errors.append('non-success status requires an explicit uncertainty/failure reason')
    return {'valid': not errors, 'scope': 'structural_integrity_and_quote_locations_only',
            'semantic_entailment': 'requires_agent_review', 'file_hashes_verified': verify_files,
            'claim_count': len(record['claims']), 'source_count': len(sources),
            'errors': errors, 'warnings': warnings}


def validate_claim(c, i, sources, seen, errors, warnings):
    tag = 'claim[' + str(i) + ']'
    if not isinstance(c, dict):
        errors.append(tag + ' must be an object'); return
    cid = c.get('claim_id')
    if not nonempty(cid) or cid in seen:
        errors.append(tag + ' missing/duplicate claim_id')
    else:
        seen.add(cid)
    for key in ('assertion', 'entailment'):
        if not nonempty(c.get(key)):
            errors.append(tag + ' missing ' + key)
    for key in ('subject', 'object'):
        term = c.get(key)
        if not isinstance(term, dict) or not nonempty(term.get('label')) or 'identifier' not in term:
            errors.append(tag + ' malformed ' + key)
        elif term['identifier'] is not None and not valid_uri(term['identifier']):
            errors.append(tag + ' invalid ' + key + ' URI')
    if not choice(c.get('predicate'), PREDICATES):
        errors.append(tag + ' unknown predicate')
    if c.get('predicate') == 'other' and not nonempty(c.get('predicate_label')):
        errors.append(tag + ' other predicate needs predicate_label')
    if not choice(c.get('polarity'), {'affirmative', 'negative', 'uncertain'}):
        errors.append(tag + ' invalid polarity')
    if not choice(c.get('epistemic_status'), {'observed', 'inferred', 'hypothesized'}):
        errors.append(tag + ' invalid epistemic_status')
    if not isinstance(c.get('qualifiers'), dict):
        errors.append(tag + ' qualifiers must be an object')
    if not choice(c.get('review_status'), STATUSES):
        errors.append(tag + ' invalid review_status')
    if not isinstance(c.get('review_notes'), list) or any(not nonempty(n) for n in c.get('review_notes', [])):
        errors.append(tag + ' review_notes must be an array of nonempty strings')
    conf = c.get('confidence')
    if not isinstance(conf, dict) or not choice(conf.get('level'), {'high', 'medium', 'low', 'undetermined'}) or not isinstance(conf.get('basis'), list) or not conf['basis'] or any(not nonempty(b) for b in conf['basis']):
        errors.append(tag + ' confidence requires level and concrete basis')
    evidence = c.get('evidence')
    if not isinstance(evidence, list):
        errors.append(tag + ' evidence must be an array'); return
    roles = set()
    for j, e in enumerate(evidence):
        etag = tag + '.evidence[' + str(j) + ']'
        if not isinstance(e, dict):
            errors.append(etag + ' must be an object'); continue
        role = e.get('role')
        if not choice(role, ROLES):
            errors.append(etag + ' invalid role')
        else:
            roles.add(role)
        medium = e.get('medium', 'text')
        if not choice(medium, MEDIA):
            errors.append(etag + ' invalid medium')
        if 'match_mode' in e and not choice(e.get('match_mode'), {'exact', 'whitespace-normalized'}):
            errors.append(etag + ' invalid match_mode')
        if 'explanation' in e and not nonempty(e.get('explanation')):
            errors.append(etag + ' explanation must be a nonempty string')
        sid = e.get('source_id')
        if not isinstance(sid, str) or sid not in sources:
            errors.append(etag + ' unknown source'); continue
        page, start, end = e.get('page'), e.get('start'), e.get('end')
        pages = sources[sid].get('pages', [])
        if not integer(page) or page < 1 or not isinstance(pages, list) or page > len(pages) or not isinstance(pages[page - 1], dict) or not isinstance(pages[page - 1].get('text'), str):
            errors.append(etag + ' invalid page'); continue
        text = pages[page - 1]['text']
        if not integer(start) or not integer(end) or not 0 <= start < end <= len(text):
            errors.append(etag + ' invalid offsets'); continue
        if not nonempty(e.get('quote')) or text[start:end] != e['quote']:
            errors.append(etag + ' quote does not equal indexed source at offsets')
        for k, actual in (('prefix', text[max(0, start - len(e.get('prefix', ''))):start] if isinstance(e.get('prefix', ''), str) else None),
                          ('suffix', text[end:end + len(e.get('suffix', ''))] if isinstance(e.get('suffix', ''), str) else None)):
            if k in e and (not isinstance(e[k], str) or e[k] != actual):
                errors.append(etag + ' incorrect ' + k)
        expected_lines = (text.count('\n', 0, start) + 1, text.count('\n', 0, end - 1) + 1)
        if 'line_start' in e or 'line_end' in e:
            if not integer(e.get('line_start')) or not integer(e.get('line_end')):
                errors.append(etag + ' line_start/line_end must be integers')
            elif (e['line_start'], e['line_end']) != expected_lines:
                errors.append(etag + ' line_start/line_end do not match page offsets (expected %d-%d)' % expected_lines)
        derived = derivation_text(sources[sid])
        if ('ocr' in derived or 'transcription' in derived) and medium == 'text':
            warnings.append(etag + " source derivation mentions OCR/transcription but evidence medium is 'text'; label the actual medium")
    if len(evidence) > 1 and any(isinstance(e, dict) and not nonempty(e.get('explanation')) for e in evidence):
        warnings.append(tag + ' multiple evidence spans without per-span explanation; state what each span contributes')
    status = c.get('review_status')
    required = {'supported': {'support'}, 'contradicted': {'contradiction'}, 'conflicting': {'support', 'contradiction'}}.get(status, set()) if isinstance(status, str) else set()
    if not required <= roles:
        errors.append(tag + ' missing evidence role for ' + str(status))
    if status == 'supported' and 'contradiction' in roles:
        errors.append(tag + ' unresolved contradiction cannot be marked supported')
    if status == 'contradicted' and 'support' in roles and not c.get('review_notes'):
        errors.append(tag + ' contradicted with supporting evidence requires review_notes explaining why the support does not prevail')
    if status == 'conflicting' and not c.get('review_notes'):
        warnings.append(tag + ' conflicting evidence: note whether the conflict is unresolved or tied to a correction/version')
    if status == 'not_reported':
        if not c.get('review_notes'):
            errors.append(tag + ' not_reported requires bounded search notes')
        elif not evidence and not any(str(sid) in ' '.join(str(n) for n in c.get('review_notes', [])) for sid in sources):
            warnings.append(tag + ' not_reported has no evidence and review_notes do not name any inspected source_id')
    if c.get('predicate') == 'causes':
        warnings.append(tag + ' causal relation requires semantic design review')


PREFIXES = '''@prefix np: <http://www.nanopub.org/nschema#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix oa: <http://www.w3.org/ns/oa#> .
@prefix ne: <urn:nanopub-evidence:v1:> .
'''


def literal(value):
    # JSON escaping is compatible for normal characters; Turtle additionally
    # needs C0/C1 controls represented as \u escapes rather than raw bytes.
    result = json.dumps(str(value), ensure_ascii=False)
    return ''.join('\\u%04X' % ord(c) if ord(c) < 32 or 127 <= ord(c) <= 159 else c for c in result)


def iri(value):
    if not valid_uri(value):
        raise ValueError('invalid export IRI')
    return '<' + value + '>'


def source_uri(s):
    return 'urn:sha256:' + s['sha256']


def export_trig(record, created_at=None):
    report = validate(record)
    if not report['valid']:
        raise ValueError('refusing to export invalid claims: ' + '; '.join(report['errors']))
    created_at = created_at or datetime.now(timezone.utc).isoformat()
    sources = {s['source_id']: s for s in record['sources']}
    chunks = [PREFIXES]
    for c in record['claims']:
        used = sorted({e['source_id'] for e in c['evidence']})
        payload = {'claim': c, 'case_id': record['case_id'],
                   'sources': [{k: sources[s][k] for k in ('source_id', 'sha256', 'metadata', 'extraction')} for s in used]}
        # Content entities (assertion/provenance/evidence) are content-addressed
        # and stable across export times. The nanopublication identity includes
        # the real publication timestamp so the same content exported again
        # becomes a distinct version rather than mutating one identifier.
        content_base = 'urn:np:' + digest(canonical(payload).encode('utf-8'))
        pub_base = 'urn:np:' + digest(canonical({'content': content_base, 'created_at': created_at}).encode('utf-8'))
        n, head, info = iri(pub_base), iri(pub_base + ':head'), iri(pub_base + ':pubinfo')
        assertion, provenance, statement = iri(content_base + ':assertion'), iri(content_base + ':provenance'), iri(content_base + ':statement')
        lines = [head + ' {', f'  {n} a np:Nanopublication ;',
                 f'    np:hasAssertion {assertion} ; np:hasProvenance {provenance} ; np:hasPublicationInfo {info} .', '}',
                 assertion + ' {']
        subject = iri(c['subject']['identifier']) if c['subject']['identifier'] else iri(content_base + ':subject')
        obj = iri(c['object']['identifier']) if c['object']['identifier'] else iri(content_base + ':object')
        predicate = 'ne:' + c['predicate']
        lines.extend([f'  {subject} rdfs:label {literal(c["subject"]["label"])} .',
                      f'  {obj} rdfs:label {literal(c["object"]["label"])} .',
                      f'  {statement} a rdf:Statement ; rdf:subject {subject} ; rdf:predicate {predicate} ; rdf:object {obj} ;',
                      f'    rdfs:label {literal(c["assertion"])} ; ne:claimId {literal(c["claim_id"])} ;',
                      f'    ne:polarity {literal(c["polarity"])} ; ne:epistemicStatus {literal(c["epistemic_status"])} ;',
                      f'    ne:qualifiers {literal(canonical(c["qualifiers"]))} ; ne:reviewStatus {literal(c["review_status"])} .'])
        if c['predicate'] == 'other':
            lines.append(f'  {statement} ne:predicateLabel {literal(c["predicate_label"])} .')
        lines.extend(['}', provenance + ' {',
                      f'  {assertion} ne:entailment {literal(c["entailment"])} ; ne:confidence {literal(canonical(c["confidence"]))} ;',
                      f'    ne:reviewNotes {literal(canonical(c["review_notes"]))} .'])
        for sid in used:
            s = sources[sid]
            src = iri(source_uri(s))
            lines.extend([f'  {assertion} prov:wasDerivedFrom {src} .',
                          f'  {src} ne:sha256 {literal(s["sha256"])} ; ne:sourceId {literal(sid)} ;',
                          f'    ne:indexedTextHash {literal(s["extraction"]["text_sha256"])} ; ne:extraction {literal(canonical(s["extraction"]))} .'])
            metadata = s['metadata']
            lines.append(f'  {src} ne:sourceMetadata {literal(canonical(metadata))} .')
            for key, pred in (('title', 'dct:title'), ('year', 'dct:issued'), ('version', 'dct:hasVersion')):
                if metadata.get(key) is not None:
                    lines.append(f'  {src} {pred} {literal(metadata[key])} .')
            for author in metadata['authors']:
                lines.append(f'  {src} dct:creator {literal(author)} .')
            if metadata.get('doi'):
                doi = re.sub(r'^https?://doi\.org/', '', metadata['doi'], flags=re.I)
                lines.append(f'  {src} dct:identifier {iri("https://doi.org/" + urlquote(doi, safe="/():;.-_~"))} .')
        for j, e in enumerate(c['evidence']):
            ev = iri(content_base + ':evidence:' + str(j))
            selector = iri(content_base + ':selector:' + str(j))
            qselector = iri(content_base + ':quote:' + str(j))
            src = iri(source_uri(sources[e['source_id']]))
            page_source = iri(source_uri(sources[e['source_id']]) + ':indexed-page:' + str(e['page']))
            page_text = sources[e['source_id']]['pages'][e['page'] - 1]['text']
            lines.extend([f'  {assertion} ne:evidence {ev} .',
                          f'  {page_source} prov:wasDerivedFrom {src} ; ne:pageIndex {e["page"]} ; ne:indexedTextHash {literal(digest(page_text.encode("utf-8")))} .',
                          f'  {ev} a oa:SpecificResource ; oa:hasSource {page_source} ; oa:hasSelector {selector}, {qselector} ;',
                          f'    ne:role {literal(e["role"])} ; ne:pageIndex {e["page"]} ; ne:medium {literal(e.get("medium", "text"))} .',
                          f'  {selector} a oa:TextPositionSelector ; oa:start {e["start"]} ; oa:end {e["end"]} ;',
                          f'    ne:offsetBasis "zero-based Unicode code points in indexed page text; end exclusive" .',
                          f'  {qselector} a oa:TextQuoteSelector ; oa:exact {literal(e["quote"])} ;',
                          f'    oa:prefix {literal(e.get("prefix", ""))} ; oa:suffix {literal(e.get("suffix", ""))} .'])
            if e.get('explanation'):
                lines.append(f'  {ev} ne:explanation {literal(e["explanation"])} .')
        lines.extend(['}', info + ' {',
                      f'  {n} dct:created {literal(created_at)}^^xsd:dateTime ;',
                      f'    prov:wasGeneratedBy <urn:nanopub-evidence:software:{VERSION}> ; ne:caseId {literal(record["case_id"])} ;',
                      f'    ne:runStatus {literal(record["status"])} ; ne:coverage {literal(canonical(record["coverage"]))} ;',
                      f'    ne:uncertainty {literal(canonical(record["uncertainty"]))} ; ne:changeRecords {literal(canonical(record["change_records"]))} ;',
                      f'    ne:exportStatus "local unsigned export; not network-published" .', '}', ''])
        chunks.append('\n'.join(lines))
    return '\n'.join(chunks)


def export_files(record, directory):
    directory = Path(directory)
    # Construct and validate before creating output; do not leave an apparently
    # successful RDF artifact when validation failed.
    trig = export_trig(record)
    directory.mkdir(parents=True, exist_ok=True)
    sources = {s['source_id']: s for s in record['sources']}
    rows = []
    for c in record['claims']:
        used = sorted({e['source_id'] for e in c['evidence']})
        rows.append(canonical({'case_id': record['case_id'], 'record_status': record['status'],
                               'uncertainty': record['uncertainty'], 'coverage': record['coverage'],
                               'change_records': record['change_records'], 'claim': c,
                               'sources': [{k: v for k, v in sources[s].items() if k != 'pages'} for s in used]}))
    summary = {'case_id': record['case_id'], 'record_status': record['status'],
               'claim_ids': [c['claim_id'] for c in record['claims']],
               'source_ids': [s['source_id'] for s in record['sources']],
               'source_hashes': {s['source_id']: s['sha256'] for s in record['sources']},
               'uncertainty': record['uncertainty'], 'coverage': record['coverage'],
               'change_records': record['change_records']}
    (directory / 'claims.jsonl').write_text('\n'.join(rows) + ('\n' if rows else ''), encoding='utf-8')
    (directory / 'record-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (directory / 'nanopublications.trig').write_text(trig, encoding='utf-8')
    return {'claims': len(rows), 'files': [str(directory / 'claims.jsonl'), str(directory / 'record-summary.json'),
                                           str(directory / 'nanopublications.trig')]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('index', help='index local text/Markdown/PDF files without semantic inference')
    p.add_argument('files', nargs='+'); p.add_argument('--out', required=True)
    p = sub.add_parser('locate', help='find every exact/whitespace-normalized quote match')
    p.add_argument('--index', required=True); p.add_argument('--quote', required=True)
    p.add_argument('--source-id'); p.add_argument('--page', type=int)
    p.add_argument('--role', choices=sorted(ROLES), default='support')
    p.add_argument('--medium', choices=sorted(MEDIA), default='text')
    p.add_argument('--select', type=int, help='record one chosen match (1-based) with rejected candidates and reason')
    p.add_argument('--reason', help='why this occurrence is the right evidence in context')
    p = sub.add_parser('check', help='validate records and exact evidence, not scientific truth')
    p.add_argument('record'); p.add_argument('--report'); p.add_argument('--verify-files', action='store_true')
    p = sub.add_parser('export', help='export validated JSONL and local unsigned TriG')
    p.add_argument('record'); p.add_argument('--out-dir', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'index':
            sources, failures, seen = [], [], set()
            for file in args.files:
                try:
                    source = extract(file)
                    if source['source_id'] not in seen:
                        seen.add(source['source_id']); sources.append(source)
                except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
                    failures.append({'file': str(file), 'error': str(exc)[:1000]})
            result = {'schema_version': '1.0', 'sources': sources, 'failures': failures}
            write_json(args.out, result)
            empty_pages = sum(not p['text'].strip() for s in sources for p in s['pages'])
            print(canonical({'out': args.out, 'source_count': len(sources), 'failures': failures, 'empty_pages': empty_pages}))
            return 2 if failures or empty_pages or not sources else 0
        if args.command == 'locate':
            result = locate(read_json(args.index), args.quote, args.source_id, args.page, args.role, args.medium)
            if args.select is not None:
                if not 1 <= args.select <= result['match_count']:
                    print(json.dumps({'status': 'selection_failed', 'requested': args.select,
                                      'match_count': result['match_count'], 'matches': result['matches']},
                                     ensure_ascii=False, indent=2))
                    return 2
                result = select_match(result, args.select, args.reason)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['match_count'] else 2
        if args.command == 'check':
            result = validate(read_json(args.record), args.verify_files)
            if args.report:
                write_json(args.report, result)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['valid'] else 2
        if args.command == 'export':
            print(canonical(export_files(read_json(args.record), args.out_dir)))
            return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(canonical({'status': 'failed', 'error': str(exc)[:2000]}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
