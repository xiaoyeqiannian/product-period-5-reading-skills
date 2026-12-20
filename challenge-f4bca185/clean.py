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

def unit_symbol(value):
    return str(value).strip().replace('µ','μ').replace('cm2','cm²').replace('m2','m²')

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
    if isinstance(data, list):
        data = {'records': data}
    if not isinstance(data, dict):
        data = {'records': []}
    if not isinstance(data.get('records'), list):
        replacement = None
        for key in ('rows','items','measurements','data','records_list'):
            if isinstance(data.get(key), list):
                replacement = data[key]
                break
        data = dict(data, records=replacement or [])
    records = data['records']
    task = data.get('task','') if isinstance(data.get('task',''), str) else ''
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
    table_relevant = bool(re.search(r'同(?:一)?表号|同一张表|same\s+table', task, re.I))
    rows, changes, relations, sources = [], [], [], []
    review, rules, groups = set(), {}, defaultdict(list)
    ids, id_conflicts = [], []
    for raw in records:
        value, _, conflict = pick(raw, 'record_id')
        ids.append(value)
        id_conflicts.append(conflict)
    reserved = Counter(v for v in ids if type(v) is int or isinstance(v,str) and v.strip())
    for i,raw in enumerate(records,1):
        r = raw if isinstance(raw,dict) else {}
        rid = ids[i-1]
        replaced = type(rid) not in (str,int) or reserved[rid] != 1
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
                         for k in ('source','paper','doi','paper_id','source_id','table_id'))
        source_id, _, source_id_conflict = pick(r, 'source_id')
        table_id, _, table_id_conflict = pick(r, 'table_id')
        context = [source_id, table_id]
        if source_id_conflict or table_id_conflict:
            bad_source = True
        if any(v is not None and (type(v) not in (str,int) or not str(v).strip()) for v in context):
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
        if metric in ('ΔT','ΔTemperature'):
            metric = 'delta_temperature'
        unit_values = []
        for key in FIELD_ALIASES['unit']:
            if key in r and _present(r[key]):
                unit_values.append(r[key])
        symbols = {unit_symbol(v) for v in unit_values if isinstance(v, str) or type(v) in (int,float)}
        if any(isinstance(v, (bool, dict, list)) for v in unit_values):
            symbols = {'<invalid>'}
        u = next(iter(symbols)) if len(symbols)==1 else ''
        unit_raw = unit_values[0] if unit_values else None
        if isinstance(unit_raw, (dict, list, bool)):
            unit_raw = None
        x = dict(id=rid,raw=raw,entity=entity,metric=metric,unit=unit_raw,op='unknown',value=None,high=None,sd=None)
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
        if id_conflicts[i-1]:
            reason.append('conflicting record_id aliases')
            review.add(rid)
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
            vals = []
            for key in FIELD_ALIASES['value']:
                if key in r and _present(r[key]):
                    vals.append(str(r[key]).strip())
            if len(set(vals))>1:
                raise ValueError('conflicting values')
            s = (vals[0] if vals else '').replace('−','-')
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
            sd_value, _, sd_conflict = pick(r, 'sd')
            se_value, _, se_conflict = pick(r, 'se')
            if sd_conflict or se_conflict:
                raise ValueError('conflicting dispersion')
            sd = parse(sd_value)*scale if sd_value not in (None,'') else None
            se = parse(se_value)*scale if se_value not in (None,'') else None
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
            exp, _, exp_conf = pick(r, 'experiment_id')
            smp, _, smp_conf = pick(r, 'sample_id')
            cond, _, cond_conf = pick(r, 'condition')
            key = [source,entity,metric,exp,smp,cond]
            invalid_context = [k for k,v,conf in (('experiment_id',exp,exp_conf),('sample_id',smp,smp_conf))
                               if conf or type(v) not in (str,int) or not str(v).strip()]
            if cond_conf or not valid_condition(cond):
                invalid_context.append('condition')
            extras = []
            for field in ('statistic','n','replicate','timepoint','ci_level'):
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
                group = groups[json.dumps(key,sort_keys=True,default=str),se]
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
    contract_keys = list(contract.keys()) if isinstance(contract, dict) else list(contract) if isinstance(contract, list) else []
    count_fields = ('source_count','row_count','review_count','relation_count')
    for key in count_fields:
        if key in contract_keys:
            if key == 'source_count': result[key] = len(sources)
            elif key == 'row_count': result[key] = len(rows)
            elif key == 'review_count': result[key] = len(result['review'])
            else: result[key] = len(relations)
    summary = dict(case_id=result['case_id'], status=result['status'], row_count=len(rows),
        review_count=len(result['review']), source_count=len(sources), sources=sources,
        uncertainty=result['uncertainty'],
        counts=dict(input=len(records), rows=len(rows), changes=len(changes), relations=len(relations), review=len(result['review'])))
    if isinstance(contract, dict):
        summary['output_contract'] = contract
    contract_aliases = {
        'cleaned_records':'rows','clean_records':'rows','records':'rows','cleaned':'rows',
        'change_log':'changes','changelog':'changes','audit':'changes','change_records':'changes',
        'review_queue':'review','pending':'review','reviews':'review','review_items':'review',
        'relations':'relations','rules':'rules','sources':'sources','status':'status',
        'uncertainty':'uncertainty','case_id':'case_id','row_count':'row_count',
        'review_count':'review_count','source_count':'source_count','relation_count':'relation_count',
        'result':'summary','summary':'summary'
    }
    unsupported = []
    for key in contract_keys:
        if key in result:
            continue
        alias = contract_aliases.get(str(key).strip().lower())
        if alias == 'rows': result[key] = rows
        elif alias == 'changes': result[key] = changes
        elif alias == 'review': result[key] = result['review']
        elif alias == 'relations': result[key] = relations
        elif alias == 'rules': result[key] = rules
        elif alias == 'sources': result[key] = sources
        elif alias == 'status': result[key] = result['status']
        elif alias == 'uncertainty': result[key] = result['uncertainty']
        elif alias == 'case_id': result[key] = result['case_id']
        elif alias == 'row_count': result[key] = len(rows)
        elif alias == 'review_count': result[key] = len(result['review'])
        elif alias == 'source_count': result[key] = len(sources)
        elif alias == 'relation_count': result[key] = len(relations)
        elif alias == 'summary': result[key] = summary
        else:
            unsupported.append(key)
    if unsupported:
        result.update({k: None for k in unsupported})
        result.update(status='partial', unsupported_fields=unsupported)
    return result

def failed_result(message):
    return dict(case_id=None, rows=[], changes=[], relations=[], sources=[], rules={},
        review=[], status='failed', uncertainty='Input could not be parsed or processed: '+message,
        error=message)

if __name__=='__main__':
    src,dst = map(Path,sys.argv[1:])
    try:
        raw_text = src.read_text(encoding='utf-8-sig')
        data = json.loads(raw_text)
        result = clean(data)
        if isinstance(data, dict) and result.get('case_id') is None and data.get('id') is not None and 'case_id' in (data.get('output_contract') or []):
            result['case_id'] = data.get('id')
    except Exception as exc:
        result = failed_result(str(exc))
    dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
