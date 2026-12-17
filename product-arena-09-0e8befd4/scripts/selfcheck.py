#!/usr/bin/env python3
"""Reproducible positive and negative checks for the local helper implementation.

Synthetic material only. This proves deterministic interface invariants, not
scientific validity, platform performance or an official score.
"""
import copy
import json
import re
import sys
import tempfile
from pathlib import Path

from nanopub import (VERSION, canonical, digest, export_files, export_trig, extract,
                     locate, select_match, validate, write_json)

SOURCE_TEXT = ('TITLE: Synthetic self-check fixture — not a real paper or official case.\n'
               'Search: exposure A reduced marker B by 5% at day 7.\n'
               'The synthetic authors hypothesized that exposure A might affect marker C;\n'
               'marker C was not measured.\n')


def build_fixture(directory):
    source_file = directory / 'synthetic.txt'
    source_file.write_text(SOURCE_TEXT, encoding='utf-8')
    s = extract(source_file)
    s['metadata'].update(title='Synthetic self-check fixture', version='selfcheck-v1')
    index = {'schema_version': '1.0', 'sources': [s]}

    def evidence(quote, role='support', explanation=None):
        matches = locate(index, quote)['matches']
        assert len(matches) == 1
        item = {**matches[0], 'role': role}
        if explanation:
            item['explanation'] = explanation
        return item

    result_quote = 'Search: exposure A reduced marker B by 5% at day 7.'
    hypothesis_quote = ('The synthetic authors hypothesized that exposure A might affect marker C;\n'
                        'marker C was not measured.')
    c1 = {'claim_id': 'check-c1',
          'assertion': 'In the synthetic fixture, exposure A reduced marker B by 5% at day 7.',
          'subject': {'label': 'exposure A', 'identifier': None},
          'predicate': 'decreases', 'object': {'label': '5%', 'identifier': None},
          'polarity': 'affirmative', 'epistemic_status': 'observed',
          'qualifiers': {'time': 'day 7', 'example_only': True},
          'review_status': 'supported',
          'evidence': [evidence(result_quote, explanation='States the exposure, outcome, direction, size and time.')],
          'entailment': 'The result line directly states the reduction and its time.',
          'confidence': {'level': 'high', 'basis': ['One unambiguous synthetic result line.']},
          'review_notes': []}
    c2 = {'claim_id': 'check-c2',
          'assertion': 'The synthetic authors hypothesized that exposure A might affect marker C; marker C was not measured.',
          'subject': {'label': 'exposure A', 'identifier': None},
          'predicate': 'other', 'predicate_label': 'hypothesized effect',
          'object': {'label': 'marker C', 'identifier': None},
          'polarity': 'uncertain', 'epistemic_status': 'hypothesized',
          'qualifiers': {'measurement_status': 'not measured', 'example_only': True},
          'review_status': 'supported',
          'evidence': [evidence(hypothesis_quote, explanation='Reports the hypothesis and the explicit lack of measurement.')],
          'entailment': 'Supports that the hypothesis was stated, not that the effect is true.',
          'confidence': {'level': 'high', 'basis': ['Hypothesis and missing measurement are explicit.']},
          'review_notes': []}
    record = {'schema_version': '1.0', 'case_id': 'SYNTHETIC-SELFCHECK', 'status': 'success',
              'sources': [s], 'claims': [c1, c2],
              'uncertainty': ['Synthetic fixture has no real authors, year or DOI.'],
              'coverage': {'requested_scope': 'Two synthetic statements',
                           'reviewed_scope': 'Entire synthetic fixture', 'omissions': []},
              'change_records': [{'action': 'extract', 'reason': 'Self-check fixture.'}]}
    return index, record, source_file


