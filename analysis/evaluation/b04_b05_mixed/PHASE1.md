# B-05 → B-06 Phase 1 검증

[원본 결과](phase1_mixed.json) · [독립 합성 결과](phase1_synthetic.json) · [설계](IMPLEMENTATION_PLAN.md)

## 실행

저장소 루트에서 PowerShell로 실행한다. 예시 환경은 pthoven Conda 환경이다. 다른 환경에서는 Python 경로와 인계 디렉터리를 지정한다.

```powershell
Set-Location analysis
$python = "$HOME/anaconda3/envs/pthoven/python.exe"
$env:PYTHONPATH = "src"
$dir = (Resolve-Path "$HOME/Documents/*/b04_b05_mixed/b04_b05_mixed").Path
& $python evaluation/b04_b05_mixed/phase1.py $dir
$env:PHASE1_SYNTHETIC_OUTPUT = "evaluation/b04_b05_mixed/phase1_synthetic.json"
& $python -m pytest -q -p no:cacheprovider --basetemp=build/adapter-$PID tests/test_intervention_adapter.py
Remove-Item Env:PHASE1_SYNTHETIC_OUTPUT
& $python -m pytest -q -p no:cacheprovider --basetemp=build/regression-$PID
```

[phase1.py](phase1.py)는 로컬 원본 7개 JSON의 SHA-256과 읽기 결과를 기록한다. 기준 Snapshot은 examples/outputs/practice_records.jsonl에서 같은 세션으로 다시 조회한다. Clean은 비교 대상에서 제외했다. 원본 전용 검증은 pytest와 별개이며 입력을 수정하지 않는다. 합성 결과는 환경 변수를 지정한 테스트에서만 쓴다.

## 연결부

- [intervention_adapter.py](../../src/pthoven_analysis/intervention_adapter.py)의 read_handoff(Path)와 adapt_intervention(packet)은 원본 객체를 읽고 독립적인 부분 필드와 진단을 반환한다. fields 자체는 신뢰된 InterventionEvidence가 아니다. SE 전체 스키마 검증이 아닌 연결에 쓰는 필드의 검증이다. ValidatedPlan이 있으면 공통 명령 필드까지 대조한다.
- 적용 전 설정에 명령 인자를 반영한 예상값을 ACK, S-15, 제공된 final_live와 대조한다. 설정 버전은 1 증가하고 제어 명령이 있으면 epoch도 1 증가한다. phase는 별도로 보존한다. 거절 ACK가 현재 값을 반환해도 적용 시각과 대상 시도가 없으면 미적용일 수 있다. 발행·만료와 ACK 기한은 코디네이터 시계, 적용과 연습은 동일 클라이언트 시계에서만 비교한다. ACK 기한은 만료와 독립적이다.
- [reassessment_readiness.py](../../src/pthoven_analysis/reassessment_readiness.py)의 check_readiness(packet, store=..., review=..., after_snapshot_ref=..., inputs=...)가 호출 전 검사를 수행한다. ComparisonInputs는 하네스가 발급한 비교 ID, 사건 ID, 정책, B06Context를 묶는다. 사전 선언은 외부에서 받은 PredeclaredReview이며 원문 기준, 개입 ID, 선언 참조, 기준 Snapshot, 상태 순서를 검증한다. 명시한 후속 ID로만 저장 기록을 조회하고 S-16의 내부 _validate_alignment_evidence를 재사용한다.
- run_b06_if_ready에 같은 인자와 read_execution_state를 전달하면 (Readiness, 결과 또는 None)을 돌려준다. 실행 상태가 유효하고 차단 사유가 없을 때만 기존 run_b06을 호출한다. comparison_store는 선택 사항이다. 실제 비교 가능성 및 기준 충족은 기존 S-16과 S-17이 결정한다.

| 상태 | 의미 |
|---|---|
| no_command | 유지 또는 추가 관측. 변경 명령 없음 |
| awaiting_confirmation | ACK 또는 S-15 대기, application_unknown 포함 |
| unresolved | 하네스가 reconciliation_closed=True로 확인 절차 종료를 명시했으나 여전히 불명 |
| not_applied | 거절 ACK와 미적용 확정 일치 |
| action_only | 후속 연습을 요구하지 않는 제어 |
| evidence_conflict | 원본 불일치, 계약 오류 또는 실행 취소 등으로 차단 |
| applied_evidence_pending | 적용 확인 후 설정·선언·기준·실행 정보 등 미충족 |
| awaiting_followup | 적용 근거가 확보되고 후속 기록을 기다리는 상태 |
| ready_for_comparison | 요청 구성 완료. 실행 상태는 호출 시 재검사 |

