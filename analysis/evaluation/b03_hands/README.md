# B-03 손별 평가 v1

기존 B-03 실행이 끝난 뒤 호출한다. 기존 Snapshot과 정렬 분류는 그대로 유지한다.
이 문서의 결과는 합성 입력에 대한 계산 검증이다. 카메라의 좌우 판별 성능, 물리적 접촉, 동시 타건 인식률은 검증하지 않았다.

## 재현 방법

analysis 디렉터리에서 프로젝트 개발 의존성을 설치한 Python 환경으로 실행한다.

```powershell
$env:PYTHONPATH = "src"
python examples/run_hand_evaluation_example.py
python -m pytest -q tests/test_hand_evaluation.py
python -m pytest -q
```

예제는 기존 b03 Fixture와 [손 매핑 입력](../../tests/fixtures/b03_hands/mixed.json)을 결합한다.
임시 저장소에서 저장 및 재조회를 수행한 뒤 [Clean](../../examples/hand_outputs/clean.json)과
[Mixed](../../examples/hand_outputs/mixed.json)를 생성한다. 기존 예제 경로는 변경하지 않는다.

```python
from pthoven_analysis.hand_contracts import HandInputs
from pthoven_analysis.hand_evaluation import run_hand_evaluation
from pthoven_analysis.hand_storage import HandEvaluationStore

inputs = HandInputs.model_validate_json(sidecar_path.read_bytes())
evaluation = run_hand_evaluation(request, context, b03_result.data, inputs)
store = HandEvaluationStore(hand_directory)
store.save(evaluation)
saved = store.get_by_snapshot(evaluation.snapshot_ref, session_id=inputs.session_id)
```

성공한 run_b03의 원본 요청, 시도 문맥, 결과가 필요하다. Snapshot만으로는 평가 시간창을 복원할 수 없다.
원본 요청으로 S-07을 재실행해 결과가 일치하는지 확인하고 기존 결과만 평가한다.
잘못된 참조와 중복 키는 ValueError로 거부한다. 누락된 근거는 미측정으로 남긴다.
저장 단위는 세션과 Snapshot ID의 조합이다. 동일 결과 재저장은 False를 반환하고 다른 결과로 덮어쓰면 StorageConflictError를 발생시킨다.
저장과 조회 시 음표별 근거에서 집계값을 다시 계산한다. 원본 정렬과의 대조는 실행 API에서 수행한다.

## 외부 제공 계약

[hand_contracts.py](../../src/pthoven_analysis/hand_contracts.py)의 HandInputs가 기준이다.
기존 virtual-input.v1과 practice-snapshot.v1 외부에 hand-inputs.v1 JSON 한 개를 구성한다.
좌우는 연주자 기준 left 또는 right이며 미확인은 null이다. MIDI, 건반 위치, track_id, 선택 손에서 유추하지 않는다.

| 제공자 | 필수 정보 |
|---|---|
| 통합부 | session_id, attempt_id, clock_id, 버전 포함 exercise_ref, alignment_ref, session_quality_ref, command_epoch, calibration_version, geometry_version, config_version |
| 악보 | assignment_version 및 assignments 배열에 고유 note_id, expected_hand, source를 제공한다. 배정 불명 음표는 null 또는 행 생략으로 표시한다. |
| B-01 | quality_policy_version 및 quality.left와 quality.right에 quality_id, evidence_refs, usable_intervals, unknown_intervals를 제공한다. 시간은 동일 clock의 ms이며 구간은 [start_ms, end_ms)이다. unknown 구간마다 reasons를 포함한다. |
| B-02 | identity_policy_version 및 observations 배열에 고유 event_id, 원본 track_id, observed_hand, evidence_refs를 제공한다. 선택적으로 reasons와 0~1 handedness_score를 제공한다. 불확실한 손은 제공자가 null로 둔다. |

세션과 담당 손 모두 평가 시간창 전체를 관측할 수 있어야 한다. 겹치는 unknown 구간은 usable보다 우선한다.
손별 품질 키 생략은 정보 없음이다. 품질 객체가 있고 usable_intervals가 비어 있으면 관측 가능 음표가 0개다.
다른 손 입력은 해당 손의 이벤트 시각 품질도 확인한다. 근거가 부족하면 지정 손 비교에서 제외한다.
B-01과 B-02는 누락을 확정할 수 있을 만큼 입력이 수집된 구간만 usable로 전달해야 한다.
추적 손실, 입력 보류, 좌우 반전 및 재식별 정책을 실측으로 검증한 뒤 실제 입력에 적용한다.

