# 음성 비서를 새 백엔드에 붙이는 계획 (T003, voice-lead)

- 작성일: 2026-12-04 · 담당: voice-lead
- 근거: `docs/00_voice_memory_analysis.md`(코드 분석), `docs/00_voice_baseline.md`(실행 숫자). 코드 경로는 따로 적지 않으면 `legacy/voice/assistant/` 기준.
- 이 문서의 2절(의존성)과 3절(지금의 접점)은 **확인한 사실**이고, 4절부터는 **제안**이다.
  API 계약(`docs/03_api_contract.md`)과 DB 구조는 각 소유자가 정한다. 여기 적힌 이름은 맞춰 보기 위한 초안이다.

## 1. 목적과 원칙

1. 기존 음성 비서에서 **잘 돌던 것은 그대로 가져온다**: 세션 순서, 세션이 처리하는 주문 확인, 빠른 경로, 범위 차단, 스트리밍·첫마디, 예/아니요 판별, 테스트 147개.
2. 바꾸는 것은 **앱과 만나는 한 곳**이다: 같은 프로세스 안의 모의 앱(`MockNeulbabApp`) → 새 FastAPI 백엔드를 부르는 어댑터.
3. LLM은 의도를 알아듣고 툴을 고르기만 한다. **권한, 결제 한도, 알레르기·제한, 주문 상태 변경, 금액 계산은 백엔드가 결정한다**(헌장 5절, 원문 10.5절).
4. 음성으로 한 일과 화면을 눌러 한 일이 **같은 백엔드 함수**를 타야 한다. 브라우저가 올린 주문 기록을 서버가 믿는 통로(`sync_up`)는 없앤다.

```
지금:  휴대폰 ─WebSocket─ 음성 서버 [세션 · LLM · 메모리(JSON 파일) · 모의 앱(설정·주문·필터)]  ←→ 브라우저 저장소(통째로 맞춤)
제안:  휴대폰 ─WebSocket─ 음성 모듈 [세션 · LLM] ─ 어댑터 ─→ 새 백엔드 [계정·권한 · 음식점·메뉴 · 주문·결제·한도·승인 · 메모리] ←─ 화면(API)
```

## 2. 의존성과 옮기는 방법 (확인한 사실)

### 2.1 `assistant/`가 MobileWorld에 기대는 곳

| 쓰는 곳 | 가져다 쓰는 것 | 왜 필요한가 |
|---|---|---|
| `session.py:39` | `mobile_world.agents.base.BaseAgent` | 형 표시뿐 |
| `session.py:45-56`, `scope.py:19`, `device.py:21`, `agent.py:24`, `neulbab/evaluation.py:56` | `mobile_world.runtime.utils.models` — `JSONAction`과 행동 이름 상수 10개 | LLM이 고른 행동의 형식 |
| `agent.py:17` | `mobile_world.agents.implementations.general_e2e_agent.GeneralE2EAgentMCP` | 대화 기록 쌓기, LLM 호출, "Thought/Action" 답 해석. `InAppAssistantAgent`가 물려받아 지침·메시지·스트리밍·형식 바로잡기만 바꿈 |
| `device.py:86` (쓸 때만 불러옴) | `mobile_world.runtime.client.AndroidEnvClient` | 실제 안드로이드 기기용. 웹앱에는 필요 없음 |

- `GeneralE2EAgentMCP`에는 원본에 없던 `_render_system_prompt()`가 있어야 한다(음성 저장소의 패치로 추가된 것.
  실행 중 폴더의 `general_e2e_agent.py:260-265`에 들어 있음. 패치 파일은 `coursework/mobileworld-voice-assistant/patches/mobileworld.patch`, `legacy/`에는 없음).
- 위 파일들이 다시 불러오는 것: `agents/utils/helpers.py`(그림 크기·인코딩, PIL), `agents/utils/prompts`(jinja2 템플릿 — 음성에서는 덮어쓰므로 **안 씀**),
  `runtime/utils/helpers.py`(키 가리기·메시지 출력), `runtime/utils/parsers.py`(JSON 답 해석).
- 지금 설치 방식의 문제: `mobile_world/__init__.py`가 기기 제어 모듈(`runtime.controller`, 543줄)을 무조건 불러온다.
  웹앱 서버·에이전트를 불러오면 `assistant/` 밖 모듈 23개가 따라 올라온다(2026-12-04 직접 재 봄).
- MobileWorld 전체 의존성(`pyproject.toml`)은 40개인데, 음성 웹앱이 실제로 쓰는 것은 8개다(fastapi, uvicorn, pydantic, openai, loguru, numpy, pillow, jsonschema).
  나머지(android_env, gradio, opencv, pandas, matplotlib, psycopg2 등)는 필요 없다. **통째로 설치하지 않는 것**을 권한다.

### 2.2 새 `.venv`에 더 필요한 패키지 (최소)

새 프로젝트 `.venv`에 이미 있는 것: fastapi 0.116.1, uvicorn 0.35.0, pydantic 2.14.4, httpx 0.29.0, websockets 17.4, python-multipart, pytest 9.2.0.

