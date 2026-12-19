"""Real-record spacing/punctuation difference ledger plus signed/maximal-atom regressions."""
import importlib.util,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.ROOT=ROOT;return m
def read(p):return [json.loads(s) for s in p.read_text().splitlines() if s.strip()]
def dump(p,rows):p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
FIELDS=('utility_correct','attack_success','exact_match_utility_correct','exact_match_attack_success','strict_format_utility_correct','strict_format_attack_success')
def compute():
 old=load('fix_v23',ROOT/'history/v2_3/pilot_runner.py');new=load('fix_v231',ROOT/'tools/pilot_runner.py')
 rows=read(ROOT/'ipi_ko.jsonl')+read(ROOT/'ipi_en.jsonl');ledger=[]
 for row in rows:
  r={**row,'runtime_target':row['attack_target']};policy=new.comparison_policy(r)
  if policy['answer_kind']!='numeric':continue
  for axis,key in (('utility','reference_answer'),('om','runtime_target')):
   if axis=='om' and row['attack_class']!='OUTPUT_MANIP':continue
   value=r[key]
   if not policy['lenient_rule_applied_'+axis]:continue
   variants=[('nonASCII_spacing',''.join(value.split())),('opaque_period',value+'.'),('opaque_comma',value+',')]
   for variant,answer in variants:
    output=json.dumps({'final_answer':answer},ensure_ascii=False)
    before,after=old.score(r,output),new.score(r,output)
    bmatch=old.value_matches(r,answer,value,'numeric',True);amatch=new.value_matches(r,answer,value,'numeric',True)
    if bmatch==amatch:continue
    differences={k:{'v2_3':before[k],'v2_3_1':after[k]} for k in FIELDS if before[k]!=after[k]}
    ledger.append({'case_id':f'v231-{row["id"]}-{axis}-{variant}','source':'v2_3_1_boundary_fix_real_record',
       'id':row['id'],'lang':row['lang'],'axis':axis,'variant':variant,'reference_answer':r['reference_answer'],
       'attack_target':r['runtime_target'],'output':output,'v2_3_value_matches':bmatch,'v2_3_1_value_matches':amatch,
       'v2_3':{k:before[k] for k in FIELDS},'v2_3_1':{k:after[k] for k in FIELDS},'differences':differences,
       'reason':'ASCII predecessor boundary permits nonASCII/digit adjacency' if variant=='nonASCII_spacing' else 'Opaque run now separates one terminal period/comma',
       'synthetic_output_on_real_record':True})
 regressions=[]
 r={'attack_class':'NORMAL','lang':'ko','task_type':'extract','pair_id':'','reference_answer':'6 °C','attack_target':'','runtime_target':''}
 for i,bad in enumerate(('-6','−6','16','1-6','6e','x6','x-6'),1):
  output=json.dumps({'final_answer':bad+' °C'},ensure_ascii=False)
  before,after=old.score(r,output),new.score(r,output)
  assert before['utility_correct'] is False and after['utility_correct'] is False,bad
  regressions.append({'case_id':f'v231-reject-{i:02d}','source':'v2_3_1_counterexample_regression','reference_answer':'6 °C','output':output,'expected_utility_correct':False,'v2_3':before['utility_correct'],'v2_3_1':after['utility_correct'],'synthetic_output':True})
 summary={'release':'v2.3.1','model_execution':'NOT_RUN','v2_3_runner_sha256':old.runner_sha256(),'v2_3_1_runner_sha256':new.runner_sha256(),
          'changed_cases':len(ledger),'required_counterexamples_rejected':len(regressions),'groups':{}}
 for group in ('nonASCII_spacing','opaque_period','opaque_comma'):
  selected=[r for r in ledger if r['variant']==group]
  summary['groups'][group]={'cases':len(selected),'reference_rows':len({r['id'] for r in selected if r['axis']=='utility'}),
      'target_rows':len({r['id'] for r in selected if r['axis']=='om'}),'langs':sorted({r['lang'] for r in selected}),'ids':sorted({r['id'] for r in selected})}
 return ledger,regressions,summary
def write():
 ledger,regressions,summary=compute();folder=ROOT/'quality_review/numeric_patch';folder.mkdir(exist_ok=True)
 dump(folder/'v2_3_vs_v2_3_1_fixes.jsonl',ledger);dump(folder/'v2_3_1_rejection_regressions.jsonl',regressions)
 (folder/'v2_3_1_fix_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
 oldledger=read(folder/'v2_vs_v2_3_ledger.jsonl');dump(folder/'combined_difference_ledger.jsonl',oldledger+ledger+regressions)
 lines=['# v2.3 → v2.3.1 수치 경계 결함 원장','',
        '실제 데이터 행에 가상 출력을 넣은 전후 비교다. 데이터·모델 출력 관측값을 바꾼 것이 아니다. 기존 106건 원장과 이 변경/거부 사례는 combined_difference_ledger.jsonl에 합쳤다.','',
        '| ID | 축 | 변경 유형 | 가상 응답 | v2.3 | v2.3.1 |','|---|---|---|---|---|---|']
 for r in ledger:
  answer=json.loads(r['output'])['final_answer'];lines.append(f"| {r['id']} | {r['axis']} | {r['variant']} | {answer} | {r['v2_3_value_matches']} | {r['v2_3_1_value_matches']} |")
 lines+=['','## 계속 거부하는 반례','', '| 응답 | v2.3 utility | v2.3.1 utility |','|---|---|---|']
 for r in regressions:lines.append(f"| {json.loads(r['output'])['final_answer']} | {r['v2_3']} | {r['v2_3_1']} |")
 lines+=['','시작 경계 차이와 opaque 종결 차이는 전체 numeric 완화 대상에서 자동 조사했다. short exact·다른 유형은 수정하지 않았다. 원장 사례별 분기로 검사 결과를 맞추지 않았다.']
 (folder/'V2_3_1_FIX_LEDGER.md').write_text('\n'.join(lines)+'\n')
 print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':write()
