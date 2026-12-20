import json, re, sys, math, unicodedata, os
from fractions import Fraction as Q
from pathlib import Path
from collections import Counter, defaultdict

num = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'

FIELD_ALIASES = {
    'record_id': ('record_id','id','recordid','row_id','编号','记录编号','记录号','行号','record_no','record_key','uid'),
    'source': ('source','paper','来源','文献','论文','source_label','publication','reference','ref','出处','来源文献'),
    'doi': ('doi','DOI','Doi','doi_url','DOI_URL','文献DOI','论文DOI','DOI号','doi_id'),
    'paper_id': ('paper_id','paper_no','paper_number','paper_code','文献编号','论文编号','文献ID','论文ID'),
    'entity': ('entity','analyte','compound','substance','sample','species','material','chemical','element','实体','物质','化合物','分析物','entity_name','analyte_name','chemical_name','material_name','物质名称','化合物名称','成分'),
    'metric': ('metric','property','indicator','quantity','measurement_type','指标','属性','property_name','parameter','measure','指标名称','测定指标'),
    'experiment_id': ('experiment_id','experiment','exp_id','experiment_code','experiment_no','exp_no','实验编号','实验','实验号'),
    'sample_id': ('sample_id','sample_no','sample_number','sample_code','specimen_id','specimen_no','sample_name','样品编号','样品','样本','样本编号','样品号'),
    'condition': ('condition','conditions','treatment','environment','condition_name','environment_condition','条件','处理','环境','实验条件','环境条件','处理条件'),
    'sd': ('sd','std','stdev','std_dev','stddev','sdev','sd_value','std-dev','s.d.','standard_deviation','standard deviation','标准差','标准偏差'),
    'se': ('se','sem','standard_error','se_value','standard_error_value','standard error','标准误','标准误差'),
    'statistic': ('statistic','stat','stat_type','statistical_type','统计量','统计类型','统计'),
    'n': ('n','sample_size','n_samples','num_samples','样本量','样本数','样本数量'),
    'replicate': ('replicate','replicate_id','replicate_no','rep','重复','重复编号','重复次数'),
    'timepoint': ('timepoint','time_point','time','时间点','时间','采样时间','时点'),
    'ci_level': ('ci_level','confidence_level','ci','置信水平','置信度'),
    'basis': ('basis','fraction_basis','ratio_basis','weight_basis','基准','分数基准','含量基准','计量基准'),
    'source_id': ('source_id','source_no','publication_id'),
    'table_id': ('table_id','table','table_no','table_name','table_label','表号','表编号','表格'),
    'unit': ('unit','units','uom','unit_of_measure','unit_name','unit_label','units_label','单位','量纲','单位名称'),
    'value': ('value','val','result','reading','measured_value','amount','measurement_value','numerical_value','读数','数值','测量值','测定值','测量读数','数据值'),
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
    'd': (_dims(time=1), Q(86400), False), 'day': (_dims(time=1), Q(86400), False),
    'days': (_dims(time=1), Q(86400), False),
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
    'atm': (_dims(mass=1, length=-1, time=-2), Q(101325000), False),
    'torr': (_dims(mass=1, length=-1, time=-2), Q(101325000, 760), False),
    'mmHg': (_dims(mass=1, length=-1, time=-2), Q('133322.387415'), False),
    'P': (_dims(mass=1, length=-1, time=-1), Q(100), True),
    'poise': (_dims(mass=1, length=-1, time=-1), Q(100), True),
    'Å': (_dims(length=1), Q(1, 10**10), False),
    'angstrom': (_dims(length=1), Q(1, 10**10), False),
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
    'wt%': (_dims(), Q(1,100), False), 'vol%': (_dims(), Q(1,100), False),
    'ppm': (_dims(), Q(1,10**6), False), 'ppb': (_dims(), Q(1,10**9), False),
    'ppt': (_dims(), Q(1,10**12), False),
}

UNIT_BASES_LOWER = {}

