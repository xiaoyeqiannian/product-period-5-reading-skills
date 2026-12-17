"""Check a synthesis claim against an independently extracted evidence register.

Input JSON (stdin):
  {"claim": {"text": str, "group_reason": str,
             "evidence": [{"ref": "doc/paragraph", "quote": str,
                           "role": "support|counter|missing|uncertain",
                           "study": optional, "record_index": optional}],
             "disputed": [["doc/para", "doc/para"], ...]},
   "register": {"doc/paragraph": {"study": str|null, "endpoint": str|null,
                                  "value": number|string|null,
                                  "role": str, "population": optional}},
   "documents": {"doc": {"paragraph": "original text"}},
   "inventory": ["doc", ...]            # optional but recommended
  }

A register value may be a list for multiple independent studies in one
paragraph; then evidence items should carry `study` or `record_index` and the
discrepancy keys are `doc/para#study` (documented in references/usage.md).
The audit checks structure and arithmetic; it cannot verify semantics, study
identity extraction or population fit by itself.
"""
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from itertools import combinations

ALLOWED_ROLES = {'support', 'counter', 'missing', 'uncertain'}
UNKNOWN = {'', 'unknown', 'unclear', 'unreported', 'not_reported', 'not-repor',
           'notreported', 'n/a', 'na', 'none', 'null', '?', '未知', '未报告', '不明'}
TOL = Decimal('1e-12')
ENDPOINT_ALIASES = {
    'itt': 'itt', 'intention to treat': 'itt', 'intention to treat analysis': 'itt',
    'intention-to-treat': 'itt', 'intent to treat': 'itt', '意向性治疗': 'itt',
    '意向性治疗分析': 'itt', '意向治疗': 'itt', '意向治疗分析': 'itt', 'itt分析': 'itt',
    'pp': 'pp', 'per protocol': 'pp', 'per-protocol': 'pp',
    'per protocol analysis': 'pp', '符合方案集': 'pp', '符合方案分析': 'pp',
}


def split_ref(ref):
    if not isinstance(ref, str) or '/' not in ref:
        return None, None
    doc, para = ref.split('/', 1)
    return (doc, para) if doc and para else (None, None)


def is_known(value):
    if value is None:
        return False
    if isinstance(value, bool):
        return False
    text = str(value).strip()
    return bool(text) and text.casefold() not in UNKNOWN


def canon(value):
    return ' '.join(str(value).strip().casefold()
                    .replace('-', ' ').replace('_', ' ').replace('/', ' ').split())


def norm_endpoint(value):
    key = canon(value)
    return ENDPOINT_ALIASES.get(key, key)


def as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def close(a, b):
    if a == b:
        return True
    scale = max(Decimal(1), abs(a), abs(b))
    return abs(a - b) <= TOL * scale


def direction(value):
    if not isinstance(value, str) or not value.strip():
        return None
    s = canon(value)
    if any(token in s for token in ('improved', 'improve', 'increase', 'increased',
                                    'higher', 'greater', '升高', '提高', '改善', '上升')):
        return 'increase'
    if any(token in s for token in ('worsened', 'worsen', 'decrease', 'decreased',
                                    'lower', 'reduced', 'reduction', '降低', '下降', '恶化')):
        return 'decrease'
    if any(token in s for token in ('no change', 'no difference', 'unchanged',
                                    'similar', '无变化', '无差异', '无显著差异')):
        return 'none'
    return None


def values_conflict(a, b):
    if a is None or b is None:
        return False
    na, nb = as_number(a), as_number(b)
    if na is not None and nb is not None:
        return not close(na, nb)
    if na is not None or nb is not None:
        return False
    da, db = direction(a), direction(b)
    return bool(da and db and da != db)


def same_study(a, b):
    if not is_known(a) or not is_known(b):
        return False
    return canon(a) == canon(b)


def same_endpoint(a, b):
    if not is_known(a) or not is_known(b):
        return False
    return norm_endpoint(a) == norm_endpoint(b)


def quote_ok(source, quote):
    if not isinstance(source, str) or not isinstance(quote, str) or not quote.strip():
        return False
    if quote not in source:
        return False
    start = 0
    while True:
        index = source.find(quote, start)
        if index < 0:
            return False
        before = source[index - 1] if index > 0 else ''
        stripped_sign = (bool(before) and before in '+-' and quote[0] not in '+-'
                         and any(ch.isdigit() for ch in quote))
        if not stripped_sign:
            return True
        start = index + 1


def population_ok(record, quote, item):
    pop = record.get('population')
    if not is_known(pop):
        return True
    q = canon(quote) if isinstance(quote, str) else ''
    p = canon(pop)
    if p in q:
        return True
    tokens = [token for token in re.findall(r'[a-z0-9]+', p) if token not in {'and', 'or', 'the'}]
    return bool(tokens) and all(token in q for token in tokens)