def main():
    checks = []

    def check(name, condition, detail=''):
        checks.append({'name': name, 'ok': bool(condition), 'detail': detail})

    def expect_invalid(name, record, needle, verify_files=False):
        report = validate(record, verify_files=verify_files)
        ok = (not report['valid']) and any(needle in e for e in report['errors'])
        check(name, ok, '; '.join(report['errors'])[:300])

    def expect_warning(name, record, needle):
        report = validate(record)
        ok = report['valid'] and any(needle in w for w in report['warnings'])
        check(name, ok, '; '.join(report['warnings'])[:300])

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        index, record, source_file = build_fixture(tmp)
        report = validate(record, verify_files=True)
        check('positive-record-valid', report['valid'], '; '.join(report['errors'])[:300])
        check('positive-no-errors', len(report['errors']) == 0)
        check('positive-no-multi-span-warning', not any('multiple evidence spans' in w for w in report['warnings']))

        # locate options and explicit selection over ambiguous matches
        selected = locate(index, 'exposure A', role='context', medium='ocr')
        check('locate-role-medium-options', selected['match_count'] >= 1
              and selected['matches'][0]['role'] == 'context' and selected['matches'][0]['medium'] == 'ocr')
        duplicate_quote = 'exposure A'
        amb = locate(index, duplicate_quote)
        check('locate-reports-ambiguity', amb['ambiguous'] and amb['match_count'] >= 2)
        chosen = select_match(amb, 2, 'second occurrence selected for the fixture')
        check('select-chosen-rejected-reason', chosen['chosen']['start'] == amb['matches'][1]['start']
              and len(chosen['rejected']) == amb['match_count'] - 1
              and chosen['selection_reason'] == 'second occurrence selected for the fixture')
        bad_select = False
        try:
            select_match(amb, 0, 'out of range')
        except ValueError:
            bad_select = True
        check('select-rejects-out-of-range', bad_select)

        # deterministic negative mutations from the valid record
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['line_start'] = 1
        expect_invalid('wrong-line-start-detected', mutated, 'line_start/line_end do not match page offsets')
        mutated = copy.deepcopy(record); mutated['claims'][1]['evidence'][0]['line_end'] = 3
        expect_invalid('cross-line-end-detected', mutated, 'line_start/line_end do not match page offsets')
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['quote'] = 'Search: exposure A increased marker B by 5% at day 7.'
        expect_invalid('quote-tamper-detected', mutated, 'quote does not equal indexed source at offsets')
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['role'] = 'context'
        expect_invalid('missing-support-role-detected', mutated, 'missing evidence role for supported')
        mutated = copy.deepcopy(record)
        contradiction = copy.deepcopy(mutated['claims'][0]['evidence'][0]); contradiction['role'] = 'contradiction'
        mutated['claims'][0]['evidence'].append(contradiction)
        expect_invalid('supported-with-contradiction-detected', mutated, 'unresolved contradiction cannot be marked supported')
        mutated = copy.deepcopy(record); mutated['claims'][0]['review_status'] = 'conflicting'
        expect_invalid('conflicting-without-contradiction-detected', mutated, 'missing evidence role for conflicting')
        mutated = copy.deepcopy(record)
        contradiction = copy.deepcopy(mutated['claims'][0]['evidence'][0]); contradiction['role'] = 'contradiction'
        mutated['claims'][0]['evidence'].append(contradiction)
        mutated['claims'][0]['review_status'] = 'contradicted'; mutated['claims'][0]['review_notes'] = []
        expect_invalid('contradicted-with-support-needs-note', mutated, 'requires review_notes')
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['medium'] = 'photo'
        expect_invalid('invalid-medium-detected', mutated, 'invalid medium')
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['end'] = len(SOURCE_TEXT) + 10
        expect_invalid('invalid-offsets-detected', mutated, 'invalid offsets')
        mutated = copy.deepcopy(record); mutated['claims'][0]['evidence'][0]['prefix'] = 'WRONG PREFIX'
        expect_invalid('wrong-prefix-detected', mutated, 'incorrect prefix')
        mutated = copy.deepcopy(record)
        mutated['sources'][0]['metadata']['derivation'] = {'kind': 'ocr', 'method': 'synthetic OCR transcription'}
        expect_warning('ocr-medium-warning', mutated, 'mentions OCR/transcription')
        mutated = copy.deepcopy(record)
        extra = copy.deepcopy(mutated['claims'][0]['evidence'][0]); extra.pop('explanation', None)
        mutated['claims'][0]['evidence'].append(extra)
        expect_warning('multi-span-explanation-warning', mutated, 'multiple evidence spans')
        mutated = copy.deepcopy(record)
        mutated['claims'].append({'claim_id': 'check-c3', 'assertion': 'Marker D was not reported.',
                                  'subject': {'label': 'marker D', 'identifier': None},
                                  'predicate': 'measured_as', 'object': {'label': 'unreported', 'identifier': None},
                                  'polarity': 'uncertain', 'epistemic_status': 'observed', 'qualifiers': {},
                                  'review_status': 'not_reported', 'evidence': [],
                                  'entailment': 'No statement about marker D was found in the bounded search.',
                                  'confidence': {'level': 'low', 'basis': ['Bounded full-text search found no mention.']},
                                  'review_notes': ['Searched the full synthetic text for marker D; no mention.']})
        expect_warning('not-reported-source-trace-warning', mutated, 'review_notes do not name any inspected source_id')

        # file hash verification on an isolated copy
        isolated = tmp / 'isolated'; isolated.mkdir()
        index2, record2, source2 = build_fixture(isolated)
        source2.write_text(SOURCE_TEXT + 'tampered\n', encoding='utf-8')
        expect_invalid('changed-file-detected', record2, 'source file changed since indexing', verify_files=True)

        # exports: JSONL + summary carry record-level review scope; TriG carries review status
        out = tmp / 'out'
        result = export_files(record, out)
        row = json.loads((out / 'claims.jsonl').read_text(encoding='utf-8').splitlines()[0])
        summary = json.loads((out / 'record-summary.json').read_text(encoding='utf-8'))
        trig = (out / 'nanopublications.trig').read_text(encoding='utf-8')
        check('jsonl-carries-record-scope', row['record_status'] == 'success'
              and row['coverage']['reviewed_scope'] == 'Entire synthetic fixture'
              and row['uncertainty'] and row['change_records'])
        check('record-summary-exported', summary['case_id'] == 'SYNTHETIC-SELFCHECK'
              and summary['claim_ids'] == ['check-c1', 'check-c2']
              and summary['source_hashes'][record['sources'][0]['source_id']] == record['sources'][0]['sha256'])
        check('trig-carries-record-scope', 'ne:runStatus' in trig and 'ne:coverage' in trig
              and 'ne:uncertainty' in trig and 'ne:changeRecords' in trig)
        check('export-file-list', len(result['files']) == 3 and result['claims'] == 2)

        # IRI stability: content graph stable across time; publication identity changes with created_at
        t1, t2 = '2026-01-01T00:00:00+00:00', '2026-01-02T00:00:00+00:00'
        trig_a, trig_b, trig_c = export_trig(record, t1), export_trig(record, t1), export_trig(record, t2)
        assertion_a = set(re.findall(r'urn:np:[0-9a-f]{64}:assertion', trig_a))
        assertion_c = set(re.findall(r'urn:np:[0-9a-f]{64}:assertion', trig_c))
        head_a = set(re.findall(r'urn:np:[0-9a-f]{64}:head', trig_a))
        head_c = set(re.findall(r'urn:np:[0-9a-f]{64}:head', trig_c))
        check('export-deterministic-same-time', trig_a == trig_b)
        check('content-iri-stable-across-time', bool(assertion_a) and assertion_a == assertion_c)
        check('publication-iri-changes-with-time', bool(head_a) and head_a.isdisjoint(head_c))
        bad_export = False
        invalid = copy.deepcopy(record); invalid['claims'][0]['evidence'][0]['line_start'] = 1
        try:
            export_trig(invalid, t1)
        except ValueError:
            bad_export = True
        check('export-refuses-invalid-record', bad_export)

    failed = [c for c in checks if not c['ok']]
    print(json.dumps({'helper_version': VERSION, 'passed': len(checks) - len(failed),
                      'failed': len(failed), 'checks': checks}, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
