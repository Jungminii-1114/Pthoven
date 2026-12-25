# Mixed 실행 결과 — B4/B5 → B6/B7 인계용

2026-12-24 실행한 Mixed 세션에서 결과를 그대로 추출한 자료다. 재실행해서 새로운 ID를 만들거나 결과를 수정하지 않았다.

| 파일 | 내용 |
| --- | --- |
| `coach_plan.json` | S11 CoachPlan. 원래 판단 근거·주장·재평가 기준 포함 |
| `validated_plan.json` | S12 ValidatedPlan |
| `command_ticket.json` | S13 CommandTicket |
| `application_ack.json` | S14 ApplicationAck |
| `intervention_record.json` | S15 InterventionRecord |
| `baseline_snapshot.json` | 실제 입력한 B3 Mixed 원본 스냅샷 |
| `evidence_index.json` | CoachPlan의 evidence_refs 및 claims를 해석할 수 있는 실제 조회 근거 |
| `execution_context.json` | 세션·기준 시도·시계·원본 실행 정보와 인계 시 주의할 누락 정보 |
| `application_results.json` | 적용 경계 대기·적용·중복 ACK·상태 복원 결과 |
| `next_attempt_config.json` | 적용 확인 후 다음 시험용 시도 ID에 연결된 설정 |
| `mixed_execution.json` | 위 내용을 한 번에 읽을 수 있는 통합 JSON |
| `manifest.json` | 파일 해시 및 계약·참조·주장 검증 결과 |

각 도메인 파일은 NodeResult 봉투를 제거한 원본 `data` 객체다. 자체 임의 필드를 추가하지 않아
Vision의 CoachPlan / CommandTicket / ApplicationAck / InterventionRecord 모델로 바로 검증할 수 있다.

```python
import json
from pathlib import Path

folder = Path('vision/examples/outputs/b04_b05_mixed')
packet = json.loads((folder / 'mixed_execution.json').read_text(encoding='utf-8'))
plan = packet['coach_plan']
ticket = packet['command_ticket']
ack = packet['application_ack']
record = packet['intervention_record']

assert plan['decision_id'] == ticket['decision_id']
assert ticket['command_id'] == ack['command_id'] == record['command_ref']
assert ack['effective_attempt_ref'] == record['effective_attempt_ref']
assert ack['applied_values'] == record['actual_values']
```

## 실제 결과

- 60BPM·힌트 1 유지, 연습 범위 인덱스 `0~9` → `4~5`(사용자 기준 5~6번째 음표).
- B4 `validated` → B5 `queued` → S14 `applied` → S15 `intervention_confirmed`.
- InterventionRecord.lifecycle = `confirmed_applied`, config_version = 2.
- 최초 적용 1회. 동일 명령 재전달·클라이언트 상태 복원 후 추가 적용 0회.

## B6/B7에서 사용할 때

이 자료는 현재 대화 모델이 근거를 읽고 생성한 응답을 JSON으로 전달하여 실제 Python B4/B5 및 실제 S14 JS 코드를
로컬 메모리 클라이언트에서 실행한 결과다. 운영 API·실제 카메라·앱 화면을 통한 검증은 포함하지 않는다.

`effective_attempt_ref`는 연결 시험용 ID다. 해당 시도의 연주 데이터나 변경 후 PracticeSnapshot은 없다.
Clean과 Mixed는 다른 세션이므로 둘을 개입 전후로 묶으면 안 된다.
계약 소비·연결 관계·적용 수명주기·정보 부족 처리 시험에 사용할 수 있고, 실제 개입 효과 계산은 후속 자료가 필요하다.

DH의 InterventionEvidence와 Vision의 InterventionRecord는 서로 다른 계약이다.
session_id·baseline_snapshot_ref·applied_clock_id는 ticket/context와 결합할 수 있다.
`actual_values`에는 phase가 포함돼 있으므로 actual_config를 만들 때 설정 필드만 분리해야 한다.
실제 적용 설정의 `actual_config_ref`와 별도 저장된 `review_declaration_ref`는 이번 실행에서 생성하지 않았다.
이를 원본 설정 참조로 대체하거나 임의의 참조 ID로 채우면 안 된다.
CoachPlan.review_criteria는 원래 값이며 DH의 지원 지표/선언 계약에 맞는 변환이 추가로 필요하다.

issued_at·expires_at·deadline은 코디네이터 단조 시계, applied_at_ms는 클라이언트 시계 기준이다.
서로 직접 빼서 지연 시간을 계산하지 않는다. 수동 모델 전달의 토큰 사용량도 측정하지 않았다.

## 원본 및 재추출

원본 실행: `vision/examples/outputs/assistant-coaching/mixed/session-result.json`.
B3 입력 출처: DH `e26d23f06323bd013f97289ca2be8e9ad6890dcf`.

```powershell
$env:PYTHONPATH = 'vision/src'
.venv/Scripts/python.exe vision/examples/export_mixed_handoff.py
```

이 명령은 저장된 실행을 추출·검증하며 모델 호출·명령 재적용·변경 후 연습 데이터 생성을 하지 않는다.
같은 폴더 옆에 `b04_b05_mixed.zip`도 생성한다.
