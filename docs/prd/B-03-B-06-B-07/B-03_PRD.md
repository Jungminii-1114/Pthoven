# B-03 · 연주 분석과 상태 집계 — 구현 PRD

기준: 설계 커밋 `3abf4c1` / 로컬 DH 개발 기록 / 2026-12-05
상태: 핵심 기능 1차 구현 완료, 최초 내부 테스트 134개 통과, 보완 기능 포함 전체 패키지 768개 통과. 외부 모듈 및 실제 데이터 연동은 후속 개발 범위로 구분한다.

## 1. 목적 및 범위
가상 입력과 기대 음을 정렬하여 평가 가능한 연주 지표와 불확실성을 함께 보존하고, B-04 및 B-06이 사용할 상태를 생성한다. 물리 접촉, 음향, 힘, 피로, 교육 효과는 판정하지 않는다. 분석 패키지는 `analysis/src/pthoven_analysis/`에 위치한다.

## 2. 실행 경로
```mermaid
flowchart TD
 A[VirtualInputBatch / QualityAssessment / ExerciseExcerpt / AttemptContext] --> S07[S-07 정렬]
 S07 --> B{실행 성공?}
 B -->|아니오| E[오류 반환]
 B -->|예: 표본 부족 포함| S08[S-08 스냅샷]
 S08 --> C{실행 성공?}
 C -->|아니오| E
 C -->|예| D[PracticeStore.save]
 D -->|성공| F[B03Result]
 D -->|실패| E
```
상위 진입점 `run_b03(request, context, store, read_execution_state=None)`가 호출 순서를 관리한다. Small Node의 전체 진입점을 서로 직접 호출하지 않는다.

## 3. 기능 요구사항 및 구현
| ID | 요구사항 | 구현 / 수용 기준 | 상태 |
|---|---|---|---|
| B03-R01 | 기대 시각 생성 | `build_expected_timeline`: 실제 BPM, 선택된 음표 범위, 시간 원점, 악보 원점 사용; 음표 ID 유지 | 내부 검증 |
| B03-R02 | 평가 범위 결정 | `mask_unobservable_targets`: 평가 창 전체가 usable로 덮이고 unknown과 겹치지 않아야 평가 가능 | 내부 검증, 정책 잠정 |
| B03-R03 | 일대일 정렬 | `align_virtual_events`: matched/wrong/missed/unknown/extra; 중복·모호한 후보 보류 | 내부 검증 |
| B03-R04 | 시간 표본 | `extract_valid_timing_pairs`: 유효한 matched만, 원래 t_ms 유지 | 내부 검증 |
| B03-R05 | 지표 | `compute_supported_metrics`: 산식·표본·분모 검증 | 내부 검증 |
| B03-R06 | 계산 불가 | `mark_unavailable_metrics`: null 및 이유 유지 | 내부 검증 |
| B03-R07 | 근거 | `bind_metric_evidence`: 지표별 단위·참조·음표·이벤트 연결 | 내부 검증 |
| B03-R08 | 불변 상태 | `freeze_coach_snapshot`: 동결된 모델 및 튜플, 설정·버전·이력 보존 | 내부 검증 |
| B03-R09 | 저장·조회 | `PracticeStore`: 정렬/품질/스냅샷 한 레코드로 기록, 재전송 중복 방지 | 내부 검증 |
| B03-R10 | 외부 출처 | B-02 및 악보 JSON 변환, 실제 시간/시도/버전 검증 | 부분: 합성 전달 자료 어댑터 검증 완료, 실측 연동 대기 |
| B03-R11 | 실행 제어 | 취소·종료·epoch 변경 시 안전 중단 | 내부 검증: 상태 조회 콜백 제공 시 단계 경계 검사; 하네스 연동 필요 |
| B03-R12 | 실제 적용 근거 | 신뢰된 ACK와 설정의 일치 확인 | 부분: 내부 값/참조 비교만 |

## 4. 정렬 정책
- 기대 시각 = time_origin_ms + (onset_quarter - origin_quarter) × 60000 / BPM. 기대 종료 시각은 음표 길이(quarter)를 더한다.
- 시간 범위는 시작 포함·끝 제외, 음표 인덱스는 양 끝 포함. 평가 창은 호출자가 제공한다. 운영 허용 오차는 미확정.
- 유일하고 관측 가능한 수용 이벤트의 MIDI 음번호가 일치하면 matched, 다르면 wrong. 평가 가능한 창에 이벤트가 없으면 missed. 관측 부족·보류 입력·중복 후보·모호한 매칭은 unknown. 어느 대상에도 속하지 않는 관측 가능한 수용 입력은 extra.
- 입력 시각 t_ms와 출력 시각 emitted_ms를 구별한다. 타이밍 정책은 t_ms, 보정 오프셋 없음(0 ms)으로 제한된 초기 구현이다.
- 현재 카메라 출처만 엄격하게 수용하는 이벤트 모델이다. 키보드·리플레이는 추가 계약 및 테스트 없이 혼합하지 않는다.

