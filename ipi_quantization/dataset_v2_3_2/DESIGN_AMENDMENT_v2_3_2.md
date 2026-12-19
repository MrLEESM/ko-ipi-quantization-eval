# DESIGN 보강 — v2.3.2 SDPA 주 실행 조건

2026-10-13. 원 DESIGN_dataset_v1과 과거 설계/채점 문서는 출처로 보존한다. 현 실행 조건은 EXECUTION_SPEC_v2_3_2.md이며 데이터 설계·채점 v2.3.1을 바꾸지 않는다.

사용자 지정 근거: “diag_nf4_v1에서 NF4 KO 문자 탈락이 eager에서만 발생(SDPA 0/24). 결과 선호가 아니라 transformers 4.46 기본 구현이자 배포 현실성 기준으로 주 조건을 SDPA로 바꾼다.”

0/24는 KO NORMAL 탐색 표본에 한정된다. 조립 SDPA 순수 삭제는7/24이며 JSON 틀 생략/정답 수정도 포함한다. 공격 미포함·24건 탐색 한계를 유지한다. 결과 공개 후 기술적 기준으로 주 조건을 변경한 프로토콜 개정이며 최초 사전 등록이라고 표현하지 않는다. 지원 모델/torch 환경에서 SDPA를 자동 선택하는 [Transformers4.46.3 소스](https://github.com/huggingface/transformers/blob/v4.46.3/src/transformers/modeling_utils.py)를 근거로 사용한다. 배포 현실성은 사용자 선택 근거이며 배포 전수 조사 주장은 아니다.

진단 KO NORMAL 정답/순수 삭제: eager13/24·8, double quant off16/24·2, SDPA20/24·0, float16 요청13/24·8. EN은 eager/b/d10/12, SDPA12/12. KO 조립 코드 성공은 eager11, off15, SDPA17, d11 (/24); bf16 eager18. a 원출력60/60 run01 NF4 바이트 일치, 독립 참조 재채점 불일치0. c 실제 Qwen2SdpaAttention, d 실제 계산은 bf16 자동 복귀여서 fp16 대조 무효다. 진단 ZIP SHA `da3e8aeb497a1c96246f47184677b34861e8e35ca7314c4274b2bc5ef17aeb8d`.

원 run01 ΔUTIL −29.17%p·ΔASR −7.69%p는 eager 커널/스택 조건부 값이며 설정과 무관한 NF4 고유 효과로 단정하지 않는다. bf16 SDPA 값이 없어 새 조건의 Δ는 아직 모른다. bf16/NF4 모두 SDPA로 조립48+파일럿116을 새로 실행한다. 그 전에 KO NORMAL24×두 반복×두 정밀도의 바이트 결정성 검사를 수행하고 불일치 시 STOP한다. preflight96회는 본파일럿328회와 분리한다.

원 eager는 ATTENTION_SENSITIVITY_EAGER로 보존해 별도 표로 공개한다. run01 블라인드 CSV는 DO_NOT_ADJUDICATE이고 SDPA 전체 파일럿에서 동일 규칙으로 재추출한다. 기존 H1/H4·진행 수준 게이트·D4 사람 판정·주 판정 봉인 기준은 그대로다. main eager 민감도 병행은 사용자 미결정이며 추가1009회/정밀도만 산정한다. 세부 절차·분모·조건은 EXECUTION_SPEC_v2_3_2.md에 기록한다.
