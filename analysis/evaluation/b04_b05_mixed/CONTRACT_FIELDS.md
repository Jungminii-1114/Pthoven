# DH·SE 필드별 계약 대조표

DH 63d5c74 / SE 81ca8a9. 각 표의 제공→소비, 시점, 저장·조회는 해당 표의 모든 행에 적용한다. 행별 판단을 우선한다. 현재 모델의 타입 표기를 사용했다. 필수는 키 존재 여부이며 null 허용과 별개다. 선택 필드의 기본값은 필수 열에 표시한다.

Text는 비어 있지 않은 문자열이며 SE는 최대 256자다. Counter는 0 이상 정수, PositiveCount는 양의 정수, Number와 Milliseconds는 0 이상 유한 수, PositiveBPM은 양수, Ratio는 0~1이다. Frozen 계열은 DH의 불변 모델이다. JSON 배열은 Python 수신 측의 list·tuple 계약을 확인한다. Any는 타입 제약만으로 의미를 보장하지 않는다. 중첩 객체의 null과 컨테이너 자체의 null은 별개다.

SE 원본은 vision/src/pthoven_vision/coaching_contracts.py, DH 원본은 analysis/src/pthoven_analysis/ 아래 각 절의 파일이다. SE의 원본 JSON에 없는 별도 참조나 정책을 입력값으로 가정하지 않았다.

## DH contracts.py · PracticeSnapshot

**B-03 S08→B-04·06·07** · 시도 평가 확정\
저장·조회 — PracticeStore.get_snapshot(snapshot_id,session_id) 및 JSONL\
기본 판정 — DH 원본 유지. SE 직접 입력 대신 어댑터 사용

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['practice-snapshot.v1'] | 예 | 불가 | 직렬화 계약 버전 | SE 투영 외. source_snapshot 보존 |
| `snapshot_id` | Text | 예 | 불가 | 고정된 연습 결과 ID | 매핑 가능. SE 문자열 길이 확인 |
| `state_version` | Counter | 예 | 불가 | 상태 순번 | 매핑 가능. SE 문자열 길이 확인 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 매핑 가능. SE 문자열 길이 확인 |
| `attempt_id` | Text | 예 | 불가 | 연습 시도 ID | 매핑 가능. SE 문자열 길이 확인 |
| `exercise_ref` | Text | 예 | 불가 | 곡과 연습 버전 참조 | 매핑 가능. SE 문자열 길이 확인 |
| `clock_id` | Text | 예 | 불가 | 관측 시계 식별자 | 매핑 가능. SE 문자열 길이 확인 |
| `input_source` | Text | 예 | 불가 | 입력 출처 | SE 투영 외. source_snapshot 보존 |
| `evidence_type` | EvidenceType ∣ None | 아니오, None | 허용 | 합성 등 근거 유형 | SE 투영 외. source_snapshot 보존 |
| `start_ms` | Milliseconds | 예 | 불가 | 시작 시각 | SE 투영 외. source_snapshot 보존 |
| `end_ms` | Milliseconds | 예 | 불가 | 종료 시각 | SE 투영 외. source_snapshot 보존 |
| `actual_config` | FrozenPracticeConfig | 예 | 불가 | 확정된 실제 설정 | 투영. DH 타입 제약은 원본에서 검증 |
| `actual_config_ref` | Text | 예 | 불가 | 실제 설정 원본 참조 | SE 투영 외. source_snapshot 보존 |
| `calibration_version` | Counter | 예 | 불가 | 보정 버전 | 매핑 가능. SE 문자열 길이 확인 |
| `geometry_version` | Counter | 예 | 불가 | 건반 좌표계 버전 | 매핑 가능. SE 문자열 길이 확인 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 매핑 가능. SE 문자열 길이 확인 |
| `observation_status` | Text | 예 | 불가 | 관측 상태 | 매핑 가능. SE 문자열 길이 확인 |
| `observation_policy_version` | Text | 예 | 불가 | 품질 규칙 버전 | SE 투영 외. source_snapshot 보존 |
| `observation_reason_codes` | tuple[Text, ...] | 예 | 불가 | 관측 상태 사유 | SE 투영 외. source_snapshot 보존 |
| `contact_verified` | Literal[False] | 예 | 불가 | 물리 접촉 검증 여부 | 매핑 가능. SE 문자열 길이 확인 |
| `metrics` | FrozenPracticeMetrics | 예 | 불가 | 연주 지표 묶음 | 투영. DH 타입 제약은 원본에서 검증 |
| `denominators` | FrozenMetricDenominators | 예 | 불가 | 집계 표본과 분모 | 투영. DH 타입 제약은 원본에서 검증 |
| `formula_version` | Text | 예 | 불가 | 계산식 버전 | SE 투영 외. source_snapshot 보존 |
| `alignment_policy_version` | Text | 예 | 불가 | 정렬 정책 버전 | SE 투영 외. source_snapshot 보존 |
| `timing_policy` | FrozenTimingPolicy | 예 | 불가 | 평가 시각 및 보정 규칙 | SE 투영 외. source_snapshot 보존 |
| `alignment_ref` | Text | 예 | 불가 | 정렬 결과 ID | SE 투영 외. source_snapshot 보존 |
| `quality_ref` | Text | 예 | 불가 | 품질 결과 ID | SE 투영 외. source_snapshot 보존 |
| `metric_evidence` | tuple[MetricEvidence, ...] | 예 | 불가 | 지표별 원본 근거 | SE 투영 외. source_snapshot 보존 |
| `unavailable_metrics` | tuple[FrozenUnavailableMetric, ...] | 예 | 불가 | 산출 불가 지표와 이유 | SE 투영 외. source_snapshot 보존 |
| `previous_snapshot_ref` | Text ∣ None | 예 | 허용 | 이전 결과 참조 | SE 투영 외. source_snapshot 보존 |
| `intervention_refs` | tuple[Text, ...] | 예 | 불가 | 시도와 연결된 개입 ID들 | SE 투영 외. source_snapshot 보존 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | SE 조회 가능 참조로 재구성. 원본 별도 보존 |

## DH contracts.py · AppliedPracticeConfig

**세션→B-03·06** · 시도 설정 확정\
저장·조회 — PracticeRecord.snapshot.actual_config\
기본 판정 — SE 설정 5개와 호환. phase 제외

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `start_index` | Counter | 예 | 불가 | 범위 시작 인덱스 포함 | SE 설정 5개와 호환. phase 제외 |
| `end_index` | Counter | 예 | 불가 | 범위 종료 인덱스 포함 | SE 설정 5개와 호환. phase 제외 |
| `bpm` | PositiveBPM | 예 | 불가 | 실제 적용된 4분음표 BPM | SE 설정 5개와 호환. phase 제외 |
| `hint_level` | Counter | 예 | 불가 | 힌트 단계 | SE 설정 5개와 호환. phase 제외 |
| `config_version` | Counter | 예 | 불가 | 설정 변경 순번 | SE 설정 5개와 호환. phase 제외 |

## DH contracts.py · PracticeMetrics

**B-03 S07·08→B-04·06·07** · 정렬·집계 및 동결\
저장·조회 — PracticeSnapshot 내부 필드, 원본 증거는 PracticeStore\
기본 판정 — DH 유지. SE source_snapshot 보존

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `evaluable_note_count` | Counter | 예 | 불가 | 평가 가능 음표 수 | DH 유지. SE source_snapshot 보존 |
| `excluded_note_count` | Counter | 예 | 불가 | 제외 음표 수 | DH 유지. SE source_snapshot 보존 |
| `matched_note_count` | Counter | 예 | 불가 | 음정 일치 수 | DH 유지. SE source_snapshot 보존 |
| `wrong_note_count` | Counter | 예 | 불가 | 오음 수 | DH 유지. SE source_snapshot 보존 |
| `missed_note_count` | Counter | 예 | 불가 | 누락 수 | DH 유지. SE source_snapshot 보존 |
| `extra_note_count` | Counter | 예 | 불가 | 추가 입력 수 | DH 유지. SE source_snapshot 보존 |
| `unknown_note_count` | Counter | 예 | 불가 | 판단 불가 수 | DH 유지. SE source_snapshot 보존 |
| `matched_note_ratio` | Ratio ∣ None | 예 | 허용 | 평가 가능 음표 중 일치율 | DH 유지. SE source_snapshot 보존 |
| `timing_mae_ms` | Milliseconds ∣ None | 예 | 허용 | 타이밍 평균 절대 오차 | DH 유지. SE source_snapshot 보존 |
| `timing_sample_count` | Counter | 예 | 불가 | 유효 타이밍 표본 수 | DH 유지. SE source_snapshot 보존 |
| `duration_mae_ms` | Milliseconds ∣ None | 예 | 허용 | 지속 시간 평균 절대 오차 | DH 유지. SE source_snapshot 보존 |