TEMP_UNITS = {
    'K': (Q(1), Q(0), 'K'), 'kelvin': (Q(1), Q(0), 'K'), 'kelvins': (Q(1), Q(0), 'K'),
    '°C': (Q(1), Q('273.15'), '°C'), '℃': (Q(1), Q('273.15'), '°C'),
    'degC': (Q(1), Q('273.15'), '°C'), 'celsius': (Q(1), Q('273.15'), '°C'),
    '°F': (Q(5,9), Q(45967,180), '°F'), '℉': (Q(5,9), Q(45967,180), '°F'),
    'degF': (Q(5,9), Q(45967,180), '°F'), 'fahrenheit': (Q(5,9), Q(45967,180), '°F'),
}
TEMP_LOOKUP = dict(TEMP_UNITS)

METRIC_ALIASES = {
    'concentration': 'concentration', 'mass_concentration': 'concentration', '质量浓度': 'concentration',
    '浓度': 'concentration', 'concentration_value': 'concentration',
    'loading': 'loading', 'areal_loading': 'loading', 'surface_loading': 'loading',
    'areal_density': 'loading', 'surface_density': 'loading',
    '面载量': 'loading', '面密度': 'loading', '表面载量': 'loading', '面负载': 'loading',
    'temperature': 'temperature', 'temp': 'temperature', '温度': 'temperature',
    'delta_temperature': 'delta_temperature', 'dt': 'delta_temperature', 'temp_diff': 'delta_temperature',
    'δt': 'delta_temperature', 'ΔT': 'delta_temperature', 'ΔTemperature': 'delta_temperature',
    'temperature_difference': 'delta_temperature', 'temperature difference': 'delta_temperature',
    '温差': 'delta_temperature', '温度差': 'delta_temperature',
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
_CONTRACT_ALIAS_EXTRA = {}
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
        for _alias, _target in (_cfg.get('metric_aliases') or {}).items():
            if isinstance(_alias, str) and isinstance(_target, str) and _target:
                METRIC_ALIASES.setdefault(_alias, _target)
        for _canon, _aliases in (_cfg.get('output_contract_aliases') or {}).items():
            if isinstance(_canon, str) and isinstance(_aliases, list):
                for _a in _aliases:
                    if isinstance(_a, str):
                        _CONTRACT_ALIAS_EXTRA[re.sub(r'[^a-z0-9]+', '', _a.lower())] = _canon
        for _name, _spec in (_cfg.get('extra_units') or {}).items():
            try:
                if isinstance(_spec, dict) and isinstance(_spec.get('factor'), str):
                    _base = UNIT_BASES.get(_spec.get('base', '')) or UNIT_BASES.get('g')
                    UNIT_BASES[_name] = (tuple(_spec['dim']), Q(_spec['factor']), bool(_spec.get('prefixable', False)))
            except Exception:
                pass
        for _alias, _target in (_cfg.get('unit_aliases') or {}).items():
            if isinstance(_alias, str) and isinstance(_target, str) and _target in UNIT_BASES:
                UNIT_BASES[_alias] = UNIT_BASES[_target]
except Exception:
    pass

# Rebuild the case-insensitive index after registry aliases/units are merged so
# forms such as WT.% or prefixed aliases resolve consistently with built-ins.
UNIT_BASES_LOWER.clear()
for _name, _spec in UNIT_BASES.items():
    if _name.islower() or _name in ('percent',):
        UNIT_BASES_LOWER[_name.lower()] = _spec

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
    'wt%': 'wt%', 'wt.%': 'wt%', '重量%': 'wt%', '质量%': 'wt%',
    'vol%': 'vol%', '体积%': 'vol%',
}
_CN_UNIT_WORDS = (
    ('毫摩尔', 'mmol'), ('微摩尔', 'μmol'), ('摩尔', 'mol'),
    ('毫克', 'mg'), ('微克', 'μg'), ('纳克', 'ng'), ('皮克', 'pg'), ('千克', 'kg'), ('公斤', 'kg'), ('克', 'g'),
    ('毫升', 'mL'), ('微升', 'μL'), ('升', 'L'), ('公升', 'L'),
    ('平方厘米', 'cm²'), ('平方毫米', 'mm²'), ('平方米', 'm²'),
    ('立方米', 'm³'), ('立方厘米', 'cm³'),
    ('厘米', 'cm'), ('毫米', 'mm'), ('米', 'm'),
    ('小时', 'h'), ('分钟', 'min'), ('秒', 's'), ('天', 'd'),
    ('开尔文', 'K'), ('摄氏度', '°C'), ('华氏度', '°F'),
    ('千焦', 'kJ'), ('焦耳', 'J'), ('兆帕', 'MPa'), ('千帕', 'kPa'), ('帕斯卡', 'Pa'),
)

