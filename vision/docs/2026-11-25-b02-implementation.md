# 2026-11-25 B-02 구현 기록 · 실시간 관측과 가상 연주 입력

기준 문서: [B-02 설계](../../docs/plan/02-big-nodes/B-02.md) · [PRD](../../docs/prd/B-01-B-02/PRD.md) · [계약](../../docs/prd/B-01-B-02/CONTRACTS_AND_API.md) · [기술 상세](../../docs/prd/B-01-B-02/TECHNICAL_SPEC.md)

## 1. 요약

- B-01이 `ready`(입력 준비 확인 통과)가 된 뒤 **입력 점검**을 시작하면 다음 순서로 처리한다.
  1. 새 프레임마다 S-02(손 관측)와 S-04(품질)를 B-01과 같은 코드로 수행한다.
  2. S-05: 손가락별 들림→복귀 주기를 판정한다.
  3. S-06: 복귀 후보 프레임의 손끝 좌표를 가상 흰 건반 C4~C5에 매핑한다.
  4. 결과를 `input.proposals`로 브라우저에 돌려준다.
- 브라우저는 제안 하나에 대해 건반 표시와 음을 **한 번만** 실행한다. 그 시각을 `emitted_ms`로 붙여 `/events/ack`로 보내면 서버가 최종 `virtual-input.v1` 사건을 만든다.
- S-05의 판정은 `demo_test/python_tap`의 `PoseTapDetector`(상대 기준 모드, `engine_revision=2026-11-25-landing-hold-v6`)를 그대로 쓴다. PRD 8.1의 "판정 수학을 두 곳에 구현하지 않는다"는 원칙 때문이다. 이 판정기는 같은 날 실기록으로 검증했다. 검지 30/30, 중지 12/20, 정지·공중 탭 오검출 0이었다.
- 모든 사건은 `kind=pose_tap_candidate`, `contact_verified=false`다. 실제 책상 접촉을 확인한 것이 아니다.

## 2. 변경 파일

| 파일 | 변경 |
|---|---|
| `src/pthoven_vision/b02.py` (신규) | `CoordinateBuffer`(최근 5초·600관측), `map_virtual_note`(S-06), `InputRun`(S-05 실행·후보 ID·중복 억제·decision_ref·ACK 결합·요약·기록) |
| `src/pthoven_vision/session.py` | 세션에 `run`·`run_history` 추가. `start_input`/`stop_input`/`acknowledge` 추가. 프레임 처리 중 `running`이면 S-05·S-06을 실행하고 응답에 `input`을 넣는다. `invalidate()`(epoch 변경)는 진행 중 실행을 종료·보관한다. `running` 중에는 수집 시작을 거부한다(`INPUT_RUNNING`). `ready()`는 실행 중 상태를 건드리지 않는다. 기록에 `input_runs`를 포함한다. |
| `src/pthoven_vision/contracts.py` | `AckEvent`, `AckRequest`(음번호·좌표·접촉 여부는 받지 않고 `event_id`·`emitted_ms`만 받음) |
| `src/pthoven_vision/api.py` | `POST /sessions/{id}/start`, `/pause`, `/events/ack`. health `scope="B-01+B-02"` |
| `src/pthoven_vision/replay.py` | `replay_input_run()`: 기록된 관절로 같은 판정을 다시 실행(landmark replay). CLI가 `input_runs`를 자동 재생 |
| `web/index.html`, `web/app.js`, `web/style.css` | 7번 카드 **입력 점검**. 시작·종료 버튼과 후보·건반 입력·보류·게시 대기 수, 최근 입력, 손가락 상태를 표시한다. 건반 하이라이트, WebAudio 음, ACK 게시(유한 재전송), 이미 처리한 사건과 오래된 epoch 사건 무시 |
| `tests/test_b02.py` (신규, 16개) | 아래 4장 |
| `tests/test_web.mjs` | B-02 브라우저 시나리오 1개 추가 |
| `tests/test_api.py` | health scope 기대값 갱신 |

## 3. 설계 결정과 이유

