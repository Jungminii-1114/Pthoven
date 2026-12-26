# B-03 고정 BPM 템포 평가 v1

기존 B-03의 요청, 시도 문맥, 성공 결과를 받아 독립적으로 계산한다. Snapshot v1 및 손별 평가 계약에 필드를 추가하지 않는다. 4분음표 기준 고정 BPM과 가상 타건 후보 시각을 사용한다. 실제 카메라 성능과 물리 타건 여부는 검증하지 않았다.

## 실행

analysis 디렉터리에서 프로젝트의 개발 의존성이 설치된 Python으로 실행한다.

```powershell
$env:PYTHONPATH = "src"
python examples/run_tempo_evaluation_example.py
python -m pytest -q tests/test_tempo_metrics.py tests/test_tempo_evaluation.py
python -m pytest -q
```

예제는 원본 Clean/Mixed를 읽어 메모리에서만 시각 또는 관측 구간을 변경하고 사례마다 별도 임시 PracticeStore를 사용한다. 기존 Fixture와 예제는 유지된다. [실행 예제](../../examples/run_tempo_evaluation_example.py)의 prepare_case가 합성 입력 생성기다. 결과는 [tempo_outputs](../../examples/tempo_outputs)에 저장한다.

```python
from pthoven_analysis.tempo_contracts import TempoPolicy
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation
from pthoven_analysis.tempo_storage import TempoEvaluationStore

evaluation = run_tempo_evaluation(request, context, b03_result.data, TempoPolicy())
store = TempoEvaluationStore(tempo_directory)
store.save(evaluation)
saved = store.get_by_snapshot(evaluation.snapshot_ref, session_id=evaluation.session_id)
```

원본 요청의 S-07 재실행 결과와 제공된 정렬이 일치해야 한다. 기존 PracticeRecord 검증을 거친다. Snapshot만으로는 관측 구간과 악보 위치를 확인할 수 없다. 저장소는 세션과 Snapshot별 JSON 하나를 유지한다. 동일 결과 재저장은 False, 충돌은 StorageConflictError다. 정책을 바꾸어 재평가할 때는 별도 디렉터리를 사용한다. 완성된 임시 파일을 하드 링크로 게시하므로 해당 기능을 지원하는 파일시스템이 필요하다. 저장과 조회 시 간격별 산식과 집계값을 다시 검증한다. 원본 대조는 실행 API에서 수행한다.

## 평가 근거

1. 악보의 동일 onset_quarter를 하나의 그룹으로 묶고 모든 인접 그룹 사이에 먼저 간격을 생성한다. 미지원 화음과 연결된 간격은 제외한다. 기존 정렬의 unknown을 복원하지 않는다.
2. 양끝이 matched이고 기존 TimingSample이 있어야 한다. 누락과 음정 오류에 인접한 두 간격은 모두 제외한다. 중간을 건너뛰지 않는다.
3. 기대 시작과 관측 시작 중 이른 시각부터 기대 끝과 관측 끝 중 늦은 시각까지 반개방 구간을 검사한다. 관측 범위가 부족하거나 unknown, extra, deferred 이벤트가 있는 간격은 제외한다. 유효하지 않은 시간 차도 제외한다.
4. intervals에는 음표 및 이벤트 ID, 관측·기대 시각, 원본 IOI, 악보 거리, 근거 참조와 제외 사유를 기록한다. 양끝 시각이 알려진 제외 구간은 관측 간격을 보존하되 구간 BPM과 정규화 비율은 null이다.

## 산식과 초기 정책

유효 간격 i의 4분음표 단위 악보 거리를 q, 기대 IOI를 E, 실제 IOI를 O로 둔다. 시간 단위는 ms이며 emitted_ms 대신 t_ms를 사용한다.

