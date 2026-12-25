# 저장소 읽기 도구와 재평가 사건 수신

## T-01~T-04 연결

`src/pthoven_vision/tools.py`의 `SnapshotTools`가 런타임의 임의 응답 대신 실제 저장소 조회를 수행한다.
`snapshot_store.py`의 읽기 전용 `JsonlSnapshotStore`로 DH 예제 JSONL을 바로 사용할 수 있다.
DH 패키지가 설치된 환경에서는 같은 조회 인터페이스를 가진 `pthoven_analysis.storage.PracticeStore`로 교체할 수 있다.

```python
from pthoven_vision.snapshot_store import JsonlSnapshotStore
from pthoven_vision.tools import SnapshotTools
from pthoven_vision.coaching import ToolRegistry

store = JsonlSnapshotStore('analysis/examples/outputs/practice_records.jsonl')
readers = SnapshotTools(store, current_state=read_live_control_state).tools()
registry = ToolRegistry.with_stage_tools(readers)
# CoachRuntime.registry=registry
# ActionPolicy.allowed_tools에는 운영 정책에서 허용한 reader/stage 도구만 명시한다.
```

| 도구 | 구현한 조회·제약 |
| --- | --- |
| T-01 get_practice_state | 판단에 고정된 스냅샷, 현재 실제 설정·단계, latest 여부, freshness. 대기·제안 설정을 실제 설정으로 표시하지 않음 |
| T-02 get_segment_evidence | 같은 세션·곡·입력 출처의 시도, 음표 구간의 정렬 항목·오류·unknown·제외 수. 추가 입력은 선택된 목표 음표 시간 창 안의 사건 시각으로 배정하고 배정 기준도 반환 |
| T-03 get_tracking_summary | 동일 시도의 유효 시간 창, 창 경계로 자른 관측 불가·유효 구간, 사유와 정책. 전체 창에만 원본 분모 제공; 세부 창 프레임 수·현재 프레임 나이는 null과 사유 제공 |
| T-04 get_attempt_history | 현재 판단보다 이전 상태만 최신 순, 시도별 최신 스냅샷 하나, same_range/same_exercise/session 범위, 기본 5·최대 20개 |

구간 조회의 범위는 저장된 실제 연습 범위 안으로 제한한다. 이전 시도는 그 시도의 원본 버전과 스냅샷 ID를 반환한다.
코칭 하네스의 읽기 프로토콜에 맞춰 모든 결과를 `NodeResult[Evidence]`로 감싼다.
Evidence 봉투는 현재 판단 범위에 묶이고 `values`의 원본 식별자·설정·버전은 조회한 시도 기준이다.
이를 통해 이전 시도의 지표를 현재 시도의 측정값으로 바꾸지 않고 조회 근거로 사용할 수 있다.

도구 스키마와 범위를 reader 내부에서도 검증한다. 저장소 실패는 빈 이력이 아닌 오류이며,
부재한 정렬·품질은 별도 정보 부족 결과다. 근거 ID는 입력과 결과 내용의 해시로 만들어
동일 조회의 재시도는 동일 ID를 쓰고 freshness가 달라진 결과는 새 ID를 쓴다.

T4의 `intervention_refs`는 원본 그대로 보존한다. 실제 실행 저장소 조회가 필요하면
`SnapshotTools(..., intervention_reader=reader)`를 전달한다.
`reader(ref, session_id=...)`는 확인된 적용·미적용·재조정 필요 기록만 반환해야 한다.
조회기가 없거나 참조를 찾지 못하면 `availability=unavailable`, `record=null`로 표시한다.
staged·queued를 성공한 개입으로 바꾸지 않는다. 이 선택적 실행 저장소 연결은 B5 API 계약과 별개다.

## B-06 → B-04 재평가 수신

