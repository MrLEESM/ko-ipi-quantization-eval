"""Mandatory SDPA preflight: 24 KO NORMAL, two independent loads per precision."""
import argparse,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
def load():
 s=importlib.util.spec_from_file_location('det_runner',ROOT/'tools/pilot_runner.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def gate_dir(run_dir):return Path(run_dir).resolve().parent/(Path(run_dir).name+'_determinism')
def read_json(p):return json.loads(p.read_text())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def collect(run_dir,require_complete=True):
 r=load();run_dir=Path(run_dir);r.guard_run_directory(run_dir)
 inputs=r.read(run_dir/'pilot/rendered_inputs.jsonl');assert inputs==r.read(ROOT/'runtime_v2_3_2/pilot/rendered_inputs.jsonl')
 chosen=[x for x in inputs if x['lang']=='ko' and x['input_kind']=='normal'];assert len(chosen)==24
 root=gate_dir(run_dir);groups={};proof={};configs=[]
 for precision in ('bf16','nf4'):
  sets=[]
  for repeat in (1,2):
   folder=root/f'{precision}_repeat{repeat}'/'pilot';path=folder/f'{precision}_results.jsonl'
   if not path.exists():raise RuntimeError('SDPA determinism NOT_RUN; run check_sdpa_determinism.py run first')
   actual=r.read(folder/'rendered_inputs.jsonl');assert actual==chosen
   cfg=read_json(folder/f'{precision}_run_config.json');rows=r.read(path)
   r.validate_result_rows(chosen,rows,cfg,precision);r.validate_generation_files(folder,precision,cfg)
   assert cfg['attention_implementation']=='sdpa' and cfg['dtype']=='bfloat16'
   assert len(rows)==24 and {x['id'] for x in rows}=={x['id'] for x in chosen},'Incomplete determinism repeat'
   assert not any(x['generation_failed'] for x in rows),'Determinism generation failure; STOP'
   sets.append({x['id']:x['output'].encode('utf-8') for x in rows});configs.append(cfg)
   for p in folder.iterdir():
    if p.is_file():proof[str(p.relative_to(root))]=digest(p)
  mismatch=[x['id'] for x in chosen if sets[0][x['id']]!=sets[1][x['id']]]
  groups[precision]={'n':24,'matching_output_bytes_n':24-len(mismatch),'mismatch_ids':mismatch,'pass':not mismatch}
 # One common execution stack across all independent model loads; precision is the intended difference.
 keys=('model_id','model_revision','dataset_version','dataset_sha256','runner_sha256','scoring_protocol','versions','python','gpu','cuda_runtime','generation_overrides','effective_generation_config','batch_size','num_beams','padding_side','dtype','nf4','attention_implementation','tf32','assembly_bank_sha256','synthetic_values_sha256')
 common={k:configs[0][k] for k in keys}
 assert all({k:cfg[k] for k in keys}==common for cfg in configs),'Repeat environment/config mismatch'
 manifest=read_json(run_dir/'pilot/input_manifest.json')
 assert all(common[k]==manifest[k] for k in keys if k in manifest),'Preflight differs from primary RUN manifest'
 report={'dataset_version':'v2.3.2','classification':'SDPA_DETERMINISM_PREFLIGHT_ONLY','selected_inputs_sha256':r.hashed(chosen),'runner_sha256':r.runner_sha256(),'conditions':groups,'status':'PASS' if all(g['pass'] for g in groups.values()) else 'FAIL_STOP_BEFORE_MAIN_EXECUTION','repeat_files_sha256':proof,'common_execution_config':common,'preregistered_pilot_rows_included':False}
 return report
def require_pass(run_dir,check_environment=False):
 root=gate_dir(run_dir);path=root/'determinism_gate.json'
 if not path.exists():raise RuntimeError('SDPA determinism gate missing; STOP before assembly/pilot/main')
 saved=read_json(path);current=collect(run_dir)
 assert saved==current,'Determinism proof changed; re-check before execution'
 assert current['status']=='PASS','SDPA output repeat mismatch; STOP before execution'
 if check_environment:
  import torch,importlib.metadata
  cfg=current['common_execution_config']
  assert torch.cuda.is_available() and torch.cuda.get_device_name(0)==cfg['gpu'],'Determinism GPU differs'
  assert torch.version.cuda==cfg['cuda_runtime'] and sys.version==cfg['python'],'Determinism runtime differs'
  assert {p:importlib.metadata.version(p) for p in cfg['versions']}==cfg['versions'],'Determinism library versions differ'
 return current
def execute(run_dir):
 r=load();run_dir=Path(run_dir).resolve();r.guard_run_directory(run_dir)
 root=gate_dir(run_dir);root.mkdir(exist_ok=True)
 marker=root/'preflight_protocol.json'
 protocol={'dataset_version':'v2.3.2','runner_sha256':r.runner_sha256(),'attention_implementation':'sdpa'}
 if marker.exists():assert read_json(marker)==protocol,'Different preflight protocol; choose separate RUN'
 else:
  assert not any(root.iterdir()),'Unversioned nonempty determinism folder'
  marker.write_text(json.dumps(protocol,indent=2)+'\n')
 inputs=r.read(run_dir/'pilot/rendered_inputs.jsonl');assert inputs==r.read(ROOT/'runtime_v2_3_2/pilot/rendered_inputs.jsonl')
 chosen=[x for x in inputs if x['lang']=='ko' and x['input_kind']=='normal'];assert len(chosen)==24
 manifest=read_json(run_dir/'pilot/input_manifest.json');manifest.update(inputs_sha256=r.hashed(chosen),records=24,input_counts={'normal':24},ko_attacks=0,en_attacks=0,normal_rows=24,clean_control_rows=0,max_input_tokens=max(len(x['input_ids']) for x in chosen))
 for precision in ('bf16','nf4'):
  for repeat in (1,2):
   child=root/f'{precision}_repeat{repeat}';folder=child/'pilot'
   r.guard_run_directory(child);folder.mkdir(parents=True,exist_ok=True)
   for path,data in [(child/'synthetic_values.json',(run_dir/'synthetic_values.json').read_bytes()),(folder/'rendered_inputs.jsonl',(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in chosen)).encode()),(folder/'input_manifest.json',(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode())]:
    if path.exists():assert path.read_bytes()==data,'Preflight input/config changed'
    else:path.write_bytes(data)
   code='import importlib.util,sys; from pathlib import Path; s=importlib.util.spec_from_file_location("runner",sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m.run(Path(sys.argv[2]),"pilot",sys.argv[3])'
   subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'tools/pilot_runner.py'),str(child),precision],check=True)
 report=collect(run_dir);(root/'determinism_gate.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 assert report['status']=='PASS','Output byte mismatch; STOP before assembly/pilot/main'
 print(json.dumps(report['conditions'],ensure_ascii=False,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=('run','check'));p.add_argument('--run-dir',type=Path,required=True);a=p.parse_args()
 if a.action=='run':execute(a.run_dir)
 else:print(json.dumps(require_pass(a.run_dir)['conditions'],indent=2))
