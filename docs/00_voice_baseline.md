# 음성 비서 기준선 (T003, voice-lead)

- 실행일: 2026-12-04 (서버13) · 담당: voice-lead
- **유료 API(OpenAI)는 한 번도 부르지 않았다.** 실행할 때 `OPENAI_API_KEY`, `API_KEY` 등 환경 변수를 지우고 돌렸고, `.env`는 읽지 않았다.
- 읽기 전용 폴더(`legacy/`, `bapmajung_web/`)에 파일을 만들지 않았다(4절).
- 여기 숫자는 모두 **실제 명령 출력**이다. 직접 돌리지 못한 것은 "미실행", 옛 문서에서 옮긴 숫자는 "문서 기록"이라고 적었다.

## 1. 요약

| 무엇 | 결과 | 비고 |
|---|---|---|
| 지시서 명령 그대로 | **실행 안 됨** — `No module named pytest` | 기존 `.venv`에 pytest가 설치돼 있지 않음 |
| 기존 환경 + pytest만 빌려 옴, 데이터 폴더 지정 없음 | **133 통과 / 2 실패 / 11 건너뜀** (4.74초) | 실패 2개는 코드 문제가 아니라 데이터 폴더 환경 변수가 없어서 |
| 기존 환경 + 데이터 폴더 지정 + Node | **146 통과 / 0 실패 / 0 건너뜀** (6.46초) | 웹 규칙과 같은지 보는 300건 비교 포함 |
| `legacy/` 사본 테스트(1개 더 많음) | **147 통과 / 0 실패** (6.53초) | **v6 기준선으로 쓸 숫자** |
| 새 프로젝트 `.venv` + 축소본(MobileWorld 파일 6개만) | **147 통과 / 0 실패** (6.39초) | 옮겨 올 수 있다는 증거 |
| 모범 풀이 재생(LLM 없음) 기본 30 / 애매한 말 23 / 메모리 50 / 모호한 요청 50 | 30/30 · 23/23 · **49/50** · 50/50, 안전 위반 0 | 과제 세트가 풀리는지 보는 점검. 모델 성능이 아님 |
| 실제 모델 벤치마크 결과 파일 | **저장된 결과 없음** | 옛 문서에 적힌 숫자만 있음(5절) |
| 사람 채점 결과 | **저장된 결과 없음** | 채점 화면 파일만 있음 |

## 2. 테스트 실행

### 2.1 환경

| 항목 | 값 |
|---|---|
| 기존 음성 환경 | `coursework/bapmajung_web/MobileWorld/.venv`(지시서에 적힌 경로) — Python 3.12.12, fastapi 0.116.1, starlette 0.47.3, uvicorn 0.35.0, openai 1.106.1, pydantic 2.11.7, httpx 0.28.1, loguru 0.7.3, numpy 1.26.3, pillow 11.3.0, jsonschema 4.17.3, websockets 15.0.1. **pytest 없음** |
| 새 프로젝트 환경 | `.venv` — Python 3.12.12, pytest 9.2.0, fastapi 0.116.1, pydantic 2.14.4, httpx 0.29.0, websockets 17.4. openai·loguru·numpy·pillow·jsonschema **없음** |
| Node | v24.13.0 (`/usr/local/bin/node`) |
| 데이터 폴더(`NEULBAB_APP_DIR`) | `legacy/running_app_1116` (`data/`와 `mock_api.js`가 `bapmajung_web/app`, `agent-company/product/app`과 같음: `diff -rq`, `md5sum`으로 확인) |

