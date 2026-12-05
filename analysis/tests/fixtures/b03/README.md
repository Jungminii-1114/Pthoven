# 프토벤 B-03 합성 입력

정민의 B-02 손가락 판정기와 독립적으로 도현이 **S-07 악보 정렬**과 **S-08 연습 요약**을 개발할 수 있는 입력이다. 악보는 저장소의 플레옐 「론도」 첫 4마디를 그대로 사용했다. 타건 이벤트, 시각, 관측 품질은 두 시나리오에 맞춰 생성했다. 모든 시행은 `evidence_type: synthetic_contract_fixture`와 `contact_verified: false`로 표시한다.

## 파일

| 파일 | 용도 |
| --- | --- |
| [`b03-clean.json`](b03-clean.json) | 기대 음 10개에 같은 음이 정확한 시각에 한 번씩 들어오는 기준 샘플 |
| [`b03-mixed.json`](b03-mixed.json) | 빠른 입력·늦은 입력·오음·누락·추가 입력·건반 경계 보류·추적 공백을 담은 샘플 |
| [`expected-checks.json`](expected-checks.json) | 예상 음표-이벤트 매칭, 제외 대상, S-07 결과 및 S-08 지표를 비교할 검증값 |
| [`pleyel-rondo-m1-4.json`](pleyel-rondo-m1-4.json) | 저장소에서 복사한 원본 곡 차트. Mutopia 출처와 Public Domain 표기 포함 |

## 어느 필드를 소비할까

`b03-clean.json`과 `b03-mixed.json`은 각각 하나의 연습 시도다. 상위 묶음인 `pthoven-b03-fixture.v1`은 오프라인 전달용이다.

| 키 | 소비 용도 |
| --- | --- |
| `attempt_context` | 시도·세션·시계 ID, 곡 ID와 `practice_version_id`, 시도 시간 범위와 버전 |
| `exercise_excerpt` | `notes`의 기대 MIDI 음과 시작 시각, 마디 ID, 실제 템포 60 BPM |
| `virtual_input_batch.events` | S-06 매핑과 ACK 처리로 만든 `virtual-input.v1` 최종 이벤트. 현재 B-02 이벤트 키를 그대로 썼으며 `attempt_id`는 묶음과 시도 컨텍스트에서 가져온다. |
| `quality_assessment` | `usable_intervals`와 `unknown_intervals`를 포함한 시도 단위 품질. 품질 타임라인을 생성한 후 연속 구간을 합쳤다. |
| `actual_config` | S-08이 연습 요약에 기록할 시도 설정 |

기대 음과 입력은 같은 시도의 동일한 `clock_id`에서 비교한다. `t_ms`는 복귀 후보 시각이고 `emitted_ms`는 출력 확인 시각이다. 예제에는 차이를 45ms로 넣었으므로 정렬은 `t_ms`로, 출력 지연을 확인할 때는 `emitted_ms - t_ms`로 계산한다. 시간 구간은 `[start_ms, end_ms)`, 음표 인덱스는 양끝을 포함한다.

현재 제품 세션은 `exercise_ref`로 `builtin-ceg.v1`을 사용하며, 이 묶음은 오프라인에서 플레옐 곡 ID와 버전을 연결한다. 제품 통합 때 웹의 곡 참조와 B-02의 최종 이벤트·품질을 같은 시도에 조인해야 한다. 가이드의 `pthoven-guide-run.v1`은 기대 시각을 참조하는 자료다. 이번 입력의 최종 이벤트는 실제 B-02의 매핑·ACK 함수로 생성했다.

## 검증 순서

1. 먼저 `b03-clean.json`으로 기대 음 10개와 입력 10개가 시각·음높이로 한 번씩 일치하는지 확인한다.
2. `b03-mixed.json`으로 아래 결과를 재현한다. `expected-checks.json`에서 개별 음표와 이벤트 ID도 확인할 수 있다.
3. S-08은 평가 가능 9개 중 일치 7개로 `matched_note_ratio = 7/9`를 산출한다. 일치한 음의 타이밍 절대 오차 평균은 약 **49.29ms**다. 입력에 눌림 지속 시간이 없으므로 `duration_mae_ms`는 `null`이다.

| 혼합 시나리오 | 기대 판정 |
| --- | --- |
| `n002` 음이 100ms 빠름, `n003` 음이 140ms 늦음 | 음높이는 일치. 부호 있는 시각 차이를 보존 |
| `n005` E4에 G4가 입력됨 | `wrong` 1개 |
| `n006`의 기대 시각에는 관측이 유효하지만 입력이 없음 | `missed` 1개 |
| `n008`의 기대 시각 18,000ms가 추적 공백 `[18000, 18400)`에 들어감 | `unknown` 1개, 평가 분모에서 제외 |
| 14,350ms의 G4 | `extra` 1개 |
| 19,750ms의 건반 경계 이벤트 | `withheld`, `midi_note=null`, `quality_flags=["KEY_BOUNDARY"]`. 음표 매칭에서 제외 |

이 검증값은 **예제용 매칭 범위 ±250ms, 시계 보정 0ms, 같은 슬롯의 다른 음을 오음으로 처리**하는 가정에서 계산했다. 팀의 제품 정책을 정하면 해당 정책의 기대값으로 별도 검증한다. 라이브 검출 성능은 같은 계약의 실제 촬영 기록과 개별 동작 시각을 확보한 뒤 평가한다.

[S-07 악보 정렬](https://github.com/Jungminii-1114/Pthoven/blob/master/docs/plan/03-small-nodes/S-07.md) · [S-08 연습 요약](https://github.com/Jungminii-1114/Pthoven/blob/master/docs/plan/03-small-nodes/S-08.md) · [공통 데이터 계약](https://github.com/Jungminii-1114/Pthoven/blob/master/docs/plan/05-contracts/data-models.md)