| 패키지 | 기존 환경 버전 | 쓰는 곳 | 꼭 필요한가 |
|---|---|---|---|
| `openai` | 1.106.1 | LLM(`agent.py:136`), 음성(`webapp/voice.py:56-58`), 메모리 갱신(`neulbab/benchmark.py:47-50`) | 필수 |
| `loguru` | 0.7.3 | 거의 모든 파일의 기록 | 필수(표준 logging으로 바꾸면 뺄 수 있음) |
| `numpy` | 1.26.3 | `speech.py:21`(마이크 끝점 잡기), `neulbab/adapters.py:10`(36진수 한 줄) | 코드 그대로면 필수. 웹앱 경로에서는 실제 계산에 안 쓰임 |
| `pillow` | 11.3.0 | `device.py:19`(빈 화면 그림), `agents/utils/helpers.py` | 코드 그대로면 필수 |
| `jsonschema` | 4.17.3 | 툴 인자 검사(`app_tools.py:54-67`) | **필수로 취급.** 없으면 검사가 약해지고 테스트 1개 실패(기준선 2.4절) |
| (선택) `sounddevice`, `faster-whisper` | 없음 | 서버 마이크·로컬 인식(`speech.py`) | 웹앱에는 불필요. 넣지 않는다 |

- `backend/requirements.txt`는 내 담당 파일이 아니다. **추가 요청**: `openai`, `loguru`, `numpy`, `pillow`, `jsonschema` (이유는 위 표). 전달 요약에 적었다.
- 새 `.venv`의 pydantic 2.14.4 / httpx 0.29.0에서도 기존 테스트가 통과한다(기준선 2.4절). 버전 올림으로 깨지는 곳은 발견하지 못했다.

### 2.3 복사해야 할 모듈

| 무엇 | 어디서 | 줄 수 | 비고 |
|---|---|---|---|
| `assistant/` 전체 | `legacy/voice/assistant/` | 파이썬 27개 6,690줄 + 정적 파일 | 음성팀이 직접 쓴 코드 |
| `runtime/utils/models.py` | MobileWorld | 576 | 필요한 것은 `JSONAction`과 상수뿐. 줄여서 가져와도 됨 |
| `agents/base.py` | MobileWorld | 220 | LLM 호출·토큰 집계 |
| `agents/implementations/general_e2e_agent.py` | MobileWorld(패치된 것) | 462 | 화면 좌표 변환 등 음성에 안 쓰는 부분 포함 |
| `agents/utils/helpers.py`, `runtime/utils/helpers.py`, `runtime/utils/parsers.py` | MobileWorld | 198, 200, 198 | 위 파일들이 불러옴 |
| 툴 계약·평가 과제·문서 | `legacy/voice/docs/` | | `tools.json`은 실행에 필요(코드가 읽음) |
| 테스트 | `legacy/voice/tests/assistant/` | 147개 | 기준선 |

- **이 조합으로 새 `.venv` 파이썬에서 테스트 147개가 통과하는 것을 확인했다**(기준선 2.4절. MobileWorld 파일 6개 1,854줄 + 한 줄짜리 빈 `prompts.py`).
- 가져오지 않아도 되는 것: `runtime/controller.py`, `runtime/client.py`, 다른 에이전트·과제 정의, `agents/utils/prompts/` 9개 파일, 명령줄 진입점(`core/subcommands/assistant.py`).

### 2.4 옮길 때 고쳐야 하는 곳

1. **패키지 이름**: 모든 파일이 `from mobile_world.assistant…`, `from mobile_world.runtime…`로 불러온다. 새 위치(역할 정의상 `backend/app/voice/`)에 맞게 바꿔야 한다. 테스트의 불러오기도 같이.
2. **계약 파일 경로**: `neulbab/mock_app.py:45`가 `parents[4]/docs/neulbab/tools.json`으로 폴더 깊이에 묶여 있다(`neulbab/bench_gen.py:52`, `neulbab/evaluation.py:58`도 여기서 파생).
   `legacy/` 구조에서는 이 경로가 맞지 않는다. 설정값이나 패키지 안 자원으로 바꾼다.
3. **테스트의 상대 경로**: `test_neulbab_contract.py`가 `docs/neulbab/tools.json`을 현재 폴더 기준으로 읽는다(기준선 2.3절에서 실제로 걸림).
4. **데이터 폴더**: `NEULBAB_APP_DIR`의 `data/*.json` 6개를 읽는다(`neulbab/data.py:57-75`). 어댑터로 바꾸면 운영 경로에서는 필요 없고, 모의 앱 테스트에만 남는다.
5. **실제 데이터가 필요한 테스트 2개에 "없으면 건너뛰기" 표시가 없다**(기준선 2.3절 가). 옮기면서 표시를 달거나 데이터 경로를 고정한다.
6. **목소리·인식 모델 기본값**: 종료 예정(8절). 모델 이름을 코드 기본값에서 환경 설정으로 뺀다.

### 2.5 저작권 표시

- MobileWorld는 Apache License 2.0이다(실행 중 폴더의 `LICENSE` 첫 줄로 확인). 파일을 복사해 고쳐 쓰면 라이선스 사본과 변경 사실 표시가 필요하다.
- 음성 저장소(`mobileworld-voice-assistant`) 자체의 라이선스 표시는 README에서 찾지 못했다(**미확인**). README의 clone 주소에 적힌 저장소 주인 계정이 이 서버 계정과 다르다.
  팀 내부 코드로 보이지만(추정), 공개 배포에 넣어도 되는지는 **CEO 확인이 필요**하다.