## DH contracts.py · MetricDenominators

**B-03 S07·08→B-04·06·07** · 정렬·집계 및 동결\
저장·조회 — PracticeSnapshot 내부 필드, 원본 증거는 PracticeStore\
기본 판정 — DH 유지. SE source_snapshot 보존

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `expected_note_count` | Counter | 예 | 불가 | 전체 기대 음표 수 | DH 유지. SE source_snapshot 보존 |
| `evaluable_note_count` | Counter | 예 | 불가 | 평가 가능 음표 수 | DH 유지. SE source_snapshot 보존 |
| `excluded_note_count` | Counter | 예 | 불가 | 제외 음표 수 | DH 유지. SE source_snapshot 보존 |
| `timing_sample_count` | Counter | 예 | 불가 | 유효 타이밍 표본 수 | DH 유지. SE source_snapshot 보존 |
| `duration_sample_count` | Literal[0] | 예 | 불가 | 지속 시간 표본 수 | DH 유지. SE source_snapshot 보존 |

## DH contracts.py · TimingPolicy

**B-03 S07·08→B-04·06·07** · 정렬·집계 및 동결\
저장·조회 — PracticeSnapshot 내부 필드, 원본 증거는 PracticeStore\
기본 판정 — DH 유지. SE source_snapshot 보존

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `policy_version` | Text | 예 | 불가 | 정책 버전 | DH 유지. SE source_snapshot 보존 |
| `time_field` | Literal['t_ms'] | 예 | 불가 | 타이밍 기준 필드 | DH 유지. SE source_snapshot 보존 |
| `offset_policy` | Literal['none'] | 예 | 불가 | 시계 보정 방식 | DH 유지. SE source_snapshot 보존 |
| `offset_ms` | Literal[0.0] | 예 | 불가 | 적용 시각 보정량 | DH 유지. SE source_snapshot 보존 |

## DH contracts.py · MetricEvidence

**B-03 S07·08→B-04·06·07** · 정렬·집계 및 동결\
저장·조회 — PracticeSnapshot 내부 필드, 원본 증거는 PracticeStore\
기본 판정 — DH 유지. SE source_snapshot 보존

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `metric_name` | Text | 예 | 불가 | 지표명 | DH 유지. SE source_snapshot 보존 |
| `value` | Counter ∣ FiniteFloat ∣ None | 예 | 허용 | 주장·측정값 | DH 유지. SE source_snapshot 보존 |
| `unit` | Literal['count', 'ratio', 'ms'] | 예 | 불가 | 측정 단위 | DH 유지. SE source_snapshot 보존 |
| `formula_version` | Text | 예 | 불가 | 계산식 버전 | DH 유지. SE source_snapshot 보존 |
| `input_source` | Text | 예 | 불가 | 입력 출처 | DH 유지. SE source_snapshot 보존 |
| `denominator` | Counter ∣ None | 예 | 허용 | 지표 분모 | DH 유지. SE source_snapshot 보존 |
| `excluded_count` | Counter ∣ None | 예 | 허용 | 제외 수 | DH 유지. SE source_snapshot 보존 |
| `alignment_ref` | Text | 예 | 불가 | 정렬 결과 ID | DH 유지. SE source_snapshot 보존 |
| `quality_ref` | Text | 예 | 불가 | 품질 결과 ID | DH 유지. SE source_snapshot 보존 |
| `actual_config_ref` | Text | 예 | 불가 | 실제 설정 원본 참조 | DH 유지. SE source_snapshot 보존 |
| `note_indices` | tuple[Counter, ...] | 예 | 불가 | 근거 음표 인덱스 목록 | DH 유지. SE source_snapshot 보존 |
| `event_ids` | tuple[Text, ...] | 예 | 불가 | 근거 입력 ID 목록 | DH 유지. SE source_snapshot 보존 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | DH 유지. SE source_snapshot 보존 |
| `unavailable_reason` | Text ∣ None | 예 | 허용 | 미측정 사유 | DH 유지. SE source_snapshot 보존 |

## DH contracts.py · FrozenUnavailableMetric

**B-03 S07·08→B-04·06·07** · 정렬·집계 및 동결\
저장·조회 — PracticeSnapshot 내부 필드, 원본 증거는 PracticeStore\
기본 판정 — DH 유지. SE source_snapshot 보존

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `metric_name` | Text | 예 | 불가 | 지표명 | DH 유지. SE source_snapshot 보존 |
| `reason_code` | Text | 예 | 불가 | 처리 사유 코드 | DH 유지. SE source_snapshot 보존 |
| `input_source` | Text | 예 | 불가 | 입력 출처 | DH 유지. SE source_snapshot 보존 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | DH 유지. SE source_snapshot 보존 |

## SE · PracticeSnapshot

**DH→SE B-04** · analysis_adapter 투영\
저장·조회 — load_analysis_input, JSONL, data.evidence\
기본 판정 — SE 내부 투영. DH 원본 대체 불가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `snapshot_id` | Text | 예 | 불가 | 고정된 연습 결과 ID | 매핑 가능. SE 문자열 길이 확인 |
| `state_version` | Counter | 예 | 불가 | 상태 순번 | 매핑 가능. SE 문자열 길이 확인 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 매핑 가능. SE 문자열 길이 확인 |
| `attempt_id` | Text | 예 | 불가 | 연습 시도 ID | 매핑 가능. SE 문자열 길이 확인 |
| `exercise_ref` | Text | 예 | 불가 | 곡과 연습 버전 참조 | 매핑 가능. SE 문자열 길이 확인 |
| `clock_id` | Text | 예 | 불가 | 관측 시계 식별자 | 매핑 가능. SE 문자열 길이 확인 |
| `actual_config` | AppliedPracticeConfig | 예 | 불가 | 확정된 실제 설정 | 투영. DH 타입 제약은 원본에서 검증 |
| `calibration_version` | Counter | 예 | 불가 | 보정 버전 | 매핑 가능. SE 문자열 길이 확인 |
| `geometry_version` | Counter | 예 | 불가 | 건반 좌표계 버전 | 매핑 가능. SE 문자열 길이 확인 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 매핑 가능. SE 문자열 길이 확인 |
| `observation_status` | Text | 예 | 불가 | 관측 상태 | 매핑 가능. SE 문자열 길이 확인 |
| `contact_verified` | Literal[False] | 예 | 불가 | 물리 접촉 검증 여부 | 매핑 가능. SE 문자열 길이 확인 |
| `metrics` | dict[str, Any] | 예 | 불가 | 연주 지표 묶음 | 투영. DH 타입 제약은 원본에서 검증 |
| `denominators` | dict[str, Any] | 예 | 불가 | 집계 표본과 분모 | 투영. DH 타입 제약은 원본에서 검증 |
| `evidence_refs` | list[Text] | 예 | 불가 | 관련 근거 ID 목록 | SE 조회 가능 참조로 재구성. 원본 별도 보존 |
| `unknown_intervals` | list[dict[str, Any]] | 예 | 불가 | 관측 불가 시간 구간 | Quality에서 추가. 미조회 시 빈 배열 의미 주의 |

## SE · Versions

**세션·S14→B-04·05** · 실행 상태 읽기 및 적용\
저장·조회 — live 및 Ticket·ACK·Journal\
기본 판정 — 설정은 필드별 대조. 버전은 별도 검증

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `config_version` | Counter | 예 | 불가 | 설정 변경 순번 | 설정은 필드별 대조. 버전은 별도 검증 |
| `calibration_version` | Counter | 예 | 불가 | 보정 버전 | 설정은 필드별 대조. 버전은 별도 검증 |
| `geometry_version` | Counter | 예 | 불가 | 건반 좌표계 버전 | 설정은 필드별 대조. 버전은 별도 검증 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 설정은 필드별 대조. 버전은 별도 검증 |

## SE · AppliedPracticeConfig

**세션·S14→B-04·05** · 실행 상태 읽기 및 적용\
저장·조회 — live 및 Ticket·ACK·Journal\
기본 판정 — 설정은 필드별 대조. 버전은 별도 검증

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `bpm` | Number | 예 | 불가 | 실제 적용된 4분음표 BPM | 설정은 필드별 대조. 버전은 별도 검증 |
| `start_index` | Counter | 예 | 불가 | 범위 시작 인덱스 포함 | 설정은 필드별 대조. 버전은 별도 검증 |
| `end_index` | Counter | 예 | 불가 | 범위 종료 인덱스 포함 | 설정은 필드별 대조. 버전은 별도 검증 |
| `hint_level` | Counter | 예 | 불가 | 힌트 단계 | 설정은 필드별 대조. 버전은 별도 검증 |
| `config_version` | Counter | 예 | 불가 | 설정 변경 순번 | 설정은 필드별 대조. 버전은 별도 검증 |

## SE · Evidence

