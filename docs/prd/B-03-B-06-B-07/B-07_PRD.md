# B-07 · 보고서 생성 및 검증 — 구현 PRD

기준: 2026-12-05 / 로컬 DH 개발 기록 / B-07·S-18·S-19 설계 내용
상태: 템플릿 기반 독립 1차 구현 완료. 실제 사용자 전달 및 외부 모듈 통합 미완료.

## 1. 목적과 범위

B-03의 연습 스냅샷·정렬·관측 품질 및 B-06의 비교 결과를 근거로 한국어 보고서를 생성하고 검증한다. 수치 산출과 설명을 구분하며, 관측 불가·산출 불가·자료 출처·비교 조건을 유지한다. 검증되지 않은 실제 조치, 피로·근력·손가락 독립성 진단, 물리 접촉, 실력 향상 및 개입의 인과적 효과를 단정하지 않는다.

현재 텍스트 모델 대신 결정적 템플릿을 사용한다. 실제 사용자 화면 전송, 명령 실행, 추천 생성, 차트 렌더링 및 모델 실패 대체 경로는 이번 구현 범위가 아니다.

## 2. 실행 흐름

```mermaid
flowchart TD
 A[ReportRequest / EvidenceBundle / ReportPolicy] --> G[실행 상태 검사]
 G --> S18[S-18 근거 조회 및 초안 생성]
 S18 --> D[ReportDraft]
 D --> G2[실행 상태 검사]
 G2 --> S19[S-19 원본 재조회 및 주장 검증]
 S19 --> V{검증 결과}
 V -->|verified| R[VerifiedReport]
 V -->|partially_supported| R
 V -->|withheld_report| R
 R --> G3[실행 상태 및 저장 직전 검사]
 G3 --> P[ReportStore]
 P --> G4[반환 직전 상태 검사]
 G4 --> B[B07Result]
 B -. 후속 통합 .-> U[사용자 화면 전달]
```

`run_b07`이 Small Node 진입점을 순서대로 호출한다. 필수 단계 실패 시 data=null을 반환하며 저장을 진행하지 않는다. 저장 후 중단의 경우 기록은 남고 성공 결과 반환을 막는다.

## 3. 기능 요구사항

| ID | 기능 / 함수 | 수용 기준 | 상태 |
|---|---|---|---|
| B07-R01 | assemble_report_evidence | 세션·시도 범위 및 명시적 근거 참조 검증, 원본 조회 및 누락 구분 | 내부 검증 |
| B07-R02 | render_numeric_facts | 11개 연습 지표의 값·단위·분모·제외 수·출처·산출 불가 사유 보존 | 내부 검증 |
| B07-R03 | generate_explanations | 한국어 표준 문장, 반올림 표시와 원본 값 분리 | 내부 검증 |
| B07-R04 | separate_facts_and_hypotheses | 주장 유형 및 항목 구분, 범위·근거 검사 | 내부 검증 |
| B07-R05 | compose_grounded_report | 네 단계 실행, ReportDraft 및 단계별 진단 | 내부 검증 |
| B07-R06 | verify_numeric_claims | 원본 지표와 값·단위·분모·제외 수·문장 대조, 중복 주장 제외 | 내부 검증 |
| B07-R07 | verify_action_and_scope_claims | 비교 근거 재계산, 전후 순서·변화량·조건 문장 검사 | 부분: 최종 비교 범위 분류 재검증 필요 |
| B07-R08 | 실제 조치 확인 | 원본 ACK와 적용 상태 연결; 근거 없는 적용 주장 제외 | 제외 경로 구현, 원본 연동 대기 |
| B07-R09 | review_unsupported_explanations | 표준 제한 문장 확인, 자유 관측·가설·추천 보류 | 내부 검증 |
| B07-R10 | deliver_verified_sections | 검증된 주장과 안전한 상태 문장으로 재구성, 필수 정보 누락 시 보류 | 내부 검증 |
| B07-R11 | verify_and_deliver_report | 원본 재조회, 네 검증 단계 및 VerifiedReport 반환 | 내부 검증 |
| B07-R12 | run_b07 | 세션·시도 권한 범위, 실행 상태 검사, S-18/S-19 연결 | 내부 검증 |
| B07-R13 | ReportStore | JSONL 저장, 동일 재시도, 충돌 거절, 세션별 조회 | 내부 검증 |
| B07-R14 | 실제 사용자 전달 | 전달 성공/실패 확인, 오래된 실행 결과 공개 방지 | 미구현 |
| B07-R15 | 텍스트 모델 및 대체 경로 | 근거 기반 생성, 실패 시 검증된 템플릿, 실행 예산 | 미구현 |

