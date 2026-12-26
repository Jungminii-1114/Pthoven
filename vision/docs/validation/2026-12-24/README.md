# DH 데이터 기반 노드 검증·팀 인계 — 2026-12-24

**결과: PASS.** 저장소의 원본 Clean·Mixed 데이터를 입력한 B4(S-09~S-12),
T-01~T-04 조회 및 B5 내부 S-13→JavaScript S-14→S-15 왕복이 기대 결과와 일치했다.
다음 노드의 입출력 설계는 아래 실행 JSON을 기준으로 진행할 수 있다.
**B6의 정상 개입 전후 평가까지 통합됐다는 의미는 아니다.** 아래 계약 변환과 추가 데이터가 필요하다.

- 실행 시각: 2026-12-24T22:36:09.671020+09:00 (Asia/Seoul)
- 데이터 출처: DH `e26d23f06323bd013f97289ca2be8e9ad6890dcf`. 입력 파일 5개가 해당 커밋과 바이트 단위로 일치한다.
- 코드 기준: `SE` HEAD `1615b8c0a6a3227b91bd4d0fd9664f0b5723b2a1` 및 미커밋 작업 내용.
  정확한 입력·코드 파일 해시는 [summary.json](summary.json)에 기록했다.
- 환경: Python 3.12.10, Node.js v24.21.0.
- 검증: 인계 시나리오 12개, 확인 항목 144개,
  실패 0개. 확인 항목 수에는 원본 일치 검사와 회귀 실행 결과도 포함한다.
- 회귀: Python 45개(실패 0, 오류 0,
  생략 0), JavaScript 11개(종료 코드 0).

## 1. 검증 조건과 해석 범위

실제 구현한 Python 노드·저장소 reader·JavaScript 명령 처리 코드를 실행했다.
B4 모델은 테스트가 지정한 도구 호출·계획을 반환하는 고정 응답 모델이다.
Clean의 keep_current, Mixed의 observe_more와 60→50 BPM 변경은 계약 경로를 시험하기 위해 지정한 행동이며
모델의 교수 판단·연주 능력·코칭 효과를 검증한 결과가 아니다.

실제 제어 상태·예산·시계는 오프라인 시험 조건이다. S14는 Node.js에서 실제 JS 코드를 실행하되
메모리 상태·저장 어댑터를 사용했다. 앱 화면·카메라·네트워크 전송·물리 접촉 검증은 포함하지 않는다.
클라이언트 적용 시각은 원본 시도 종료 이후로 두었으며, 전송 만료 시각 변환은 시험용으로 지정했다.
원본 입력 파일은 수정하지 않았다. 다음 시도 ID는 테스트용이며 그 시도의 연주 측정값은 생성하지 않았다.

## 2. 원본 데이터 관측값

| 항목 | Clean | Mixed |
| --- | ---: | ---: |
| 기대 음표 | 10 | 10 |
| 평가 가능 / 제외 | 10 / 0 | 9 / 1 |
| 일치 / 잘못된 음표 | 10 / 0 | 7 / 1 |
| 누락 / 추가 / 관측 불가 | 0 / 0 / 0 | 1 / 1 / 1 |
| 일치율 | 1.000000 | 0.777778 |
| 타이밍 MAE(ms) / 표본 수 | 0.000000 / 10 | 49.285714 / 7 |
| 음 길이 MAE | null | null |
| 관측 불가 시간(ms) | 0.0 | 400.0 |

Mixed는 TRACKING_GAP(18,000~18,400ms)을 보존한다. 관측 불가 1개를 누락 1개와 합산하지 않았다.
두 사례 모두 contact_verified=false, 음 길이 미산출 사유는 PRESS_RELEASE_NOT_DEFINED다.
두 사례는 서로 다른 세션이다. T4의 이전 시도 목록은 각 세션에서 정상적인 빈 배열이다.

## 3. 노드별 확인 결과

