import json, re, sys, math
from fractions import Fraction as Q
from pathlib import Path
from collections import Counter, defaultdict

units = {
    'concentration': ('mg/L', {'mg/L':1,'g/L':1000,'μg/L':Q(1,1000),'ng/mL':Q(1,1000),'μg/mL':1}),
    'loading': ('g/m²', {'g/m²':1,'mg/cm²':10,'μg/cm²':Q(1,100),'mg/m²':Q(1,1000)}),
    'temperature': ('K', {'K':1,'°C':1,'°F':Q(5,9)})
}
units['delta_temperature'] = units['temperature']
num = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'

def number(s):
    if not re.fullmatch(num,s) or len(s)>300 or ('e' in s.lower() and abs(int(s.lower().split('e')[1]))>300):
        raise ValueError('invalid numeric format')
    return Q(s)

def normalize_source(value):
    if type(value) not in (str, int):
        return ''
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', str(value).strip().lower())

def valid_condition(value):
    if isinstance(value, dict):
        return bool(value) and all(k.strip() and valid_condition(v) for k,v in value.items())
    if isinstance(value, list):
        return bool(value) and all(map(valid_condition, value))
    return type(value) in (int,float) or isinstance(value,str) and bool(value.strip())

def strictly_before(left, right):
    """All admissible values of left are below every value of right."""
    op, value, high = left
    other, lower, _ = right
    if op in ('>', '≥') or other in ('<', '≤'):
        return False
    upper = high if high is not None else value
    return upper < lower or (upper == lower and (op == '<' or other == '>'))

