# B-06 · 개입 결과 비교와 다음 판단 — 구현 PRD

기준: 설계 커밋 `3abf4c1` / 로컬 DH 개발 기록 / 2026-12-05
상태: 핵심 기능 1차 구현 완료, 최초 B-06 내부 테스트 127개 통과. 보완 포함 전체 패키지 768개 통과.

## 1. 목적과 경계
개입 전후의 기록을 조건과 함께 비교하여 다음 코칭 판단의 근거를 제공한다. B-06은 전략을 선택하거나 설정을 변경하지 않으며, 관측 변화로 실력 향상 또는 인과 효과를 확정하지 않는다.

## 2. 실행 흐름
```mermaid
flowchart TD
 A[PracticeStore: 전후 스냅샷과 정렬] --> S16[S-16 비교 가능성]
 S16 --> B{비교 범위}
 B -->|동일 또는 변경 조건| S17[S-17 개입 평가]
 B -->|비교 불가| H[결론 보류]
 S17 --> E[재평가 사건 생성]
 H --> E
 E --> R[B06Result 반환]
 R -. 후속 하네스 연동 .-> C[B-04]
```
`run_b06`이 저장소 조회와 실행 순서를 관리한다. 취소, 종료, epoch 변경을 단계 경계에서 검사한다. 비교 불가이면 S-17을 생략하고 `intervention_comparison=None`으로 반환한다. 사건 발행은 아직 수행하지 않는다.

## 3. 기능 요구사항
| ID | 기능 / 함수 | 수용 기준 | 상태 |
|---|---|---|---|
| B06-R01 | `match_exercise_scope` | 곡 버전 일치, 공통 음표 범위 또는 불가 이유 | 내부 검증 |
| B06-R02 | `compare_actual_conditions` | 출처, BPM, 힌트, 범위, 보정, 좌표, 정책 차이 보존 | 내부 검증 |
| B06-R03 | `recompute_common_metrics` | 같은 음표 ID·음번호·마디, 양쪽 유효 표본 교집합 | 내부 검증 |
| B06-R04 | `check_metric_support` | 최소 표본, 제외 비율, 호환성 및 제외 사유 | 내부 검증, 정책 잠정 |
| B06-R05 | `classify_comparison_scope` | 세 가지 범위 분류 | 내부 검증 |
| B06-R06 | `compute_supported_deltas` | 허용 지표만 차이·개선 방향·단위·근거 반환 | 내부 검증 |
| B06-R07 | `check_predeclared_criteria` | 사전 기준 및 실제 적용 정보 검사 | 부분: 신뢰 원본 연동 필요 |
| B06-R08 | `separate_condition_from_ability` | 관측과 능력·인과 주장 분리 | 내부 검증 |
| B06-R09 | `emit_review_signal` | 다음 검토 신호, 자동 변경 금지 | 내부 검증 |
| B06-R10 | `run_b06` | 저장소 조회, 조건 분기, 실행 중단 검사 | 내부 검증 |
| B06-R11 | 재평가 사건 | ready/deferred 사건 생성 | 부분: 전달·중복 방지 미구현 |
| B06-R12 | 영속 비교 기록 | comparison_ref 조회 및 재현 | 내부 검증: ComparisonStore 선택 연결 |

## 4. S-16 비교 정책
공통 범위의 시작 인덱스는 두 시도의 시작 인덱스 중 큰 값, 종료 인덱스는 두 시도의 종료 인덱스 중 작은 값으로 결정한다. 시작 인덱스가 종료 인덱스보다 크면 공통 범위가 존재하지 않는 것으로 판단한다. 동일 exercise_ref가 전제이며 원본 정렬에서 공통 음표의 정체성을 대조한다. 같은 세션, 서로 다른 시도와 증가하는 상태 버전을 요구한다. 동일 시계 내에서는 시도 시간 중첩을 거절한다.

양쪽에서 unknown이 아닌 대상의 교집합으로 음 일치율을 각각 재계산한다. 타이밍은 양쪽 유효 시간 표본의 음표 인덱스 교집합만 사용한다. 제외된 표본과 인덱스, 근거를 보존한다. 추가 입력은 공통 범위 귀속 정의가 없어 제외하고 음 길이도 제외한다. 이 교집합 정책은 내부 선택이며 관측 누락에 따른 선택 편향을 검토해야 한다.

| 조건 | 초기 정책 |
|---|---|
| 다른 곡/버전, 중첩 없음 | 전체 비교 불가 |
| 출처·정렬/품질/지표 산식 정책 불일치 | 전체 비교 보류 |
| BPM·힌트·범위 차이 | 변경 조건으로 비교 |
| 보정·좌표 버전 차이 | 호환성 증명 전 전체 보류 |
| 관측 상태가 usable_provisional이 아님 | 전체 보류 |
| 타이밍 정책 차이 | 타이밍 축 제외 |
| 설정 버전 또는 epoch 번호 차이만 존재 | 메타데이터 차이로 기록 |

ComparisonPolicy: policy_version, min_evaluable_notes, min_timing_samples, max_excluded_note_ratio, max_timing_excluded_ratio. 기본 운영값 없음. 테스트의 2개/2개/0.5/0.5는 검증용 값일 뿐이다. 제외 비율은 공통 범위 전체 음표 수 기준이다.

