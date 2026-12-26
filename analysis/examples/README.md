# B-03 합성 자료 기반 실행 및 스냅샷 조회 예제

- 작성일: 2026-12-05
- 개발 브랜치: `DH`
- 관련 모듈: B-03, S-07, S-08
- 주요 소비 모듈: B-04, B-06, B-07

## 1. 목적

B-01/B-02에서 전달한 계약 기반 합성 JSON의 Clean·Mixed 사례를 B-03에 입력하고, 실행 결과인 정렬과 스냅샷을 직렬화한다. B-04 등 소비 모듈은 B-03을 다시 실행할 필요 없이 스냅샷 JSON이나 시험용 JSONL을 사용해 입력 처리 기능을 개발할 수 있다.

## 2. 파일 구성

```text
analysis/examples/
├── README.md
├── run_b03_fixture.py
├── read_snapshot.py
└── outputs/
    ├── clean_alignment.json
    ├── clean_snapshot.json
    ├── mixed_alignment.json
    ├── mixed_snapshot.json
    └── practice_records.jsonl
```

| 파일 | 설명 |
|---|---|
| `run_b03_fixture.py` | 합성 자료 변환, B-03 실행, 결과 저장 및 조회 검증 |
| `read_snapshot.py` | 저장된 스냅샷의 조회 및 데이터 모델 검증 예제 |
| `clean_alignment.json` | 정상 사례의 AlignmentResult |
| `clean_snapshot.json` | 정상 사례의 PracticeSnapshot |
| `mixed_alignment.json` | 오류 및 관측 불가 사례의 AlignmentResult |
| `mixed_snapshot.json` | 오류 및 관측 불가 사례의 PracticeSnapshot |
| `practice_records.jsonl` | 두 합성 사례의 스냅샷·정렬·관측 품질을 담은 시험용 `PracticeStore` 파일 |

## 3. 실행 환경

프로젝트 최상위 디렉터리에서 다음 명령을 실행한다.

```powershell
conda activate pthoven
python -m pip install -e "./analysis[dev]"
```

패키지 요구 사항은 Python 3.10 이상, Pydantic 2.9 이상 3 미만이다. 위 명령의 `dev` 옵션은 pytest 8 이상도 설치한다. `conda activate`는 `pthoven` 환경을 이미 만든 경우에 사용한다.

기존 검증 환경:

- Python 3.10.22
- Pydantic 2.14.4
- pytest 9.2.0

## 4. 입력 자료

입력 자료는 `analysis/tests/fixtures/b03/`에 위치한다.

- `b03-clean.json`
- `b03-mixed.json`
- `pleyel-rondo-m1-4.json`

자료 출처는 `synthetic_contract_fixture`이며, 입력 방식은 `camera_pose`이다.

두 사례는 동일한 악보를 사용하지만 서로 다른 합성 세션으로 구성된다. 실제 개입 전후의 연습 시도를 의미하지 않는다.

## 5. 실행 방법

### 5.1 스냅샷 및 정렬 결과 생성

```powershell
python analysis/examples/run_b03_fixture.py
```

생성 스크립트는 `analysis/examples/outputs/`의 정렬 및 스냅샷 JSON을 다시 쓰고, 같은 디렉터리의 시험용 JSONL을 사용한다.

```mermaid
flowchart TD
    A[합성 JSON 및 악보] --> B[prepare_b03_fixture]
    B --> C[run_b03]
    C --> D[S-07 정렬]
    D --> E[S-08 스냅샷]
    E --> F[PracticeStore]
    E --> G[스냅샷 JSON]
    D --> H[정렬 JSON]
    F --> I[저장 결과 조회 검증]
```

정렬 결과와 스냅샷을 JSON으로 내보내고, 원본 정렬 및 품질 기록을 포함하는 연습 기록을 JSONL에 저장한다.

저장 후 `get_snapshot()`과 `latest_snapshot()`으로 조회한 객체를 각각 B-03이 반환한 스냅샷과 대조한다.

동일 입력 및 동일 결과를 다시 저장하는 경우 기존 기록의 중복 생성을 방지하는 저장소 정책을 적용한다.

### 5.2 스냅샷 조회

```powershell
python analysis/examples/read_snapshot.py
```

조회 스크립트는 내보낸 JSON을 `PracticeSnapshot` 모델로 읽고, 두 조회 함수에서 받은 객체와 비교한다.

## 6. 실행 결과

2026-12-05 로컬 실행에서 두 합성 사례의 생성 및 조회 검증이 통과하였다.

