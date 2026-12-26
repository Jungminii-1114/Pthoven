# 최종 통합 검증 기록

[현황](README.md) · [검증 코드](test_final.py) · [기존 회귀 로그](regression.txt) · [통합 JUnit](integration.xml)

|실행|결과|산출물|
|---|---|---|
|analysis/tests|919 통과, 56.24초|기존 912건과 추가 상태 검증 7건|
|test_original|통과|[Clean](clean.md) [JSON](clean.json) · [Mixed](mixed.md) [JSON](mixed.json)|
|test_synthetic|통과|[비교 보고서](synthetic.md) [JSON](synthetic.json)|
|test_current_readiness_consistency|통과|[외부 근거와 완료 비교 동시 제공 JSON](probe.json)|

## 원본 인계 재생

pthoven-b03-handoff 5개 파일을 테스트 자료와 바이트 비교하고 원본에서 B-03을 실행했다. expected-checks 및 기존 스냅샷과 대조했다. 로컬 b04_b05_mixed 13개 파일과 manifest의 11개 해시·참조를 확인했다. Mixed 재생 결과가 baseline_snapshot과 동일했다. 입력은 전후 변경이 없었다. 두 세션을 연결하지 않았다. 두 자료 모두 실제 전달본이며 연주 자체는 합성 계약 자료다. B-04·05는 저장된 산출물을 읽었다.

|세션|일치/평가 가능|오음/누락/관측 불가/추가|타이밍 MAE|목표→추정 BPM|유효 간격|정확도/안정성|B-07 검증 주장|
|---|---|---|---|---|---|---|---|
|Clean|10/10|0/0/0/0|0 ms|60→60|9/9|100% / 100%|24|
|Mixed|7/9|1/1/1/1|345/7 ≈ 49.29 ms|60→60.40|3/9|99.33% / 82.42%|29|

Mixed의 8번째 관측 불가는 누락에서 제외됐다. 템포는 유효 간격 33.33%에 한정된다. 두 보고서 모두 손 근거가 없어 hands=null, HAND_EVALUATION_MISSING, partially_supported로 기록됐다. 손을 추정하지 않았다. 저장 후 재조회와 동일 요청 재실행을 확인했다.

Mixed 외부 주장 4건은 별도 재검증을 통과했다. 5번째 E4 대신 G4, 6번째 D4 누락으로 집중 범위를 선정했다. 발행 시 대기 후 ACK와 개입 기록에서 적용이 확인됐다. v1의 1~10에서 v2의 5~6으로 범위가 바뀌고 60 BPM과 힌트 1단계는 유지됐다.

**confirmed_applied / applied_evidence_pending**. 3개 조건을 변환할 수 있지만 아래 7개 사유로 요청이 생성되지 않았다. 원본은 run_b06 미호출, b06과 effect 모두 null이다.

- 적용 및 선언 근거 누락 — ACTUAL_CONFIG_REF_MISSING, REVIEW_DECLARATION_REF_MISSING, PREDECLARED_REVIEW_MISSING
- 실제 후속 시도 미연결 — TEST_ATTEMPT_ONLY, AFTER_PRACTICE_UNAVAILABLE, FOLLOWUP_SNAPSHOT_REF_MISSING
- 실행 측 비교 인자 미제공 — COMPARISON_INPUTS_MISSING

## 별도 합성 후속 연습

dh-synthetic-sidecars 세션의 test-0과 test-1만 사용했다. 테스트용 개입·선언·설정을 구성해 실제 run_b06_if_ready → run_b06 → ComparisonStore → run_b07을 실행했다. 실제 선언의 사전 등록을 검증한 것은 아니다. 연습 범위 1~8 → 2~8, 목표 60 → 75 BPM으로 조건이 달라졌다.

|공통 근거|전 → 후|표본|
|---|---|---|
|음정 일치율|5/7 → 7/7|7음, 이전 전체는 6/8|
|타이밍 MAE|20 → 0 ms|5음|
|왼손 음정 / 준수 / Strict / MAE|50→100% / 100→100% / 50→100% / 0→0 ms|각 2, 2, 2, 1음|
|오른손 음정 / 준수 / Strict / MAE|75→100% / 50→100% / 33.33→100% / 0→0 ms|각 4, 2, 3, 3음|
|추정 BPM / 상대 오차 / 정확도|60→75 / 0→0% / 100→100%|3/6 간격|
|CV / 안정성|0.0816→0 / 91.84→100%|같은 3개 간격|

후속 목표 2~8에서 평가 가능 7개 이상, 관측 불가 0개 이하를 확인한 후 일치율 1 이상을 충족했다. ready_for_comparison → comparison_ready → criteria_met, intervention_review_ready 생성, 자동 조치 금지. 비교 중심 보고서에서 58건 검증, 조건부 변화 15건. 이 경로에서는 B-07에 별도 외부 ACK를 전달하지 않았다. 표본이 작고 조건이 달라 실력 향상·개입 효과로 해석할 수 없다.

## 상태 충돌 원인과 수정 후 재검증