`coaching_contracts.ReassessmentEvent`는 DH `b06.py`의 `reassessment-event.v1` JSON 필드와 일치한다.
Python 모델 객체를 전달할 때는 `model_dump(mode='json')`으로 JSON 자료형으로 변환한다.
`reassessment.py`의 `receive_reassessment`는 내부 하네스용 함수이며 HTTP 엔드포인트는 추가하지 않았다.

```python
from pthoven_vision.reassessment import ReviewInbox, receive_reassessment

inbox = ReviewInbox('path/to/review-inbox.sqlite')  # 재시작 후 같은 파일 재사용
response = receive_reassessment(event_json, runtime, inbox, store)
# 적용 경계에서 inbox.pending(session_id)를 읽고 최신 runtime으로 명시적으로 재전달한다.
# 서버 종료 시 inbox.close()
```

세션, snapshot_ref, state_version, command_epoch, 기준 스냅샷의 선후 관계·곡 버전,
저장소 최신 스냅샷 및 실제 제어 상태를 검증한다. ready·deferred 사건 모두 원본 필드와
사유·근거 참조를 컨텍스트에 보존하며, 비교 참조만으로 수치 변화나 개입 적용을 만들어내지 않는다.

SQLite 수신 기록의 동작은 다음과 같다.

- 세션별 event_id 재사용에 다른 내용이 오면 거절한다.
- 같은 세션·스냅샷·상태 버전·epoch·비교·개입·사건 종류에 새 전송 ID를 붙여도 동일 재평가로 억제한다.
- 동일 의미 사건의 내용이 달라지면 payload 충돌로 거절한다.
- 한 세션에서 한 재평가만 processing 상태가 되도록 DB에서 제한한다.
- 명령/코칭 진행 중, 쿨다운, 예산 소진, 스냅샷 자료 미도착은 pending으로 남는다. 경계에서 재전달할 수 있다.
- 완료·모델 실패 결과는 저장하고 같은 사건의 자동 재실행을 억제한다. 새 근거의 별도 사건으로 재판단한다.
- 처리 중 프로세스가 중단되면 processing을 자동으로 pending으로 되돌리지 않는다.
  재전달은 `review_in_progress_or_uncertain`을 반환한다. 운영 하네스에서 실행 기록을 대조해 복구해야 한다.

같은 스냅샷의 서로 다른 비교 사건은 S-09의 `review_ref`로 구분한다.
수신기는 S-09~S-12까지 실행하고 B5 명령을 발행하지 않는다.
현재 구현은 코디네이터가 소유한 실제 runtime·저장소를 전달받는 내부 경계이며,
네트워크 인증·워커 스케줄러·처리 중 장애의 자동 복구 정책은 포함하지 않는다.

## 검증과 B-05 보류

```powershell
$env:PYTHONPATH = 'vision/src'
.venv/Scripts/python.exe -m unittest discover -s vision/tests -p 'test_coaching*.py' -v
.venv/Scripts/python.exe -m unittest discover -s vision/tests -p test_reassessment.py -v
.venv/Scripts/python.exe -m unittest discover -s vision/tests -p test_analysis_adapter.py -v
```

DH JSONL의 네 도구 호출이 실제 B4 dispatch와 근거 검증을 통과하는지,
구간·시계·세션 제한, null 보존, 저장소 실패, 중복·동시 수신, pending 재전달,
수신 기록 재연결과 모델 장애 시 재실행 억제를 검증한다.
재평가 테스트의 비교 사건과 기준 시도는 별도 합성 자료이며 Clean·Mixed를 개입 전후로 연결하지 않는다.

2026-12-10에 GitHub의 열린·닫힌 Issue 전체를 확인했다. 일반 Issue는 B-01·B-02 관련 #2뿐이며,
B-05 서버 위치·정민과의 API 연결 Issue는 없었다. 사용자 요청에 따라 해당 연결 작업은 보류한다.
기존 Vision 내부 `practice_commands.py`를 유지하며 서버 위치 확정이나 새 외부 API 계약은 추가하지 않았다.