def _translate_cn_unit(text):
    s = str(text).strip().replace('µ', 'μ')
    if not any('\u4e00' <= ch <= '\u9fff' for ch in s):
        return CN_UNIT_ALIASES.get(s, s)
    if s in CN_UNIT_ALIASES:
        return CN_UNIT_ALIASES[s]
    t = s.replace('每', '/').replace('／', '/').replace('（', '(').replace('）', ')')
    for cn, sym in _CN_UNIT_WORDS:
        t = t.replace(cn, sym)
    t = re.sub(r'\s+', ' ', t).strip()
    return CN_UNIT_ALIASES.get(t, t)

def _canonical_unit_text(text):
    return _translate_cn_unit(text)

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

def _fraction_basis(value):
    """Classify mass/volume/mole fraction basis from a unit, metric or basis field."""
    if value is None:
        return ''
    s = str(value).strip().lower().replace('µ', 'μ')
    if not s:
        return ''
    s2 = s.replace(' ', '').replace('_', '').replace('-', '')
    if ('质量分数' in s or '重量分数' in s or '质量百分' in s or '重量百分' in s
            or 'wt%' in s or 'wt.%' in s or '重量%' in s or '质量%' in s or 'w/w' in s
            or 'massfraction' in s2 or 'weightfraction' in s2 or 'mass%' in s):
        return 'mass'
    if ('体积分数' in s or '体积百分' in s or 'vol%' in s or 'v/v' in s or 'v%' in s
            or 'volumefraction' in s2):
        return 'volume'
    if ('摩尔分数' in s or 'mol%' in s or 'molefraction' in s2 or 'mole%' in s):
        return 'mole'
    if s in ('mass', 'weight', 'wt', 'w', '质量', '重量', '质量基准', '重量基准'):
        return 'mass'
    if s in ('volume', 'vol', 'v', '体积', '体积基准'):
        return 'volume'
    if s in ('mole', 'mol', '摩尔', '摩尔基准'):
        return 'mole'
    return ''