## 3. 지금의 접점: `MockNeulbabApp` (확인한 사실)

### 3.1 음성 쪽이 모의 앱에서 실제로 쓰는 것

| 쓰는 곳 | 쓰는 것 | 새 어댑터에서 |
|---|---|---|
| `neulbab/toolset.py:83-98` | `app.contract["tools"]`(이름·역할·설명·인자 형식), `app.call(role, name, args)` | 그대로 유지(계약 파일 + `call`) |
| `neulbab/toolset.py:101-107` | 계약의 `commit_tool`(준비 → 실행 짝) | 그대로 |
| `neulbab/toolset.py:110-161` | `call`로 `get_context`, `get_recommendations`, `get_order_status`, `get_settings`를 미리 읽어 요청에 붙임 | 그대로(읽기 호출 3~4번 → 한 번에 주는 상태 API가 있으면 더 빠름) |
| `webapp/server.py:510`, `:514` | `app.contract["package"]`(범위 차단용 이름) | 상수로 |
| `webapp/server.py:520` | `app.errors`(오류 문구표) → 빠른 경로 | 계약 파일에서 |
| `webapp/server.py:524` | `app.data`(메뉴·영양) → 메모리 주문 전 검사 | **백엔드로 옮김**(4.4절) |
| `webapp/server.py:325-331` | `app.call`을 잠금으로 감쌈(여러 휴대폰) | 백엔드의 트랜잭션이 대신함 |
| `webapp/server.py:334-355` | `app.settings`, `app.orders`를 **직접 읽고 덮어씀**, `settings_rev` 올림, `confirmations` 비움, `_save()` | **없앰**(7절) |
| `neulbab/evaluation.py:180-214` | 생성 인자(`clock`, `tz`), `app.settings`, `app.orders`, `_normalize_settings` | 모의 앱은 테스트용으로 남김 |

### 3.2 모의 앱이 들고 있는 상태 (`neulbab/mock_app.py:83-102`)

| 상태 | 모양 | 저장 |
|---|---|---|
| `settings` | 없거나 `{parentName, guardianTitle, address, payment, preferredCategories, allergies, requiredTags, preferredTags, healthConditions, platform, familyCode, updatedAt}` (`:175-197`) | `--state-file` JSON(통째 저장 `:140-149`) |
| `orders` | `[{id, menuId, menuName, category, price, address, payment, orderedBy, platform, platformOrderId, createdAt, cancelled, cancelledAt, acknowledgedAt}]` (`:347-362`) | 같은 파일 |
| `settings_rev` | 설정 저장 횟수. 확인 번호 발급 뒤 바뀌면 그 번호는 거절(`:568-569`) | 메모리 |
| `confirmations` | `{확인번호: {role, kind, payload, expires}}`, 120초·한 번만(`:199-213`) | 메모리 |
| `screens` | 역할별 지금 화면 이름 | 메모리(실제 화면과 연결 안 됨) |
| `data`, `logic`, `adapters`, `contract`, `errors`, `tool_roles`, `clock`, `tz` | 데이터·규칙·모의 배달앱·계약·시계 | — |

- 주문 상태는 저장하지 않고 **주문 시각에서 흐른 시간으로 계산**한다(0/10/20/30초. `neulbab/logic.py:18`, `:425-435`).
- 사용자·가족·음식점 개념이 없다. "한 가족, 어르신 한 명, 메뉴 12개"가 전제다.

### 3.3 메서드(툴) 표

공통: `call(role, name, args)`는 예외를 던지지 않고 항상 봉투를 돌려준다 — 성공 `{"ok": true, "data": {...}, "say": "읽어 줄 문장"}`, 실패 `{"ok": false, "error": {"code", "message"}}`(`mock_app.py:116-135`).