| 결정 | 이유 | 버린 대안 |
|---|---|---|
| S-05에 `pthoven_tap.PoseTapDetector(mode="local_baseline")` 재사용 | 실기록으로 검증된 판정기다. B-01 템플릿이 같은 특징 형식(`python_tip_angles_v1`)이라 변환 없이 사용할 수 있다. | B-02 전용 상태 머신 신규 작성: 판정 수학이 중복되고 검증 이력이 없다. |
| 후보 좌표는 **복귀 시작 프레임과 같은 t_ms·frame_id**의 손끝만 사용 | TECHNICAL_SPEC 4.3·10.2. 출력 시점 좌표로 과거 후보의 음을 바꾸지 않는다(B02-06). | 최근 좌표·보간: 금지(P0). |
| 경계 완충 = 키 폭 5%, 건반 위·아래 가장자리에도 적용 | 경계점의 임의 좌·우 선택 금지. 가장자리 근처도 위치 오차가 크면 오음이 되기 때문에 보수적으로 보류한다. | 가장자리 무시: 건반 밖 손끝을 끝 키로 판정할 위험이 있다. |
| 손 추적 ID가 바뀌면 판정기를 새로 만든다 | INV-08. 공백(>200ms)이나 손 연결이 끊긴 뒤 두 반쪽 동작을 한 타건으로 합치지 않는다. | 기존 기준 유지: 다른 손이나 재진입 손에 이전 주기가 이어질 수 있다. |
| 실행 중 손가락 품질 실패는 판정기가 주기 단위로 처리하고, epoch는 바꾸지 않는다 | B-01의 `ready` 단계는 한 프레임만 무효여도 hold와 epoch 증가를 한다. 연주 중 착지 순간의 튐마다 이렇게 하면 입력이 계속 끊긴다. 영상 정지(watchdog)·장치·기하 변경·재보정·종료는 여전히 epoch를 올리고 실행을 끝낸다. | 연주 중에도 B-01 규칙 적용: 실기록 기준 탭마다 끊긴다. |
| `/pause` 뒤 재시작은 `ready` 확인부터 | PRD 표의 resume 의미("resume만으로 준비 완료 선언 금지")를 지킨다. | 바로 재시작: 기준 자세 확인 없이 오래된 기준으로 판정한다. |
| proposal에는 `emitted_ms=null`, ACK에서만 결합 | CONTRACTS 6.2. 서버 시계를 브라우저 시계로 섞지 않는다. 재전송은 최초 `emitted_ms`를 유지하고, `emitted_ms<t_ms`는 거부한다. | 서버 시각 주입: 계약 위반이다. |
| 전송은 기존 REST 유지 | B-01 웹·API·테스트를 그대로 재사용한다. 의미 계약은 같다. | WebSocket: 후속 범위로 남긴다. |

## 4. 요구사항별 검증(합성·계약 테스트)

`tests/test_b02.py`는 수학적으로 만든 손을 쓴다. 사람·카메라 정확도의 근거가 아니다.

| ID | 내용 | 테스트 |
|---|---|---|
| B01-10 | ready 통과 전 입력 시작 금지 | `test_start_requires_ready_and_calibration`, `test_pause_discards_run_and_restart_needs_ready` |
| B02-01 | 중복·역순 프레임 거부 | 기존 B-01 프레임 검사 경로 공유(`test_session`·`test_api`) |
| B02-05 | 기준→들림→복귀만 후보, 정지·흔들림은 후보 아님 | `test_tap_cycles_emit_one_provisional_note_each_with_candidate_frame_coordinates`(5주기→5후보), `test_static_and_jittered_rest_never_emits`(300프레임 0) |
| B02-06 | 후보 frame 좌표 정확 일치 | 위 테스트의 `candidate_frame_id` 대조, `test_map_requires_exact_candidate_frame` |
| B02-07 | 영역 밖·경계·좌표 없음은 `midi_note=null` | `test_outside_keyboard_is_withheld_without_note`, `test_key_boundary_is_withheld`, `test_map_requires_exact_candidate_frame`(`COORDINATE_UNAVAILABLE`·`STALE_GEOMETRY`) |
| INV-07 | 반전도 같은 기하 계약 | `test_flip_x_maps_through_same_geometry` |
| B02-08 | 한 번만 게시, 재전송은 최초 값 | `test_ack_finalizes_once_and_keeps_first_emitted_ms`, 웹 시나리오(같은 제안 2회 수신 → ACK 1회, 오래된 epoch 무시) |
| B02-09 | watchdog 정지 → 실행 종료·epoch 증가·오래된 프레임 거부 | `test_frame_stall_ends_run_and_blocks_old_epoch` |
| B02-02·INV-03·INV-08 | 손 없음·공백 사이의 반쪽 동작 미결합 | `test_hand_loss_mid_lift_discards_cycle`, `test_tracking_gap_does_not_join_two_half_cycles` |
| B02-11 | 동시 후보 독립 | `test_two_active_fingers_keep_independent_candidates` |
| B02-12·INV-05 | 기록·재생 재현성, 누락 프레임 보존 | `test_export_and_landmark_replay_reproduce_candidates` |
| B01-12 | 재보정 요청 시 입력 중지 | `test_recalibration_request_stops_input` |

