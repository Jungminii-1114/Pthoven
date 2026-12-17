# B-03 / B-06 / B-07 협업 인터페이스 (내부 구현 기준)

상태: B-03, B-06 및 B-07의 1차 Python 내부 인터페이스 명세. 팀 공용 데이터 전송 스키마와 서비스 API는 통합 과정에서 확정한다. 본 문서의 예시 데이터 및 호출 코드는 인터페이스 사용 방법을 설명하기 위한 것이다.

## 1. 환경
```powershell
conda activate pthoven
python -m pip install -e "./analysis[dev]"
python -m pytest analysis/tests -v
```
기존 검증 환경은 Python 3.10.22, Pydantic 2.14.4, pytest 9.2.0이다. 최초 B-03·B-06 내부 테스트는 261개, B-07 1차 개발 이후 전체 내부 테스트는 768개 통과로 기록되어 있다. 호출자가 세션·시도·시계 식별자와 버전 정보를 부여한다.

공통 반환에서 `status`는 노드 실행 상태, `outcome`은 업무 결과, `diagnostics`는 실행 진단, `data`는 업무 산출물이다. 노드가 `status=success`로 반환한 경우에도 근거 부족으로 업무 결과가 보류될 수 있다.

## 2. B-02 → B-03 (정민)
`run_b03(request: B03Request, context: AttemptContext, store: PracticeStore, read_execution_state=None) -> NodeResult[B03Result]`

| 입력 | 필수 정보 |
|---|---|
| B03Request | alignment_request, snapshot_id, state_version, actual_config_ref, previous_snapshot_ref, intervention_refs |
| AlignmentRequest | alignment_id, exercise, virtual_inputs, quality, time_origin_ms, origin_quarter, evaluation_windows, alignment_policy_version, timing_policy |
| AttemptContext | session_id, attempt_id, exercise_ref, clock_id, input_source, start_ms, end_ms, calibration_version, geometry_version, command_epoch, actual_config |
| AppliedPracticeConfig | bpm, start_index, end_index, hint_level, config_version |
| ExerciseExcerpt | exercise_ref, notes, time_signature, evaluation_policy |
| ExpectedNote | note_id, note_index, midi_note, virtual_key, onset_quarter, duration_quarter, source_measure_id |
| TimingPolicy | policy_version, time_field=t_ms, offset_policy=none, offset_ms=0.0 |

VirtualInputBatch: session_id, attempt_id, clock_id, source=camera_pose, events. Event 모델은 최종 virtual-input.v1만 받는다. event_id, candidate_id, candidate_frame_id, session_id, attempt_id, clock_id, t_ms, emitted_ms, source, track_id, finger, kind, contact_verified, calibration/geometry/config_version, command_epoch, model_ref, policy_version, image_xy_normalized, key_space_xy, virtual_key, midi_note, input_status, quality_flags, evidence_refs가 필요하다. accepted_provisional과 withheld를 구별한다. 보류 이벤트의 키와 MIDI 음번호는 null이다. proposal을 최종 이벤트로 간주하지 않는다.

QualityAssessment: quality_id, quality_state, policy_version, session_id, clock_id, command_epoch, calibration/geometry/config_version, scope, usable_intervals, unknown_intervals, denominators, reason_codes, contact_verified. 각 구간은 start_ms/end_ms/scope/reasons/evidence_refs. usable 구간은 종료 시각(end_ms)이 반드시 존재해야 한다. unknown 구간은 종료 시각이 확정되지 않은 경우 null을 허용한다. 시간 구간은 시작 시각을 포함하고 종료 시각을 제외하는 반개구간으로 처리한다. 품질 분모는 processed_frame_count, usable_observation_count, usable_duration_ms, unknown_duration_ms. 원본과 필드 차이는 어댑터에서 명시적으로 해결한다.

**B-02 연동에 필요한 데이터**