**B-04 도구·S11→S12·향후 B-07** · 조회 및 주장 생성\
저장·조회 — ctx.evidence, 인계 evidence_index 및 coach_plan\
기본 판정 — SE 내부 지원. DH 근거 조회 연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `evidence_ref` | Text | 예 | 불가 | 근거 조회 키 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `attempt_id` | Text | 예 | 불가 | 연습 시도 ID | SE 내부 지원. DH 근거 조회 연결 필요 |
| `exercise_ref` | Text | 예 | 불가 | 곡과 연습 버전 참조 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `versions` | Versions | 예 | 불가 | 관련 설정·보정·좌표·세대 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `kind` | Text | 예 | 불가 | 근거 종류 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `values` | dict[str, Any] | 예 | 불가 | 조회 결과 필드별 값과 단위 | SE 내부 지원. DH 근거 조회 연결 필요 |

## SE · Claim

**B-04 도구·S11→S12·향후 B-07** · 조회 및 주장 생성\
저장·조회 — ctx.evidence, 인계 evidence_index 및 coach_plan\
기본 판정 — SE 내부 지원. DH 근거 조회 연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `evidence_ref` | Text | 예 | 불가 | 근거 조회 키 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `field` | Text | 예 | 불가 | 조회 원문 내 필드 | SE 내부 지원. DH 근거 조회 연결 필요 |
| `value` | Any | 예 | 허용 | 주장·측정값 | Any는 null 허용. 원문과 동일해야 함 |
| `unit` | Text ∣ None | 예 | 허용 | 측정 단위 | SE 내부 지원. DH 근거 조회 연결 필요 |

## SE · CoachPlan

**B-04 S11→S12·향후 B-06·07** · 판단 완료 시\
저장·조회 — trace 및 coach_plan.json, 운영 원본 조회 미확정\
기본 판정 — SE 지원. DH 결정 원본 조회 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `decision_id` | Text | 예 | 불가 | 코칭 판단 ID | SE 지원. DH 결정 원본 조회 추가 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | SE 지원. DH 결정 원본 조회 추가 |
| `evidence_refs` | list[Text] | 예 | 불가 | 관련 근거 ID 목록 | 유지·추가관측 외 비어있지 않아야 함 |
| `action` | Action | 예 | 불가 | 코칭 전략 | SE 지원. DH 결정 원본 조회 추가 |
| `proposal_refs` | list[Text] | 예 | 불가 | 선택 제안 ID들 | SE 지원. DH 결정 원본 조회 추가 |
| `rationale` | dict[Literal['observation', 'hypothesis', 'reason'], str] | 예 | 불가 | 관측·가설·이유 | S12에서 세 키 확인 |
| `review_criteria` | list[dict[str, Any]] | 예 | 불가 | 실행 전 재평가 기준 | 유지·추가관측 외 필수 비어있지 않음. 항목 변환 필요 |
| `user_message` | Text | 예 | 불가 | 사용자 안내문 | SE 지원. DH 결정 원본 조회 추가 |
| `claims` | list[Claim] | 예 | 불가 | 근거 검증 대상 주장 | Evidence.values와 값·단위 대조 |

## SE · ActionProposal

**B-04 S11·12→B-05 S13** · 제안 후 검증\
저장·조회 — 런타임 및 validated_plan.json, 선택 변경은 ticket에 포함\
기본 판정 — SE 지원. 원본 연결 보존 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `proposal_id` | Text | 예 | 불가 | 변경 제안 ID | SE 지원. 원본 연결 보존 필요 |
| `context_id` | Text | 예 | 불가 | 코칭 문맥 ID | SE 지원. 원본 연결 보존 필요 |
| `tool_call_id` | Text | 예 | 불가 | 제안 도구 호출 ID | SE 지원. 원본 연결 보존 필요 |
| `operation` | Text | 예 | 불가 | 변경 작업 종류 | SE 지원. 원본 연결 보존 필요 |
| `arguments` | dict[str, Any] | 예 | 불가 | 변경 작업 인자 | SE 지원. 원본 연결 보존 필요 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | SE 지원. 원본 연결 보존 필요 |
| `lifecycle` | Literal['staged', 'selected', 'discarded'] | 아니오, 'staged' | 불가 | 해당 객체의 처리 단계 | SE 지원. 원본 연결 보존 필요 |
| `actual_setting_changed` | Literal[False] | 아니오, False | 불가 | 제안 단계 설정 변경 여부 | SE 지원. 원본 연결 보존 필요 |

## SE · ValidatedPlan

**B-04 S11·12→B-05 S13** · 제안 후 검증\
저장·조회 — 런타임 및 validated_plan.json, 선택 변경은 ticket에 포함\
기본 판정 — SE 지원. 원본 연결 보존 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `validation_id` | Text | 예 | 불가 | 계획 검증 ID | SE 지원. 원본 연결 보존 필요 |
| `plan_ref` | Text | 예 | 불가 | 원본 결정 ID | SE 지원. 원본 연결 보존 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | SE 지원. 원본 연결 보존 필요 |
| `attempt_ref` | Text | 예 | 불가 | 기준 연습 시도 참조 | SE 지원. 원본 연결 보존 필요 |
| `exercise_ref` | Text | 예 | 불가 | 곡과 연습 버전 참조 | SE 지원. 원본 연결 보존 필요 |
| `clock_id` | Text | 예 | 불가 | 관측 시계 식별자 | SE 지원. 원본 연결 보존 필요 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | SE 지원. 원본 연결 보존 필요 |
| `proposal_refs` | list[Text] | 예 | 불가 | 선택 제안 ID들 | SE 지원. 원본 연결 보존 필요 |
| `change_set` | list[ActionProposal] | 예 | 불가 | 원자 적용할 선택 제안 목록 | SE 지원. 원본 연결 보존 필요 |
| `expected_versions` | Versions | 예 | 불가 | 적용 전 버전 조건 | SE 지원. 원본 연결 보존 필요 |
| `expected_phase` | Text | 예 | 불가 | 적용 전 실행 단계 | SE 지원. 원본 연결 보존 필요 |
| `apply_at` | Literal['next_segment', 'paused'] | 예 | 불가 | 적용 경계 | SE 지원. 원본 연결 보존 필요 |
| `expires_at` | Number | 예 | 불가 | 코디네이터 만료 시각 | SE 지원. 원본 연결 보존 필요 |
| `validation_findings` | list[str] | 예 | 불가 | 검증 항목 목록 | SE 지원. 원본 연결 보존 필요 |

## SE · CommandTicket

**B-05 S13→S14·15 및 DH 연결부** · 발급 직전 저장\
저장·조회 — SQLite CommandJournal.get(command_id), find(session_id,decision_id)\
기본 판정 — SE 지원. DH 연결 시 티켓 조회

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `command_id` | Text | 예 | 불가 | 명령 멱등 키 | SE 지원. DH 연결 시 티켓 조회 |
| `decision_id` | Text | 예 | 불가 | 코칭 판단 ID | ValidatedPlan.plan_ref |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | SE 지원. DH 연결 시 티켓 조회 |
| `attempt_ref` | Text | 예 | 불가 | 기준 연습 시도 참조 | SE 지원. DH 연결 시 티켓 조회 |
| `exercise_ref` | Text | 예 | 불가 | 곡과 연습 버전 참조 | SE 지원. DH 연결 시 티켓 조회 |
| `clock_id` | Text | 예 | 불가 | 관측 시계 식별자 | SE 지원. DH 연결 시 티켓 조회 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | SE 지원. DH 연결 시 티켓 조회 |
| `proposal_refs` | list[Text] | 예 | 불가 | 선택 제안 ID들 | SE 지원. DH 연결 시 티켓 조회 |
| `change_set` | list[ActionProposal] | 예 | 불가 | 원자 적용할 선택 제안 목록 | SE 지원. DH 연결 시 티켓 조회 |
| `expected_versions` | Versions | 예 | 불가 | 적용 전 버전 조건 | SE 지원. DH 연결 시 티켓 조회 |
| `expected_phase` | Text | 예 | 불가 | 적용 전 실행 단계 | SE 지원. DH 연결 시 티켓 조회 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | SE 지원. DH 연결 시 티켓 조회 |
| `apply_at` | Literal['next_segment', 'paused'] | 예 | 불가 | 적용 경계 | SE 지원. DH 연결 시 티켓 조회 |
| `issued_at` | Number | 예 | 불가 | 코디네이터 발행 시각 | SE 지원. DH 연결 시 티켓 조회 |
| `expires_at` | Number | 예 | 불가 | 코디네이터 만료 시각 | SE 지원. DH 연결 시 티켓 조회 |
| `deadline` | Number | 예 | 불가 | ACK 확인 기한 | 코디네이터 기준. 만료와 구분 |
| `lifecycle` | Literal['queued'] | 아니오, 'queued' | 불가 | 해당 객체의 처리 단계 | 발행 시 queued 고정. 이후 상태는 Journal |

