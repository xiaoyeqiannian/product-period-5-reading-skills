"""Resolve explicit or implicit HTML header associations in one supplied HTML table."""
import argparse
import json
import re
from html.parser import HTMLParser
from pathlib import Path


SPAN = re.compile(r'\s*([1-9][0-9]*)\s*')
STRUCTURAL = ('table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td')


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.cells = []
        self.active = None
        self.tables = 0
        self.inside = False
        self.any_headers_attr = False
        self.tokens = []

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.tables += 1
            self.inside = True
        if not self.inside:
            return
        attrs = dict(attrs)
        cell = [tag, (attrs.get('headers') or '').split(), []]
        if tag in ('th', 'td') and 'headers' in attrs:
            self.any_headers_attr = True
        if attrs.get('id'):
            key = attrs['id']
            self.ids[key] = None if key in self.ids else cell
        if tag in ('th', 'td'):
            if self.active:
                raise ValueError('unclosed cell')
            self.active = cell
            if tag == 'td':
                self.cells.append(cell)
        if tag in STRUCTURAL:
            self.tokens.append(('start', tag, attrs, cell))

    def handle_data(self, data):
        if self.active:
            self.active[2].append(data)

    def handle_endtag(self, tag):
        if tag in ('th', 'td'):
            if not self.active or tag != self.active[0]:
                raise ValueError('invalid cell boundary')
            self.active = None
        if tag == 'table':
            self.inside = False
        if tag in STRUCTURAL:
            self.tokens.append(('end', tag, None, None))

    def resolve(self, refs):
        path = []
        seen = set()

        def visit(key, ancestors):
            node = self.ids.get(key)
            if not node or node[0] != 'th' or key in ancestors:
                raise ValueError('invalid header reference ' + key)
            if key in seen:
                return
            label = ''.join(node[2]).strip()
            if not label:
                raise ValueError('empty header ' + key)
            for parent in node[1]:
                visit(parent, ancestors | {key})
            seen.add(key)
            path.append(dict(id=key, label=label))

        if not refs:
            raise ValueError('no explicit headers')
        for ref in refs:
            visit(ref, set())
        return path


def parse_span(attrs, name):
    raw = attrs.get(name, '1')
    if not isinstance(raw, str):
        raise ValueError('invalid ' + name)
    match = SPAN.fullmatch(raw)
    if not match:
        raise ValueError('invalid ' + name)
    return int(match.group(1))


def classify_th(attrs, section):
    if 'scope' in attrs:
        raw = attrs.get('scope')
        if not isinstance(raw, str):
            raise ValueError('invalid scope')
        value = raw.strip().lower()
        if value in ('col', 'colgroup'):
            return 'col'
        if value in ('row', 'rowgroup'):
            return 'row'
        raise ValueError('invalid scope')
    return 'col' if section == 'thead' else 'row'


def implicit_rows(tokens):
    rows, section, row = [], None, None
    table_open = False
    table_count = 0
    for kind, tag, attrs, cell in tokens:
        if kind == 'start':
            if tag == 'table':
                if table_open:
                    raise ValueError('nested table')
                table_count += 1
                table_open = True
                section, row = None, None
            elif tag in ('thead', 'tbody', 'tfoot'):
                if not table_open or section is not None or row is not None:
                    raise ValueError('invalid section structure')
                section = tag
            elif tag == 'tr':
                if not table_open or row is not None:
                    raise ValueError('invalid row structure')
                row = dict(section=section, cells=[])
            elif tag in ('th', 'td'):
                if not table_open or row is None:
                    raise ValueError('cell outside row')
                row['cells'].append(dict(tag=tag, attrs=attrs, cell=cell))
        else:
            if tag == 'table':
                if not table_open or row is not None or section is not None:
                    raise ValueError('invalid table boundary')
                table_open = False
            elif tag in ('thead', 'tbody', 'tfoot'):
                if tag != section or row is not None:
                    raise ValueError('invalid section boundary')
                section = None
            elif tag == 'tr':
                if row is None:
                    raise ValueError('invalid row boundary')
                rows.append(row)
                row = None
    if table_count != 1 or table_open or section is not None or row is not None:
        raise ValueError('incomplete table structure')
    if not rows:
        raise ValueError('table has no rows')
    return rows


