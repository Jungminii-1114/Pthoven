# B-03 손별·템포 결과의 B-06 및 B-07 연동

## 실행 결과

- [Clean 보고서](clean.md) · [JSON](clean.json) — 원본 합성 세션. 목표 및 추정 60 BPM, 9/9, 정확도와 안정성 각 100%.
- [Mixed 보고서](mixed.md) · [JSON](mixed.json) — 별도 원본 합성 세션. 목표 60, 추정 60.4027 BPM, 상대 오차 0.6711%, 정확도 99.3289%, CV 0.175783, 안정성 82.4217%. 3/9개 간격으로만 계산한 제한값이다. 유효 IOI 880, 1240, 860ms와 합계 3박으로 180000/2980 BPM을 얻었다.
- 두 원본은 손 배정·입력 손·손별 품질을 제공하지 않는다. 손별 평가 원본 부재를 명시하여 둘 다 partially_supported다. 별도 손 합성 예제는 읽지 않는다. 원본에 후속 시도나 사전 선언을 생성하지 않는다.
- [독립 합성 보고서](synthetic/report.md) · [실제 B-06·B-07 결과](synthetic/evaluation.json) — DH 테스트 전용 세션이다. verified 판정의 55개 주장 중 신규 비교는 13개다. 명령의 실제 적용이나 인과 효과를 입증하는 실험이 아니다.

## 데이터 계약과 신뢰 범위

[연결부](../../src/pthoven_analysis/evaluation_links.py)와 [보고서 문장](../../src/pthoven_analysis/report_evaluations.py)을 추가했다. 기존 B-03, HandEvaluationStore, TempoEvaluationStore와 산식은 변경하지 않았다.

```python
from pthoven_analysis.evaluation_links import EvaluationSources

sources = EvaluationSources(read_request=lookup_b03_request, hands=hands, tempo=tempo)
comparison = run_b06(req6, ctx6, practice, state_reader, comparison_store,
                     evaluation_sources=sources)
report = run_b07(req7, ctx7, practice, report_store, state_reader, comparison_store,
                 external_reader=external_reader, evaluation_sources=sources)
```

- lookup_b03_request(session_id, snapshot_id)는 권한이 있는 B03Request 또는 None을 반환한다. Snapshot에 보관되지 않는 악보 박 위치, 타건 평가 창, 가상 입력 원본이 필요하다. 조회할 수 없으면 B03_REQUEST_MISSING으로 보류한다. 두 평가 저장소는 기존 get_by_snapshot(snapshot_id, session_id=...)를 사용한다.
- 연주, 설정, 시도, 정렬, 품질 및 근거 연결을 확인한 뒤 저장된 손 입력 또는 템포 정책과 B-03 요청으로 기존 평가 API를 재실행한다. 저장된 음표·간격과 집계가 모두 일치해야 사용한다. 세션이 다르거나 악보 버전·공통 악보 내용·박자표·평가 정책이 다르면 비교를 차단한다. 손 배정·품질·식별 정책과 템포 정책은 각각 검증한다. 한쪽 평가 종류의 결손은 다른 종류를 자동 차단하지 않는다.
- run_b06 및 run_b06_if_ready의 선택 입력을 사용하면 B06Result.evaluation_comparison에 evaluation-comparison.v1이 붙는다. 미사용 시 이 키를 직렬화하지 않는다. ComparisonStore에 확장 결과를 포함해 저장한다. 기존 비교 ID로 다른 내용의 확장 결과를 덮어쓰지 않는다. 엄격한 구버전 판독기에는 확장 JSON을 전달하지 않고 별도 저장 경로나 버전 협의를 사용한다.
- 기존 S-16·S-17 수치, 재평가 기준, B-04 사건과 자동 동작은 변경하지 않는다. 목표 BPM과 연습 범위 등 변경 조건은 별도 보존한다. S-16 비교 불가 또는 보정·기하 변경 시 보수적으로 신규 수치도 보류한다.
- B07Result와 VerifiedReport v1은 유지한다. EvidenceBundle의 practice_snapshot과 함께 hand_evaluation / tempo_evaluation은 해당 Snapshot ID와 단일 시도, evaluation_comparison은 비교 ID와 전후 시도 둘을 명시한다. 비교에는 두 practice_snapshot이 필요하다. 이 근거 종류들은 확장된 B-07 판독기가 필요하다.
- S-18과 S-19가 원본을 새로 조회하고 비교 시 S-16과 신규 산식을 재실행한다. 원본 해시·표본·결과 및 주장이 일치해야 승인한다. 저장된 입력 자체의 출처, 실제 손 추적 정확도, 카메라 성능 또는 원본 발급 권한은 이 검증으로 보증하지 않는다.

## 산정 방식

같은 곡·음표 인덱스·ID와 동일한 담당 손을 확인한 뒤 지표별 제외 목록의 합집합을 뺀다. 각 시도의 해당 표본으로 compute_hand_metrics를 호출한다. 연습 전체 집계 차이는 사용하지 않는다. 각 결과의 eligible은 공통 담당 음표 또는 간격 수, denominator는 공통 유효 수다. sample_ids, reasons, before, after, delta(후속−기준)를 함께 저장한다.

