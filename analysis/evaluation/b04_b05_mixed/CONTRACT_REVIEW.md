# B-03~B-07 모듈 간 계약 검토 및 개선안

**권고안은 현재 모델 유지, 경계 변환기 추가, 원본 조회와 사전 선언에 한정한 공통 규약 도입이다.** 아래 신규 상태와 인터페이스는 회의용 제안이다. 기존 프로그램에 적용하지 않았다.

[필드별 비교표 54개 모델·443개 필드](CONTRACT_FIELDS.md) · [후속 개발 계획과 회의 안건](IMPLEMENTATION_PLAN.md) · [1차 시험 기록](README.md) · [기존 API 실행 결과](results.json)

## 1. 범위와 근거

DH 63d5c74271a5605b4037e20e9270b5b3ba00d343과 조회 당시 SE 최신 81ca8a9553843f2b67aa713ded73e640e67c71f3를 비교했다. SE는 별도 bare 사본에서 읽었다. 이번 검토는 정적 소스 분석과 기존 1차 시험 기록 대조다. 신규 연주, 제어 명령, 적용 근거, 개입 효과를 만들지 않았다.

- [DH 인터페이스](../../../docs/prd/B-03-B-06-B-07/INTERFACES.md), [B-06 PRD](../../../docs/prd/B-03-B-06-B-07/B-06_PRD.md), [B-07 PRD](../../../docs/prd/B-03-B-06-B-07/B-07_PRD.md), [공통 모델](../../../docs/plan/05-contracts/data-models.md), [명령 프로토콜](../../../docs/plan/05-contracts/command-protocol.md)
- [SE 모델](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/src/pthoven_vision/coaching_contracts.py), [S-12](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/src/pthoven_vision/coaching.py), [S-13·15](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/src/pthoven_vision/practice_commands.py), [S-14](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/web/practice-command.js), [재평가 수신](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/src/pthoven_vision/reassessment.py)
- [SE Snapshot 문서](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/docs/dh-snapshot-integration.md), [조회·수신 문서](https://github.com/Jungminii-1114/Pthoven/blob/81ca8a9/vision/docs/coaching-store-and-reassessment.md), [인계 조건](https://github.com/Jungminii-1114/Pthoven/tree/81ca8a9/vision/examples/outputs/b04_b05_mixed)

### 문서와 실제 구현의 차이

| 구분 | 문서와 실제 코드 | 해석 및 조치 |
|---|---|---|
| 공통 설계 | 두 브랜치의 data-models, command-protocol, B-04·B-05 노드 문서는 LF 기준 동일하다. 공통 모델 표는 최소 업무 필드 중심이다. | 표를 그대로 역직렬화 스키마로 사용하면 필수 필드가 빠진다. 실제 Validate 단계까지 비교표를 따른다. |
| PracticeSnapshot | SE 문서는 B3 원본 32개 필드와 과거 DH e26d23f를 언급한다. 현재 DH는 32개, SE 동명 모델은 16개다. | analysis_adapter가 14개 필드를 복사하고 unknown_intervals와 evidence_refs를 구성한다. 원본은 source_snapshot.value에 보존한다. JSONL 없이 빈 구간 배열을 관측 공백 0으로 읽으면 안 된다. |
| S-11~12 | 공통 모델 표에 없는 claims가 실제 CoachPlan의 필수 배열이다. rationale 세 키는 S-12의 실행 검증이다. review_criteria는 임의 사전 목록이고 keep_current·observe_more 외에는 비어 있으면 거부된다. | SE의 검증 성공은 DH 재평가 가능성까지 보장하지 않는다. 사전 기준의 불변 원본과 시점 검증이 더 필요하다. |
| S-13~15 | 문서의 상태도는 queued, applied, rejected, expired_before_apply, reconciliation_required, confirmed_applied, confirmed_not_applied, unresolved를 포괄한다. 실제 Ticket은 queued 고정, ACK는 applied/rejected/application_unknown, Record는 confirmed_applied/confirmed_not_applied/reconciliation_required 세 가지다. | 객체별 enum을 분리한다. 만료 전 거절은 reason_code도 보존한다. 서버 대기 시간 초과만으로 미적용 확정 금지. |
| 실제 설정과 ACK | B-05 문서의 실제 설정 출력은 제공되지만 effective_config는 값만 반환한다. Journal에 원본 ACK 전용 저장 열과 설정 ID 발급은 없다. | ACK 값 또는 S15의 actual_values가 존재해도 적용 설정 참조로 쓸 수 없다. |
| B-06 | PRD의 적용 대조·비교 불가 처리와 코드가 일치한다. INTERFACES에서 review=None은 허용하나 필드 생략은 불가하다. | 후속 기록이 없으면 비교 불가 사건이 자동 생성된다는 해석은 잘못이다. 전용 대기 상태는 호출부에 필요하다. |
| B-06→B-04 | DH에는 사건 발행 API가 없다. SE에는 이미 receive_reassessment와 SQLite ReviewInbox가 있다. | 같은 16개 JSON 필드. 송신, 재시도, 전달 확인만 연결한다. 기존 수신기를 중복 개발하지 않는다. |
| B-07 | PRD도 외부 조회 미연결을 표시한다. EvidenceKind에 intervention_record와 application_ack는 있으나 resolver가 없고 coach_plan은 열거에도 없다. | 계약 수용·저장소 조회·실제 주장 검증·사용자 전달을 각각 구분한다. |
| 인계 사례 | SE의 dh-snapshot-integration 예제는 고정 응답 observe_more이고 이번 Mixed의 action은 intervene이다. downstream-contract-review.json은 과거 DH 필드 정적 대조다. | 서로 다른 예제다. 1차 results.json의 실제 DH API 실행 결과를 판단 근거로 사용한다. |

## 2. 데이터 흐름과 공통 연결 규칙

1. B-03은 세션의 실제 연습 조건과 상태 버전을 고정한다. PracticeStore에서 session_id와 snapshot_id로 조회하고 attempt_id, 버전 포함 exercise_ref, clock_id, alignment_ref, quality_ref, actual_config_ref를 대조한다. 동일 곡이나 같은 시각만으로 연결하지 않는다.
2. S-11 CoachPlan은 자체 session_id가 없다. snapshot_ref로 범위를 복원하고 decision_id, claims, evidence_refs, 조회 원본을 함께 보존한다. S-12의 plan_ref는 decision_id이며 validation_id는 별도다. S-13 Ticket의 decision_id는 plan_ref와 같다. 선택된 proposal_refs와 change_set의 ID·작업·인자·snapshot_ref도 비교한다.
3. S-13은 SQLite commands의 command_id 기본 키와 (session_id, decision_id) 유일 제약을 사용한다. 같은 결정의 재전송에는 동일 명령을 재사용한다. 저장된 expected_versions, expected_phase를 적용 직전에 재확인한다. 변경이 없는 계획은 S-13을 실행하지 않는다.
4. S-14 ACK의 session_id와 command_id를 Ticket에서 확인하고 client_clock_id를 Ticket.clock_id와 대조한다. 클라이언트 entries와 probe는 command_id 기반이다. JS save 구현은 주입식이다. 오프라인 메모리 예제를 운영 영속 저장으로 간주하지 않는다.
5. S-15는 command_ref로 Ticket을 찾아 원본 ACK 또는 명령별 probe.command_ack와 대조한다. 현재 설정만 일치하는 probe는 적용 증거가 아니다. 최초 S-15에서 intervention_id를 만들고 재조정 시 재사용한다. Ticket.attempt_ref는 기준 시도, effective_attempt_ref는 적용 대상이다. 두 값을 동일하게 요구하지 않는다.
6. B-03의 다음 실제 시도에는 확인된 설정값과 그 참조, intervention_refs가 함께 전달되어야 한다. after.attempt_id, after.intervention_refs, after.actual_config 및 참조를 대조한다. 시험용 ID는 실제 연주 기록이 아니다.
7. B-06의 comparison_id는 저장 결과와 B-07 비교 조회 키다. review_event_id는 발송 사건별 식별자다. B-04에 event.snapshot_ref로 후속 Snapshot을, baseline_snapshot_ref로 이전 Snapshot을 전달한다. requires_agent_review=true, automatic_action_allowed=false를 유지한다.

### 시계와 버전

- issued_at, expires_at, deadline은 코디네이터 단조 시계 ms다. SE는 발행 시 remaining_valid_ms로 상대 유효 시간을 전달한다. S-14는 클라이언트 만료 경계를 검사한다. 전송 필드를 엄격한 Ticket 모델에 그대로 추가하지 않는다. ACK 기한과 명령 만료는 기능이 다르다.
- applied_at_ms는 client_clock_id 기준이다. 같은 시계가 확인된 범위에서 baseline.end_ms ≤ 적용 시각 ≤ after.start_ms를 검사한다. 서로 다른 시계의 숫자를 빼거나 정렬하지 않는다. 후속 시계가 다르면 현재 DH는 APPLICATION_CLOCK_MISMATCH로 처리한다. 시계 재시작 정책은 별도 합의한다.
- SE는 적용 성공 시 config_version을 1 증가시킨다. 재보정·일시정지·재개·종료는 command_epoch도 증가시킨다. 설정 변경만 있는 Mixed는 v1→v2, epoch 1 유지다. 보정 및 좌표 버전 변경은 비교 가능성에 영향을 준다. state_version, config_version, command_epoch를 대체 사용하지 않는다.
- SE Text는 최대 256자, DH Text는 최소 길이만 강제한다. 두 경계에서 JSON 직렬화와 명시적 타입 검사를 한다. bool을 수치로 취급하지 않는다. nullable 필드는 키 생략 가능 여부와 구별한다.

## 3. 핵심 공통 계약 제안

### 적용 설정의 생성 책임

B-05가 적용 확인의 책임을 갖고 세션 설정 저장소가 실제 설정 원본의 ID를 발급하는 안을 권장한다. S-15에서 적용 확정 직후 또는 동일한 저장 단위에서 생성한다. 클라이언트의 원본 applied_values와 phase는 별도 보존한다. 설정 객체에는 bpm, start_index, end_index, hint_level, config_version만 둔다. start/end는 양끝 포함 0 기반이다.

- 세션·명령별 한 번만 설정을 등록한다. 재전송은 원본과 동일하면 같은 참조를 반환하고 다른 내용이면 충돌 처리한다. 설정값만 같은 다른 명령을 하나로 합치지 않는다.
- 설정 저장소가 분리되어 있으면 S-15 확정과 저장 요청을 함께 기록하고 재시도한다. 설정 저장 미완료는 적용 취소가 아니다. 참조가 생길 때까지 B-06 요청을 보류한다.
- 세션·설정 참조로 읽고 실제 적용 시도, 설정 버전, 원명령, 적용 시계와 시각, phase를 대조한다. 후속 B-03 호출자는 같은 참조를 전달한다. DH는 ID를 만들거나 기준 config:1을 대입하지 않는다.

### 선언의 시간 순서

S-11 결정 → S-12 검증 → **선언 원본 저장 확인** → S-13 발행 → S-14 ACK → S-15 개입 ID 연결 순서를 권장한다. 현재 DH PredeclaredReview가 요구하는 intervention_id는 사전 선언 당시 존재하지 않을 수 있다.

- B-04가 session_id, decision_id, validation_id, 기준 snapshot_ref와 state_version, 원본 review_criteria, 기준별 대상 범위·단위·필수성, 규칙 버전을 변경 불가능한 원본으로 저장한다. 이때 review_id와 declaration_ref를 부여한다. 발행 전 저장 완료를 확인할 수 있는 순서 기록을 보존한다.
- S-15 뒤 별도의 연결 기록이 declaration_ref, decision_id, command_id, intervention_id를 묶는다. DH는 이 연결과 원본을 조회해 PredeclaredReview를 구성하고 InterventionEvidence.review_declaration_ref를 일치시킨다. 사전 원문을 수정하지 않는다.
- 기존 인계본의 선언 부재는 그대로 유지한다. review=None은 허용되지만 기준 충족으로 표시할 수 없다. 상태 버전 비교만으로 선언 시점이나 내용 불변성을 증명하지 못한다. 사전 기준이 요구되는 신규 개입은 저장 실패 시 발행을 차단하거나 팀이 합의한 명시적 관측 전용 모드로 처리한다.

### EvidenceRef와 조회 경계

동일 이름의 단일 EvidenceRef 클래스는 확인되지 않았다. DH MetricEvidence는 지표 산출 근거, SE Evidence는 범위·버전·values를 갖는 조회 결과, SE Claim은 값·단위 주장, DH ReportEvidenceReference는 조회 요청이다. 각 객체의 evidence_refs 문자열 목록만으로 원본의 존재·진위·접근 권한을 보장할 수 없다.

| 근거 | 현재 접근 | 권장 읽기 규약과 검증 |
|---|---|---|
| Snapshot·정렬·품질 | DH PracticeStore 및 SE JsonlSnapshotStore | 기존 세션 한정 조회 유지. 정렬·품질이 없는 경우 원본 부재를 표시 |
| CoachPlan·ValidatedPlan | 실행 trace와 인계 파일 | session_id + decision_id, validation_id로 원본 조회. snapshot_ref, 선택 제안, 근거 묶음 보존 |
| SE Evidence | 런타임 ctx.evidence, 인계 evidence_index, T01~04 | 세션 + evidence_ref로 당시 응답 조회. 과거 시도 조회 시 봉투의 판단 시도와 values의 원본 시도 구분. 현재 상태로 재질의해 과거 응답을 대체하지 않음 |
| 명령·ACK | Journal.get(command_id), 클라이언트 probe(command_id) | 세션 + command_id로 Ticket과 수신 원본 ACK를 별도 조회. ACK ID를 가정하지 않음. 미확정 응답·최종 응답을 수신 순서별로 보존 |
| 개입 | Journal.record(command_id)는 최신 기록, T04는 intervention_reader(ref, session_id=...) 요구 | 세션 + intervention_id 역색인 추가. command_ref로 Ticket 세션 검증. S-15 원본에 세션이 없으므로 기본값으로 일치를 가정하지 않음 |
| 설정·재평가 선언 | 적용 설정 참조와 불변 선언 저장 미제공 | 세션 + actual_config_ref 또는 declaration_ref, 원본·버전·결정 연결 검증 |
| 비교·보고서 | ComparisonStore, ReportStore | 세션 + comparison_id, event_id, report_id. 접근 권한은 하네스가 검증 |

공통 참조의 최소 정보로 종류, 조회 키, 세션, 허용 시도 범위, 스키마 버전을 합의한다. 주장에 따라 값·단위·분모·제외 수·설정 버전·관측 창이 추가된다. 원본 스키마와 저장 시각, 권한, 변경 이력, 원본 바이트 해시를 보존한다. 해시는 동일성 확인용이며 발급자 검증을 대체하지 않는다. 줄바꿈 차이는 원본 SHA와 논리 JSON 동등성을 별도 기록한다. 조회 실패는 미도착, 권한 없음, 범위 불일치, 내용 충돌, 저장 오류로 구분한다. 후자의 오류를 수치 0이나 단순 미측정으로 바꾸지 않는다.