| 지표 | 계산 |
|---|---|
| 구간 BPM, 정규화 IOI | 60000 × q / O, r = O / E |
| 추정 BPM B | 60000 × Σq / ΣO. 분자와 분모에 사용한 총 거리와 시간을 보존 |
| 부호, 절대, 상대 오차 | 목표 BPM A에 대해 B − A, abs(B − A), abs(B − A) / A |
| 정확도 | max(0, 1 − accuracy_penalty × 상대 오차) |
| 평균과 표준편차 | μ = Σr / K, σ = sqrt(Σ(r − μ)² / K). K는 유효 간격 수 |
| CV 및 안정성 | CV = σ / μ, max(0, 1 − stability_penalty × CV) |
| 평가 가능 비율 | K / 전체 기대 간격 수. 전체는 max(0, 그룹 수 − 1) |
| 최대 연속 유효 간격 | 제외 간격마다 길이를 초기화하여 구한 최댓값 |

tempo-policy.v1은 전체 BPM 최소 2개, 표준편차·CV·안정성 최소 3개, 권장 5개다. 평균과 구간 BPM은 1개부터 제공한다. 두 penalty의 초기값은 각각 1이다. 변경 시 새 policy_version을 지정하고 전체 정책을 결과와 함께 보관한다. 정확도와 안정성은 제품 표시용 비율이며 교육적으로 보정된 절대 등급이 아니다.

유효 표본 수는 valid_interval_count로 공통 기록한다. 전체 기대 간격이 없으면 평가 가능 비율도 null이다. 전체 BPM을 추정할 수 없으면 unavailable, 권장 표본 미만이거나 하나라도 제외되면 limited, 그 외에는 available이다. 제한된 수치를 연주 전체로 일반화하지 않는다.

## 합성 검증

[산식 단독 테스트](../../tests/test_tempo_metrics.py)에서는 정렬 없이 고정 800ms 간격 5개가 75 BPM, 정확도 75%, 안정성 100%임을 확인했다. 800, 1200, 900, 1100ms의 네 간격은 60 BPM이며 모집단 CV = sqrt(0.1/4), 안정성 약 84.19%다. 서로 다른 길이의 0.5, 1, 2박을 총 4000ms에 진행하면 52.5 BPM이다.

[기존 B-03 통합 테스트](../../tests/test_tempo_evaluation.py)는 다음 결과를 예제 JSON과 대조한다. 기본 악보는 목표 60 BPM, 10개 음표, 11박이며 1박과 2박 간격이 섞여 있다.

| 사례 | 유효 / 전체 | 최대 연속 | 추정 BPM | 정확도 | 안정성 | 상태 |
|---|---:|---:|---:|---:|---:|---|
| Clean | 9/9 | 9 | 60 | 100% | 100% | available |
| Mixed | 3/9 | 3 | 60.40 | 99.33% | 82.42% | limited |
| 간격 × 0.98 | 9/9 | 9 | 61.22 | 97.96% | 100% | available |
| 간격 × 1.02 | 9/9 | 9 | 58.82 | 98.04% | 100% | available |
| 불규칙 입력 | 9/9 | 9 | 60 | 100% | 89.82% | available |
| 고정 지연 150ms | 9/9 | 9 | 60 | 100% | 100% | available |
| 13500~14000ms 관측 공백 | 8/9 | 5 | 60 | 100% | 100% | limited |
| 간격 × 0.8 | 1/9 | 1 | null | null | null | unavailable |

Mixed의 유효 IOI는 880, 1240, 860ms다. 총 3박 / 2980ms로 60.4027 BPM이며 평균 0.99333, 모집단 표준편차 0.17461, CV 0.17578이다. 마지막 간격은 19750ms의 보류 이벤트로 제외된다. 불규칙 입력 사례는 정규화 비율 0.8, 1.2, 0.9, 1.05 및 1 다섯 개를 사용한다.

75 BPM 합성 입력은 기존 ±250ms 정렬 범위에서 matched 3, wrong 2, missed 5, extra 5로 분류됐다. 첫 간격의 75 BPM만 남는다. 이는 목표 속도에 의존하는 정렬의 제한이다. 실제 카메라 지연 변동, 동시 타건, 루바토, 가변 BPM은 별도 검증이 필요하다.

analysis 전체 테스트 811개 통과. 신규 산식 13개와 통합·저장 15개가 포함된다. 기존 손별 평가, Snapshot 예제, B-06·B-07 회귀 테스트를 포함하며 외부 B-04 실서비스 연동은 검증 범위 밖이다.