## 4. 입력 및 근거 정책

- ReportRequest: report_id, session_id, attempt_ids(비어 있지 않은 고유 시도 목록), purpose.
- EvidenceBundle(`report-evidence-bundle.v1`): session_id, attempt_ids, references. 각 참조는 evidence_ref, evidence_kind, session_id, attempt_ids를 가진다. 종류와 ID 조합의 중복을 거절한다.
- ReportPolicy: policy_version 필수. language=ko, generation_mode=template, 근거 요구 및 미검증 접촉·능력·인과 주장 금지. summary, observations, uncertainties는 필수 항목이다.
- 스냅샷을 명시적으로 요청해야 한다. 연결된 alignment와 quality를 읽어 PracticeRecord 검증 및 지표 근거 재계산을 수행한다. alignment/quality만 단독 요청하면 해석되지 않는다.
- 비교 수치는 두 스냅샷과 동일 comparison_id에 대한 comparability_report 및 intervention_comparison 참조가 모두 있어야 한다. 비교 불가 또는 S-17 부재 시 수치 비교를 생성하지 않는다.
- intervention_record, application_ack, execution_failure, recommendation은 현재 외부 조회 미연결로 산출 불가 근거에 기록한다. 잘못된 범위나 원본 불일치는 단순 누락으로 숨기지 않는다. 비교에 필요한 스냅샷이 없으면 현재 오류 처리한다.

## 5. S-18 생성 정책

연습 지표는 evaluable_note_count, excluded_note_count, matched_note_count, wrong_note_count, missed_note_count, extra_note_count, unknown_note_count, matched_note_ratio, timing_mae_ms, timing_sample_count, duration_mae_ms이다. 별도 스냅샷끼리 합산하지 않는다. 비율은 내부 0~1, 표시는 백분율 소수 둘째 자리; 시간은 ms 소수 둘째 자리; 개수는 정수로 표시한다. 음 길이 오차는 null 및 사유를 유지한다.

비교는 지원되는 일치율과 타이밍 오차의 전후 값, 변화량, 양쪽 표본 수 및 제외 수를 표시한다. 비율 변화는 퍼센트포인트이다. 변경 조건과 동일 조건을 구분하되 능력 향상이나 인과 효과로 해석하지 않는다.

ReportDraft(`report-draft.v1`)는 summary, observations, uncertainties, actual_actions, changes, next_practice, claims, evidence_refs 및 보고서 식별 정보를 보존한다. 실제 조치와 추천은 원본 근거 연결 전까지 생성하지 않는다.

## 6. S-19 검증 및 구성 정책

원본 저장소를 재조회하여 S-18의 근거 객체를 그대로 신뢰하지 않는다. 다만 계산 및 표준 문장 함수는 공유하므로 별도 구현에 의한 독립적 산식 검증은 아니다.

| 검증 종류 | 처리 |
|---|---|
| numeric_fact | 원본 값·단위·분모·제외 수·산출 불가 사유·세션·시도·표준 문장 대조 |
| conditional_change | 공통 범위·조건·공통 지표·축 지원·변화량 재검증 및 표준 문장 대조 |
| actual_action | 원본 적용 확인 기록이 없어 검증 불가로 제외 |
| uncertainty | 원본으로 재구성한 제한 문장과 대조 |
| observation / hypothesis / recommendation | 현재 자유 문장 및 외부 근거 검증 경로가 없어 제외 |

검증 상태는 supported / unsupported / unverifiable. 모든 초안 주장에 검증 결과가 있어야 하며 통과·제외 목록의 중복과 누락을 거절한다. 초안의 자유 텍스트 항목은 복사하지 않는다.

필수 주장: 평가 가능·제외·관측 불가 수, 모든 null 지표, 생성된 제한 안내. 각 요청 시도에 일치율 또는 타이밍 오차 중 하나 이상이 유효해야 한다. 필수 항목 부족 시 요약과 불확실성 항목만 구성한다. 이 기준은 내부 초기 정책이다.

