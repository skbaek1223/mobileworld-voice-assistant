# 음성 툴 계약 v1.0 (밥마중 v6)

- 작업: T029 · 소유: voice-lead · 작성일: 2026-12-05 · 근거: `docs/03_api_contract.md` 18절, `docs/research/voice_integration_plan.md`
- 기계가 읽는 정의는 코드에 있다: `backend/app/voice/tools.py` 의 `TOOLS`(이름·역할·인자 JSON Schema). 이 문서와 다르면 코드를 고치고 이 문서를 맞춘다.
- 이전 계약(`legacy/voice/docs/neulbab/tools.json` v0.5.0)과 비교해 `prepare_order` 인자(메뉴 1개 → 메뉴+수량+대상), 역할(`parent` → `senior`)이 바뀌어 **메이저 버전 1.0** 이다.

## 1. 원칙

1. LLM 은 툴을 고르기만 한다. 권한·금액·한도·알레르기·주문 상태는 **서버가 정한다.** 툴은 로그인한 사용자의 세션으로 화면과 같은 API·서비스 함수를 부른다.
2. 쓰기는 두 단계: `prepare_*` → 서버가 확인 번호 발급(`action_confirmations`, 120초, 한 번만, 내용·상태에 묶임) → 확인 질문 → 사용자의 "네" → 세션이 짝 툴 실행.
   - **짝 툴(place_order, cancel_order, respond_approval, apply_settings_change)은 LLM 에게 보이지 않는다.** 확인 번호도 LLM 에게 주지 않는다.
   - 예/아니요는 LLM 없이 규칙으로 판별한다(`voice/confirm.py`). 애매하면 한 번 더 묻고, 또 애매하면 하지 않는다. 침묵은 "네"가 아니다.
   - 확인 질문을 읽은 뒤 내용(장바구니 금액·주문 상태·승인 상태·설정)이 바뀌었으면 `confirmation_stale` 로 거절한다.
3. 정보가 없으면(`null`) "확인된 정보가 없어요". 알레르기 정보가 없으면 "알레르기 정보가 확인되지 않았어요", 겹치지 않아도 "안전해요"라고 하지 않는다("가게가 알린 재료 기준").
4. 테스트 모드다. 주문 결과 문장에는 "테스트 주문이에요"를 붙인다.
5. 외부 LLM·TTS 로 말을 보내려면 그 사용자의 `voice_llm` 동의가 있어야 한다. 없으면 `error consent_required`.

## 2. 역할

| 역할 | 음성 | 비고 |
|---|---|---|
| senior | 열림 | 음식점 목록·검색 툴 없음(D28). 추천에서 고른다 |
| guardian | 열림 | 가족 구성원 대신 할 때 `for_user_id`(구성원의 user_id) |
| child | 닫힘(4403) | child-ux-specialist 결정 전까지 |
| general·merchant·admin | 닫힘(4403) | |

## 3. 툴 ↔ 서버 호출

| 툴 | 역할 | 부르는 것 | 확인 |
|---|---|---|---|
| `get_context` | S·G | `GET /api/me`, `GET /api/family`(보호자), `GET /api/orders/active` | — |
| `get_recommendations` | S·G | `GET /api/recommendations` | — |
| `search_restaurants` | G | `GET /api/restaurants` | — |
| `search_menus` | G | `GET /api/search` | — |
| `get_menu_detail` | S·G | `GET /api/menus/{id}` | — |
| `get_spending_limit` | S·G | 어르신 `GET /api/limits/me` / 보호자 `GET /api/family/members/{mid}/limits` | — |
| `prepare_order` → `place_order` | S·G | `POST /api/cart/quick` → 확인 번호 → (네) → `GET /api/cart` 대조 → `services.orders.create(via="voice")`(없으면 `POST /api/orders`) | 필수 |
| `get_order_status` | S·G | `GET /api/orders/{id}` 또는 `/api/orders/active` → 없으면 `/api/orders?limit=1` | — |
| `prepare_cancel` → `cancel_order` | S·G | `GET /api/orders/{id}`(`cancel_mode`) → (네) → `POST /api/orders/{id}/cancel` | 필수 |
| `acknowledge_arrival` | S | `POST /api/orders/{id}/ack` | 없음(되돌릴 것이 없는 알림) |
| `list_orders` / `list_notifications` | S·G | `GET /api/orders` / `GET /api/notifications` | — |
| `get_approval_status` | S·G | `GET /api/approvals[/{id}]`(보호자), 어르신은 진행 중 주문의 `approval` | — |
| `prepare_approval_response` → `respond_approval` | G | `GET /api/approvals/{id}` → (네) → `POST …/approve` 또는 `…/reject` | 필수 |
| `get_settings` | S·G | `GET /api/ui-settings`(구성원은 `/api/family/members/{mid}/ui-settings`) | — |
| `prepare_settings_change` → `apply_settings_change` | S·G | 허용 값은 `services.ui_settings.validate` → (네) → `PUT /api/ui-settings` | 필수 |
| `open_screen` | S·G | 서버 호출 없음 → `{"type":"ui", "screen", "order_id"?}` | — |

