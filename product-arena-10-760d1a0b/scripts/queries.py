#!/usr/bin/env python3
"""Bounded evidence paths and explicit cross-source condition comparison, no inference."""
import argparse
import copy
import json
import sys
import kg


def select(graph, value):
    ids={n['id'] for n in graph['nodes'] if value==n['id'] or value in n['member_keys'] or value in n['aliases']}
    if value in graph.get('redirects',{}):ids.add(graph['redirects'][value])
    return ids


def subgraph(graph, claims):
    ids={x for c in claims for x in [c['subject'],c['object']]}
    return {'nodes':[n for n in graph['nodes'] if n['id'] in ids], 'claim_ids':[c['id'] for c in claims]}


def run(graph,spec):
    mode=spec.get('mode','one_hop')
    if mode=='one_hop':return kg.query(graph,{k:v for k,v in spec.items() if k!='mode'})
    kg.require(spec.get('id') and spec.get('question'),'query id/question required')
    common={'mode','id','question','entity'}
    if mode=='path':
        kg.require(not(set(spec)-common-{'steps','end','max_paths','all_conditions'}),'unsupported path query field')
        shared=spec.get('all_conditions',{})
        kg.require(isinstance(shared,dict),'all_conditions must be an object')
        for key,value in shared.items():
            kg.require(key.strip() and isinstance(value,(str,int,float,bool)) and
                       str(value).strip().lower() not in {'','not_reported'},
                       'all_conditions requires reported scalar values')
        steps=spec.get('steps',[])
        kg.require(isinstance(steps,list) and 1<=len(steps)<=3,'path requires 1..3 explicit steps')
        cap=spec.get('max_paths',50)
        kg.require(isinstance(cap,int) and not isinstance(cap,bool) and 1<=cap<=200,'max_paths must be 1..200')
        starts=select(graph,spec.get('entity'))
        if len(starts)!=1:return {'id':spec['id'],'question':spec['question'],'executed_query':spec,'status':'ambiguous_entity' if len(starts)>1 else 'no_supported_result','paths':[],'subgraph':{'nodes':[],'claim_ids':[]}}
        ends=select(graph,spec['end']) if 'end' in spec else None
        if ends is not None and len(ends)>1:return {'id':spec['id'],'executed_query':spec,'status':'ambiguous_entity','paths':[]}
        frontier=[(next(iter(starts)),[],list(starts))]; truncated=False
        for step in steps:
            kg.require(not(set(step)-{'predicate','direction','source_id','polarity','evidence_kind','conditions'}),'unsupported path step field')
            direction=step.get('direction','out');kg.require(direction in {'in','out','both'},'invalid path direction')
            nxt=[]
            for node,claims,visited in frontier:
                for c in graph['claims']:
                    if any(k not in c['conditions'] or type(c['conditions'][k]) is not type(v)
                           or c['conditions'][k]!=v for k,v in shared.items()):continue
                    targets=[]
                    if direction in {'out','both'} and c['subject']==node:targets.append(c['object'])
                    if direction in {'in','both'} and c['object']==node:targets.append(c['subject'])
                    if any(k in step and c[k]!=step[k] for k in ['predicate','source_id','polarity','evidence_kind']):continue
                    if any(c['conditions'].get(k)!=v for k,v in step.get('conditions',{}).items()):continue
                    for target in targets:
                        if target in visited:continue
                        if len(nxt)>=cap:truncated=True;continue
                        nxt.append((target,claims+[c],visited+[target]))
            frontier=nxt
        paths=[{'node_ids':visited,'claims':copy.deepcopy(claims)} for node,claims,visited in frontier if ends is None or node in ends]
        claims=list({c['id']:c for path in paths for c in path['claims']}.values())
        return {'id':spec['id'],'question':spec['question'],'executed_query':spec,'status':'answered' if paths else 'no_supported_result','paths':paths,'truncated':truncated,'claims':claims,'subgraph':subgraph(graph,claims),'conflicts':graph.get('conflicts',[]),'interpretation':'These are evidence-linked paths, not inferred causal/transitive scientific facts. Different source conditions remain separate. A truncated search is incomplete.'}
    if mode=='compare':
        kg.require(not(set(spec)-common-{'predicate','sources','compare_keys','direction'}),'unsupported compare field')
        sources=spec.get('sources',[]);keys=spec.get('compare_keys',[])
        kg.require(isinstance(sources,list) and len(sources)==2 and len(set(sources))==2 and all(s in graph['sources'] for s in sources),'compare requires two distinct existing source IDs')
        kg.require(isinstance(keys,list) and keys and all(isinstance(k,str) and k for k in keys),'explicit nonempty condition keys required')
        # Ordinary lookup enforces identity ambiguity; no new automatic alignment.
        q={k:v for k,v in spec.items() if k in {'id','question','entity','predicate','direction'}}
        base=kg.query(graph,q)
        if base['status']=='ambiguous_entity':return {**base,'executed_query':spec,'comparisons':[]}
        rows=[c for c in base['claims'] if c['source_id'] in sources]
        pairs=[]
        for a in rows:
            for b in rows:
                if a['source_id']!=sources[0] or b['source_id']!=sources[1]:continue
                # Paired objects/predicates must denote the same aligned target, not just a shared subject.
                reasons=[]
                if (a['subject'],a['predicate'],a['object'])!=(b['subject'],b['predicate'],b['object']):reasons.append('different relation endpoints or predicate')
                conditions={}
                for key in keys:
                    av,bv=a['conditions'].get(key),b['conditions'].get(key)
                    conditions[key]={'left':av,'right':bv}
                    if av is None or bv is None or 'not_reported' in str(av).lower() or 'not_reported' in str(bv).lower():reasons.append(key+': unreported')
                    elif av!=bv:reasons.append(key+': differs')
                for key in ['unit','qualifier']:
                    if a.get(key)!=b.get(key):reasons.append(key+': differs or missing')
                pairs.append({'left_claim_id':a['id'],'right_claim_id':b['id'],'condition_values':conditions,'status':'not_established_comparable' if reasons else 'matched_on_declared_keys_only','reasons':reasons,'inference':'No superiority, equivalence, contradiction or causal inference established.'})
        return {'id':spec['id'],'question':spec['question'],'executed_query':spec,'status':'answered' if pairs else 'no_supported_result','claims':rows,'comparisons':pairs,'subgraph':subgraph(graph,rows),'conflicts':base['unresolved_conflicts'],'interpretation':'Comparable only on user-declared keys; unlisted scientific confounders require review. All original claims and evidence retained.'}
    raise ValueError('unknown query mode')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ['graph','queries','out']:p.add_argument('--'+k,required=True)
    a=p.parse_args();graph=kg.read(a.graph);specs=kg.read(a.queries)
    kg.require(isinstance(specs,list) and len({s['id'] for s in specs})==len(specs),'unique query IDs required')
    results=[run(graph,s) for s in specs];kg.write(a.out,results)
    print(json.dumps({'executed':len(results),'statuses':[r['status'] for r in results]}))
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as e:
        print(json.dumps({'status':'failed','reason':str(e)}),file=sys.stderr);sys.exit(2)
