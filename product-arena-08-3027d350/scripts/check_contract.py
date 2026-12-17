"""Validate a case result against an explicit JSON Schema; never infer schemas."""
import argparse
import json
from pathlib import Path
import sys

def check(case, result, root):
    errors=[]
    if result.get('case_id') != case.get('case_id'):
        errors.append('case_id mismatch')
    contract=case.get('output_contract')
    if not isinstance(contract,dict):
        return errors+['output_contract is not a JSON Schema: manual contract review required']
    schema=contract.get('json_schema',contract.get('schema',contract))
    if not isinstance(schema,dict) or not any(k in schema for k in ('type','properties','required','$schema')):
        return errors+['contract is descriptive, not JSON Schema: manual review required']
    import jsonschema
    if '$ref' in json.dumps(schema):
        return errors+['references require explicit local schema resolution; automatic remote retrieval disabled']
    cls=jsonschema.validators.validator_for(schema)
    cls.check_schema(schema)
    errors.extend(str(e.json_path)+': '+e.message for e in cls(schema).iter_errors(result))
    # Only check explicitly declared artifact paths, not arbitrary prose or URLs.
    for artifact in result.get('artifacts',[]) if isinstance(result.get('artifacts'),list) else []:
        if isinstance(artifact,dict) and isinstance(artifact.get('path'),str):
            p=Path(artifact['path']);p=(root/p).resolve() if not p.is_absolute() else p.resolve()
            if not p.is_relative_to(root.resolve()) or not p.is_file():
                errors.append('missing/out-of-output artifact: '+artifact['path'])
    return errors

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('case',type=Path);ap.add_argument('result',type=Path)
    a=ap.parse_args()
    try: errors=check(json.loads(a.case.read_text()),json.loads(a.result.read_text()),a.result.parent)
    except Exception as e: errors=[type(e).__name__+': '+str(e)]
    manual = any('manual' in e and 'review required' in e for e in errors)
    status = 'manual_review_required' if manual else ('invalid' if errors else 'structurally_valid')
    print(json.dumps({'valid':not errors,'status':status,'errors':errors,
        'scientific_review':'not_checked'},ensure_ascii=False,indent=2))
    sys.exit(2 if manual else int(bool(errors)))