## 산식과 분모

집계 단위는 악보상 담당 손이다. 손 미배정 음표는 unassigned_note_count에 모으고 extra는 제외한다.
N은 배정 음표 수, O는 관측 가능한 음표 수, E는 관측 가능하고 기존 분류가 matched, wrong, missed인 음표 수다.
unknown은 복원하지 않는다. M, W, D는 각각 이 세 분류의 개수이며 E=M+W+D다.
I=M+W 중 실제 손을 확인한 개수를 K, 지정 손과 일치한 개수를 C로 둔다.

| 지표 | 계산 |
|---|---|
| 담당 음표 음정 정확도 | M/E. 지정 손 위반과 독립적으로 계산 |
| 음정 오류 및 누락 | E개에서 W와 D를 각각 집계 |
| 타이밍 MAE 및 평균 부호 오차 | 검증된 matched 표본 T개에서 Σabs(e)/T와 Σe/T. e는 관측 시각 − 기대 시각 − 기존 offset이며 양수는 지연 |
| 지정 손 준수율 | C/K. 음정 오류도 손 식별이 가능하면 포함 |
| 실제 손 식별 가능 비율 | K/I. 누락 제외 |
| 관측 및 평가 가능 비율 | O/N 및 E/N. 시간 비율이 아닌 음표 기준 |
| StrictHandAccuracy | 음정과 지정 손이 모두 일치한 수 / 성공 또는 실패가 확정된 수 |

확정 누락, 확정 음정 오류, 음정이 맞아도 지정 손 위반이면 strict 실패다.
음정 오류는 실제 손을 몰라도 실패가 확정된다. 음정 일치와 실제 손 미확인이 겹치면 strict에서 제외한다.
분모가 없으면 비율과 오차는 null이다. 표본 수는 0으로 남긴다. E가 0이면 오류 및 누락 횟수도 null이다.
손 품질 자체가 없으면 두 커버리지 분모도 0으로 둔다. 품질이 명시적으로 전 구간 불가라면 커버리지는 0이다.
denominators와 exclusions는 지표별 분모와 제외 음표별 사유를 제공한다. notes에는 원래 분류와 손별 평가 결과를 함께 남긴다.

## 수동 계산과 검증 결과

기존 합성 음표 n001~n010에 왼손과 오른손을 번갈아 명시했다. 원본의 동일 track_id에도 서로 다른 합성 손 라벨을 부여해 추적 ID에 의존하지 않는지 확인했다.
Clean은 양손 각각 5개 모두 성공하며 MAE와 평균 부호 오차는 0ms다.
Mixed에서 n003은 음정 일치와 지정 손 위반, n005는 음정 오류, n006은 누락이다.
n007은 왼손 관측 불가, n008은 기존 정렬 unknown이며 n010은 실제 손만 미확인이다.

| Mixed | 왼손 | 오른손 |
|---|---:|---:|
| 관측 및 평가 가능 | 각각 4/5 | 각각 4/5 |
| 음정 일치 | 3/4 | 3/4 |
| 오류 / 누락 | 1 / 0 | 0 / 1 |
| 타이밍 표본 ms | +20, +140, +45 | −100, 0, −30 |
| MAE / 평균 부호 오차 ms | 68.33 / +68.33 | 43.33 / −43.33 |
| 지정 손 준수 | 3/4 | 2/2 |
| 실제 손 식별 | 4/4 | 2/3 |
| StrictHandAccuracy | 2/4 | 2/3 |

[자동 테스트](../../tests/test_hand_evaluation.py)에서 수동 계산값과 기존 Snapshot JSON을 대조했다.
신규 15개 포함 analysis 전체 783개 통과. 기존 B-06·B-07 소비 경로는 유지한다.
향후 손별 재평가에는 동일 배정 버전과 공통 표본이 필요하고 보고서에는 분모와 미측정 사유를 함께 전달해야 한다.