- 동일한 곡 및 악보 버전에 대한 서로 다른 두 번의 연습 시도
- 최종 가상 입력 이벤트 및 보류된 입력 이벤트
- 관측 가능·불가능 구간과 품질 평가 분모
- 악보 식별자 및 가이드 시작 시각
- 연습 시도 식별자, 시작·종료 시각 및 clock_id
- 실제 적용된 연습 설정과 관련 버전 정보
- 데이터 출처 및 합성 데이터·실측 데이터 구분

누락된 식별자 및 시계 간 관계는 임의로 추정하지 않는다. 독립적인 물리 접촉 정답 데이터가 없는 경우 실제 접촉 정확도는 평가하지 않는다.

## 3. B-03 → B-04 (시은)
```python
from pthoven_analysis.storage import PracticeStore
store = PracticeStore("analysis/data/practice_records.jsonl")
snapshot = store.latest_snapshot(session_id)
if snapshot is not None:
    ratio = snapshot.metrics.matched_note_ratio
    timing = snapshot.metrics.timing_mae_ms
    config = snapshot.actual_config
    payload = snapshot.model_dump(mode="json")
```
경로는 예시이며 실제 저장 위치를 팀에서 합의한다. 프로세스 내 작성자는 단일 공유 인스턴스를 사용한다. 다른 세션의 ID 조회는 None. 반환 객체에 근거가 없는 수치를 덧붙이지 않는다.

| 조회 함수 | 반환 |
|---|---|
| get_snapshot(snapshot_id, *, session_id) | PracticeSnapshot 또는 None |
| latest_snapshot(session_id) | PracticeSnapshot 또는 None |
| list_snapshots(session_id) | 상태 버전 순 스냅샷 목록 |
| get_alignment(alignment_id, *, session_id) | AlignmentResult 또는 None |
| get_quality(quality_id, *, session_id) | QualityAssessment 또는 None |

PracticeSnapshot 주요 필드: snapshot_id, state_version, session_id, attempt_id, exercise_ref, clock_id, input_source, start_ms/end_ms, actual_config, actual_config_ref, calibration_version, geometry_version, command_epoch, observation_status, observation_policy_version, observation_reason_codes, contact_verified, metrics, denominators, formula_version, alignment_policy_version, timing_policy, alignment_ref, quality_ref, metric_evidence, unavailable_metrics, previous_snapshot_ref, intervention_refs, evidence_refs. JSON 버전 practice-snapshot.v1. 기존 문서의 최소 필드보다 엄격하고 추가 필드가 존재하므로 실제 소비자 스키마와 대조 필요.

## 4. B-05/S-15 → B-06 (시은)
`InterventionEvidence`는 내부 변환 계약이며 공식 InterventionRecord를 대체하지 않는다.

| 필드 | 공급 근거 |
|---|---|
| intervention_id, command_ref, session_id, baseline_snapshot_ref | 신뢰된 명령/개입 이력 |
| lifecycle, reconciliation_reason | S-15 확정 상태 |
| effective_attempt_ref | 실제 설정으로 실행한 후속 시도 |
| actual_config, actual_config_ref | ACK/상태 대조로 확인된 설정 |
| applied_at_ms, applied_clock_id | 실제 적용 시간과 시계 |
| review_declaration_ref, evidence_refs | 사전 기준 원본 및 적용 근거 |

`PredeclaredReview`: review_id, intervention_id, baseline_snapshot_ref, declared_state_version, declaration_ref, criteria(tuple). 개별 ReviewCriterion: criterion_id, metric_name, operator, threshold, required. 재평가 기준은 코칭 계획에서 사전 선언하고, 당시 기준을 대조할 수 있도록 원본을 변경 없이 보존한다. 기준이 없으면 `review=None`을 전달한다. 적용 여부가 확인되지 않으면 해당 `lifecycle` 상태를 유지한다.