def _target_units_from_task(task):
    found = []
    patterns = (
        r'(?:统一|归一|换算|转换|规范)(?:为|到|成|至)?\s*(.{1,40}?)(?=[，,。；;、\n]|允许|并|或|的|$|[\u4e00-\u9fff])',
        r'(?:以|用)\s*(.{1,24}?)\s*表示',
        r'target(?:\s+unit)?\s*[:=]?\s*(.{1,24}?)(?=[，,。；;、\n\s]|$)',
        r'(?:convert(?:ed)?|normaliz(?:e|ed)|normalis(?:e|ed)|report(?:ed)?|express(?:ed)?|standardiz(?:e|ed))(?:\s+[A-Za-z][\w-]*){0,4}\s+(?:to|in|as)\s+(.{1,24}?)(?=[,.;\n\s]|$)',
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
    src_basis = _fraction_basis(usym) or _fraction_basis(mcanon)
    target = None
    for t in targets:
        try:
            tdims, tfactor = parse_unit(t)
        except Exception:
            continue
        if tdims == src_dims:
            tbasis = _fraction_basis(t)
            if src_basis and tbasis and src_basis != tbasis:
                continue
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
    tgt_basis = _fraction_basis(target)
    if src_basis and tgt_basis and src_basis != tgt_basis:
        raise ValueError('fraction basis mismatch')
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
    op, value, high = left[:3]
    other, lower, _ = right[:3]
    if op in ('>', '≥') or other in ('<', '≤'):
        return False
    upper = high if high is not None else value
    return upper < lower or (upper == lower and (op == '<' or other == '>'))

def _is_surrogate(ch):
    return 0xD800 <= ord(ch) <= 0xDFFF

def _sanitize_text(value):
    """Replace lone Unicode surrogates so UTF-8 JSON writing never crashes."""
    if isinstance(value, str):
        if any(_is_surrogate(ch) for ch in value):
            return ''.join('\ufffd' if _is_surrogate(ch) else ch for ch in value)
        return value
    if isinstance(value, list):
        return [_sanitize_text(x) for x in value]
    if isinstance(value, tuple):
        return [_sanitize_text(x) for x in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out[_sanitize_text(k) if isinstance(k, str) else k] = _sanitize_text(v)
        return out
    return value

class _DupDict(dict):
    """dict that remembers duplicate keys seen while decoding one JSON object."""
    def __init__(self, pairs=()):
        super().__init__()
        self.dup_pairs = []
        for key, value in pairs:
            if key in self:
                existing = None
                for item in self.dup_pairs:
                    if item[0] == key:
                        existing = item
                        break
                if existing is None:
                    existing = (key, [self[key]])
                    self.dup_pairs.append(existing)
                existing[1].append(value)
            self[key] = value

def _pairs_hook(pairs):
    return _DupDict(pairs)

def _contains_surrogate(value):
    if isinstance(value, str):
        return any(_is_surrogate(ch) for ch in value)
    if isinstance(value, list):
        return any(_contains_surrogate(x) for x in value)
    if isinstance(value, dict):
        return any((_contains_surrogate(k) if isinstance(k, str) else False) or _contains_surrogate(v)
                   for k, v in value.items())
    return False

def _short_repr(value):
    try:
        text = json.dumps(_sanitize_text(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return text if len(text) <= 80 else text[:77] + '...'

def _collect_duplicate_keys(value, prefix=''):
    found = []
    if isinstance(value, _DupDict):
        for key, values in value.dup_pairs:
            path = (prefix + '.' + str(key)) if prefix else str(key)
            found.append(path + '=' + _short_repr(values))
    if isinstance(value, dict):
        for key, item in value.items():
            path = (prefix + '.' + str(key)) if prefix else str(key)
            found.extend(_collect_duplicate_keys(item, path))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            found.extend(_collect_duplicate_keys(item, prefix + '[' + str(idx) + ']'))
    return found

def _json_safe(value):
    """Replace non-finite floats and lone surrogates inside raw evidence."""
    if isinstance(value, float):
        if math.isnan(value):
            return 'NaN', True
        if math.isinf(value):
            return ('Infinity' if value > 0 else '-Infinity'), True
        return value, False
    if isinstance(value, str):
        if any(_is_surrogate(ch) for ch in value):
            return _sanitize_text(value), True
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
            nk = _sanitize_text(k) if isinstance(k, str) else k
            if isinstance(k, str) and nk != k:
                changed = True
            v, c = _json_safe(item)
            out[nk] = v
            changed = changed or c
        return out, changed
    return value, False

_ND_TOKENS = {'nd', 'n.d.', 'n.d', 'not detected', 'not detectable', 'not measurable', 'undetectable', 'bdl'}
_MISSING_TOKENS = {'', '—', '–', '-', '--', 'na', 'n/a', 'none', 'null', 'nil', 'missing',
                   'unknown', 'not reported', 'nr', 'not available', 'not specified', 'unspecified', '?'}

_PARENT_SOURCE_KEYS = ('source','paper','publication','reference','ref','来源','文献','论文')
_PARENT_DOI_KEYS = ('doi','DOI','Doi','doi_url','DOI_URL','文献DOI','论文DOI','DOI号')
_PARENT_PAPER_KEYS = ('paper_id','paper_no','paper_number','paper_code','paper','文献编号','论文编号','文献ID','论文ID')
_PARENT_TABLE_KEYS = ('table_id','table','table_no','table_name','表号','表编号')
_RECORD_KEYS = ('records','rows','items','measurements','records_list')

def _collect_parent_meta(obj, include_table=True):
    meta = {}
    if isinstance(obj, dict):
        keys = _PARENT_SOURCE_KEYS + _PARENT_DOI_KEYS + _PARENT_PAPER_KEYS
        if include_table:
            keys += ('source_id','publication_id') + _PARENT_TABLE_KEYS
        for key in keys:
            if key in obj and _present(obj[key]):
                meta[key] = obj[key]
    return meta

def _first_meta(meta, keys):
    for key in keys:
        if key in meta and _present(meta.get(key)):
            return meta[key]
    return None

def _extract_records(data):
    issues = []
    records, row_parents = [], []
    primary_key = None
    for key in _RECORD_KEYS:
        if isinstance(data.get(key), list):
            primary_key = key
            break
    if primary_key is not None:
        meta = _collect_parent_meta(data)
        for rec in data[primary_key]:
            records.append(rec)
            row_parents.append(meta)
    elif isinstance(data.get('data'), list):
        meta = _collect_parent_meta(data)
        for rec in data['data']:
            records.append(rec)
            row_parents.append(meta)
    else:
        if 'records' in data:
            issues.append('records container is not a list')
        elif not any(k in data for k in _RECORD_KEYS + ('data',)):
            issues.append('records container missing')
    for key in ('supplement','supplementary','supplemental','supplement_tables','tables','sheets',
                'additional_records','extra_records','appendix','appendices','data'):
        if key == primary_key:
            continue
        val = data.get(key)
        if not isinstance(val, list) or not val:
            continue
        table_objs = [it for it in val if isinstance(it, dict) and
                      any(isinstance(it.get(k), list) for k in _RECORD_KEYS)]
        if table_objs:
            for ti, table in enumerate(val, 1):
                if not isinstance(table, dict):
                    continue
                sub = None
                for k in _RECORD_KEYS:
                    if isinstance(table.get(k), list):
                        sub = table[k]
                        break
                if sub is None:
                    continue
                meta = dict(_collect_parent_meta(data))
                meta.update(_collect_parent_meta(table))
                if _first_meta(meta, _PARENT_TABLE_KEYS) is None:
                    label = table.get('name') or table.get('id') or f'{key}:{ti}'
                    meta['table_id'] = label
                for rec in sub:
                    records.append(rec)
                    row_parents.append(meta)
        elif all(isinstance(it, dict) for it in val):
            meta = dict(_collect_parent_meta(data))
            if _first_meta(meta, _PARENT_TABLE_KEYS) is None:
                meta['table_id'] = key
            for rec in val:
                records.append(rec)
                row_parents.append(meta)
    return records, row_parents, issues

def clean(data, task_text=''):
    if isinstance(data, list):
        data = {'records': data}
    if not isinstance(data, dict):
        data = {'records': []}
    records, row_parents, input_issues = _extract_records(data)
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
    basis_rows = []
    review, rules, groups = set(), {}, defaultdict(list)
    ids, id_conflicts = [], []
    for raw in records:
        value, _, conflict = pick(raw, 'record_id')
        ids.append(value)
        id_conflicts.append(conflict)
    reserved = Counter(v for v in ids if type(v) is int or isinstance(v, str) and v.strip())
    for i, raw in enumerate(records, 1):
        r = raw if isinstance(raw, dict) else {}
        raw_dups = _collect_duplicate_keys(raw)
        raw_surrogate = _contains_surrogate(raw)
        safe_raw, raw_changed = _json_safe(raw)
        rid = ids[i - 1]
        replaced = type(rid) not in (str, int) or reserved[rid] != 1
        if replaced:
            rid = f'@{i}'
            while rid in reserved:
                rid += '_'
        pmeta = row_parents[i - 1] if i - 1 < len(row_parents) else {}
        p_source_raw = _first_meta(pmeta, _PARENT_SOURCE_KEYS)
        p_doi_raw = _first_meta(pmeta, _PARENT_DOI_KEYS)
        p_paper_raw = _first_meta(pmeta, _PARENT_PAPER_KEYS)
        p_table_raw = _first_meta(pmeta, _PARENT_TABLE_KEYS)
        parent_bad = any(v is not None and (isinstance(v, (bool, dict, list)) or type(v) not in (str, int) or not str(v).strip())
                         for v in (p_source_raw, p_doi_raw, p_paper_raw, p_table_raw))
        row_source_raw, _, source_conflict = pick(r, 'source')
        doi_value, _, doi_alias_conflict = pick(r, 'doi')
        paper_value, _, paper_conflict = pick(r, 'paper_id')
        if paper_value is None:
            paper_value = r.get('paper')
        if row_source_raw is not None:
            source_value = row_source_raw
        elif _present(doi_value):
            source_value = doi_value
        elif p_doi_raw is not None:
            source_value = p_doi_raw
        elif paper_value is not None:
            source_value = paper_value
        elif p_source_raw is not None:
            source_value = p_source_raw
        else:
            source_value = p_paper_raw
        source = normalize_source(source_value)
        row_doi = normalize_source(doi_value) if _present(doi_value) else ''
        parent_doi = normalize_source(p_doi_raw) if p_doi_raw is not None else ''
        doi = row_doi or parent_doi
        paper = paper_value if _present(paper_value) else p_paper_raw
        if paper is not None and (type(paper) not in (str, int) or not str(paper).strip()):
            paper = None
            parent_bad = True
        parent_conflict = False
        if parent_doi and row_doi and parent_doi != row_doi:
            parent_conflict = True
        if _present(row_source_raw) and re.match(r'^10\.\d+/', normalize_source(row_source_raw)):
            row_src_doi = normalize_source(row_source_raw)
            if parent_doi and row_src_doi != parent_doi:
                parent_conflict = True
        if p_paper_raw is not None and paper is not None and str(p_paper_raw) != str(paper):
            parent_conflict = True
        bad_source = (source_conflict or doi_alias_conflict or paper_conflict or parent_bad or parent_conflict
                      or any(isinstance(r.get(k), (bool, dict, list)) for k in
                             set(FIELD_ALIASES['source'] + FIELD_ALIASES['doi'] + FIELD_ALIASES['paper_id']
                                 + FIELD_ALIASES['source_id'] + FIELD_ALIASES['table_id'])))
        if not source and not doi:
            bad_source = True
        source_id, _, source_id_conflict = pick(r, 'source_id')
        table_id, _, table_id_conflict = pick(r, 'table_id')
        if table_id is None and p_table_raw is not None:
            table_id = p_table_raw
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
        basis_value, _, basis_alias_conflict = pick(r, 'basis')
        unit_basis = _fraction_basis(unit_values[0]) if unit_values else ''
        metric_basis = _fraction_basis(metric)
        field_basis = _fraction_basis(basis_value) if basis_value is not None else ''
        if basis_value is not None and not field_basis:
            field_basis = str(basis_value).strip().lower()
        bad_basis = (basis_alias_conflict or any(a and b and a != b for a, b in (
            (unit_basis, metric_basis), (unit_basis, field_basis), (metric_basis, field_basis))))
        basis = unit_basis or field_basis or metric_basis or ''
        fraction_like = bool(basis or unit_basis or metric_basis or
            (isinstance(metric, str) and any(t in metric.lower() for t in
                ('fraction', 'ratio', 'proportion', 'percent', 'percentage', '分数', '比例', '含量'))) or
            (unit_values and str(unit_values[0]).strip().lower() in
                ('%', 'percent', 'wt%', 'wt.%', 'vol%', 'ppm', 'ppb', 'ppt', '1', 'fraction')))
        x = dict(id=rid, raw=safe_raw, entity=entity, metric=metric, unit=unit_raw, op='unknown', value=None, high=None, sd=None)
        if type(p_doi_raw) in (str, int):
            x['parent_doi'] = p_doi_raw
        if type(p_source_raw) in (str, int):
            x['parent_source'] = p_source_raw
        if type(p_paper_raw) in (str, int):
            x['parent_paper_id'] = p_paper_raw
        if type(p_table_raw) in (str, int):
            x['parent_table_id'] = p_table_raw
        rows.append(x)
        reason = ['invalid entity or metric'] if invalid_identity else []
        if ambiguous:
            invalid_identity = True
            reason.append('conflicting entity aliases')
        if bad_source:
            reason.append('invalid or conflicting publication identifiers')
        if parent_conflict:
            reason.append('parent and row source identifiers conflict')
        if raw_surrogate:
            reason.append('invalid Unicode surrogate in raw')
        elif raw_changed:
            reason.append('non-finite numeric value in raw')
        if raw_dups:
            reason.append('duplicate JSON key in raw: ' + '; '.join(raw_dups))
        if replaced:
            reason.append('missing, invalid or repeated record_id')
            x['input_row'] = i
        if id_conflicts[i - 1]:
            reason.append('conflicting record_id aliases')
            review.add(rid)
        if bad_basis:
            reason.append('conflicting fraction basis')
        orig_val_text = None
        display_u = None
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
            if not basis:
                basis = _fraction_basis(target_unit)
            display_u = _display_unit(unit_raw) if unit_raw is not None else ''
            display_u = _translate_cn_unit(display_u)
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
            if vals:
                orig_val_text = vals[0] if len(set(vals)) == 1 else ' | '.join(dict.fromkeys(vals))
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
            if (not invalid_context and not bad_source and not invalid_identity and not bad_basis
                    and not (sd_conflict or se_conflict) and not raw_surrogate and not raw_dups
                    and all(v is not None and str(v).strip() for v in key[:3])):
                key.extend([paper, doi])
                if table_relevant:
                    key.extend(context)
                else:
                    key.append(source_id)
                key.extend(extras)
                base_key = json.dumps(key, sort_keys=True, default=str)
                unit_sig = _unit_signature(x['unit']) if x.get('unit') is not None else None
                basis_rows.append((rid, base_key, basis, fraction_like))
                key.extend([basis, unit_sig])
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
                            strictly_before(previous, current) or strictly_before(current, previous)):
                        relations.append([other, rid, 'conflict'])
                        review.update([other, rid])
                group.append((rid, op, (lo, hi, sd)))
        except (ValueError, KeyError, OverflowError) as exc:
            rule = 'retain'
            rules[rule] = 'Keep raw evidence without inferring missing values or merging unresolved records.'
            reason.append(str(exc))
        if basis:
            x['basis'] = basis
        if reason:
            review.add(rid)
        change = dict(id=rid, rule_id=rule, input_row=i, reasons=reason)
        if source:
            change['source'] = source
        if paper is not None:
            change['paper_id'] = paper
        elif doi:
            change['doi'] = doi
        if orig_val_text is not None:
            change['original_value'] = orig_val_text
        if display_u:
            change['original_unit'] = display_u
        if x.get('unit') is not None:
            change['target_unit'] = x['unit']
        if x.get('value') is not None:
            change['normalized_value'] = x['value']
        if x.get('high') is not None:
            change['normalized_high'] = x['high']
        if x.get('sd') is not None:
            change['normalized_sd'] = x['sd']
        changes.append(change)
    change_by_id = {c['id']: c for c in changes}
    known_basis = defaultdict(set)
    for rid, bkey, b, fl in basis_rows:
        if b:
            known_basis[bkey].add(b)
    for rid, bkey, b, fl in basis_rows:
        if fl and not b and known_basis.get(bkey):
            review.add(rid)
            ch = change_by_id.get(rid)
            if ch is not None and 'fraction basis missing or unknown; not merged' not in ch.get('reasons', []):
                ch.setdefault('reasons', []).append('fraction basis missing or unknown; not merged')
    uncertainty = 'Disjoint readings require review. Overlap alone does not imply duplication. No imputation or cross-dimensional inference.'
    if input_issues:
        uncertainty += ' Input issues: ' + '; '.join(input_issues) + '.'
    raw_field_names = set()
    for rec in records:
        if isinstance(rec, dict):
            for field_name in rec.keys():
                if isinstance(field_name, str) and field_name:
                    raw_field_names.add(field_name)
    field_mapping, unmapped_fields = {}, []
    for field_name in sorted(raw_field_names):
        targets = [field for field, aliases in FIELD_ALIASES.items() if field_name in aliases]
        if len(targets) == 1:
            field_mapping[field_name] = targets[0]
        elif targets:
            field_mapping[field_name] = targets
        else:
            field_mapping[field_name] = None
            unmapped_fields.append(field_name)
    input_fields = sorted(raw_field_names)
    result = dict(case_id=data.get('case_id'), rows=rows, changes=changes, relations=relations,
        sources=sources, rules=rules, review=[x['id'] for x in rows if x['id'] in review],
        status='partial' if review or not rows or input_issues else 'success',
        uncertainty=uncertainty)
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
        'fieldmapping': 'field_mapping', 'columnmapping': 'field_mapping',
        'mapping': 'field_mapping', 'fieldmap': 'field_mapping', 'fielddictionary': 'field_mapping',
        'unmappedfields': 'unmapped_fields', 'unmapped': 'unmapped_fields',
        'extrafields': 'unmapped_fields', 'unknownfields': 'unmapped_fields',
        'inputfields': 'input_fields', 'sourcefields': 'input_fields',
        'evidence': 'changes', 'evidencerecords': 'changes', 'provenance': 'changes',
        'traceability': 'changes', 'audittrail': 'changes',
    }
    contract_alias_cn = {
        '清洗后记录': 'rows', '清洗结果': 'rows', '数据表': 'rows', '记录': 'rows', '行': 'rows',
        '变更记录': 'changes', '修改记录': 'changes', '审计记录': 'changes',
        '待确认': 'review', '待确认清单': 'review', '人工复核': 'review', '复核': 'review',
        '关系': 'relations', '重复关系': 'relations', '规则': 'rules', '规则库': 'rules',
        '来源': 'sources', '来源列表': 'sources', '状态': 'status', '不确定性': 'uncertainty',
        '案例编号': 'case_id', '行数': 'row_count', '复核数': 'review_count',
        '来源数': 'source_count', '关系数': 'relation_count', '变更数': 'change_count',
        '字段映射': 'field_mapping', '未映射字段': 'unmapped_fields', '输入字段': 'input_fields',
        '证据': 'changes', '来源定位': 'changes',
    }
    unsupported = []
    for key in contract_keys:
        if key in result:
            continue
        nk = norm_key(key)
        alias = contract_alias_cn.get(str(key).strip()) or contract_aliases.get(nk)
        if alias is None:
            alias = _CONTRACT_ALIAS_EXTRA.get(nk)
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
        elif alias == 'field_mapping':
            result[key] = field_mapping
        elif alias == 'unmapped_fields':
            result[key] = unmapped_fields
        elif alias == 'input_fields':
            result[key] = input_fields
        else:
            unsupported.append(key)
    if unsupported:
        result.update({k: None for k in unsupported})
        result.update(status='partial', unsupported_fields=unsupported)
    return result

def _salvage_case_contract(raw_text):
    case_id = None
    contract_keys = []
    if not isinstance(raw_text, str):
        return case_id, contract_keys
    m = re.search(r'"case_id"\s*:\s*("(?:[^"\\]|\\.)*")', raw_text)
    if m:
        try:
            value = json.loads(m.group(1))
            if type(value) in (str, int):
                case_id = value
        except Exception:
            pass
    m = re.search(r'"output_contract"\s*:\s*\[(.*?)\]', raw_text, re.S)
    if m:
        for token in re.findall(r'"(?:[^"\\]|\\.)*"', m.group(1)):
            try:
                value = json.loads(token)
            except Exception:
                continue
            if isinstance(value, str) and value.strip() and value not in contract_keys:
                contract_keys.append(value.strip())
    return case_id, contract_keys

def failed_result(message):
    return dict(case_id=None, rows=[], changes=[], relations=[], sources=[], rules={},
        review=[], status='failed', uncertainty='Input could not be parsed or processed: ' + message,
        error=message)

def failed_result_with_contract(raw_text, message):
    result = failed_result(message)
    case_id, contract_keys = _salvage_case_contract(raw_text)
    if case_id is not None:
        result['case_id'] = case_id
    defaults = {'rows': [], 'changes': [], 'relations': [], 'sources': [], 'rules': {},
                'review': [], 'status': 'failed',
                'uncertainty': result['uncertainty'], 'case_id': result['case_id'],
                'row_count': 0, 'review_count': 0, 'source_count': 0,
                'relation_count': 0, 'change_count': 0}
    for key in contract_keys:
        if key not in result:
            result[key] = defaults.get(key, None)
    return result

def _json_payload(result):
    safe = _sanitize_text(result)
    try:
        return json.dumps(safe, ensure_ascii=False, allow_nan=False, indent=2)
    except (TypeError, ValueError) as exc:
        safe, _ = _json_safe(safe)
        try:
            return json.dumps(_sanitize_text(safe), ensure_ascii=False, allow_nan=False, indent=2)
        except (TypeError, ValueError):
            return json.dumps(failed_result('result serialization failed: ' + str(exc)),
                              ensure_ascii=False, allow_nan=False, indent=2)

def _write_file(dst, payload):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name('.' + dst.name + '.' + str(os.getpid()) + '.tmp')
    try:
        tmp.write_text(payload, encoding='utf-8')
        os.replace(tmp, dst)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass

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
        data = json.loads(raw_text, parse_constant=lambda token: token, object_pairs_hook=_pairs_hook)
        result = clean(data, extra_task)
        if isinstance(data, dict) and result.get('case_id') is None:
            for key in ('id', 'caseId', 'case'):
                if data.get(key) is not None:
                    result['case_id'] = data.get(key)
                    break
        payload = _json_payload(result)
    except Exception as exc:
        raw_text = raw_text if 'raw_text' in locals() else ''
        payload = _json_payload(failed_result_with_contract(raw_text, str(exc)))
    if dst is None:
        sys.stdout.write(payload + '\n')
    else:
        try:
            _write_file(dst, payload)
        except Exception as exc:
            _write_file(dst, _json_payload(failed_result('cannot write output: ' + str(exc))))