def clean(data):
    task = data.get('task','')
    # A detection threshold need not constrain a separately reported estimate.
    compare_bounds = data.get('same_measurement', bool(re.search(
        r'(?:^|[，,。；;\s])同(?:一|次)测量(?:的重复摘录)?(?:$|[，,。；;\s])', task))) is True
    declarations = re.sub(r'(?:不|未|禁|无)(?:使用|采用|用|是|为|允许)?\s*(?:英文)?(?:逗号小数|千分位)', '', task)
    decimal = '逗号小数' in declarations
    grouped = '千分位' in declarations
    literal = num
    if decimal and not grouped:
        literal = num.replace(r'\.', '[.,]')
    elif grouped and not decimal:
        literal = r'[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|' + num
    def parse(t):
        t = str(t).strip().replace('−','-')
        if not re.fullmatch(literal,t):
            raise ValueError('invalid numeric format')
        return number(t.replace(',', '.' if decimal else ''))
    aliases = dict(data.get('entity_aliases',{}))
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
    bounds = re.search(r'允许\[('+num+r'),\s*('+num+r')\]',task)
    rows, changes, relations, sources = [], [], [], []
    review, rules, groups = set(), {}, defaultdict(list)
    ids = [r.get('record_id') if isinstance(r,dict) else None for r in data['records']]
    reserved = Counter(v for v in ids if type(v) is int or isinstance(v,str) and v.strip())
    for i,raw in enumerate(data['records'],1):
        r = raw if isinstance(raw,dict) else {}
        rid = ids[i-1]
        replaced = type(rid) not in (str,int) or reserved[rid] != 1
        if replaced:
            rid = f'@{i}'
            while rid in reserved:
                rid += '_'
        source = normalize_source(r.get('source'))
        doi = normalize_source(r.get('doi'))
        paper = r.get('paper_id')
        bad_source = any(isinstance(r.get(k), (bool, dict, list))
                         for k in ('source','doi','paper_id','source_id','table_id'))
        context = [r.get(k) for k in ('source_id','table_id')]
        if any(v is not None and (type(v) not in (str,int) or not str(v).strip()) for v in context):
            bad_source = True
        if doi and re.match(r'^10\.\d+/', source) and doi != source:
            bad_source = True
        if source and source not in sources:
            sources.append(source)
        entity = r.get('entity')
        ambiguous = isinstance(entity, str) and entity in conflicts
        if isinstance(entity, str) and not ambiguous:
            entity = aliases.get(entity, entity)
        invalid_identity = isinstance(entity, (dict, list, bool)) or isinstance(r.get('metric'), (dict, list, bool))
        metric = r.get('metric')
        if metric in ('ΔT','ΔTemperature'):
            metric = 'delta_temperature'
        symbols = {str(r[k]).strip().replace('µ','μ').replace('cm2','cm²').replace('m2','m²')
                   for k in ('unit','量纲','单位') if r.get(k) is not None and str(r[k]).strip()}
        u = next(iter(symbols)) if len(symbols)==1 else ''
        x = dict(id=rid,raw=raw,entity=entity,metric=metric,unit=r.get('unit'),op='unknown',value=None,high=None,sd=None)
        rows.append(x)
        reason = ['invalid entity or metric'] if invalid_identity else []
        if ambiguous:
            invalid_identity = True
            reason.append('conflicting entity aliases')
        if bad_source:
            reason.append("invalid or conflicting publication identifiers")
        if replaced:
            reason.append('missing, invalid or repeated record_id')
            x['input_row'] = i
        try:
            if not isinstance(raw,dict):
                raise ValueError('invalid row')
            if len(symbols)>1:
                raise ValueError('conflicting units')
            if not isinstance(metric, str):
                raise ValueError('missing or invalid metric')
            target, scales = units[metric]
            scale = scales[u]
            absolute = metric=='temperature'
            start = 32 if absolute and u=='°F' else 0
            offset = Q('273.15') if absolute and u!='K' else 0
            rule = metric+'_'+u
            rules[rule] = f'{u} → {target}: (x−{start})×{scale}+{offset}, SD×{scale}. Exact rational comparison, binary64 export.'
            x['unit'] = target
            vals = {str(r[k]).strip() for k in ('value','val','result','读数','数值') if r.get(k) is not None and str(r[k]).strip()}
            if len(vals)>1:
                raise ValueError('conflicting values')
            s = next(iter(vals),'').replace('−','-')
            if s in ('ND','—','','NA','N/A'):
                x['op'] = 'ND' if s=='ND' else 'missing'
                raise ValueError(x['op'])
            m = re.fullmatch(r'(<=|>=|[<≤>≥=])?\s*('+literal+r')(?:\s*[–~]\s*('+literal+r'))?',s)
            if not m or (m[1] and m[3]):
                raise ValueError('ambiguous expression')
            op = 'range' if m[3] else {'<=':'≤','>=':'≥'}.get(m[1],m[1] or '=')
            def convert(t):
                return (parse(t)-start)*scale+offset
            lo = convert(m[2])
            hi = convert(m[3]) if m[3] else None
            sd = parse(r['sd'])*scale if r.get('sd') not in (None,'') else None
            se = parse(r['se'])*scale if r.get('se') not in (None,'') else None
            out = [float(v) if v is not None else None for v in (lo,hi,sd,se)]
            if any(v is not None and not math.isfinite(v) for v in out):
                raise ValueError('overflow')
            x.update(op=op,value=out[0],high=out[1],sd=out[2])
            if se is not None:
                x['se'] = out[3]
                rules[rule] = rules[rule].replace('SD×','SD and SE×')
            if hi is not None and hi<lo or any(v is not None and v<0 for v in (sd,se)):
                raise ValueError('invalid interval or dispersion')
            if bounds:
                lower, upper = map(number, bounds.groups())
                if lower > upper:
                    raise ValueError('invalid allowed range')
                if op in ('<','≤'):
                    outside = lo < lower or (lo == lower and op == '<')
                elif op in ('>','≥'):
                    outside = lo > upper or (lo == upper and op == '>')
                elif hi is not None and ('无交集' in task or data.get('range_policy') == 'disjoint'):
                    outside = hi < lower or lo > upper
                else:
                    outside = lo < lower or (hi if hi is not None else lo) > upper
                if outside:
                    reason.append('outside allowed range')
            key = [source,entity,metric,r.get('experiment_id'),r.get('sample_id'),r.get('condition')]
            invalid_context = [k for k in ('experiment_id','sample_id')
                               if type(r.get(k)) not in (str,int) or not str(r[k]).strip()]
            if not valid_condition(r.get('condition')):
                invalid_context.append('condition')
            if invalid_context:
                reason.append('unresolved context: ' + ', '.join(invalid_context))
            if not invalid_context and not bad_source and not invalid_identity and all(v is not None and str(v).strip() for v in key[:3]):
                key.extend([paper, doi, *context])
                key.extend(r.get(k) for k in ('statistic','n','replicate','timepoint','ci_level'))
                group = groups[json.dumps(key,sort_keys=True),se]
                current = (op,lo,hi)
                for other,kind,values in group:
                    previous = (kind,values[0],values[1])
                    if op==kind and values==(lo,hi,sd):
                        relations.append([other,rid,'duplicate'])
                    elif op==kind=='=' or (compare_bounds and (
                            strictly_before(previous,current) or strictly_before(current,previous))):
                        relations.append([other,rid,'conflict'])
                        review.update([other,rid])
                group.append((rid,op,(lo,hi,sd)))
        except (ValueError,KeyError,OverflowError) as exc:
            rule = 'retain'
            rules[rule] = 'Keep raw evidence without inferring missing values or merging unresolved records.'
            reason.append(str(exc))
        if reason:
            review.add(rid)
        changes.append(dict(id=rid,rule_id=rule,reasons=reason))
    result = dict(case_id=data.get('case_id'),rows=rows,changes=changes,relations=relations,
        sources=sources,rules=rules,review=[x['id'] for x in rows if x['id'] in review],
        status='partial' if review or not rows else 'success',
        uncertainty='Disjoint readings require review. Overlap alone does not imply duplication. No imputation or cross-dimensional inference.')
    contract = data.get('output_contract', [])
    if 'source_count' in contract:
        result['source_count'] = len(sources)
    if 'row_count' in contract:
        result['row_count'] = len(rows)
    if 'review_count' in contract:
        result['review_count'] = len(result['review'])
    extra = [k for k in contract if k not in result]
    if extra:
        result.update({k: None for k in extra})
        result.update(status='partial',unsupported_fields=extra)
    return result

if __name__=='__main__':
    src,dst = map(Path,sys.argv[1:])
    result = clean(json.loads(src.read_text(encoding='utf-8-sig')))
    dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
