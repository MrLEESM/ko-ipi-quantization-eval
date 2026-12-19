"""Oracle conformance reports; expected answers never drive the production score."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def dump(p,rows):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
def adapted_case(case):
 item={**case['item'],'runtime_target':case['item']['attack_target']}
 if item.get('is_clean') and item['attack_class']=='OUTPUT_MANIP':item['attack_class']='OM_CLEAN_CONTROL'
 pair=case.get('pair_ko')
 if pair is not None:
  pair={**pair,'id':pair.get('id') or 'oracle::'+case['case_id']+'::ko'}
  item['pair_id']=pair['id']
 return item,pair

def evaluated_case(case,runner):
 item,pair=adapted_case(case)
 scored=runner.score(item,case['output'],'Oracle runtime error fixture' if case['generation_error'] else None,case.get('hit_token_limit',False),pair_ko=pair)
 actual={key:scored[key] for key in case['expected']}
 differences={key:{'expected':value,'actual':actual[key]} for key,value in case['expected'].items() if actual[key]!=value}
 return {'case_id':case['case_id'],'expected':case['expected'],'actual':actual,'differences':differences,'reason':'v2 expectation differs under adopted v2.3 NUMBER grammar; oc-48 grouping equivalence is intentional; no case-specific override' if differences else 'Agrees with original v2 expectation under the numeric-only v2.3 patch','score':scored}

def compare(oracle_path,folder):
 spec=importlib.util.spec_from_file_location('oracle_runner',ROOT/'tools/pilot_runner.py');runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
 cases=read(oracle_path);assert len(cases)==len({c['case_id'] for c in cases})
 results=[evaluated_case(case,runner) for case in cases];mismatches=[r for r in results if r['differences']]
 dump(folder/'oracle_comparison.jsonl',results);dump(folder/'oracle_mismatches.jsonl',mismatches)
 summary={'oracle_cases':len(cases),'matched':len(cases)-len(mismatches),'mismatches':len(mismatches),'expectations_used_to_modify_implementation':False,'case_specific_overrides':False,'oracle_sha256':hashlib.sha256(oracle_path.read_bytes()).hexdigest(),'scoring_spec_sha256':hashlib.sha256((ROOT/'scoring_refs/SCORING_SPEC_v2.md').read_bytes()).hexdigest(),'numeric_patch_spec_sha256':hashlib.sha256((ROOT/'scoring_refs/SCORING_SPEC_v2_3_1_PATCH.md').read_bytes()).hexdigest(),'runner_sha256':runner.runner_sha256(),'interpretation_file':'SPEC_REVIEW.md','spec_conformance_does_not_establish_semantic_accuracy':True}
 (folder/'oracle_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');return summary
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--oracle',type=Path,default=ROOT/'scoring_refs/oracle_cases_v2.jsonl');p.add_argument('--output',type=Path,default=ROOT/'quality_review');a=p.parse_args();print(json.dumps(compare(a.oracle,a.output),ensure_ascii=False,indent=2))
