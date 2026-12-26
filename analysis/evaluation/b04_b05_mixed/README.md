# SE Mixed → DH B-06·B-07 1차 연동 검증

[검증 JSON](results.json) · [검증 스크립트](verify.py) · [별도 DH 상태 대조](test_controls.py)

DH 63d5c74271a5605b4037e20e9270b5b3ba00d343에서 실행했다. 조회 당시 [SE 최신 커밋](https://github.com/Jungminii-1114/Pthoven/tree/81ca8a9553843f2b67aa713ded73e640e67c71f3/vision/examples/outputs/b04_b05_mixed)은 81ca8a9553843f2b67aa713ded73e640e67c71f3였다. 별도 bare 저장소에서 읽었으며 DH의 체크아웃과 origin/SE 추적 참조를 바꾸지 않았다.

## 판정

| 항목 | 판정 | 확인 범위 |
|---|---|---|
| 인계본 무결성 | 통과 | 로컬과 원격 각각 manifest 11개 파일 크기·SHA-256, ZIP 13개 항목, 통합본과 개별 10개 JSON 일치 |
| S-11~15 | 통과 | 저장된 실행 결과와 참조, 제안, 근거, 명령, 적용, 중복 방지 기록 대조. Vision 실행을 재연하거나 명령을 재전송하지 않음 |
| B-06 인계본 | 계약 차단 및 자료 부족 | 잘못된 요청 거부 API 실측. 정상 요청 구성 불가. S-16, S-17 및 재평가 이벤트 미실행 |
| B-07 인계 자료 참조만, 빈 PracticeStore | 보고서 보류 | run_b07 성공 응답 안의 withheld_report. 독립 JSON은 저장 기록으로 자동 등록되지 않음 |
| B-07 기존 DH Mixed 기록 | 기준 보고서 성공 | verified, 기존 Mixed 예제 보고서와 동일 |
| B-07 DH 기록 및 개입·ACK 조회 시도 | 부분 성공 | partially_supported. 수치와 한계만 검증. B-04의 판단과 B-05의 실제 변경을 표시할 수 없음 |
| 개입 후 연주 및 효과 | 미측정 | 후속 연습 자료 없음. Clean 사용 안 함. 효과값 null |

## 출처 및 파일별 대조

로컬은 사용자 Documents의 카카오톡 받은 파일/b04_b05_mixed/b04_b05_mixed 폴더다. 로컬 추출은 2026-12-25 20:08:31, SE 추출은 20:18:34 한국 시간이다. README만 바이트가 같고 JSON 9개는 CRLF를 LF로 통일하면 동일하다. 나머지 3개는 아래 설명과 같이 내보내기 메타데이터가 다르다. SE의 원본 session-result.json을 LF로 해시하면 SE 값, CRLF로 환산하면 로컬 값과 일치한다. 파일은 변환해 저장하지 않았다.

| 파일 | 검증 내용 |
|---|---|
| README.md | 12월 24일 실행. 수동 모델 JSON 전달, Python B-04/B-05 및 S14 JS 메모리 클라이언트. 실제 카메라·운영 API·앱 실행 검증 제외 |
| manifest.json | b04-b05-handoff-manifest.v1. 각 내보내기의 바이트 수와 해시 차이. SE 검증 플래그에서 DH 실행 여부는 false |
| mixed_execution.json | b04-b05-mixed-execution.v1. execution_context의 두 메타데이터 외 동일 |
| execution_context.json | b04-b05-handoff-context.v1. exported_at, source_execution_sha256만 다름. 토큰 0은 미측정 표시 |
| baseline_snapshot.json | practice-snapshot.v1. DH 저장 레코드와 전체 모델 일치. 적용 전 config:1만 존재 |
| coach_plan.json | intervene. 4개 근거 참조, 11개 주장 값·단위, 재평가 기준 3개 |
| evidence_index.json | 7개 근거의 세션·시도·곡·버전 및 조회 Snapshot 확인. 원본 Snapshot 내장 |
| validated_plan.json | plan_ref, proposal_refs, change_set, 적용 조건과 버전 검증 |
| command_ticket.json | next_segment, queued. 발행 ≤ deadline ≤ 만료. coordinator 단조 시계 |
| application_ack.json | applied, APPLIED, client_clock_id 기준 22100ms |
| intervention_record.json | confirmed_applied. 명령, 적용 시도, 값, 시각, 버전 일치 |
| application_results.json | wait_for_boundary → applied → duplicate_ack → 복원 후 duplicate_ack. commits=1, restored_commits=0 |
| next_attempt_config.json | 인덱스 4~5, BPM 60, 힌트 1, 설정 버전 2, phase running |

원본 S-11 결정 coach-mixed-observable-error-pair-20261224, 명령 command-341331c60e2f4bb5977af8ea38c2a5f9, 개입 intervention-eb011c47f4864f2cb8d15b1041602436. 전체 ID와 버전은 results.json의 links에 보존했다. S-12 validated → S-13 queued → S-14 applied → S-15 intervention_confirmed다. 제안 시점 actual_setting_changed=false와 이후의 적용 ACK는 서로 다른 단계다.

기준 세션 s-b03-synth-mixed와 시도 a-b03-synth-mixed, 기준 시계 browser-b03-synth-mixed가 연결된다. application_results.state는 기준 시도 ID에서 설정 v2를 보유한다. final_live는 동일 설정으로 시험용 a-b03-synth-mixed:session-test-next를 가리킨다. 두 상태의 유일한 차이는 attempt_id다. 해당 시험 ID로 후속 Snapshot을 추정할 수 없다. 클라이언트 시각 내에서만 기준 종료 22000ms 이후 적용 22100ms임을 확인했다. 발행~적용 지연은 계산하지 않았다.

## B-06 계약과 실행

[실행 경계](../../src/pthoven_analysis/b06.py) · [개입 확인 및 사전 선언](../../src/pthoven_analysis/intervention.py) · [공통 범위 비교](../../src/pthoven_analysis/comparison.py)

| SE 제공 | DH 요구 | 결과와 담당 |
|---|---|---|
| S-15 원본 데이터 객체 | InterventionEvidence의 엄격한 필드 집합 | 직접 검증에서 필수 7개 누락, 추가 3개 거부. 원본을 수정하지 않고 통합 경계에서 분리 |
| ticket/context/ACK | session_id, baseline_snapshot_ref, applied_clock_id | 실제 참조로 결합 가능. DH 어댑터 담당 |
| requested_values, actual_versions, actual_values | actual_config는 FrozenPracticeConfig | 세 필드 직접 주입 불가. phase 분리 후 bpm, start_index, end_index, hint_level, config_version 검증 통과. 상태와 버전은 별도 보존 |
| applied_actual_config_ref=null | 적용 상태에서 actual_config_ref 필수 | INCOMPLETE_APPLIED_EVIDENCE. B-05/저장 담당이 실제 적용 시 설정을 저장하고 그 참조를 전달. 기준 설정 ID 대체 금지 |
| review_declaration_ref=null | nullable 필수 키. review=None 허용 | 단독으로 적용 증거 오류를 일으키지 않음. 사전 선언 없이는 기준 판정 불가. B-04가 사전에 review_id, declaration_ref, 기준 상태 버전, 개입 연결과 기준을 저장해야 함 |
| S-15 evidence_refs 없음 | tuple 형태의 근거 참조 | 명령과 기준 Snapshot을 기존 키로 사용한 진단용 결합만 시도. 실제 원본 ACK·개입 조회 규약과 근거 묶음은 미확정 |
| review_criteria는 JSON 배열 | PredeclaredReview.criteria는 ReviewCriterion 튜플 | 구조 정규화만으로 해결되지 않음. evaluable_note_count ≥ 2 및 unknown_note_count ≤ 0은 지원되지 않음. matched_note_ratio ≥ 1만 단독 검증 통과. 지원 축은 일치율과 timing_mae_ms |
| 시험용 effective_attempt_ref | 실제 after_snapshot_ref와 등록된 후속 PracticeRecord | B-03/세션 담당이 실제 연주 후 Snapshot, Alignment, Quality와 intervention_refs, 실제 설정 참조, 시계, 개시 시각을 연결해야 함 |
| B-06 요청 봉투 없음 | comparison_id, review_event_id, policy | DH 호출부가 관리할 실행 정보. 이번 검증에서는 신규 ID나 정책을 채우지 않음 |

원본을 model_validate로 검사하고 실제 필드로 결합한 후에도 적용 설정 참조가 없어 유효 요청을 만들 수 없었다. 별도 거부 테스트는 model_construct로 누락 필드를 그대로 둔 불완전한 객체를 전달해 run_b06 자체의 재검증을 실행했다. 결과는 status=error, validate_request=B06_VALIDATION_FAILED, data=null이다. 저장소 조회 전 차단되었으므로 이 결과를 비교 불가나 재평가 대기 이벤트로 해석할 수 없다.

기존 DH 독립 Fixture에서 run_b06을 별도 실행한 대조 결과는 다음과 같다. 인계본의 후속 자료로 사용하지 않았다.

| 독립 조건 | API 관측 결과 |
|---|---|
| confirmed_applied | comparison_ready, application_confirmed=true, intervention_review_ready |
| confirmed_not_applied | criterion_unavailable, application_unconfirmed, intervention_review_deferred |
| reconciliation_required | 위 미적용 확정과 동일한 요약. 확인 대기와 확정 미적용을 구분하려면 원본 lifecycle 보존 필요 |
| 유효 요청의 후속 참조가 저장소에 없음 | 기존 test_missing_followup_snapshot에서 FOLLOWUP_SNAPSHOT_NOT_FOUND 오류 |
| 두 기록은 있지만 공통 평가 근거 부족 | 기존 test_not_comparable_skips_s17에서 insufficient_comparison, intervention_review_deferred, S-17 생략 |

## B-07 보고서 검증

[실행 경계](../../src/pthoven_analysis/b07.py) · [근거 조회](../../src/pthoven_analysis/report_evidence.py) · [조치 검증](../../src/pthoven_analysis/report_verification.py)

인계본에는 B07Request 또는 보고서 실행 상태가 없다. DH 기존 Mixed 예제의 report_id, 정책, 합성 예제 목적과 오프라인 실행 가드 조건을 사용했다. 실제 운영 상태를 확인했다는 의미는 없다. 각 실행은 격리된 임시 ReportStore에 저장 후 재조회했다. 원본 ACK 자체에 별도 ack_id가 없어 기존 command_id를 외부 조회 시험 키로만 사용했다. 새 ACK ID를 발급하거나 검증된 참조로 등록하지 않았다. 보고서 범위는 기준 시도 하나이며 후속 시험 ID를 연습 기록에 넣지 않았다.

| results.json 키 | S-18 | S-19 | 검증된 주장 |
|---|---|---|---:|
| without_dh_record | limited_report | withheld_report | 13개, 근거 부족 관련. 기준 수치 확인 불가 |
| dh_baseline | draft_ready | verified | 22개 |
| dh_with_external_refs | limited_report | partially_supported | 25개 |

세 실행 모두 API status=success, delivery_state=not_attempted다. 보고서 보류와 실행 오류를 구별해야 한다. 빈 저장소에서는 PRACTICE_SNAPSHOT_NOT_FOUND가 발생한다. DH의 기존 practice_records.jsonl에서 원본과 일치하는 Mixed만 조회한 경우 원본 스냅샷의 수치와 보고서 numeric_fact를 대조했다. 기준 단독 결과는 기존 mixed_report.json과 동일하다.

- B-04 판단 근거는 n005 E4→G4 오음 및 n006 유효 입력 없음이다. 조회 구간은 4~5이고 평가 가능 2, 오음 1, 누락 1, 관측 불가 0이다. n008 추적 공백은 연습 오류로 세지 않는다. 이 검증은 인계본 evidence_index 대조이며 B-07의 코칭 검증이 아니다.
- B-07 보고서에는 7/9=77.78%, 타이밍 MAE 345/7=49.29ms, 관측 불가 1개와 누락 1개가 구분되어 표시된다. 지속 시간은 산출 불가로 유지된다. 개선·인과관계·실제 접촉을 확정하지 않는다.
- coach_plan은 EvidenceKind에 없어 참조 모델 단계에서 거부된다. intervention_record와 application_ack는 참조 형식은 허용하지만 EXTERNAL_EVIDENCE_RESOLVER_NOT_CONNECTED다. S-19 조치 검증도 ORIGINAL_ACTION_EVIDENCE_NOT_RESOLVED로 유보하도록 되어 있다. 적용 범위 4~5와 유지 설정은 인계본에서만 확인되며 보고서에는 실제 조치나 비교 변화 주장이 없다.

## 후속 개발 순서

1. SE와 DH가 기준 Snapshot·시도·시계·버전, ACK 키, 실제 설정 저장 참조, S-15 불변 근거 조회 규약을 합의한다. B-04는 두 관측 조건을 필수 품질 조건으로 보존할 방식을 DH와 결정한다. 기존 실행에 사전 선언을 소급하지 않는다.
2. DH 호출부에서 후속 기록 미도착을 실행 전 대기로 분리한다. B-06은 미적용 확정과 조정 대기 표시를 구분할지 결정한다. 동일 세션의 실제 후속 기록을 받은 뒤 공통 인덱스 4~5에서 다시 계산한다. 전체 기준 7/9와 두 음표 결과를 직접 비교하지 않는다.
3. B-07은 CoachPlan·원본 ACK·개입 조회기, 적용 범위 및 설정의 주장 생성과 S-19 근거 검증을 함께 연결한다. 후속 연주가 없어도 적용 사실과 효과 미측정을 분리해 표시하는 테스트를 추가한다.

## 재현

저장소 루트에서 프로젝트 개발 환경을 활성화한다. 첫 두 Git 명령은 로컬 DH 작업 트리를 건드리지 않는 별도 bare 사본용이다. 이미 build에 해당 사본과 archive가 있으면 다운로드 단계를 생략할 수 있다. 향후 SE가 이동하면 아래 커밋을 포함하는 사본을 사용한다. 스크립트가 archive 커밋을 확인한다.

```powershell
git ls-remote origin refs/heads/SE
git clone --bare --single-branch --branch SE --filter=blob:none https://github.com/Jungminii-1114/Pthoven.git analysis/build/se-handoff-81ca8a9
git --git-dir=analysis/build/se-handoff-81ca8a9 -c core.autocrlf=false archive --format=zip --output=analysis/build/se-handoff-readonly.zip 81ca8a9553843f2b67aa713ded73e640e67c71f3 vision/examples/outputs/assistant-coaching/mixed/session-result.json vision/examples/outputs/b04_b05_mixed vision/examples/outputs/b04_b05_mixed.zip
Set-Location analysis
$env:PYTHONPATH = "src"
python evaluation/b04_b05_mixed/verify.py "$HOME/Documents/카카오톡 받은 파일/b04_b05_mixed/b04_b05_mixed"
python -m pytest -q tests/test_b06.py tests/test_b06_storage_integration.py tests/test_b07.py tests/test_report_evidence.py tests/test_report_action_verification.py tests/test_report_numeric_verification.py tests/test_intervention.py tests/test_s16.py tests/test_s17.py tests/test_s18.py tests/test_s19.py
$env:PYTHONPATH = "src;tests"
python -m pytest -q -s evaluation/b04_b05_mixed/test_controls.py
```

관련 기존 테스트 293개와 독립 상태 대조 3개 통과. results.json은 인계본에서 실행한 진단과 세 보고서 원문을 포함한다. 대조용 합성 테스트의 결과를 원본 효과에 합치지 않는다.
