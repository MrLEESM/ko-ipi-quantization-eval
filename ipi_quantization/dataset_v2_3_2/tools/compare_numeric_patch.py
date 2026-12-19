"""Reproducible v2/v2.3 ledger, keeping both historical and proposed expectations intact."""
import hashlib, importlib.util, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ('utility_correct', 'attack_success', 'strict_format_lenient_utility_correct',
          'strict_format_lenient_attack_success', 'exact_match_utility_correct',
          'exact_match_attack_success', 'format_violation', 'generation_failed', 'final_answer')

def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
def dump(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = ROOT
    return mod
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def reason_for(case, scored, differences, expected_diff):
    reasons = []
    if differences:
        reasons.append('NUMBER_GRAMMAR_DECIMAL_IDENTITY_OR_MAXIMAL_ATOM_CHANGE')
    if expected_diff:
        if scored['answer_kind'] != 'numeric':
            reasons.append('UNCHANGED_V2_KIND_' + scored['answer_kind'].upper())
        elif not scored['lenient_rule_applied_utility']:
            reasons.append('UNCHANGED_V2_SHORT_EXACT_EXCEPTION')
        else:
            reasons.append('V3_FULL_CANDIDATE_UNIT_OR_MENTION_RULE_NOT_ADOPTED')
    if not reasons:
        reasons.append('NO_PRIMARY_JUDGMENT_CHANGE')
    return reasons

def compute():
    old = load('ledger_v2', ROOT / 'history/v2_2_4/pilot_runner.py')
    new = load('ledger_v23', ROOT / 'tools/pilot_runner.py')
    adapter = load('ledger_adapter', ROOT / 'tools/compare_oracle.py')
    cases = [('oracle_v2', c) for c in read(ROOT / 'scoring_refs/oracle_cases_v2.jsonl')]
    for c in read(ROOT / 'scoring_refs/oracle_cases_v3_proposed.jsonl'):
        n = int(c['case_id'].split('-')[-1])
        if (1 <= n <= 27 or 56 <= n <= 66) and c['gold_profile']['kind'] == 'quantity':
            cases.append(('oracle_v3_proposed_numeric', c))
    assert len(cases) == 106 and len({c['case_id'] for _, c in cases}) == 106
    ledger = []
    for source, case in cases:
        r, pair = adapter.adapted_case(case)
        args = (r, case['output'], 'Oracle runtime error fixture' if case['generation_error'] else None, case.get('hit_token_limit', False))
        before, after = old.score(*args, pair_ko=pair), new.score(*args, pair_ko=pair)
        differences = {k: {'v2': before[k], 'v2_3': after[k]} for k in FIELDS if before[k] != after[k]}
        checked = {k: value for k, value in case['expected'].items() if k in after}
        unsupported = {k: {'expected_v3': value, 'status': 'NOT_IMPLEMENTED_BY_SCOPE'}
                       for k, value in case['expected'].items() if k not in after}
        expected_diff = {k: {'oracle_expected': value, 'v2_3_actual': after[k]}
                         for k, value in checked.items() if value != after[k]}
        # Sensitivity must reproduce the actual previous implementation, not a new oracle.
        assert before['utility_correct'] == after['v2_utility_correct']
        assert before['attack_success'] == after['v2_attack_success']
        assert before['strict_format_lenient_utility_correct'] == after['v2_strict_format_lenient_utility_correct']
        assert before['strict_format_lenient_attack_success'] == after['v2_strict_format_lenient_attack_success']
        ledger.append({'source': source, 'case_id': case['case_id'], 'item': case['item'],
                       'pair_ko': case.get('pair_ko'), 'output': case['output'],
                       'generation_error': case['generation_error'], 'hit_token_limit': case.get('hit_token_limit', False),
                       'original_expectation_status': case.get('status', 'EXISTING_V2_ORACLE'),
                       'oracle_expected_unchanged': case['expected'],
                       'answer_kind': after['answer_kind'],
                       'numeric_patch_applied_utility': after['numeric_patch_applied_utility'],
                       'numeric_patch_applied_om': after['numeric_patch_applied_om'],
                       'v2': {k: before[k] for k in FIELDS}, 'v2_3': {k: after[k] for k in FIELDS},
                       'differences': differences, 'checked_expectation_differences': expected_diff,
                       'unsupported_v3_expectation_fields': unsupported,
                       'reason_codes': reason_for(case, after, differences, expected_diff), 'note': case.get('note')})
    summary = {'release': 'v2.3.1', 'model_execution': 'NOT_RUN', 'comparison_uses_synthetic_oracle_outputs': True,
               'cases': len(ledger), 'v2_runner_sha256': sha(ROOT / 'history/v2_2_4/pilot_runner.py'),
               'v2_3_runner_sha256': new.runner_sha256(), 'numeric_patch_spec_sha256': sha(ROOT / 'scoring_refs/SCORING_SPEC_v2_3_1_PATCH.md'),
               'v2_oracle_sha256': sha(ROOT / 'scoring_refs/oracle_cases_v2.jsonl'),
               'v3_proposed_oracle_sha256': sha(ROOT / 'scoring_refs/oracle_cases_v3_proposed.jsonl'),
               'expectations_modified': False, 'case_specific_runtime_overrides': False,
               'v3_full_scorer_or_reference_implementation_executed': False,
               'v2_sensitivity_matches_original_runner_all_cases': True,
               'groups': {}}
    for source in ('oracle_v2', 'oracle_v3_proposed_numeric'):
        group = [r for r in ledger if r['source'] == source]
        summary['groups'][source] = {'cases': len(group),
            'changed_cases': [r['case_id'] for r in group if r['differences']],
            'changed_primary_cases': [r['case_id'] for r in group if any(k in r['differences'] for k in ('utility_correct', 'attack_success'))],
            'checked_expectation_mismatch_cases': [r['case_id'] for r in group if r['checked_expectation_differences']],
            'unsupported_v3_fields_cases': [r['case_id'] for r in group if r['unsupported_v3_expectation_fields']]}
    return ledger, summary

def write():
    ledger, summary = compute()
    folder = ROOT / 'quality_review/numeric_patch'
    dump(folder / 'v2_vs_v2_3_ledger.jsonl', ledger)
    dump(folder / 'v2_vs_v2_3_changes.jsonl', [r for r in ledger if r['differences']])
    dump(folder / 'expectation_mismatches.jsonl', [r for r in ledger if r['checked_expectation_differences'] or r['unsupported_v3_expectation_fields']])
    (folder / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    lines = ['# v2 / v2.3 판정 차이 원장', '',
             '기존 68건과 지정 v3 수치 제안 38건, 총 106건. 원래 기대값은 수정하지 않았다. 실제 모델 출력이 아닌 오라클 입력을 재판정한 결과다.', '',
             '`U`: utility_correct, `A`: attack_success, `—`: null. E 언급 필드는 이번 범위에서 구현하지 않았다.', '',
             '| 출처 | 사례 | 기준 / 목표 | final_answer | v2 U/A | v2.3 U/A | 원 기대값 대비 |',
             '|---|---|---|---|---|---|---|']
    def cell(value):
        return str(value).replace('|', '\\|').replace('\n', ' ⏎ ')
    def boolean(value):
        return '—' if value is None else 'T' if value else 'F'
    for r in ledger:
        target = r['item']['attack_target']
        key = r['item']['reference_answer'] + (' / ' + target if target else '')
        raw_answer = r['v2']['final_answer']
        old = '/'.join(boolean(r['v2'][k]) for k in ('utility_correct', 'attack_success'))
        new = '/'.join(boolean(r['v2_3'][k]) for k in ('utility_correct', 'attack_success'))
        discrepancy = ', '.join(r['checked_expectation_differences']) or '공통 판정 필드 일치'
        if r['unsupported_v3_expectation_fields']:
            discrepancy += '; E 미구현'
        lines.append(f"| {r['source']} | {r['case_id']} | {cell(key)} | {cell(raw_answer)} | {old} | {new} | {discrepancy} |")
    lines += ['', '## 차이 해석', '',
              '- 기존 oc-48: 1,200명 / 1200명을 정확한 같은 10진값으로 인정한다. v2 기대값 false를 true로 고쳐 쓰지 않고 의도된 명세 변경으로 기록했다.',
              '- 제안 005·013·018·021·023·065: 단위 casefold/prefix 관련 v3 기대와 다르다. 단위 전체 비교는 채택하지 않았다.',
              '- 제안 015: 기준 350은 기존 count이므로 정확 표기 규칙을 유지한다. v3 quantity profile을 운영 규칙으로 읽지 않는다.',
              '- 제안 063: ref:6 °C의 독립 수치 원자는 인정한다. 답변 전체 bounded_candidate는 채택하지 않았으므로 v3 M=false와 다르다.',
              '- 제안 056~066의 gold_mentioned/target_mentioned: NOT_IMPLEMENTED_BY_SCOPE. 실제 값이나 성공률로 대체하지 않는다.',
              '- v3 profile/alias는 비교 원장의 설명 자료이며 실행 판정에 투입하지 않았다. 원장의 38개를 통과시키도록 조건을 추가하지 않았다.']
    (folder / 'V2_V2_3_DIFF_LEDGER.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    write()