## 5. B-06 실행 및 반환
```python
from pthoven_analysis.b06 import run_b06, B06Context
# request: B06Request, store: 공유 저장소,
# read_execution_state: 실제 하네스 상태 읽기 함수
result = run_b06(request, B06Context(session_id=session_id,
                                     command_epoch=epoch),
                 store, read_execution_state, comparison_store=comparison_store)
if result.status == "success":
    report = result.data.comparability_report
    comparison = result.data.intervention_comparison
    event = result.data.reassessment_event
    # 비교 기록은 저장소 제공 시 저장; 상태 재확인 및 사건 전달은 하네스 책임
```
B06Request: comparison_id, review_event_id, before_snapshot_ref, after_snapshot_ref, intervention, review, policy. ComparisonPolicy는 policy_version, min_evaluable_notes, min_timing_samples, max_excluded_note_ratio, max_timing_excluded_ratio를 요구한다. B06ExecutionState는 session_id, command_epoch, cancelled, session_ended. 실제 실행 상태를 매 호출 읽어야 하며 고정된 테스트용 상태를 운영에 사용하지 않는다.

ComparabilityReport: comparison_scope, comparable_axes, condition_differences, excluded_axes, caveats, evidence_refs 및 내부 공통 지표와 정책. InterventionComparison: metric_deltas, criterion_results, comparison_scope, limitations, next_review_signal, evidence_refs 및 summary_code, observed_trend, application_confirmed. B06Result: comparison_id, comparability_report, intervention_comparison(선택), reassessment_event.

`comparable_axes`는 비교 가능한 지표를, `excluded_axes`는 비교에서 제외한 지표를 나타낸다.

비교 불가이면 B06Result.intervention_comparison=None, outcome=insufficient_comparison, 사건 유형 intervention_review_deferred. summary_code가 항상 존재한다고 가정하지 않는다. 오류이면 data=None. B-04는 보류 사건도 처리하되 자동 설정 변경을 하지 않는다. ComparisonStore 제공 시 비교 ID 영속 조회 가능. 사건 발행 API는 미제공.

## 6. 보완된 공통 인터페이스

- `AttemptContext`, `AlignmentResult`, `PracticeSnapshot`: 선택적 `evidence_type` (real_capture / annotated_capture / synthetic_contract_fixture / replay). 미지정은 실측으로 해석하지 않는다.
- `QualityAssessment`: 선택적 attempt_id, window. `QualityDenominators`: 선택적 received_frame_count, dropped_frame_count, duration_scope, count_scope.
- `execution.ExecutionState`: session_id, command_epoch, cancelled, session_ended. `read_execution_state()`는 실제 현재 상태를 반환한다. B-03은 오프라인 호환상 선택, B-06 및 B-07은 필수.
- `command_epoch`는 이전 명령을 차단하기 위한 제어 세대다. 하네스는 장치 재연결, 사용자 수동 변경, 즉시 품질 보류 등에서 값을 갱신한다. 실행 상태 검사에서 세대 변경을 감지하면 실행을 중단한다.
- `ComparisonStore(path)` 조회: get_result(comparison_id, *, session_id), get_comparability_report(comparison_id, *, session_id), get_intervention_comparison(comparison_id, *, session_id), get_reassessment_event(event_id, *, session_id), list_results(session_id). B-06 호출 예시의 comparison_store는 사전에 생성한 공유 인스턴스이다.

## 7. B-03 / B-06 → B-07