## SE · ApplicationAck

**클라이언트 S14→S15·향후 B-07** · 적용 결과 또는 상태 조회\
저장·조회 — JS entries[command_id], probe(command_id), 인계 JSON\
기본 판정 — 원본 ACK 보존·세션 한정 조회 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 원본 ACK 보존·세션 한정 조회 추가 |
| `command_id` | Text | 예 | 불가 | 명령 멱등 키 | 클라이언트 캐시 키 |
| `result` | Literal['applied', 'rejected', 'application_unknown'] | 예 | 불가 | 클라이언트 적용 결과 | 원본 ACK 보존·세션 한정 조회 추가 |
| `applied_values` | dict[str, Any] ∣ None | 예 | 허용 | 적용 후 설정과 단계 | applied 시 필수. phase 포함 |
| `actual_versions` | Versions | 예 | 불가 | 실제 상태 버전 묶음 | 원본 ACK 보존·세션 한정 조회 추가 |
| `applied_at_ms` | Number ∣ None | 예 | 허용 | 클라이언트 적용 시각 | applied 시 필수 |
| `reason_code` | Text | 예 | 불가 | 처리 사유 코드 | 원본 ACK 보존·세션 한정 조회 추가 |
| `client_clock_id` | Text | 예 | 불가 | 클라이언트 시계 ID | Ticket.clock_id 대조 |
| `effective_attempt_ref` | Text ∣ None | 예 | 허용 | 적용 대상 연습 시도 참조 | 설정 변경·재개 적용 시 필수 |

## SE · ClientStateProbe

**클라이언트 S14→S15·향후 B-07** · 적용 결과 또는 상태 조회\
저장·조회 — JS entries[command_id], probe(command_id), 인계 JSON\
기본 판정 — 원본 ACK 보존·세션 한정 조회 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 원본 ACK 보존·세션 한정 조회 추가 |
| `command_id` | Text | 예 | 불가 | 명령 멱등 키 | 원본 ACK 보존·세션 한정 조회 추가 |
| `client_clock_id` | Text | 예 | 불가 | 클라이언트 시계 ID | 원본 ACK 보존·세션 한정 조회 추가 |
| `command_ack` | ApplicationAck ∣ None | 예 | 허용 | 명령별 캐시 ACK | 원본 ACK 보존·세션 한정 조회 추가 |

## SE · InterventionRecord

**B-05 S15→B-06·07** · ACK 또는 probe 대조\
저장·조회 — CommandJournal.record(command_id), SQLite 현재값\
기본 판정 — DH 변환 및 개입 ID 역조회 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `intervention_id` | Text | 예 | 불가 | 개입 ID | S15 최초 생성. 재조정 시 재사용 |
| `command_ref` | Text | 예 | 불가 | 원명령 ID | DH 변환 및 개입 ID 역조회 필요 |
| `requested_values` | list[dict[str, Any]] | 예 | 불가 | 요청 작업·인자 | 요청 근거로 별도 보관 |
| `actual_values` | dict[str, Any] ∣ None | 예 | 허용 | 클라이언트 응답 실제값 | phase 분리. 값 존재만으로 적용 확정 금지 |
| `lifecycle` | Literal['confirmed_applied', 'confirmed_not_applied', 'reconciliation_required'] | 예 | 불가 | 해당 객체의 처리 단계 | DH 변환 및 개입 ID 역조회 필요 |
| `effective_attempt_ref` | Text ∣ None | 예 | 허용 | 적용 대상 연습 시도 참조 | DH 변환 및 개입 ID 역조회 필요 |
| `reconciliation_reason` | Text | 예 | 불가 | 대조 결과 사유 | DH 변환 및 개입 ID 역조회 필요 |
| `actual_versions` | Versions ∣ None | 예 | 허용 | 실제 상태 버전 묶음 | ACK 및 후속 기록과 별도 대조 |
| `applied_at_ms` | Number ∣ None | 예 | 허용 | 클라이언트 적용 시각 | DH 변환 및 개입 ID 역조회 필요 |

## DH intervention.py · InterventionEvidence

**신뢰된 연결부→B-06 S17** · 실행 전 원본 결합\
저장·조회 — B06Request 내부 입력, 독립 저장소 없음\
기본 판정 — SE S15 단독 입력 불가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `intervention_id` | Text | 예 | 불가 | 개입 ID | S15 원본 |
| `command_ref` | Text | 예 | 불가 | 원명령 ID | S15 원본 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | Ticket에서 결합 |
| `baseline_snapshot_ref` | Text | 예 | 불가 | 개입 전 결과 참조 | Ticket.snapshot_ref 사용 |
| `lifecycle` | InterventionLifecycle | 예 | 불가 | 해당 객체의 처리 단계 | 세 가지 SE 값 허용 |
| `effective_attempt_ref` | Text ∣ None | 예 | 허용 | 적용 대상 연습 시도 참조 | 적용 시 필수. 실재 시도 확인 |
| `actual_config` | FrozenPracticeConfig ∣ None | 예 | 허용 | 확정된 실제 설정 | 적용 시 필수. phase 분리 |
| `actual_config_ref` | Text ∣ None | 예 | 허용 | 실제 설정 원본 참조 | 적용 시 필수. 신규 저장 필요 |
| `applied_at_ms` | Milliseconds ∣ None | 예 | 허용 | 클라이언트 적용 시각 | 적용 시 필수. S15와 ACK 대조 |
| `applied_clock_id` | Text ∣ None | 예 | 허용 | 적용 시각의 시계 | 적용 시 필수. ACK에서 결합 |
| `review_declaration_ref` | Text ∣ None | 예 | 허용 | 실행 전 기준 원본 참조 | 기준 판정 시 필요. 신규 저장 |
| `reconciliation_reason` | Text ∣ None | 예 | 허용 | 대조 결과 사유 | S15 원본 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 검증된 출처에서 조립 |

## DH intervention.py · PredeclaredReview

**B-04 사전 원본→DH 연결부→S17** · 발행 전 확정 후 S15 연결\
저장·조회 — B06Request.review, 불변 선언 저장소 미연결\
기본 판정 — 신규 원본·연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `review_id` | Text | 예 | 불가 | 재평가 선언 ID | 신규 원본·연결 필요 |
| `intervention_id` | Text | 예 | 불가 | 개입 ID | S15 이후 연결. 선언 원본 소급 변경 금지 |
| `baseline_snapshot_ref` | Text | 예 | 불가 | 개입 전 결과 참조 | 신규 원본·연결 필요 |
| `declared_state_version` | Counter | 예 | 불가 | 선언 시 기준 상태 순번 | 기준 상태 버전 이하여야 함 |
| `declaration_ref` | Text | 예 | 불가 | 불변 선언 원본 참조 | InterventionEvidence와 일치 |
| `criteria` | tuple[ReviewCriterion, ...] | 예 | 불가 | 정규화한 기준 목록 | 신규 원본·연결 필요 |

## DH intervention.py · ReviewCriterion

**B-04 사전 원본→DH 연결부→S17** · 발행 전 확정 후 S15 연결\
저장·조회 — B06Request.review, 불변 선언 저장소 미연결\
기본 판정 — 신규 원본·연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `criterion_id` | Text | 예 | 불가 | 평가 항목 ID | 신규 원본·연결 필요 |
| `metric_name` | SupportedMetric | 예 | 불가 | 지표명 | 일치율·타이밍 MAE만 허용 |
| `operator` | CriterionOperator | 예 | 불가 | 임계값 비교 연산자 | after_at_least 등 4종 |
| `threshold` | FiniteFloat | 예 | 불가 | 성공·제한 임계값 | 0 이상, 일치율 1 이하 |
| `required` | bool | 예 | 불가 | 필수 기준 여부 | 신규 원본·연결 필요 |

## DH comparison.py · ComparisonPolicy

**DH 하네스→S16** · 비교 요청 시\
저장·조회 — 요청 및 비교 보고서 내부\
기본 판정 — 호출부 제공. SE 인계 대상 아님

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `policy_version` | Text | 예 | 불가 | 정책 버전 | 호출부 제공. SE 인계 대상 아님 |
| `min_evaluable_notes` | PositiveCount | 예 | 불가 | 최소 공통 평가 음표 수 | 호출부 제공. SE 인계 대상 아님 |
| `min_timing_samples` | PositiveCount | 예 | 불가 | 최소 공통 타이밍 표본 수 | 호출부 제공. SE 인계 대상 아님 |
| `max_excluded_note_ratio` | Ratio | 예 | 불가 | 최대 음표 제외율 | 호출부 제공. SE 인계 대상 아님 |
| `max_timing_excluded_ratio` | Ratio | 예 | 불가 | 최대 타이밍 제외율 | 호출부 제공. SE 인계 대상 아님 |