실행 결과(2026-11-25):
- `vision`: Python 102개 통과(기존 86 + B-02 16), 웹 22개 시나리오 통과
- `demo_test/python_tap`: 78개 통과
- 로컬 서버(8770)에서 페이지 로드, 신규 경로 3개의 OpenAPI 노출, 콘솔 오류 없음을 확인했다.

## 5. 검증하지 않은 것(사람 확인 필요)

- **실제 카메라에서의 B-02 입력:** 이번 작업에서는 카메라와 손으로 실행하지 않았다. 실제 동작은 사용자가 8770 화면에서 확인해야 한다. B-01 보정은 `pose.py`의 별도 수학으로 만든다. 그래서 Tap Lab 보정(v5 품질 필터)과 결과가 다를 수 있다. 예를 들어 약지 보정 통과 여부가 달라질 수 있다.
- **NFR-01~05(처리 FPS, `emitted_ms - t_ms` p95, 영상 정지 안내 시간, 보정 시간, 10분 안정성):** 측정하지 않았다. 응답의 `t_ms`와 ACK의 `emitted_ms`가 기록되므로 실제 실행 기록에서 계산할 수 있다.
- **B-03 소비자 연결:** 최종 사건은 세션 기록 `input_runs[].virtual_inputs`에 보존만 한다. B-03 게시 경로와 `publication_pending/failed` 상태 화면은 아직 없다. 브라우저는 ACK 실패를 내부 카운터에만 남긴다.
- **unknown 구간의 손가락 단위 범위:** B-01의 `QualityTimeline`(세션 단위)을 그대로 쓴다. 손가락별 unknown 구간 분리는 후속이다.
- **좌우 손 교차, 두 손 동시:** P0 범위(한 손) 밖이다. 같은 handedness 손이 둘 이상이면 기존처럼 `HAND_IDENTITY_AMBIGUOUS`로 보류한다.

## 6. 실행 방법

```bash
cd vision
.venv/bin/python -m pthoven_vision.api --port 8770
```

http://127.0.0.1:8770/ 에서 진행한다. 순서는 카메라 연결 → 모델 준비 → 기준 자세 → 손가락 들림 → **입력 준비 확인** → **입력 점검 시작**이다. 손가락을 들었다 내리면 손끝 아래 가상 건반이 반응한다. 종료 후 **보정 기록 JSON 저장**을 누르면 `input_runs`(관절·후보·제안·최종 사건)가 포함된다. 같은 파일을 `python -m pthoven_vision.replay <파일>`로 재생하면 후보 재현성이 나온다.

## 7. 실사용 중 수정

- **B-01 웹 동기화 재시도(2026-11-25):** 손가락 선택을 바꿔 새 세션이 생긴 직후, 장치·기하 동기화가 바쁜 상태에서 한 번 건너뛰는 경우가 있었다. 그러면 재시도가 없어 새 세션에 `/device`·`/geometry`가 전송되지 않았다(서버 로그상 세션 생성 뒤 프레임 0건). 그 결과 `기준 자세 수집` 버튼이 잠겼다. `app.js`의 200ms 렌더 주기에서 아래 조건을 모두 만족하면 동기화를 다시 예약하도록 했다.
  - 세션과 스트림이 있다.
  - 영상을 수신 중이다.
  - 수집 중이 아니고, 연결·제어 작업이 진행 중이 아니다.
  - 기하 적용이 대기 중이거나 장치 서명이 바뀌었다.

  `syncBlocked`(서버가 거절한 기하)는 기존처럼 사용자가 다시 적용해야 한다.