def audit(x):
    issues = []
    warnings = []
    claim = x.get('claim') if isinstance(x.get('claim'), dict) else {}
    if not str(claim.get('text', '')).strip() or not str(claim.get('group_reason', '')).strip():
        issues.append('scope')

    documents = x.get('documents')
    if not isinstance(documents, dict):
        documents = {}
        issues.append('inventory')
    raw_register = x.get('register')
    if not isinstance(raw_register, dict):
        raw_register = {}

    records = []
    by_ref = {}
    for ref, value in raw_register.items():
        doc, para = split_ref(ref)
        entries = value if isinstance(value, list) else [value]
        if not entries:
            issues.append('unexpected or duplicate ' + str(ref))
        multi = len(entries) > 1
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                issues.append('unexpected or duplicate ' + str(ref))
                continue
            record = dict(entry)
            record.update({'ref': ref, 'doc': doc, 'para': para,
                           'index': index, 'multi': multi})
            records.append(record)
            by_ref.setdefault(ref, []).append(record)

    used = {}
    for record in records:
        if not record['multi']:
            base = record['ref']
        else:
            tag = str(record.get('study')).strip() if is_known(record.get('study')) else str(record['index'])
            base = record['ref'] + '#' + tag
        display = base
        suffix = 1
        while display in used:
            suffix += 1
            display = f'{base}~{suffix}'
        used[display] = record
        record['id'] = len(used)
        record['display'] = display

    seen = set()
    evidence = claim.get('evidence')
    if not isinstance(evidence, list):
        evidence = []
        issues.append('scope')
    for item in evidence:
        if not isinstance(item, dict):
            issues.append('unexpected or duplicate ')
            continue
        ref = item.get('ref')
        if not isinstance(ref, str) or ref not in by_ref:
            issues.append('unexpected or duplicate ' + str(ref))
            continue
        candidates = by_ref[ref]
        target = None
        if isinstance(item.get('record'), str) and item['record'] in used:
            target = used[item['record']]
        elif type(item.get('record_index')) is int:
            for candidate in candidates:
                if candidate['index'] == item['record_index']:
                    target = candidate
                    break
        elif 'study' in item and len(candidates) > 1:
            matches = [c for c in candidates if same_study(c.get('study'), item.get('study'))]
            if len(matches) == 1:
                target = matches[0]
        elif len(candidates) == 1:
            target = candidates[0]
        if target is None:
            issues.append('unexpected or duplicate ' + ref)
            continue
        if target['id'] in seen:
            issues.append('unexpected or duplicate ' + target['display'])
            continue
        seen.add(target['id'])
        item_role = item.get('role')
        reg_role = target.get('role')
        if (not isinstance(item_role, str) or item_role not in ALLOWED_ROLES
                or not isinstance(reg_role, str) or reg_role not in ALLOWED_ROLES
                or item_role != reg_role):
            issues.append('role ' + target['display'])
        doc, para = target['doc'], target['para']
        source = documents.get(doc, {}).get(para, '') if isinstance(documents.get(doc), dict) else ''
        quote = item.get('quote')
        if not quote_ok(source, quote):
            issues.append('quote ' + target['display'])
        if not population_ok(target, quote, item):
            issues.append('population ' + target['display'])

    for record in records:
        if record['id'] not in seen:
            issues.append('omitted ' + record['display'])

    expected = set()
    for left, right in combinations(records, 2):
        if (same_study(left.get('study'), right.get('study'))
                and same_endpoint(left.get('endpoint'), right.get('endpoint'))
                and values_conflict(left.get('value'), right.get('value'))):
            expected.add(tuple(sorted([left['display'], right['display']])))

    disputed = claim.get('disputed', [])
    if not isinstance(disputed, list):
        issues.append('discrepancies')
        disputed = []
    actual = set()
    for pair in disputed:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
            issues.append('discrepancies')
            continue
        keys = []
        for value in pair:
            if value in used:
                keys.append(value)
            elif value in by_ref and len(by_ref[value]) == 1:
                keys.append(by_ref[value][0]['display'])
            else:
                keys.append(value)
        if keys[0] == keys[1] or keys[0] not in used or keys[1] not in used:
            issues.append('discrepancies')
            continue
        key = tuple(sorted(keys))
        if key in actual:
            issues.append('duplicate discrepancies')
        else:
            actual.add(key)
    if actual != expected:
        issues.append('discrepancies')

    inventory = x.get('inventory')
    if inventory is None:
        warnings.append('inventory not supplied; pass the full original document list')
    elif (not isinstance(inventory, list)
          or not all(isinstance(doc, str) for doc in inventory)
          or set(inventory) != set(documents)):
        issues.append('inventory')
    ledger_docs = {record['doc'] for record in records if record['doc']}
    if not records or set(documents) != ledger_docs:
        issues.append('inventory')

    unique = []
    for issue in issues:
        if issue not in unique:
            unique.append(issue)
    return dict(valid=not unique, issues=unique, warnings=warnings)


if __name__ == '__main__':
    print(json.dumps(audit(json.load(sys.stdin)), ensure_ascii=False))