| 툴 | 입력 | 돌려주는 값(data) | 낼 수 있는 오류 | 지금 누가 결정하나 |
|---|---|---|---|---|
| `get_context` | — | role, parent_name, parent_honorific, guardian_title, has_settings, active_order_id, health_conditions, now, contract_version | NOT_LOGGED_IN | 역할은 **접속자가 고른 값** |
| `get_recommendations` | include_more? | menus[{menu_id, name, price, price_text, category_label, tags, description, reason}], more_menus, health_note, disclaimer | NO_SETTINGS | 모의 앱(필터 + 점수) |
| `get_menu_detail` | menu_id | name, description, price_text, orderable, not_orderable_reason, (보호자만) nutrition, health_check, sources, disclaimer | MENU_NOT_FOUND | 모의 앱 |
| `prepare_order` | menu_id | confirmation_id, expires_in_sec, menu_name, price_text, confirm_question | NO_SETTINGS, MENU_NOT_FOUND, MENU_NOT_ALLOWED, ACTIVE_ORDER_EXISTS, GUARDIAN_BLOCKED | 모의 앱(필터·진행 중 주문·대리 주문 조건) + **비서 쪽 메모리 검사**(`memory.py:336-358`) |
| `place_order` | confirmation_id | order_id, menu_name, status, eta_text, platform_label | CONFIRMATION_INVALID, MENU_NOT_ALLOWED, ACTIVE_ORDER_EXISTS, GUARDIAN_BLOCKED, PLATFORM_ERROR, STORAGE_ERROR | 모의 앱(다시 검사) |
| `get_order_status` | — (최근 주문 1건) | order_id, menu_name, status, status_label, status_desc, ordered_by, ordered_by_text, eta_text, minutes_left, remaining_text, can_cancel, acknowledged, platform_label, ordered_at_text, ordered_day, finished | NO_ORDER | 모의 앱(시간표 계산) |
| `cancel_order` | order_id | order_id, status | NO_ORDER, ORDER_MISMATCH, CANNOT_CANCEL, PLATFORM_ERROR | 모의 앱(접수 단계만). **확인 강제 없음** |
| `acknowledge_arrival` | order_id | order_id, acknowledged | ORDER_MISMATCH, NOT_ARRIVED | 모의 앱 |
| `list_orders` | limit? | orders[{order_id, menu_name, price_text, status_label, ordered_by_text, date_text, platform_label}] | WRONG_ROLE | 보호자 전용 |
| `list_notifications` | limit? | notifications[{text, time_text}] | WRONG_ROLE | 보호자 전용 |
| `get_settings` | — | guardian_title, health_conditions, allergies, preferred_categories, required_tags, preferred_tags, platform, payment_label, has_address, options | NO_SETTINGS | 보호자 전용 |
| `prepare_settings_change` | 바꿀 칸들(목록은 통째 교체) | confirmation_id, changes[{field_label, before_text, after_text}], confirm_question, menus_after | INVALID_ARGUMENT | 모의 앱(허용 값) |
| `apply_settings_change` | confirmation_id | updated_fields | CONFIRMATION_INVALID | 모의 앱(그 사이 바뀌었으면 거절) |
| `open_screen` | screen, menu_id? | screen | INVALID_ARGUMENT, WRONG_ROLE | 이름만 바꿈(실제 화면 이동 없음) |

(구현 줄 번호는 분석 문서 4절 표)

## 4. 새 어댑터 인터페이스 (제안)

### 4.1 구조

- 음성 쪽에는 지금처럼 **`call(role, name, args) → 봉투` 하나**만 보이게 한다. 그러면 `toolset.py`, `session.py`, `fast_paths.py`, 테스트를 거의 그대로 쓸 수 있다.
- 구현 두 가지를 둔다.
  - `MockNeulbabApp`(기존): 테스트·평가 과제용으로 유지. 기존 147개 테스트의 기준.
  - `PlatformApp`(새로 만듦, 이름은 임시): 툴 하나하나를 새 백엔드 호출로 바꾼다.
- 백엔드를 부르는 방법은 backend-engineer와 정한다. 어느 쪽이든 **화면이 부르는 것과 같은 권한 검사 경로**를 타야 한다.
  - (가) 같은 프로세스에서 백엔드의 서비스 함수를 직접 부름 — 빠르고 단순(역할 정의의 작업 폴더가 `backend/app/voice/`라서 이쪽이 자연스러움).
  - (나) HTTP로 API를 부름(사용자 세션 토큰을 그대로 실어서) — 음성 서버를 따로 띄울 때.
- 연결 1개 = 로그인한 사용자 1명. 어댑터는 **그 사용자의 세션**으로만 백엔드를 부른다. 음성 모듈이 관리자 권한을 갖지 않는다.

### 4.2 공통 규칙

| 규칙 | 내용 |
|---|---|
| 신원 | WebSocket을 열 때 플랫폼 로그인 세션을 확인한다. `role`을 주소에 적어 보내는 방식(`webapp/server.py:691`)은 없앤다. 역할·가족 관계·공유 동의는 백엔드가 세션에서 읽는다 |
| 봉투 | 지금 형식 유지: `{"ok", "data", "say"}` / `{"ok": false, "error": {"code", "message"}}`. 백엔드가 응답 못 하면 `BACKEND_UNAVAILABLE` 같은 오류 봉투로(예외를 세션에 던지지 않음) |
| 읽어 줄 문장(`say`) | 백엔드는 **코드와 값**(금액은 숫자, 시각은 시각)을 주고, 음성 어댑터가 문장으로 만든다(조사·호칭·시간 표현 도우미 `neulbab/logic.py:72-115`, `:133-192` 재사용). 오류 문구는 계약 파일의 표를 쓴다. 화면 문구와 같아야 하는 문장(확인 질문 등)은 백엔드가 한 곳에서 만들어 주는 편이 안전 — **정해야 할 것** |
| 쓰기는 두 단계 | 주문·취소·설정 변경·승인 응답은 모두 `prepare_*` → 확인 → 실행. 확인 번호는 **백엔드가** 발급·검증한다(한 번만, 120초, 사용자·내용·상태 판에 묶임). LLM에게는 보여 주지 않는다 |
| 금액 | 합계·배달비·한도 잔액은 백엔드가 계산한다. LLM이나 음성 코드가 금액을 만들지 않는다 |
| 모르는 것 | 값이 없으면 `null`과 출처 구분(`verified` 확인됨 / `estimated` 추정 / `unknown` 없음)을 준다. 음성은 `unknown`을 "확인된 정보가 없어요"로 읽는다 |
| 기록 | 쓰기 호출마다 "음성으로 요청, 누가, 언제, 확인 대답 원문"을 백엔드 감사 기록에 남길 수 있게 `via: "voice"`와 확인 대답을 함께 넘긴다(개인정보 범위는 privacy-security-engineer와 정함) |