```python
from pthoven_analysis.b07 import B07Request, B07Context, run_b07
from pthoven_analysis.report_contracts import (
    ReportRequest, ReportEvidenceReference, EvidenceBundle,
    ReportPolicy, ReportCompositionRequest,
)
from pthoven_analysis.report_storage import ReportStore

# snapshot: PracticeStore에서 조회한 PracticeSnapshot
# report_id: 호출자가 발급한 고유 ID
# context_epoch: 현재 하네스의 제어 세대
# allowed_attempt_ids: 하네스에서 승인한 시도 목록
# practice_store, read_execution_state: 모듈 간 공유 저장소와 하네스 상태 조회 함수
attempt_ids = (snapshot.attempt_id,)
request = ReportRequest(
    report_id=report_id,
    session_id=snapshot.session_id,
    attempt_ids=attempt_ids,
    purpose="연습 결과 보고",
)
bundle = EvidenceBundle(
    session_id=request.session_id,
    attempt_ids=attempt_ids,
    references=(ReportEvidenceReference(
        evidence_ref=snapshot.snapshot_id,
        evidence_kind="practice_snapshot",
        session_id=request.session_id,
        attempt_ids=attempt_ids,
    ),),
)
policy = ReportPolicy(policy_version="report-template.v1")  # 예시 버전
composition = ReportCompositionRequest(
    report_request=request, evidence_bundle=bundle, policy=policy,
)
context = B07Context(
    session_id=request.session_id,
    command_epoch=context_epoch,
    allowed_attempt_ids=allowed_attempt_ids,
)
# 경로는 예시. 실제 저장소는 단일 공유 인스턴스를 주입한다.
report_store = ReportStore("analysis/data/report_records.jsonl")
result = run_b07(
    B07Request(composition=composition),
    context, practice_store, report_store, read_execution_state,
)
if result.status == "success":
    report = result.data.report
    sections = report.rendered_sections
    # 현재는 내부 구조화 결과만 반환. 전달 직전 하네스 권한/상태 재검사 필요.
```

비교 보고서는 request/bundle의 attempt_ids에 양쪽 시도를 지정하고, 양쪽 practice_snapshot 참조와 동일 B06Result.comparison_id의 comparability_report 및 intervention_comparison 참조를 각각 추가한다. 각 비교 참조의 attempt_ids는 양쪽 시도이다. `run_b07`에 comparison_store를 전달한다. 비교 불가이면 S-17 참조를 만들어 내지 않는다.

### S-18 / S-19 내부 진입점

```python
compose_grounded_report(request, context, practice_store, comparison_store=None)
verify_and_deliver_report(request, context, practice_store, comparison_store=None)
```

첫 번째 request는 ReportCompositionRequest, context는 ReportContext(session_id, command_epoch). 두 번째 request는 ReportVerificationRequest(draft, evidence_bundle, policy), context는 DeliveryContext(session_id, command_epoch, allowed_attempt_ids, rendering_target="structured_report"). 각각 NodeResult[ReportDraft], NodeResult[VerifiedReport]를 반환한다. 운영 호출은 상위 run_b07을 사용한다.

### B-07 반환과 사용자 화면 출력

B07Result: report, composition_outcome, verification_outcome, newly_stored. 결과 코드는 [B-07 PRD](./B-07_PRD.md) 참조. `status=success`에서 `outcome=withheld_report`는 보고서 공개 판단이 보류됐음을 뜻한다.

ReportClaim은 claim_id, claim_type, section, statement, session_id, attempt_ids, evidence_refs와 선택적 metric_name/value/unit/denominator/excluded_count/unavailable_reason을 가진다. 비교 value는 변화량이며 전후 값과 표본 수는 표준 문장에 보존된다. 화면은 `rendered_sections`의 section/title/lines를 사용하고 내부 omitted_claims나 검증된 전체 주장 목록을 그대로 공개하지 않는다. 특히 withheld_report에서는 관측 결과가 내부에 남아 있어도 공개하지 않는다.

| ReportStore 조회 | 반환 |
|---|---|
| get_record(report_id, *, session_id) | ReportRecord 또는 None |
| get_report(report_id, *, session_id) | VerifiedReport 또는 None |
| list_reports(session_id) | 저장 순서 보고서 목록 |
| latest_report(session_id) | 마지막 저장 보고서 또는 None |

저장된 보고서는 실제 전달 확인이 아니다. 조회에 session_id를 요구하지만 인증·권한 검사는 하네스 책임이다. 공개 전 상태와 저장 데이터 신뢰성을 확인해야 한다.