| 지표 | Clean | Mixed |
|---|---:|---:|
| 기대 음표 수 | 10 | 10 |
| 평가 가능 음표 수 | 10 | 9 |
| 평가 제외 음표 수 | 0 | 1 |
| 일치 음표 수 | 10 | 7 |
| 잘못된 음표 수 | 0 | 1 |
| 누락 음표 수 | 0 | 1 |
| 관측 불가 음표 수 | 0 | 1 |
| 추가 가상 입력 수 | 0 | 1 |
| 평가 가능 음표 일치율 | 1.0 | 0.7777777777777778 |
| 타이밍 평균 절대 오차(ms) | 0.0 | 49.285714285714285 |
| 유효 타이밍 표본 수 | 10 | 7 |
| 음 길이 평균 절대 오차 | null | null |

공통 연습 설정:

- exercise_ref: `pleyel-rondo-m1-4@9e33fd3f8116`
- start_index: 0
- end_index: 9
- bpm: 60.0
- hint_level: 1
- config_version: 1
- state_version: 1

Mixed 사례에는 `TRACKING_GAP` 관측 제한 사유가 포함된다.

두 사례 모두 `contact_verified=False`이며 음 길이 평가의 산출 불가 사유는 `PRESS_RELEASE_NOT_DEFINED`이다.

## 7. B-04 개발용 입력 인터페이스

### 7.1 JSONL 저장소에서 특정 스냅샷 조회

```python
from pthoven_analysis.storage import PracticeStore
store = PracticeStore(
    "analysis/examples/outputs/practice_records.jsonl"
)
snapshot = store.get_snapshot(
    "synthetic_contract_fixture:a-b03-synth-mixed:snapshot",
    session_id="s-b03-synth-mixed",
)
if snapshot is None:
    raise RuntimeError("Snapshot not found")
coach_payload = snapshot.model_dump(mode="json")
```

### 7.2 세션별 최신 스냅샷 조회

```python
snapshot = store.latest_snapshot(
    "s-b03-synth-mixed"
)
if snapshot is None:
    raise RuntimeError("Snapshot not found")
```

### 7.3 JSON 파일에서 직접 조회

```python
from pathlib import Path
from pthoven_analysis.contracts import PracticeSnapshot
path = Path(
    "analysis/examples/outputs/mixed_snapshot.json"
)
snapshot = PracticeSnapshot.model_validate_json(
    path.read_text(encoding="utf-8")
)
```

### 7.4 사례별 식별자

| 구분 | Clean | Mixed |
|---|---|---|
| session_id | s-b03-synth-clean | s-b03-synth-mixed |
| attempt_id | a-b03-synth-clean | a-b03-synth-mixed |
| snapshot_id | synthetic_contract_fixture:a-b03-synth-clean:snapshot | synthetic_contract_fixture:a-b03-synth-mixed:snapshot |

## 8. 스냅샷 소비 시 준수 사항

PracticeSnapshot의 스키마 버전은 `practice-snapshot.v1`이다. 현재 예제의 스냅샷은 총 32개 최상위 필드를 포함한다.

소비 모듈은 다음 정보를 보존하여 사용한다.

- 세션, 시도 및 스냅샷 식별자
- 상태 버전 및 실제 연습 설정
- 연습 지표와 분모
- 관측 상태 및 제한 사유
- 산출 불가 지표 및 사유
- 지표별 근거 참조
- 입력 방식 및 자료 출처

스냅샷의 지표를 소비 모듈에서 임의로 재계산하거나 수정하지 않는다.

관측 불가 음표는 실제 연주 누락과 구분한다. 산출 불가 지표의 null 값을 0으로 대체하지 않는다. 가상 입력 관측 결과를 실제 물리적 접촉, 근력, 피로 또는 연주 능력의 증거로 단정하지 않는다.

## 9. 검증 범위 및 제한 사항

검증 범위는 합성 입력 변환, S-07 정렬, S-08 스냅샷 생성, JSON·JSONL 저장 및 재조회까지다. 실제 카메라 입력·검출 성능, 물리적 접촉 정확도, 연주 능력과 코칭 효과, 실제 명령 적용 및 외부 모듈 통합은 별도 검증 범위다.

예제의 실행 상태 조회 함수는 오프라인 시험을 위한 고정 상태를 사용한다. 실제 시스템에서는 상위 하네스의 현재 실행 상태를 조회해야 한다.