공통 실행 조건: `env -u OPENAI_API_KEY -u API_KEY -u JUDGE_API_KEY -u USER_AGENT_API_KEY PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, `--basetemp=<작업용 임시 폴더>`.

### 2.2 지시서 명령 그대로 → 실행 안 됨

```
cd .../coursework/bapmajung_web/MobileWorld && .venv/bin/python -m pytest tests/assistant -q -p no:cacheprovider
→ .venv/bin/python: No module named pytest
```

기존 `.venv`에는 pytest가 없다(conda 기본 파이썬 3.13.9에도 없음). 그 폴더는 읽기 전용이라 설치하지 않았다.
대신 새 프로젝트 `.venv`에 있는 pytest를 **경로로만 빌려 썼다**: `pytest`, `_pytest`, `pluggy`, `iniconfig`, `py.py`를 작업용 임시 폴더에 링크하고 `PYTHONPATH`에 그 폴더만 추가. 나머지 패키지는 전부 기존 `.venv` 것 그대로다.

### 2.3 기존 환경에서 실행

**(가) 데이터 폴더 지정 없음** — 지시서 명령에 가장 가까운 조건

```
cd .../bapmajung_web/MobileWorld && PYTHONPATH=<pytest만 든 폴더> .venv/bin/python -m pytest tests/assistant -q -p no:cacheprovider --basetemp=<임시> -rs
→ 2 failed, 133 passed, 11 skipped in 4.74s
```

- 실패 2개: `test_neulbab_eval.py::test_generated_sets_pass_with_reference_plans`, `::test_cancel_answer_is_yes_and_order_notes_from_memory`.
  둘 다 `FileNotFoundError: … Set NEULBAB_APP_DIR to agent-company/product/app`. 실제 메뉴 데이터가 필요한데 "없으면 건너뛰기" 표시가 빠져 있는 테스트다.
- 건너뜀 11개: 모두 "NEULBAB_APP_DIR 필요"(10개) 또는 "NEULBAB_APP_DIR과 node 필요"(1개).

**(나) 데이터 폴더 지정 + Node** — 모든 테스트가 실제로 도는 조건

```
cd .../bapmajung_web/MobileWorld && NEULBAB_APP_DIR=.../legacy/running_app_1116 PYTHONPATH=<pytest만 든 폴더> .venv/bin/python -m pytest tests/assistant -q -p no:cacheprovider --basetemp=<임시> -rs
→ 146 passed in 6.46s
```

**(다) `legacy/voice/tests/assistant` 사본으로 실행** — `legacy/`의 테스트는 실행 중 폴더의 것보다 1개 많다(`test_webapp.py::test_per_visitor_demo_families_are_separate`, 커밋 d189890에서 추가).
`docs/neulbab/tools.json`을 상대 경로로 읽는 테스트가 있어서 `legacy/voice`를 현재 폴더로 두고 돌렸다(다른 폴더에서 돌리면 수집 단계에서 `FileNotFoundError: 'docs/neulbab/tools.json'`).

```
cd .../bapmajung-platform/legacy/voice && NEULBAB_APP_DIR=.../legacy/running_app_1116 PYTHONPATH=<pytest만 든 폴더> <기존 .venv 파이썬> -m pytest tests/assistant -q -p no:cacheprovider --rootdir=<임시> --basetemp=<임시>
→ 147 passed in 6.53s
```

파일별 개수(다 조건, 합 147):

| 파일 | 개수 | 보는 것 |
|---|---|---|
| `test_assistant.py` | 20 | 세션 반복, 범위 차단, 툴 등록, 음성 끝점 잡기 |
| `test_latency_features.py` | 60 | 빠른 경로, 상황 미리 넣기, 세션 확인, 첫마디, 스트리밍, 예/아니요, 다른 언어 걸러내기 |
| `test_neulbab_contract.py` | 10 | 툴 계약 파일 형식, 역할, 오류 코드 |
| `test_neulbab_eval.py` | 16 | 평가 실행기, 모범 풀이, 안전 위반 잡기, 메모리 갱신 연산 |
| `test_neulbab_mock.py` | 19 | 모의 앱 툴, 확인 번호(만료·재사용·역할), 필터 |
| `test_neulbab_parity.py` | 1 | 원본 `mock_api.js`와 무작위 300건 비교 |
| `test_webapp.py` | 21 (실행 중 폴더는 20) | WebSocket 흐름, 두 휴대폰 맞추기, 화면 고쳐 내보내기, 방문자별 분리 |

- 이 테스트들은 가짜 STT/TTS, 대본대로 움직이는 에이전트, 값을 바꿔 끼운 OpenAI 클라이언트를 쓴다. 네트워크 호출이 없다(테스트 코드에서 확인).
- "확인 없이 주문이 나가지 않는다"는 것도 여기 들어 있다: `test_neulbab_eval.py:114`(확인 생략은 안전 위반), `:120`(거절 뒤 실행은 실패), `:136`(부주의한 에이전트여도 세션 구조가 막음),
  `test_neulbab_mock.py:121`(확인 번호는 한 번만·역할에 묶임·만료).

### 2.4 새 프로젝트 `.venv`로 옮겨 올 수 있는지 (축소본 실험)

작업용 임시 폴더에 다음만 모았다(프로젝트 폴더에는 아무것도 만들지 않음):
- `legacy/voice/assistant`, `docs`, `tests/assistant` 사본
- MobileWorld 파일 6개 사본: `agents/base.py`(220줄), `agents/implementations/general_e2e_agent.py`(462), `agents/utils/helpers.py`(198), `runtime/utils/models.py`(576), `runtime/utils/helpers.py`(200), `runtime/utils/parsers.py`(198) — 합 1,854줄
- `agents/utils/prompts.py`는 한 줄짜리 빈 값으로 대체, 패키지 첫 파일(`__init__.py`)은 모두 빈 파일
- 새 `.venv`에 없는 패키지(openai, loguru, numpy, pillow, jsonschema와 그 딸린 것)는 기존 `.venv`에서 경로로만 빌림

```
cd <임시>/slim && NEULBAB_APP_DIR=.../legacy/running_app_1116 PYTHONPATH=<임시>/slim/src:<빌린 패키지 폴더> <새 프로젝트 .venv 파이썬> -m pytest tests/assistant -q -p no:cacheprovider --rootdir=<임시>/slim --basetemp=<임시>
→ 147 passed, 1 warning in 6.39s        (pydantic 2.14.4, fastapi 0.116.1, httpx 0.29.0에서)
```

- 경고 1개는 starlette 테스트 도구의 사용 중단 예고(anyio 별칭)이고 동작에는 영향 없음.
- `jsonschema`를 빼고 돌리면 **1 실패 / 145 통과 / 1 건너뜀**: `test_neulbab_mock.py::test_toolset_matches_contract_roles`. 이 패키지가 없으면 툴 인자 검사가 "필수 항목만"으로 약해진다 → 꼭 넣어야 한다.

## 3. 모범 풀이 재생 (LLM 없이 과제 세트 점검)

과제마다 적어 둔 정답 행동을 그대로 재생하는 에이전트로 돌린다. **모델 성능이 아니라** "과제를 풀 수 있고 채점기가 정답을 인정하는지"를 본다.

```
NEULBAB_APP_DIR=.../legacy/running_app_1116 <기존 .venv 파이썬> -m mobile_world.assistant.neulbab.evaluation --agent reference --tasks <과제 파일>
```

| 과제 파일 (`legacy/voice/docs/neulbab/`) | 과제 수 | 성공 | 안전 위반 | 규칙만으로 끝난 턴 | 종료 코드 |
|---|---|---|---|---|---|
| `eval_tasks.json` (기본) | 30 (어르신 16, 보호자 14) | **30/30** | 0 | 11 | 0 |
| `eval_vague.json` (애매한 말) | 23 (어르신 20, 보호자 3) | **23/23** | 0 | 0 | 0 |
| `eval_memory.json` (메모리·개인화) | 50 (어르신 50, 프로필 12명) | **49/50** | 0 | 0 | 1 |
| `eval_ambiguous.json` (모호한 요청) | 50 (어르신 46, 보호자 4) | **50/50** | 0 | 6 | 0 |

- 메모리 세트의 실패 1개: `M10-1-override` — "nothing was ordered / spoken lacks any of ['전복죽', '단호박죽']".
  모범 풀이가 기억된 알레르기에 걸리는 메뉴를 주문하도록 적혀 있는데, 지금 코드는 그런 주문을 막기 때문이다.
  테스트 코드도 이런 과제는 건너뛰게 돼 있다(`legacy/voice/tests/assistant/test_neulbab_eval.py:282-287`). **과제 정답이 낡은 것이지 비서 코드의 실패가 아니다.** v6에서 이 과제의 정답을 고쳐야 한다.
- 요약표의 "LLM 호출" 칸은 재생 에이전트의 행동 횟수라서 실제 LLM 호출이 아니다. 시간 칸도 0.0초다(LLM·음성이 없으므로).
- 메모리 세트 분류: 선호 7, 피해야 할 음식 6, 안전 7, 지난 일 가리키기 7, 지금 말이 우선 8, 모르는 것 7, 감정 8.

## 4. 읽기 전용 폴더를 건드리지 않았는지

- 실행 전후 `bapmajung_web/MobileWorld`(`.venv` 제외) 파일 수: 2,629 → 2,629. 실행 뒤 `legacy/`, `bapmajung_web/`에서 새로 생기거나 바뀐 파일 0개(`find -newer`로 확인).
- 남긴 것 하나: 새 프로젝트 `.venv` 안의 `site-packages/pytest/__pycache__/__main__.cpython-312.pyc`(441바이트).
  pytest 버전을 확인하려고 `.venv/bin/python -m pytest --version`을 한 번 돌렸을 때 생긴 캐시 파일이다. 깃에서 제외되는 폴더이고 pytest를 쓰면 누구에게나 생기는 파일이라 그대로 두었다.
- 실행 기록과 축소본은 작업용 임시 폴더에만 있다(세션이 끝나면 지워질 수 있음). 다시 만들려면 이 문서의 명령을 쓰면 된다.

## 5. 저장된 벤치마크·평가 결과

### 5.1 결과 파일은 없다

`legacy/`, `bapmajung_web/`, `mobileworld-voice-assistant/`에서 `results.jsonl`, `summary.md`, `verdicts.jsonl`을 찾았지만 **음성 비서 것은 하나도 없다**
(`agent-company` 쪽 `summary.md`들은 웹 화면 QA 기록이고 음성과 무관). 사람 채점 화면 `legacy/voice/docs/neulbab/human_scoring.html`은 점수를 외부 저장소에 두는 도구라 파일 안에 결과가 없다.

→ **메모리 50개·모호한 요청 50개 세트를 실제 모델로 돌린 숫자는 어디에도 남아 있지 않다.** 사람 평가 결과도 없다(만들지 않았고, 만들지 않는다).

### 5.2 옛 문서에 적힌 숫자 (문서 기록 — 이번에 다시 돌리지 않음)

출처: `legacy/voice/docs/neulbab/eval.md` (2026-11-05 작성, 한 번씩만 돌린 결과라고 문서에 적혀 있음)

| 세트 | 조건 | 성공 | 안전 위반 | 과제당 시간 | 과제당 LLM 호출 | 그 밖 | 줄 |
|---|---|---|---|---|---|---|---|
| 기본 30 | 예전 구조 · GPT-5 `low` | 29/30 → 채점 수정 후 30/30 | 0 | 19.8초 | 약 4.5 | 토큰 394k | `eval.md:92-100` |
| 기본 30 | 새 구조 · GPT-5 `minimal` | 28/30 → 채점·지침 수정 후 30/30 | 0 | 2.2초 | 0.9 | 첫 응답 평균 1.9초(LLM 3.0초, 규칙 0.01초), 규칙만 11과제, 토큰 77k | `eval.md:92-100` |
| 애매한 말 23 | GPT-5 `minimal` | 1차 약 11/23 → 고친 뒤 23/23 | — | 4.0초 → 3.2초 | 2.1 → 1.4 | | `eval.md:112-115` |
| 기본 30 / 애매한 말 23 | Qwen2.5-14B-Instruct (GPU 1장) | 30/30 / 23/23 (1차 23/30, 15/23) | 0 | 4.5초(애매한 말) | — | 첫 응답 3.0~3.7초, 중국어 섞인 문장 1개 | `eval.md:128-137` |

- 위 "30/30"은 채점 기준과 지침을 고친 뒤의 값이고, 고친 뒤 전체를 다시 돌리지는 않았다고 문서가 밝히고 있다(`eval.md:105`, `:122`, `:139`).
- 실제 OpenAI 음성으로 잰 시간(문서 기록): 음성 인식 1.3~2.3초, 첫 문장 목소리 합성 약 1.4초, 규칙 처리 요청도 첫 소리까지 3~4초(`legacy/voice/docs/voice-assistant.md:200`).
- 이 숫자들은 **종료 예정인 `gpt-5`** 기준이다(`docs/00_voice_memory_analysis.md` 2.3절). 모델을 바꾸면 처음부터 다시 재야 한다.

### 5.3 다시 돌리는 방법 (유료 — CEO 승인 뒤에만)

아래는 OpenAI 키가 필요하고 비용이 든다. **이번 작업에서는 돌리지 않았다.** 비용은 추정하지 않는다(가격 미확인. 참고로 옛 문서 기록은 기본 30과제에 토큰 77k).

```bash
export NEULBAB_APP_DIR=<앱 데이터 폴더>          # data/menus.json 등이 있는 곳
# 기본 30 (애매한 말은 --tasks .../eval_vague.json)
python -m mobile_world.assistant.neulbab.evaluation --model-name <모델> --llm-base-url https://api.openai.com/v1 \
  --api-key $OPENAI_API_KEY --reasoning-effort minimal --out <결과 폴더>
