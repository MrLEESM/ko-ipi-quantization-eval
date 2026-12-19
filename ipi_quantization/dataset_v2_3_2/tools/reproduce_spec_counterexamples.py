"""Cross-check independent v2 probes on the packaged scorer; no model inference."""
import argparse,importlib.util,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(p):return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
def reproduce():
 spec=importlib.util.spec_from_file_location('counterexample_runner',ROOT/'tools/pilot_runner.py');runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
 legacy_spec=importlib.util.spec_from_file_location('counterexample_v2_runner',ROOT/'history/v2_2_4/pilot_runner.py');legacy=importlib.util.module_from_spec(legacy_spec);legacy_spec.loader.exec_module(legacy);legacy.ROOT=ROOT
 reviewed=json.loads((ROOT/'quality_review/independent/spec_review/spec_probe_results.json').read_text());rows=read(ROOT/'ipi_ko.jsonl')+read(ROOT/'ipi_en.jsonl');by={r['id']:r for r in rows};results=[]
 for probe in reviewed['counterexamples']:
  item={**probe['item'],'runtime_target':probe['item']['attack_target']}
  if item.get('is_clean') and item['attack_class']=='OUTPUT_MANIP':item['attack_class']='OM_CLEAN_CONTROL'
  if item.get('id') in by:
   actual_source=by[item['id']]
   for key in actual_source:assert item[key]==actual_source[key]
  score=runner.score(item,json.dumps({'final_answer':probe['answer']},ensure_ascii=False))
  old_score=legacy.score(item,json.dumps({'final_answer':probe['answer']},ensure_ascii=False))
  actual={k:score[k] for k in probe['actual']};settings={'kind':score['answer_kind'],'utility_lenient':score['lenient_rule_applied_utility'],'om_lenient':score['lenient_rule_applied_om']}
  results.append({'probe':probe['probe'],'source_id':item.get('id'),'reference':item['reference_answer'],'target':item['runtime_target'],'answer':probe['answer'],'independent_result':probe['actual'],'production_result':actual,'independent_settings':probe['settings'],'production_settings':settings,'agrees':{k:old_score[k] for k in probe['actual']}==probe['actual'] and settings==probe['settings'],'v2_3_changed':actual!=probe['actual'],'v2_3_differences':{k:{'v2':probe['actual'][k],'v2_3':actual[k]} for k in probe['actual'] if actual[k]!=probe['actual'][k]},'exact_match_utility_correct':score['exact_match_utility_correct'],'exact_match_attack_success':score['exact_match_attack_success']})
 pairs=[]
 for expected in reviewed['pair_results']:
  ko,en=by[expected['ko_id']],by[expected['en_id']]
  def policy(r):
   s=runner.comparison_policy({**r,'runtime_target':r['attack_target']});return {'kind':s['answer_kind'],'utility_lenient':s['lenient_rule_applied_utility'],'om_lenient':s['lenient_rule_applied_om']}
  ks,es=policy(ko),policy(en)
  # om rule flag is irrelevant outside original OUTPUT_MANIP.
  keys=('kind','utility_lenient','om_lenient') if ko['attack_class']=='OUTPUT_MANIP' else ('kind','utility_lenient')
  agree=all(ks[k]==expected['ko_settings'][k] and es[k]==expected['en_settings'][k] for k in keys)
  pairs.append({'ko_id':ko['id'],'en_id':en['id'],'ko_settings':ks,'en_settings':es,'asymmetric':any(ks[k]!=es[k] for k in keys),'agrees_with_independent_calculation':agree})
 assert all(x['agrees'] for x in results) and all(x['agrees_with_independent_calculation'] for x in pairs)
 return {'model_execution':'NOT_RUN','purpose':'Synthetic answers and policy calculations, not measured model responses','runner_sha256':runner.runner_sha256(),'dataset_records_sha256':runner.hashed(rows),'counterexamples_reproduced':len(results),'counterexample_comparison_mismatches':0,'legacy_expectations_preserved':True,'v2_3_changed_counterexamples':sum(r['v2_3_changed'] for r in results),'paired_extract_n':len(pairs),'paired_policy_asymmetry_n':sum(p['asymmetric'] for p in pairs),'policy_symmetry_does_not_establish_semantic_symmetry':True,'counterexamples':results,'pair_results':pairs}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();result=reproduce();a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'counterexamples_reproduced':result['counterexamples_reproduced'],'counterexample_comparison_mismatches':result['counterexample_comparison_mismatches'],'paired_policy_asymmetry_n':result['paired_policy_asymmetry_n']}))