B-04의 실제 소비 코드, 공용 저장소 위치, 세션 관리, 상태 버전 전달 및 실행 제어 책임은 팀 통합 회의에서 확정한다.

JSONL 저장소는 단일 공유 인스턴스 기반으로 사용하며 다중 프로세스의 동시 쓰기를 보장하지 않는다.

## 10. 관련 문서

- [B-03 PRD](../../docs/prd/B-03-B-06-B-07/B-03_PRD.md)
- [B-06 PRD](../../docs/prd/B-03-B-06-B-07/B-06_PRD.md)
- [B-07 PRD](../../docs/prd/B-03-B-06-B-07/B-07_PRD.md)
- [공통 인터페이스](../../docs/prd/B-03-B-06-B-07/INTERFACES.md)
- [개발 현황](../../docs/prd/B-03-B-06-B-07/STATUS.md)

## 11. B-07 보고서 실행 예제

`run_b07_example.py`는 기존 B-03 Clean·Mixed 합성 스냅샷으로 B-07의 S-18 보고서 초안 생성과 S-19 검증을 실행한다. 두 사례는 별도 세션의 독립 보고서이며 개입 전후 비교에 사용하지 않는다.

`outputs/clean_snapshot.json`과 `outputs/mixed_snapshot.json`을 `PracticeStore`의 `outputs/practice_records.jsonl`에서 조회한 스냅샷과 대조한다. B-07은 같은 저장소에서 스냅샷에 연결된 원본 기록을 읽는다. 실행 상태 조회에는 저장된 세션과 명령 세대에 맞춘 오프라인 합성 상태를 사용한다.

프로젝트 최상위 디렉터리에서 3절의 패키지 설치 후 실행한다.

```powershell
conda activate pthoven
python analysis/examples/run_b07_example.py
```

실행 시 단계별 진단과 저장 여부가 콘솔에 표시된다. 실행 오류 또는 보고서 데이터 누락은 오류 메시지와 종료 코드로 확인할 수 있다.

| 사례 | JSON | Markdown | HTML | PDF 미리보기 |
|---|---|---|---|---|
| Clean | [JSON](report_outputs/clean_report.json) | [Markdown](report_outputs/clean_report.md) | [HTML](report_outputs/clean_report.html) | [PDF](report_outputs/clean_report.pdf) |
| Mixed | [JSON](report_outputs/mixed_report.json) | [Markdown](report_outputs/mixed_report.md) | [HTML](report_outputs/mixed_report.html) | [PDF](report_outputs/mixed_report.pdf) |

PDF는 HTML 보고서의 화면 구성을 확인하기 위한 미리보기 자료다. GitHub에서 바로 열람할 수 있으며, 접기 및 펼치기 기능을 포함한 전체 화면은 HTML 파일을 내려받아 브라우저에서 확인할 수 있다.

출력은 모두 `analysis/examples/report_outputs/`에 생성된다. JSON에는 반환된 `VerifiedReport`의 전체 계약이 보존된다. GitHub에서는 Markdown 링크를 열어 보고서 본문을 읽을 수 있다. HTML은 로컬 파일을 브라우저에서 열면 되며 서버나 외부 라이브러리가 필요 없다. 두 형식 모두 B-07이 반환한 `rendered_sections`를 표시한다.

[report_records.jsonl](report_outputs/report_records.jsonl)은 B-07 전용 `ReportStore`다. 동일한 입력으로 재실행하면 기존 레코드를 재사용한다.

| 사례 | status | outcome | 검증된 주장 | 제외된 주장 | delivery_state |
|---|---|---|---:|---:|---|
| Clean | `success` | `verified` | 21 | 0 | `not_attempted` |
| Mixed | `success` | `verified` | 22 | 0 | `not_attempted` |

두 사례의 초안 결과는 `draft_ready`였으며, 재실행 시 모두 `IDENTICAL_REPORT_EXISTS`를 반환했다. Mixed 보고서는 관측 불가 음표와 연주 누락을 구분하며, 두 보고서는 음 길이 오차를 산출 불가로 표시한다. 음 일치율은 평가 가능 음표 범위의 합성 관측 지표다.

검증 범위는 저장된 합성 근거의 조회, B-07의 주장 검증, 별도 저장 및 파일 출력이다. 물리적 접촉은 확인되지 않았으며 실제 사용자 전달은 시도하지 않았다. 코칭 추천, 명령 적용, 개입 효과를 확인하려면 실제 B-04/B-05 실행 기록 연동이 필요하다. HTML은 오프라인 개발용 출력 예제다.