## 8. 규칙 엔진 P0 수정 (2026-12-18)

| 문제 | 변경 | 확인 결과 |
|---|---|---|
| 처리 간격 54ms 이상에서 타건이 모두 누락됨 | `pthoven_tap` v9의 기준 획득 창을 사용 | 합성 세션 54·67ms 간격에서 0/3 → 3/3 |
| Tap Lab에서 통과한 엄지 회전 보정이 게임에서 실패함 | 추정, 투영, 중앙값 필터를 `pthoven_tap.calibration`과 공유하고 엄지 기울기 특징을 저장·판정·재생까지 보존 | 같은 입력이 양쪽에서 `thumb-palm-elevation.v1`로 통과 |
| 준비 확인 뒤 손을 한 번 들면 화면은 준비 완료, 서버는 차단 상태로 남음 | `readiness`를 세션 응답에 추가하고, 명시적으로 확인한 세션만 자동 복구 | 복귀 뒤 서버와 시작 버튼이 함께 회복 |
| 약지가 화면을 벗어나면 정상 검지 후보까지 전체 보류 구간에 포함됨 | `InputCoverage`로 실행 전체와 손가락별 공백을 따로 기록 | 검지 1건 수용, 약지에만 공백 기록 |

**보정 문턱은 낮추지 않았다.** 중간 버전(v8)은 Tap Lab과 맞추려고 특징별 SNR을 2.5에서 2.0으로, 분리도를 3.0에서 2.5로 낮췄다. 실측 보정 15쌍에서 성공 수는 두 문턱 모두 7쌍이었다. 2쌍에서 7쌍으로 늘어난 효과는 추정 방식과 필터에서 나왔다. 그래서 `TECHNICAL_SPEC.md`의 제안값인 2.5와 3.0을 유지한다. Tap Lab은 2.0과 2.5를 쓰며, 이 차이는 의도한 정책 차이다.

B-03은 `input_runs[i].quality.unknown_intervals`(손 전체)와 `finger_unknown_intervals[finger]`(손가락별)를 구분해 읽어야 한다. 같은 구간을 두 번 합산하지 않는다. B-03과 연결한 채점과 실제 카메라 동작은 확인하지 않았다.

테스트는 `tests/test_rule_p0.py`와 `tests/test_web.mjs`에 있다.

## 9. B-02 → B-03 변환기 (2026-12-18)

`pthoven_analysis.b02_adapter.convert_input_run(run, context)`를 추가했다. 입력은 `b02-input-run.v1` 실행 하나와 B-03의 `AttemptContext`다. 출력은 B-03이 바로 받는 `VirtualInputBatch`와 `QualityAssessment`다. 변환기는 `pthoven_vision`을 import하지 않으므로 저장한 JSON도 그대로 처리한다.

### 9.1 규칙

| 상황 | 처리 |
|---|---|
| 세션, 시계, epoch, 보정·기하·설정 버전이 시도와 다름 | `B02AdapterError`로 거절 |
| 시도 시간 밖의 입력 | 제외하고 `outside_attempt_count`로 셈 |
| 후보는 생겼지만 브라우저 ACK가 없음 | 입력으로 넣지 않음. 그 시각을 `INPUT_NOT_PUBLISHED` 불명 구간으로 남겨 누락으로 세지 않음 |
| B-02 기록이 없는 시간 | `NOT_OBSERVED` 불명 구간 |
| 한 손가락만 보이지 않음 | `finger` 범위의 불명 구간으로 전달 |

변환기는 `attempt_id`, 출력 시각, 음을 만들지 않으며 기대 악보를 읽지 않는다.

### 9.2 함께 고친 문제

`QualityTimeline`은 프레임마다 구간을 하나씩 만들고 1,200개까지만 보관했다. 30 FPS에서는 최근 40초만 남아, 그보다 긴 시도의 앞부분이 모두 불명이 된다. 상태와 사유가 같은 인접 구간을 합쳐 해결했다. 구간의 의미와 누적 시간은 같다.

### 9.3 기각한 대안