def extract_implicit(tokens):
    rows = implicit_rows(tokens)
    grid = {}
    placed = []
    total_rows = len(rows)
    for r, row in enumerate(rows):
        c = 0
        for entry in row['cells']:
            while (r, c) in grid:
                c += 1
            rowspan = parse_span(entry['attrs'], 'rowspan')
            colspan = parse_span(entry['attrs'], 'colspan')
            if r + rowspan > total_rows:
                raise ValueError('rowspan out of bounds')
            label = ''.join(entry['cell'][2]).strip()
            kind = None
            if entry['tag'] == 'th':
                kind = classify_th(entry['attrs'], row['section'])
            info = dict(tag=entry['tag'], id=f'h{r}-{c}', row=r, col=c,
                        rowspan=rowspan, colspan=colspan, label=label,
                        kind=kind, cell=entry['cell'])
            for rr in range(r, r + rowspan):
                for cc in range(c, c + colspan):
                    if (rr, cc) in grid:
                        raise ValueError('overlapping span')
                    grid[(rr, cc)] = info
            placed.append(info)
            c += colspan
    if not grid:
        raise ValueError('empty table grid')
    total_cols = max(cc for _, cc in grid) + 1
    for r in range(total_rows):
        columns = {cc for (rr, cc) in grid if rr == r}
        if columns != set(range(total_cols)):
            raise ValueError('non_rectangular table')
    td_infos = [info for info in placed if info['tag'] == 'td']
    th_infos = [info for info in placed if info['tag'] == 'th']
    if not td_infos:
        raise ValueError('no td cells')
    if not th_infos:
        raise ValueError('no th header cells')
    col_headers = sorted((h for h in th_infos if h['kind'] == 'col'),
                         key=lambda h: (h['row'], h['col']))
    row_headers = sorted((h for h in th_infos if h['kind'] == 'row'),
                         key=lambda h: (h['col'], h['row']))
    cells, refused = [], []
    for index, info in enumerate(td_infos):
        td_cols = range(info['col'], info['col'] + info['colspan'])
        td_rows = range(info['row'], info['row'] + info['rowspan'])
        candidates = []
        seen = set()
        for header in col_headers:
            if any(header['col'] <= col < header['col'] + header['colspan']
                   for col in td_cols):
                if header['id'] not in seen:
                    seen.add(header['id'])
                    candidates.append(header)
        for header in row_headers:
            if any(header['row'] <= row < header['row'] + header['rowspan']
                   for row in td_rows):
                if header['id'] not in seen:
                    seen.add(header['id'])
                    candidates.append(header)
        if not candidates:
            refused.append(dict(index=index, reason='no header covers cell'))
            continue
        empty = next((h for h in candidates if not h['label']), None)
        if empty is not None:
            refused.append(dict(index=index, reason='empty header ' + empty['id']))
            continue
        cells.append(dict(index=index, value=''.join(info['cell'][2]),
                          headers=[dict(id=h['id'], label=h['label'])
                                   for h in candidates]))
    return dict(cells=cells, refused=refused,
                status='answered' if not refused else
                'partial' if cells else 'insufficient_evidence')


def extract(html):
    table = Table()
    table.feed(html)
    table.close()
    if table.tables != 1 or table.inside or table.active or not table.cells:
        raise ValueError('need one complete table with data')
    if not table.any_headers_attr:
        return extract_implicit(table.tokens)
    cells, refused = [], []
    for index, (_, refs, value) in enumerate(table.cells):
        try:
            cells.append(dict(index=index, value=''.join(value), headers=table.resolve(refs)))
        except (ValueError, RecursionError) as err:
            refused.append(dict(index=index, reason=str(err)))
    return dict(cells=cells, refused=refused, status='answered' if not refused else
                'partial' if cells else 'insufficient_evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request', type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    try:
        result = extract(json.loads(args.request.read_text())['html'])
    except (TypeError, KeyError, ValueError) as err:
        result = dict(status='insufficient_evidence', cells=[], reason=str(err))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'headers.json').write_text(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result['status'] == 'answered' else 2)