- 건강·알레르기·메모리 쓰기는 이번 계약에 **넣지 않았다**(음성으로는 읽기만, 바꾸는 것은 화면에서 본인·보호자 확인 — 원문 10.4). 메모리 쓰기 제안 툴은 미구현.
- 계약 주소가 서버에 아직 없으면(개발 중) 부르지 않고 `backend_unavailable` "그 기능은 아직 준비 중이에요. 화면을 눌러 주세요".

## 4. 봉투와 오류

- 성공 `{"ok": true, "data": {...}, "say": "읽어 줄 문장"}` / 실패 `{"ok": false, "error": {"code", "message"}}`. 예외를 세션에 던지지 않는다.
- 오류 코드는 API 계약의 코드를 그대로 쓴다(예: `limit_daily_exceeded`, `restaurant_not_orderable`, `allergy_unknown`, `approval_expired`, `cannot_cancel`).
  음성 전용: `unknown_tool`(범위 밖·짝 툴), `wrong_role`, `invalid_argument`(인자 형식), `confirmation_invalid`, `confirmation_stale`, `backend_unavailable`, `no_order`, `no_member`.
- 금액을 받는 인자는 없다(서버가 계산). 모르는 인자는 `invalid_argument`.

## 5. 웹소켓 `/ws/voice?slot=<slot>`

- 인증: 쿠키 세션(`bm_sid` 또는 `bm_sid_<slot>`). 없거나 끝났으면 닫기 4401, 역할이 안 되면 4403.
- 올림: `start {tts?: bool}` `text {text}` `audio {data: base64, mime}` `speak {text}` `silence`.
- 내림: `say {text, expects?: "yes_no"}` `audio {data, mime: "audio/mpeg"}` `heard` `thinking` `listen` `done` `busy` `error {code, message}` `changed {what}` `ui {screen, order_id?}`.
- 키가 없거나 모델을 쓸 수 없으면 `GET /api/voice/config` 의 `available: false`, 웹소켓은 `error no_api_key|model_unavailable` + "지금은 말로 하기가 어려워요. 화면을 눌러 주세요". 화면 주문은 그대로 된다.

## 6. 모델(환경 변수, D10 — 교체는 C01 결정 뒤)

`BM_VOICE_LLM_MODEL`(기본 gpt-5), `BM_VOICE_REASONING_EFFORT`(minimal), `BM_VOICE_STT_MODEL`(gpt-4o-mini-transcribe) / `_FALLBACK_MODEL`(whisper-1),
`BM_VOICE_TTS_MODEL`(gpt-4o-mini-tts) / `_FALLBACK_MODEL`(tts-1), `BM_VOICE_TTS_VOICE`(cedar), `BM_VOICE_LLM_BASE_URL`, `BM_VOICE_ENABLED`, `OPENAI_API_KEY`(있는지만 본다).
테스트 환경(`BM_ENV=test`)에서는 키가 있어도 진짜 모델을 만들지 않는다.
