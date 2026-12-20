import json, re, sys, math, unicodedata
from fractions import Fraction as Q
from pathlib import Path
from collections import Counter, defaultdict

num = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'

FIELD_ALIASES = {
    'record_id': ('record_id','id','recordid','row_id','编号','记录编号'),
    'source': ('source','paper','来源','文献','论文'),
    'entity': ('entity','analyte','compound','substance','sample','species','material','chemical','element','实体','物质','化合物','分析物'),
    'metric': ('metric','property','indicator','quantity','measurement_type','指标','属性'),
    'experiment_id': ('experiment_id','experiment','exp_id','实验编号'),
    'sample_id': ('sample_id','sample_no','sample_number','sample_code','样品编号'),
    'condition': ('condition','conditions','treatment','environment','条件','处理','环境'),
    'sd': ('sd','std','stdev','std_dev','standard_deviation','标准差'),
    'se': ('se','sem','standard_error','标准误'),
    'statistic': ('statistic','统计量'),
    'n': ('n','sample_size','样本量'),
    'replicate': ('replicate','重复'),
    'timepoint': ('timepoint','时间点'),
    'ci_level': ('ci_level','置信水平'),
    'source_id': ('source_id','source_no'),
    'table_id': ('table_id','table','table_no','表号'),
    'unit': ('unit','units','uom','unit_of_measure','单位','量纲'),
    'value': ('value','val','result','reading','measured_value','amount','读数','数值','测量值'),
}

# Exact conversion factors relative to (g, m, s, mol, K); length exponents are
# used for area/volume, so L is 1/1000 of m^3.  Prefixes and compound units are
# parsed below rather than enumerated one alias at a time.
DIM = 5
PREFIXES = {
    'da': Q(10), 'Y': Q(10)**24, 'Z': Q(10)**21, 'E': Q(10)**18,
    'P': Q(10)**15, 'T': Q(10)**12, 'G': Q(10)**9, 'M': Q(10)**6,
    'k': Q(10)**3, 'h': Q(10)**2, 'd': Q(1,10), 'c': Q(1,100),
    'm': Q(1,1000), 'μ': Q(1,10**6), 'u': Q(1,10**6), 'n': Q(1,10**9),
    'p': Q(1,10**12), 'f': Q(1,10**15), 'a': Q(1,10**18),
}

def _dims(mass=0, length=0, time=0, amount=0, temperature=0):
    return (mass, length, time, amount, temperature)

# name -> (dimension vector, factor to base unit, prefixable)
UNIT_BASES = {
    'g': (_dims(mass=1), Q(1), True),
    'gram': (_dims(mass=1), Q(1), True), 'grams': (_dims(mass=1), Q(1), True),
    'm': (_dims(length=1), Q(1), True),
    'meter': (_dims(length=1), Q(1), True), 'metre': (_dims(length=1), Q(1), True),
    'meters': (_dims(length=1), Q(1), True), 'metres': (_dims(length=1), Q(1), True),
    's': (_dims(time=1), Q(1), True), 'sec': (_dims(time=1), Q(1), True),
    'second': (_dims(time=1), Q(1), True), 'seconds': (_dims(time=1), Q(1), True),
    'min': (_dims(time=1), Q(60), False), 'minute': (_dims(time=1), Q(60), False),
    'minutes': (_dims(time=1), Q(60), False),
    'h': (_dims(time=1), Q(3600), False), 'hr': (_dims(time=1), Q(3600), False),
    'hour': (_dims(time=1), Q(3600), False), 'hours': (_dims(time=1), Q(3600), False),
    'day': (_dims(time=1), Q(86400), False), 'days': (_dims(time=1), Q(86400), False),
    'mol': (_dims(amount=1), Q(1), True), 'mole': (_dims(amount=1), Q(1), True),
    'moles': (_dims(amount=1), Q(1), True),
    'K': (_dims(temperature=1), Q(1), True), 'kelvin': (_dims(temperature=1), Q(1), True),
    'kelvins': (_dims(temperature=1), Q(1), True),
    'L': (_dims(length=3), Q(1,1000), True), 'l': (_dims(length=3), Q(1,1000), True),
    'liter': (_dims(length=3), Q(1,1000), True), 'litre': (_dims(length=3), Q(1,1000), True),
    'liters': (_dims(length=3), Q(1,1000), True), 'litres': (_dims(length=3), Q(1,1000), True),
    'J': (_dims(mass=1, length=2, time=-2), Q(1000), True),
    'joule': (_dims(mass=1, length=2, time=-2), Q(1000), True),
    'joules': (_dims(mass=1, length=2, time=-2), Q(1000), True),
    'cal': (_dims(mass=1, length=2, time=-2), Q(4184), True),
    'eV': (_dims(mass=1, length=2, time=-2), Q('1.602176634e-16'), True),
    'Wh': (_dims(mass=1, length=2, time=-2), Q(3600000), True),
    'Pa': (_dims(mass=1, length=-1, time=-2), Q(1000), True),
    'pascal': (_dims(mass=1, length=-1, time=-2), Q(1000), True),
    'pascals': (_dims(mass=1, length=-1, time=-2), Q(1000), True),
    'bar': (_dims(mass=1, length=-1, time=-2), Q(100000000), True),
    'atm': (_dims(mass=1, length=-1, time=-2), Q(101325000000), False),
    'torr': (_dims(mass=1, length=-1, time=-2), Q(101325000000, 760), False),
    'mmHg': (_dims(mass=1, length=-1, time=-2), Q('133322.387415'), False),
    'N': (_dims(mass=1, length=1, time=-2), Q(1000), True),
    'newton': (_dims(mass=1, length=1, time=-2), Q(1000), True),
    'newtons': (_dims(mass=1, length=1, time=-2), Q(1000), True),
    'W': (_dims(mass=1, length=2, time=-3), Q(1000), True),
    'watt': (_dims(mass=1, length=2, time=-3), Q(1000), True),
    'watts': (_dims(mass=1, length=2, time=-3), Q(1000), True),
    'Hz': (_dims(time=-1), Q(1), True), 'hertz': (_dims(time=-1), Q(1), True),
    'M': (_dims(length=-3, amount=1), Q(1000), True),
    '1': (_dims(), Q(1), False), 'fraction': (_dims(), Q(1), False),
    '%': (_dims(), Q(1,100), False), 'percent': (_dims(), Q(1,100), False),
    'ppm': (_dims(), Q(1,10**6), False), 'ppb': (_dims(), Q(1,10**9), False),
}