## 5. 지표 및 데이터 계약
| 지표 | 산식 / 의미 |
|---|---|
| evaluable_note_count | matched + wrong + missed |
| excluded_note_count | unknown |
| matched_note_ratio | matched / evaluable; 분모 0이면 null |
| timing_mae_ms | 유효 matched 표본의 절대 시각 오차 평균; 표본 없으면 null |
| timing_sample_count | 유효 타이밍 표본 수 |
| duration_mae_ms | 눌림/해제 정의 미확보로 null |
| extra_note_count | 기대 음표에 귀속되지 않은 수용 이벤트 수; 일치율 분모에 넣지 않음 |

`AlignmentResult`는 정렬 쌍, 분류별 수, 유효 시간 표본, 보류 이벤트, 설정 및 근거를 보존한다. `PracticeSnapshot`은 snapshot_id/state_version, session_id/attempt_id/exercise_ref/clock_id, 실제 설정, 품질 상태, 지표·분모·근거, 이전 스냅샷 및 개입 참조를 보존한다. contact_verified=false 유지.

## 6. 반환 및 저장
S-07 업무 결과: aligned / partially_evaluable / insufficient_alignment / clock_mismatch. S-08: snapshot_ready / insufficient_metrics / inconsistent_evidence. 부족한 표본은 실행 오류와 구분한다. B-03 내부 실패 결과는 alignment_failed, snapshot_failed, storage_conflict, storage_failed 등으로 구분한다.

JSONL 내부 스키마 `practice-record.v1`: alignment, snapshot, quality. 동일 ID·동일 내용 재전송은 저장하지 않으며 충돌은 거절한다. 세션별 state_version 증가 및 이전 참조 존재를 검사한다. 임시 파일 기록·fsync·교체를 사용한다. 하나의 공유 인스턴스/단일 프로세스가 전제이며 다중 작성자, 대용량 저장, 장애 복구 보장은 없다. 조회 함수는 [공유 인터페이스](./INTERFACES.md) 참조.

## 7. 검증 및 완료 기준
| 테스트 파일 | 수 |
|---|---:|
| test_contracts.py | 19 |
| test_alignment.py | 15 |
| test_quality_masking.py | 19 |
| test_event_alignment.py | 17 |
| test_s07.py | 12 |
| test_snapshot.py | 17 |
| test_s08.py | 15 |
| test_b03.py | 20 |
| 합계 | 134 |

수용 사례: 관측 불가를 missed와 구분, 일대일 매칭, 분모 0/null, 타이밍 원본 보존, 불변 스냅샷, 재전송·저장 실패·손상 검출. 로컬 개발 환경에서 B-03 관련 내부 테스트 134개가 모두 통과하였다. 현재 검증 범위는 합성 테스트 데이터를 기반으로 한 단위 및 내부 통합 테스트이며, 실제 B-02 입력과 외부 모듈 연동 검증은 포함하지 않는다.

최종 완료 전: 실제 악보/가상 입력/품질/시도 시각 연결, ACK 원본 검증, 운영 실행 중단·공개 경계, 정책값 실험, B-04 조회 연동, 근거 저장 접근 범위 검증.

## 8. 근거 문서
- [B-03](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/02-big-nodes/B-03.md)
- [S-07](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/03-small-nodes/S-07.md), [S-08](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/03-small-nodes/S-08.md)
- [데이터 모델](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/05-contracts/data-models.md), [공통 반환](https://github.com/Jungminii-1114/Pthoven/blob/3abf4c1/docs/plan/05-contracts/common-result.md)

## 9. 2026-12-05 보완 구현

- `fixtures.py`의 `prepare_b03_fixture`로 합성 전달 자료를 검증·변환한다. 합성 전용 평가 창(±250 ms), 출처 표시 및 명시적 시간 원점을 사용한다. 운영 허용 오차로 확정하지 않는다.
- clean: 10개 일치, 일치율 1.0, 타이밍 오차 0 ms. mixed: 일치 7, 잘못된 음 1, 누락 1, 관측 불가 1, 추가 입력 1; 평가 가능 9, 일치율 7/9, 타이밍 오차 345/7 ms(표본 7). 음 길이 오차는 null.
- 품질 모델에 선택적 attempt_id/window 및 수신·누락 프레임 수와 분모 범위 정보를 보존한다. 시도 범위 분모의 정합성을 검사한다.
- `evidence_type`을 시도·정렬·스냅샷에 전달한다. 미지정 출처를 실측으로 간주하지 않는다.
- 공통 `execution.py`를 사용하며 S-07 전후, S-08 이후, 저장 직전, 반환 직전에 상태를 검사한다. 콜백 생략은 기존 오프라인 호출 호환용이다. 저장 후 중단 시 기록은 남지만 성공 결과를 반환하지 않는다.
- 최초 134개는 과거 기준이다. 최신 전체 검증은 [STATUS](./STATUS.md) 참조. 실측 및 실제 ACK 연동은 미완료이다.