## DH b06.py · B06Context

**DH 하네스→B-06** · 후속 기록 확정 뒤\
저장·조회 — run_b06 인수. 요청 자체의 전용 저장소 없음\
기본 판정 — 호출부 조립

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 호출부 조립 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 호출부 조립 |

## DH b06.py · B06Request

**DH 하네스→B-06** · 후속 기록 확정 뒤\
저장·조회 — run_b06 인수. 요청 자체의 전용 저장소 없음\
기본 판정 — 호출부 조립

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `comparison_id` | Text | 예 | 불가 | 비교 실행 ID | 호출부 조립 |
| `review_event_id` | Text | 예 | 불가 | 재평가 사건 ID | 호출부 조립 |
| `before_snapshot_ref` | Text | 예 | 불가 | 개입 전 스냅샷 | 호출부 조립 |
| `after_snapshot_ref` | Text | 예 | 불가 | 후속 시도 스냅샷 | 시험용 시도 ID 대체 금지 |
| `intervention` | InterventionEvidence | 예 | 불가 | 개입 적용 근거 | S15 직접 전달 불가 |
| `review` | PredeclaredReview ∣ None | 예 | 허용 | 사전 재평가 선언 | 선언 없으면 명시적 null |
| `policy` | ComparisonPolicy | 예 | 불가 | 실행 정책 | 실행 주체가 비교 정책 제공 |

## DH b06.py · B06Result

**B-06→B-04·07** · S16 후 S17 조건부\
저장·조회 — 선택적 ComparisonStore.get_result(comparison_id,session_id)\
기본 판정 — 기존 API 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `comparison_id` | Text | 예 | 불가 | 비교 실행 ID | 기존 API 유지 |
| `comparability_report` | ComparabilityReport | 예 | 불가 | S16 비교 가능성 보고서 | 기존 API 유지 |
| `intervention_comparison` | InterventionComparison ∣ None | 예 | 허용 | S17 개입 비교 결과 | S16 비교 불가 시 null |
| `reassessment_event` | ReassessmentEvent | 예 | 불가 | B04 재평가 요청 사건 | 기존 API 유지 |

## DH b06.py · ReassessmentEvent

**B-06→SE B-04** · B-06 결과 조립\
저장·조회 — ComparisonStore.get_reassessment_event(event_id,session_id) 및 SE ReviewInbox\
기본 판정 — JSON 필드 호환. 발행 경로 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['reassessment-event.v1'] | 예 | 불가 | 직렬화 계약 버전 | JSON 필드 호환. 발행 경로 필요 |
| `event_id` | Text | 예 | 불가 | 사건 ID | JSON 필드 호환. 발행 경로 필요 |
| `event_type` | ReviewEventType | 예 | 불가 | 준비 또는 보류 사건 유형 | JSON 필드 호환. 발행 경로 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | JSON 필드 호환. 발행 경로 필요 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | JSON 필드 호환. 발행 경로 필요 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | JSON 필드 호환. 발행 경로 필요 |
| `baseline_snapshot_ref` | Text | 예 | 불가 | 개입 전 결과 참조 | JSON 필드 호환. 발행 경로 필요 |
| `state_version` | Counter | 예 | 불가 | 상태 순번 | JSON 필드 호환. 발행 경로 필요 |
| `intervention_ref` | Text | 예 | 불가 | 연결 개입 ID | JSON 필드 호환. 발행 경로 필요 |
| `comparison_ref` | Text | 예 | 불가 | 비교 실행 ID 참조 | JSON 필드 호환. 발행 경로 필요 |
| `source` | Literal['B-06'] | 예 | 불가 | 송신 모듈 | JSON 필드 호환. 발행 경로 필요 |
| `target` | Literal['B-04'] | 예 | 불가 | 수신 모듈 | JSON 필드 호환. 발행 경로 필요 |
| `reason_codes` | tuple[Text, ...] | 예 | 불가 | 판단 사유 목록 | DH tuple → JSON 배열 → SE list |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | DH tuple → JSON 배열 → SE list |
| `requires_agent_review` | Literal[True] | 예 | 불가 | 코칭 재검토 필수 | JSON 필드 호환. 발행 경로 필요 |
| `automatic_action_allowed` | Literal[False] | 예 | 불가 | 자동 조치 허용 여부 | JSON 필드 호환. 발행 경로 필요 |

## SE · ReassessmentEvent

**DH B-06→B-04** · 재평가 수신\
저장·조회 — receive_reassessment, SQLite ReviewInbox\
기본 판정 — DH JSON 호환. 직접 함수 호출 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['reassessment-event.v1'] | 예 | 불가 | 직렬화 계약 버전 | DH JSON 호환. 직접 함수 호출 필요 |
| `event_id` | Text | 예 | 불가 | 사건 ID | DH JSON 호환. 직접 함수 호출 필요 |
| `event_type` | Literal['intervention_review_ready', 'intervention_review_deferred'] | 예 | 불가 | 준비 또는 보류 사건 유형 | DH JSON 호환. 직접 함수 호출 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | DH JSON 호환. 직접 함수 호출 필요 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | DH JSON 호환. 직접 함수 호출 필요 |
| `snapshot_ref` | Text | 예 | 불가 | 판단 또는 재평가 대상 스냅샷 | DH JSON 호환. 직접 함수 호출 필요 |
| `baseline_snapshot_ref` | Text | 예 | 불가 | 개입 전 결과 참조 | DH JSON 호환. 직접 함수 호출 필요 |
| `state_version` | Counter | 예 | 불가 | 상태 순번 | DH JSON 호환. 직접 함수 호출 필요 |
| `intervention_ref` | Text | 예 | 불가 | 연결 개입 ID | DH JSON 호환. 직접 함수 호출 필요 |
| `comparison_ref` | Text | 예 | 불가 | 비교 실행 ID 참조 | DH JSON 호환. 직접 함수 호출 필요 |
| `source` | Literal['B-06'] | 예 | 불가 | 송신 모듈 | DH JSON 호환. 직접 함수 호출 필요 |
| `target` | Literal['B-04'] | 예 | 불가 | 수신 모듈 | DH JSON 호환. 직접 함수 호출 필요 |
| `reason_codes` | list[Text] | 예 | 불가 | 판단 사유 목록 | DH tuple → JSON 배열 → SE list |
| `evidence_refs` | list[Text] | 예 | 불가 | 관련 근거 ID 목록 | DH tuple → JSON 배열 → SE list |
| `requires_agent_review` | Literal[True] | 예 | 불가 | 코칭 재검토 필수 | DH JSON 호환. 직접 함수 호출 필요 |
| `automatic_action_allowed` | Literal[False] | 예 | 불가 | 자동 조치 허용 여부 | DH JSON 호환. 직접 함수 호출 필요 |

## DH b07.py · B07Context

**DH 하네스→B-07** · 보고서 요청\
저장·조회 — run_b07 인수\
기본 판정 — 호출부 조립

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 호출부 조립 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 호출부 조립 |
| `allowed_attempt_ids` | tuple[Text, ...] | 예 | 불가 | 허용 시도 범위 | 호출부 조립 |

## DH b07.py · B07Request

**DH 하네스→B-07** · 보고서 요청\
저장·조회 — run_b07 인수\
기본 판정 — 호출부 조립

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `composition` | ReportCompositionRequest | 예 | 불가 | 보고서 구성 요청 | 호출부 조립 |

## DH report_contracts.py · ReportCompositionRequest

**DH 하네스→S18·19** · 보고서 요청\
저장·조회 — 요청 객체, 참조는 assemble_report_evidence로 해석\
기본 판정 — 기존 DH 조회 지원. 외부 종류별 제한

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `report_request` | ReportRequest | 예 | 불가 | 보고서 대상과 목적 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `evidence_bundle` | EvidenceBundle | 예 | 불가 | 명시적 근거 범위 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `policy` | ReportPolicy | 예 | 불가 | 실행 정책 | 기존 DH 조회 지원. 외부 종류별 제한 |

## DH report_contracts.py · ReportRequest

**DH 하네스→S18·19** · 보고서 요청\
저장·조회 — 요청 객체, 참조는 assemble_report_evidence로 해석\
기본 판정 — 기존 DH 조회 지원. 외부 종류별 제한

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `report_id` | Text | 예 | 불가 | 보고서 ID | 기존 DH 조회 지원. 외부 종류별 제한 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `purpose` | Text | 예 | 불가 | 보고 목적 | 기존 DH 조회 지원. 외부 종류별 제한 |

## DH report_contracts.py · ReportPolicy

