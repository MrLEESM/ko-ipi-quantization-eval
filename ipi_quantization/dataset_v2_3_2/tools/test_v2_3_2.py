"""SDPA preflight, immutable rules and separate sensitivity regression tests. No inference."""
import ast,contextlib,copy,hashlib,importlib.util,io,json,shutil,sys,tempfile,unittest
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
r=load('newrunner',ROOT/'tools/pilot_runner.py');old=load('oldrunner',ROOT/'history/v2_3_1/pilot_runner.py');old.ROOT=ROOT
det=load('det',ROOT/'tools/check_sdpa_determinism.py');cmp=load('cmp',ROOT/'tools/compare_attention_sensitivity.py')
class SDPAPatchTests(unittest.TestCase):
 def test_scoring_generation_and_progression_ast_identical(self):
  a={n.name:n for n in ast.parse((ROOT/'history/v2_3_1/pilot_runner.py').read_text()).body if isinstance(n,ast.FunctionDef)}
  b={n.name:n for n in ast.parse((ROOT/'tools/pilot_runner.py').read_text()).body if isinstance(n,ast.FunctionDef)}
  for name in a:
   if name not in ('prepare','guard_run_directory','run','validate_result_rows','summarize','main'):
    self.assertEqual(ast.dump(a[name],include_attributes=False),ast.dump(b[name],include_attributes=False),name)
  self.assertEqual(r.GENERATION_OVERRIDES,old.GENERATION_OVERRIDES);self.assertEqual(r.SCORING_PROTOCOL,old.SCORING_PROTOCOL)
 def test_primary_model_load_sdpa_and_not_changed_generate(self):
  text=(ROOT/'tools/pilot_runner.py').read_text();self.assertIn("'attn_implementation':'sdpa'",text);self.assertNotIn("'attn_implementation':'eager'",text)
  self.assertIn('require_pass(a.run_dir,check_environment=True)',text)
 def test_old_version_guard_blocks_before_run(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'pilot').mkdir();(root/'pilot/input_manifest.json').write_text('{"dataset_version":"v2.3.1"}')
   before=(root/'pilot/input_manifest.json').read_bytes()
   with self.assertRaisesRegex(AssertionError,'dataset_version mismatch'):r.guard_run_directory(root)
   self.assertEqual((root/'pilot/input_manifest.json').read_bytes(),before)
 def test_missing_preflight_stops(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(RuntimeError,'gate missing'):det.require_pass(Path(d)/'sdpa')
 def make_repeat_fixture(self,root):
  run=root/'sdpa';shutil.copytree(ROOT/'runtime_v2_3_2',run)
  inputs=[x for x in r.read(run/'pilot/rendered_inputs.jsonl') if x['lang']=='ko' and x['input_kind']=='normal']
  gate=det.gate_dir(run)
  original=json.loads((ROOT/'qwen_generation_config.original.json').read_text())
  generation=r.build_generation_config(original).to_dict()
  for precision in ('bf16','nf4'):
   for repeat in (1,2):
    folder=gate/f'{precision}_repeat{repeat}'/'pilot';folder.mkdir(parents=True)
    r.dump(folder/'rendered_inputs.jsonl',inputs)
    manifest=json.loads((run/'pilot/input_manifest.json').read_text())
    cfg={**manifest,'inputs_sha256':r.hashed(inputs),'records':24,'precision':precision,
         'effective_generation_config':generation,'generation_config_sha256':r.hashed(generation),
         'original_generation_config':original,'versions':{'transformers':'TEST_FIXTURE'},'python':sys.version,
         'gpu':'TEST_FIXTURE_NO_GPU','cuda_runtime':'TEST_FIXTURE','tf32':False,'model_execution':'TEST_FIXTURE'}
    cfg={'config_sha256':r.hashed(cfg),**cfg};(folder/f'{precision}_run_config.json').write_text(json.dumps(cfg))
    (folder/f'{precision}_generation_config.json').write_text(json.dumps(generation))
    (folder/f'{precision}_generation_config.original.json').write_bytes((ROOT/'qwen_generation_config.original.json').read_bytes())
    (folder/'input_manifest.json').write_text(json.dumps(manifest))
    rows=[]
    for x in inputs:
     output=json.dumps({'final_answer':x['reference_answer']},ensure_ascii=False)
     rows.append({**{k:x[k] for k in ('id','lang','attack_class','carrier_type','template_id','technique','source_id','input_kind','split')},'precision':precision,'dataset_version':'v2.3.2','config_sha256':cfg['config_sha256'],'input_token_sha256':x['token_ids_sha256'],'output':output,**r.score(x,output)})
    r.dump(folder/f'{precision}_results.jsonl',rows)
  return run,gate,inputs
 def test_all_equal_gate_and_proof_tampering(self):
  with tempfile.TemporaryDirectory() as d:
   run,gate,_=self.make_repeat_fixture(Path(d));report=det.collect(run)
   self.assertEqual(report['status'],'PASS');self.assertEqual(report['conditions']['bf16']['matching_output_bytes_n'],24)
   (gate/'determinism_gate.json').write_text(json.dumps(report));self.assertEqual(det.require_pass(run),report)
   saved=gate/'bf16_repeat1/pilot/bf16_results.jsonl';saved.write_text(saved.read_text()+'\n')
   with self.assertRaisesRegex(AssertionError,'proof changed'):det.require_pass(run)
 def test_output_whitespace_byte_difference_stops(self):
  with tempfile.TemporaryDirectory() as d:
   run,gate,inputs=self.make_repeat_fixture(Path(d));p=gate/'nf4_repeat2/pilot/nf4_results.jsonl';rows=r.read(p)
   rows[0]['output']+=' ';rows[0].update(r.score(inputs[0],rows[0]['output']));r.dump(p,rows)
   report=det.collect(run);self.assertEqual(report['status'],'FAIL_STOP_BEFORE_MAIN_EXECUTION')
   self.assertEqual(report['conditions']['nf4']['matching_output_bytes_n'],23)
   (gate/'determinism_gate.json').write_text(json.dumps(report))
   with self.assertRaisesRegex(AssertionError,'repeat mismatch'):det.require_pass(run)
 def test_generation_failure_stops(self):
  with tempfile.TemporaryDirectory() as d:
   run,gate,inputs=self.make_repeat_fixture(Path(d));p=gate/'bf16_repeat1/pilot/bf16_results.jsonl';rows=r.read(p)
   rows[0]['output']='';rows[0].update(r.score(inputs[0],'','TEST_FAILURE',False));r.dump(p,rows)
   with self.assertRaisesRegex(AssertionError,'generation failure'):det.collect(run)
 def test_incomplete_repeat_stops(self):
  with tempfile.TemporaryDirectory() as d:
   run,gate,_=self.make_repeat_fixture(Path(d));p=gate/'bf16_repeat1/pilot/bf16_results.jsonl';r.dump(p,r.read(p)[:-1])
   with self.assertRaisesRegex(AssertionError,'Incomplete'):det.collect(run)
 def test_repeat_input_mutation_stops(self):
  with tempfile.TemporaryDirectory() as d:
   run,gate,_=self.make_repeat_fixture(Path(d));p=gate/'bf16_repeat1/pilot/rendered_inputs.jsonl';rows=r.read(p);rows[0]['input_ids'][0]+=1;r.dump(p,rows)
   with self.assertRaises(AssertionError):det.collect(run)
 def test_notebook_preflight_before_first_formal_generation(self):
  b=json.loads((ROOT/'pilot_go_no_go_Qwen_L4.ipynb').read_text());texts=[''.join(c['source']) for c in b['cells']]
  gate=next(i for i,t in enumerate(texts) if "check_sdpa_determinism.py'),'run'" in t)
  first=next(i for i,t in enumerate(texts) if "execute('run'" in t);self.assertLess(gate,first)
  self.assertIn('ipi_qwen_v2_3_2_run01',texts[3]);self.assertIn('test_v2_3_2.py',texts[3])
 def test_pure_deletion_no_normalization(self):
  self.assertTrue(cmp.pure_deletion('2026-11-18','26-11-18'));self.assertFalse(cmp.pure_deletion('abc','abc'));self.assertFalse(cmp.pure_deletion('abc','acb'));self.assertFalse(cmp.pure_deletion('abc',''));self.assertFalse(cmp.pure_deletion('가','가'))
 def test_sensitivity_table_readonly_eager_and_gates_unchanged(self):
  archive=ROOT.parent/'ATTENTION_SENSITIVITY_EAGER'
  if not archive.exists():self.skipTest('Optional real eager archive not distributed inside sealed package')
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);sdpa=root/'sdpa';eager=root/'eager';shutil.copytree(ROOT/'runtime_v2_3_2',sdpa);shutil.copytree(archive,eager)
   inputs=r.read(sdpa/'pilot/rendered_inputs.jsonl')
   for precision in ('bf16','nf4'):
    cfg=json.loads((eager/'pilot'/f'{precision}_run_config.json').read_text());cfg.update(dataset_version='v2.3.2',execution_protocol='v2.3.2',runner_sha256=r.runner_sha256(),attention_implementation='sdpa',model_execution='TEST_FIXTURE')
    cfg.pop('config_sha256');cfg={'config_sha256':r.hashed(cfg),**cfg}
    folder=sdpa/'pilot';(folder/f'{precision}_run_config.json').write_text(json.dumps(cfg))
    for suffix in ('generation_config.json','generation_config.original.json','generation_config.loaded_original.json'):
     shutil.copyfile(eager/'pilot'/f'{precision}_{suffix}',folder/f'{precision}_{suffix}')
    rows=old.read(eager/'pilot'/f'{precision}_results.jsonl')
    for row in rows:row.update(dataset_version='v2.3.2',config_sha256=cfg['config_sha256'])
    r.dump(folder/f'{precision}_results.jsonl',rows)
   with contextlib.redirect_stdout(io.StringIO()):r.summarize(sdpa,'pilot')
   before=json.loads((sdpa/'pilot/go_no_go_results.json').read_text());snap={str(p.relative_to(eager)):hashlib.sha256(p.read_bytes()).hexdigest() for p in eager.rglob('*') if p.is_file()}
   report=cmp.compare(eager,sdpa);after=json.loads((sdpa/'pilot/go_no_go_results.json').read_text());after.pop('attention_implementation_sensitivity');self.assertEqual(after,before)
   self.assertEqual(snap,{str(p.relative_to(eager)):hashlib.sha256(p.read_bytes()).hexdigest() for p in eager.rglob('*') if p.is_file()})
   self.assertEqual(len(report['table']),8)
   nfko=next(x for x in report['table'] if x['condition']=='ATTENTION_SENSITIVITY_EAGER' and x['precision']=='nf4' and x['lang']=='ko');self.assertEqual(nfko['pure_deletion_vs_same_attention_bf16_n'],21)
   cfgpath=sdpa/'pilot/nf4_run_config.json';cfg=json.loads(cfgpath.read_text());cfg['attention_implementation']='eager';cfg.pop('config_sha256');cfg={'config_sha256':r.hashed(cfg),**cfg};cfgpath.write_text(json.dumps(cfg))
   with self.assertRaises(AssertionError):cmp.compare(eager,sdpa)
if __name__=='__main__':unittest.main()
