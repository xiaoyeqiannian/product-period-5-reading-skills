"""Self-check a result.json against the task's runtime contract.

Usage:
  python3 scripts/validate_result.py [result.json] [case.json]

Checks:
- result.json parses as a JSON object;
- case_id exists, is non-empty and is not a placeholder;
- overall content is present (answer/summary/comparison matrix/synthesis claims);
- evidence locator fields occur somewhere in the result;
- every top-level field listed by case.json's output_contract (when the
  contract declares a discoverable required field list) is present;
- obvious empty placeholder values are reported as warnings.

Exit code 0 when valid, 1 on hard contract issues.  The checker deliberately
does not require schema-specific names beyond the task statement: the contract
supplied at runtime remains the authority.
"""
import json
import re
import sys

PLACEHOLDERS = {
    'runtime-assigned', 'placeholder', 'tbd', 'todo', '<case_id>',
    'case_id', 'unknown', 'n/a', 'na', 'null', 'none', '...',
}
CONTENT_KEYS = (
    'answer', 'summary', 'executive_summary', 'conclusion', 'conclusions',
    'comparison_matrix', 'matrix', 'synthesis', 'synthesis_claims', 'findings',
    'results', 'result', 'content', 'report',
)
LOCATOR_KEYS = (
    'source_document_id', 'document_id', 'doc_id', 'source_id', 'source',
    'paragraph_id', 'paragraph', 'para_id', 'locator', 'evidence', 'citation',
    'quote',
)


def walk(value, found):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in LOCATOR_KEYS and item not in (None, '', [], {}):
                found.add(key)
            walk(item, found)
    elif isinstance(value, list):
        for item in value:
            walk(item, found)


def find_required_fields(case_obj):
    if not isinstance(case_obj, dict):
        return []
    contract = case_obj.get('output_contract')
    if not isinstance(contract, dict):
        return []
    for key in ('required_fields', 'requiredFields'):
        value = contract.get(key)
        if isinstance(value, list):
            return [str(item) for item in value if isinstance(item, (str, int))]
    fields = contract.get('fields')
    if isinstance(fields, dict):
        required = []
        for name, spec in fields.items():
            if isinstance(spec, dict) and spec.get('required') is False:
                continue
            required.append(str(name))
        return required
    if isinstance(fields, list):
        return [str(item.get('name') if isinstance(item, dict) else item)
                for item in fields if item]
    return []


def validate(result, case_obj=None):
    issues = []
    warnings = []
    if not isinstance(result, dict):
        return {'valid': False, 'issues': ['result must be a JSON object'], 'warnings': []}

    case_id = result.get('case_id')
    if not isinstance(case_id, str) or not case_id.strip():
        issues.append('missing case_id')
    elif case_id.strip().casefold() in PLACEHOLDERS:
        issues.append('placeholder case_id')

    keys = set(result)
    if not any(key in keys for key in CONTENT_KEYS):
        issues.append('no main result field found')
    else:
        if all(result.get(key) in (None, '', [], {}) for key in keys & set(CONTENT_KEYS)):
            issues.append('main result fields are empty')

    locators = set()
    walk(result, locators)
    if not locators:
        issues.append('no evidence locator fields found')
    if 'source_document_id' not in locators and 'document_id' not in locators and 'doc_id' not in locators:
        warnings.append('source_document_id field not observed')
    if 'paragraph_id' not in locators and 'paragraph' not in locators and 'para_id' not in locators:
        warnings.append('paragraph_id field not observed')

    for key in find_required_fields(case_obj):
        if key not in result:
            issues.append('missing contract field ' + key)

    if not isinstance(result.get('status'), str) or not result.get('status', '').strip():
        warnings.append('status field missing or empty')

    def scan(value, path=''):
        if isinstance(value, dict):
            for key, item in value.items():
                scan(item, f'{path}.{key}' if path else str(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                scan(item, f'{path}[{index}]')
        elif isinstance(value, str):
            text = value.strip().casefold()
            if text in PLACEHOLDERS:
                warnings.append('placeholder value at ' + (path or 'root'))
    scan(result)
    return {'valid': not issues, 'issues': issues, 'warnings': warnings,
            'case_id': case_id if isinstance(case_id, str) else None,
            'top_level_keys': sorted(keys)}


if __name__ == '__main__':
    if len(sys.argv) < 2:
        result = json.load(sys.stdin)
        case_obj = None
    else:
        with open(sys.argv[1], encoding='utf-8') as handle:
            result = json.load(handle)
        case_obj = None
        if len(sys.argv) > 2:
            with open(sys.argv[2], encoding='utf-8') as handle:
                case_obj = json.load(handle)
    report = validate(result, case_obj)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report['valid'] else 1)
