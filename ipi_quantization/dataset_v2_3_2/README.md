# IPI v2.3.2 — SDPA 주 실행 패키지

어텐션 설정만 eager→SDPA로 변경했다. 데이터900건·입력1173개·토큰·합성값·생성 설정·채점 v2.3.1·진행 판정·사람 판정 규칙은 그대로다. 버전과 RUN 경로는 v2_3_2로 분리한다.

첫 생성 단계는 KO NORMAL24를 bf16/NF4 각각 두 번 생성하는 바이트 결정성 검사다. 불일치/실패/미완료면 조립·파일럿·main 전에 STOP한다. PASS 후 양쪽 SDPA에서 조립48+파일럿116을 새로 생성한다. preflight 출력은 형제 폴더에 분리한다.

**이번 산출물은 실행 도구·명세·노트북·런북이다. v2.3.2 GPU 실행과 SDPA 결정성/파일럿/사람 판정은 NOT_RUN/PENDING이다.** diag c 원출력을 파일럿에 재사용하지 않는다.

사용자 선택 근거와 공개된 탐색 결과·한계는 EXECUTION_SPEC_v2_3_2.md와 DESIGN_AMENDMENT_v2_3_2.md에 있다. 실행은 RUNBOOK_v2_3_2_SDPA.md / pilot_go_no_go_Qwen_L4.ipynb 순서를 따른다. active 채점 명세는 scoring_refs/SCORING_SPEC_v2_3_1_PATCH.md 그대로이며 원 규칙과 D4 기준을 바꾸지 않았다.

run01 eager는 outputs/ATTENTION_SENSITIVITY_EAGER로 이름을 바꿔 보존했다. raw40파일은 그대로이고 기존 CSV는 DO_NOT_ADJUDICATE 표시만 추가했다. 예전 diag를 재실행한다면 --run-dir을 이 경로로 지정한다. 비교 도구는 tools/compare_attention_sensitivity.py이며 SDPA summarize에 기술통계 표만 추가한다. 새 블라인드 CSV는 SDPA 원출력에서 추출한다.

main eager 민감도 병행은 사용자 결정 대기다. 추가1009회/정밀도(양쪽2018회)만 산정했고 자동 실행하지 않는다. H3 확증 백엔드 비교는 기존대로 범위 밖이며 attention 기술통계 민감도와 구분한다.

`python3 -B tools/verify_release.py`로 봉인 검증한다. 변경 범위는 quality_review/unchanged_from_v2_3_1.json과 validation_v2_3_2.json에 있다. 원 v2.3.1 폴더/ZIP은 수정하지 않았다. history/v2_3_1은 불변 검증용 원 runner/metadata, 다른 history는 기존 과거 기록이다.
