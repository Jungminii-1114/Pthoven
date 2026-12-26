# B-07 외부 근거 조회 및 검증

[생성 보고서와 S-19 판정](B07_MIXED_REPORT.md) · [요청 및 결과 JSON](b07_external.json) · [ReportStore 원본 레코드](b07_external.jsonl) · [재현 스크립트](b07_external.py)

## 실행 방법

저장소 루트에서 PowerShell로 실행한다. 인계 폴더가 다른 위치에 있다면 $dir만 변경한다.

```powershell
Set-Location analysis
$python = "$HOME/anaconda3/envs/pthoven/python.exe"
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
$dir = (Resolve-Path "$HOME/Documents/*/b04_b05_mixed/b04_b05_mixed").Path
& $python evaluation/b04_b05_mixed/b07_external.py $dir
& $python -m pytest -q -p no:cacheprovider --basetemp=build/external-$PID tests/test_report_external.py
& $python -m pytest -q -p no:cacheprovider --basetemp=build/regression-$PID
```

스크립트는 기존 examples/outputs/practice_records.jsonl에서 기준 연주를 읽는다. 임시 ReportStore에서 저장, 재조회, 외부 주장 재검증, 동일 요청 재시도를 확인한 후 위 결과 파일만 출력한다. 기존 Mixed 보고서와 다른 보고서 ID를 사용한다. 보고서 생성은 전달 확인을 의미하지 않는다.

## 조회 계약

[report_external.py](../../src/pthoven_analysis/report_external.py)의 ExternalEvidenceReader.read(reference)는 요청한 ReportEvidenceReference에 해당하는 최신 JSON 객체를 반환한다. 부재 시 None, 충돌 시 ValueError, 저장소 접근 실패 시 OSError를 사용한다. OfflineEvidenceReader는 허용된 파일명만 읽는다. 현재 오프라인 작업은 신뢰할 수 있는 로컬 폴더를 전제로 한다. 실제 조회기는 읽기 전에 사용자 권한과 세션 범위를 확인해야 한다.

| evidence_kind | evidence_ref | 대조할 원본 |
|---|---|---|
| practice_snapshot | snapshot_id | DH PracticeStore의 Snapshot, 정렬, 품질 |
| coach_plan | decision_id | 제안 ID와 근거 목록, 구조화된 주장 |
| validated_plan | validation_id | plan_ref, 선택 변경, 버전과 범위 |
| command_ticket | command_id | 발행 명령, 기대 버전과 시계 |
| application_ack | command_id | 동일 명령의 원본 ACK |
| intervention_record | intervention_id | command_ref, S-15 상태와 결과 |
| evidence_index | 기준 snapshot_id | 계획이 참조하는 당시 조회 결과 |
| execution_context | 기준 snapshot_id | 기준 설정과 실행 상태, 시계 및 후속 자료 유무 |

외부 참조에는 기준 session_id와 단일 기준 attempt_ids를 지정한다. 서로 다른 자료 종류가 같은 키를 써도 원본 ID를 새로 발급하지 않는다. 특히 ACK의 command_id와 인덱스의 snapshot_id는 조회 키다. 한 번에 한 개입을 처리하며 모호한 범위는 보류한다. 시험용 다음 시도 ID를 보고 범위에 넣지 않는다.

```python
from pathlib import Path
from pthoven_analysis.b07 import run_b07
from pthoven_analysis.report_external import OfflineEvidenceReader
from pthoven_analysis.report_verification import recheck_external_claims

reader = OfflineEvidenceReader(Path(directory))
result = run_b07(request, context, practice_store, report_store, read_state,
                 external_reader=reader)
saved = report_store.get_report(request.composition.report_request.report_id,
                                session_id=context.session_id)
findings = recheck_external_claims(saved, request.composition, practice_store, reader)
```

[기존 B-07 진입점](../../src/pthoven_analysis/b07.py)의 마지막 선택 인자가 조회기다. 조회기를 생략하면 기존 근거 미연결 동작을 유지한다. [참조 종류](../../src/pthoven_analysis/report_contracts.py)를 추가하고 [조립](../../src/pthoven_analysis/report_evidence.py) 내부에 외부 주장 후보를 둔다. 기존 VerifiedReport v1 및 ReportStore 형식은 변경하지 않았다.

## 근거 판정

