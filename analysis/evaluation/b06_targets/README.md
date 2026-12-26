# B-06 관측 품질과 사전 목표 평가

## 결론

원본 Mixed의 세 조건은 모두 변환된다. 사전 선언 원본과 후속 연주를 복원하지 않았다. [원본 준비 상태](../b04_b05_mixed/phase1_mixed.json)는 applied_evidence_pending이며 요청과 비교 결과가 null이다. [B-07 재실행](../b04_b05_mixed/b07_external.json)에서도 적용 사실만 확인하고 개입 효과는 미측정으로 유지한다.

실제 적용 설정 참조, 선언 참조, 사전 선언 원본, 시험용 시도 ID, 후속 연주 부재, 후속 Snapshot 참조, 실행 하네스 정보가 남은 7개 차단 사유다. 실행 하네스 정보는 인계 자료의 필수 산출물이 아니다.

## 범위와 계산

[사전 선언 및 판정](../../src/pthoven_analysis/intervention.py) · [목표 구간 표본](../../src/pthoven_analysis/review_targets.py) · [B-06](../../src/pthoven_analysis/b06.py)

PredeclaredReview.target_range는 악보 기준 양끝 포함, 0부터 시작하는 CommonNoteRange다. 관측 조건이 있으면 반드시 선언해야 한다. 연습 범위 변경 명령이면 전달된 설정 범위와 일치해야 하고 그 외에는 적용 설정 안의 하위 범위도 허용한다. 기존 target_range 없는 수행 전용 선언은 공통 표본 경로를 유지한다. 이때 후속 unknown이 있거나 일치율 공통 분모가 후속 평가 가능 수와 다르면 절대 일치율 목표를 보류한다. 신규 절대 목표는 항상 범위를 명시한다.

- S-16은 기존대로 공통 악보에서 양쪽이 모두 평가 가능한 음표만 비교한다. 타이밍은 양쪽 유효 타이밍 표본의 교집합이다. 최소 표본·제외율·비교 차단 정책은 변경하지 않았다.
- 후속 목표는 선언한 범위의 B-03 정렬 쌍과 유효 타이밍 표본을 읽는다. 전체 시도 지표나 공통 표본으로 부분 구간을 대신하지 않는다. 추가 입력은 기대 음표 수를 늘리지 않는다. 대상 인덱스가 없거나 중복되면 근거 부족으로 판정을 보류한다.
- 대상 N개에서 M은 일치, W는 음정 오류, L은 누락, U는 관측 불가, E=M+W+L이다. N=E+U이고 T는 유효한 후속 타이밍 표본 수다.

| 구분 | 지표 | 계산 | 허용 연산 및 임계값 |
|---|---|---|---|
| 관측 | evaluable_note_count | E | after_at_least, 0~N 정수 |
| 관측 | unknown_note_count | U | after_at_most, 0~N 정수 |
| 수행 | matched_note_ratio | M/E | after_at_least, after_at_most, min_improvement, max_degradation. 0~1 |
| 수행 | timing_mae_ms | 절대 타이밍 오차 합/T | 같은 네 연산. 0 이상의 유한한 ms |

관측 건수는 나누지 않으며 denominator에는 전체 대상 N을 기록한다. 관측 불가도 U 집계에 포함된다. 절대 수행 목표는 각각 E와 T를 분모로 쓰고 분모가 0이면 값은 null이다. 상대 연산은 S-16에서 지원되는 공통 표본의 변화량만 쓴다. 일치율 개선량은 후속−기준, MAE 개선량은 기준−후속이다. min_improvement는 개선량의 하한, max_degradation은 max(0, −개선량)의 상한이다. 전후 타이밍 비교가 없더라도 명시한 후속 절대 MAE 목표는 후속 표본만으로 판단한다.

1. 적용 근거·선언 연결·상태 버전을 확인하고 관측 조건을 먼저 계산한다. 필수 품질 조건이 실패하면 해당 조건에는 not_met, 전체 관측에는 insufficient를 기록한다.
2. 보수적 완전 관측 정책을 적용한다. 목표에 unknown이 하나라도 있으면 조건을 완화했더라도 수행값은 null, 판정은 unavailable이다. 이때 유효 수와 제외 수는 남긴다. 품질 조건만 통과해도 수행 성공으로 처리하지 않는다.
3. 평가 가능한 필수 수행 조건 중 실패가 있으면 not_met, 실패 없이 미측정이 있거나 필수 수행 조건이 없으면 unavailable, 모두 통과하면 met이다. 개별 선택 조건의 실패는 전체 실패로 집계하지 않는다.
4. 각 CriterionResult에 category, scope, note_range, denominator, excluded_count, exclusion_reasons, reason_codes, evidence_refs를 남긴다. CriterionEvaluation.target_samples에는 선언 구간의 원시 집계를 보존한다.

## 연결 및 보고

