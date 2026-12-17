#!/usr/bin/env python3
"""Generate an explicitly synthetic two-claim interface demonstration locally."""
import argparse
from pathlib import Path
from nanopub import extract, locate, write_json, validate, export_files


def demo(directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    source_file = directory / 'synthetic-source.txt'
    text = ('SYNTHETIC INTERFACE EXAMPLE. Not a real paper or official case.\n\n'
            'In an illustrative observational sample of 40 seedlings, exposure A was associated '
            'with higher leaf count after 7 days.\n\n'
            'This observational comparison does not establish causation.\n\n'
            'The authors hypothesized that exposure A might increase root length; root length was not measured.\n')
    source_file.write_text(text, encoding='utf-8')
    s = extract(source_file)
    s['metadata'].update(title='Synthetic seedling interface example', version='demo-v1')
    index = {'schema_version': '1.0', 'sources': [s]}
    def evidence(quote, role='support', explanation=None):
        matches = locate(index, quote)['matches']
        assert len(matches) == 1
        item = {**matches[0], 'role': role}
        if explanation:
            item['explanation'] = explanation
        return item
    c1 = {'claim_id': 'demo-c1',
          'assertion': 'In the illustrative observational sample of 40 seedlings, exposure A was associated with higher leaf count after 7 days.',
          'subject': {'label': 'exposure A', 'identifier': None},
          'predicate': 'associated_with', 'object': {'label': 'higher leaf count', 'identifier': None},
          'polarity': 'affirmative', 'epistemic_status': 'observed',
          'qualifiers': {'population': '40 seedlings', 'time': '7 days', 'design': 'observational', 'example_only': True},
          'review_status': 'supported',
          'evidence': [evidence('In an illustrative observational sample of 40 seedlings, exposure A was associated with higher leaf count after 7 days.',
                                explanation='Supplies the sample, exposure, outcome, direction and time.'),
                       evidence('This observational comparison does not establish causation.', 'context',
                                explanation='Limits interpretation to association; it does not negate the reported association.')],
          'entailment': 'The synthetic text explicitly reports an association for this sample and time; it does not report causality.',
          'confidence': {'level': 'high', 'basis': ['Direct unambiguous synthetic text; all stated conditions retained.']},
          'review_notes': ['No causal interpretation; this is an interface example only.']}
    c2 = {'claim_id': 'demo-c2',
          'assertion': 'The synthetic authors hypothesized that exposure A might increase root length; this was not tested.',
          'subject': {'label': 'exposure A', 'identifier': None},
          'predicate': 'increases', 'object': {'label': 'root length', 'identifier': None},
          'polarity': 'uncertain', 'epistemic_status': 'hypothesized',
          'qualifiers': {'measurement_status': 'not measured', 'example_only': True},
          'review_status': 'supported',
          'evidence': [evidence('The authors hypothesized that exposure A might increase root length; root length was not measured.',
                                explanation='Reports both the hypothesis and the explicit lack of measurement.')],
          'entailment': 'Supports the existence of a stated hypothesis, not the truth of the proposed effect.',
          'confidence': {'level': 'high', 'basis': ['The hypothesis and lack of measurement are explicit.']},
          'review_notes': ['High confidence refers to faithful extraction of the hypothesis, not its scientific truth.']}
    record = {'schema_version': '1.0', 'case_id': 'SYNTHETIC-INTERFACE-DEMO', 'status': 'success',
              'sources': [s], 'claims': [c1, c2],
              'uncertainty': ['Synthetic example has no real author, publication year or DOI; those fields remain unknown.'],
              'coverage': {'requested_scope': 'Two demonstration statements from the synthetic input',
                           'reviewed_scope': 'Entire synthetic input', 'omissions': []},
              'change_records': [{'action': 'extract', 'reason': 'Demonstrate observational versus hypothetical claim representation.'}]}
    write_json(directory / 'index.json', index)
    write_json(directory / 'claims.json', record)
    report = validate(record, verify_files=True)
    write_json(directory / 'validation.json', report)
    if not report['valid']:
        raise ValueError(report['errors'])
    export_files(record, directory)
    return record


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out-dir', required=True)
    args = p.parse_args()
    demo(args.out_dir)
    print('Synthetic interface demo written and structurally validated: ' + str(Path(args.out_dir).resolve()))