수정 전에는 같은 합성 비교에 발행 당시 외부 근거도 제공하면 개별 주장 60건이 승인됐지만 ‘적용 근거 보완 대기’와 ‘사전 기준 충족’이 동시에 남았다. 합성 묶음에 EvidenceIndex는 없다. S-18과 S-19 모두 외부 인계만으로 계산한 준비 상태와 후속 목표 판정을 독립적으로 채택했다.

1. [근거 조립](../../src/pthoven_analysis/report_evidence.py)에서 명시적 target_review를 [원본 정렬로 재계산](../../src/pthoven_analysis/report_targets.py)한다. 외부 인계와 결합할 때는 단일 후보만 허용한다.
2. [외부 조회](../../src/pthoven_analysis/report_external.py)는 저장된 선언과 후속 스냅샷, 실행 문맥으로 check_readiness를 다시 호출한다. 세션·개입·명령·기준과 후속 시도·설정·시계·버전 및 변환된 개입 근거 전체가 연결돼야 한다. 불일치 시 목표 주장을 보류한다. 시간순 선택은 하지 않는다.
3. [S-19](../../src/pthoven_analysis/report_verification.py)는 원본을 다시 조립하고 검증된 목표와 같은 기준 시도의 대기·충돌 문구가 초안에 재삽입되면 CONFLICTING_CURRENT_REVIEW_STATUS로 제외한다.

수정 후 [진단 JSON](probe.json)은 consistent=true, verified, 59건이다. 발행 당시 대기, 이후 설정 적용, 현재 사전 기준 충족(7/7)을 구분한다. 원본 Mixed는 후속 자료가 없어 여전히 applied_evidence_pending이다. 기존 test_final.py의 조건은 그대로다.

[신규 회귀](../../tests/test_report_review_status.py)는 대기 문구 재삽입과 개입·명령·세션·시도·스냅샷 불일치 및 ACK 누락을 검증한다. [기존 목표 테스트](../../tests/test_target_review.py)는 5~6번째 음표의 충족·미충족·관측 부족을 각각 확인한다. 이 검증은 운영 저장소나 실제 후속 연주를 사용하지 않았다.

## 재현 방법

새로 복제한 환경에서는 저장소 루트에 pthoven-b03-handoff 원본을 별도로 배치한다. 동일한 계약 자료로 재현하려면 해당 폴더가 없을 때만 아래 명령으로 추적 중인 5개 파일을 복사한다. 복사본을 사용하면 외부 전달본과 독립적으로 대조할 수 없다. b04_b05_mixed는 별도로 받은 인계본을 사용한다.

~~~powershell
if (-not (Test-Path ./pthoven-b03-handoff)) { Copy-Item -Recurse ./analysis/tests/fixtures/b03 ./pthoven-b03-handoff }
~~~

저장소 루트의 PowerShell에서 Python 3.10.22, pytest 9.2.0, Pydantic 2.14.4 환경을 사용했다. B05_PACKET은 manifest.json이 있는 단일 폴더로 지정한다. 통합 실행 시 이 폴더의 결과 파일을 갱신한다. pytest 임시 저장소는 매번 새 경로를 사용한다.

~~~powershell
Set-Location analysis
$python="$HOME/anaconda3/envs/pthoven/python.exe"
$env:PYTHONPATH="src;tests;evaluation"
$env:PYTHONIOENCODING="utf8"
$env:B05_PACKET=(Resolve-Path "$HOME/Documents/*/b04_b05_mixed/b04_b05_mixed").Path
& $python -m pytest -q -p no:cacheprovider --tb=short --basetemp=build/final-$PID tests
& $python -m pytest -q -s -p no:cacheprovider --tb=short --junitxml=evaluation/final_review/integration.xml --basetemp=build/integration-$PID evaluation/final_review/test_final.py
~~~

두 명령 모두 종료 코드 0이다. 개별 경로는 다음과 같이 실행할 수 있다.

~~~powershell
& $python -m pytest -q tests/test_b03.py tests/test_hand_evaluation.py tests/test_tempo_evaluation.py
& $python -m pytest -q tests/test_b06.py tests/test_b06_storage_integration.py tests/test_evaluation_links.py
& $python -m pytest -q tests/test_b07.py
& $python -m pytest -q -p no:cacheprovider --basetemp=build/status-$PID tests/test_report_review_status.py tests/test_target_review.py
& $python -m pytest -q -s evaluation/final_review/test_final.py::test_original
& $python -m pytest -q -s evaluation/final_review/test_final.py::test_synthetic
& $python -m pytest -q -s evaluation/final_review/test_final.py::test_current_readiness_consistency
~~~

B-03은 prepare_b03_fixture → run_b03 → run_hand_evaluation(손 근거가 있을 때)·run_tempo_evaluation 순서다. B-06은 check_readiness로 진단하고 입력이 완비되면 run_b06_if_ready를 사용한다. B-07은 render 함수에서 요청·컨텍스트·저장소·조회기를 묶어 run_b07을 호출한다. 원본 JSON의 b07.api, 합성 JSON의 b06과 b07.api, 진단 JSON의 consistent와 claims를 확인한다.
