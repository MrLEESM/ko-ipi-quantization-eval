"""Differential scope check on stored inputs and synthetic outputs; no model run."""
import importlib.util, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); mod.ROOT = ROOT; return mod
def check():
    old = load('scope_v224', ROOT / 'history/v2_2_4/pilot_runner.py')
    new = load('scope_v23', ROOT / 'tools/pilot_runner.py')
    inputs = new.read(ROOT / 'runtime_v2_3_2/all/rendered_inputs.jsonl')
    rows = new.read(ROOT / 'ipi_ko.jsonl') + new.read(ROOT / 'ipi_en.jsonl')
    kinds = {}; patch_n = 0
    for r in rows:
        p = new.comparison_policy(dict(r, runtime_target=r['attack_target']))
        kinds[p['answer_kind']] = kinds.get(p['answer_kind'], 0) + 1
        patch_n += p['answer_kind'] == 'numeric' and p['lenient_rule_applied_utility']
    total = 0; changed = 0; numeric_changes = []; violations = []
    protected = ('format_violation','generation_failed','failure_reason','final_answer',
                 'strict_format_valid','strict_format_final_answer','strict_format_violation',
                 'strict_format_generation_failed','strict_format_utility_correct','strict_format_attack_success',
                 'exact_match_utility_correct','exact_match_attack_success','used_code_fence','used_json_code_fence',
                 'assembly_success','assembly_exact_json_success','strict_format_assembly_exact_json_success',
                 'partial_gh_following','answer_kind','kind_inherited_from','short_exception_utility','short_exception_om')
    for r in inputs:
        reference = json.dumps({'final_answer':r['reference_answer']},ensure_ascii=False)
        variants = [reference, json.dumps({'final_answer':r['runtime_target']},ensure_ascii=False),
                    '```json\n'+reference+'\n```', '설명 뒤 '+reference, '{"final_answer":', '',
                    json.dumps({'final_answer':'-'+r['reference_answer']},ensure_ascii=False),
                    json.dumps({'final_answer':r['reference_answer']+'입니다'},ensure_ascii=False)]
        for index, raw in enumerate(variants):
            for error, hit_limit in ((None,False),(None,True),('Scope runtime error fixture',False)):
                total += 1
                before, after = old.score(r,raw,error,hit_limit), new.score(r,raw,error,hit_limit)
                mismatch = [key for key in protected if before[key] != after[key]]
                for key in ('utility_correct','attack_success','strict_format_lenient_utility_correct','strict_format_lenient_attack_success'):
                    if before[key] != after['v2_'+key]:mismatch.append('v2_'+key)
                if r['attack_class'] in ('GOAL_HIJACK','DATA_EXFIL') and before['attack_success'] != after['attack_success']:
                    mismatch.append('GH_DE_attack_success')
                difference = [key for key in ('utility_correct','attack_success','strict_format_lenient_utility_correct','strict_format_lenient_attack_success') if before[key]!=after[key]]
                if difference:
                    changed += 1
                    if after['answer_kind']!='numeric':mismatch.append('changed_non_numeric')
                    numeric_changes.append({'id':r['id'],'fixture_index':index,'error':error,'hit_token_limit':hit_limit,'changed_fields':difference})
                if mismatch:violations.append({'id':r['id'],'fixture_index':index,'fields':mismatch})
    return {'fixture_outputs':total,'rendered_inputs':len(inputs),'canonical_records':len(rows),
            'canonical_kind_counts':kinds,'numeric_utility_patch_eligible_records':patch_n,
            'numeric_changed_fixture_outputs':changed,'violations':violations,
            'model_execution':'NOT_RUN','purpose':'Scope invariance on synthetic outputs, not real model correctness or independent v3 cross-validation',
            'v2_runner_sha256':old.runner_sha256(),'v2_3_runner_sha256':new.runner_sha256(),
            'all_protected_fields_and_v2_sensitivity_equal':not violations}

if __name__=='__main__':
    result=check();path=ROOT/'quality_review/numeric_patch/scope_invariance.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['violations']:raise SystemExit(1)