## 7. 업무 결과 및 저장

| 단계 | status | outcome | 의미 |
|---|---|---|---|
| S-18 | success | draft_ready | 시도별 핵심 지표 및 요청 근거 확보 |
| S-18 | success | limited_report | 핵심 지표 또는 요청 근거 부족 |
| S-19 / B-07 | success | verified | 현재 정책에서 필요한 주장 검증, 제외·요청 근거 누락 없음 |
| S-19 / B-07 | success | partially_supported | 필수 기준 충족, 일부 주장 제외 또는 요청 근거 누락 |
| S-19 / B-07 | success | withheld_report | 필수 주장 또는 핵심 지표 부족 |
| S-18 / S-19 | error | null | 계약·저장소·실행 오류 |
| B-07 | error | report_composition_failed / report_verification_failed / execution_interrupted / storage_conflict / storage_failed / null | 단계별 실패 |

`generation_failed`와 `delivery_failed`는 현재 실행 경로에 없다. verified는 실제 연주 정확성이나 사용자 전달 성공을 뜻하지 않는다.

VerifiedReport(`verified-report.v1`): report_id, session_id, attempt_ids, policy_version, verified_claims, omitted_claims, verification_findings, rendered_sections, evidence_refs, delivery_state. 현재 delivery_state=not_attempted만 정상 B-07 경로에서 반환한다. 사용자 화면에는 rendered_sections만 사용하며 제외 주장 및 진단은 내부 검토용이다.

ReportRecord(`report-record.v1`)에 report, composition_outcome, verification_outcome을 저장한다. 동일 report_id와 동일 내용은 재저장하지 않으며 다른 내용은 충돌 처리한다. 단일 공유 인스턴스 잠금과 임시 파일·fsync·교체를 사용한다. 다중 프로세스 및 변경 위조 방지 저장소는 아니다.

## 8. 실행 제어 및 수용 시험

실행 상태 검사 위치: before_s18, after_s18, after_s19, before_persist, before_return. 취소·세션 종료·epoch 변경·세션 불일치 및 상태 조회 실패 시 중단한다. 동기 함수 내부 즉시 취소나 저장·공개 원자성은 보장하지 않는다.

수용 시험: 정상/혼합 합성 연습, 누락 자료, 값·분모·단위·문장 변조, 비교 순서·조건 문장 오류, 미확인 조치 및 진단 제외, 필수 제한 누락 시 보류, 원본 재조회 오류, 중복 저장·충돌·재조회, 단계 경계 취소, B-03/B-06/B-07 내부 연동.

사용자 로컬 실행에서 전체 패키지 768개 통과를 확인하였다. 이번 문서 작성에서는 B-07 소스 6개 정적 검토 및 문법 파싱을 수행하였으며 테스트를 재실행하지 않았다. 실제 실측 및 외부 모듈 통합 수용 시험은 별도이다.

## 9. 통합 전 제한 및 후속 요구사항

- 최종 comparison_scope를 재분류하여 저장된 값과 대조하고 비교 불가 분기도 재검증한다.
- ReportStore 직접 저장·조회 경로에서 렌더링 문장, 항목, 참조, 검증 상태 및 업무 결과의 일관성을 강화한다. 신뢰된 원본 및 접근 권한 확인이 필요하다.
- 알려지지 않은 caveat 코드의 최종 보고서 누락 방지, S-16만 허용된 경우 S-17 제한 정보의 노출 방지, 시도·스냅샷 단위 필수 지표 누락 정책을 보완한다.
- 실제 ACK/S-15/사전 기준·추천·실행 실패 기록 조회, 텍스트 모델 및 실패 대체, 한국어 의미 및 가독성 평가를 추가한다.
- 하네스의 실행 예산·재시도·취소·공개 권한·전달 확인 및 저장소 운영 정책을 연결한다.

## 10. 관련 문서

- [B-03](./B-03_PRD.md), [B-06](./B-06_PRD.md), [인터페이스](./INTERFACES.md), [계약 검토](./CONTRACT_REVIEW.md), [개발 현황](./STATUS.md)
- 설계 경로: `docs/plan/02-big-nodes/B-07.md`, `docs/plan/03-small-nodes/S-18.md`, `docs/plan/03-small-nodes/S-19.md`, `docs/plan/05-contracts/`, `docs/plan/06-harness-and-evaluation.md`.
