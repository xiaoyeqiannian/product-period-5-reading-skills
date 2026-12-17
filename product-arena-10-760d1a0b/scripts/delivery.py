#!/usr/bin/env python3
"""Explicit JSON source mapping and conservative output-contract checking. No inference."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import kg
import queries


def at(value, pointer):
    """RFC6901 pointer, never fuzzy key search."""
    if pointer == '':
        return value
    if not isinstance(pointer, str) or not pointer.startswith('/'):
        raise ValueError('mapping requires JSON Pointer beginning with /')
    for part in pointer[1:].split('/'):
        key = part.replace('~1', '/').replace('~0', '~')
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def mapped_corpus(mapping):
    documents = []
    for entry in mapping['documents']:
        raw = Path(entry['file']).read_bytes()
        value = json.loads(raw)
        root = at(value, entry.get('root', ''))
        # Metadata is deliberately selected per source, never inherited across files.
        doc = {'source_id': entry['source_id'], 'origin': str(entry['file']),
               'file_sha256': hashlib.sha256(raw).hexdigest()}
        for key in ['title', 'doi', 'authors', 'license']:
            if key in entry.get('metadata', {}):
                doc[key] = at(root, entry['metadata'][key])
        kg.require(doc.get('title'), 'explicit per-document title mapping required')
        paragraphs = at(root, entry['paragraphs'])
        kg.require(isinstance(paragraphs, list), 'mapped paragraphs must be a list')
        doc['paragraphs'] = []
        for item in paragraphs:
            pid = at(item, entry['paragraph_id'])
            txt = at(item, entry['text'])
            kg.require(isinstance(pid, str) and isinstance(txt, str), 'original paragraph ID/text must be strings')
            locator = at(item, entry['locator']) if 'locator' in entry else {
                'kind': entry.get('locator_kind', 'source_paragraph'), 'value': pid}
            p = {'paragraph_id': pid, 'text': txt, 'locator': locator,
                 'section': at(item, entry['section']) if 'section' in entry else ''}
            doc['paragraphs'].append(p)
        documents.append(doc)
    corpus = {'documents': documents}
    kg.corpus_index(corpus)
    return corpus


# Deliberately small JSON Schema subset; unsupported assertions never pass silently.
SUPPORTED = {'type', 'required', 'properties', 'items', 'enum', 'const', 'minItems',
             'maxItems', 'minLength', 'maxLength', 'minimum', 'maximum', 'additionalProperties',
             '$schema', '$id', 'title', 'description', 'default', 'examples', '$comment'}
TYPES = {'object': dict, 'array': list, 'string': str, 'number': (int, float),
         'integer': int, 'boolean': bool, 'null': type(None)}


def check_schema(value, schema, path='$'):
    issues = []
    if isinstance(schema, bool):
        return [] if schema else [{'path': path, 'kind': 'invalid', 'reason': 'false schema'}]
    if not isinstance(schema, dict):
        return [{'path': path, 'kind': 'unsupported', 'reason': 'contract is not JSON Schema; use an explicit checklist'}]
    for k in set(schema) - SUPPORTED:
        issues.append({'path': path, 'kind': 'unsupported', 'reason': 'schema keyword: '+k})
    if isinstance(schema.get('additionalProperties'), dict):
        issues += unsupported_schema(schema['additionalProperties'], path+'/*')
    typ = schema.get('type')
    options = typ if isinstance(typ, list) else [typ] if typ else []
    def matches(t):
        return t in TYPES and isinstance(value, TYPES[t]) and not (t in {'number', 'integer'} and isinstance(value, bool))
    if options and not any(matches(t) for t in options):
        issues.append({'path': path, 'kind': 'invalid', 'reason': 'expected type '+str(typ)})
        return issues
    for key in ['enum', 'const']:
        if key in schema:
            ok = any(type(value) is type(x) and value == x for x in schema[key]) if key == 'enum' else type(value) is type(schema[key]) and value == schema[key]
            if not ok:
                issues.append({'path': path, 'kind': 'invalid', 'reason': key+' mismatch'})
    if isinstance(value, dict):
        for k in schema.get('required', []):
            if k not in value:
                issues.append({'path': path+'/'+k, 'kind': 'invalid', 'reason': 'missing required field'})
        properties = schema.get('properties', {})
        for k, v in value.items():
            if k in properties:
                issues += check_schema(v, properties[k], path+'/'+k)
            elif schema.get('additionalProperties') is False:
                issues.append({'path': path+'/'+k, 'kind': 'invalid', 'reason': 'additional field forbidden'})
            elif isinstance(schema.get('additionalProperties'), dict):
                issues += check_schema(v, schema['additionalProperties'], path+'/'+k)
        # Also inspect absent property schemas: unsupported keywords must be visible.
        for k, subschema in properties.items():
            if k not in value:
                issues += unsupported_schema(subschema, path+'/'+k)
    if isinstance(value, list):
        if 'items' in schema:
            for i, v in enumerate(value):
                issues += check_schema(v, schema['items'], path+'/'+str(i))
            if not value:
                issues += unsupported_schema(schema['items'], path+'/*')
        bounds = [('minItems', len(value), lambda a,b:a<b), ('maxItems', len(value), lambda a,b:a>b)]
    elif isinstance(value, str):
        bounds = [('minLength', len(value), lambda a,b:a<b), ('maxLength', len(value), lambda a,b:a>b)]
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        bounds = [('minimum', value, lambda a,b:a<b), ('maximum', value, lambda a,b:a>b)]
    else:
        bounds = []
    for k, n, fails in bounds:
        if k in schema and fails(n, schema[k]):
            issues.append({'path': path, 'kind': 'invalid', 'reason': k+' violated'})
    return issues


def unsupported_schema(schema, path):
    if isinstance(schema, bool):
        return []
    if not isinstance(schema, dict):
        return [{'path': path, 'kind': 'unsupported', 'reason': 'non-schema contract'}]
    out = [{'path': path, 'kind': 'unsupported', 'reason': 'schema keyword: '+k} for k in set(schema)-SUPPORTED]
    for k, s in schema.get('properties', {}).items():
        out += unsupported_schema(s, path+'/'+k)
    if 'items' in schema:
        out += unsupported_schema(schema['items'], path+'/*')
    if isinstance(schema.get('additionalProperties'), dict):
        out += unsupported_schema(schema['additionalProperties'], path+'/*')
    return out


def replay_answers(graph_path, answers_path, issues):
    rows = []
    try:
        graph, saved = kg.read(graph_path), kg.read(answers_path)
        kg.require(isinstance(saved, list) and saved, 'expected nonempty query results')
        seen = set()
        for answer in saved:
            spec = answer['executed_query']
            kg.require(spec['id'] not in seen, 'duplicate executed query ID')
            seen.add(spec['id'])
            fresh = queries.run(graph, spec)
            match = kg.digest(answer) == kg.digest(fresh)
            rows.append(dict(id=spec['id'], saved=answer.get('status'),
                             replayed=fresh['status'], match=match))
            if not match:
                issues.append(dict(path=str(answers_path), kind='invalid',
                                   reason=f"answer differs from final graph for {spec['id']}"))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, IndexError) as exc:
        issues.append(dict(path=str(answers_path), kind='invalid', reason=f'replay failed: {exc}'))
    return rows


def validate(case, result, artifacts=(), replay=None):
    contract = case.get('output_contract')
    if not isinstance(contract, (dict, bool)) or (isinstance(contract, dict) and not any(k in contract for k in ['type','properties','required','$schema'])):
        issues = [{'path':'$', 'kind':'unsupported', 'reason':'descriptive output_contract requires manual field/type checklist; original contract retained'}]
    else:
        issues = check_schema(result, contract)
    if result.get('case_id') != case.get('case_id') or not case.get('case_id'):
        issues.append({'path':'$/case_id','kind':'invalid','reason':'case_id missing or differs from original input'})
    checks = []
    for file in artifacts:
        p = Path(file)
        good = p.is_file() and p.stat().st_size > 0
        checks.append({'path':str(p), 'exists_nonempty':good})
        if not good:
            issues.append({'path':str(p), 'kind':'invalid', 'reason':'missing/empty declared artifact'})
    if replay is None:
        graphs = [p for p in artifacts if Path(p).name == 'graph.json']
        answers = [p for p in artifacts if Path(p).name in ('answers.json', 'queries.json')]
        if graphs and answers:
            if len(graphs) == len(answers) == 1:
                replay = (graphs[0], answers[0])
            else:
                issues.append(dict(path='$', kind='invalid', reason='ambiguous files, specify --replay'))
    if replay:
        for field, selected, names in [('graph', replay[0], ('graph.json',)),
                                       ('answers', replay[1], ('answers.json', 'queries.json'))]:
            actual = Path(selected).resolve()
            listed = [Path(p).resolve() for p in artifacts if Path(p).name in names]
            if listed and actual not in listed:
                issues.append(dict(path=str(selected), kind='invalid',
                                   reason=f'replay {field} differs from declared artifacts'))
            link = result.get(field)
            if isinstance(link, str) and link.lower().endswith('.json'):
                if actual != Path(link).resolve():
                    issues.append(dict(path='$/'+field, kind='invalid',
                                       reason=f'replay {field} differs from result link'))
    rows = replay_answers(*replay, issues) if replay else None
    return {'query_replay':rows, 'status':'passed_supported_contract_checks'  if not issues else 'needs_attention',
            'issues':issues, 'artifact_checks':checks, 'original_output_contract':contract,
            'limits':['Structural checks do not establish scientific correctness or unlisted artifact existence.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('map');p.add_argument('--mapping',required=True);p.add_argument('--out',required=True)
    p=sub.add_parser('check');p.add_argument('--replay',nargs=2,metavar=('GRAPH','ANSWERS'));p.add_argument('--case',required=True);p.add_argument('--result',required=True);p.add_argument('--artifacts',nargs='*',default=[]);p.add_argument('--out',required=True)
    p=sub.add_parser('checkpoint');p.add_argument('--case',required=True);p.add_argument('--result',required=True);p.add_argument('--out',required=True)
    args=parser.parse_args()
    if args.command=='map':
        corpus=mapped_corpus(kg.read(args.mapping));kg.write(args.out,corpus)
        print(json.dumps({'sources':len(corpus['documents']),'paragraphs':sum(len(d['paragraphs']) for d in corpus['documents'])}))
    else:
        case,result=kg.read(args.case),kg.read(args.result)
        if args.command=='checkpoint':
            # Agent supplies actual prescribed status and typed values, no guessed placeholders.
            kg.require(result.get('case_id')==case.get('case_id'),'checkpoint must retain original case_id')
            kg.write(args.out,result)
            report=validate(case,result);kg.write(str(args.out)+'.contract-check.json',report)
        else:
            report=validate(case,result,args.artifacts,args.replay);kg.write(args.out,report)
        print(json.dumps({'status':report['status'],'issues':len(report['issues'])}))
        if args.command=='check' and report['issues']:
            raise SystemExit(2)

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError,IndexError) as e:
        print(json.dumps({'status':'failed','reason':str(e)}));raise SystemExit(2)