구조 검증 실패 시 필드별 오류를 반환한다. 적용 확인 이전에는 후속 성과 조건을 요구하지 않는다. 적용 자료가 있으면 충돌, 근거 결손, 후속 대기 순으로 대표 상태를 정하고 blockers에 병행 사유를 보존한다. 실행 인자만 없는 경우도 요청을 만들지 않는다.

## 원본 Mixed

실제 전달 파일의 합성 기준 연주와 오프라인 클라이언트 실행 기록이다. 명령과 ACK, S-15가 일치한다. 설정 v1→v2, 범위 0~9→4~5, 60 BPM과 힌트 1 유지, phase running, 적용 22100 ms. confirmed_applied이며 준비 상태는 applied_evidence_pending이다. 요청과 결과는 null이다.

| 차단 코드 | 해소 조건 |
|---|---|
| ACTUAL_CONFIG_REF_MISSING | 적용된 v2의 저장 참조 제공. v1 재사용 불가 |
| REVIEW_DECLARATION_REF_MISSING | 명령 전 선언의 불변 참조 제공 |
| PREDECLARED_REVIEW_MISSING | 실제 선언 원본 조회 및 개입 연결 |
| TEST_ATTEMPT_ONLY | 실제 적용 대상 시도 연결 |
| AFTER_PRACTICE_UNAVAILABLE | 후속 연주 기록 확보 |
| FOLLOWUP_SNAPSHOT_REF_MISSING | 해당 기록의 Snapshot ID 지정 |
| COMPARISON_INPUTS_MISSING | 실행 하네스의 정책·ID·컨텍스트. 원본 인계 오류가 아님 |

초기 Phase 1에서 미지원이던 evaluable_note_count ≥ 2, unknown_note_count ≤ 0을 [후속 목표 평가](../b06_targets/README.md)에서 지원한다. 갱신한 원본 실행 결과는 세 조건 모두 변환 가능하며 위 7개 사유로 대기한다. 기준 변환으로 사전 선언이나 후속 기록을 생성하지 않는다.

## 합성 및 회귀

[독립 테스트](../../tests/test_intervention_adapter.py) 33개 통과, analysis 전체 844개 통과(신규 포함). 기존 DH 테스트 fixture에서 별도의 두 기록과 v1→v2 힌트 변경을 구성했다. 원본 Mixed의 ID나 설정을 보충하지 않았다. 초기 합성 이벤트의 v1 잔존을 S-16이 거부해 합성 생성기를 수정했고 같은 오류를 사전 차단하는 회귀 테스트를 추가했다.

실제 run_b06 결과는 success / comparison_ready, changed_conditions, criteria_met, intervention_review_ready였다. 일치율 3/4→4/4, 타이밍 MAE 80→30 ms는 합성 입력에 대한 관측 차이다. 인과 효과와 실제 사용자 성과를 검증하지 않았다.

## 다음 협의

- SE와 설정 담당은 실제 설정 참조 발급, 원본 ACK와 probe 이력, 세션별 조회 권한을 정한다. 지금은 외부 저장소의 진위와 영속성을 검증할 수 없다.
- B-04와 하네스는 명령 전 선언 저장 시각과 결정 ID, S-15 생성 후 개입 ID 연결, 확인 종료 권한을 정한다. 현재는 제공받은 참조와 선언 상태 버전을 대조한다.
- DH와 팀은 품질 조건과 목표 표본의 분모, 선택 조건 처리, 복수 개입·시계 재시작·중간 시도 정책을 합의한다. 현재는 미지원 조건을 모두 차단하고 단일 개입, 동일 시계에 한정한다. 내부 정렬 검증 함수 변경 시 연동 회귀가 필요하다.
- 공통 저장소, 사전 선언 조회 연동, 평가 산식과 B-07 보고서 변경은 이번 범위 밖이다.