- [변환기](../../src/pthoven_analysis/intervention_adapter.py)에서 계수 조건도 동일한 ReviewCriterion 검증을 통과해야 한다. [준비 상태](../../src/pthoven_analysis/reassessment_readiness.py)에서 선언 누락, 변경, 범위 충돌, 변환 불가를 차단한다. 계획 목록만으로 사전 선언을 만들지 않는다.
- run_b06 호출 방식은 그대로다. B06Result.target_review는 선언 구간이 있을 때만 채운다. S-16 비교가 불가능해도 후속 절대 목표 결과를 별도로 남길 수 있다. 이때 intervention_comparison은 null, S-17은 생략, reassessment-event.v1은 deferred다. 비교 가능 여부와 절대 목표 판정은 별개다.
- B-07은 두 practice_snapshot 참조와 함께 evidence_kind="target_review", evidence_ref=비교 ID, attempt_ids=(기준 시도 ID, 후속 시도 ID)를 명시하고 comparison_store를 전달한다. [목표 검증](../../src/pthoven_analysis/report_targets.py)은 S-18과 S-19에서 저장된 선언·개입 근거와 B-03 원본을 다시 대조한다. 목표 주장만으로 별도 비교 수치나 명령 적용 주장을 승인하지 않는다. 이 참조는 SE 오프라인 조회기 없이도 사용할 수 있다.
- 구버전 JSON에 없는 필드는 기본값을 허용한다. 기존 엄격한 구버전 소비자가 확장 B06Result를 직접 읽는 경우 스키마 배포 순서와 버전 협의가 필요하다. 기존 Snapshot과 사건의 필드 구조는 유지했다.

## 독립 합성 검증

[테스트](../../tests/test_target_review.py)는 DH 합성 악보의 5~6번째 음표를 사용한다. 원본 Mixed의 시도와 연결하지 않는다. 기준 구간은 음정 오류 1개와 누락 1개로 일치율 0/2, 유효 타이밍 표본 0개다. 목표는 E ≥ 2, U ≤ 0, 일치율 ≥ 1이다. 한 음표만 남는 반례를 위해 이 테스트에서만 S-16 최소 음표를 1개, 최대 제외율을 0.5로 설정했다.

| 결과 JSON | E | U | 공통 후속 일치율 | 목표 수행값 | 목표 판정 | 비교 사건 |
|---|---:|---:|---|---|---|---|
| [모두 일치](synthetic/both.json) | 2 | 0 | 2/2 | 1 | met | ready |
| [하나 오류](synthetic/one_wrong.json) | 2 | 0 | 1/2 | 0.5 | not_met | ready |
| [하나 관측 불가](synthetic/one_unknown.json) | 1 | 1 | 1/1 | null | unavailable | deferred |
| [모두 관측 불가](synthetic/both_unknown.json) | 0 | 2 | null | null | unavailable | deferred |

다른 반례에서 기준 6번째만 관측 불가, 후속 6번째만 오류로 설정했다. 공통 1/1과 후속 전체 5/6이 모두 목표 구간 1/2과 다르며 실제 판정은 미충족이다. 기준 타이밍이 없는 별도 테스트에서 후속 MAE는 30ms, 전후 MAE 개선량은 미측정이다. 선언 변경·누락, 잘못된 연산과 임계값, 저장 결과 변조, 관측 조건만 있는 경우도 검사한다.

## 재현

저장소 루트에서 PowerShell로 실행한다. 원본 재실행은 아래 첫 두 Python 명령에서만 로컬 인계 폴더를 사용한다.

```powershell
Set-Location analysis
$python = "$HOME/anaconda3/envs/pthoven/python.exe"
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
$dir = (Resolve-Path "$HOME/Documents/*/b04_b05_mixed/b04_b05_mixed").Path
& $python evaluation/b04_b05_mixed/phase1.py $dir
& $python evaluation/b04_b05_mixed/b07_external.py $dir
$env:B06_TARGET_OUTPUT = "evaluation/b06_targets/synthetic"
& $python -m pytest -q -p no:cacheprovider --basetemp=build/targets-$PID tests/test_target_review.py
Remove-Item Env:B06_TARGET_OUTPUT
& $python -m pytest -q -p no:cacheprovider --basetemp=build/all-$PID
```

신규 25개와 기존 871개를 포함해 전체 896개가 통과했다. 이전 미지원 조건 테스트는 선언에 품질 기준이 빠진 경우의 불일치 차단을 검사하도록 갱신했다.

## 남은 협의

SE와 실제 설정 ID, 명령 발행 전 선언의 범위·시각·버전 및 변경 불가 저장, 후속 시도 연결, 조회 권한을 합의해야 한다. 직접 run_b06에 제공한 선언은 신뢰된 입력으로 취급한다. 현재 저장된 제출본과 계산의 일관성은 검증하지만 독립 저장소의 당시 원문까지 보증하지 않는다. 완전 관측 정책과 최소 표본, 구버전 소비자 지원을 확정하고 실제 연주로 별도 통합 검증해야 한다.