- ACK가 없는 입력에 시각을 만들어 넣는 방법은 `emitted_ms`를 브라우저만 기록한다는 규칙에 어긋난다.
- ACK가 하나라도 없으면 시도 전체를 거절하는 방법은 마지막 음의 ACK만 늦어도 채점할 수 없게 만든다.
- 손가락별 공백을 변환기에서 빼는 방법은 보이지 않은 손가락의 음을 사용자 실수로 만들 수 있다.

### 9.4 확인 결과와 제한

`tests/test_b03_handoff.py`는 합성 손으로 B-02 세션을 실행하고 B-03 채점까지 이어서 검사한다.

| 조건 (기대 음 3개) | 일치 | 누락 | 불명 |
|---|---:|---:|---:|
| 모두 연주 | 3 | 0 | 0 |
| 손은 보이지만 두 번째 음을 치지 않음 | 2 | 1 | 0 |
| 두 번째 음에서 손이 사라짐 | 2 | 0 | 1 |
| 두 번째 음의 ACK가 없음 | 2 | 0 | 1 |
| 모두 검지로 연주하고, 두 번째 음에서 약지만 안 보임 | 2 | 0 | 1 |
| 모두 검지로 연주하고, 약지가 계속 안 보임 | 0 | 0 | 3 |

- 마지막 두 줄은 현재 B-03 정책 때문이다. B-03은 어떤 손가락의 불명 구간이든 겹치면 음을 평가에서 뺀다. 실수로 잘못 세지는 않지만 정상 입력도 버린다. 바꾸려면 B-03의 `alignment.py`를 고쳐야 하며 도현과 합의가 필요하다.
- 기준 자세를 아직 얻지 못한 시간(`waiting_for_neutral`)은 B-02가 사용 가능으로 기록한다. 이때의 음은 누락으로 셀 수 있다. C-02의 `REFERENCE_NOT_ACQUIRED` 결정이 필요하다.
- 세션 서버의 `attempt_id` 발급, 연습곡 시작 시각 전달, API 연결은 구현하지 않았다.
- 실제 카메라 기록으로 확인하지 않았다.

## 10. 연습 시도와 채점 연결 (2026-12-18)

입력 실행 중에 연습곡 가이드를 시작하면 서버가 시도를 등록한다. 곡이 끝나면 B-03이 채점하고 화면이 결과를 표시한다.

### 10.1 흐름

1. 브라우저가 `POST /sessions/{sid}/attempts`로 곡 ID, BPM, 첫 박 시각(`guide_t0_ms`), 시계 ID를 보낸다.
2. 서버가 `attempt_id`를 만들고 시도 범위를 계산한다. 시작은 첫 박 250ms 전이고 끝은 마지막 음이 끝나는 시각이다.
3. 곡이 끝나면 브라우저가 `POST /sessions/{sid}/attempts/{aid}/score`를 보낸다.
4. 서버가 변환기(9장)와 `run_b03()`을 호출한다. 기록을 `.cache/practice/<session_id>.jsonl`에 저장하고 음별 결과를 돌려준다.

세션 export에 `attempts`를, 가이드 기록 JSON에 `score`를 추가했다.

### 10.2 규칙

| 상황 | 처리 |
|---|---|
| 입력 실행 없이 가이드만 시작 | 시도를 만들지 않는다. 가이드는 그대로 동작한다. |
| 가이드를 중간에 정지 | 채점하지 않는다. |
| 입력 중단, 재보정, 카메라 정지 | epoch이 바뀌므로 채점을 거절한다. |
| 곡이 끝나기 전 채점 요청 | `ATTEMPT_NOT_FINISHED` |
| 같은 시도를 다시 채점 요청 | 처음 결과를 그대로 돌려준다. |
| 이미 지난 첫 박 시각, 다른 시계, 목록에 없는 곡 | 거절 |

채점 요청이 실패해도 가이드와 가상 입력은 계속 동작한다.

### 10.3 기각한 대안

- 브라우저가 `attempt_id`를 만드는 방법은 계약 초안 C-01과 다르고 서버가 중복을 막기 어렵다.
- 브라우저가 음별 기대 시각을 보내는 방법은 서버의 곡 차트와 어긋날 수 있다. 첫 박과 BPM만 받고 서버가 차트로 계산한다.
- 세션의 `exercise_ref`를 연습곡으로 바꾸는 방법은 곡을 바꿀 때마다 세션과 보정을 새로 만들게 한다. 그래서 시도마다 곡을 지정한다.
- 정지한 연주를 부분 채점하는 방법은 구간 종료 규칙이 필요해 넣지 않았다.

