"""Resolve report/study/arm counts and known study overlaps.

Input JSON (stdin):
  {"rows": [[document, study, {"arm": n, ...}], ...],
   "disjoint": true|false|null,
   "overlaps": [{"studies": ["S1", "S2"], "count": n}, ...]   # optional
  }

`rows` keeps every report so repeated reports and conflicting denominators are
preserved.  A repeated arm with the same count is counted once.  `people` is
only computed when every arm is resolved, repeated reports are consistent and
the relationship between distinct studies is known: either `disjoint=true`
(no overlap) or complete intersection counts via `overlaps` (for every subset
of two or more studies; inclusion-exclusion).  Missing or conflicting data
returns `people=null`, never zero.
"""
import json
import re
import sys
from itertools import combinations


def _parse_overlaps(raw, study_ids, totals):
    issues = []
    table = {}
    if raw is None:
        return None, issues
    items = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            names = [part.strip() for part in re.split(r'[|,;+]', str(key)) if part.strip()]
            count = value.get('count') if isinstance(value, dict) else value
            items.append({'studies': names, 'count': count})
    elif isinstance(raw, list):
        items = raw
    else:
        return None, ['overlap_invalid']
    known = set(study_ids)
    for item in items:
        if not isinstance(item, dict):
            issues.append('overlap_invalid')
            continue
        names = item.get('studies')
        count = item.get('count')
        if not isinstance(names, list) or len(names) < 2:
            issues.append('overlap_invalid')
            continue
        names = [str(name) for name in names]
        if len(set(names)) != len(names) or any(name not in known for name in names):
            issues.append('overlap_invalid')
            continue
        if type(count) is not int or count < 0:
            issues.append('overlap_invalid')
            continue
        key = frozenset(names)
        if key in table and table[key] != count:
            issues.append('overlap_conflict')
        table[key] = count
        for name in names:
            if count > totals[name]:
                issues.append('overlap_conflict')
    for key, count in table.items():
        for size in range(2, len(key)):
            for subset in combinations(sorted(key), size):
                sub = table.get(frozenset(subset))
                if sub is not None and count > sub:
                    issues.append('overlap_conflict')
    return table, issues


def count(data):
    rows = data.get('rows')
    if not isinstance(rows, list) or not rows:
        raise ValueError('empty inventory')
    groups = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError('row must be [document, study, {arm: count}]')
        doc, study, arms = row
        if not doc or not study or not isinstance(arms, dict) or not arms:
            raise ValueError('resolve report, study and arm identities first')
        for arm, n in arms.items():
            if not arm or (n is not None and (type(n) is not int or n < 0)):
                raise ValueError('invalid arm or count')
            groups.setdefault((str(study), str(arm)), []).append([doc, n])

    ledger = []
    issues = []
    for (study, arm), sources in groups.items():
        sizes = {n for _, n in sources}
        if len(sizes - {None}) > 1:
            status, n = 'conflict', None
        elif None in sizes:
            status, n = 'missing', None
        elif len(sources) > 1:
            status, n = 'shared_or_repeated', sources[0][1]
        else:
            status, n = 'unique', sources[0][1]
        ledger.append(dict(study=study, arm=arm, sources=sources, status=status, n=n))
        if n is None:
            issues.append(status)

    study_ids = sorted({study for study, _ in groups})
    totals = {}
    for study in study_ids:
        arms = [g for g in ledger if g['study'] == study]
        if any(g['n'] is None for g in arms):
            totals[study] = None
        else:
            totals[study] = sum(g['n'] for g in arms)

    disjoint = data.get('disjoint')
    overlaps = data.get('overlaps')
    table = None
    overlap_issues = []
    if overlaps is not None:
        table, overlap_issues = _parse_overlaps(overlaps, study_ids, {
            study: (totals[study] if totals[study] is not None else 0) for study in study_ids
        })
        issues.extend(overlap_issues)
        if disjoint is True and any(value != 0 for value in (table or {}).values()):
            issues.append('disjoint_conflict')
    elif disjoint is not True and len(study_ids) > 1:
        issues.append('overlap_unknown')

    people = None
    if not issues and all(totals[s] is not None for s in study_ids):
        if len(study_ids) == 1:
            people = totals[study_ids[0]]
        else:
            total = 0
            complete = True
            for size in range(1, len(study_ids) + 1):
                sign = 1 if size % 2 == 1 else -1
                for combo in combinations(study_ids, size):
                    if size == 1:
                        value = totals[combo[0]]
                    else:
                        key = frozenset(combo)
                        value = (table or {}).get(key)
                        if value is None:
                            if disjoint is True:
                                value = 0
                            else:
                                complete = False
                                break
                    total += sign * value
                if not complete:
                    break
            if complete and total < 0:
                issues.append('overlap_conflict')
            elif complete:
                people = total
            else:
                issues.append('overlap_incomplete')

    return dict(
        documents=len({row[0] for row in rows}),
        studies=len(study_ids),
        comparisons=rows,
        groups=ledger,
        issues=issues,
        people=people,
    )


if __name__ == '__main__':
    print(json.dumps(count(json.load(sys.stdin)), ensure_ascii=False))