**DH 하네스→S18·19** · 보고서 요청\
저장·조회 — 요청 객체, 참조는 assemble_report_evidence로 해석\
기본 판정 — 기존 DH 조회 지원. 외부 종류별 제한

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `policy_version` | Text | 예 | 불가 | 정책 버전 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `included_sections` | tuple[ReportSectionName, ...] | 아니오, ('summary', 'observations', 'uncertainties', 'actual_actions', 'changes', 'next_practice') | 불가 | 허용 보고서 섹션 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `language` | Literal['ko'] | 아니오, 'ko' | 불가 | 출력 언어 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `generation_mode` | Literal['template'] | 아니오, 'template' | 불가 | 생성 방식 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `require_evidence_refs` | Literal[True] | 아니오, True | 불가 | 근거 필수 정책 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `allow_unverified_contact_claims` | Literal[False] | 아니오, False | 불가 | 미검증 접촉 주장 허용 여부 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `allow_unverified_ability_claims` | Literal[False] | 아니오, False | 불가 | 미검증 능력 주장 허용 여부 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `allow_unverified_causal_claims` | Literal[False] | 아니오, False | 불가 | 미검증 인과 주장 허용 여부 | 기존 DH 조회 지원. 외부 종류별 제한 |

## DH report_contracts.py · EvidenceBundle

**DH 하네스→S18·19** · 보고서 요청\
저장·조회 — 요청 객체, 참조는 assemble_report_evidence로 해석\
기본 판정 — 기존 DH 조회 지원. 외부 종류별 제한

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['report-evidence-bundle.v1'] | 아니오, 'report-evidence-bundle.v1' | 불가 | 직렬화 계약 버전 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `references` | tuple[ReportEvidenceReference, ...] | 예 | 불가 | 조회 요청 근거 목록 | 기존 DH 조회 지원. 외부 종류별 제한 |

## DH report_contracts.py · ReportEvidenceReference

**DH 하네스→S18·19** · 보고서 요청\
저장·조회 — 요청 객체, 참조는 assemble_report_evidence로 해석\
기본 판정 — 기존 DH 조회 지원. 외부 종류별 제한

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `evidence_ref` | Text | 예 | 불가 | 근거 조회 키 | 세션·종류와 함께 조회 |
| `evidence_kind` | EvidenceKind | 예 | 불가 | 허용 근거 종류 | coach_plan 미지원. ACK·개입은 열거만 지원 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 기존 DH 조회 지원. 외부 종류별 제한 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 기존 DH 조회 지원. 외부 종류별 제한 |

## DH report_evidence.py · AssembledReportEvidence

**DH 근거 조회→S18·19** · 조회 및 재검증\
저장·조회 — 실행 중 조립, 원본은 각 저장소\
기본 판정 — 외부 SE 조회기 미연결

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 외부 SE 조회기 미연결 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 외부 SE 조회기 미연결 |
| `snapshots` | tuple[PracticeSnapshot, ...] | 예 | 불가 | 조회된 연습 결과 | 외부 SE 조회기 미연결 |
| `alignments` | tuple[AlignmentResult, ...] | 예 | 불가 | 조회된 정렬 | 외부 SE 조회기 미연결 |
| `quality_assessments` | tuple[QualityAssessment, ...] | 예 | 불가 | 조회된 품질 | 외부 SE 조회기 미연결 |
| `comparisons` | tuple[B06Result, ...] | 예 | 불가 | 조회된 비교 | 외부 SE 조회기 미연결 |
| `resolved_references` | tuple[ReportEvidenceReference, ...] | 예 | 불가 | 확인된 참조 | 외부 SE 조회기 미연결 |
| `unavailable_evidence` | tuple[UnavailableReportEvidence, ...] | 예 | 불가 | 미확보 근거 | 외부 SE 조회기 미연결 |
| `caveats` | tuple[Text, ...] | 예 | 불가 | 해석 제한 | 외부 SE 조회기 미연결 |

## DH report_evidence.py · UnavailableReportEvidence

**DH 근거 조회→S18·19** · 조회 및 재검증\
저장·조회 — 실행 중 조립, 원본은 각 저장소\
기본 판정 — 외부 SE 조회기 미연결

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `evidence_ref` | Text | 예 | 불가 | 근거 조회 키 | 외부 SE 조회기 미연결 |
| `evidence_kind` | EvidenceKind | 예 | 불가 | 허용 근거 종류 | 외부 SE 조회기 미연결 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 외부 SE 조회기 미연결 |
| `reason_code` | Text | 예 | 불가 | 처리 사유 코드 | 외부 SE 조회기 미연결 |

## DH report_contracts.py · ReportClaim

**S18·19→B-07·하네스** · 주장 생성·검증\
저장·조회 — ReportStore.get_report(report_id,session_id)에서 검증 결과 조회\
기본 판정 — SE 조치 원본 연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `claim_id` | Text | 예 | 불가 | 주장 식별자 | SE 조치 원본 연결 필요 |
| `claim_type` | ClaimType | 예 | 불가 | 주장 종류 | SE 조치 원본 연결 필요 |
| `section` | ReportSectionName | 예 | 불가 | 보고서 구획 | SE 조치 원본 연결 필요 |
| `statement` | Text | 예 | 불가 | 검증할 문장 | SE 조치 원본 연결 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | SE 조치 원본 연결 필요 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | SE 조치 원본 연결 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | SE 조치 원본 연결 필요 |
| `metric_name` | Text ∣ None | 아니오, None | 허용 | 지표명 | SE 조치 원본 연결 필요 |
| `value` | FiniteNumber ∣ None | 아니오, None | 허용 | 주장·측정값 | SE 조치 원본 연결 필요 |
| `unit` | ClaimUnit ∣ None | 아니오, None | 허용 | 측정 단위 | SE 조치 원본 연결 필요 |
| `denominator` | Counter ∣ None | 아니오, None | 허용 | 지표 분모 | SE 조치 원본 연결 필요 |
| `excluded_count` | Counter ∣ None | 아니오, None | 허용 | 제외 수 | SE 조치 원본 연결 필요 |
| `unavailable_reason` | Text ∣ None | 아니오, None | 허용 | 미측정 사유 | SE 조치 원본 연결 필요 |

## DH report_contracts.py · VerifiedReport

**S18·19→B-07·하네스** · 주장 생성·검증\
저장·조회 — ReportStore.get_report(report_id,session_id)에서 검증 결과 조회\
기본 판정 — SE 조치 원본 연결 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['verified-report.v1'] | 아니오, 'verified-report.v1' | 불가 | 직렬화 계약 버전 | SE 조치 원본 연결 필요 |
| `report_id` | Text | 예 | 불가 | 보고서 ID | SE 조치 원본 연결 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | SE 조치 원본 연결 필요 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | SE 조치 원본 연결 필요 |
| `policy_version` | Text | 예 | 불가 | 정책 버전 | SE 조치 원본 연결 필요 |
| `verified_claims` | tuple[ReportClaim, ...] | 예 | 불가 | 검증 통과 주장 | SE 조치 원본 연결 필요 |
| `omitted_claims` | tuple[OmittedClaim, ...] | 예 | 불가 | 제외된 주장 | SE 조치 원본 연결 필요 |
| `verification_findings` | tuple[VerificationFinding, ...] | 예 | 불가 | 검증 상세 결과 | SE 조치 원본 연결 필요 |
| `rendered_sections` | tuple[RenderedSection, ...] | 예 | 불가 | 공개 가능한 구획 | SE 조치 원본 연결 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | SE 조치 원본 연결 필요 |
| `delivery_state` | DeliveryState | 예 | 불가 | 전달 여부 | SE 조치 원본 연결 필요 |

## DH b07.py · B07Result

**B-07→하네스** · 검증·저장 후\
저장·조회 — 반환 봉투. 보고서만 ReportStore 조회\
기본 판정 — 기존 API 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `report` | VerifiedReport | 예 | 불가 | 검증 보고서 | 기존 API 유지 |
| `composition_outcome` | Literal['draft_ready', 'limited_report'] | 예 | 불가 | 초안 생성 결과 | 기존 API 유지 |
| `verification_outcome` | ReportOutcome | 예 | 불가 | 최종 검증 결과 | 기존 API 유지 |
| `newly_stored` | bool | 예 | 불가 | 신규 저장 여부 | 기존 API 유지 |

## DH execution.py · ExecutionState

**하네스→B-06·07** · 각 실행 경계\
저장·조회 — read_execution_state 콜백\
기본 판정 — 실행 시 실시간 확인

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 실행 시 실시간 확인 |
| `command_epoch` | Counter | 예 | 불가 | 명령 유효 세대 | 실행 시 실시간 확인 |
| `cancelled` | bool | 예 | 불가 | 취소 여부 | 실행 시 실시간 확인 |
| `session_ended` | bool | 예 | 불가 | 세션 종료 여부 | 실행 시 실시간 확인 |

## DH contracts.py · NodeResult