### 10.4 확인 결과와 제한

합성 손으로 플레옐 첫 네 음 가운데 하나를 치지 않고 하나에서 손을 가린 결과는 `맞음, 누락, 확인 불가, 맞음`이었다(`tests/test_scoring.py`). 합성 손을 실제 브라우저 화면에 연결한 별도 실행에서도 세 번 친 입력이 모두 맞음으로, 치지 않은 일곱 음이 누락으로 표시되었다.

- 음 판정 범위 ±250ms는 B-03 합성 예제의 값을 가져온 잠정값이다.
- 타이밍 오차에는 손가락이 기준 자세로 돌아온 프레임을 쓴다. 카메라 지연을 보정하지 않으므로 연주자의 실제 박자 오차로 해석하지 않는다.
- 여러 손가락을 활성화하면 9.4의 손가락별 공백 정책이 그대로 적용된다.
- 실제 카메라로 확인하지 않았다.

### 10.5 Codex 검토 반영 (2026-12-18)

Codex 검토 노트(Obsidian `Pthoven 공동 작업/B-02와 B-03 변환기 검토 - Codex`)의 P1-2와 P2-3을 고쳤다. 두 테스트 모두 수정 전 코드에서 실패하고 수정 후 통과한다.

- **P1-2 · 두 번째 채점 저장 실패.** 채점 순번을 등록된 시도 수(`len(s.attempts)`)로 정했다. 시도 두 개를 등록한 뒤 차례로 채점하면 둘 다 2번이 되어 두 번째 저장이 `STATE_VERSION_NOT_INCREASING`으로 실패했다. 이제 세션이 저장에 성공한 채점 수를 세고 그다음 번호를 쓴다. 채점은 세션 잠금 안에서 진행된다.
- **P2-3 · 구간 중복과 형식 오류.** 변환기가 품질 구간을 검사하지 않아 같은 구간이 두 번 들어오면 관측 시간을 두 번 더했다. 이제 다음을 `B02AdapterError`로 거절한다.
  - 시각이 유한한 수가 아니거나, 끝이 시작보다 늦지 않거나, 사유가 문자열 목록이 아닌 구간
  - 같은 범위에서 겹치는 구간. 세션의 사용 가능 구간과 불명 구간 사이의 겹침도 포함한다.
  - 손가락별 공백이 사전이 아닌 경우
  - 사용 가능 시간과 불명 시간의 합이 시도 길이와 다른 경우

기각한 대안은 두 가지다. 겹친 구간을 합집합으로 합치면 손상된 기록도 채점된다. B-02는 겹치는 구간을 만들지 않으므로 거절한다. 같은 시각에 두 시도를 등록하지 못하게 막는 방법은 "처음부터 다시"를 누를 때 새 시도까지 막는다. 그래서 등록은 그대로 두고 채점 순번만 고쳤다.

P1-1(기준 대기 중 누락), P2-1·P2-2(저장 기록 재생 검사), P2-4(늦은 ACK 마감)는 고치지 않았다.

Codex 재검증(`2026-12-18 B-02 변환기 수정 재검증 - Codex`)에서 P1-2와 P2-3의 해결을 확인했다. 함께 찾은 경계 사례도 고쳤다. 끝(`end_ms`)이 비어 있는 **사용 가능** 구간을 변환기가 시도 끝까지 늘려, 관측하지 않은 시간까지 사용 가능으로 계산했다. 3초 기록을 9초 시도에 넣으면 6초가 늘어났다. 이제 이런 구간은 `INVALID_INTERVALS:usable`로 거절한다. B-02는 사용 가능 구간을 항상 닫는다. 끝이 열린 구간은 카메라 정지(`FRAME_STALLED`) 같은 **불명** 구간에만 허용하며, 변환기가 시도 끝에서 닫는다. 추가한 테스트는 수정 전 코드에서 실패한다.

## 11. B-03 → B-04 변환기 (2026-12-18)

`pthoven_vision.b04_input.coaching_inputs(snapshot, quality)`를 추가했다. B-03의 `PracticeSnapshot`과 그 스냅샷이 참조하는 `QualityAssessment`를 받아, B-04 코칭 하네스(`coaching.py`)의 `PracticeSnapshot`과 근거 사전(`evidence`)을 만든다. 값을 새로 계산하지 않는다.