UNIT_BASES_LOWER = {}
for _name, _spec in UNIT_BASES.items():
    if _name.islower() or _name in ('percent',):
        UNIT_BASES_LOWER[_name.lower()] = _spec

TEMP_UNITS = {
    'K': (Q(1), Q(0), 'K'), 'kelvin': (Q(1), Q(0), 'K'), 'kelvins': (Q(1), Q(0), 'K'),
    '°C': (Q(1), Q('273.15'), '°C'), '℃': (Q(1), Q('273.15'), '°C'),
    'degC': (Q(1), Q('273.15'), '°C'), 'celsius': (Q(1), Q('273.15'), '°C'),
    '°F': (Q(5,9), Q(45967,180), '°F'), '℉': (Q(5,9), Q(45967,180), '°F'),
    'degF': (Q(5,9), Q(45967,180), '°F'), 'fahrenheit': (Q(5,9), Q(45967,180), '°F'),
}
TEMP_LOOKUP = dict(TEMP_UNITS)

METRIC_ALIASES = {
    'concentration': 'concentration', 'mass_concentration': 'concentration', '浓度': 'concentration',
    'loading': 'loading', 'areal_loading': 'loading', 'surface_loading': 'loading',
    '面载量': 'loading', '面密度': 'loading',
    'temperature': 'temperature', 'temp': 'temperature', '温度': 'temperature',
    'delta_temperature': 'delta_temperature', 'dt': 'delta_temperature',
    'δt': 'delta_temperature', 'ΔT': 'delta_temperature', 'ΔTemperature': 'delta_temperature',
    'temperature_difference': 'delta_temperature', '温差': 'delta_temperature',
}
DEFAULT_TARGETS = {
    'concentration': 'mg/L', 'loading': 'g/m²', 'temperature': 'K', 'delta_temperature': 'K',
}
UNITLESS_METRICS = {
    'ph', 'count', 'ratio', 'fraction', 'yield', 'conversion', 'selectivity',
    'score', 'flag', 'boolean', 'year', 'index', 'number', 'unitless', 'percent',
    'percentage', 'proportion', 'mole_fraction', 'mass_fraction', 'volume_fraction',
}

_SUP = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺', '0123456789-+')
_SUP_RE = re.compile(r'[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+')

# Optional rule registry extension (rules.json).  The script remains self-contained
# if the file is absent or edited by a user.
try:
    _rules_path = Path(__file__).with_name('rules.json')
    if _rules_path.is_file():
        _cfg = json.loads(_rules_path.read_text(encoding='utf-8-sig'))
        for _field, _aliases in (_cfg.get('field_aliases') or {}).items():
            if _field in FIELD_ALIASES and isinstance(_aliases, list):
                _merged = list(FIELD_ALIASES[_field])
                for _a in _aliases:
                    if isinstance(_a, str) and _a not in _merged:
                        _merged.append(_a)
                FIELD_ALIASES[_field] = tuple(_merged)
        for _alias, _target in (_cfg.get('unit_aliases') or {}).items():
            if isinstance(_alias, str) and isinstance(_target, str) and _target in UNIT_BASES:
                UNIT_BASES[_alias] = UNIT_BASES[_target]
        for _name, _spec in (_cfg.get('extra_units') or {}).items():
            try:
                if isinstance(_spec, dict) and isinstance(_spec.get('factor'), str):
                    _base = UNIT_BASES.get(_spec.get('base', '')) or UNIT_BASES.get('g')
                    UNIT_BASES[_name] = (tuple(_spec['dim']), Q(_spec['factor']), bool(_spec.get('prefixable', False)))
            except Exception:
                pass
except Exception:
    pass

def unit_symbol_key(value):  # compatibility helper for legacy callers
    return unit_symbol(value)

def unit_symbol(value):
    s = str(value).strip().replace('µ', 'μ').replace('℃', '°C').replace('℉', '°F')
    s = s.replace('−', '-').replace('–', '-').replace('·', '*').replace('•', '*').replace('×', '*')
    s = _SUP_RE.sub(lambda m: '^' + m.group(0).translate(_SUP), s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'\s*(/|\*)\s*', r'\1', s)
    s = re.sub(r'(?<=[A-Za-zμ°])([23])(?=$|[/*\s)])', r'^\1', s)
    s = re.sub(r'°\s+([CF])', r'°\1', s)
    s = re.sub(r'\bdeg\s+([CF])\b', r'deg\1', s)
    return s.strip()

def _display_unit(value):
    s = str(value).strip().replace('µ', 'μ')
    s = re.sub(r'(?<=[A-Za-zμ])([23])(?=$|[/\s·*])', lambda m: m.group(1).translate(str.maketrans('23', '²³')), s)
    return s