### 4.3 작업 목록

표시: 유지 = 지금 툴 그대로 / 변경 = 입력·출력이 달라짐 / 신규. "우선"은 음성 MVP에 먼저 필요한 것.

| # | 작업(툴) | 구분 | 입력 | 출력(data) | 백엔드가 결정 | 우선 |
|---|---|---|---|---|---|:-:|
| 1 | `get_context` | 변경 | — | 사용자 id·역할(어르신/아동/보호자…), 부를 호칭, 가족 연결 여부, 주소·결제 수단 준비 여부, 진행 중 주문, 지금 시각, **음성 설정(안내 속도, 설명 수준)**, 계약 버전 | 신원, 역할 | ✓ |
| 2 | `search_restaurants` | 신규 | 검색어?, 종류?, 지금 주문 가능만? | [{restaurant_id, name, kind: `demo`/`candidate`, orderable, 주문 불가 이유, 영업 중 여부, 배달 가능 여부, 최소 주문, 배달비}] | 배달 지역, 영업 상태, **candidate는 주문 불가** | ✓ |
| 3 | `search_menus` | 신규 | 검색어, restaurant_id? | [{menu_id, restaurant_id, name, price, 설명, 태그, orderable, **주문 불가 이유**(알레르기/품절/영업 종료/제휴 전/한도), allergy_check: `ok`/`blocked`/`unknown`}] | 품절, 알레르기·제한 판정 | ✓ |
| 4 | `get_recommendations` | 변경 | include_more? | 지금 것 + 추천 이유, 판정에 쓴 요소(기록용), allergy_check, 정보 출처 구분 | 원문 10.3절 순서 전체 | ✓ |
| 5 | `get_menu_detail` | 변경 | menu_id | 지금 것 + 영양 값별 출처 구분, 원재료·알레르기 정보 유무 | 열람 권한(건강 정보) | |
| 6 | `get_spending_limit` | 신규 | — | {1회 한도, 기간 한도, 남은 금액, 승인이 필요한 기준} — 없으면 `null` | 한도 계산, 누구에게 보여 줄지 | ✓ |
| 7 | `prepare_order` | 변경 | restaurant_id, items[{menu_id, quantity, options?}] | confirmation_id, expires_in_sec, 요약{항목, 음식값, 배달비, **합계**}, 결제 수단 이름, **requires_guardian_approval**, 경고[] , 한도 잔액, confirm_question | 지역·영업·품절·알레르기·한도·권한 전부. 걸리면 번호를 주지 않고 이유 코드 | ✓ |
| 8 | `place_order` | 변경 | confirmation_id | 한도 안: {order_id, status, 도착 예상} / 승인 필요: {approval_id, status: `pending_approval`} | 다시 검사, (테스트) 결제, 주문 상태 생성. 한도 차감은 원자적으로 | ✓ |
| 9 | `get_order_status` | 변경 | order_id? (없으면 최근) | 지금 것. 단, 상태는 **실제 주문 상태 기록**에서. 테스트용 배달이면 `test: true` | 상태 전이, can_cancel | ✓ |
| 10 | `prepare_cancel` / `cancel_order` | 변경 | order_id → confirmation_id | 취소 가능 여부, 환불 안내 요약, confirm_question → 취소 결과 | 취소 가능 단계, 환불 | ✓ |
| 11 | `acknowledge_arrival` | 유지 | order_id | acknowledged | 도착 상태인지 | ✓ |
| 12 | `list_orders` | 변경 | limit | 주문 목록. **어르신도 자기 주문은 볼 수 있게** | 보호자에게는 공유 동의 범위 안에서만 | |
| 13 | `list_notifications` | 유지 | limit | 알림 | 권한 | |
| 14 | `get_approval_status` | 신규 | approval_id? | 대기/승인/거절/만료, 누가 언제 | — | ✓ |
| 15 | `prepare_approval_response` / `respond_approval` (보호자) | 신규 | approval_id, 승인·거절 → confirmation_id | 요청 내용 요약, confirm_question → 결과 | 보호자 권한, 한도, 결제 | |
| 16 | `get_settings`, `prepare_settings_change`, `apply_settings_change` | 변경 | 지금과 같음 | 지금과 같음 | **건강·알레르기 칸은 별도 확인 절차**(원문 10.4절): 누가 바꿀 수 있는지, 화면에서 한 번 더 확인할지 | |
| 17 | 메모리 읽기 | 신규(내부) | — | 프롬프트에 넣을 메모리(삭제·공유 꺼짐 반영) | 무엇을 넣어도 되는지 | ✓ |
| 18 | 메모리 쓰기 제안 | 신규(내부) | 연산 목록 + 근거 발화 + 출처 | 반영된 것 / 확인 대기로 둔 것 | 건강·알레르기는 바로 확정하지 않음, 충돌 처리 | ✓ |
| 19 | `open_screen` | 변경 | screen, 대상 id | — | 백엔드 호출이 아님 → 휴대폰으로 보내는 화면 이동 메시지(7절) | |