| 대상 | 직접 실행한 경로와 결과 | 다음 노드가 소비할 내용 |
| --- | --- | --- |
| S-09 | 정상 trigger→coaching_required, 동일 trigger 재전달→suppressed_duplicate | CoachRequest의 trigger_ref·snapshot_ref·예산·허용 행동 |
| S-10 | context_ready; 지표·분모·null·관측 불가·원본 출처 보존 | CoachContext의 snapshot·evidence·도구 정의 |
| T-01~T-04 | 두 사례에서 실제 JSONL 조회 4개 모두 result_available; 다른 세션·잘못된 범위 거절 | NodeResult[Evidence]. 최상위 도메인 결과가 아닌 values의 value/unit을 읽음 |
| S-11 | 실제 도구 dispatch→지정된 계획; stage 후 실제 설정은 그대로 유지 | CoachPlan의 action·근거·구조화 주장·proposal_refs |
| S-12 | 정상 계획 validated; duration null을 0으로 주장한 계획 rejected | ValidatedPlan의 change_set·expected_versions·apply_at·expires_at |
| S-13 | 변경 있을 때 queued, 같은 계획 재전달 duplicate_ticket·게시 1회; 빈 변경이면 no_change | CommandTicket과 snapshot_ref·실제 제어 버전 |
| S-14 | 경계 전 wait_for_boundary→applied; 재전달·저장 복원 뒤 duplicate_ack, 실제 commit 1회 | ApplicationAck의 applied_values·actual_versions·client_clock_id·effective_attempt_ref |
| S-15 | ACK 부재 reconciliation_required·실제 설정 유지; 명령별 probe ACK 후 intervention_confirmed | InterventionRecord와 확인된 다음 시도 actual_values |
| S-14~S-15 거절 | 클라이언트 정책이 변경을 허용하지 않으면 rejected→intervention_rejected, commit 0회 | confirmed_not_applied, 다음 시도 적용 설정 없음 |
| 재평가 수신 | DH 단일 시도를 자기 자신과 비교하는 부적절한 사건 거절; 회귀에서 동시·중복·재시작·대기·장애 검사 | 실제 B6 ready/deferred 사건의 정상 왕복은 데이터 추가 후 검증 필요 |

하네스에서 실제 제어 epoch가 판단 중 변경되면 model_unavailable과 STALE_CONTROL_CONTEXT로 중단한다.
이 outcome만 보고 모델 제공자 장애로 단정하지 말고 diagnostics의 error_code를 함께 읽어야 한다.
부분 시간 창에서는 원본 전체 프레임 분모를 재사용하지 않는다. 프레임 나이도 근거가 없으면 null과 사유를 반환한다.

## 4. 팀원에게 전달할 실행 결과

모든 JSON은 실제 실행에서 직렬화했다. 성공뿐 아니라 예상한 거절도 검증 통과에 포함한다.

| 시나리오 | 실제 outcome | 저장된 입력·출력·진단 |
| --- | --- | --- |
| clean-observe | `validated` | [clean-observe.json](clean-observe.json) |
| clean-guards | `guards_checked` | [clean-guards.json](clean-guards.json) |
| clean-invalid-null | `rejected` | [clean-invalid-null.json](clean-invalid-null.json) |
| clean-stage | `validated` | [clean-stage.json](clean-stage.json) |
| clean-command-roundtrip | `intervention_confirmed` | [clean-command-roundtrip.json](clean-command-roundtrip.json) |
| mixed-observe | `validated` | [mixed-observe.json](mixed-observe.json) |
| mixed-guards | `guards_checked` | [mixed-guards.json](mixed-guards.json) |
| mixed-invalid-null | `rejected` | [mixed-invalid-null.json](mixed-invalid-null.json) |
| mixed-stage | `validated` | [mixed-stage.json](mixed-stage.json) |
| mixed-command-roundtrip | `intervention_confirmed` | [mixed-command-roundtrip.json](mixed-command-roundtrip.json) |
| mixed-stage-for-rejection | `validated` | [mixed-stage-for-rejection.json](mixed-stage-for-rejection.json) |
| mixed-client-rejected | `intervention_rejected` | [mixed-client-rejected.json](mixed-client-rejected.json) |

- observe/stage 파일: 입력 스냅샷, trigger, S09~S12와 도구별 전체 NodeResult, 실행 정책, 변경 전후 제어 상태.
- command-roundtrip/client-rejected 파일: ValidatedPlan→CommandTicket→JS ACK→InterventionRecord,
  중복·복원 결과, ACK 미수신 결과, 다음 시도 설정과 최종 상태.
- [summary.json](summary.json): 모든 확인 항목의 expected/actual·파일 해시·환경·회귀 결과.
- [python-tests.log](python-tests.log), [javascript-tests.log](javascript-tests.log): 회귀 테스트별 결과.

## 5. B6·후속 노드 설계 시 필요한 계약 조정

DH intervention.py 선언과 저장된 실행 JSON의 필드를 정적으로 비교했다.
DH 패키지 자체의 Pydantic 검증이나 B6 실행을 했다는 의미는 아니다.
근거: [downstream-contract-review.json](downstream-contract-review.json).

### S15 InterventionRecord → B6 InterventionEvidence

원본 InterventionRecord를 그대로 넘기면 필드가 일치하지 않는다. 신뢰할 수 있는 명령·적용·선언 저장소를
결합하는 인계 어댑터를 설계해야 한다. 필요한 필드를 임의의 문자열로 채우면 안 된다.