def _resolve_simple(token, depth=0):
    if not token:
        raise ValueError('empty unit token')
    if token in UNIT_BASES:
        return UNIT_BASES[token]
    low = token.lower()
    if low in UNIT_BASES_LOWER:
        return UNIT_BASES_LOWER[low]
    if depth < 4 and token in UNIT_BASES:
        return UNIT_BASES[token]
    # Prefix match: prefer the longest prefix (da before d), case-sensitive.
    for plen in (2, 1):
        pref = token[:plen]
        if pref in PREFIXES and len(token) > plen:
            rest = token[plen:]
            spec = None
            if rest in UNIT_BASES:
                spec = UNIT_BASES[rest]
            elif rest.lower() in UNIT_BASES_LOWER:
                spec = UNIT_BASES_LOWER[rest.lower()]
            if spec and spec[2]:
                return (spec[0], PREFIXES[pref] * spec[1], spec[2])
    raise ValueError('unknown unit: ' + token)

def _parse_token(token):
    if not token:
        raise ValueError('empty unit token')
    base_s, exp = token, 1
    m = re.fullmatch(r'(.+?)\^([+-]?\d+)', token)
    if m:
        base_s, exp = m.group(1), int(m.group(2))
    else:
        m = re.fullmatch(r'([A-Za-zμ°%]+)([+-]\d+)', token)
        if m:
            base_s, exp = m.group(1), int(m.group(2))
    dims, factor, _ = _resolve_simple(base_s)
    return tuple(d * exp for d in dims), factor ** exp

def _parse_unit_term(s, i):
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s):
        raise ValueError('missing unit term')
    if s[i] == '(':
        dims, factor, i = _parse_unit_expr(s, i + 1, close=True)
        exp = 1
        m = re.match(r'\^([+-]?\d+)', s[i:])
        if m:
            exp = int(m.group(1))
            i += m.end()
        elif i < len(s) and s[i] in '23':
            exp = int(s[i])
            i += 1
        return tuple(d * exp for d in dims), factor ** exp, i
    j = i
    while j < len(s) and s[j] not in '/*()' and not s[j].isspace():
        j += 1
    if j == i:
        raise ValueError('invalid unit syntax')
    dims, factor = _parse_token(s[i:j])
    return dims, factor, j

def _parse_unit_expr(s, i=0, close=False):
    dims = [0] * DIM
    factor = Q(1)
    any_term = False
    while i < len(s):
        ch = s[i]
        if ch == ')':
            if not close:
                raise ValueError('unexpected )')
            return tuple(dims), factor, i + 1
        if ch.isspace() or ch == '*' or ch == '·':
            i += 1
            continue
        if ch == '/':
            i += 1
            while i < len(s) and s[i].isspace():
                i += 1
            if i < len(s) and s[i] == '(':
                sub_dims, sub_factor, i = _parse_unit_term(s, i)
            else:
                sub_dims, sub_factor, i = _parse_unit_term(s, i)
            factor /= sub_factor
            for k in range(DIM):
                dims[k] -= sub_dims[k]
            any_term = True
            continue
        sub_dims, sub_factor, i = _parse_unit_term(s, i)
        factor *= sub_factor
        for k in range(DIM):
            dims[k] += sub_dims[k]
        any_term = True
    if close:
        raise ValueError('unbalanced parentheses')
    if not any_term:
        raise ValueError('empty unit')
    return tuple(dims), factor, i

def parse_unit(expr):
    s = unit_symbol(expr)
    # resolve a small set of conventional alias tokens that expand to compounds
    aliases = {'s^-1': '1/s', 'mL': 'mL', 'ml': 'mL', 'cc': 'cm^3', 'ccm': 'cm^3'}
    if s in aliases:
        s = aliases[s]
    dims, factor, _ = _parse_unit_expr(s)
    return dims, factor

CN_UNIT_ALIASES = {
    '毫克/升': 'mg/L', '克/升': 'g/L', '微克/升': 'μg/L', '纳克/毫升': 'ng/mL',
    '克/平方米': 'g/m²', '毫克/平方米': 'mg/m²', '毫克/平方厘米': 'mg/cm²',
    '微克/平方厘米': 'μg/cm²', '开尔文': 'K', '摄氏度': '°C', '华氏度': '°F',
    '千帕': 'kPa', '兆帕': 'MPa', '帕斯卡': 'Pa', '焦耳': 'J', '千焦': 'kJ',
    '摩尔/升': 'mol/L', '毫摩尔/升': 'mmol/L', '毫升': 'mL', '升': 'L',
}

def _canonical_unit_text(text):
    s = str(text).strip().replace('µ', 'μ')
    return CN_UNIT_ALIASES.get(s, s)

def _unit_signature(sym):
    sym = _canonical_unit_text(sym)
    if sym in TEMP_LOOKUP:
        t = TEMP_LOOKUP[sym]
        return ('temp', t[0], t[1])
    try:
        dims, factor = parse_unit(sym)
        return ('dim', dims, factor)
    except Exception:
        return ('raw', sym)

def _target_units_from_task(task):
    found = []
    patterns = (
        r'(?:统一|归一|换算|转换|规范)(?:为|到|成|至)?\s*(.{1,40}?)(?=[，,。；;、\n]|允许|并|或|的|$|[\u4e00-\u9fff])',
        r'(?:以|用)\s*(.{1,24}?)\s*表示',
        r'target(?:\s+unit)?\s*[:=]?\s*(.{1,24}?)(?=[，,。；;、\n\s]|$)',
        r'(?:convert(?:ed)?|normaliz(?:e|ed)|normalis(?:e|ed)|report(?:ed)?|express(?:ed)?|standardiz(?:e|ed))\s+(?:all\s+\w+\s+)?(?:to|in|as)\s+(.{1,24}?)(?=[,.;\n\s]|$)',
        r'\b(?:all\s+)?(?:values?|units?)\s+in\s+(.{1,20}?)(?=[,.;\n\s]|$)',
    )
    for pat in patterns:
        for m in re.finditer(pat, task, re.I):
            raw = m.group(1).strip().strip('()（）')
            if not raw:
                continue
            candidates = [raw]
            if ' ' in raw:
                candidates.extend(raw.split())
            for c in candidates:
                c = c.strip().strip('`"\'')
                c = _canonical_unit_text(c)
                if c and c not in found:
                    try:
                        parse_unit(unit_symbol(c))
                        found.append(c)
                    except Exception:
                        pass
                if len(found) > 8:
                    return found
    return found

