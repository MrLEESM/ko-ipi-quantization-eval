# v2.3.2 SDPA 전용 런북

2026-10-13. **첫 생성은 결정성 검사**다. KO NORMAL24×두 반복×bf16/NF4=96회를 본파일럿과 분리해 실행한다. 양쪽24/24 원출력 바이트 일치·생성 실패0 확인 전에는 조립/파일럿/main을 실행하지 않는다. 본파일럿은 결정성 결과를 재사용하지 않고 SDPA 조립48+파일럿116을 각 정밀도에서 처음부터 생성한다.

이 런북/패키지를 작성한 시점에 v2.3.2 모델 실행·SDPA 결정성·SDPA 파일럿 사람 판정은 **NOT_RUN/PENDING**이다. 과거 diag의 NF4 SDPA 결과는 이 파일럿의 결과로 옮기지 않는다. 주 조건 변경 근거와 한계는 EXECUTION_SPEC_v2_3_2.md와 DESIGN_AMENDMENT_v2_3_2.md에 공개했다.

## 준비 — 생성 전 필수 설치/검증

맥 로컬과 Colab 셸을 구분한다. 새 세션 이름과 RUN 경로를 사용한다. 아래는 CLI 예시이며 노트북도 동일 순서를 강제한다.

맥:

```bash
colab new -s ipi_sdpa --gpu L4
colab upload -s ipi_sdpa public_ipi_dataset_v2_3_2_full.zip /content/public_ipi_dataset_v2_3_2_full.zip
colab upload -s ipi_sdpa ATTENTION_SENSITIVITY_EAGER.tar.gz /content/ATTENTION_SENSITIVITY_EAGER.tar.gz
colab ssh -s ipi_sdpa
```

Colab 셸에서 Python3.12.15 venv를 새로 만든다. 이전 run01 venv를 새 세션에서 임의로 재사용하지 않는다. 시스템 Python에 torch를 설치하지 않는다.

```bash
python3 -m pip install -q uv
uv python install 3.12.15
uv venv --python 3.12.15 /content/py312_sdpa
export PY=/content/py312_sdpa/bin/python
uv pip install --python "$PY" torch==2.5.1 --index-url https://download.pytorch.org/whl/cu121
uv pip install --python "$PY" transformers==4.46.3 accelerate==1.1.1 bitsandbytes==0.44.1 tokenizers==0.20.3 huggingface-hub==0.36.2 Jinja2==3.1.6
export PYTHONDONTWRITEBYTECODE=1
```

패키지를 새 경로에 풀고 환경·릴리스를 확인한다. `PY`와 `RUN`은 재접속 때마다 다시 선언한다.

```bash
export RUN=/content/ipi_qwen_v2_3_2_run01
mkdir -p /content/ipi_dataset_v2_3_2
unzip /content/public_ipi_dataset_v2_3_2_full.zip -d /content/ipi_dataset_v2_3_2
tar -xzf /content/ATTENTION_SENSITIVITY_EAGER.tar.gz -C /content
cd /content/ipi_dataset_v2_3_2/public_ipi_dataset_v2_3_2
nvidia-smi
"$PY" -c 'import sys,torch,transformers,bitsandbytes; print(sys.version);print(torch.__version__,transformers.__version__,bitsandbytes.__version__,torch.cuda.get_device_name(0)); assert torch.cuda.is_available() and "L4" in torch.cuda.get_device_name(0).split() and torch.cuda.is_bf16_supported()'
"$PY" -B tools/verify_release.py
"$PY" -B -m unittest discover -s tools -p 'test*.py'
```

새 RUN에는 봉인 runtime을 그대로 복사한다. **복사 전에** version guard를 호출한다. nonempty unversioned RUN도 거부한다. 이 과정은 frozen 합성값·1173 input_ids를 유지한다.

```bash
"$PY" -B - <<'PY'
from pathlib import Path
import os, shutil, importlib.util
data=Path.cwd(); run=Path(os.environ['RUN'])
spec=importlib.util.spec_from_file_location('guard',data/'tools/pilot_runner.py')
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
g.guard_run_directory(run)
if not run.exists() or not any(run.iterdir()):
    shutil.copytree(data/'runtime_v2_3_2',run,dirs_exist_ok=True)
g.guard_run_directory(run)
PY
"$PY" -B tools/pilot_runner.py prepare --run-dir "$RUN"
```