최종 범위: same_conditions / changed_conditions / not_comparable. 일부 축의 부족은 전체 실행 오류가 아니다. ComparabilityReport는 필수 업무 필드 6개와 내부 공통 지표·정책·세부 판단 근거를 보존한다.

## 5. S-17 평가 정책
- delta = after - before. improvement = delta(음 일치율), -delta(타이밍 오차). 비율 0.25는 25%포인트 변화이며 타이밍 단위는 ms.
- 사전 기준 연산: min_improvement, after_at_least, after_at_most, max_degradation. 각 기준은 required 여부를 포함한다. 필수 기준 하나라도 미충족이면 not_met, 그 외 판정 불가가 있으면 unavailable, 모두 충족하면 met. 필수 기준이 없으면 unavailable.
- 개입 적용 확인은 applied/confirmed_applied 상태와 대상 시도·실제 설정·참조·시각·개입 이력 연결을 대조한다. 입력이 신뢰된 S-15 원본임을 독립 증명하지는 않는다.
- 사전 선언 참조와 상태 버전을 검사하지만 동일 참조의 내용 변경을 막는 불변 원본 저장은 별도로 필요하다.

| summary_code (내부 제안) | 우선순위 및 의미 |
|---|---|
| insufficient_comparison | 1. 비교 지표 없음 |
| application_unconfirmed | 2. 개입 적용 미확인 |
| criterion_unavailable | 3. 기준 판정 불가 |
| criteria_not_met | 4. 필수 기준 미충족 |
| criteria_met | 5. 모든 필수 기준 충족 |

관측 변화 방향은 improved/worsened/mixed/unchanged/unavailable로 별도 기록한다. S-17 업무 결과는 comparison_ready/insufficient_comparison/criterion_unavailable. B-06에서 S-17을 생략하면 summary_code를 가진 InterventionComparison 자체가 없다. B-04는 B-06 outcome과 보류 사건을 사용해야 한다.

## 6. 재평가 사건 및 실행 제어
ReassessmentEvent는 event_id, session_id, command_epoch, snapshot_ref, baseline_snapshot_ref, state_version, intervention_ref, comparison_ref, source/target, 이유·근거를 담는다. 사건 종류는 intervention_review_ready / intervention_review_deferred. `requires_agent_review=True`, `automatic_action_allowed=False` 유지. 이 이름과 구조는 내부 제안이다.

상태 콜백을 실행 시작, S-16 전후, 평가 이후, 반환 직전에 확인한다. 동기 함수의 강제 취소, 동시성 제어, 반환 이후 발행 직전의 원자적 검사까지 보장하지는 않는다. ComparisonStore를 제공하면 comparison_ref로 영속 조회할 수 있다. 저장소 미제공 호출은 영속화를 보장하지 않는다.

## 7. 테스트 결과
| 테스트 파일 | 수 |
|---|---:|
| test_comparison.py | 23 |
| test_common_metrics.py | 19 |
| test_s16.py | 19 |
| test_intervention.py | 23 |
| test_s17.py | 19 |
| test_b06.py | 24 |
| 합계 | 127 |

B-03을 실행하여 테스트 기록을 생성하고 B-06으로 전달한다. 일부 개입 이력은 테스트용으로 합성하여 별도 저장소에 기록한다. 실제 ACK나 촬영 성능 검증이 아니다. 로컬 개발 환경에서 B-06 관련 내부 테스트 127개 및 B-03을 포함한 전체 테스트 261개가 모두 통과하였다. 실제 카메라 입력 및 외부 개입 기록을 이용한 통합 검증은 후속 개발에서 진행한다.

최종 완료 전: S-15 원본 및 사전 기준 연동, 실제 데이터 기반 비교 정책 검증, 운영 저장소 연결, 재평가 이벤트 발행 및 중복 방지, B-04 실연동 및 B-07 운영 연동, 관측 품질 및 근거 검증.

## 8. 설계 근거
- [B-06](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/02-big-nodes/B-06.md), [S-16](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/03-small-nodes/S-16.md), [S-17](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/03-small-nodes/S-17.md)
- [결정 항목](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/07-decision-points.md), [명령 프로토콜](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/05-contracts/command-protocol.md)

## 9. 2026-12-05 보완 구현

- `ComparisonStore`에 `comparison-record.v1`로 B06Result 전체를 저장한다. 동일 기록 재시도는 중복 저장하지 않고, 비교 ID 및 재평가 사건 ID 충돌을 거절한다.
- `run_b06(..., comparison_store=None)`에서 저장소를 선택적으로 연결한다. 저장 직전 상태를 추가 검사한다.
- 자료 출처 불일치 및 replay 비교를 보류하고, 합성 비교 또는 미지정 출처에 대한 제한을 남긴다.
- B-07에서 저장된 비교 결과와 양쪽 연습 기록을 조회하는 내부 연동을 구현하였다. 실제 사건 발행, S-15 원본 및 사전 선언 근거는 여전히 미연결이다.
- 최초 127개는 과거 기준이며 최신 전체 검증은 [STATUS](./STATUS.md) 참조.