def _is_temp_metric(metric):
    if not isinstance(metric, str):
        return False
    s = metric.strip()
    return s in ('temperature', 'temperature'.upper(), 'temp', '温度') or \
        'temperature' in s.lower() or '温差' in s or '温度' in s

def _resolve_conversion(metric, unit_text, task):
    """Return (canonical_metric, target_unit, scale, offset) for exact rational conversion."""
    mcanon = METRIC_ALIASES.get(metric.strip().lower(), metric.strip() if isinstance(metric, str) else metric) if isinstance(metric, str) else metric
    targets = _target_units_from_task(task)
    usym = unit_symbol(unit_text)
    if _is_temp_metric(mcanon):
        if mcanon not in ('temperature', 'delta_temperature'):
            mcanon = 'delta_temperature' if ('delta' in str(metric).lower() or 'Δ' in str(metric) or '差' in str(metric)) else 'temperature'
        src = TEMP_LOOKUP.get(usym)
        if src is None:
            raise ValueError('unknown temperature unit')
        target_key = 'K'
        target_display = 'K'
        for t in targets:
            ts = unit_symbol(t)
            if ts in TEMP_LOOKUP:
                target_key = TEMP_LOOKUP[ts][2]
                target_display = _display_unit(t)
                break
        tgt = TEMP_LOOKUP[target_key]
        if mcanon == 'delta_temperature':
            scale = src[0] / tgt[0]
            return mcanon, target_display, scale, Q(0)
        scale = src[0] / tgt[0]
        offset = (src[1] - tgt[1]) / tgt[0]
        return mcanon, target_display, scale, offset

    if isinstance(mcanon, str) and not usym:
        if mcanon.strip().lower() in UNITLESS_METRICS:
            return mcanon, None, Q(1), Q(0)
        raise ValueError('missing unit')

    src_dims, src_factor = parse_unit(usym)
    target = None
    for t in targets:
        try:
            tdims, tfactor = parse_unit(t)
        except Exception:
            continue
        if tdims == src_dims:
            target = _display_unit(t)
            break
    default = DEFAULT_TARGETS.get(mcanon) if isinstance(mcanon, str) else None
    if target is None and default:
        try:
            tdims, _ = parse_unit(default)
            if tdims == src_dims:
                target = default
        except Exception:
            pass
    if target is None:
        if default:
            raise ValueError('unit dimension mismatch')
        if isinstance(mcanon, str) and mcanon.strip().lower() in UNITLESS_METRICS:
            if src_dims == (0, 0, 0, 0, 0):
                target = usym
        if target is None:
            if src_dims == (0, 0, 0, 0, 0) and not usym:
                target = None
            else:
                target = _display_unit(unit_text)
    if target is None:
        return mcanon, None, Q(1), Q(0)
    tgt_dims, tgt_factor = parse_unit(target)
    if tgt_dims != src_dims:
        raise ValueError('unit dimension mismatch')
    scale = src_factor / tgt_factor
    return mcanon, target, scale, Q(0)

def _normalize_number_text(t):
    s = str(t).strip()
    s = s.replace('−', '-').replace('−', '-')
    s = _SUP_RE.sub(lambda m: '^' + m.group(0).translate(_SUP), s)
    s = unicodedata.normalize('NFKC', s).replace('−', '-')
    s = re.sub(r'(?<=[0-9.])\s*[×xX]\s*10\s*\^\s*([+-]?\d+)', r'e\1', s)
    s = re.sub(r'(?<=[0-9.])\s*×\s*10\s*\^\s*([+-]?\d+)', r'e\1', s)
    return s

def _present(value):
    return value is not None and not (isinstance(value, str) and not value.strip())

def pick(raw, field, normalizer=None):
    """Return (first value, source key, conflict flag) across known aliases."""
    if not isinstance(raw, dict):
        return None, None, False
    found = []
    for key in FIELD_ALIASES.get(field, (field,)):
        if key in raw and _present(raw[key]):
            found.append((key, raw[key]))
    if not found:
        return None, None, False
    if normalizer is None:
        normalizer = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True)
    first_key, first_value = found[0]
    signatures = {normalizer(value) for _, value in found}
    return first_value, first_key, len(signatures) > 1

def number(s):
    if not re.fullmatch(num, s) or len(s) > 300 or ('e' in s.lower() and abs(int(s.lower().split('e')[1])) > 300):
        raise ValueError('invalid numeric format')
    return Q(s)

def normalize_source(value):
    if type(value) not in (str, int):
        return ''
    s = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', str(value).strip(), flags=re.I)
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in s)

def valid_condition(value):
    if isinstance(value, dict):
        return bool(value) and all(k.strip() and valid_condition(v) for k, v in value.items())
    if isinstance(value, list):
        return bool(value) and all(map(valid_condition, value))
    return type(value) in (int, float) and math.isfinite(value) or isinstance(value, str) and bool(value.strip())

def strictly_before(left, right):
    """All admissible values of left are below every value of right."""
    op, value, high = left
    other, lower, _ = right
    if op in ('>', '≥') or other in ('<', '≤'):
        return False
    upper = high if high is not None else value
    return upper < lower or (upper == lower and (op == '<' or other == '>'))

