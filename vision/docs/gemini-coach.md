# Gemini 코치 연결 (2026-12-26)

연습이 끝나면 Gemini가 다음 템포의 방향(`keep`·`slower`·`faster`)과 안내 문장을 고른다. 기본은 꺼져 있고 `--gemini`로 켠다. 끄면 외부로 아무것도 보내지 않는다.

## 준비

1. [Google AI Studio](https://aistudio.google.com/apikey)에서 API 키를 만든다. Google AI Pro 구독이 곧 API 키는 아니다.
2. 키를 macOS 키체인에 저장한다. 실행하면 입력을 요청하며, 키는 화면이나 명령 기록에 남지 않는다.

   ```bash
   security add-generic-password -U -a "$USER" -s pthoven-gemini -w
   ```

3. 프로젝트 루트에서 연결을 확인한다. 가짜 연습 수치로 한 번 호출한다.

   ```bash
   GEMINI_API_KEY="$(security find-generic-password -s pthoven-gemini -w)" vision/.venv/bin/python -m pthoven_vision.gemini
   ```

4. 서버를 켠다.

   ```bash
   GEMINI_API_KEY="$(security find-generic-password -s pthoven-gemini -w)" vision/.venv/bin/python run_pthoven.py --gemini
   ```

키를 코드, 채팅, 커밋에 넣지 않는다. 모델은 `PTHOVEN_GEMINI_MODEL`로 바꾼다. 기본값은 `gemini-3.5-flash-lite`다.

## 동작

- **보내는 것:** BPM, 음 개수 집계, 박자 상태(`on_time`·`early`·`late`), 틀리거나 놓친 음의 순서와 건반, 직전에 템포를 바꿨는지 여부. 영상, 손 좌표, 세션·시도 ID는 보내지 않는다.
- **코드가 맡는 것:** 근거 조회, 실제 BPM 값, 수치, 계획 조립. 결과는 B-04의 기존 검증을 그대로 거치고, 템포는 사용자가 버튼을 눌러야 바뀐다.
- **거절하는 답:** 허용되지 않은 템포, 빈 문장, 200자를 넘는 문장, 숫자가 든 문장. 자유 문장의 숫자는 근거와 대조할 수 없다.
- **부르지 않는 경우:** 판정 불가 음이 하나라도 있으면 로컬 규칙이 다시 촬영하도록 안내한다.
- **실패하면:** 키 오류, 한도 초과, 8초 응답 없음, 거절한 답은 로컬 규칙으로 대신한다. 화면 제목에 `로컬 정책 (Gemini 응답 없음)`이 나오고 원인은 서버 로그에 남는다.

## 변경 이유와 선택하지 않은 방법

| 결정 | 이유 |
|---|---|
| 세션 잠금 밖에서 호출 | 잠금 안에서 기다리면 카메라 프레임이 막히고 감시 스레드가 `FRAME_STALLED`로 입력을 끊는다 |
| 연습당 한 번 호출 | 필요한 근거는 코드가 이미 안다. 모델이 도구를 직접 고르는 방식은 호출이 2~3번으로 늘어 느려진다. S-11의 도구 선택까지 모델에 맡기려면 이 부분을 바꿔야 한다 |
| 기본 모델 `gemini-3.5-flash-lite` | 2026-12-26 실제 호출에서 4번 모두 1.0~1.1초에 답했다. `gemini-3.8-flash`는 2번 모두 `HTTP 503`(혼잡)이었고 한 번은 36.8초가 걸렸다 |
| ms 대신 박자 상태를 전송 | 평균 -35ms를 보냈더니 놓친 음보다 "박자보다 빠르다"를 먼저 지적했다. 로컬 규칙과 같은 150ms 기준으로 코드가 판정한다 |
| 표준 라이브러리로 REST 호출 | 요청이 하나뿐이라 SDK 의존성을 추가하지 않았다 |
| `max_tokens` 1000 → 10000 | 실제 토큰 사용량을 예산에 기록한다. 로컬 규칙은 0을 쓴다 |

탐지·보정 동작은 바뀌지 않아 `ENGINE_REVISION`은 그대로다. 자동 테스트는 가짜 서버와 합성 손으로 논리만 확인하며, 조언의 품질은 검증하지 않는다.