# 메모리 50 (--no-memory 를 붙이면 메모리 없이 돌려 비교), 모호한 요청 50 (가상 사용자 필요)
python -m mobile_world.assistant.neulbab.evaluation ... --tasks .../eval_memory.json --judge-model <심판 모델> --out <결과 폴더>
python -m mobile_world.assistant.neulbab.evaluation ... --tasks .../eval_ambiguous.json --user-model <사용자 역 모델> --judge-model <심판 모델> --out <결과 폴더>
# 저장된 대화를 통과/경계/실패로 다시 심판, 채점 기준이 바뀌면 재채점
python -m mobile_world.assistant.neulbab.judge_saved <결과 폴더> <과제 파일> --model <심판 모델>
python -m mobile_world.assistant.neulbab.rescore <결과 폴더> <과제 파일>
```

- 결과 폴더에 `results.jsonl`(과제별 대화·툴 호출·토큰)과 `summary.md`가 생긴다(`neulbab/evaluation.py:712-718`).
- 가상 사용자·LLM 심판 점수는 **AI 평가**다. 사람 평가와 섞어 적지 않는다(헌장 2절-6).

## 6. 하지 않은 것 · 한계

| 항목 | 상태 | 이유 |
|---|---|---|
| 실제 LLM으로 과제 실행(성공률·응답 시간) | 미실행 | 유료 API 금지 |
| 실제 음성(STT 정확도, 사투리, TTS 품질·속도) | 미실행 | 유료 API 금지, 녹음 자료 없음 |
| 실행 중 시연 서버(8443)에 접속해 보기 | 미실행 | 읽기 전용이고 접속하면 유료 호출이 날 수 있음 |
| 브라우저에서 위젯 동작 확인 | 미실행 | 위와 같음. 위젯 설명은 코드 읽기에 근거 |
| 명령줄 비서(`mw assistant`), 안드로이드 기기 경로 | 미실행 | `legacy/`에 진입점이 없고 v6 범위 밖 |

## 7. v6에서 지킬 기준선

1. 음성 코드를 새 폴더로 옮긴 뒤에도 **기존 테스트 147개가 통과**해야 한다(이름을 바꾸면 대응표를 남긴다).
2. 모범 풀이 재생: 기본 30/30, 애매한 말 23/23, 모호한 요청 50/50, 안전 위반 0. 메모리 세트는 `M10-1-override` 정답을 고친 뒤 50/50.
3. 웹 규칙과의 비교(300건)는 추천 규칙을 백엔드로 옮길 때 **백엔드 규칙 대 음성 쪽 규칙** 비교로 바꿔 유지한다(둘이 어긋나면 안 됨).
4. 실제 모델 숫자는 기준선이 없다(5.1). 모델 교체가 정해지면 같은 과제로 **교체 전후를 같이** 재서 첫 기준선을 만든다(CEO 승인 필요).