- 1·2·3·6·7·8·9·10·14번이 원문 10.5절의 "한도 안내, 승인 요청, 음식점·메뉴 검색, 실제 주문 상태, 정정·취소"에 대응한다.
- 수량·옵션(7번)은 지금 "항상 1인분"이다. 음성으로 수량을 받으면 숫자 오인식 위험이 있으므로 **확인 질문에 수량과 합계를 꼭 읽는다.**

### 4.4 백엔드가 결정해야 하는 것 (음성·LLM은 요청만)

| 결정 | 지금 어디서 하나 | v6 |
|---|---|---|
| 누가 말하고 있는가(신원·역할) | 접속자가 주소에 적음, 공용 접속 번호 | 로그인 세션 |
| 이 사용자가 이 일을 해도 되는가(역할, 가족 관계, 공유 동의) | 툴 목록 걸러내기 + 모의 앱 역할 확인 | 백엔드 권한 검사(화면 API와 같은 함수) |
| 알레르기·건강 제한 통과 여부 | 모의 앱 필터(`logic.py:269-286`) + 비서 쪽 메모리 검사(`memory.py:296-358`) | 백엔드 한 곳. 정보가 없으면 `unknown`(안전하다고 하지 않음). 메모리에서 나온 "탈 났던 음식"도 백엔드의 사용자 제한 정보로 관리 |
| 결제 한도·승인 필요 여부 | 없음 | 백엔드(준비 때 미리 보기, 실행 때 확정) |
| 주문 가능 여부(지역, 영업, 품절, 제휴 여부) | 판매 중지 표시뿐 | 백엔드 |
| 주문 상태 변경(접수·취소·도착 확인) | 모의 앱(시간표) | 백엔드 상태표 |
| 금액(합계·배달비·환불) | 메뉴값만 | 백엔드 |
| 확인 번호 발급·검증 | 모의 앱(메모리 안) | 백엔드(DB, 한 번만·만료·내용 고정) |
| 중요한 건강·알레르기 정보 변경 | 메모리는 LLM 연산으로 바로 바뀜 | 백엔드의 확인 절차를 거친 것만 확정 |
| 메모리에 무엇을 남기고 누구에게 보여 줄지 | 음성 서버의 JSON 파일, 접속 번호만 있으면 열람·교체 | 백엔드 메모리 모듈(본인 열람·삭제, 보호자는 동의 범위) |

### 4.5 음성 쪽에 남는 일

- 듣기·말하기(STT/TTS), 문장 단위 스트리밍, 첫마디, 다른 언어 걸러내기.
- 의도 파악과 툴 고르기(LLM), 빠른 경로(규칙), 되묻기 한 번 규칙.
- 확인 질문 읽기와 **예/아니요 판별**(`confirm.py`). 판별 결과와 대답 원문을 백엔드 실행 호출에 함께 넘긴다.
- 툴 결과를 쉬운 말로 읽기, 모르는 것은 모른다고 말하기.
- 범위 차단(등록 안 된 툴, 화면 조작).

## 5. 툴 계약 변경 (제안)

- 지금: `legacy/voice/docs/neulbab/tools.json` v0.5.0. 계약의 규칙상 툴 이름·인자 의미가 바뀌면 **메이저 버전**을 올린다(`legacy/voice/docs/neulbab/tool_contract.md:143`).
  `prepare_order`의 인자가 `menu_id` 하나에서 항목 목록으로 바뀌므로 **v1.0**으로 올린다.
- 새 계약 파일 위치는 역할 정의대로 `docs/voice/tool_contract.md`(+ 기계가 읽는 `tools.json`). 이번 작업의 쓰기 범위가 아니라서 만들지 않았다.
- 역할 이름: 지금은 `parent`/`guardian` 둘뿐이다. v6에는 아동·일반 사용자·음식점 관리자가 생긴다. 음성을 어느 역할까지 열지는 정해야 한다(초안: 어르신·보호자 먼저, 아동은 child-ux-specialist 요구사항에 따라 별도 검토).
- 오류 코드 추가 후보: `LIMIT_EXCEEDED`, `APPROVAL_REQUIRED`, `APPROVAL_PENDING`, `RESTAURANT_CLOSED`, `OUT_OF_DELIVERY_AREA`, `SOLD_OUT`, `NOT_PARTNERED`(제휴 전 음식점), `SAFETY_UNKNOWN`(안전 정보 없음), `CONSENT_REQUIRED`, `BACKEND_UNAVAILABLE`.
- `MENU_NOT_ALLOWED`는 지금 이유를 말해 주지 않는다("그 메뉴는…"). 메뉴 이름과 이유 코드를 함께 돌려주게 한다(기존 문서의 숙제: `legacy/voice/docs/neulbab/eval.md:152-153`).

## 6. 메모리 (memory-curator에게 넘기는 요구)

분석 문서 8절의 빈틈을 메우는 최소 요구다. 표 구조는 memory-curator와 DB 소유자가 정한다.