**DH 각 노드→호출부** · 실행 종료\
저장·조회 — 반환 봉투, 내부 데이터별 저장소 별도\
기본 판정 — 인계 JSON은 data만 추출. 재래핑 주의

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `status` | NodeStatus | 예 | 불가 | 실행·검증·기준 판정 상태 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `data` | T ∣ None | 예 | 허용 | 성공 또는 부분 결과 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `diagnostics` | dict[str, Diagnostic] | 예 | 불가 | 단계별 진단 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `outcome` | Text ∣ None | 예 | 허용 | 도메인 처리 결과 | 인계 JSON은 data만 추출. 재래핑 주의 |

## DH contracts.py · Diagnostic

**DH 각 노드→호출부** · 실행 종료\
저장·조회 — 반환 봉투, 내부 데이터별 저장소 별도\
기본 판정 — 인계 JSON은 data만 추출. 재래핑 주의

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `status` | DiagnosticStatus | 예 | 불가 | 실행·검증·기준 판정 상태 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `error_code` | Text ∣ None | 아니오, None | 허용 | 오류 분류 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `reason` | str ∣ None | 아니오, None | 허용 | 진단 사유 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `retryable` | bool | 아니오, False | 불가 | 재시도 가능 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `duration_ms` | Milliseconds ∣ None | 아니오, None | 허용 | 처리 소요 시간 | 인계 JSON은 data만 추출. 재래핑 주의 |
| `count` | Counter ∣ None | 아니오, None | 허용 | 처리 건수 | 인계 JSON은 data만 추출. 재래핑 주의 |

## DH comparison.py · ComparabilityReport

**S16→S17·B-07** · 두 연습의 조건 및 공통 표본 평가 후\
저장·조회 — ComparisonStore.get_comparability_report\
기본 판정 — 기존 DH 조회 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['comparability-report.v1'] | 예 | 불가 | 직렬화 계약 버전 | 기존 DH 조회 유지 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 기존 DH 조회 유지 |
| `exercise_ref` | Text ∣ None | 예 | 허용 | 곡과 연습 버전 참조 | 기존 DH 조회 유지 |
| `before_snapshot_ref` | Text | 예 | 불가 | 개입 전 스냅샷 | 기존 DH 조회 유지 |
| `after_snapshot_ref` | Text | 예 | 불가 | 후속 시도 스냅샷 | 기존 DH 조회 유지 |
| `before_attempt_id` | Text | 예 | 불가 | 기준 시도 ID | 기존 DH 조회 유지 |
| `after_attempt_id` | Text | 예 | 불가 | 후속 시도 ID | 기존 DH 조회 유지 |
| `comparison_scope` | ComparisonScope | 예 | 불가 | 비교 범위·조건 | 기존 DH 조회 유지 |
| `comparable_axes` | tuple[MetricAxis, ...] | 예 | 불가 | 비교 가능 지표 | 기존 DH 조회 유지 |
| `excluded_axes` | tuple[MetricAxis, ...] | 예 | 불가 | 제외한 지표 | 기존 DH 조회 유지 |
| `condition_differences` | tuple[ConditionDifference, ...] | 예 | 불가 | 조건별 차이 | 기존 DH 조회 유지 |
| `caveats` | tuple[Text, ...] | 예 | 불가 | 해석 제한 | 기존 DH 조회 유지 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 기존 DH 조회 유지 |
| `exercise_scope` | ExerciseScopeMatch | 예 | 불가 | 곡·음표 범위 비교 | 기존 DH 조회 유지 |
| `condition_comparison` | ActualConditionComparison | 예 | 불가 | 설정 조건 대조 | 기존 DH 조회 유지 |
| `common_metrics` | CommonMetricComparison ∣ None | 예 | 허용 | 공통 범위 재계산 지표 | 기존 DH 조회 유지 |
| `metric_support` | MetricSupportReport | 예 | 불가 | 지표별 지원 판정 | 기존 DH 조회 유지 |
| `policy` | ComparisonPolicy | 예 | 불가 | 실행 정책 | 기존 DH 조회 유지 |

## DH comparison.py · CommonNoteRange

**S16→S17·B-07** · 두 연습의 조건 및 공통 표본 평가 후\
저장·조회 — ComparisonStore.get_comparability_report\
기본 판정 — 기존 DH 조회 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `start_index` | Counter | 예 | 불가 | 범위 시작 인덱스 포함 | 기존 DH 조회 유지 |
| `end_index` | Counter | 예 | 불가 | 범위 종료 인덱스 포함 | 기존 DH 조회 유지 |

## DH comparison.py · ConditionDifference

**S16→S17·B-07** · 두 연습의 조건 및 공통 표본 평가 후\
저장·조회 — ComparisonStore.get_comparability_report\
기본 판정 — 기존 DH 조회 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `field_name` | Text | 예 | 불가 | 비교 설정 필드 | 기존 DH 조회 유지 |
| `before_value` | ConditionValue | 예 | 불가 | 기준값 | 기존 DH 조회 유지 |
| `after_value` | ConditionValue | 예 | 불가 | 후속값 | 기존 DH 조회 유지 |
| `impact` | Literal['changed_condition', 'comparison_blocker', 'metadata_only'] | 예 | 불가 | 영향 유형 | 기존 DH 조회 유지 |
| `reason_code` | Text | 예 | 불가 | 처리 사유 코드 | 기존 DH 조회 유지 |

## DH comparison.py · MetricAxisSupport

**S16→S17·B-07** · 두 연습의 조건 및 공통 표본 평가 후\
저장·조회 — ComparisonStore.get_comparability_report\
기본 판정 — 기존 DH 조회 유지

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `metric_name` | MetricAxis | 예 | 불가 | 지표명 | 기존 DH 조회 유지 |
| `comparable` | bool | 예 | 불가 | 비교 가능 | 기존 DH 조회 유지 |
| `before_value` | FiniteFloat ∣ None | 예 | 허용 | 기준값 | 기존 DH 조회 유지 |
| `after_value` | FiniteFloat ∣ None | 예 | 허용 | 후속값 | 기존 DH 조회 유지 |
| `before_sample_count` | Counter | 예 | 불가 | 기준 표본 수 | 기존 DH 조회 유지 |
| `after_sample_count` | Counter | 예 | 불가 | 후속 표본 수 | 기존 DH 조회 유지 |
| `excluded_count` | Counter ∣ None | 예 | 허용 | 제외 수 | 기존 DH 조회 유지 |
| `reason_codes` | tuple[Text, ...] | 예 | 불가 | 판단 사유 목록 | 기존 DH 조회 유지 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 기존 DH 조회 유지 |

## DH intervention.py · InterventionComparison

**S17→B-06·07** · 비교 가능 시\
저장·조회 — ComparisonStore.get_intervention_comparison\
기본 판정 — 미지원 축은 별도 설계 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['intervention-comparison.v1'] | 예 | 불가 | 직렬화 계약 버전 | 미지원 축은 별도 설계 필요 |
| `comparison_id` | Text | 예 | 불가 | 비교 실행 ID | 미지원 축은 별도 설계 필요 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 미지원 축은 별도 설계 필요 |
| `intervention_ref` | Text | 예 | 불가 | 연결 개입 ID | 미지원 축은 별도 설계 필요 |
| `before_snapshot_ref` | Text | 예 | 불가 | 개입 전 스냅샷 | 미지원 축은 별도 설계 필요 |
| `after_snapshot_ref` | Text | 예 | 불가 | 후속 시도 스냅샷 | 미지원 축은 별도 설계 필요 |
| `comparison_scope` | ComparisonScope | 예 | 불가 | 비교 범위·조건 | 미지원 축은 별도 설계 필요 |
| `summary_code` | SummaryCode | 예 | 불가 | 개입 평가 요약 | 미지원 축은 별도 설계 필요 |
| `observed_trend` | ObservedTrend | 예 | 불가 | 관측 변화 추세 | 미지원 축은 별도 설계 필요 |
| `metric_deltas` | tuple[MetricDelta, ...] | 예 | 불가 | 지표 변화량 | 미지원 축은 별도 설계 필요 |
| `criterion_results` | tuple[CriterionResult, ...] | 예 | 불가 | 기준별 판정 | 미지원 축은 별도 설계 필요 |
| `criterion_evaluation` | CriterionEvaluation | 예 | 불가 | 기준 종합 판정 | 미지원 축은 별도 설계 필요 |
| `application_confirmed` | bool | 예 | 불가 | 적용 확인 여부 | 미지원 축은 별도 설계 필요 |
| `interpretation` | ConditionInterpretation | 예 | 불가 | 조건 해석 | 미지원 축은 별도 설계 필요 |
| `limitations` | tuple[Text, ...] | 예 | 불가 | 해석 제약 | 미지원 축은 별도 설계 필요 |
| `next_review_signal` | ReviewSignal | 예 | 불가 | 재검토 신호 | 미지원 축은 별도 설계 필요 |
| `excluded_axes` | tuple[Text, ...] | 예 | 불가 | 제외한 지표 | 미지원 축은 별도 설계 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 미지원 축은 별도 설계 필요 |

