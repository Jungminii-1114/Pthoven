# B-03 handoff 호환성 검증

**오프라인 계약 검증 통과.** 두 시도의 S-07 및 S-08 결과가 제공된 검증값과 일치한다. 템포는 Clean 전체와 Mixed 일부에서 측정했다. 원본 손별 지표는 미측정이다. 실제 촬영 성능이나 라이브 전송 경로를 검증한 결과로 사용할 수 없다.

## 입력과 사용 이력

[원본 폴더](../../../pthoven-b03-handoff)의 전체 5개 파일을 읽고 기존 analysis/tests/fixtures/b03 사본과 바이트 단위 및 SHA-256으로 대조했다. 모두 동일하다. 기존 사본과 테스트는 저장소 이력 7b5762f에서 확인되며 기존 예제 Snapshot과 이번 실행 결과도 일치한다. 원본 폴더 자체는 Git 미추적 상태여서 과거 해당 경로에서 실행한 이력은 확인할 수 없다.

| 원본 파일 | 내용과 역할 |
|---|---|
| README.md | S-07·S-08 독립 개발용 합성 데이터의 작성 방법, 매칭 정책 및 실서비스 연동 조건 |
| pleyel-rondo-m1-4.json | pthoven-song-chart.v1 악보, 출처, 3/4박자, MIDI, 건반, 음표 위치와 길이, 마디, 평가 정책. 악보 자체는 연주 관측 기록이 아니다. |
| b03-clean.json | pthoven-b03-fixture.v1, 음표 10개와 입력 10개가 일치하는 기준 시도 |
| b03-mixed.json | 같은 형식의 별도 시도. 오음, 누락, 추가 입력, 관측 공백, 건반 경계 보류 포함 |
| expected-checks.json | 사례별 기대 음표·이벤트 연결과 시각 차이, 제외 ID, 분류 횟수, S-08 기대값. 계산 이후 검증용으로만 사용 |

원본 설명에 따르면 가상 입력은 실제 B-02 매핑·ACK 함수로 구성했지만 타건 후보와 관측 품질, 시간은 합성했다. 두 시도 모두 synthetic_contract_fixture이며 contact_verified=false다. camera_pose는 입력 소스 이름이다. 두 사례 모두 10,000~22,000ms, 60 BPM, 악보 pleyel-rondo-m1-4@9e33fd3f8116, 인덱스 0~9를 사용한다.

| 파일 | 세션 | 시도 | 시계 |
|---|---|---|---|
| b03-clean.json | s-b03-synth-clean | a-b03-synth-clean | browser-b03-synth-clean |
| b03-mixed.json | s-b03-synth-mixed | a-b03-synth-mixed | browser-b03-synth-mixed |

같은 임시 PracticeStore에서 시도별로 실행했다. 이벤트의 세션·시도·시계 일치, 양방향 타 세션 Snapshot 조회 차단, 타 시도 B-03 결과를 사용한 템포 실행 거부 및 보충 손 데이터 교차 연결 거부를 확인했다. 동일 세션 내 여러 시도는 이 원본에 없다.

## 계약 대조

직접 검사는 json.loads 결과를 내부 Pydantic 모델의 model_validate로 확인한 것이다. [기존 변환기](../../src/pthoven_analysis/fixtures.py)를 사용하면 두 파일 모두 성공한다. 직접 검사 오류 목록은 original.json의 direct_validation_errors에 있다.

| 원본 블록 | 직접 입력 및 기존 처리 |
|---|---|
| attempt_context | 독립적인 시도·시계·버전 정보. 어댑터가 곡 ID와 버전을 결합하고 실제 설정을 연결한다. |
| exercise_excerpt | id/midi/key를 note_id/midi_note/virtual_key로 변환한다. 기대 시각과 차트를 검증하고 박자 배열을 tuple로 바꾼다. |
| virtual_input_batch | 개별 이벤트에 attempt_id가 없다. 묶음의 시도를 문맥과 검증해 이벤트에 연결한다. |
| quality_assessment | session 범위의 scope.id를 scope.target_id로 변환한다. 사용 가능·불가 구간도 동일하다. 손 범위는 현재 Fixture 변환기에서 지원하지 않는다. |
| actual_config | AppliedPracticeConfig 직접 검증 통과. 시도 설정 버전과 BPM 대조 통과. |

## 원본 평가

| 지표 | 필수 근거 및 제공 모듈 | Clean | Mixed |
|---|---|---:|---:|
| 음정 정확도 | 악보 MIDI, B-02 입력 MIDI, B-01 관측 근거 | 10/10 | 7/9 |
| 음정 오류 / 누락 / 추가 | B-03 정렬, 입력 상태, 평가 시간창 | 0 / 0 / 0 | 1 / 1 / 1 |
| 관측 불가 / 보류 | B-01 세션 구간, B-02 input_status | 0 / 0 | 1 / 1 |
| 타이밍 MAE | 일치한 음의 기대 시각과 B-02 t_ms | 0ms (10개) | 49.2857ms (7개) |
| 지속 시간 MAE | B-02의 입력 종료 시각 및 지원 정책 필요 | null | null |
| 시간 관측률 | B-01 usable_duration_ms / 전체 시도 시간 | 12000/12000 | 11600/12000 |
| 음표 평가율 | B-03 평가 가능 음표 / 기대 음표 | 10/10 | 9/10 |
| 목표 / 추정 BPM | 적용 BPM, 악보 거리, 유효 IOI | 60 / 60 | 60 / 60.4027 |
| 템포 정확도 / 안정성 | B-03 상대 BPM 오차, 정규화 IOI 모집단 CV | 100% / 100% | 99.3289% / 82.4217% |
| 템포 평가율 / 최대 연속 간격 | B-01 전 구간 품질, B-02 추가·보류 이벤트 | 9/9, 9 | 3/9, 3 |
| 좌우 담당 음표 정확도·오류·누락·타이밍 | 악보 expected_hand와 B-01 손별 관측 구간 누락 | null | null |
| 지정 손 준수율·StrictHandAccuracy·손 식별률 | 위 근거 및 B-02 observed_hand 누락 | null | null |
| 손별 관측률·평가율 | 손 배정과 해당 손의 품질 근거 누락 | null | null |