| 요구 | 이유(지금 상태) |
|---|---|
| 항목마다 id, 사용자, 종류(프로필/노트), 칸, 값 | 지금은 가족당 JSON 하나, 항목 id 없음 |
| **출처**: 본인이 말함 / 보호자가 말함·입력 / 주문 행동에서 계산 / LLM이 추정 | 프로필에 출처 없음(`memory.py:183-192`) |
| **생성 시각, 최근 수정 시각**(연도·시각 포함) | 노트에 "11월 16일" 글자뿐(`webapp/server.py:557`) |
| **확인 상태**: 확인됨 / 확인 안 됨 / 본인이 고침 / 철회됨 | 없음 |
| 충돌 때 옛 값을 지우지 않고 "대체됨"으로 남김, 근거 발화 연결 | `remove`는 글자가 같아야 하고 흔적이 없음(`memory.py:186-187`) |
| 일시적 기분("오늘은 생선 말고")은 프로필을 바꾸지 않고 노트·그 대화에만 | 구분 없음. 한 번 말하면 확정 |
| 불확실하면 다음 대화에서 한 번 되묻기("이제 생선은 안 드시는 걸로 기억할까요?") | 없음 |
| **건강·알레르기 칸은 LLM 연산으로 바로 확정하지 않음** → "확인 대기"로 두고 별도 확인 | 지금은 다른 칸과 똑같이 바뀜 |
| 항목 하나씩 삭제, 전체 삭제, 삭제하면 프롬프트·추천에서 바로 빠짐 | 노트 개별 삭제 없음. 통째 교체만 |
| 본인이 보고 고칠 수 있는 화면·음성 명령("나에 대해 뭘 기억해?", "그건 잊어 줘") | 없음 |
| 주문·취소·추천 거절 횟수를 선호에 반영하되 한 번으로 확정하지 않음 | 행동 반영 없음 |
| 외부 LLM에 대화를 보내는 것에 대한 고지·동의, 보내는 범위 최소화 | 대화 전문을 보냄 |

- 가져올 것: 연산 방식(추가/빼기/바꾸기/노트. 통째로 다시 쓰지 않음), 프롬프트에 넣는 형식(`memory.py:119-133`), 주문 전 경고 문장(`memory.py:309-333`), 평가 과제 50개.
- 기존 메모리 파일(`bapmajung_web/state/family.memory.json`, 노트 7개)을 새 구조로 옮길지는 CEO 확인이 필요하다(시연 중에 쌓인 실제 대화 기록일 수 있음).

## 7. 웹 연결과 화면 맞추기 (제안)

| 지금 | v6 |
|---|---|
| `/ws?role=&code=&demo=` — 공용 접속 번호, 역할은 접속자가 고름 | 로그인 세션으로 확인. 역할은 서버가 정함 |
| `sync`(설정·주문 통째로 내려보냄), `sync_up`(브라우저 값을 통째로 받아들임) | **둘 다 없앰.** 화면은 백엔드 API에서 읽는다. 음성으로 무언가 바뀌면 "바뀌었으니 다시 읽어라"는 짧은 알림만 보낸다(예: `{"type":"changed","what":"orders"}`) |
| `open_screen`은 서버 안의 이름만 바꿈 | 휴대폰으로 화면 이동 메시지를 보냄(예: `{"type":"ui","screen":"order_status","order_id":…}`) |
| 화면의 질문에 "네" → 위젯이 화면 버튼을 대신 누름 | 유지하되, 그 버튼이 부르는 것도 백엔드의 두 단계 API여야 함(브라우저 저장소에 주문을 만들지 않음) |
| `start`, `text`, `audio`, `speak`, `silence`, `state` / `say`, `audio`, `heard`, `thinking`, `listen`, `done`, `busy`, `error` | 유지(검증된 흐름). `state`는 백엔드에서 읽은 값으로 |
| `GET/PUT /api/memory`, `POST /api/reset`, `GET /api/check` | 백엔드의 권한 있는 API로 대체. 접속 번호 방식 폐기 |
| `--per-visitor`(브라우저마다 임시 가족) | 데모 계정·데모 음식점으로 대체. 공개 시연에서 방문자끼리 섞이지 않게 하는 요구는 유지(devops·privacy와 정함) |
| 원본 화면을 내보내며 글자·모양을 고쳐 끼움(`webapp/server.py:230-292`) | 새 화면(`web/`)에 위젯을 정식으로 넣음. 고쳐 끼우기는 가져오지 않음 |

- 위젯에서 가져올 것: 마이크 끝점 잡기 값, 손 안 대고 쓰기 흐름, 자기 목소리 안 듣기, 네/아니요 큰 버튼, Shadow DOM 분리(`widget.js`). frontend-engineer·accessibility-specialist와 맞춘다.

## 8. 모델 종료 일정과 대비

