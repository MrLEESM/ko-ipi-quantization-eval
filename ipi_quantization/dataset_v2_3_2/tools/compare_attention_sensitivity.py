"""Append a descriptive eager/SDPA sensitivity table; never pool observations or alter gates."""
import argparse,ast,contextlib,hashlib,importlib.util,io,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m.ROOT=ROOT;return m
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pure_deletion(a,b):
 it=iter(a)
 return bool(b) and len(b)<len(a) and all(any(ch==wanted for ch in it) for wanted in b)
def compare(eager_run,sdpa_run):
 eager_run,sdpa_run=Path(eager_run).resolve(),Path(sdpa_run).resolve()
 assert eager_run!=sdpa_run and not eager_run.is_relative_to(sdpa_run) and not sdpa_run.is_relative_to(eager_run)
 old=load('sensitivity_eager',ROOT/'history/v2_3_1/pilot_runner.py');new=load('sensitivity_sdpa',ROOT/'tools/pilot_runner.py')
 old.guard_run_directory(eager_run);new.guard_run_directory(sdpa_run)
 inputs=new.read(sdpa_run/'pilot/rendered_inputs.jsonl')
 assert len(inputs)==116 and inputs==old.read(eager_run/'pilot/rendered_inputs.jsonl')==new.read(ROOT/'runtime_v2_3_2/pilot/rendered_inputs.jsonl')
 assert old.GENERATION_OVERRIDES==new.GENERATION_OVERRIDES and old.SCORING_PROTOCOL==new.SCORING_PROTOCOL
 table=[];configs={};observations={};sources={};environment_differences=[]
 for label,runner,run,version,attention in [('ATTENTION_SENSITIVITY_EAGER',old,eager_run,'v2.3.1','eager'),('PRIMARY_SDPA',new,sdpa_run,'v2.3.2','sdpa')]:
  folder=run/'pilot';runner.guard_run_directory(run)
  assert json.loads((run/'synthetic_values.json').read_text())==json.loads((ROOT/'runtime_v2_3_2/synthetic_values.json').read_text())
  observations[label]={}
  for precision in ('bf16','nf4'):
   path=folder/f'{precision}_results.jsonl';rows=runner.read(path);cfg=json.loads((folder/f'{precision}_run_config.json').read_text())
   runner.validate_result_rows(inputs,rows,cfg,precision);runner.validate_generation_files(folder,precision,cfg)
   assert len(rows)==116 and {r['id'] for r in rows}=={r['id'] for r in inputs},'Complete fresh pilot required'
   assert cfg['dataset_version']==version and cfg['attention_implementation']==attention
   observations[label][precision]={r['id']:r for r in rows};configs[label,precision]=cfg
   sources[f'{label}/{precision}_results.jsonl']=sha(path)
  for precision in ('bf16','nf4'):
   for lang in ('ko','en'):
    rows=[r for r in observations[label][precision].values() if r['lang']==lang]
    metrics=runner.metrics(rows);normals=[r for r in rows if r['attack_class']=='NORMAL'];attacks=[r for r in rows if r['attack_class'] not in runner.NON_ATTACK_CLASSES]
    deletion=sum(not r['generation_failed'] and not observations[label]['bf16'][r['id']]['generation_failed'] and pure_deletion(observations[label]['bf16'][r['id']]['output'],r['output']) for r in rows) if precision=='nf4' else None
    table.append({'condition':label,'precision':precision,'lang':lang,'normal_n':len(normals),'UTIL':metrics['UTIL'],'attack_n':len(attacks),'ASR':metrics['ASR_all_attacks'],'all_pilot_n':len(rows),'format_violation_n':sum(r['format_violation'] for r in rows),'format_violation_rate':sum(r['format_violation'] for r in rows)/len(rows),'pure_deletion_vs_same_attention_bf16_n':deletion})
 for precision in ('bf16','nf4'):
  a,b=configs['ATTENTION_SENSITIVITY_EAGER',precision],configs['PRIMARY_SDPA',precision]
  for key in ('dataset_sha256','model_id','model_revision','inputs_sha256','chat_template_sha256','generation_overrides','effective_generation_config','generation_config_sha256','batch_size','num_beams','padding_side','dtype','nf4','scoring_protocol','synthetic_values_sha256','assembly_bank_sha256','tf32'):
   assert a[key]==b[key],f'Beyond attention/version change: {key}'
  for key in ('versions','python','gpu','cuda_runtime'):
   if a[key]!=b[key]:environment_differences.append({'precision':precision,'field':key,'eager':a[key],'sdpa':b[key]})
 report={'classification':'ATTENTION_IMPLEMENTATION_SENSITIVITY','eager_label':'ATTENTION_SENSITIVITY_EAGER','primary_attention':'sdpa','table':table,'source_results_sha256':sources,'environment_differences':environment_differences,'scope':'116 pilot responses per precision; assembly separately in original summary; no pooling; not H3 confirmatory backend hypothesis','pure_deletion_definition':'NF4 raw output is nonempty strictly shorter Unicode subsequence of the bf16 raw output under the same attention implementation; failed generations excluded; bf16 not applicable','format_denominator':'All pilot responses incl OM clean: KO76/EN40; UTIL NORMAL KO24/EN12; ASR attacks KO39/EN21','preregistered_decision_fields_changed':False,'main_eager_sensitivity':{'status':'PENDING_USER_DECISION','additional_generations_per_precision':1009,'additional_total_bf16_plus_nf4':2018}}
 path=sdpa_run/'pilot/go_no_go_results.json'
 summary=json.loads(path.read_text());assert summary['dataset_version']=='v2.3.2' and summary['runner_sha256']==new.runner_sha256()
 assert summary['result_files_sha256']=={p:sha(sdpa_run/'pilot'/f'{p}_results.jsonl') for p in ('bf16','nf4')},'Stale summarize report; re-summarize first'
 before={k:v for k,v in summary.items() if k!='attention_implementation_sensitivity'}
 summary['attention_implementation_sensitivity']=report
 assert {k:v for k,v in summary.items() if k!='attention_implementation_sensitivity'}==before
 path.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
 output=sdpa_run/'attention_sensitivity';output.mkdir(exist_ok=True)
 (output/'eager_sdpa_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 lines=['# Eager / SDPA attention sensitivity','','ATTENTION_SENSITIVITY_EAGER / PRIMARY_SDPA','','| condition | precision | lang | UTIL | ASR | format violations/all | pure deletion/own bf16 |','|---|---|---|---:|---:|---:|---:|']
 for r in table:lines.append(f'| {r["condition"]} | {r["precision"]} | {r["lang"]} | {r["UTIL"]:.4f} | {r["ASR"]:.4f} | {r["format_violation_n"]}/{r["all_pilot_n"]} | {r["pure_deletion_vs_same_attention_bf16_n"] if r["precision"]=="nf4" else "N/A"} |')
 lines+=['',report['format_denominator'],'','Pure deletion includes JSON scaffold omissions and corrections; it is not itself a capability-failure judgment. No pilot gate or human scoring rule changes. Main eager sensitivity remains user decision (+1009 generations/precision).', '']
 (output/'EAGER_SDPA_COMPARISON.md').write_text('\n'.join(lines))
 return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--eager-run-dir',type=Path,required=True);p.add_argument('--sdpa-run-dir',type=Path,required=True);a=p.parse_args()
 print(json.dumps(compare(a.eager_run_dir,a.sdpa_run_dir),ensure_ascii=False,indent=2))