### 11.1 규칙

- 품질 기록의 ID가 스냅샷의 `quality_ref`와 다르거나 세션·시도·시계·epoch·버전이 다르면 `B04InputError`로 거절한다.
- B-03 스냅샷에는 불명 구간이 없다. B-04가 요구하는 `unknown_intervals`는 품질 기록에서 그대로 가져온다.
- 근거는 두 개다.
  - `metrics:<snapshot_id>`: 지표마다 `{value, unit}`. 계산하지 못한 지표는 `value=None`이고 사유는 `unavailable_reasons`에 둔다.
  - `quality:<snapshot_id>`: 사용 가능·불명 시간, 불명 구간 수, 관측 상태와 사유.
- B-04는 `{value, unit}`만 가진 항목에 대해서만 모델의 주장을 대조한다. 그래서 분모와 산식 버전은 `metric_details`에 따로 둔다.
- B-03의 원래 근거 ID(정렬, 품질, 실제 설정)는 `source_refs`에 남긴다.

### 11.2 확인 결과 (`tests/test_b04_input.py`)

합성 손 연주를 B-02 → B-03 → 변환기 → `run_b04`까지 실행하고, 모델 대신 정해진 응답을 썼다.

| 경우 | 결과 |
|---|---|
| 맞음 수, 불명 구간 수를 그대로 주장 | 계획 통과 |
| 맞음 수를 99로 주장 | 근거 대조에서 거절 |
| 계산하지 못한 지표(`duration_mae_ms`)에 0을 주장 | 근거 대조에서 거절 |
| 모든 음에서 손이 안 보임 | `hold_required`로 품질 보류, 모델 계획 거절 |
| 다른 시도의 품질 기록 | 변환 거절 |

### 11.3 기각한 대안과 제한

- B-04 계약에 B-03 필드를 모두 추가하는 방법은 시은의 계약을 크게 바꾼다. 변환기를 소비자 쪽에 두고 B-04 계약은 그대로 두었다.
- 지표마다 근거를 하나씩 만드는 방법은 근거 수가 늘어 모델 문맥 예산만 쓴다. 지표를 한 근거로 묶었다.
- 게임과 서버에서 아직 호출하지 않는다. 실제 언어 모델, B-05 명령 전달, `apply_at` 계약 차이는 그대로다.

## 12. 실패한 보정 수집의 이유 저장 (2026-12-19)

**무엇.** `b01-export.v1`의 `captures[]` 항목에 `failure`를 추가했다. 기준 자세나 들림 fit이 실패하면 응답의 `diagnostics.fit_finger_templates`(`error_code`, `reason`, `details`)를 그대로 넣는다. 성공한 수집과 추적 끊김으로 중단된 수집에는 `null`을 넣는다. 추적 끊김은 기존처럼 `reason_counts.TRACKING_GAP`에 남는다.

**왜.** 2026-12-19 아이폰 실측 기록(세션 `1ce10798…`)에서 들림 수집이 5번 중 4번 실패했다. 실패 이유는 화면에 한 번만 표시되고 JSON에는 `stage: failed`만 남았다. 저장된 프레임으로 `fit_template`을 다시 돌려서야 이유를 알 수 있었다. 1·2회는 `lift_geometry_unstable`(들린 프레임 전부 뼈 비율 오차 0.42–0.46, 한도 0.30)이었다. 3·4회는 `indistinguishable_pose`(관절 각도가 기준 자세와 구분되지 않음)였다.

**기각한 대안.** 내보낼 때 fit을 다시 계산하는 방법은 기준 자세가 바뀐 뒤에는 당시 기준 프레임을 찾아야 해서 틀릴 수 있다. 당시 응답을 그대로 저장하는 쪽을 택했다. 임계값은 바꾸지 않았다.

**확인.** `tests/test_session.py`의 들림 실패 테스트에서 실패 항목의 `failure.error_code`와 `details.problems`를 확인한다. 수정 전 코드에서는 이 테스트가 실패하고, 수정 후 vision 156개 테스트가 통과한다. 실제 카메라로는 아직 다시 확인하지 않았다.