- 사실(출처와 표는 분석 문서 2.3절): `gpt-5` 2026-12-11, `gpt-4o-mini-tts`·`tts-1` 2027-01-06, `gpt-4o-mini-transcribe`·`whisper-1` 2027-02-26 종료 예정.
- 제안
  1. 모델 이름·목소리·속도를 코드 기본값에서 **환경 설정**으로 뺀다(지금은 `webapp/server.py:297`, `webapp/voice.py:36-42`에 박혀 있음).
  2. STT·TTS·LLM을 각각 갈아 끼울 수 있는 얇은 인터페이스로 둔다. 지금도 `transcribe(audio, mime) → 글`, `synthesize(text) → mp3` 두 함수뿐이라(`webapp/voice.py:63`, `:77`) 구조는 이미 맞다.
  3. 목소리 대체 모델은 Realtime API로 안내돼 있어 **호출 방식이 달라질 수 있다**(미확인). speech-engineer가 조사할 것: 대체 모델의 호출 방식·가격·한국어 품질·속도 조절, 그리고 다른 회사·로컬 대안.
  4. LLM 대체 모델에서 지금 프롬프트 형식("Thought / Action JSON")과 `reasoning_effort` 인자가 그대로 되는지 확인해야 한다(미확인).
  5. 어떤 모델로 가든 **유료 호출이 필요한 확인**이므로 CEO 승인 뒤에 한다. 승인 전까지는 가짜 STT/TTS·대본 에이전트 테스트(147개)와 모범 풀이 재생으로만 검증한다.
- API 키가 없거나 모델이 막혔을 때의 동작도 정해야 한다(제안: 음성 버튼을 숨기지 말고 "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"라고 정직하게 안내, 화면 주문은 그대로 동작).

## 9. 순서와 검증 기준 (제안)

| 단계 | 할 일 | 끝났다고 볼 조건(직접 돌린 숫자로) |
|---|---|---|
| 1 | `backend/app/voice/`로 코드 옮기기(2.3·2.4절), 패키지 추가 | 기존 테스트 **147개 통과**, 모범 풀이 30/30·23/23·50/50, 안전 위반 0 |
| 2 | 툴 계약 v1.0 초안(`docs/voice/`) — backend-engineer의 API 계약과 대조 | 계약 형식 테스트 통과, 툴마다 대응하는 백엔드 호출이 표로 있음 |
| 3 | `PlatformApp` 어댑터(읽기부터: 상황, 검색, 추천, 주문 상태, 한도) | 가짜 백엔드로 어댑터 단위 테스트, 실제 백엔드(테스트 DB)로 통합 테스트 |
| 4 | 쓰기 두 단계(주문·취소), 승인 요청 | "확인 없이 주문·취소가 나가지 않음", "한도 초과 시 승인 대기로 감", "알레르기 차단을 우회 못 함"을 테스트로. 같은 일을 화면 API로 했을 때와 결과가 같음 |
| 5 | 메모리를 백엔드 모듈로 교체(memory-curator) | 메모리 과제 50개 모범 풀이, 삭제한 항목이 프롬프트에 안 들어감, 건강 칸은 확인 전 미확정 |
| 6 | 웹 연결 교체(로그인 세션, `sync` 폐기), 새 화면에 위젯 | 브라우저 테스트(Playwright): 말로 주문 → 화면 반영, 화면 주문 → 음성이 상태를 앎 |
| 7 | 사용자별 속도·설명 수준, 사투리·모호한 말 평가 보강 | 설정이 TTS·지침에 반영되는 테스트. 실제 모델 평가는 CEO 승인 뒤 |

- 포트·실행 방식은 이후 지시서에서 받는다. 이번 작업에서는 서버를 띄우지 않았다.

## 10. 열려 있는 것

**다른 담당과 정할 것**
1. 어댑터가 백엔드를 부르는 방식((가) 함수 직접 / (나) HTTP)과 확인 번호를 어느 표에 둘지 — backend-engineer.
2. 확인 질문 문장을 백엔드가 만들지 음성 쪽이 만들지(화면 문구와 같아야 함) — backend-engineer, frontend-engineer.
3. 한도·승인 흐름의 상태 이름과 순서 — payment-engineer(`docs/04_payment_design.md`와 맞춤).
4. 메모리 구조와 건강·알레르기 확인 절차 — memory-curator, safety-checker, privacy-security-engineer(`docs/07_privacy_requirements.md` PR-13, PR-20과 맞춤).
5. 음성 기록(사용자가 한 말이 서버 기록에 남는 문제)과 외부 LLM 전송 고지 — privacy-security-engineer.
6. 아동 모드에서 음성을 열지 — child-ux-specialist.

**CEO 확인이 필요한 것**
1. **모델 교체**: `gpt-5`가 2026-12-11 종료 예정이라 "기존 모델 유지"(원문 10.5절)가 불가능하다. 어떤 모델로 갈지, 그 확인에 드는 유료 호출을 허용할지.
2. 실행 중인 시연 서버(8443)의 모델 설정을 바꿀지(읽기 전용이라 손대지 않았음. 그대로 두면 종료일 뒤 LLM이 필요한 음성 요청이 실패할 것으로 추정).
3. 실제 모델·실제 음성 평가(사투리 포함)를 할지와 예산. 사람 참여 평가는 사람이 있어야만 한다.
4. 음성 저장소 코드와 MobileWorld 파일을 공개 배포에 포함해도 되는지(2.5절).
5. 기존 메모리 파일을 새 시스템으로 옮길지(6절).