| B6 필드 | 인계 시 가져올 출처 |
| --- | --- |
| intervention_id / command_ref / lifecycle / effective_attempt_ref / applied_at_ms / reconciliation_reason | S15 InterventionRecord |
| session_id / baseline_snapshot_ref | 연결된 CommandTicket.session_id / snapshot_ref |
| actual_config | 확인된 actual_values에서 bpm·start_index·end_index·hint_level·config_version만 분리. phase는 설정 모델에서 제외 |
| actual_config_ref | 실제 적용 설정 저장소가 부여·보관한 불변 참조. 현재 S15 출력에 없음 |
| applied_clock_id | 확인한 ACK의 client_clock_id와 ticket.clock_id를 검증하여 연결 |
| review_declaration_ref | 적용 전에 저장한 사전 재평가 선언의 참조. 현재 별도 저장 필요 |
| evidence_refs | 위 명령·적용·설정·사전 선언 기록의 실제 조회 가능한 참조 |

record의 requested_values와 actual_versions는 추가 근거로 보존한다.
reconciliation_required나 confirmed_not_applied를 confirmed_applied로 바꾸지 않는다.
실제 적용을 확인하기 전 다음 시도의 설정으로 사용하지 않는다.

### B4 review_criteria → B6 PredeclaredReview

현재 실행 예제의 review_criteria는 {metric: evaluable_note_count, next_attempt: true}이며
B6의 ReviewCriterion(criterion_id, metric_name, operator, threshold, required)과 다르다.
DH의 지원 지표는 matched_note_ratio·timing_mae_ms이므로 이름만 바꿔서는 변환할 수 없다.
전략에서 지원 가능한 지표·연산자·임계값을 정하고, baseline_snapshot_ref·declared_state_version·
declaration_ref와 함께 **실제 변경 전에** 저장하는 경계를 정해야 한다.
현재 ValidatedPlan은 review_criteria를 포함하지 않으므로 S12 최종 출력만으로 이 선언을 복구할 수 없다.
S11 trace와 별도의 선언 영속화 책임을 팀 계약에서 연결해야 한다.

### 추가로 받아야 할 데이터·책임

1. 같은 세션·곡의 기준 시도와 실제 변경 후 시도, 실제 적용 ACK, 동일 command/intervention 연결.
2. 위 actual_config_ref와 사전 재평가 선언 및 해당 저장소의 조회 경로.
3. B6가 실제 생성한 intervention_review_ready/deferred 이벤트와 비교 결과.
   현재 수신 컨텍스트는 사건의 참조·사유를 보존하지만 comparison_ref의 수치 결과를 자동 조회하지 않는다.
   후속 전략이 변화량을 사용하려면 ComparisonStore 조회 도구·근거 계약을 추가해야 한다.
4. 코디네이터의 실제 제어 상태·시계 변환·다음 시도 ID 전달.
   B5 서버 위치·정민과의 외부 API 연결은 이전 사용자 요청대로 보류 중이다.

## 6. 재현

저장소 루트에서 실행한다. 생성 폴더 전체를 공유하면 문서·JSON·로그의 상대 링크가 유지된다.

```powershell
$env:PYTHONPATH = 'vision/src'
.venv/Scripts/python.exe vision/examples/verify_dh_nodes.py
```

이 실행은 외부 모델·메시지·서버·GitHub 게시를 호출하지 않는다. 기존 산출물은 같은 경로에 다시 쓴다.
보고서 생성 시 입력과 코드 해시도 다시 계산하므로 미커밋 코드와 결과의 대응을 확인할 수 있다.

## 팀 공유용 짧은 문안

DH의 Clean/Mixed 원본으로 제 담당 B4(S09~S12), T01~T04와 B5 내부 S13→실제 JS S14→S15를
로컬 검증했습니다. 확인 항목 144개와 Python 45개·JS 11개 회귀가 통과했고,
노드별 입력/출력·ACK·진단을 JSON으로 저장했습니다. 관측 불가와 실제 누락, null 지표는 구분해 보존했습니다.
모델 응답과 클라이언트 상태는 시험용이며 실제 코칭 효과나 외부 API 통합 검증은 아닙니다.
B6 설계 시에는 S15 기록→InterventionEvidence 필드 변환, actual_config_ref, 변경 전 재평가 기준의 저장이 필요합니다.
Clean/Mixed는 다른 세션이라 개입 전후로 쓰지 않았고, 정상 B6 왕복에는 같은 세션의 전후 시도·적용 기록·B6 사건이 추가로 필요합니다.