| 지표 | 양쪽 모두 필요한 근거 | 계산 |
|---|---|---|
| 음정 정확도 | 담당 손별 음정 결과 | 일치 수 / 평가 가능 수 |
| 지정 손 준수율 | 정렬 입력 및 손 식별 | 지정 손 일치 수 / 식별 입력 수 |
| StrictHandAccuracy | 엄격 판정 확정 | 음정과 손 동시 일치 수 / 확정 수. 확정 누락과 음정 오류는 실패 |
| 타이밍 MAE | 음정 일치와 유효 시간 | 절대 오차 합 / 유효 시간 수 |

손별 단일 평가 가능 비율은 기존 B-03 평가 가능 수 / 관측 여부 판별 가능 수다. 비교는 ComparisonPolicy의 최소 음표·시간 표본 및 최대 제외율을 해당 손별 분모에 적용한다. 미달 시 양쪽 값과 변화량은 null이다.

템포 비교는 양 끝 음표 그룹 ID와 악보상 4분음표 거리가 같은 간격을 연결한다. 한쪽에서 제외된 간격은 반대쪽에서도 제외한 후 compute_tempo_metrics를 호출한다. 이때 원본은 바꾸지 않으며 앞뒤 간격을 연결하지 않는다.

- 추정 BPM = 60000 × 유효 박 거리 합 / 관측 IOI 합(ms)
- 상대 오차 = |추정 BPM − 목표 BPM| / 목표 BPM
- 정확도 = max(0, 1 − accuracy_penalty × 상대 오차)
- 정규화 IOI = 관측 IOI / 해당 시도의 기대 IOI
- CV = 정규화 IOI 모집단 표준편차 / 평균
- 안정성 = max(0, 1 − stability_penalty × CV)

기본 정책은 BPM 2개, 안정성 3개, 권장 5개 간격이다. 각 시도의 목표 BPM을 사용하므로 목표 변경 시 조건 변경을 표시한다. 비율 변화는 JSON에 0~1 단위의 차이, 화면에 %p로 표시한다.

## 합성 검증

신규 16개를 포함해 analysis 전체 912개가 통과했다. 확장 전후 S-16, S-17과 재평가 사건의 동등성, 악보·손 배정·정책·참조 불일치, 짧은 간격, 비교값 변조 및 S-18 이후 원본 변경을 검사했다. 기존 B-07 외부 근거 Mixed 실행 결과 JSON의 재실행 전후 SHA-256도 일치했다.

테스트 입력의 기준 범위는 인덱스 0~7, 후속은 1~7이다. 목표는 60→75 BPM이다. 손별 분모 차이를 드러내기 위해 테스트에서만 최소 음표와 타이밍 표본을 1로 두고 최대 제외율을 1로 설정했다. 별도 최소 2개 테스트에서는 왼손 타이밍 변화가 미측정이다.

| 공통 표본 | 기준 → 후속 | 유효 수 |
|---|---|---|
| 왼손 음정 / 준수 / 엄격 / 타이밍 | 50→100%, 100→100%, 50→100%, 0→0ms | 2 / 2 / 2 / 1 |
| 오른손 음정 / 준수 / 엄격 / 타이밍 | 75→100%, 50→100%, 33.33→100%, 0→0ms | 4 / 2 / 3 / 3 |
| 템포 | 추정 60→75, 상대 오차 0→0%, 정확도 100→100%, CV 0.08165→0, 안정성 91.84→100% | 3/6 |

공통 간격은 n1→n2, n2→n3, n5→n6이다. 기준 IOI는 1100, 900, 1000ms이고 후속은 각 800ms다. 기준 전체 안정성 92.93%와 공통 간격 안정성 91.84%가 다르다. 왼손 전체 타이밍 33.33→0ms도 공통 표본에서는 0→0ms다. 이 두 차이가 전체 집계 단순 비교를 피하는 이유다.

## 재현

저장소 루트의 PowerShell에서 실행한다. [원본 실행기](original.py)는 기존 B-03 fixture와 examples/outputs의 연습 저장소, examples/tempo_outputs를 읽는다. [독립 합성 테스트](../../tests/test_evaluation_links.py)는 임시 저장소에서 실제 B-03, B-06, B-07을 호출한다.

```powershell
Set-Location analysis
$python = "$HOME/anaconda3/envs/pthoven/python.exe"
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
& $python evaluation/b06_evaluations/original.py
$env:B06_EVALUATION_OUTPUT = "evaluation/b06_evaluations/synthetic"
& $python -m pytest -q -p no:cacheprovider --basetemp=build/links-$PID tests/test_evaluation_links.py
Remove-Item Env:B06_EVALUATION_OUTPUT
& $python -m pytest -q -p no:cacheprovider --basetemp=build/regression-$PID
```

운영 연동에는 B-03 원본 요청 보존과 세션별 조회 권한, 실제 양손 배정·관측 근거의 버전, 비교 ID 및 저장 스키마 배포 정책과 표본 기준 합의가 남아 있다. 신규 지표를 성공 조건이나 B-04 판단에 연결하지 않았다.