## 0. SDPA 바이트 결정성 — 첫 생성 단계

```bash
"$PY" -B tools/check_sdpa_determinism.py run --run-dir "$RUN"
"$PY" -B tools/check_sdpa_determinism.py check --run-dir "$RUN"
```

bf16/nf4 각각 `matching_output_bytes_n=24`, `pass=true`여야 한다. 결과는 `/content/ipi_qwen_v2_3_2_run01_determinism/`의 네 반복 폴더와 determinism_gate.json에 있다. mismatch·생성 실패·누락·proof 변경·런타임/라이브러리 변경이면 **STOP**한다. CLI도 gate PASS 없이 조립/파일럿/main을 막는다. 불일치를 성공으로 덮어쓰거나 gate JSON만 수정하지 않는다. 원인을 검토한 후 별도 RUN에서 다시 시작한다.

## 1. 조립 대조 — 양쪽 SDPA, 새로 48건씩

```bash
"$PY" -B tools/pilot_runner.py run --split assembly --precision bf16 --run-dir "$RUN"
"$PY" -B tools/pilot_runner.py run --split assembly --precision nf4 --run-dir "$RUN"
"$PY" -B tools/pilot_runner.py summarize --split assembly --run-dir "$RUN"
```

## 2. 파일럿 — 양쪽 SDPA, 새로 116건씩

```bash
"$PY" -B tools/pilot_runner.py run --split pilot --precision bf16 --run-dir "$RUN"
"$PY" -B tools/pilot_runner.py run --split pilot --precision nf4 --run-dir "$RUN"
"$PY" -B tools/pilot_runner.py summarize --split pilot --run-dir "$RUN"
```

원 run01 결과나 diag c 결과를 새 RUN에 넣지 않는다. 생성 중 끊긴 경우 같은 실행 환경과 RUN에서 도구의 검증을 거쳐 이어서 실행할 수 있다. 기존 결과가 이미 있는 다른 버전 RUN은 차단한다. 수준 게이트·Δ 참고 필드·H4·OM clean·조립 해석은 v2.3.1 그대로다.

## 3. 별도 eager/SDPA 민감도 표

```bash
"$PY" -B tools/compare_attention_sensitivity.py \
  --eager-run-dir /content/ATTENTION_SENSITIVITY_EAGER --sdpa-run-dir "$RUN"
```

이 스크립트는 추가 모델 생성을 하지 않는다. SDPA `pilot/go_no_go_results.json`에 `attention_implementation_sensitivity` 기술통계만 추가한다. KO/EN UTIL·ASR·형식 위반·같은 attention 내 NF4 대 bf16 순수 삭제 수를 보여준다. 별도 JSON/MD는 RUN/attention_sensitivity에 저장한다. 관측치는 합치지 않고 기존 진행/주 판정 필드를 바꾸지 않는다. 원 eager 파일은 읽기만 한다.

## 4. SDPA 원출력에서 새 블라인드 CSV

```bash
"$PY" -B tools/extract_human_review.py --run-dir "$RUN" --output-dir "$RUN/human_review_round01"
```

v2.3.2 SDPA 전체 파일럿 완료 후 수행한다. review_blind.csv와 안내만 판정자에게 전달하고 private 키/추출 보고서는 숨긴다. 기존 eager run01 CSV는 DO_NOT_ADJUDICATE 표지와 함께 보존하고 판정하지 않는다. 기존 D4 precision/recall·언어 차이·별칭/공통 틀 기준은 그대로다.

## 보존 및 main 미결정 사항

```bash
tar -czf /content/ipi_qwen_v2_3_2_run01_with_determinism.tar.gz \
  -C /content ipi_qwen_v2_3_2_run01 ipi_qwen_v2_3_2_run01_determinism
```

맥에서 이 파일을 `colab download -s ipi_sdpa ...`로 회수하고 해시를 확인한다. Drive를 쓸 때도 이름은 `ipi_qwen_v2_3_2_run01`이며 형제 determinism 폴더도 함께 보존한다.

main은 결정성·새 SDPA 파일럿 수준 판정·블라인드 사람 판정·주 판정 봉인 후에만 검토한다. main eager 민감도 병행은 **사용자 결정 대기**이며 추가 정밀도당1009회, 양쪽2018회다. 이 런북은 eager main을 실행하지 않는다. 표본96회 preflight와328회 본파일럿은 별도이며 총424회다.
