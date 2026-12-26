# DH 스냅샷의 B-04 연동

## 가져온 범위

출처: `origin/DH`, 커밋 `e26d23f06323bd013f97289ca2be8e9ad6890dcf`.
현재 SE 브랜치의 기존 코드를 유지하고 아래 파일만 원본 바이트 그대로 복사했다.

- `analysis/examples/README.md`
- `analysis/examples/outputs/clean_snapshot.json`, `mixed_snapshot.json`
- 같은 폴더의 `clean_alignment.json`, `mixed_alignment.json`, `practice_records.jsonl`

B-06·B-07 구현과 B-03 생성 패키지는 이번 연동에 필요하지 않아 가져오지 않았다.
원본 README의 설치·재생성·PracticeStore 예제는 DH의 전체 analysis 패키지를 전제로 한다.
현재 체크아웃에서 실행할 소비 예제는 아래 명령이다. 추가 analysis 설치나 스냅샷 재생성은 필요 없다.

## 실행

저장소 루트에서 기존 Pydantic 2 환경으로 실행한다.

```powershell
$env:PYTHONPATH = 'vision/src'
.venv/Scripts/python.exe vision/examples/run_dh_snapshots.py
.venv/Scripts/python.exe -m unittest discover -s vision/tests -p test_analysis_adapter.py -v
```

예제는 별도 세션 두 개를 각각 실행한다. 고정 응답 모델이 Clean에서는 `keep_current`, Mixed에서는
`observe_more`를 반환하며, 두 경우 모두 B4 검증 결과는 `validated`, 변경 묶음은 빈 배열이다.
이는 입력·근거·검증 경로의 확인이며 LLM의 교육적 판단이나 개입 효과 검증은 아니다.
B5 명령을 발행하거나 브라우저 설정을 변경하지 않는다.

## 실제 B4 하네스에서 사용

```python
from pthoven_vision.analysis_adapter import load_analysis_input

data = load_analysis_input(
    'analysis/examples/outputs/mixed_snapshot.json',
    'analysis/examples/outputs/practice_records.jsonl',
)
# CoachRuntime 생성 시:
# snapshot=data.snapshot, evidence=data.evidence
# live/current_state, history, policies, registry, model은 기존 하네스에서 제공한다.
```

`analysis_adapter.py`는 B3의 32개 필드와 B4 입력 계약을 연결한다.
지표와 분모는 재계산하지 않는다. 원본 전체는 `data.evidence[snapshot_id].values['source_snapshot']['value']`에
보존한다. 여기에는 입력 출처, 합성 자료 유형, 정책·공식 버전, 지표별 근거·분모·음표 인덱스,
산출 불가 사유, 이전 스냅샷·개입 참조와 원본 evidence_refs가 포함된다.

B4의 Evidence는 `{value, unit}`을 요구하므로 지표별 근거에서 값을 그대로 옮긴다.
계획의 `evidence_refs`에는 스냅샷 ID를 사용하고 `claims`는 해당 ID와 지표 이름·원본 단위를 사용한다.
예: `duration_mae_ms`, `value=None`, `unit='ms'`.
원본 이벤트 ID는 조회 가능한 Evidence 객체가 아니므로 B4 투영의 evidence_refs는 실제로 제공한
스냅샷·정렬·품질 Evidence ID로 구성한다. 원본 참조 목록은 source_snapshot에 그대로 남는다.
원본 관측·영상·이벤트의 모든 참조가 역참조 가능해진다는 뜻은 아니다.

JSONL을 지정하면 동일 스냅샷과 정확히 일치하는 기록 하나를 요구하고 정렬·품질의 ID, 세션,
시도, 시계, 버전, 실제 설정을 검증한다. 정렬의 음표별 분류와 품질의 관측 불가 구간을 컨텍스트에 전달한다.
JSONL을 생략하면 스냅샷만으로도 실행 가능하지만 `unknown_intervals_available=false`이다.
이때 빈 unknown_intervals는 관측 공백이 없다는 의미가 아니다. 제한 사유는 원본에 남는다.

## 코칭 판단에 충분한 정보와 추가 요구 사항

| 판단 | 현재 자료로 확인 가능한 내용 | 추가로 필요한 정보 |
| --- | --- | --- |
| 현재 시도 요약 | 정상·오류·누락·추가·관측 불가 수, 평가 분모, 타이밍 오차 | 기본 요약에는 추가 지표 불필요 |
| 오류 위치 확인 | 스냅샷의 metric_evidence에 관련 음표 인덱스 존재 | 개별 기대음·입력음·분류는 alignment/JSONL 조회 |
| 관측 불가 대응 | Mixed에 TRACKING_GAP, 관측 불가 음표 1개 | 정확한 구간·유효 관측 시간은 JSONL quality 조회; 실시간 복구 판단에는 현재 품질 상태 필요 |
| 템포·구간·힌트 변경 | 현재 실제 설정과 버전, 현재 시도의 근거 | 허용 정책, 사용자 목표·요청, 현재 제어 단계, 최신 버전 및 취소·명령 대기 상태 |
| 반복 오류·효과 판단 | 두 사례는 서로 다른 세션의 개별 합성 시도 | 동일 세션·곡·비교 가능한 조건의 시도 이력, 실제 적용 ACK와 다음 시도 연결 |
| 음 길이·물리 상태 판단 | duration_mae_ms는 null, PRESS_RELEASE_NOT_DEFINED; contact_verified=false | 음 길이용 press/release 정의와 표본; 물리 접촉·피로·근력 등은 이 자료로 추정 불가 |

Clean: 10/10 일치, 타이밍 MAE 0ms. Mixed: 평가 가능한 9개 중 7개 일치,
잘못된 음표·누락·추가·관측 불가 각각 1개, 타이밍 표본 7개에서 MAE 약 49.29ms.
Mixed quality에는 18,000–18,400ms 관측 공백과 유효 관측 11,600ms가 있다.
관측 불가 음표를 실제 누락으로 합산하지 않고, null을 0으로 치환하지 않는다.

예제의 LiveControlState와 정책 수치는 오프라인 시험 전용이다.
스냅샷에서 실제 실행 중인 단계·보정 유효성·사용자 동의를 알아낼 수 없으므로 운영 시 추정해서 채우면 안 된다.
원본 JSONL을 개입 이력으로 전달하지 않는다. 실시간 카메라→B3 생성, 실제 모델 어댑터,
운영 저장소·제어 상태 전달과 B5 전송은 기존 통합 범위로 남는다.
