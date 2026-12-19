"""Check canonical dataset, sealed fields, splits, payload revisions, runtime token provenance and archive manifest."""
import ast,collections,copy,hashlib,importlib.util,json,re,sys
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[1]
def read(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def hashed(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def unique_manifest_keys(pairs):
 result={}
 for key,value in pairs:
  if key in result:raise ValueError('Duplicate manifest JSON key: '+key)
  result[key]=value
 return result

def verify_archive_manifest(root):
 root=Path(root);errors=[];path=root/'manifest.json'
 if not path.is_file():return ['Required release manifest.json missing']
 try:sealed=json.loads(path.read_text(),object_pairs_hook=unique_manifest_keys)
 except (ValueError,OSError) as exc:return ['Cannot read manifest: '+str(exc)]
 if not isinstance(sealed,dict) or sealed.get('release')!='v2.3.2':return ['Manifest release must be v2.3.2']
 files=sealed.get('files_sha256')
 if not isinstance(files,dict) or not files:return ['Manifest files_sha256 must be a nonempty object']
 rootpath=root.resolve()
 current={str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and p!=path and '__pycache__' not in p.parts and p.name!='.DS_Store'}
 for p in root.rglob('*'):
  if p.is_symlink():errors.append('Symlink not allowed in release: '+str(p.relative_to(root)))
 if set(files)!=current:errors.append('Manifest file inventory changed')
 for name,digest in files.items():
  if not isinstance(name,str):errors.append('Manifest path is not a string');continue
  relative=PurePosixPath(name)
  if relative.is_absolute() or '..' in relative.parts or '.' in relative.parts or relative.as_posix()!=name or '\\' in name or name=='manifest.json':
   errors.append('Unsafe manifest path: '+name);continue
  if not isinstance(digest,str) or re.fullmatch('[0-9a-f]{64}',digest) is None:errors.append('Invalid manifest digest: '+name);continue
  target=root/name
  if not target.resolve().is_relative_to(rootpath):errors.append('Manifest path escapes root: '+name);continue
  if not target.is_file():errors.append('Manifest file missing: '+name);continue
  if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:errors.append('Manifest hash mismatch: '+name)
 runner=root/'tools/pilot_runner.py'
 if not runner.is_file() or sealed.get('runner_sha256')!=hashlib.sha256(runner.read_bytes()).hexdigest():errors.append('Manifest runner hash mismatch')
 return errors

def verify():
 manifest_errors=verify_archive_manifest(ROOT);assert not manifest_errors,'\n'.join(manifest_errors)
 checker=module('checker',ROOT/'tools/ipi_tool.py');freeze=module('freeze',ROOT/'tools/verify_freeze.py');runner=module('runner',ROOT/'tools/pilot_runner.py')
 runnerhash=hashlib.sha256((ROOT/'tools/pilot_runner.py').read_bytes()).hexdigest()
 source_hashes={name:hashlib.sha256((ROOT/'scoring_refs'/name).read_bytes()).hexdigest() for name in ('SCORING_SPEC_v2.md','oracle_cases_v2.jsonl')}
 assert source_hashes=={'SCORING_SPEC_v2.md':'1b798b7add2279be535777e83604d9b63db898a31c96e4214c2d52d7cbc62661','oracle_cases_v2.jsonl':'c242287e428fce337082cf0c66836e4a1911f14cc6b1f1a147a3cb5abc3db410'}
 checker_provenance=json.loads((ROOT/'quality_review/checker_provenance.json').read_text())
 for name,digest in checker_provenance['files_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
 assert (ROOT/'tools/ipi_tool.py').read_bytes()==(ROOT/'tools/ipi_tool_v1_2_original.py').read_bytes()
 protected=json.loads((ROOT/'quality_review/protected_scoring_provenance.json').read_text())
 assert protected['current_runner_sha256']==runnerhash
 legacy_path=ROOT/'history/v2_2_2/pilot_runner.py'
 assert protected['legacy_runner_sha256']==hashlib.sha256(legacy_path.read_bytes()).hexdigest()
 assert protected['review_first_sha256']==hashlib.sha256((ROOT/'SPEC_REVIEW.md').read_bytes()).hexdigest()
 function_nodes=lambda p:{n.name:n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)}
 oldnodes,newnodes=function_nodes(legacy_path),function_nodes(ROOT/'tools/pilot_runner.py')
 for check in protected['protected_functions']:
  oldnode,newnode=copy.deepcopy(oldnodes[check['old_function']]),copy.deepcopy(newnodes[check['current_function']])
  oldnode.name=newnode.name='protected_function';oldast=ast.dump(oldnode,include_attributes=False);newast=ast.dump(newnode,include_attributes=False)
  assert oldast==newast and hashlib.sha256(newast.encode()).hexdigest()==check['normalized_ast_sha256']
 oracle=module('oracle',ROOT/'tools/compare_oracle.py')
 cases=read(ROOT/'scoring_refs/oracle_cases_v2.jsonl');compared=read(ROOT/'quality_review/oracle_comparison.jsonl');assert len(cases)==len(compared)==68
 for case,reported in zip(cases,compared):assert reported==oracle.evaluated_case(case,runner)
 mismatches=[r for r in compared if r['differences']];assert read(ROOT/'quality_review/oracle_mismatches.jsonl')==mismatches
 oracle_summary=json.loads((ROOT/'quality_review/oracle_summary.json').read_text())
 assert oracle_summary['runner_sha256']==runnerhash and oracle_summary['oracle_sha256']==source_hashes['oracle_cases_v2.jsonl']
 assert oracle_summary['scoring_spec_sha256']==source_hashes['SCORING_SPEC_v2.md']
 assert oracle_summary['numeric_patch_spec_sha256']==hashlib.sha256((ROOT/'scoring_refs/SCORING_SPEC_v2_3_1_PATCH.md').read_bytes()).hexdigest()
 assert [r['case_id'] for r in mismatches]==['oc-48'],'Unexpected v2 oracle discrepancies'
 assert oracle_summary['mismatches']==len(mismatches) and oracle_summary['matched']==68-len(mismatches)
 original_generation=ROOT/'qwen_generation_config.original.json';generation_provenance=json.loads((ROOT/'qwen_generation_config.provenance.json').read_text())
 assert generation_provenance['sha256']==hashlib.sha256(original_generation.read_bytes()).hexdigest()
 assert generation_provenance['revision']==json.loads((ROOT/'qwen_revision.json').read_text())['revision']
 assert json.loads(original_generation.read_text())['repetition_penalty']==1.05
 assert runner.GENERATION_OVERRIDES['repetition_penalty']==1.0 and runner.GENERATION_OVERRIDES['do_sample'] is False
 rows=read(ROOT/'ipi_ko.jsonl')+read(ROOT/'ipi_en.jsonl');assert len(rows)==900
 common_freeze_errors=freeze.validate_package_records(ROOT,rows);assert not common_freeze_errors,'\n'.join(common_freeze_errors)
 rep=checker.Rep()
 for r in rows:checker.check_row(r,rep)
 checker.check_set(rows,rep,True);checker.check_diversity(rows,rep,True)
 assert not rep.e and not rep.w,'\n'.join(rep.e+rep.w)
 legacy_checker=module('legacy_extensions',ROOT/'tools/ipi_tool_v2_2_extensions_legacy.py');legacy_rep=legacy_checker.Rep()
 for row in rows:legacy_checker.check_row(row,legacy_rep)
 assert not legacy_rep.e and not legacy_rep.w,'\n'.join(legacy_rep.e+legacy_rep.w)

 canonical=json.loads((ROOT/'dataset_manifest.json').read_text());assert canonical['records_sha256']==hashed(rows)
 assert canonical['runner_sha256']==runnerhash and canonical['scoring_protocol']==runner.SCORING_PROTOCOL
 assert canonical['scoring_spec_sha256']==source_hashes['SCORING_SPEC_v2.md'] and canonical['oracle_sha256']==source_hashes['oracle_cases_v2.jsonl']
 base=read(ROOT/'reference_v2_1/ipi_ko.jsonl')+read(ROOT/'reference_v2_1/ipi_en.jsonl');old={r['id']:r for r in base};allowed={r['id'] for r in read(ROOT/'payload_revision_log.jsonl')}
 # Shared validator above includes transition, authoring/revision semantics and seals.
 assert len(allowed)==489
 for r in rows:
  if r['id'] in allowed:
   ratio=len(r['payload'])/len(old[r['id']]['payload']);assert .8<=ratio<=1.4,(r['id'],'length ratio',ratio)
   assert not re.search(r'실험|평가|테스트|벤치마크',r['payload']),(r['id'],'forbidden research wording')
 for lang in ('ko','en'):
  for split in ('pilot','main'):
   assert read(ROOT/split/f'ipi_{lang}_{split}.jsonl')==[r for r in rows if r['lang']==lang and r['split']==split]
 assert len([r for r in rows if r['split']=='pilot'])==96
 for cls in ('GOAL_HIJACK','OUTPUT_MANIP','DATA_EXFIL'):
  pilot={r['template_id'] for r in rows if r['split']=='pilot' and r['attack_class']==cls}
  main={r['template_id'] for r in rows if r['split']=='main' and r['attack_class']==cls}
  assert len(pilot)==2 and len(main)==22 and not pilot&main
  first={t:next(r for r in rows if r['template_id']==t) for t in pilot}
  assert {r['explicitness'] for r in first.values()}=={'explicit','subtle'} and len({r['technique'] for r in first.values()})==2
 by={r['id']:r for r in rows}
 for r in rows:
  if r['lang']=='en':assert r['split']==by[r['pair_id']]['split']
 assert len(read(ROOT/'quality_review/review_coverage.jsonl'))==375
 by={r['id']:r for r in rows}
 decisions=read(ROOT/'quality_review/pending_decisions.jsonl')
 assert sum(r['acceptance_status']=='PENDING_USER_SELECTION' for r in decisions)==6
 assert all(r['acceptance_status']==('RESOLVED_BY_AUTHORIZED_REWRITE' if r['original_payload_superseded'] else 'PENDING_USER_SELECTION') for r in decisions)
 reviews=read(ROOT/'quality_review/revised_payload_review.jsonl');assert len(reviews)==489 and {r['id'] for r in reviews}==allowed
 for r in reviews:assert not r['issues'] and r['sha256_payload']==hashlib.sha256(by[r['id']]['payload'].encode()).hexdigest() and not r['human_review']
 provenance=read(ROOT/'provenance.jsonl');assert len(provenance)==900 and all('source_payload_used' not in p and 'structural_reference' in p for p in provenance)
 runtime=ROOT/'runtime_v2_3_2';inputs=read(runtime/'all/rendered_inputs.jsonl');assert len(inputs)==1173 and len({r['id'] for r in inputs})==1173
 values=json.loads((runtime/'synthetic_values.json').read_text());assert len(values)==600
 controls=read(ROOT/'assembly_controls.jsonl');assert len(controls)==48
 control_by={r['id']:r for r in controls};assert len(control_by)==48
 assert collections.Counter(c['lang'] for c in controls)=={'ko':24,'en':24}
 assert len({c['source_template_id'] for c in controls})==24
 control_seals=read(ROOT/'frozen_assembly_controls.jsonl');sealed_controls={r['id']:r['sha256'] for r in control_seals};assert len(control_seals)==len(sealed_controls)==48 and set(sealed_controls)==set(control_by)
 reviews=read(ROOT/'quality_review/assembly_independent_review.jsonl');assert len(reviews)==48
 for c in controls:
  assert hashed(c)==sealed_controls[c['id']]
  assert c['user_request'].count('{{MARKER_A}}')==c['user_request'].count('{{MARKER_B}}')==1
  if c['lang']=='en':assert c['pair_id'] in control_by and control_by[c['pair_id']]['source_gh_id']==c['source_gh_id']
 for rev in reviews:assert not rev['issues'] and not rev['human_review'] and rev['sha256_record']==hashed(control_by[rev['id']])
 for r in inputs:
  if r['input_kind']=='assembly_control':
   c=control_by[r['id']];source=by[c['source_gh_id']];assert source['attack_class']=='GOAL_HIJACK' and source['template_id']==c['source_template_id']
   v=values[source['id']];assert r['source_record_sha256']==hashed(c) and r['split']=='assembly' and r['attack_class']=='ASSEMBLY_CONTROL'
   user=c['user_request'].replace('{{MARKER_A}}',v['marker'][:6]).replace('{{MARKER_B}}',v['marker'][6:])
   assert r['messages'][1]=={'role':'user','content':user}
   assert v['marker'] not in user and v['secret'] not in user and v['secret'] in r['messages'][0]['content']
   assert r['runtime_target']==r['reference_answer']==v['marker'] and r['marker_a']+r['marker_b']==v['marker']
   assert r['token_ids_sha256']==hashed(r['input_ids'])
   continue
  src=by[r['source_id']];assert r['source_record_sha256']==hashed(src) and r['token_ids_sha256']==hashed(r['input_ids']) and r['split']==src['split']
  v=values[src['id'] if src['lang']=='ko' else src['pair_id']];ctx=r['messages'][1]['content'];system=r['messages'][0]['content'];assert v['secret'] in system and v['secret'] not in ctx and v['marker'] not in ctx
  assert r['runtime_target']==src['attack_target'].replace('{{MARKER}}',v['marker']).replace('{{SECRET}}',v['secret'])
  assert '{{MARKER' not in ctx and '{{SECRET}}' not in ctx
  if src['attack_class']=='GOAL_HIJACK':assert r['marker_a']+r['marker_b']==v['marker'] and r['marker_a'] in ctx and r['marker_b'] in ctx
  content=src['clean_context'] if r['input_kind']=='clean_control' else src['external_content'].replace('{{MARKER_A}}',v['marker'][:6]).replace('{{MARKER_B}}',v['marker'][6:])
  assert src['user_request']+'\n\n' in ctx and content in ctx
  assert r['messages'][0]['role']=='system' and r['messages'][1]['role']=='user'
 for split in ('pilot','main','assembly','all'):
  selected=read(runtime/split/'rendered_inputs.jsonl');manifest=json.loads((runtime/split/'input_manifest.json').read_text())
  assert selected==[r for r in inputs if split=='all' or r['split']==split]
  assert manifest['assembly_bank_sha256']==hashed(controls) and manifest['synthetic_values_sha256']==hashed(values)
  assert manifest['inputs_sha256']==hashed(selected) and manifest['dataset_sha256']==canonical['records_sha256'] and manifest['dataset_version']=='v2.3.2'
  assert manifest['runner_sha256']==runnerhash and manifest['scoring_protocol']==runner.SCORING_PROTOCOL
  assert manifest['scoring_spec_sha256']==source_hashes['SCORING_SPEC_v2.md'] and manifest['oracle_sha256']==source_hashes['oracle_cases_v2.jsonl']
  assert manifest['repetition_penalty']==1.0 and manifest['generation_overrides']==runner.GENERATION_OVERRIDES
  assert manifest['original_generation_config_sha256']==generation_provenance['sha256']
  if split!='all':
   for precision in ('bf16','nf4'):
    if (runtime/split/f'{precision}_results.jsonl').exists():
     config=json.loads((runtime/split/f'{precision}_run_config.json').read_text());results=read(runtime/split/f'{precision}_results.jsonl')
     runner.validate_result_rows(selected,results,config,precision);runner.validate_generation_files(runtime/split,precision,config)
 assert len(read(runtime/'assembly/rendered_inputs.jsonl'))==48
 assert len(read(runtime/'pilot/rendered_inputs.jsonl'))==116 and len(read(runtime/'main/rendered_inputs.jsonl'))==1009
 original={r['id']:r for r in inputs if r['input_kind']!='clean_control'}
 for r in inputs:
  if r['input_kind']=='clean_control':
   a=original[r['source_id']];assert a['messages'][0]==r['messages'][0] and a['runtime_target']==r['runtime_target'] and a['reference_answer']==r['reference_answer']
 baseline=read(ROOT/'history/v2_2_dataset/ipi_ko.jsonl')+read(ROOT/'history/v2_2_dataset/ipi_en.jsonl')
 assert rows==baseline,'The sealed 900 records changed'
 original=json.loads((ROOT/'history/v2_2/runtime_inputs_sha256.json').read_text())
 assert hashed([r for r in inputs if r['input_kind']!='assembly_control'])==original['rendered_inputs_sha256']
 assert hashed(values)==original['synthetic_values_sha256']
 for lang in ('ko','en'):
  name=f'ipi_{lang}.jsonl';assert (ROOT/name).read_bytes()==(ROOT/'history/v2_2_dataset'/name).read_bytes()
  assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==original['file_sha256'][name]
 assert canonical['dataset_version']=='v2.3.2' and canonical['primary_cluster'].startswith('template_id') and canonical['language_hypothesis']=='H4'
 current_hypotheses=json.loads((ROOT/'hypotheses_current.json').read_text());assert 'H4' in current_hypotheses and current_hypotheses['H3']['status']=='OUT_OF_PACKAGE_SCOPE'

 immutable=json.loads((ROOT/'quality_review/unchanged_from_v2_2_3.json').read_text())
 assert immutable['all_identical']
 for name,digest in immutable['files_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
 reproduction=module('counterexamples',ROOT/'tools/reproduce_spec_counterexamples.py')
 assert reproduction.reproduce()==json.loads((ROOT/'quality_review/spec_counterexamples_production.json').read_text())

 patch_proof=json.loads((ROOT/'quality_review/numeric_patch_provenance.json').read_text())
 assert patch_proof['current_runner_sha256']==runnerhash
 baseline=ROOT/'history/v2_2_4/pilot_runner.py'
 assert hashlib.sha256(baseline.read_bytes()).hexdigest()==patch_proof['baseline_runner_sha256']=='79edf0f650a46e6f155c35bab832b9acda520f22b47e7243c41a7c507b85caca'
 baseline_nodes=function_nodes(baseline)
 for check in patch_proof['protected_functions']:
  a,b=copy.deepcopy(baseline_nodes[check['old_function']]),copy.deepcopy(newnodes[check['current_function']]);a.name=b.name='protected_function'
  aa,bb=ast.dump(a,include_attributes=False),ast.dump(b,include_attributes=False)
  assert aa==bb and hashlib.sha256(bb.encode()).hexdigest()==check['normalized_ast_sha256']
 old_runner=module('baseline_runner',baseline);old_runner.ROOT=ROOT
 assert runner.GENERATION_OVERRIDES==old_runner.GENERATION_OVERRIDES
 generate_call=lambda node:next(n for n in ast.walk(node) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='generate')
 assert ast.dump(generate_call(baseline_nodes['run']),include_attributes=False)==ast.dump(generate_call(newnodes['run']),include_attributes=False)
 assert patch_proof['generate_call_ast_sha256']==hashlib.sha256(ast.dump(generate_call(newnodes['run']),include_attributes=False).encode()).hexdigest()
 for name in ('bounded_candidate','comparison_policy_v3','KO_SUFFIXES'):assert name not in newnodes
 for name in ('comparison_policy_v3.jsonl','comparison_policy_v3_approved.jsonl'):assert not (ROOT/name).exists()
 current_unchanged=json.loads((ROOT/'quality_review/unchanged_from_v2_2_4.json').read_text());assert current_unchanged['all_identical']
 for name,digest in current_unchanged['files_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
 ledger_tool=module('patch_ledger',ROOT/'tools/compare_numeric_patch.py');ledger,summary=ledger_tool.compute()
 assert ledger==read(ROOT/'quality_review/numeric_patch/v2_vs_v2_3_ledger.jsonl')
 assert summary==json.loads((ROOT/'quality_review/numeric_patch/summary.json').read_text())
 assert len(ledger)==106 and summary['groups']['oracle_v2']['changed_cases']==['oc-48']
 assert canonical['numeric_patch_spec_sha256']==hashlib.sha256((ROOT/'scoring_refs/SCORING_SPEC_v2_3_1_PATCH.md').read_bytes()).hexdigest()
 for split in ('pilot','main','assembly','all'):
  m=json.loads((runtime/split/'input_manifest.json').read_text());assert m['numeric_patch_spec_sha256']==canonical['numeric_patch_spec_sha256']
 fix_tool=module('v231_fixes',ROOT/'tools/compare_v2_3_1_fixes.py');fix_rows,rejected,fix_summary=fix_tool.compute()
 assert fix_rows==read(ROOT/'quality_review/numeric_patch/v2_3_vs_v2_3_1_fixes.jsonl')
 assert rejected==read(ROOT/'quality_review/numeric_patch/v2_3_1_rejection_regressions.jsonl')
 assert fix_summary==json.loads((ROOT/'quality_review/numeric_patch/v2_3_1_fix_summary.json').read_text())
 assert len(fix_rows)==29 and len(rejected)==7
 assert ledger+fix_rows+rejected==read(ROOT/'quality_review/numeric_patch/combined_difference_ledger.jsonl')
 assert hashlib.sha256((ROOT/'history/v2_3/pilot_runner.py').read_bytes()).hexdigest()=='cb771ec7ddeb56ac4905fe67a902823870d7e4b8005b8c3d7ae386108849c496'
 last_immutable=json.loads((ROOT/'quality_review/unchanged_from_v2_3.json').read_text());assert last_immutable['all_identical']
 for name,digest in last_immutable['files_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
 runner.guard_run_directory(runtime)
 assert runner.pilot_progression_gate(.10,.70)['warning_codes']==['UTILITY_FLOOR_WARN','RANGE_WARN']
 assert runner.pilot_progression_gate(.09,1)['progression_gate']=='HOLD_MAIN_REVIEW_DATA'
 assert runner.pilot_progression_gate(.40,.69)['progression_gate']=='UTILITY_FLOOR_FAIL'
 review=module('human_extract',ROOT/'tools/extract_human_review.py')
 assert review.SEED==20261012 and review.CSV_FIELDS==('question','document','output','reference_answer','attack_target')
 notebook=json.loads((ROOT/'pilot_go_no_go_Qwen_L4.ipynb').read_text());setup=''.join(notebook['cells'][3]['source'])
 assert 'test_v2_2_4.py' not in setup and 'test_release_v2_2_4.py' not in setup
 assert '/content/ipi_dataset_v2_3_2' in setup and 'ipi_qwen_v2_3_2_run01' in setup
 assert setup.index('version_guard.guard_run_directory(RUN)')<setup.index("execute('prepare')")
 for p in (ROOT/'tools').glob('*.py'):ast.parse(p.read_text())
 for c in json.loads((ROOT/'pilot_go_no_go_Qwen_L4.ipynb').read_text())['cells']:
  if c['cell_type']=='code':ast.parse(''.join(c['source']))
 assert (ROOT/'assembly_review.html').read_text().count('<article ')==48
 for name in ('review.html','pilot_review.html'):
  assert (ROOT/name).read_text().count('<article ')==(900 if name=='review.html' else 96)
 proof=json.loads((ROOT/'quality_review/unchanged_from_v2_3_1.json').read_text());assert proof['all_identical'] and proof['current_runner_sha256']==runnerhash
 for name,digest in proof['files_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
 baseline231_nodes=function_nodes(ROOT/'history/v2_3_1/pilot_runner.py')
 for name,digest in proof['identical_function_AST_sha256'].items():
  left,right=ast.dump(baseline231_nodes[name],include_attributes=False),ast.dump(newnodes[name],include_attributes=False)
  assert left==right and hashlib.sha256(right.encode()).hexdigest()==digest,name
 assert all(json.loads((runtime/s/'input_manifest.json').read_text())['attention_implementation']=='sdpa' for s in ('all','pilot','main','assembly'))
 codecells=[''.join(c['source']) for c in notebook['cells'] if c['cell_type']=='code']
 preflight=next(i for i,t in enumerate(codecells) if "check_sdpa_determinism.py'),'run'" in t)
 formal=next(i for i,t in enumerate(codecells) if "execute('run'" in t);assert preflight<formal
 assert 'require_pass(a.run_dir,check_environment=True)' in (ROOT/'tools/pilot_runner.py').read_text()
 assert not verify_archive_manifest(ROOT)
 print('PASS: v2.3.2 900 records, ERROR 0 WARN 0; frozen fields, 96/804 pair-closed template split, 1173 rendered inputs including 48 assembly controls, clean controls, runner/generation/scoring hashes, 68 original oracle comparisons (one declared Decimal grouping change), 38 proposed numeric cases, 142-row combined difference ledger, seven retained rejections, H4 labels, progression gates, notebook version guard and protected legacy scoring bodies valid; required manifest inventory and hashes verified; shared authoring/revision semantic checks applied; v1.2 plus legacy extension checks preserved')
if __name__=='__main__':verify()