시간 관측률과 음표 평가율은 원본 분모에서 검증용으로 계산한 비율이다. Snapshot에 필드를 추가하지 않았다. 보류와 추가는 서로 구별한다. 두 시도 모두 emitted_ms − t_ms는 45ms이며 정렬에는 t_ms를 사용한다.

### 수동 대조

- Clean은 10개 오차가 0ms이며 11박을 11000ms에 진행해 60 BPM이다. 정규화 간격은 모두 1이다.
- Mixed의 n005는 E4 대신 G4가 35ms 늦게 입력되어 wrong이다. 시각은 확인되지만 MAE에 넣지 않는다. n006은 관측 가능하고 입력이 없어 missed, n008은 [18000,18400) 추적 공백으로 unknown이다. 14350ms는 extra, 19750ms는 KEY_BOUNDARY 보류다.
- Mixed의 일치 음표 부호 오차는 +20, −100, +140, 0, +10, +45, −30ms다. 절대합 345 / 7 = 49.2857ms, 음정 7 / 9 = 77.7778%다.
- n001~n004의 880, 1240, 860ms만 유효하다. 뒤의 6개 간격은 오음·추가, 오음·누락, 누락, 관측 불가 2개, 보류 입력으로 제외된다. 180000 / 2980 = 60.4027 BPM, 정규화 비율 0.88, 1.24, 0.86의 모집단 CV는 0.175783이다. 첫 연속 3개 간격에 한정한 limited 결과다.

## 보충 손별 검증

원본에서는 입력 계약 자체가 없으므로 run_hand_evaluation을 실행하지 않고 해당 결과를 null로 기록했다. 별도로 기존 tests/fixtures/b03_hands의 합성 매핑 두 개를 원본 B-03 결과에 연결했다. 원본과 같은 ID가 사용되어서 파일 출처도 함께 구분해야 한다. h1과 index는 좌우 손을 증명하지 않는다.

| 보충 사례 | 담당 음정 | 손 준수 | Strict | MAE / 부호 평균 | 손 식별 | 관측 / 평가 |
|---|---:|---:|---:|---:|---:|---:|
| Clean 양쪽 각각 | 5/5 | 5/5 | 5/5 | 0 / 0ms | 5/5 | 5/5, 5/5 |
| Mixed 왼손 | 3/4 | 3/4 | 2/4 | 68.33 / +68.33ms | 4/4 | 4/5, 4/5 |
| Mixed 오른손 | 3/4 | 2/2 | 2/3 | 43.33 / −43.33ms | 2/3 | 4/5, 4/5 |

보충 Mixed에서 n003은 지정 손 위반, n007은 왼손 관측 제외, n010은 입력 손 미확인이다. n006의 확정 누락은 Strict 실패며 n010은 Strict 분모에서 제외된다. 보충 결과는 실제 양손 추적의 검증값이 아니다.

## 연동 전 확인 및 개선 제안

- 악보 담당자는 버전이 일치하는 note_id별 expected_hand와 배정 근거를 제공한다.
- B-01은 연주자 기준 좌우 식별, 추적 손실·재식별, 손별 usable/unknown 구간과 사유·근거·정책 버전을 제공한다. 세션 품질만으로 한 손의 추적 손실을 구분할 수 없다.
- B-02는 event_id별 observed_hand 또는 null, track_id, 식별 근거, 보류 사유, 시도 연결 근거를 제공한다. 입력 종료 시각은 지속 시간 평가를 지원할 때 필요하다.
- 같은 세션의 여러 시도, 지연 도착 이벤트, 설정 변경, 곡 버전 불일치 및 서로 다른 시계 입력을 추가 검증한다. 제품 곡 참조를 웹 가이드 및 실제 B-02 시도와 연결한다.
- 두 사례에서는 기대값과 다른 계산 오류가 발견되지 않았다. 직접 JSON 주입은 계약 차이로 실패하며 제품 연동에서는 변환 책임을 명시해야 한다. ±250ms 범위와 offset 0은 Fixture 정책이다. 실제 속도 이탈, 화음, 카메라 지연 변동은 별도 실측이 필요하다.

## 재현

저장소 루트에서 프로젝트 개발 환경을 사용한다. 검증 스크립트는 원본과 기존 예제에 대한 회귀 대조도 수행하므로 관련 파일을 함께 둔다.

```powershell
Set-Location analysis
$env:PYTHONPATH = "src"
python evaluation/b03_handoff/verify.py
python -m pytest -q tests/test_b03_fixture.py tests/test_hand_evaluation.py tests/test_tempo_metrics.py tests/test_tempo_evaluation.py
```

관련 테스트 85개 통과. [원본 결과](original.json)와 [보충 손별 결과](supplemental_hands.json)를 분리했다. 실행 전후 원본 해시가 동일했다.