- [S-18](../../src/pthoven_analysis/report.py)에서 명시적으로 요청한 근거만 읽는다. 기준 연주와 선택한 계획·검증·명령·실행 컨텍스트의 연결이 맞아야 발행을 표시한다. 선택 이유는 구조화된 계획과 EvidenceIndex의 값·단위·범위, B-03 원본 정렬 쌍과 품질 구간에서 확인한 사실로 작성한다. 자유 문장과 가설은 인용하지 않는다. 과거 시도 조회 건수는 반환 목록 길이까지만 대조한다.
- 적용 여부는 Phase 1 변환기와 준비 상태 API에서 확인한다. ACK와 S-15가 일치하면 적용 또는 거절을 표시한다. 적용된 설정 참조와 사전 선언이 없어도 적용 사실은 표시할 수 있다. 근거가 없거나 충돌하면 해당 주장을 보류한다. B-06 비교는 실행하지 않는다. 별도로 요청한 B-06 비교 결과는 기존 경로를 따른다.
- [S-19](../../src/pthoven_analysis/report_verification.py)는 새로 읽은 원본에서 재구성한 후보와 초안의 ID, 문장, 범위, 참조 등 전체 필드를 비교한다. 외부 주장 ID에 관련 JSON의 정렬된 직렬화 SHA-256을 포함해 인용하지 않은 필드의 변경도 검출한다. 원본 진위나 서명은 보증하지 않는다. 해당 주장은 보류하며 필수 제한 설명까지 바뀐 경우 기존 안전 규칙에 따라 보고서 전체가 보류될 수 있다.
- 이후 원본 변경은 자동 감시하지 않는다. 저장된 보고서와 당시 요청을 recheck_external_claims에 넣어 당시 승인된 외부 주장만 다시 검사한다. 새 판단은 저장된 보고서를 덮어쓰지 않는다.

## 검증 결과

원본 인계 자료는 합성 연주와 오프라인 클라이언트 실행 기록이다. 기존 DH Mixed 기록을 바탕으로 실제 run_b07에서 draft_ready와 verified를 확인했다. 총 25개 주장이 supported이고 보류는 0개다. 외부 주장 4개의 저장 후 재검증까지 통과했다. 동일 요청 재시도는 중복 저장 없이 같은 보고서를 반환했다.

| 외부 주장 | 확인 내용 |
|---|---|
| focus | 4개 인덱스 항목, 계획의 구조화된 주장 11개와 B-03 기록 대조. 5번째 E4 대신 G4, 6번째 D4 누락 |
| issued | 같은 결정과 제안을 가리키는 명령 발행 |
| applied | 60 BPM과 힌트 1 유지, 1~10번째에서 5~6번째로 변경, v1→v2 |
| readiness | applied_evidence_pending. [품질 조건 지원](../b06_targets/README.md) 이후 설정 및 선언 참조, 후속 기록 등 7개 사유가 남아 있다. 개입 효과 null |

[독립 합성 테스트](../../tests/test_report_external.py) 27개와 기존 844개를 포함한 analysis 전체 871개가 통과했다. 거절 시 기존 설정이 ACK에 남아 있는 경우, 적용 대기, 누락, 다른 세션과 명령, 시계·값 충돌, 계획과 인덱스의 동시 오기, 원본 정렬 변조, S-18 이후 ACK 변경, 저장 이후 미인용 필드 변경 등을 검증했다. 원본 인계 실행은 별도로 수행했다.

## 운영 연동 전 협의

1. 외부 저장소에서 세션·시도·결정·명령·개입별 권한, 원본 ACK 및 probe 이력의 우선순위와 보관 기간을 합의한다.
2. 단일 시점의 불변 원본 묶음, 리비전과 조회 API, EvidenceIndex의 원본 보존 및 보고서 요청 보관 방식을 정한다. 파일별 조회는 여러 파일의 동시 갱신을 원자적으로 보장하지 않는다.
3. 한 구간의 관측 가능한 오류를 다루는 현재 설명 범위를 다중 구간·다중 개입·다른 코칭 유형으로 확장할 때 별도 근거 규칙을 정의한다.
4. 설정과 사전 선언의 영속 참조, 후속 연주와 비교 정책을 실제로 연결한 후 재평가한다. B-06 품질 조건, 손별·템포 지표, Vision과 공통 저장소 구현은 이번 범위에서 제외했다.