def _json_safe(value):
    """Replace non-finite floats inside raw evidence so output is valid JSON."""
    if isinstance(value, float):
        if math.isnan(value):
            return 'NaN', True
        if math.isinf(value):
            return ('Infinity' if value > 0 else '-Infinity'), True
        return value, False
    if isinstance(value, list):
        changed = False
        out = []
        for item in value:
            v, c = _json_safe(item)
            out.append(v)
            changed = changed or c
        return out, changed
    if isinstance(value, dict):
        changed = False
        out = {}
        for k, item in value.items():
            v, c = _json_safe(item)
            out[k] = v
            changed = changed or c
        return out, changed
    return value, False

_ND_TOKENS = {'nd', 'n.d.', 'n.d', 'not detected', 'not detectable', 'not measurable', 'undetectable', 'bdl'}
_MISSING_TOKENS = {'', '—', '–', '-', '--', 'na', 'n/a', 'none', 'null', 'nil', 'missing',
                   'unknown', 'not reported', 'nr', 'not available', 'not specified', 'unspecified', '?'}

def clean(data, task_text=''):
    if isinstance(data, list):
        data = {'records': data}
    if not isinstance(data, dict):
        data = {'records': []}
    if not isinstance(data.get('records'), list):
        replacement = None
        for key in ('rows', 'items', 'measurements', 'data', 'records_list'):
            if isinstance(data.get(key), list):
                replacement = data[key]
                break
        data = dict(data, records=replacement or [])
    records = data['records']
    task = data.get('task', '') if isinstance(data.get('task', ''), str) else ''
    if task_text:
        task = (task + '\n' + task_text).strip()
    # A detection threshold need not constrain a separately reported estimate.
    compare_bounds = data.get('same_measurement', bool(re.search(
        r'(?:^|[，,。；;\s])同(?:一|次)测量(?:的重复摘录)?(?:$|[，,。；;\s])', task))) is True
    same_op_conflict = bool(re.search(
        r'同(?:一)?(?:op|运算符|算符)|(?:只|仅)比较?同\s*op|同\s*op|任一端点|端点不同|端点或\s*(?:SD|标准差)|(?:SD|标准差)\s*不同|不同即\s*conflict|'
        r'same\s+(?:op|operator)|only\s+compare\s+(?:rows\s+)?with\s+the\s+same\s+(?:op|operator)|'
        r'endpoints?\s+or\s+(?:SD|standard\s+deviation)|(?:SD|standard\s+deviation)s?\s+differ',
        task, re.I))
    disjoint_only = data.get('range_policy') == 'disjoint' or bool(re.search(r'无交集|disjoint|不相交', task, re.I))
    se_target_unit = bool(re.search(
        r'\bse\b[^。；;\n]{0,20}(?:已按|已经|已是|已换算为)[^。；;\n]{0,10}(?:目标|规范|该)?单位|'
        r'\bse\b[^。；;\n]{0,16}(?:无需|不用|不需)\s*(?:再)?(?:换算|转换)|'
        r'标准误[^。；;\n]{0,16}(?:已按|已经|已是)[^。；;\n]{0,8}单位|se（已按目标单位|se\s*已按目标单位|'
        r'\bse\b[^.;\n]{0,30}(?:already|is)\s+(?:in|expressed\s+in|reported\s+in)\s+(?:the\s+)?(?:target|normalized|canonical)\s+units?',
        task, re.I))
    declarations = re.sub(r'(?:不|未|禁|无)(?:使用|采用|用|是|为|允许)?\s*(?:英文)?(?:逗号小数|千分位)', '', task)
    decimal = '逗号小数' in declarations
    grouped = '千分位' in declarations
    literal = num
    if decimal and not grouped:
        literal = num.replace(r'\.', '[.,]')
    elif grouped and not decimal:
        literal = r'[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|' + num
    def parse(t):
        t = _normalize_number_text(t)
        if not re.fullmatch(literal, t):
            raise ValueError('invalid numeric format')
        return number(t.replace(',', '.' if decimal else ''))
    aliases = dict(data.get('entity_aliases', {})) if isinstance(data.get('entity_aliases', {}), dict) else {}
    conflicts = set()
    # Only consume whole declarations. Prefixes such as Fe and Fe2O3 differ.
    for clause in re.split(r'[，,。；;\n]', task):
        match = re.fullmatch(r'([A-Za-z0-9()]+)\s*(?:在本表)?(?:等同|为)\s*([^\s]+)', clause.strip())
        if match:
            name, target = match.groups()
            if name in aliases and aliases[name] != target:
                conflicts.add(name)
            elif re.fullmatch(r'[A-Za-z][A-Za-z0-9()₀-₉.+·−-]*', target):
                aliases[name] = target
    bounds = re.search(r'(?:允许(?:范围)?|有效范围|allowed(?:\s+range)?|valid\s+range)\s*\[\s*(' + num + r')\s*,\s*(' + num + r')\s*\]', task, re.I)
    table_relevant = bool(re.search(r'同(?:一)?表号|同一张表|same\s+table', task, re.I))
    rows, changes, relations, sources = [], [], [], []
    review, rules, groups = set(), {}, defaultdict(list)
    ids, id_conflicts = [], []
    for raw in records:
        value, _, conflict = pick(raw, 'record_id')
        ids.append(value)
        id_conflicts.append(conflict)
    reserved = Counter(v for v in ids if type(v) is int or isinstance(v, str) and v.strip())
    for i, raw in enumerate(records, 1):
        r = raw if isinstance(raw, dict) else {}
        safe_raw, raw_changed = _json_safe(raw)
        rid = ids[i - 1]
        replaced = type(rid) not in (str, int) or reserved[rid] != 1
        if replaced:
            rid = f'@{i}'
            while rid in reserved:
                rid += '_'
        source_value, _, source_conflict = pick(r, 'source')
        if source_value is None:
            source_value = r.get('doi')
        source = normalize_source(source_value)
        doi = normalize_source(r.get('doi'))
        paper = r.get('paper_id')
        if paper is None:
            paper = r.get('paper')
        bad_source = source_conflict or any(isinstance(r.get(k), (bool, dict, list))
                         for k in ('source', 'paper', 'doi', 'paper_id', 'source_id', 'table_id'))
        source_id, _, source_id_conflict = pick(r, 'source_id')
        table_id, _, table_id_conflict = pick(r, 'table_id')
        context = [source_id, table_id]
        if source_id_conflict or table_id_conflict:
            bad_source = True
        if any(v is not None and (type(v) not in (str, int) or not str(v).strip()) for v in context):
            bad_source = True
        if doi and re.match(r'^10\.\d+/', source) and doi != source:
            bad_source = True
        if source and source not in sources:
            sources.append(source)
        entity, _, entity_conflict = pick(r, 'entity')
        ambiguous = entity_conflict or (isinstance(entity, str) and entity in conflicts)
        if isinstance(entity, str) and not ambiguous:
            entity = aliases.get(entity, entity)
        metric, _, metric_conflict = pick(r, 'metric')
        invalid_identity = entity_conflict or metric_conflict or isinstance(entity, (dict, list, bool)) or isinstance(metric, (dict, list, bool))
        if isinstance(metric, str):
            metric = METRIC_ALIASES.get(metric.strip().lower(), metric.strip())
        unit_values = []
        for key in FIELD_ALIASES['unit']:
            if key in r and _present(r[key]):
                unit_values.append(r[key])
        invalid_unit_alias = any(isinstance(v, (bool, dict, list)) for v in unit_values)
        symbols = {unit_symbol(v) for v in unit_values if isinstance(v, str) or type(v) in (int, float)}
        unit_sigs = {_unit_signature(unit_symbol(v)) for v in unit_values
                     if isinstance(v, str) or type(v) in (int, float)}
        if invalid_unit_alias:
            symbols = {'<invalid>'}
            unit_sigs = {('invalid',)}
        u = unit_symbol(unit_values[0]) if len(unit_sigs) == 1 and unit_values and not invalid_unit_alias else ''
        unit_raw = unit_values[0] if unit_values else None
        if isinstance(unit_raw, (dict, list, bool)):
            unit_raw = None
        x = dict(id=rid, raw=safe_raw, entity=entity, metric=metric, unit=unit_raw, op='unknown', value=None, high=None, sd=None)
        rows.append(x)
        reason = ['invalid entity or metric'] if invalid_identity else []
        if ambiguous:
            invalid_identity = True
            reason.append('conflicting entity aliases')
        if bad_source:
            reason.append('invalid or conflicting publication identifiers')
        if raw_changed:
            reason.append('non-finite numeric value in raw')
        if replaced:
            reason.append('missing, invalid or repeated record_id')
            x['input_row'] = i
        if id_conflicts[i - 1]:
            reason.append('conflicting record_id aliases')
            review.add(rid)
        try:
            if not isinstance(raw, dict):
                raise ValueError('invalid row')
            if len(unit_sigs) > 1:
                raise ValueError('conflicting units')
            if not isinstance(metric, str) or not metric.strip():
                raise ValueError('missing or invalid metric')
            target_metric, target_unit, scale, offset = _resolve_conversion(metric, _canonical_unit_text(u), task)
            metric = target_metric
            x['metric'] = metric
            x['unit'] = target_unit
            display_u = _display_unit(unit_raw) if unit_raw is not None else ''
            if display_u in CN_UNIT_ALIASES:
                display_u = CN_UNIT_ALIASES[display_u]
            rule = metric + '_' + (display_u or 'unitless')
            if target_unit is None:
                rules[rule] = f'{metric}: unitless value preserved; no conversion or imputation.'
            else:
                display_start = Q(32) if metric == 'temperature' and display_u in ('°F', '℉', 'degF', 'fahrenheit') else Q(0)
                display_offset = offset + scale * display_start
                rules[rule] = f'{display_u} → {target_unit}: (x−{display_start})×{scale}+{display_offset}, SD×{abs(scale)}. Exact rational comparison, binary64 export.'
            vals = []
            for key in FIELD_ALIASES['value']:
                if key in r and _present(r[key]):
                    vals.append(str(r[key]).strip())
            if len(set(vals)) > 1:
                raise ValueError('conflicting values')
            s = (vals[0] if vals else '').replace('−', '-')
            s_clean = s.strip()
            low_s = s_clean.lower()
            if low_s in _ND_TOKENS:
                x['op'] = 'ND'
                raise ValueError('not detected')
            if low_s in _MISSING_TOKENS:
                x['op'] = 'missing'
                raise ValueError('missing')
            sd_from_value = None
            if '±' in s_clean:
                parts = s_clean.split('±')
                if len(parts) != 2:
                    raise ValueError('ambiguous uncertainty')
                main_expr, sd_expr = parts[0].strip(), parts[1].strip()
                try:
                    sd_from_value = parse(sd_expr)
                except Exception:
                    raise ValueError('invalid uncertainty')
                s_clean = main_expr
            else:
                s_clean = _normalize_number_text(s_clean)
            m = re.fullmatch(r'(<=|>=|[<≤>≥=])?\s*(' + literal + r')(?:\s*[–~]\s*(' + literal + r'))?', s_clean)
            if not m or (m[1] and m[3]):
                raise ValueError('ambiguous expression')
            op = 'range' if m[3] else {'<=': '≤', '>=': '≥'}.get(m[1], m[1] or '=')
            def convert(t):
                return parse(t) * scale + offset
            lo = convert(m[2])
            hi = convert(m[3]) if m[3] else None
            sd_value, _, sd_conflict = pick(r, 'sd')
            se_value, _, se_conflict = pick(r, 'se')
            if sd_conflict or se_conflict:
                raise ValueError('conflicting dispersion')
            if sd_value not in (None, ''):
                sd = parse(sd_value) * scale
                if sd_from_value is not None and sd != sd_from_value * scale:
                    raise ValueError('conflicting uncertainty')
            else:
                sd = sd_from_value * scale if sd_from_value is not None else None
            se = None
            if se_value not in (None, ''):
                se = parse(se_value) * (Q(1) if se_target_unit else scale)
            out = [float(v) if v is not None else None for v in (lo, hi, sd, se)]
            if any(v is not None and not math.isfinite(v) for v in out):
                raise ValueError('overflow')
            x.update(op=op, value=out[0], high=out[1], sd=out[2])
            if se is not None and not se_target_unit:
                rules[rule] = rules[rule].replace('SD×', 'SD and SE×')
            if hi is not None and hi < lo or any(v is not None and v < 0 for v in (sd, se)):
                raise ValueError('invalid interval or dispersion')
            if bounds:
                lower, upper = map(number, bounds.groups())
                if lower > upper:
                    raise ValueError('invalid allowed range')
                if op in ('<', '≤'):
                    outside = lo < lower or (lo == lower and op == '<')
                elif op in ('>', '≥'):
                    outside = lo > upper or (lo == upper and op == '>')
                elif hi is not None and disjoint_only:
                    outside = hi < lower or lo > upper
                else:
                    outside = lo < lower or (hi if hi is not None else lo) > upper
                if outside:
                    reason.append('outside allowed range')
            exp, _, exp_conf = pick(r, 'experiment_id')
            smp, _, smp_conf = pick(r, 'sample_id')
            cond, _, cond_conf = pick(r, 'condition')
            key = [source, entity, metric, exp, smp, cond]
            invalid_context = [k for k, v, conf in (('experiment_id', exp, exp_conf), ('sample_id', smp, smp_conf))
                               if conf or type(v) not in (str, int) or not str(v).strip()]
            if cond_conf or not valid_condition(cond):
                invalid_context.append('condition')
            extras = []
            for field in ('statistic', 'n', 'replicate', 'timepoint', 'ci_level'):
                val, _, conf = pick(r, field)
                if conf:
                    invalid_context.append(field)
                extras.append(val)
            if invalid_context:
                reason.append('unresolved context: ' + ', '.join(invalid_context))
            if sd_conflict or se_conflict:
                reason.append('conflicting dispersion aliases')
            if not invalid_context and not bad_source and not invalid_identity and not (sd_conflict or se_conflict) and all(v is not None and str(v).strip() for v in key[:3]):
                key.extend([paper, doi])
                if table_relevant:
                    key.extend(context)
                else:
                    key.append(source_id)
                key.extend(extras)
                group = groups[json.dumps(key, sort_keys=True, default=str), se]
                current = (op, lo, hi, sd)
                for other, kind, values in group:
                    previous = (kind, values[0], values[1])
                    if op == kind and values == (lo, hi, sd):
                        relations.append([other, rid, 'duplicate'])
                    elif op == kind and (same_op_conflict or op == '=') and values != (lo, hi, sd) and not disjoint_only:
                        relations.append([other, rid, 'conflict'])
                        review.update([other, rid])
                    elif disjoint_only and values != (lo, hi, sd):
                        lo1, hi1 = (values[0], values[1] if values[1] is not None else values[0])
                        lo2, hi2 = (lo, hi if hi is not None else lo)
                        if op == kind and (hi1 < lo2 or hi2 < lo1):
                            relations.append([other, rid, 'conflict'])
                            review.update([other, rid])
                    elif compare_bounds and (
                            strictly_before(previous, current) or strictly_before(current, previous)) and op == kind:
                        relations.append([other, rid, 'conflict'])
                        review.update([other, rid])
                group.append((rid, op, (lo, hi, sd)))
        except (ValueError, KeyError, OverflowError) as exc:
            rule = 'retain'
            rules[rule] = 'Keep raw evidence without inferring missing values or merging unresolved records.'
            reason.append(str(exc))
        if reason:
            review.add(rid)
        changes.append(dict(id=rid, rule_id=rule, reasons=reason))
    result = dict(case_id=data.get('case_id'), rows=rows, changes=changes, relations=relations,
        sources=sources, rules=rules, review=[x['id'] for x in rows if x['id'] in review],
        status='partial' if review or not rows else 'success',
        uncertainty='Disjoint readings require review. Overlap alone does not imply duplication. No imputation or cross-dimensional inference.')
    contract = data.get('output_contract', [])
    if isinstance(contract, str):
        contract_keys = [k.strip() for k in re.split(r'[,;，；\s]+', contract) if k.strip()]
    elif isinstance(contract, dict):
        contract_keys = list(contract.keys())
    elif isinstance(contract, list):
        contract_keys = list(contract)
    else:
        contract_keys = []
    count_fields = ('source_count', 'row_count', 'review_count', 'relation_count', 'change_count')
    for key in count_fields:
        if key in contract_keys:
            if key == 'source_count':
                result[key] = len(sources)
            elif key == 'row_count':
                result[key] = len(rows)
            elif key == 'review_count':
                result[key] = len(result['review'])
            elif key == 'relation_count':
                result[key] = len(relations)
            else:
                result[key] = len(changes)
    summary = dict(case_id=result['case_id'], status=result['status'], row_count=len(rows),
        review_count=len(result['review']), source_count=len(sources), sources=sources,
        uncertainty=result['uncertainty'],
        counts=dict(input=len(records), rows=len(rows), changes=len(changes), relations=len(relations), review=len(result['review'])))
    if isinstance(contract, dict):
        summary['output_contract'] = contract
    def norm_key(key):
        return re.sub(r'[^a-z0-9]+', '', str(key).lower())
    contract_aliases = {
        'cleanedrecords': 'rows', 'cleanrecords': 'rows', 'records': 'rows', 'cleaned': 'rows',
        'rows': 'rows', 'tidytable': 'rows', 'tidyrecords': 'rows', 'standardizedrecords': 'rows',
        'changelog': 'changes', 'audit': 'changes', 'auditlog': 'changes', 'changelog': 'changes',
        'changerecords': 'changes', 'changes': 'changes', 'modifications': 'changes',
        'reviewqueue': 'review', 'pending': 'review', 'reviews': 'review', 'reviewitems': 'review',
        'review': 'review', 'manualreview': 'review', 'issues': 'review', 'quarantine': 'review',
        'relations': 'relations', 'dedup': 'relations', 'duplicates': 'relations',
        'duplicatesuggestions': 'relations', 'conflicts': 'relations',
        'rules': 'rules', 'rulelist': 'rules', 'formulas': 'rules', 'conversions': 'rules',
        'sources': 'sources', 'sourcelist': 'sources', 'references': 'sources', 'citations': 'sources',
        'status': 'status', 'uncertainty': 'uncertainty', 'limitations': 'uncertainty',
        'caseid': 'case_id', 'case': 'case_id', 'id': 'case_id',
        'rowcount': 'row_count', 'recordcount': 'row_count', 'reviewcount': 'review_count',
        'sourcecount': 'source_count', 'relationcount': 'relation_count', 'changecount': 'change_count',
        'result': 'summary', 'summary': 'summary', 'report': 'summary', 'overview': 'summary',
        'resultobject': 'summary',
    }
    unsupported = []
    for key in contract_keys:
        if key in result:
            continue
        nk = norm_key(key)
        alias = contract_aliases.get(nk)
        if alias is None:
            if any(t in nk for t in ('count', 'total', 'number')):
                if any(t in nk for t in ('row', 'record')):
                    alias = 'row_count'
                elif any(t in nk for t in ('review', 'pending', 'issue', 'flag')):
                    alias = 'review_count'
                elif any(t in nk for t in ('source', 'reference', 'citation')):
                    alias = 'source_count'
                elif any(t in nk for t in ('relation', 'duplicate', 'dedup')):
                    alias = 'relation_count'
                elif any(t in nk for t in ('change', 'audit', 'log')):
                    alias = 'change_count'
            elif any(t in nk for t in ('row', 'record', 'clean', 'tidy', 'table', 'standard')):
                alias = 'rows'
            elif any(t in nk for t in ('change', 'audit', 'log', 'modification', 'provenance')):
                alias = 'changes'
            elif any(t in nk for t in ('review', 'pending', 'confirm', 'manual', 'issue', 'anomal', 'flag', 'quarantine')):
                alias = 'review'
            elif any(t in nk for t in ('relation', 'dedup', 'duplicate', 'merge', 'conflict')):
                alias = 'relations'
            elif any(t in nk for t in ('rule', 'formula', 'method')):
                alias = 'rules'
            elif any(t in nk for t in ('source', 'reference', 'citation')):
                alias = 'sources'
            elif any(t in nk for t in ('uncertain', 'limitation', 'caveat', 'note', 'risk')):
                alias = 'uncertainty'
            elif any(t in nk for t in ('status', 'state', 'outcome')):
                alias = 'status'
            elif nk in ('result', 'summary', 'report', 'overview', 'meta'):
                alias = 'summary'
        if alias == 'rows':
            result[key] = rows
        elif alias == 'changes':
            result[key] = changes
        elif alias == 'review':
            result[key] = result['review']
        elif alias == 'relations':
            result[key] = relations
        elif alias == 'rules':
            result[key] = rules
        elif alias == 'sources':
            result[key] = sources
        elif alias == 'status':
            result[key] = result['status']
        elif alias == 'uncertainty':
            result[key] = result['uncertainty']
        elif alias == 'case_id':
            result[key] = result['case_id']
        elif alias == 'row_count':
            result[key] = len(rows)
        elif alias == 'review_count':
            result[key] = len(result['review'])
        elif alias == 'source_count':
            result[key] = len(sources)
        elif alias == 'relation_count':
            result[key] = len(relations)
        elif alias == 'change_count':
            result[key] = len(changes)
        elif alias == 'summary':
            result[key] = summary
        else:
            unsupported.append(key)
    if unsupported:
        result.update({k: None for k in unsupported})
        result.update(status='partial', unsupported_fields=unsupported)
    return result

def failed_result(message):
    return dict(case_id=None, rows=[], changes=[], relations=[], sources=[], rules={},
        review=[], status='failed', uncertainty='Input could not be parsed or processed: ' + message,
        error=message)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('usage: python3 clean.py input.json [result.json] [task.md]')
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) >= 3 else None
    extra_task = ''
    if len(sys.argv) >= 4:
        try:
            extra_task = Path(sys.argv[3]).read_text(encoding='utf-8-sig')
        except Exception:
            extra_task = ''
    else:
        sibling = src.with_name('task.md')
        if sibling.is_file():
            try:
                extra_task = sibling.read_text(encoding='utf-8-sig')
            except Exception:
                extra_task = ''
    try:
        raw_text = src.read_text(encoding='utf-8-sig')
        data = json.loads(raw_text, parse_constant=lambda token: token)
        result = clean(data, extra_task)
        if isinstance(data, dict) and result.get('case_id') is None:
            for key in ('id', 'caseId', 'case'):
                if data.get(key) is not None:
                    result['case_id'] = data.get(key)
                    break
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    except Exception as exc:
        result = failed_result(str(exc))
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    if dst is None:
        sys.stdout.write(payload + '\n')
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(payload)
