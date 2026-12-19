# TapNet 실험 가이드

오른손 엄지·약지의 타건 시도를 영상 랜드마크의 시간 변화로 분류합니다. 현재 적용 범위는 **오프라인 실험**입니다. 입력은 MediaPipe 21점과 프레임 시각입니다. JPEG는 사람이 라벨을 검토하는 데 사용합니다. 소리·MIDI 정답·곡 정보·기존 판정 점수는 모델 입력에 들어가지 않습니다.

## 1. 준비

저장소 루트에서 아래 명령을 실행합니다. Python 3.10과 PyTorch 2.10 CPU로 검증했습니다. 일반 Tap Lab에는 torch가 필요 없습니다.

```bash
cd demo_test/python_tap
python3.10 -m venv .venv-tapnet
source .venv-tapnet/bin/activate
python -m pip install -e '.[tapnet]'
python -m unittest discover -s tests -p test_tapnet.py
```

이미 torch와 NumPy가 설치된 환경에서는 설치 대신 같은 폴더에서 `export PYTHONPATH="$PWD/src"`를 설정해 실행할 수 있습니다. 테스트의 임시 합성 기록은 종료 시 삭제됩니다.

## 2. 실측 수집과 검토

1. [Tap Lab 수집 방법](../../experiment_web/README.md)대로 8768 서버를 엽니다. 오른손을 선택하고 사람·세션·배치 ID를 입력합니다. 세션을 새로 시작하면 새 ID를 주고, 카메라가 움직이면 배치도 바꿉니다. 연속 촬영 조각은 같은 세션으로 묶습니다.
2. [Tap Lab](http://127.0.0.1:8768/tap-lab.html)의 **RGB + 좌표 수집 · 12초**로 엄지와 약지를 각각 기록합니다. 정지, 공중 탭, 이웃 손가락만 움직임, 손 전체 이동도 별도 시나리오로 수집합니다. 자세 보정 성공은 필수 조건이 아닙니다.
3. [Label Lab](http://127.0.0.1:8768/label-lab.html)에서 검토자 ID를 정합니다. 한 동작당 손끝이 내려와 멈추는 한 프레임 또는 짧은 구간을 `tap_attempt`로 표시합니다. 명확히 아무 타건도 없는 시간은 손가락별로 `non_tap`, 애매하면 `unknown`으로 저장합니다. 한쪽 손가락만 표시해도 반대쪽이 자동 음성이 되지 않습니다. 미표시 구간은 평가에서도 제외하므로 타건 사이의 비타건 구간도 검토합니다.
4. 아래 명령은 `demo_test/python_tap`에서 실행합니다. 출력의 count, issues, 손가락별 taps·positive·negative·usable을 확인합니다. taps는 동작 수, 나머지는 프레임 수입니다.

```bash
RGB=../experiment_web/captures/rgb
python -m pthoven_tap.tapnet audit "$RGB" --reviewer r01
```

기본은 모든 시행을 확인합니다. 훈련 시 리뷰 누락이나 왼손 기록이 하나라도 포함되면 중단합니다. 일부만 쓰려면 audit과 train에 같은 `--include 시행ID1 시행ID2`를 추가합니다. 시행 폴더의 trial.json과 labels/r01.json을 읽으며 이미지 존재 여부는 수집기의 image_saved를 신뢰합니다. 이전 단순 타건 횟수나 보정용 JSON은 이 형식으로 간주하지 않습니다.

## 3. 분리 학습과 검증

다음은 세션 s01·s02·s03이 있다고 가정한 예입니다. 실제 ID로 교체합니다. 지정하지 않은 모든 세션이 학습에 들어갑니다. 학습과 검증에는 각각 양손가락의 유효한 양성·음성 표본이 모두 필요합니다. 두 세션만 있으면 `--test s03`을 생략하고 검증 결과로만 기록합니다. 사람별 분할은 `--by person_id --validation p02 --test p03`처럼 지정합니다.

```bash
python -m pthoven_tap.tapnet train "$RGB" --reviewer r01 --validation s02 --test s03 --model linear --out outputs/linear-01
python -m pthoven_tap.tapnet train "$RGB" --reviewer r01 --validation s02 --test s03 --model cnn --out outputs/cnn-01
```

- 두 모델 모두 학습 원본에서 정규화 통계를 계산합니다. 세션 이름을 바꾸더라도 시간 간격과 좌표가 동일한 복제본은 거부합니다. 일부가 겹치는 편집본은 자동 검출하지 못하므로 원본 세션을 보존하세요.
- 기본값은 20 epoch, seed 42, AdamW, 가중 이진 교차 엔트로피입니다. 검증 손실이 가장 낮은 체크포인트로 평가합니다. 임계값은 엄지, 약지 순으로 `--high 0.7 0.7 --low 0.3 0.3 --cooldown 100`입니다. 검증 자료에서만 선택하고 테스트는 값을 확정한 뒤 한 번 엽니다. 탐색 단계에는 --include로 테스트용 시행을 통째로 빼세요.
- 새 출력 폴더에 model.pt와 report.json을 저장합니다. 기존 폴더를 덮어쓰지 않습니다. 보고서에는 분할 ID·해시·라벨 버전·검증 손실과 손가락별 및 시나리오별 결과가 들어갑니다. 원본과 출력은 로컬에 둡니다.

### 규칙 엔진 채점

```bash
python -m pthoven_tap.tapnet rule "$RGB" --reviewer r01 --validation s02 --test s03 --out outputs/rule-01
```

시행에 저장된 보정값과 좌표로 현행 엔진을 다시 재생합니다. torch는 필요 없습니다. `--include`, `--by`, `--validation`, `--test`를 train과 같게 주고 보고서의 `splits`가 같은지 확인하세요. 기본 판정 방식은 `local_baseline`입니다.

- `overall`은 보정이 없는 손가락의 타건도 놓친 것으로 셉니다. `calibrated_only`와 `calibrated_trials`로 보정 실패와 검출 실패를 구분합니다.
- 후보 시각은 손끝 복귀 프레임입니다. 확정까지의 시간은 `decision_latency_median_ms`로 따로 봅니다.
- `coverage`는 규칙 엔진의 유효 관측 비율이며 TapNet 시간창의 판정 가능 비율과 정의가 다릅니다.
- 라벨, `audit`, `rule`은 다섯 손가락(엄지·검지·중지·약지·소지)을 다룹니다. 검지·중지 기록도 라벨링해 규칙 엔진을 채점할 수 있습니다. `train`과 `replay`의 모델 출력은 지금처럼 엄지·약지 두 개입니다. 다른 손가락 라벨은 학습에서 읽지 않습니다.

## 4. 라벨 없는 재생

```bash
TRIAL_ID="실제_시행_ID"
python -m pthoven_tap.tapnet replay outputs/cnn-01/model.pt "$RGB/$TRIAL_ID/trial.json" > outputs/cnn-01/replay.json
```

각 원본 프레임의 엄지·약지 점수와 후보 이벤트를 반환합니다. null은 관측 보류입니다. 점수는 보정된 확률이 아닙니다. 후보의 candidate_frame_id와 t_ms는 원본의 동일 프레임을 가리킵니다. contact_verified는 항상 false입니다. 현재 게임 건반이나 B-03 입력으로 자동 전달되지 않습니다.

## 5. 구조와 해석

- [특징](../src/pthoven_tap/tapnet/features.py)에서 원본 시각까지 500ms를 31칸으로 참조합니다. 손바닥 좌표와 영상 비율, 관절, 엄지 기울기, 실제 시간 기반 속도, 이웃 손가락 대비 이동과 마스크 등 99채널입니다. 60ms를 넘는 공백, 추적 손실, 추적 ID 변경 시 초기화합니다. 같은 쪽 손이 교체돼도 추적 ID가 없으면 놓칠 수 있습니다.
- [모델](../src/pthoven_tap/tapnet/model.py)은 미래 프레임을 보지 않는 1D CNN과 비교용 로지스틱 회귀입니다. [학습](../src/pthoven_tap/tapnet/training.py)은 알려진 타건과 검토한 음성만 사용합니다. [라벨](../src/pthoven_tap/tapnet/data.py)의 양성 구간 바깥 약 16.7ms는 음성 학습에서 제외합니다.
- [이벤트 평가](../src/pthoven_tap/tapnet/scoring.py)는 같은 손가락·시행에서 라벨 구간 ±100ms 내 일대일로 매칭합니다. 중복 후보도 FP입니다. 관측 불가능한 정답은 FN에 남기고 미검토·unknown의 후보는 ignored로 집계합니다. coverage는 검토된 원본 중 판정 가능한 비율입니다. fp_per_negative_min은 검토된 비타건 프레임이 연속된 시간에서의 분당 오검출입니다. 분모가 없으면 null입니다. 시점 오차는 구간까지의 절대 거리로 브라우저 지연을 나타내지 않습니다.
- 동일 기록에서 기존 규칙 기반 판정기와 비교하고 사람·배치별 오검출, 검출 누락, 지연을 검토한 뒤 실시간 통합 여부를 결정합니다.