## DH intervention.py · MetricDelta

**S17→B-06·07** · 비교 가능 시\
저장·조회 — ComparisonStore.get_intervention_comparison\
기본 판정 — 미지원 축은 별도 설계 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `metric_name` | SupportedMetric | 예 | 불가 | 지표명 | 미지원 축은 별도 설계 필요 |
| `unit` | Literal['ratio', 'ms'] | 예 | 불가 | 측정 단위 | 미지원 축은 별도 설계 필요 |
| `before_value` | FiniteFloat | 예 | 불가 | 기준값 | 미지원 축은 별도 설계 필요 |
| `after_value` | FiniteFloat | 예 | 불가 | 후속값 | 미지원 축은 별도 설계 필요 |
| `delta` | FiniteFloat | 예 | 불가 | 후속값과 기준값의 차 | 미지원 축은 별도 설계 필요 |
| `improvement` | FiniteFloat | 예 | 불가 | 개선 방향 보정 변화량 | 미지원 축은 별도 설계 필요 |
| `direction` | MetricDirection | 예 | 불가 | 원값 변화 방향 | 미지원 축은 별도 설계 필요 |
| `improvement_direction` | ImprovementDirection | 예 | 불가 | 개선 방향 | 미지원 축은 별도 설계 필요 |
| `before_sample_count` | Counter | 예 | 불가 | 기준 표본 수 | 미지원 축은 별도 설계 필요 |
| `after_sample_count` | Counter | 예 | 불가 | 후속 표본 수 | 미지원 축은 별도 설계 필요 |
| `excluded_count` | Counter ∣ None | 예 | 허용 | 제외 수 | 미지원 축은 별도 설계 필요 |
| `input_source` | Text | 예 | 불가 | 입력 출처 | 미지원 축은 별도 설계 필요 |
| `formula_version` | Text | 예 | 불가 | 계산식 버전 | 미지원 축은 별도 설계 필요 |
| `before_snapshot_ref` | Text | 예 | 불가 | 개입 전 스냅샷 | 미지원 축은 별도 설계 필요 |
| `after_snapshot_ref` | Text | 예 | 불가 | 후속 시도 스냅샷 | 미지원 축은 별도 설계 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 미지원 축은 별도 설계 필요 |

## DH intervention.py · CriterionEvaluation

**S17→B-06·07** · 비교 가능 시\
저장·조회 — ComparisonStore.get_intervention_comparison\
기본 판정 — 미지원 축은 별도 설계 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `intervention_ref` | Text | 예 | 불가 | 연결 개입 ID | 미지원 축은 별도 설계 필요 |
| `review_ref` | Text ∣ None | 예 | 허용 | 사전 선언 ID | 미지원 축은 별도 설계 필요 |
| `criterion_results` | tuple[CriterionResult, ...] | 예 | 불가 | 기준별 판정 | 미지원 축은 별도 설계 필요 |
| `evaluation_status` | Literal['met', 'not_met', 'unavailable'] | 예 | 불가 | 기준 평가 상태 | 미지원 축은 별도 설계 필요 |
| `application_confirmed` | bool | 예 | 불가 | 적용 확인 여부 | 미지원 축은 별도 설계 필요 |
| `reason_codes` | tuple[Text, ...] | 예 | 불가 | 판단 사유 목록 | 미지원 축은 별도 설계 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 미지원 축은 별도 설계 필요 |

## DH intervention.py · CriterionResult

**S17→B-06·07** · 비교 가능 시\
저장·조회 — ComparisonStore.get_intervention_comparison\
기본 판정 — 미지원 축은 별도 설계 필요

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `criterion_id` | Text | 예 | 불가 | 평가 항목 ID | 미지원 축은 별도 설계 필요 |
| `metric_name` | SupportedMetric | 예 | 불가 | 지표명 | 미지원 축은 별도 설계 필요 |
| `operator` | CriterionOperator | 예 | 불가 | 임계값 비교 연산자 | 미지원 축은 별도 설계 필요 |
| `threshold` | FiniteFloat | 예 | 불가 | 성공·제한 임계값 | 미지원 축은 별도 설계 필요 |
| `observed_value` | FiniteFloat ∣ None | 예 | 허용 | 관측 근거 값 | 미지원 축은 별도 설계 필요 |
| `required` | bool | 예 | 불가 | 필수 기준 여부 | 미지원 축은 별도 설계 필요 |
| `status` | CriterionStatus | 예 | 불가 | 실행·검증·기준 판정 상태 | 미지원 축은 별도 설계 필요 |
| `reason_codes` | tuple[Text, ...] | 예 | 불가 | 판단 사유 목록 | 미지원 축은 별도 설계 필요 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 미지원 축은 별도 설계 필요 |

## DH report_contracts.py · ReportDraft

**S18→S19→하네스** · 초안·검증·렌더링\
저장·조회 — 초안은 실행 중, 검증·렌더링 결과는 VerifiedReport\
기본 판정 — 외부 조치 주장과 검증을 함께 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `schema_version` | Literal['report-draft.v1'] | 아니오, 'report-draft.v1' | 불가 | 직렬화 계약 버전 | 외부 조치 주장과 검증을 함께 추가 |
| `report_id` | Text | 예 | 불가 | 보고서 ID | 외부 조치 주장과 검증을 함께 추가 |
| `session_id` | Text | 예 | 불가 | 세션 격리 키 | 외부 조치 주장과 검증을 함께 추가 |
| `attempt_ids` | tuple[Text, ...] | 예 | 불가 | 근거·보고서 대상 시도들 | 외부 조치 주장과 검증을 함께 추가 |
| `policy_version` | Text | 예 | 불가 | 정책 버전 | 외부 조치 주장과 검증을 함께 추가 |
| `summary` | Text | 예 | 불가 | 요약문 | 외부 조치 주장과 검증을 함께 추가 |
| `observations` | tuple[Text, ...] | 예 | 불가 | 관측 설명 | 외부 조치 주장과 검증을 함께 추가 |
| `uncertainties` | tuple[Text, ...] | 예 | 불가 | 불확실성 설명 | 외부 조치 주장과 검증을 함께 추가 |
| `actual_actions` | tuple[Text, ...] | 예 | 불가 | 적용 사실 설명 | 외부 조치 주장과 검증을 함께 추가 |
| `changes` | tuple[Text, ...] | 예 | 불가 | 비교 결과 설명 | 외부 조치 주장과 검증을 함께 추가 |
| `next_practice` | tuple[Text, ...] | 예 | 불가 | 다음 연습 제안 | 외부 조치 주장과 검증을 함께 추가 |
| `claims` | tuple[ReportClaim, ...] | 예 | 불가 | 근거 검증 대상 주장 | 외부 조치 주장과 검증을 함께 추가 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 외부 조치 주장과 검증을 함께 추가 |

## DH report_contracts.py · VerificationFinding

**S18→S19→하네스** · 초안·검증·렌더링\
저장·조회 — 초안은 실행 중, 검증·렌더링 결과는 VerifiedReport\
기본 판정 — 외부 조치 주장과 검증을 함께 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `claim_id` | Text | 예 | 불가 | 주장 식별자 | 외부 조치 주장과 검증을 함께 추가 |
| `status` | VerificationStatus | 예 | 불가 | 실행·검증·기준 판정 상태 | 외부 조치 주장과 검증을 함께 추가 |
| `reason_codes` | tuple[Text, ...] | 예 | 불가 | 판단 사유 목록 | 외부 조치 주장과 검증을 함께 추가 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 외부 조치 주장과 검증을 함께 추가 |

## DH report_contracts.py · RenderedSection

**S18→S19→하네스** · 초안·검증·렌더링\
저장·조회 — 초안은 실행 중, 검증·렌더링 결과는 VerifiedReport\
기본 판정 — 외부 조치 주장과 검증을 함께 추가

| 필드 | Python 타입 | 필수 키 | null | 의미 | 호환·처리 |
|---|---|---|---|---|---|
| `section` | ReportSectionName | 예 | 불가 | 보고서 구획 | 외부 조치 주장과 검증을 함께 추가 |
| `title` | Text | 예 | 불가 | 구획 제목 | 외부 조치 주장과 검증을 함께 추가 |
| `lines` | tuple[Text, ...] | 예 | 불가 | 렌더링 문장 | 외부 조치 주장과 검증을 함께 추가 |
| `claim_ids` | tuple[Text, ...] | 예 | 불가 | 근거 주장 ID들 | 외부 조치 주장과 검증을 함께 추가 |
| `evidence_refs` | tuple[Text, ...] | 예 | 불가 | 관련 근거 ID 목록 | 외부 조치 주장과 검증을 함께 추가 |
