# 03. 밥마중 플랫폼(v6) API 계약

- 작업: T016 · 소유: **backend-engineer**(이 문서는 소유자만 고친다. 바꿀 것은 `docs/agents/change_requests.md` 에 한 줄) · 작성일: 2026-12-04 · 버전 0.3(T033 통합 수정 2026-12-05: 모든 절 구현, 변경 요청 반영 — 절마다 "T033 반영" 줄)
- 반영한 결정: D05·D09~D13, **D16~D28**(취소 규칙, 한도 기본값, 세션 길이, 서비스 지역, candidate 공개, 공유 범위 설정 없음, 화면 역할 분리). 요구사항 번호는 `docs/01_product_requirements.md`(FR-001~165).
- 화면 담당은 이 문서만 보고 만든다. 구조·권한 표·상태 기계는 `docs/03_architecture.md`, 표 구조는 `backend/app/db/schema.sql`.
- 상태 표시: **[구현]** 지금 서버에 있고 테스트가 있다 / **[계약]** 모양만 정했다. 담당자가 만들기 전에는 **404** 다(가짜 응답 없음).
  2026-12-05(T033) 기준 4~19절 모두 [구현]이다. 절 제목의 [계약] 표시는 처음 정한 기록으로 두고 아래 표가 지금 상태다.
  [계약] 인 절은 담당자가 구현하면서 칸을 더할 수 있다(이름을 바꾸거나 빼려면 변경 요청).
- 개발 중 자동 문서: 서버를 띄우고 `/api/docs`(운영 환경에서는 꺼짐). 이 문서와 다르면 **이 문서가 기준**이고, 다른 점은 버그로 고친다.

| 절 | 도메인 | 담당 | 상태 |
|---|---|---|---|
| 4 | 서비스 정보·상태 확인 | backend-engineer | [구현] |
| 5 | 인증·세션·내 정보 | backend-engineer | [구현] |
| 6 | 가족·구성원·초대 번호·연결 동의 | backend-engineer | [구현] |
| 7 | 화면 설정 | backend-engineer | [구현] |
| 8 | 이벤트·알림·도움 요청 | backend-engineer | [구현] |
| 9 | 주소·서비스 지역 | backend-engineer | [구현] |
| 10 | 음식점·메뉴·검색·즐겨찾기·리뷰 (catalog) | backend-engineer | [구현] |
| 11 | 장바구니·주문·아동 요청·쿠폰·문의 (cart, orders) | backend-engineer | [구현] |
| 12 | 음식점 관리자 (merchant) | merchant-system-engineer | [구현] |
| 13 | 한도·승인 (limits, approvals) | payment-engineer | [구현] |
| 14 | 결제·환불·웹훅 (payments) | payment-engineer | [구현] |
| 15 | 배달 (delivery) | delivery-integration-engineer | [구현] |
| 16 | 추천·개인화 항목·메모리 (personalization, memory) | personalization-engineer, memory-curator | [구현] |
| 17 | 개인정보 (privacy) | privacy-security-engineer | [구현] |
| 18 | 음성 (voice) | voice-lead, speech-engineer | [구현] |
| 19 | 운영자 (admin) | backend-engineer | [구현] |

---

## 1. 공통 규칙

### 1.1 주소와 형식
- API 는 전부 `/api/...`, 요청·응답은 JSON(UTF-8). 쓰기 요청은 `Content-Type: application/json`.
- 화면: `/`(역할 선택·로그인) `/app/` `/senior/` `/child/` `/guardian/` `/merchant/` `/admin/` `/shared/`(공통 CSS·JS). 서버가 `web/` 를 정적으로 준다.
- 시각: UTC 글자 `2026-12-04T03:00:00.000Z`. 화면이 한국 시간으로 바꿔 보여 준다. 날짜만 필요한 곳은 `YYYY-MM-DD`(한국 날짜).
- 금액: 원 단위 정수. **화면은 금액을 보내지 않는다**(메뉴 id·수량·옵션 id 만). 응답의 금액은 서버가 계산한 값이다.
- id: 주문 `ord_…`, 결제 `pay_…`, 환불 `rfd_…`, 승인 `apr_…` 은 **글자**, 그 밖은 **정수**. 받은 값을 그대로 다시 보낸다.
- 값이 없거나 확인하지 못했으면 `null` 이다. `null` 을 "없음/안전함"으로 보여 주지 않는다("확인된 정보가 없어요").
- 모르는 칸을 보내면 400(`invalid_request`)이다. 응답에 새 칸이 생길 수 있으니 화면은 모르는 칸을 무시한다.

### 1.2 로그인 상태(쿠키)
- 로그인하면 서버가 `bm_sid` 쿠키(HttpOnly, SameSite=Lax, HTTPS 에서는 Secure)를 준다. 화면 JS 는 토큰을 볼 수 없고 볼 필요도 없다. `fetch` 는 같은 주소라 쿠키가 자동으로 간다.
- **역할은 서버가 세션에서 읽는다.** 요청에 역할을 적어 보내는 칸은 없다.
- 한 브라우저에서 두 역할을 같이 쓰려면(나란히 보기) 요청마다 `X-BM-Slot: app|senior|child|guardian|merchant|admin` 헤더를 붙인다. 그러면 쿠키 이름이 `bm_sid_<slot>` 으로 나뉜다. 권장: 각 화면 폴더의 JS 가 자기 slot 을 항상 붙인다(`/senior/` → `senior`). 웹소켓은 헤더를 못 붙이므로 `?slot=senior`.
- 로그인이 필요하면 401 `not_authenticated`, 세션이 끝났으면 401 `session_expired` → 화면은 로그인으로 보낸다. 만료 시각은 `GET /api/me` 의 `session` 에 있다.
- 다른 사이트에서 보낸 쓰기 요청은 403 `csrf_origin`(브라우저의 `Origin` 이 우리 주소가 아닐 때).

### 1.3 오류 모양
```json
{"error": {"code": "invalid_member", "message": "구성원 정보를 다시 확인해 주세요", "fields": {"display_name": "이름(부를 이름)을 넣어 주세요"}}}
```
- `message` 와 `fields` 의 글자는 화면에 그대로 보여도 되는 쉬운 한국어다. 화면의 분기는 `code` 로 한다.
- `fields` 는 입력 칸별 안내(있을 때만). 429 에는 `retry_after_sec` 과 `Retry-After` 헤더, 500 에는 `request_id` 가 더 있다.

| HTTP | code | 뜻 |
|---|---|---|
| 400 | `invalid_request` / `invalid_json` | 칸이 틀렸거나 모르는 칸이 있음 / JSON 이 아님 |
| 401 | `not_authenticated` / `session_expired` | 로그인 필요 / 세션 끝남 |
| 403 | `forbidden_role` | 이 역할은 할 수 없음 |
| 403 | `child_cannot_change` | 아동 계정은 설정·연결을 바꿀 수 없음(보호자가 관리) |
| 403 | `link_not_active` | 가족 연결이 아직 안 됨(어르신 본인이 받아들이기 전) |
| 403 | `csrf_origin` | 다른 사이트에서 온 쓰기 요청 |
| 404 | `not_found` | 없음. **다른 가족·다른 가게의 것도 404**(있는지 알려 주지 않는다) |
| 405 | `method_not_allowed` | 주소는 있는데 방식이 다름 |
| 409 | `invalid_transition` | 지금 상태에서는 그렇게 바꿀 수 없음(그 사이 다른 요청이 먼저 바꿨을 때도) |
| 409 | `idempotency_in_progress` | 같은 멱등키 요청을 처리 중 |
| 422 | `idempotency_key_reused` | 같은 멱등키로 다른 내용을 보냄 |
| 429 | `rate_limited` | 여러 번 틀려서 잠시 막힘 |
| 500 | `server_error` | 서버 문제. 화면: "잠깐 문제가 생겼어요…" (아동 화면: "보호자님께 알려주세요") |

도메인별 오류 코드는 각 절에 있다. 한도·규칙 때문에 주문이 막힐 때의 코드는 3.1 에 모았다.

### 1.4 멱등키
`POST /api/orders`, 결제·취소·환불 요청에는 `Idempotency-Key` 헤더가 **필수**다(화면이 버튼을 누를 때 무작위 값 하나를 만들고, 다시 보낼 때 같은 값을 쓴다. 200자 이하).
같은 키 + 같은 내용 → 처음 응답을 그대로 / 같은 키 + 다른 내용 → 422 / 처리 중 → 409 / 키 없음 → 400 `idempotency_key_required`.

### 1.5 목록 넘기기
최신이 앞. `?limit=`(기본 20~30, 최대 100) + `?before=<마지막으로 받은 항목의 id>`. 응답에 `has_more` 가 있으면 더 있다.

### 1.6 테스트·데모 표시(헌장 2-3·2-4)
- 서비스 전체가 테스트 모드다: `GET /api/meta` 의 `test_mode: true`, `test_notice`. 주문·결제·배달 응답에는 `is_test: true` 가 있다 → 화면은 "테스트 결제", "테스트 주문"을 표시한다.
- 음식점 `status="demo"` → "데모 가게" 표시. `status="candidate"` → "입점 준비 중(주문 불가)". 사진의 `image_is_example: true` → "예시 이미지".
- 리뷰·평점이 없으면 `rating: null` 이고 화면은 별점을 그리지 않는다. 데모 주문의 리뷰는 `is_demo: true`.

### 1.7 실시간
`GET /api/events?after=<id>` 를 `poll_interval_ms`(기본 3초, 3~5초 범위에서만 바꾼다)마다 부른다(8절). 화면이 안 보일 때는 멈춘다. SSE·웹소켓은 쓰지 않는다(D05, 음성만 웹소켓).

**상태 반영 10초 안(FR-050, FR-069 — 설계값)**: 상태가 바뀌면 같은 트랜잭션에서 이벤트가 쌓이고, 받는 화면은 다음 폴링(최대 `poll_interval_ms`)에 그것을 받아 해당 API 를 한 번 다시 읽는다. 그래서 지연은 `폴링 간격 + 다시 읽는 시간`이고, 폴링 간격을 5초 이하로 두면 10초 안에 든다. 실제 값은 브라우저 테스트로 재서 기록한다(QA).

---

## 2. 자료 모양

응답에 되풀이해 나오는 모양이다. `?` 는 없을 수 있음(`null`).

**User** `{id, role, login_id?, display_name, child_age_band?, managed, is_demo, home_path, created_at}`
- `role`: `general|senior|child|guardian|merchant|admin`. `child_age_band`: `preschool|lower_elementary`(아동만). `managed`: 보호자가 만든 계정. `home_path`: 그 역할의 첫 화면(`/senior/` 등).

**Me** `{user: User, session: {id, kind, expires_at, idle_expires_at}, family?: {id, name, member_id, member_role, link_status}, ui_settings: UiSettings, test_mode: true}`
- `session.kind`: `password|device|demo`. `idle_expires_at` 은 쓰지 않으면 끝나는 시각(쓸 때마다 늘어남), `expires_at` 은 무조건 끝나는 시각.

**Member**(보호자가 보는 구성원) `{id, user_id, member_role, display_name, relation_label?, guardian_title?, child_age_band?, status, device_count, invite?: {expires_at}, is_demo, created_at}`
- `member_role`: `senior|child`. `status`: `invited`(프로필만) → `pending_consent`(기기 연결됨, 어르신 본인 동의 대기) → `active`. 해제되면 목록에서 빠진다.
- `id` 는 구성원 id(`member_id`), `user_id` 는 그 사람의 사용자 id. **`for_user_id` 를 받는 API 에는 `user_id` 를 보낸다.**

**FamilyLink**(구성원 본인이 보는 연결) `{id, status, member_role, guardian_title?, guardians: [{display_name}], needs_consent, can_unlink, monitoring_notice}`
- `monitoring_notice: true`(연결이 active)면 화면에 "보호자가 주문 내역을 볼 수 있어요"를 보인다(아동 UX T-14, 어르신 화면도 같다). `can_unlink`: 어르신은 true, 아동은 false.

**Invite** `{code, code_display, expires_at, ttl_sec, single_use: true}` — `code` 는 숫자 8자리, 이 응답에서 **한 번만** 보인다.

**UiSettings** `{font_scale, button_scale, voice_rate, voice_enabled, voice_autoplay, updated_at?}` — 허용 값은 7절.

**Session** `{id, kind, device_label, created_at, last_seen_at, expires_at, current}`

**Event** `{id, type, payload, created_at, notify, title?, body?, read}`

**HelpRequest** `{id, member_id, display_name, screen?, order_id?, status: sent|seen|resolved, created_at, seen_at?}`

**Address** `{id, user_id, label, sigungu?, dong?, detail, entrance_note?, in_service_area, is_default, is_demo, created_at}` — 주소는 "구·동 고르기 + 상세 주소"다(D24). `in_service_area: false` 면 "서비스 준비 지역".

**Restaurant** `{id, name, status, status_label, is_demo, category?, service_category?, description?, road_address?, orderable, not_orderable_reason?, open_now?, hours_text?, hours: [{weekday, open_time, close_time, break_start?, break_end?, closed}], delivery_available?, takeout_available?, min_order_amount?, delivery_fee?, prep_minutes_default?, demo_auto_progress, image_url?, image_is_example, rating?: {average, count, is_demo}, is_favorite, source?: {url, type, second_url?, verified_date, verify_status, notes?}}`
- `status`: `candidate|contacted|onboarding|partner|demo`. `orderable` = (partner 또는 demo) + 운영자 승인 + 영업 중 + 일시 중지 아님.
- `not_orderable_reason`: `not_partner`(입점 준비 중) / `not_approved` / `closed`(영업 시간 아님) / `hours_unknown` / `paused`.
- `delivery_available`·`min_order_amount`·`delivery_fee` 가 `null` 이면 **확인하지 못함**이다(없다는 뜻이 아니다 — 0원으로 보여 주지 않는다). `source` 는 조사한 실제 음식점의 출처(데모 가게는 `null`). `service_category`: 죽 / 한식·백반 / 국밥·탕 / 생선구이 / 도시락 / 국수·면 / 분식 / 기타.
- 목록에서는 `hours`·`source.notes` 를 뺀 짧은 모양이 온다.

**Menu** `{id, restaurant_id, restaurant_name, code?, name, description?, price?, category?: {id, name}, food_category?, tags: [..], allergens?: [..], allergen_status, is_available, sold_out, orderable, not_orderable_reason?, allergy_check?: AllergyCheck, option_groups: [OptionGroup], nutrition?: Nutrition, health_check?: HealthCheck, image_url?, image_is_example, source?: {url, type, verified_date, verify_status, price_note?}}`
- `allergen_status`: `declared`(가게가 알린 목록. 빈 목록이면 "표시할 재료 없음이라고 알림") / `unknown`(정보 없음, `allergens: null`).
- `not_orderable_reason`: `restaurant_not_orderable|unavailable|sold_out|price_unknown|allergy_blocked|allergy_unknown|health_blocked|not_allowed`(보호자 허용 목록 밖).
- `price: null` = 가격 미확인(주문 불가). `code` 는 데모 메뉴의 옛 id(`m01`~`m12`) — 그림 대응에 쓸 수 있다.
- candidate 음식점의 메뉴에는 `source` 가 꼭 있다 → 화면은 메뉴마다 "조사 출처·확인 날짜"와 `price_note`(예: "매장별로 다를 수 있음")를 보인다(D26). 가격은 조사 시점 값이다.

**AllergyCheck** `{result: blocked|unknown|not_listed, matched: [..], info: declared|unknown}` — 보는 사람(또는 `for_user_id`)의 알레르기 기준.
- `blocked` 겹침 → 주문 불가. `unknown` 메뉴에 정보 없음 → "알레르기 정보가 확인되지 않았어요". `not_listed` 가게가 알린 재료와 안 겹침 → **"안전해요"라고 쓰지 않는다**("가게가 알린 재료 기준").

**OptionGroup** `{id, name, min_select, max_select, options: [{id, name, price_delta, is_available}]}`

**Nutrition** `{kcal?, sodium_mg?, sugars_g?, protein_g?, potassium_mg?, confidence: verified|medium|low|none, is_estimate, basis?, sources: [{name, url}], disclaimer}` — `verified` 가 아니면 추정치로 표시. `null` 값은 "모름".

**HealthCheck** `{ok, items: [{condition_id, key, value?, limit, result: ok|over|unknown|missing_tag}], disclaimer}` — 기준은 의학적 기준이 아니다(고지 문구를 같이 보인다).

**Cart** `{id, for_user_id, restaurant?: Restaurant, fulfillment: delivery|pickup, address?: Address, request_note?, items: [CartItem], amounts: Amounts, coupon?: UserCoupon, checks: {can_order, problems: [{code, message, item_id?}]}, limit?: LimitPreview, is_test: true}`

**CartItem** `{id, menu_id, name, quantity, unit_price, options: [{group, name, price_delta}], options_amount, line_amount, orderable, not_orderable_reason?, allergy_check?}`

**Amounts** `{items_amount, delivery_fee, discount_amount, total_amount}` — `total = items + delivery_fee − discount`.

**LimitPreview** `{allowed, block_code?, requires_approval, approval_reasons: [..], payment_mode?, remaining?: {per_order?, daily?, weekly?, monthly?}}` — 3.1 참고. 아동 응답에는 `remaining` 이 없다.

**Order** `{id, status, status_label, status_desc, timeline_step?, is_active, is_test: true, user: {id, display_name}, placed_by: {id, display_name}, ordered_by: self|guardian, via: app|voice, restaurant: {id, name, is_demo}, fulfillment, items: [OrderItem], amounts: Amounts, address_text?, request_note?, est_prep_minutes?, est_ready_at?, accept_deadline_at?, cancel_mode: direct|request|none, cancel_request?: {status: pending|approved|rejected, requested_at, reason?, resolved_at?}, cancel?: {reason_code?, reason_text?, at}, refund_pending, acknowledged_at?, approval?: {id, status, expires_at, reasons}, payment?: {id, status, next_action}, delivery?: Delivery, history: [{from?, status, label, actor_type, reason_code?, at, demo_auto}], review_id?, created_at, updated_at}`
- `status`: `awaiting_approval|awaiting_payment|paid|accepted|cooking|ready|delivering|delivered|picked_up|approval_rejected|approval_expired|payment_failed|canceled|store_rejected`(아키텍처 4절). `status_label`·`status_desc` 는 쉬운 말(예: "조리중" / "가게에서 음식을 만들고 있어요").
- `timeline_step`: 기존 4단계 그림(0 접수 · 1 조리중 · 2 배달중 · 3 도착)에서의 위치. 대기·종료 상태는 `null`.
- `history[].demo_auto: true` 면 "데모 자동 진행"으로 넘어간 단계다(화면에 표시).
- `cancel_mode`(D16): `direct` = 지금 누르면 바로 취소(결제했으면 전액 환불) / `request` = 음식점이 접수한 뒤라 **취소 요청**만 보낼 수 있다(음식점·운영자가 승인해야 취소) / `none` = 조리가 시작돼 앱에서는 취소할 수 없다(문의·도움 요청으로).
- `accept_deadline_at`: 상태가 `paid` 일 때, 음식점이 이 시각까지 접수하지 않으면 자동 취소·환불된다(D22, 기본 5분).
- 목록에서는 `items` 가 `[{name, quantity}]`, `history` 없음.

**OrderItem** `{menu_id?, name, quantity, unit_price, options: [{group, name, price_delta}], options_amount, line_amount}`

**ChildRequest**(아동에게 보이는 주문) `{id, status: requested|approved|rejected|expired|ordered|canceled, items: [{menu_id, name, image_url?}], order_status_label?, timeline_step?, message_key, is_test: true, created_at}` — **금액·결제·보호자 정보가 없다**(아동 UX 6절). `message_key` 는 아동 문구표의 열쇠(`sent|approved|rejected|limit|closed_time|sold_out|expired|test`).

**Approval** `{id, order_id, status: pending|approved|rejected|expired|superseded|canceled, reasons: [child_always|threshold|over_limit|payment_request|same_item_qty], amount, requester: {user_id, member_id, display_name}, restaurant: {id, name}, items: [{name, quantity, line_amount}], expires_at, responded_at?, reject_reason_code?, created_at, is_test: true}`

**LimitSettings** `{member_id, member_user_id, per_order_max?, daily_max?, weekly_max?, monthly_max?, approval_threshold?, always_require_approval, require_approval_each_order, always_require_approval_locked, auto_approve_within_limits, over_limit_action: block|request_approval, allowed_hours?: [{days: [0..6], start: "HH:MM", end: "HH:MM"}], restaurants_mode: all|allowlist, allowed_restaurant_ids: [..], menus_mode: all|allowlist, allowed_menu_ids: [..], excluded_menu_ids: [..], paused, payment_revoked_at?, approval_ttl_min, re_request_wait_min, week_start, same_item_qty_threshold?, updated_at?}` — 요일 0=월. **T036(D30)**: `require_approval_each_order`("주문마다 내 허락 받기") = `always_require_approval` 과 같은 값(둘 중 어느 이름으로 보내도 된다). 기본 꺼짐, 미취학도 끌 수 있다 → `always_require_approval_locked` 는 항상 `false`. `auto_approve_within_limits` 는 더 이상 쓰지 않는다(값은 남김). `excluded_menu_ids` = 빼는 메뉴(D31, 어르신·아이 모두, `menus_mode` 와 상관없이 항상 막힘). **T039(D34)**: `same_item_qty_threshold` = 같은 메뉴 몇 개부터 보호자 승인인지(정수 2~20, 기본 3, `null` = 끄기). 한도를 정한 적 없는 구성원도 3 으로 본다. `PUT …/limits` 로 바꾸며, 범위 밖·정수가 아니면 **422** `invalid_limits`(`fields.same_item_qty_threshold`). **T041(D35)**: 읽기 전용 칸 `allowed_menus: [MenuChoice]`(고른 메뉴의 확인된 정보, `allowed_menu_ids` 순서) · `child_menu_set`(아이면 고른 메뉴(빼는 메뉴 제외)가 하나라도 있는지 true/false, 어르신은 `null`).

**MenuChoice**(T041, D35 — 보호자가 구성원 메뉴를 고를 때) `{id, name, restaurant_id, restaurant_name, is_demo, price, description?, allergens?: [..](null=정보 없음), allergen_status: declared|unknown, allergen_source?: {kind: store_declared|demo_data, label, url?, verified_date?}(정보 없으면 null), allergy_check, selectable, not_selectable_reason?: allergy_blocked|allergy_unknown, image_url?, image_is_example, nutrition: null, nutrition_note, picked?, excluded?}` — **`nutrition` 은 항상 `null`**: 당류·지방 등 수치는 출처 있는 자료가 없어 지어내지 않는다(화면은 `nutrition_note` "영양 정보 없음"을 보여 준다). `picked`·`excluded` 는 후보 목록에서만.

**LimitStatus** `{per_order_max?, daily?: {max, used, remaining}, weekly?: {…}, monthly?: {…}, approval_threshold?, paused, orderable_now, block_code?, next_allowed_at?}`

**Payment** `{id, order_id, status: pending|confirming|unknown|paid|partial_refunded|refunded|failed|expired|canceled, is_test: true, provider: mock|toss_test, mode: guardian_present|stored_method, amount, refunded_amount, method_label?, next_action: none|open_checkout|wait, checkout?: {kind: sdk|redirect|none, params, expires_at}, message_key?, refunds: [Refund], created_at, paid_at?}` — `message_key`: `payment.declined|payment.expired|payment.checking|payment.unavailable`. PG 오류 코드는 보호자·운영자 응답에만 있다.

**Refund** `{id, payment_id, amount, reason, status: processing|unknown|done|failed, created_at, done_at?, is_test: true}`

**Delivery** `{adapter: test|restaurant_self, is_test, status: requested|assigned|picked_up|delivered|failed|canceled, eta_at?}`

**ProfileItem** `{id, user_id, kind, key, value, source, confirm_status, is_sensitive, effective, expires_at?, superseded_by_id?, created_at, updated_at}`
- `kind`: `basic|food_like|food_dislike|recent_preference|category_pref|tag_pref|required_tag|restaurant_pref|price_pref|time_pattern|allergy|health_condition|dietary_restriction|voice_pref|note`
- `source`: `self_stated|guardian_entered|expert_entered|behavior|llm_inferred|import_legacy`. `confirm_status`: `confirmed|unconfirmed|pending_confirmation|self_corrected|retracted|superseded`.
- `effective`: 지금 추천·주문 검사에 쓰이는지(서버가 계산).

**Review** `{id, order_id, restaurant_id, author_name, rating, body?, is_demo, merchant_reply?, merchant_replied_at?, created_at, mine}`

**Inquiry** `{id, target: platform|restaurant, restaurant_id?, order_id?, category, title, status: open|answered|closed, messages: [{author_role, body, created_at, mine}], created_at, updated_at}`

**UserCoupon** `{id, name, kind: amount|percent|delivery_fee, value, max_discount?, min_order_amount, restaurant_id?, ends_at?, status: available|used|expired, is_demo}`

---

## 3. 도메인 사이의 접점(서버 안에서 서로 부르는 함수)

HTTP 가 아니라 파이썬 함수다. 자료형은 `backend/app/core/contracts.py` 에 있다(구현 없음). 이 절은 **확정**이다 — 양쪽이 이 모양을 믿고 따로 개발한다.

### 3.1 주문 만들기 ↔ 한도·승인·결제 (D13)

순서: **한도 예약 → (필요하면) 보호자 승인 → 결제 → 확정/해제.** 주문당 진행 중 결제 1건, 멱등키.

| 함수(구현: payment-engineer) | 부르는 쪽·시점 | 인자 | 돌려주는 값 | 예외 |
|---|---|---|---|---|
| `limits.check_and_reserve(conn, draft)` | 주문 만들기 **트랜잭션 안**(orders·order_items 를 넣은 직후) | `draft: OrderDraft` | `LimitDecision` — `limit_reservations` 에 `held` 1줄을 만든 뒤 | `LimitBlocked(code, message)` (HTTP 409). 예약을 만들지 않는다. 커밋·롤백은 부른 쪽이 한다 |
| `limits.preview(conn, *, user_id, placed_by_user_id, restaurant_id, menu_ids, total_amount)` | 장바구니 조회, 추천 4단계, 음성 `prepare_order` | 이름 그대로 | `LimitPreview` (읽기만) | 던지지 않는다 |
| `limits.allowed_menu_ids(conn, user_id, restaurant_id=None)` | 아동 메뉴 목록, 추천 | | 허용 메뉴 id 집합 또는 `None`(제한 없음) | — |
| `approvals.create_for_order(conn, draft, decision)` | 같은 트랜잭션, `decision.requires_approval` 일 때 | | 승인 요청 공개 id(`apr_…`). 보호자에게 `approval.requested` 이벤트 | — |
| `approvals.cancel_for_order(conn, order_id, *, reason)` | 주문 취소 트랜잭션 안 | | 없음(대기 중 승인을 `canceled` 로) | — |
| `payments.after_order_created(order_id, *, conn=None)` | 주문 트랜잭션을 **커밋한 뒤**(트랜잭션 밖). 부르는 쪽은 `conn=` 으로 자기 연결을 넘긴다(DB 위치를 알리려고 — T033). 안 넘기면 같은 프로세스에서 마지막으로 본 DB | | `PaymentNext{next_action, payment_id?, approval_id?}` | 던지지 않는다(실패는 결제 상태로) |
| `payments.on_order_canceled(conn, order_id, *, by_user_id, reason)` | 주문 취소 트랜잭션 안 | | 없음(결제 전이면 진행 중 결제 `canceled`, 예약 `released`) | — |
| `payments.request_full_refund(order_id, *, reason, requested_by_user_id, conn=None)` | 결제 후 취소·거절을 **커밋한 뒤**. 주문·가게·운영자 쪽은 모두 `conn=` 을 넘긴다(T033) | | `{refund_id, status}` | 던지지 않는다(정리 작업이 이어받는다) |

`OrderDraft` `{order_id, public_id, user_id(먹을 사람 — 한도 기준), placed_by_user_id, ordered_by, family_id?, restaurant_id, menu_ids, total_amount, snapshot_hash, via}`

`LimitDecision` `{reservation_id, payer_user_id, payment_mode: stored_method|guardian_present, requires_approval, approval_reasons, remaining?, expires_at}`
- `payer_user_id`: 결제 책임자. 가족 구성원이면 보호자, 일반 사용자·보호자 본인 주문이면 본인. **아동은 될 수 없다.**
- `payment_mode`: `guardian_present` = 결제 책임자가 결제창에서 직접 인증(일반 사용자 본인 결제도 이 값), `stored_method` = 미리 동의한 테스트 결제수단으로 자리에 없어도 결제(`mock` 에서만).

`LimitBlocked.code`(= API 오류 코드, HTTP 409. 화면·음성은 이 코드로 문구를 고른다)

| code | 뜻 | 아동 화면 문구 열쇠 |
|---|---|---|
| `no_payer` | 결제 책임자가 없음(가족 연결 전) | — |
| `payment_paused` / `payment_revoked` | 보호자가 결제를 일시 중지 / 권한 해제 | `closed_time` |
| `outside_allowed_hours` | 주문 가능한 시간이 아님 | `closed_time` |
| `restaurant_not_allowed` / `menu_not_allowed` | 보호자가 허용하지 않은 가게·메뉴. **아이(D35)는 `menus_mode` 와 상관없이('all' 이어도) 고른 메뉴 밖이면 `menu_not_allowed`** | — (목록에 안 나옴) |
| `child_menu_not_set` | **(T041, D35)** 아이에게 보호자가 고른 메뉴(빼는 메뉴 제외)가 하나도 없음. 아이는 아무것도 주문할 수 없다. `core/contracts.LIMIT_BLOCK_CODES` 에는 아직 없어 `LimitBlocked` 가 아니라 같은 모양의 409 `ApiError` 로 던진다(change_requests) | `menu_not_set`(새 열쇠 — 문구는 프론트: "보호자에게 음식을 골라 달라고 해요") |
| `limit_per_order_exceeded` `limit_daily_exceeded` `limit_weekly_exceeded` `limit_monthly_exceeded` | 한도 초과(보호자 설정이 '차단'일 때. '승인 요청'이면 막지 않고 `requires_approval`) | `limit` |
| `re_request_too_soon` | 같은 요청을 다시 보내기까지 기다리는 시간 | `sent` |

`approval_reasons`: `child_always`(미취학은 항상, 저학년은 자동 승인을 켜지 않았으면) · `threshold`(기준 금액 이상) · `over_limit`(한도 초과 + 설정이 승인 요청) · `payment_request`(무인 결제를 쓸 수 없어 보호자가 직접 결제) · `same_item_qty`(D34, T039: 메뉴마다 이번 주문 수량 + 최근 60분 안 그 구성원 주문의 같은 메뉴 수량이 `same_item_qty_threshold` 이상. 취소·결제 실패·가게 거절·승인 거절·승인 만료 주문은 빼고, 보호자가 대신 넣은 주문은 센다. 보호자가 직접 하는 주문에는 붙지 않는다. 다른 사유와 함께 붙을 수 있다).
`limits.preview(..., menu_qty={menu_id: 수량})`(선택 인자, T039): 장바구니 미리보기가 수량을 넘긴다. 없으면 `menu_ids` 에 나온 횟수를 수량으로 본다. `check_and_reserve` 는 방금 넣은 `order_items` 에서 수량을 읽는다(`OrderDraft` 는 그대로).

결제 쪽이 주문 상태를 바꿀 때는 3.2 의 `transition` 을 **자기 트랜잭션 안에서** 부른다(결제 `paid` + 예약 `captured` + 주문 `paid` 가 한 트랜잭션 — 결제 설계 I5).

### 3.2 주문 상태 바꾸기 [구현] `app.services.order_status`

```python
transition(conn, order_id: int, to_status: str, *, actor_type: str, actor_user_id: int | None = None,
           reason_code: str | None = None, note: str | None = None, est_prep_minutes: int | None = None,
           expect_from: str | tuple | None = None) -> {"order_id", "public_id", "from", "to", "refund_pending"}
record_created(conn, order_id, *, actor_type, actor_user_id)     # 주문을 처음 넣은 직후 한 번(기록 첫 줄 + 이벤트)
get_order(conn, order_id) / get_order_by_public_id(conn, "ord_…") / history(conn, order_id)
```
- `actor_type`: `customer|guardian|merchant|admin|payment|delivery_adapter|demo_auto|system`. 허용되는 이동은 아키텍처 4절 표.
- 부른 쪽 트랜잭션에 얹힌다(없으면 스스로 연다). 하는 일: 상태 변경 + `order_status_history` + 이벤트(`order.status_changed`) + 결제 후 취소·거절이면 `refund_pending=1`.
- 예외: 404(주문 없음), 409 `invalid_transition`, 400 `invalid_prep_minutes`(1~180분).
- **주문 상태를 `UPDATE orders SET status` 로 직접 바꾸지 않는다.** (기록·이벤트·환불 표시가 빠진다)
- (T033) `canceled`·`store_rejected` 로 바뀌면 `transition` 이 같은 트랜잭션 안에서 `delivery.on_order_canceled`(진행 중 테스트 배달 취소)와 `recommendations.record_order_feedback(..., "canceled")` 를 부른다 — 누가 취소하든 한 곳에서. 주문을 넣을 때는 `orders.insert_order` 가 `"ordered"` 를 남긴다. 아동 주문은 추천 기록을 남기지 않는다.

### 3.3 그 밖의 공용 함수 [구현]

| 함수 | 쓰는 법 |
|---|---|
| `core.db.tx(conn)` | `with tx(conn):` 안에서 쓰기. `BEGIN IMMEDIATE`. 이미 트랜잭션 안이면 얹힌다 |
| `core.deps.require_roles("guardian", …)` / `current_actor` / `optional_actor` / `get_db` | 라우터 의존성. `Actor{user_id, role, display_name, child_age_band, managed, is_demo, session_id, session_kind, is_preschool}` |
| `core.access.require_view(conn, actor, subject_user_id, scope, *, action, resource)` | **다른 사람의 정보를 읽거나 바꾸기 전에 꼭 부른다.** 본인이면 통과, 보호자는 그 구성원과의 연결이 active 일 때만, 아니면 404(다른 가족)/403(`link_not_active`). 접근 기록을 남긴다. `scope`(`orders|health|memory|spending`)는 접근 기록의 분류다 — 항목별 공유 끄기는 없다(D27) |
| `core.access.resolve_subject(conn, actor, for_user_id, scope)` | `?for_user_id=` 를 받는 API 용(없으면 본인) |
| `core.access.require_guardian_of(conn, actor, member_user_id)` | 보호자가 구성원을 "관리"할 때(한도 설정 등). 다른 가족이면 404, 연결 전이면 409 |
| `core.access.guardians_of(conn, member_user_id)` | 알림을 보낼(연결된) 보호자 목록 |
| `core.runtime_settings.get(conn, "이름")` | 운영 설정 값(19절 표). 5분·15분 같은 값을 코드에 박지 않는다 |
| `core.events.emit(conn, type, *, user_ids=(), restaurant_id=None, to_admins=False, payload=None, order_id=None, notify=False, title=None, body=None)` | 이벤트 쓰기(같은 트랜잭션 안에서). 주문 관련 수신자는 `events.order_audience(conn, order_id)` |
| `core.audit.audit(conn, action, *, actor_user_id, target_type, target_id, detail)` | 감사 기록. `detail` 의 비밀번호·주소·건강 정보 칸은 자동으로 가려진다 |
| `core.idempotency.begin / finish` | 1.4 의 멱등키 처리 |
| `core.clock.now() / now_iso() / kst()` | 시각은 여기서만 얻는다(테스트가 시간을 움직인다) |
| `core.jobs.register("이름", 간격_초, fn)` | 주기 작업(만료 정리 등). `fn(conn)`. 서버에 스레드 하나, 테스트에서는 `jobs.run_once` |
| `seed.register_demo_seeder(fn)` | 자기 도메인의 데모 데이터를 더할 때. `fn(conn, st, ctx)` — `ctx` 에 데모 사용자·가족·음식점 id |
| `domain.money.totals / snapshot_hash`, `domain.safety.allergy_check`, `domain.order_state.*`, `domain.rules.*` | 금액·주문 해시, 알레르기 판정, 상태 표·문구, 옛 규칙(추천 필터·점수·조사) |

두 단계 확인(준비 → 확인 → 실행): `action_confirmations` 표. **지금 구현은 `backend/app/voice/confirmations.py`(소유: voice-lead, T033 에서 확정)** — `prepare(conn, user_id, kind, payload, state_hash, via) -> token`, `consume(conn, user_id, token, kind, state_hash=None) -> payload`(한 번만, 120초, `state_hash` 가 달라졌으면 거절). 음성의 주문·취소·설정 변경·승인 응답이 쓴다. 화면 쪽에서 쓸 일이 생기면 `services/confirmations.py` 로 옮긴다(음성 쪽은 그 파일이 있으면 자동으로 그것을 쓴다).

---

## 4. 서비스 정보·상태 확인 [구현] — backend-engineer

| 방식·주소 | 역할 | 응답 |
|---|---|---|
| `GET /healthz` | 누구나 | `{ok: true, service: "bapmajung", version, db: "ok", migrations, time}`. DB 에 `SELECT 1` 을 한다. 안 되면 500 |
| `GET /api/meta` | 누구나 | `{service, version, server_time, test_mode: true, test_notice, demo_login_enabled, poll_interval_ms, invite_code_digits: 8, password_min_len: 8, legal_versions: {terms, privacy}, routers_failed: []}` |

---

## 5. 인증·세션·내 정보 [구현] — backend-engineer

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `POST /api/auth/signup` | 누구나 | `{role: "guardian"\|"general"\|"senior", login_id, password, display_name, agree_terms: true, agree_privacy: true}` | 201 **Me** + 쿠키. 보호자는 가족이 자동으로 생긴다 | 400 `invalid_signup`(`fields`: role / display_name / login_id / password / agree) |
| `POST /api/auth/login` | 누구나 | `{login_id, password}` | **Me** + 쿠키 | 400 `empty_credentials`, 401 `login_failed`(아이디가 있는지 알려 주지 않음), 403 `account_suspended`, 429 `rate_limited` |
| `POST /api/auth/logout` | 누구나 | — | `{ok}` 쿠키 삭제 | — |
| `POST /api/auth/logout-all` | 로그인 | — | `{ok, revoked}` 내 모든 기기 로그아웃 | 401 |
| `GET /api/auth/sessions` | 로그인 | — | `{sessions: [Session]}` | |
| `DELETE /api/auth/sessions/{id}` | 로그인 | — | `{ok}` 그 기기 로그아웃 | 404(내 것이 아님) |
| `POST /api/auth/password` | 비밀번호가 있는 계정 | `{current_password, new_password}` | `{ok, revoked_other_sessions}` 다른 기기는 모두 로그아웃 | 400 `wrong_password` / `invalid_password`, 403 `no_password_account` |
| `POST /api/auth/invite/redeem` | 누구나(어르신·아이 기기) | `{code}` 숫자 8자리(띄어쓰기 허용). 헤더 `X-BM-Slot` 권장 | **Me** + `family_link: FamilyLink` + 쿠키(기기 세션). 쿠키 칸(slot)은 요청한 slot — 번호가 가리키는 구성원의 역할(`senior`/`child`)과 같아야 한다 | 400 `invite_code_format`, 401 `invite_code_invalid`(틀림·만료·이미 씀을 구분하지 않음), **409 `invite_wrong_slot`**(slot 이 구성원 역할과 다름 — 번호는 쓰지 않고 남는다. `error.member_role` 로 맞는 화면을 알려 준다. T033), 429 `rate_limited` |
| `GET /api/auth/demo-accounts` | 누구나 | — | `{accounts: [{user_id, role, display_name, child_age_band?, home_path}], notice}` | 404(데모 로그인이 꺼져 있을 때) |
| `POST /api/auth/demo-login` | 누구나 | `{user_id}` | **Me** + 쿠키(`session.kind="demo"`, 12시간 안 쓰면·24시간 지나면 끝) | 404(꺼져 있음 / 데모 계정 아님 / 운영자 데모가 꺼져 있음) |
| `GET /api/me` | 로그인 | — | **Me** | 401 |
| `PATCH /api/me` | 로그인(아동 제외) | `{display_name}` | **Me** | 400, 403 `child_cannot_change` |

- 가입 규칙: 아이디는 영어 소문자·숫자 4~20자(대문자는 소문자로 바꿔 받음), 비밀번호 8자 이상·아이디와 다르게, 약관·개인정보 동의 둘 다 필요(동의 시각·문서 버전 저장 — PR-10).
- **가입할 수 없는 역할**: 아동(보호자가 6절로 만든다), 음식점(12절 입점 신청), 운영자(서버 환경 변수로만).
- 로그인 시도 제한: 10분 안에 같은 아이디+접속 주소 5회 / 같은 아이디 20회 / 같은 접속 주소 30회 실패 → 429. 풀릴 때까지 남은 초는 `retry_after_sec`.
- 초대 번호 시도 제한(T033, 보안 S-02): 접속 주소당 5회/10분 실패 → 429. **서비스 전체로는 막지 않는다**(막으면 공격자가 모든 가족의 연결을 막을 수 있다). 대신 전체 실패가 10분에 60회에 닿으면 운영자에게 `admin.alert`(`payload.kind: "invite_guessing"`)를 한 번 보낸다. 번호는 8자리·15분·1회용.
- 접속 주소: `BM_TRUST_PROXY_HEADERS=1`(터널 뒤)일 때만 `CF-Connecting-IP`, 없으면 `X-Forwarded-For` 의 **마지막 값**(가장 가까운 프록시가 붙인 값)을 쓴다. 앞쪽 값(클라이언트가 적는 값)은 믿지 않는다. 꺼져 있으면 실제 접속 주소.
- 어르신 화면의 가입 고지: 공개 베타는 데모·합성 데이터만(PR-01). 화면에 "시연용이에요. 실제 정보를 넣지 마세요"를 보인다.
- 세션 유지 시간(D19, 환경 변수로 바꿀 수 있음): 어르신·아이 기기 **30일**(쓸 때마다 다시 30일. 보호자가 언제든 끊을 수 있고, 계속 써도 365일 뒤에는 번호를 다시 받는다) / 보호자·일반 **14일** / 음식점·운영자 **12시간**.
- 데모 계정(`BM_DEMO_SEED=1`): 보호자 `demo`, 일반 `demouser`, 데모 가게 `demostore`(비밀번호는 `backend/README.md`). 이 로그인 계정들(과 켜졌을 때 `demoadmin`)에는 가입한 계정처럼 약관·개인정보 동의 기록이 시드로 들어간다(T033, 보안 S-07). 어르신·아이 데모 계정은 비밀번호가 없어 `demo-login` 또는 초대 번호로 들어간다.
- "데모로 둘러보기"(FR-010): `BM_DEMO_LOGIN` 이 꺼져 있으면 `demo-accounts`·`demo-login` 은 404. 켜면 보호자·어르신·아이·일반·음식점 데모 계정으로 들어간다. **운영자 데모**(`demoadmin`)는 `BM_DEMO_ADMIN=1` 을 따로 켰을 때만 있다 — 공개 배포에서 켜면 누구나 운영자 화면에 들어오므로 기본은 꺼짐(열린 결정 9). 진짜 운영자 계정으로는 이 길로 들어올 수 없다.

---

## 6. 가족·구성원·초대 번호·연결 동의 [구현] — backend-engineer

보호자용

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/family` | 로그인 | — | 보호자: `{family: {id, name}, members: [Member], my_link: null}` / 구성원: `{family, members: [], my_link: FamilyLink}` / 가족 없음: `{family: null, members: [], my_link: null}` | |
| `POST /api/family/members` | guardian | `{member_role: "senior"\|"child", display_name, relation_label?, guardian_title?, child_age_band?(아동 필수), guardian_consent?(아동 필수: true)}` | 201 `{member: Member}` (`status: "invited"`) | 400 `invalid_member` / `guardian_consent_required`, 409 `too_many_members`(10명) |
| `GET /api/family/members/{member_id}` | guardian | — | `{member}` | 404 |
| `PATCH /api/family/members/{member_id}` | guardian | `{display_name?, relation_label?, guardian_title?, child_age_band?}` | `{member}` | 400, 404 |
| `DELETE /api/family/members/{member_id}` | guardian | — | `{ok}` 연결 해제 + 그 구성원 기기 모두 로그아웃 | 404 |
| `POST /api/family/members/{member_id}/invite` | guardian | — | 201 `{invite: Invite}` 전에 만든 안 쓴 번호는 무효 | 404 |
| `DELETE /api/family/members/{member_id}/invite` | guardian | — | `{ok, revoked}` | 404 |
| `GET /api/family/members/{member_id}/sessions` | guardian | — | `{sessions: [Session]}` 구성원의 연결된 기기 | 404 |
| `DELETE /api/family/members/{member_id}/sessions` | guardian | — | `{ok, revoked}` 구성원 기기 모두 로그아웃 | 404 |

구성원 본인용(어르신. 아동은 조회만)

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/me/family-links` | senior, child, general | — | `{links: [FamilyLink]}` | |
| `POST /api/me/family-links/{id}/accept` | senior | — | `{link: FamilyLink}` 연결을 받아들인다(동의 시각 기록). 이때부터 보호자가 주문 내역을 본다 | 403 `child_cannot_change`, 404, 409 `link_not_pending` |
| `POST /api/me/family-links/{id}/decline` | senior | — | `{ok}` | 403, 404 |
| `POST /api/me/family-links/{id}/unlink` | senior | — | `{ok}` 그 순간부터 보호자 접근이 막힌다 | 403, 404 |

- 흐름: 보호자 가입 → `POST members`(프로필) → `POST invite`(번호 8자리·15분·1회용) → 구성원 기기에서 `invite/redeem` → **어르신**: `pending_consent`, 화면이 "○○님이 가족으로 연결하려고 해요. 연결하면 ○○님이 주문 내역을 볼 수 있어요"를 알리고 `accept` 또는 `decline` / **아동**: 바로 `active`(보호자 동의는 프로필을 만들 때 기록).
- 연결이 `active` 가 아니면 보호자는 구성원의 주문·건강·메모리·지출을 볼 수 없다(PR-12, 403 `link_not_active`). 어르신은 언제든 끊을 수 있다(PR-14).
- **항목별 공유 범위를 끄고 켜는 기능은 없다(D27, CEO 결정).** 연결되면 보호자는 그 구성원의 주문 내역을 그대로 본다. 대신 ① 연결 전에 그 사실을 알리고 본인이 받아들여야 하고 ② 연결 중에는 `monitoring_notice` 로 화면에 계속 알리고 ③ 보호자가 본 일은 접근 기록에 남아 본인이 볼 수 있고(17절) ④ 언제든 끊을 수 있다. (요구사항 PR-13·FR-115 의 "항목별 공유 설정"은 이 결정으로 제외됐다.)
- 아동 프로필에는 이름(별명 가능)·연령대만 있다. 생년월일·연락처·주소 칸은 없다(PR-01).
- 구성원 응답에 `login_id`·결제·건강 정보는 없다. 아동이 받는 `GET /api/family`·`GET /api/me` 에는 보호자 이름만 있다(아동 UX 6절).
- 다른 가족의 `member_id` 는 404.

---

## 7. 화면 설정 [구현] — backend-engineer (D09, 접근성 요구 2장)

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/ui-settings/options` | 누구나 | — | `{options: {font_scale: [{value, label}], button_scale: [{value, label, min_height_px}], voice_rate: [{value, label}], voice_enabled: [true, false], voice_autoplay: [true, false]}}` | |
| `GET /api/ui-settings` | 로그인 | — | `{ui_settings: UiSettings}` | |
| `PUT /api/ui-settings` | 로그인(아동 제외) | 바꿀 칸만 `{font_scale?, button_scale?, voice_rate?, voice_enabled?, voice_autoplay?}` | `{ui_settings}` | 400 `invalid_ui_settings`, 403 `child_cannot_change` |
| `GET /api/family/members/{member_id}/ui-settings` | guardian | — | `{ui_settings}` | 404 |
| `PUT /api/family/members/{member_id}/ui-settings` | guardian | 위와 같음 | `{ui_settings}` — 구성원에게 `ui_settings.changed` 이벤트 | 400, 404, 409 `link_not_active`(어르신 연결 전) |

| 설정 | 허용 값 | 기본 |
|---|---|---|
| `font_scale` 글자 크기 | 1.0 보통 / 1.25 크게 / 1.5 아주 크게 | 1.0 |
| `button_scale` 버튼 크기 | 1.0(60px) / 1.2(72px) / 1.47(88px) | 1.0 |
| `voice_rate` 음성 안내 속도 | 0.8 느리게 / 1.0 보통 / 1.2 빠르게 | 어르신 0.8, 그 밖 1.0 |
| `voice_enabled` 음성 안내 | true / false | true |
| `voice_autoplay` 화면에 들어오면 읽어 주기 | true / false | 미취학 아동 true, 그 밖 false |

화면은 `GET /api/me` 의 `ui_settings` 로 `--font-scale`·`--button-scale` 을 정한다. 브라우저 저장소는 보조로만 쓴다(기기를 바꿔도 유지되게).

---

## 8. 이벤트·알림·도움 요청 [구현] — backend-engineer

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/events` | 로그인 | `?after=<id>&limit=50`(최대 200) | `{events: [Event], last_id, has_more, server_time, poll_interval_ms}` | 400 |
| `GET /api/notifications` | 로그인 | `?unread=true&before=<id>&limit=30` | `{notifications: [Event], unread_count}` 최신이 앞 | |
| `POST /api/notifications/{id}/read` | 로그인 | — | `{ok}` | 404 |
| `POST /api/notifications/read-all` | 로그인 | — | `{ok, updated}` | |
| `POST /api/help-requests` | senior | `{screen?, order_id?}` | 201 `{help_request: {id, status: "sent", created_at}}` → 보호자에게 `help.requested` | 403(아동·그 밖), 409 `no_guardian` |
| `GET /api/help-requests` | guardian | — | `{help_requests: [HelpRequest]}` | |
| `POST /api/help-requests/{id}/seen` | guardian | — | `{help_request: {id, status: "seen"}}` → 어르신에게 `help.seen` | 404 |

폴링하는 법
1. 화면을 열면 **먼저** `GET /api/events`(after 없이) → `last_id` 를 받는다. 그다음 화면 데이터를 읽는다(순서가 바뀌면 그 사이 이벤트를 놓칠 수 있다).
2. `poll_interval_ms` 마다 `GET /api/events?after=<last_id>` → 받은 이벤트의 `type` 을 보고 해당 API 를 다시 읽는다 → 응답의 `last_id` 로 바꾼다. `has_more` 면 바로 한 번 더.
3. 받는 것은 **자기에게 온 것만**: 사용자 본인 것, 음식점 계정은 자기 가게 것, 운영자는 운영자용.
4. 이벤트 종류와 payload 는 아키텍처 8절 표(구현된 것: `family.device_linked` `family.link_accepted` `family.link_ended`, `ui_settings.changed`, `help.requested` `help.seen`, `order.created`, `order.status_changed`).
5. 알림 발송은 **앱 안 알림**까지다. 문자·푸시는 외부 서비스·비용이 생겨 CEO 승인이 필요하다. 광고성 알림 종류는 없다(PR-03).

---

## 9. 주소·서비스 지역 [계약] — backend-engineer

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/service-areas` | 누구나 | — | `{areas: [{id, sigungu, dong}], notice}` 주소 화면의 "동 고르기" 목록(기본: 성북구 안암동·종암동, 동대문구 제기동) | |
| `GET /api/addresses` | general, senior, guardian(+`?for_user_id=` 구성원), child(자기 주소의 `{id, label}` 만) | — | `{addresses: [Address]}` | 404 |
| `POST /api/addresses` | general, guardian(+`for_user_id`) | `{for_user_id?, label?, sigungu, dong, detail, entrance_note?, is_default?}` | 201 `{address}` — `in_service_area: false` 면 `message: "서비스 준비 지역이에요. 아직 배달이 안 돼요"` 가 같이 온다 | 400 `invalid_address`, 403 `forbidden_role`(어르신·아동은 만들 수 없다 — T-9, FR-015) |
| `PATCH /api/addresses/{id}` · `DELETE …` · `POST …/default` | general, guardian | 위 칸 | `{address}` / `{ok}` | 403, 404 |

- 서비스 지역은 **허용 행정동 목록**으로 판정한다(D24). 주소는 "구·동 고르기 + 상세 주소 직접 입력"이고 좌표 계산(지오코딩)·GPS 는 쓰지 않는다(PR-04, FR-014).
- 목록에 없는 동도 저장은 된다(`sigungu`·`dong` 을 글자로 보냄 → `in_service_area: false`, "서비스 준비 지역"). 그 주소로 배달 주문을 만들면 409 `out_of_service_area`(FR-013). 포장 주문은 주소가 필요 없다.
- 허용 동 목록은 운영자가 바꾼다(19절 `service-areas`).

---

## 10. 음식점·메뉴·검색·즐겨찾기·리뷰 [계약] — backend-engineer

**음식점 목록을 둘러보고 가게를 눌러 메뉴를 고르는 탐색은 일반 사용자와 보호자 화면에서만 한다(D28).** 어르신·아이 세션이 이 절의 목록·검색 API 를 부르면 403 `forbidden_role` 이다. 어르신은 추천(16절), 아이는 허용 음식(11.3)이 메뉴와 음식점 이름을 함께 준다.

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/categories` | general, guardian, merchant, admin, 로그인 전 | — | `{categories: [{name, count}]}` `service_category` 기준 | |
| `GET /api/restaurants` | 같음 | `?q=&category=&orderable=true&status=&delivery=true&pickup=true&max_delivery_fee=&max_min_order=&favorites=true&sort=default\|delivery_fee\|min_order\|name&limit=&before=` | `{restaurants: [Restaurant], has_more}` 기본: 주문 가능한 가게가 앞, candidate("입점 준비 중")는 뒤 | 400, 403 |
| `GET /api/restaurants/{id}` | 같음 | `?for_user_id=` | `{restaurant: Restaurant, menu_categories: [{id, name}], menus: [Menu]}` | 403, 404 |
| `GET /api/menus/{id}` | general, guardian, merchant, admin, **senior**(추천·주문 확인에 나온 메뉴 한 개 보기), child(허용 메뉴만) | `?for_user_id=` | `{menu: Menu, restaurant: {id, name, is_demo, status_label}}` | 404 |
| `GET /api/search` | general, guardian | `?q=&price_min=&price_max=&category=&orderable=true&limit=` | `{restaurants: [Restaurant], menus: [Menu]}` | 400 `query_too_short`, 403 |
| `GET /api/favorites` | general, guardian | — | `{restaurants: [Restaurant]}` | |
| `PUT /api/favorites/restaurants/{id}` · `DELETE …` | general, guardian | — | `{ok, is_favorite}` | 404 |
| `GET /api/restaurants/{id}/reviews` | general, guardian, merchant, admin, 로그인 전 | `?limit=&before=` | `{reviews: [Review], rating?: {average, count, is_demo}, has_more}` | 404 |
| `POST /api/orders/{order_id}/review` | 그 주문을 **먹은 사람**(`orders.user_id`: general, guardian, senior, child — D32) | `{rating: 0..5, body?}` (아동은 `body` 불가) | 201 `{review}` | 400 `invalid_review`(범위 밖·아동 글), 409 `review_exists` / `order_not_completed`(delivered·picked_up 만 — FR-060), 404(남의 주문) |
| `GET /api/reviews/pending` | general, guardian, senior, child | — | `{orders: [{order_id, restaurant: {id, name, is_demo}, menu_names, completed_at, can_write_body, rating_range: [0, 5]}]}` 내가 먹은 완료 주문 중 아직 리뷰가 없는 것(최근 30일, 최신이 앞, 최대 20) | 403 `forbidden_role` |
| `PATCH /api/reviews/{id}` · `DELETE …` | 쓴 사람 | `{rating?, body?}` | `{review}` / `{ok}` | 404 |
| `GET /api/health-conditions` | 누구나 | — | `{conditions: [{id, label, note, limits, require_tags, basis, sources}], disclaimer, is_medical_standard: false}` | |

- 로그인했으면 `Menu.allergy_check`·`health_check`·`orderable` 이 **그 사람(또는 `for_user_id` — 보호자가 연결된 구성원 대신 볼 때) 기준**으로 계산된다. 주문할 때 서버가 다시 검사한다.
- **candidate 음식점(D26)**: 공개 화면에 기본으로 보인다. `status_label: "입점 준비 중"`, `orderable: false`, `not_orderable_reason: "not_partner"`. 메뉴와 가격도 보이되 메뉴마다 `source`(조사 출처·확인 날짜·`price_note`)가 붙는다. 화면에 주문 버튼을 두지 않고, 장바구니·주문 API 는 409 `restaurant_not_orderable` 로 거부한다(FR-021).
  운영 설정 `candidate_public`(19절, 기본 켜짐)을 끄면 candidate 는 공개 목록·상세·검색에서 빠지고(404) 운영자 화면에서만 보인다.
- 값이 비어 있으면(`null`) "확인된 정보가 없어요"로 보인다. 가격·영업시간은 조사 시점(`verified_date`) 값이라고 알린다.
- 리뷰는 배달·포장이 끝난 **실제 주문 1건에 1개**. 주문이 없는 가게에는 리뷰도 평점도 없다(`rating: null`). 데모 가게의 리뷰는 `is_demo: true` 로 표시.

T037 반영(결정 D32 — 식사 후 별점)
- 별점은 **0~5개(0 허용)**. 평가하는 사람은 그 주문을 먹은 사람이다(보호자가 대신 주문한 구성원 주문은 구성원이 평가하고, 보호자는 404). 어르신·아동도 평가한다. 아동은 별점만(글을 보내면 400 `invalid_review`, PATCH 도 같음).
- **별점 주기 알림** `review.prompt`(이벤트, 알림함에도 보임 — `notify: true`, 제목 "별점을 남겨 주세요"): 배달·포장 완료(`status_changed_at`) 뒤
  운영 설정 `review_prompt_delay_min`(기본 30분) — 데모 가게 주문은 `review_prompt_demo_delay_min`(기본 1분) — 이 지나면 먹은 사람에게 **한 주문에 한 번** 보낸다(주기 작업 `reviews.prompt`, 20초마다).
  이미 리뷰가 있거나 완료가 아닌(취소 등) 주문은 보내지 않는다. `review_prompt_max_age_hours`(기본 72시간)보다 오래전에 끝난 주문에는 보내지 않는다(옛 데이터에 한꺼번에 가지 않게). 보낸 기록은 `review_prompts` 표(마이그레이션 110).
  payload: `{order_id, menu_names: [..], restaurant: {id, name, is_demo}, question: "방금 드신 ○○ 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?", can_write_body, rating_range: [0, 5]}`.
  화면(어르신·아동)은 이 이벤트로 별점 화면을 띄우고, 음성 세션이 있으면 먼저 묻는다(18절).
- 가게 평균(`rating.average`)은 0점도 포함한 단순 평균(기존 rating 칸 그대로). 메뉴별 별점은 16절(추천)에서만 쓴다.
- 운영 설정 이름(`review_prompt_delay_min`, `review_prompt_demo_delay_min`, `review_prompt_max_age_hours`, `review_popularity_weight`, `review_popularity_prior`, `review_reason_min_count`)은 `app_settings` 표에서 읽고, 줄이 없으면 기본값. 운영자 화면(`PUT /api/admin/settings`)에서 바꾸는 길은 아직 없다(`core/runtime_settings` 에 이름 추가 — 변경 요청 T037).

T033 반영(변경 요청 T021)
- `GET /api/menus/{id}` 는 로그인 전에도 된다(가게 상세가 이미 메뉴를 공개하므로).
- Review.`author_name` 은 첫 글자만 보이게 가린다. `order_id` 는 `mine` 일 때만, 그 밖은 null. 리뷰를 쓰면 가게에 `review.created` 이벤트.
- `orderable` 판정: 건강 기준은 수치가 `over` 일 때만 막고, 수치를 모르면(`unknown`) `health_check` 로 알린다. 아동의 허용 음식 = 보호자가 고른 `limit_allowed_menus` 줄(모드와 무관).
- 데모 가게 메뉴 12개에는 예시 사진이 있다: `image_url: "/shared/img/sample_menus/m01.jpg"…"m12.jpg"`, `image_is_example: true`(그 메뉴의 실제 사진이 아님 — 화면은 "예시 사진"이라고 표시. 출처·라이선스는 `web/shared/img/sample_menus/credits.json`).

---

## 11. 장바구니·주문·아동 요청·쿠폰·문의 [계약] — backend-engineer

### 11.1 장바구니 (한 번에 한 음식점)

`for_user_id` 는 보호자가 구성원 대신 담을 때. 없으면 본인.

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/cart` | general, senior, guardian, **child(T036)** | `?for_user_id=` | `{cart: Cart}` 비어 있으면 `items: []`. **주문 전 확인 화면은 이 응답을 그린다**(담긴 음식·수량·총액·배달비·남은 한도·승인 필요 여부) | 404 |
| `POST /api/cart/quick` | senior, guardian(+`for_user_id`), general, **child(T036 — 수량 1만)** | `{for_user_id?, menu_id, quantity?: 1}` | `{cart: Cart}` 장바구니를 비우고 그 메뉴 하나(옵션은 기본값)를 담은 뒤 확인 화면용 Cart 를 준다 — **어르신·아이의 "추천 메뉴 한 번 누르기"** | 409 `restaurant_not_orderable` / `menu_unavailable` / `sold_out` / `price_unknown` / `allergy_blocked` / `allergy_unknown` / `health_blocked` / `menu_not_allowed` / `child_menu_not_set`(T041) |
| `PUT /api/cart` | 같음 | `{for_user_id?, fulfillment?, address_id?, user_coupon_id?(null=빼기), request_note?}` | `{cart}` | 400, 403(어르신은 `address_id`·`request_note` 변경 불가), 404, 409 `coupon_not_applicable` |
| `POST /api/cart/items` | 같음 | `{for_user_id?, menu_id, quantity: 1..20, option_ids: [..], replace?: false}` | 201 `{cart}` | 409 `cart_restaurant_mismatch`(다른 가게 메뉴 — `replace: true` 로 다시 보내면 비우고 담는다), 409 `restaurant_not_orderable` / `menu_unavailable` / `sold_out` / `price_unknown` / `allergy_blocked`, 받는 사람이 아이면 `menu_not_allowed` / `child_menu_not_set`(T041), 400 `option_invalid` |
| `PATCH /api/cart/items/{item_id}` | 같음 | `{quantity?, option_ids?}` | `{cart}` | 400, 404 |
| `DELETE /api/cart/items/{item_id}` · `DELETE /api/cart` | 같음 | `?for_user_id=` | `{cart}` | 404 |

어르신·아이 화면에는 장바구니 화면이 따로 없다(D23). 서버 장바구니는 안에서만 쓰이고, 어르신과 **아이(D30, T036)** 는 `POST /api/cart/quick` → 확인 화면(`Cart`) → `POST /api/orders` 로 간다. 아이는 `PUT /api/cart`·`/api/cart/items`·`DELETE` 를 쓸 수 없다(403).

**아이 간편 주문(D30, T036)**
- 아이가 고를 수 있는 메뉴 = 보호자가 그 아이에게 고른 메뉴(`limit_allowed_menus`, 빼는 메뉴 제외)만 — **`menus_mode` 가 'all' 이어도(D35, T041)**. 추천·간편 주문·장바구니 담기(보호자가 아이 대신 담을 때 포함)·주문 생성·한도 판단 모두 같은 규칙. 고른 것이 없으면 아무것도 주문할 수 없다(409 **`child_menu_not_set`**, T041 — 전에는 `menu_not_allowed`). `limits.allowed_menu_ids(아이)` 는 `None`(제한 없음)을 주지 않고 집합(비면 빈 집합)을 준다. 알레르기 정보 없는 메뉴는 아이에게 항상 막힌다(`allergy_unknown`).
- 서버 검사: 허용 메뉴 → 주문 가능 시간·일시 중지·결제 권한(3.1 차단 코드) → 알레르기 → 한도. 한도 안이고 '주문마다 내 허락 받기'가 꺼져 있고 보호자의 무인 결제 동의가 있으면 **승인 없이 바로 결제(모의 PG)** → `next.action: "none"`.
  한도를 넘거나(`over_limit`) '주문마다 내 허락 받기'가 켜져 있거나(`child_always`) 무인 결제 동의가 없으면(`payment_request`) `awaiting_approval` → `next.action: "wait_approval"`.
- 아이에게 가는 `Cart` 에는 `limit.remaining`·`limit.payment_mode`·`coupon` 이 없다. 메뉴 가격·합계는 있다(추천 카드와 같다).

`Cart.checks.problems[].code`: `cart_empty` `restaurant_closed` `restaurant_not_orderable` `sold_out` `menu_unavailable` `below_minimum`(+`shortfall`) `address_required` `out_of_service_area` `delivery_unavailable` `pickup_unavailable` `allergy_blocked` `allergy_unknown` `health_blocked` `order_in_progress` + 3.1 의 한도 코드. `can_order: false` 면 주문 버튼을 막고 `message` 를 보인다.

### 11.2 주문

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `POST /api/orders` | general, senior, guardian, **child(T036)** | 헤더 `Idempotency-Key`. `{for_user_id?, confirm: true, acknowledge_unknown_allergy?: false}` — 내용은 서버의 장바구니에서 읽는다 | 201 `{order: Order, next: {action: "none"\|"wait_approval"\|"wait_guardian_payment"\|"open_checkout", payment_id?, approval_id?}}` | 400 `confirm_required` / `idempotency_key_required`, 409 위 `checks` 코드 전부 + 3.1 한도 코드, 409 `allergy_unknown`(아래) |
| `GET /api/orders` | general, senior, guardian(+`for_user_id`: 연결된 구성원 — 접근 기록이 남는다), child(본인만, T036), admin 은 19절 | `?for_user_id=&active=true&status=&from=&to=&limit=&before=` | `{orders: [Order(짧게)], has_more}` | 403 `link_not_active`, 404 |
| `GET /api/orders/active` | 같음 | `?for_user_id=` | `{orders: [Order]}` 진행 중인 것 | |
| `GET /api/orders/{id}` | 주문의 주인·넣은 사람·결제 책임자·연결된 보호자 | — | `{order: Order}` | 404 |
| `POST /api/orders/{id}/cancel` | 주인·넣은 사람·연결된 보호자(아이 주인은 접수 전 `direct` 만 — 그 뒤는 409 `cannot_cancel`, T036) | `Idempotency-Key`. `{reason_code?: "changed_mind"\|"wrong_order"\|"too_long"\|"etc", reason_text?}` | `{order, result: "canceled"\|"cancel_requested"}` — 접수 전(`cancel_mode: direct`): 바로 취소, 결제했으면 `refund_pending: true` 이고 전액 환불이 시작된다 / 접수 뒤(`request`): 취소 **요청**이 접수되고(`cancel_request.status: pending`) 음식점·운영자가 승인하면 취소된다 | 409 `cannot_cancel`(조리 시작 뒤 — `message` 가 이유와 다음 방법 "문의 남기기·보호자에게 도움 요청"을 말한다), 409 `cancel_already_requested` |
| `POST /api/orders/{id}/ack` | 주인 | — | `{order}` `acknowledged_at` 기록("확인했어요") | 409 `not_arrived` |
| `POST /api/orders/{id}/reorder` | 주인·넣은 사람 | `{replace?: false}` | `{cart: Cart, skipped: [{name, reason}]}` 지금 주문할 수 없는 항목은 빼고 담는다 | 409 `cart_restaurant_mismatch` |

- **취소 규칙(D16)**: 음식점이 접수하기 전(`awaiting_*`, `paid`)에는 주문한 사람·보호자가 바로 취소한다(전액 환불). 접수 뒤(`accepted`)에는 취소 요청 → 음식점 또는 운영자가 승인(12절·19절)하면 취소·환불, 거절하면 주문은 계속된다. 조리가 시작되면(`cooking` 부터) 음식점·운영자만 취소할 수 있다.
- **자동 취소(D22)**: 결제가 끝난 주문을 음식점이 `merchant_accept_timeout_min`(기본 5분) 안에 접수하지 않으면 정리 작업이 주문을 취소(`cancel.reason_code: "merchant_no_response"`)하고 전액 환불한다. 그 시각이 `accept_deadline_at`.
- **일반 사용자(D21)**: 본인이 결제 책임자이고 가족 한도·승인이 적용되지 않는다 → `next.action` 은 `open_checkout`.
- 주문 만들기 순서는 아키텍처 4절(한도 예약 → 승인 → 결제). `next.action`:
  `none` 결제까지 끝남(무인 결제) · `wait_approval` 보호자 승인 대기 · `wait_guardian_payment` 보호자가 결제창에서 결제해야 함 · `open_checkout` 주문한 사람이 결제 책임자 → `POST /api/orders/{id}/payments`(14절).
- 서버가 다시 검사하는 것: 가게 주문 가능·영업 중, 메뉴 판매·품절·가격, 옵션, 배달 가능·서비스 지역, 최소 주문 금액, 알레르기·건강 제한, 한도·시간·허용 범위(3.1), 진행 중 주문.
- 알레르기 정보가 없는 메뉴(`allergy_unknown`): 등록된 알레르기가 있는 **어르신·아동**은 주문 불가. 일반 사용자·보호자 본인은 경고를 본 뒤 `acknowledge_unknown_allergy: true` 로 보낼 수 있다(잠정 — safety-checker 확정).
- 어르신·아동은 진행 중 주문이 1건 있으면 새 주문 불가(`order_in_progress`, 기존 규칙 D5). 일반 사용자는 제한 없음.
- 막힌 주문은 줄을 만들지 않고 `order_failures` 에 남긴다(운영자 화면 19절).
- 주문 내용은 만든 뒤 바꿀 수 없다. 바꾸려면 취소하고 새로 주문한다(금액이 바뀌면 재승인 — 원문 8.2 는 이렇게 충족).
- 음성으로 넣은 주문은 `via: "voice"`.
- **아이 세션(T036)**: `POST /api/orders`·`GET /api/orders`(본인)·`/active`·`/{id}`·`/{id}/cancel`(접수 전)·`/{id}/ack` 를 쓴다. `reorder` 는 403. 아이에게 가는 `Order` 에는 `placed_by` 가 없고 `payment` 는 `{status}` 만, `next.payment_id` 는 `null` 이고 `open_checkout` 은 오지 않는다(아이는 결제창을 열지 않는다).

### 11.3 아동 요청 ("먹고 싶어요")

> **D30(T036)부터 아이 화면은 11.1 의 간편 주문(`/api/cart/quick` + `/api/orders`)을 쓴다.** 이 절의 API 는 지우지 않고 그대로 둔다(옛 화면·테스트 호환). 승인 규칙은 13절의 새 규칙(미취학 항상 승인 없음)을 같이 따른다.

아동은 주문·결제를 하지 않고 **요청**만 한다(아동 UX F1·F2). 데이터는 주문과 같은 표를 쓰고, 아동에게는 줄인 모양만 준다.

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/child/menus` | child | — | `{menus: [{id, name, restaurant_name, image_url?, image_is_example}], empty_message?, orderable_now, message_key?, is_test: true}` 보호자가 허용한, 지금 요청할 수 있는 메뉴만(알레르기 겹침·정보 없음은 빠진다). 가격 없음. 아이는 음식점 목록을 보지 않는다(D28) | |
| `POST /api/child/requests` | child | `Idempotency-Key`. `{menu_id}` (수량 1, 옵션 기본값) | 201 `{request: ChildRequest}` (`status: "requested"`) | 409 + `message_key`: `menu_not_allowed` `outside_allowed_hours` `payment_paused` `limit_*_exceeded` `sold_out` `restaurant_closed` `re_request_too_soon` `order_in_progress` |
| `GET /api/child/requests` | child | `?limit=` | `{requests: [ChildRequest]}` 자기 것만 | |
| `GET /api/child/requests/{id}` | child | — | `{request}` | 404 |
| `POST /api/child/requests/{id}/cancel` | child | — | `{request}` 승인 전(`requested`)에만 | 409 `cannot_cancel` |

- (T036 이전 규칙 — 지금은 11.1·11.2 의 아이 허용 API 가 더 있다) 아동 세션이 부를 수 있는 주문 관련 API 는 이 표뿐이다. `/api/cart` `/api/orders` `/api/approvals` `/api/payments` `/api/addresses`(쓰기) `/api/family/…`(쓰기) `/api/restaurants` 는 403(T-1~T-4, T-9).
- 아동 응답에는 금액·결제수단·한도 숫자·보호자 연락처·다른 가족 정보가 없다(T-10). 오류 `message` 도 아동용 짧은 문장이다.
- ~~미취학은 항상 승인 필요(설정으로 끌 수 없음). 저학년 자동 승인은 13절 설정(기본 꺼짐).~~ → D30: 모든 아이가 같은 규칙 — 보호자가 '주문마다 내 허락 받기'(`require_approval_each_order`, 기본 꺼짐)를 켜면 매번 승인.
- 보호자를 재촉하는 API 는 없다(F7).

### 11.4 쿠폰 (구조)

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/coupons` | general, guardian | `?status=available` | `{coupons: [UserCoupon]}` | |
| `POST /api/coupons/redeem` | general, guardian | `{code}` | 201 `{coupon: UserCoupon}` | 404 `coupon_not_found`, 409 `coupon_already_have` / `coupon_ended` |

장바구니에 `user_coupon_id` 로 붙인다. 할인 금액은 서버가 계산한다. 광고성 쿠폰 알림은 보내지 않는다(PR-03). 어르신·아동 화면에는 쿠폰이 없다.

### 11.5 고객 문의

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `POST /api/inquiries` | general, senior, guardian | `{target: "platform"\|"restaurant", restaurant_id?, order_id?, category: "order"\|"payment"\|"refund"\|"account"\|"etc", title, body}` | 201 `{inquiry: Inquiry}` | 400, 404 |
| `GET /api/inquiries` | 같음 | `?limit=&before=` | `{inquiries: [Inquiry(메시지 없이)], has_more}` | |
| `GET /api/inquiries/{id}` | 쓴 사람 | — | `{inquiry}` | 404 |
| `POST /api/inquiries/{id}/messages` | 쓴 사람 | `{body}` | 201 `{inquiry}` | 409 `inquiry_closed` |

T033 반영(변경 요청 T022)
- `Cart.checks.warnings[]`: 막지 않는 경고. 지금은 `allergy_unknown` — 일반 사용자·보호자 본인은 주문할 때 `acknowledge_unknown_allergy: true` 로 통과(어르신·아동은 막힘).
- `problems[].code` 추가: `option_invalid`, `coupon_not_applicable`, `amount_invalid`(할인 뒤 0원).
- 결제 접점 모듈을 불러올 수 없으면 `POST /api/orders`·아동 요청이 `503 payment_unavailable`.
- 아동 요청 오류에는 `message_key` 가 붙는다. 알레르기·건강·가격 문제는 아이에게 `menu_not_allowed`(열쇠 `sold_out`)로 보인다. 아동 허용 음식 = `limits.allowed_menu_ids`, 모드 'all' 이면 `limit_allowed_menus` 줄.
- 건강 조건은 수치 `over` 만 주문을 막는다(`unknown`·`missing_tag` 는 추천 단계에서 거른다).
- 아동 요청의 받는 곳: 아이의 기본 주소(서비스 지역)로 배달, 없으면 포장.
- 취소 요청은 주문당 한 번(거절된 뒤 다시 요청하면 409 `cancel_already_requested`). 취소 요청은 가게(`restaurant_id`)에도 `order.cancel_requested`(알림)로 간다.
- 새 이벤트: `order.cancel_requested`, `order.acknowledged`, `inquiry.created`, `inquiry.message`.

---

## 12. 음식점 관리자 [계약] — merchant-system-engineer

음식점 계정(`merchant`)은 자기 가게(`restaurant_staff`)만 다룬다. 다른 가게의 id 는 404.

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `POST /api/merchant/applications` | 누구나(계정 생성 + 신청) | `{login_id, password, owner_name, business_name, road_address, phone?, category?, message?, restaurant_id?(목록에 있는 candidate 가게면), agree_terms: true, agree_privacy: true}` | 201 **Me**(role `merchant`) + `{application}` | 400 `invalid_application`, 409 `already_applied` |
| `GET /api/merchant/applications/mine` | merchant | — | `{applications: [{id, business_name, status: submitted\|reviewing\|approved\|rejected\|withdrawn, review_note?, restaurant_id?, created_at}]}` | |
| `GET /api/merchant/restaurants` | merchant | — | `{restaurants: [Restaurant]}` 내 가게 | |
| `GET /api/merchant/restaurants/{rid}` · `PATCH …` | merchant | `{name?, description?, category?, phone?, road_address?, delivery_available?, takeout_available?, min_order_amount?, delivery_fee?, prep_minutes_default?}` | `{restaurant}` | 400, 404 |
| `PUT /api/merchant/restaurants/{rid}/hours` | merchant | `{hours: [{weekday: 0..6, open_time, close_time, break_start?, break_end?, closed?}]}` | `{restaurant}` | 400 `invalid_hours` |
| `PUT /api/merchant/restaurants/{rid}/open-state` | merchant | `{open_state: "auto"\|"paused"\|"closed_today"}` | `{restaurant}` | 400 |
| `PUT /api/merchant/restaurants/{rid}/demo-auto-progress` | merchant(demo 가게만) | `{enabled}` | `{restaurant}` | 409 `not_demo_restaurant` |
| `GET /api/merchant/restaurants/{rid}/menus` | merchant | — | `{menu_categories, menus: [Menu]}` 판매 중지·품절 포함 | |
| `POST /api/merchant/restaurants/{rid}/menus` | merchant | `{name, price, description?, category_name?, food_category?, tags?, allergens?(null=정보 없음), ingredients_text?, option_groups?}` | 201 `{menu}` | 400 `invalid_menu` |
| `PATCH /api/merchant/menus/{id}` · `DELETE …` | merchant | 위 칸 + `is_available?` | `{menu}` / `{ok}`(주문 기록은 남는다) | 404 |
| `PUT /api/merchant/menus/{id}/sold-out` | merchant | `{sold_out}` | `{menu}` | 404 |
| `PUT /api/merchant/menus/{id}/option-groups` | merchant | `{option_groups: [{name, min_select, max_select, options: [{name, price_delta, is_available?}]}]}` 통째 교체 | `{menu}` | 400 |
| `GET /api/merchant/restaurants/{rid}/orders` | merchant | `?status=new\|in_progress\|done\|all&date=&limit=&before=` | `{orders: [MerchantOrder], counts: {new, in_progress}}` **결제가 끝난 주문(paid 부터)만** | |
| `GET /api/merchant/orders/{id}` | merchant | — | `{order: MerchantOrder}` | 404 |
| `POST /api/merchant/orders/{id}/accept` | merchant | `{prep_minutes: 1..180}` | `{order}` paid → accepted | 409 `invalid_transition` |
| `POST /api/merchant/orders/{id}/reject` | merchant | `{reason_code: "sold_out"\|"closing"\|"too_busy"\|"etc", note?}` | `{order}` paid → store_rejected, 전액 환불 시작 | 409 |
| `POST /api/merchant/orders/{id}/start-cooking` · `/ready` | merchant | — | `{order}` accepted → cooking → ready | 409 |
| `POST /api/merchant/orders/{id}/dispatch` · `/complete` | merchant | — | `{order}` 가게 직접 배달: ready → delivering → delivered / 포장: `complete` 로 ready → picked_up | 409 |
| `POST /api/merchant/orders/{id}/cancel` | merchant | `{reason_code, note?}` | `{order}` accepted·cooking·ready → canceled, 전액 환불(조리 시작 뒤의 취소는 음식점·운영자만 — D16) | 409 |
| `POST /api/merchant/orders/{id}/cancel-request/approve` · `/reject` | merchant | `{note?}` | `{order}` 고객의 취소 요청(`cancel_request.status: pending`)을 승인(→ canceled + 환불) / 거절(주문 계속, 고객에게 알림) | 409 `no_cancel_request` |
| `GET /api/merchant/restaurants/{rid}/sales` | merchant | `?from=&to=&group=day\|menu` | `{summary: {order_count, gross_amount, refund_amount, net_amount}, rows: [...], is_test: true}` | |
| `GET /api/merchant/restaurants/{rid}/settlements` | merchant | `?month=YYYY-MM` | `{settlements: [{period_start, period_end, order_count, gross_amount, refund_amount, fee_amount?, net_amount, is_test: true}], note}` 수수료·실제 정산은 계약 전이라 `fee_amount: null` | |
| `GET /api/merchant/restaurants/{rid}/inquiries` · `POST /api/merchant/inquiries/{id}/reply` | merchant | `{body}` | `{inquiries}` / `{inquiry}` | 404 |
| `POST /api/merchant/reviews/{id}/reply` | merchant | `{body}` | `{review}` | 404 |

- **MerchantOrder** = Order 에서 가게에 필요한 것만: `{id, status, status_label, fulfillment, items, amounts, request_note?, customer_label("어르신 고객" 같은 표시 — 이름·연락처 없음), address_text?(배달 주문만), est_prep_minutes?, created_at, history, is_test}`. 결제수단·가족·건강 정보는 없다.
- 신규 주문은 `order.status_changed`(status `paid`) 이벤트로 온다 → 화면이 목록을 다시 읽는다(원문 7.3 "신규 주문 실시간 확인", FR-069: 10초 안). MerchantOrder 의 `accept_deadline_at` 까지 접수하지 않으면 자동 취소된다(D22) — 화면에 남은 시간을 보인다.
- 취소 요청은 `order.cancel_requested` 이벤트로 온다. 순서를 건너뛰는 상태 변경은 409 `invalid_transition`(FR-072).
- 상태 변경은 전부 3.2 `transition(actor_type="merchant")` 을 탄다. 결제 후 거절·취소는 커밋 뒤 `payments.request_full_refund`.
- 신청이 승인(19절)돼야 가게가 `onboarding → partner` 로 가고 주문을 받을 수 있다. 신청만으로는 주문 불가.
- 메뉴의 `allergens` 를 `null` 로 두면 "정보 없음"이다. 빈 목록 `[]` 은 "표시할 재료가 없다고 가게가 알림".

---

## 13. 한도·승인 [계약] — payment-engineer (D13)

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/family/members/{member_id}/limits` | guardian | — | `{limits: LimitSettings, status: LimitStatus}` | 404 |
| `PUT /api/family/members/{member_id}/limits` | guardian | LimitSettings 의 바꿀 칸 | `{limits, status}` 변경 이력은 감사 기록, 구성원에게 `limits.changed` | 400 `invalid_limits`, 422 `invalid_limits`(`same_item_qty_threshold` 범위 밖, T039), 409 `link_not_active` (`preschool_approval_locked` 는 D30 으로 없어짐) |
| `PUT /api/family/members/{member_id}/limits/allowed-menus` | guardian | `{menus_mode, menu_ids: [..], excluded_menu_ids?: [..]}` | `{limits}` 구성원(어르신·아이)마다 "허용 음식"·"빼는 음식"(D31). `excluded_menu_ids` 를 안 보내면 그대로 둔다 | 400, 404 |
| `GET /api/family/members/{member_id}/limits/menu-candidates` | guardian | — | `{member_id, member_user_id, is_child, menus: [MenuChoice](picked·excluded 포함), nutrition_note, is_test: true}` **T041(D35)**: 보호자가 메뉴를 고를 때 보는 후보 — 제휴·데모 가게(제휴 전 candidate 제외)의 판매 중·가격 확인된 메뉴. 확인된 정보(설명·알레르기 표시와 출처)만, `nutrition: null`. 아이면 알레르기 정보 없는 메뉴는 `selectable: false`(`allergy_unknown`) | 403(보호자 아님), 404 |
| `PUT /api/family/members/{member_id}/limits/allowed-restaurants` | guardian | `{restaurants_mode, restaurant_ids: [..]}` | `{limits}` | 400, 404 |
| `POST /api/family/members/{member_id}/limits/pause` · `/resume` | guardian | — | `{limits}` 결제 일시 중지 | 404 |
| `POST /api/family/members/{member_id}/limits/revoke-payment` | guardian | — | `{limits}` 결제 권한 해제(다시 켜려면 `PUT limits` + 동의) | 404 |
| `GET /api/limits/me` | senior, general | — | `{status: LimitStatus, message}` 남은 한도 안내(주문 화면) | |
| `GET /api/family/members/{member_id}/spending` | guardian(연결된 구성원) | `?period=day\|week\|month&date=` | `{period, total_amount, refunded_amount, order_count, by_day: [...], by_restaurant: [...], limit?: {max, used, remaining}, is_test: true}` | 403 `link_not_active`, 404 |
| `GET /api/spending/me` | general, senior, guardian | 같음 | 같음(본인) | |
| `GET /api/approvals` | guardian | `?status=pending\|all&limit=&before=` | `{approvals: [Approval], pending_count}` | |
| `GET /api/approvals/{id}` | guardian(그 가족), 요청한 사람(어르신 — 아동 403) | — | `{approval}` | 404 |
| `POST /api/approvals/{id}/approve` | guardian | `Idempotency-Key` | `{approval, order: Order, next: {action, payment_id?}}` | 409 `approval_not_pending`(이미 처리·만료), `approval_expired`, `approval_superseded`(주문 내용이 바뀜) |
| `POST /api/approvals/{id}/reject` | guardian | `Idempotency-Key`. `{reason_code?: "not_meal_time"\|"already_ate"\|"too_expensive"\|"etc"}` | `{approval, order}` | 409 같음 |
| `GET /api/family/members/{member_id}/stored-method` | guardian | — | `{consent?: {provider, method_label: "등록한 테스트 결제수단(실제 카드 아님)", consented_at}, supported}` | |
| `PUT /api/family/members/{member_id}/stored-method` · `DELETE …` | guardian | `{agree: true}` | `{consent}` / `{ok}` 무인 결제 동의·철회(`mock` 에서만) | 409 `stored_method_unsupported` |

- 한도 검사·예약은 주문 만들기와 **같은 트랜잭션**(3.1). 사용액 = 기간 안 예약 중 `held`·`captured` 의 (금액 − 환불액) 합. 기간은 주문 요청 시각의 한국 시간 기준, 주의 시작은 월요일(설정 가능).
- 승인: 주문당 대기 중 1건. 유효기간 기본 15분(`approval_ttl_min`). 승인·거절은 한 번만 반영된다(두 번 눌러도, 승인과 거절이 동시에 와도). 승인하면 주문 `awaiting_approval → awaiting_payment`, 거절하면 `approval_rejected` + 예약 해제, 만료는 정리 작업이 `approval_expired`.
- 승인·결제 API 는 보호자만. 어르신·아동 세션은 403(T-1, T-2, P22). 아동은 승인 내용을 볼 수 없다.
- **기본 동작(D17)**: 금액 한도(건당·하루·주·월)를 넘으면 기본은 **보호자 승인 요청**(`over_limit_action: "request_approval"`, 보호자가 `block` 으로 바꿀 수 있음). 결제 일시 중지·주문 가능 시간 밖·허용되지 않은 음식점/메뉴(빼는 메뉴 포함)는 승인 요청 없이 **차단**(3.1 코드). ~~미취학 아동은 항상 승인.~~ D30: 구성원마다 '주문마다 내 허락 받기'(기본 꺼짐)를 켠 경우만 매번 승인(아이 `child_always`, 어르신 `threshold`).
- **기본값(D18, 운영 설정)**: 승인 유효 15분, 결제 유효 15분, 주 시작 월요일 0시(Asia/Seoul), 환불은 **주문한 날**의 한도를 되살린다.
- **일반 사용자(D21)**는 본인이 결제하고 가족 한도가 없다 — 이 절의 한도·승인은 가족 구성원(어르신·아이)에게만 적용된다. `GET /api/limits/me` 는 일반 사용자에게 `{status: null}`.
- 한도를 한 번도 정하지 않은 어르신의 동작(한도 없음으로 볼지)은 payment-engineer 가 확정한다(열린 결정 2).

---

## 14. 결제·환불·웹훅 [계약] — payment-engineer (`docs/04_payment_design.md` 10절)

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/payments/config` | 누구나 | — | `{provider: "mock"\|"toss_test", is_test: true, stored_method_supported, test_notice}` | |
| `POST /api/orders/{order_id}/payments` | 결제 책임자(guardian, 또는 본인 결제인 general·guardian) | `Idempotency-Key` | 201 `{payment: Payment}` — `next_action: "open_checkout"` 이면 `checkout` 으로 결제창을 연다 | 409 `order_not_awaiting_payment`, `approval_required`, `payment_in_progress`(이미 있는 결제를 `payment` 에 돌려줌), 403 |
| `GET /api/payments/{payment_id}` | 주문의 주인(아동 제외)·결제 책임자·운영자 | — | `{payment}` 화면이 주기적으로 확인 | 404 |
| `GET /api/payments/return/success` · `/fail` | PG 가 브라우저를 돌려보내는 주소 | PG 가 붙인 `paymentKey`·`orderId`·`amount` | 검증 → 승인 → 결과 화면으로 302. 금액·주문번호가 저장값과 다르면 승인하지 않고 결제 `failed` | — |
| `POST /api/payments/{payment_id}/cancel` | 결제 책임자, 운영자 | `Idempotency-Key`. `{reason}` | `{payment}` 결제 전 취소 또는 전액 취소 | 409 `payment_not_cancelable` |
| `POST /api/payments/{payment_id}/refunds` | merchant(자기 가게 주문), admin | `Idempotency-Key`. `{amount, reason}` | 201 `{refund: Refund, payment}` 부분 환불 | 409 `refund_exceeds_balance`, `payment_not_refundable` |
| `POST /api/webhooks/pg/{provider}` | PG 서버 | 원문 그대로(서명 헤더) | 200(먼저 응답, 처리는 뒤에서). 서명이 틀리거나 5분 넘은 전송은 401 | — |
| `GET /mockpg/checkout` · `POST /mockpg/authorize` | 결제 책임자의 브라우저(`mock` 일 때만 열림) | 결제 식별값 | 모의 결제창("밥마중 테스트 결제창 · 실제 결제가 아닙니다", [테스트 결제 승인] [취소]) → `return/success` 로 | 404(`toss_test` 일 때) |

- 구현은 `PaymentProvider` 인터페이스의 `mock`(기본)과 `toss_test`. `toss_test` 는 CEO 가 개발자센터에서 받은 `test_` 키가 환경 변수에 있을 때만 켜지고, `live_` 키가 있으면 서버가 뜨지 않는다(D12). 옛 문서용 공개 키에 기대지 않는다.
- 주문당 진행 중 결제 1건(DB 유일 인덱스). 승인 호출은 한 번만(`pending → confirming` 을 바꾼 요청만 PG 를 부른다). 결과를 모르면 `unknown` 으로 두고 PG 조회로 확정한다.
- 결제 확정 = 한 트랜잭션에서 결제 `paid` + 예약 `captured` + 주문 `paid`(3.2). 이때부터 가게에 주문이 보인다.
- 카드번호·유효기간·보안코드 입력 칸은 어디에도 없다. `method_label` 은 "카드" 같은 글자뿐이다.
- 결제 완료 주소는 로그인 쿠키가 없어도 DB 대조가 맞으면 승인까지 진행한다(PG 의 10분 제한) — privacy-security-engineer 검토 대상.
- 화면 문구 열쇠: `payment.declined`(결제가 안 됐어요) `payment.expired`(시간이 지나서 다시 해야 해요) `payment.checking`(결제를 확인하고 있어요) `payment.unavailable`(지금은 결제할 수 없어요).
- 모의 PG 의 "PG 쪽 장부" 표(`mock_pg_*`)는 payment-engineer 가 자기 마이그레이션(040번대 — `040_payments_mock_pg.sql`)으로 더했다.

T033 반영(변경 요청 T025, 13·14절)
- `PUT /api/family/members/{id}/stored-method` 선택 칸 `test_token`(모의 PG 테스트 결제수단 고르기 — 카드 정보가 아니다).
- 한도 막힘(LimitBlocked) 오류 응답에 `message_key`(아동 문구 열쇠). Payment 에 `expires_at`, `failure`(보호자·운영자만 보임).
- 열린 결정 1 확정: 한도를 정하지 않은 어르신 = 금액 한도 없음. 단 무인 결제 동의가 없으면 `payment_request` 로 보호자 결제 승인을 거친다.
- 결제 마이그레이션은 `040_payments_mock_pg.sql`(번호 대역은 `backend/README.md`).

---

## 15. 배달 [계약] — delivery-integration-engineer

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/orders/{order_id}/delivery` | 주문을 볼 수 있는 사람 | — | `{delivery?: Delivery, notice: "테스트 배달이에요. 실제로 배달되지 않아요."}` (주문 응답의 `delivery` 와 같음) | 404 |
| `GET /api/delivery/adapters` | merchant, admin | — | `{adapters: [{id: "test", label: "테스트 배달 어댑터", is_test: true, available}]}` | |
| `POST /api/delivery/test/orders/{order_id}/advance` | merchant(자기 가게), admin | `{to: "assigned"\|"picked_up"\|"delivered"\|"failed"}` | `{delivery, order}` 테스트 배달 어댑터를 손으로 넘긴다 → 주문 `ready → delivering → delivered` | 409 `invalid_transition`, `not_delivery_order` |
| `GET /api/admin/delivery/calls` | admin | `?ok=false&limit=` | `{calls: [{id, adapter, op, order_id?, ok, error?, created_at}]}` 어댑터 호출·연결 오류 기록 | |

- 실제 배달대행사와 연결되지 않는다. 화면·기록에 "테스트"라고 밝히고 실제 배송 중인 것처럼 보이지 않게 한다(원문 12절).
- 어댑터 공통 모양(기존 `adapters.py` 를 이어 씀): `request(order) → {external_ref}`, `status(delivery)`, `cancel(delivery)`. 모든 호출은 `delivery_adapter_calls` 에 남는다. 연결 오류는 `ok=0` + `admin.alert`.
- 주문 상태 변경은 3.2 `transition(actor_type="delivery_adapter")`.
- **데모 자동 진행**: demo 가게의 `demo_auto_progress` 가 켜져 있을 때만, 주기 작업이 `domain.order_state.DEMO_AUTO_PLAN`(결제 뒤 0·10·20·30초)대로 `transition(actor_type="demo_auto")` 을 부른다. 기록과 화면에 표시된다. 그 밖의 가게는 시간으로 넘어가지 않는다.
- 배달 불가·실패: 주문은 `ready` 에 머물고 운영자·가게에 알림 → 운영자가 취소하면 환불.

T033 반영(변경 요청 T026)
- `advance` 의 `to` 에 `requested`(조리 완료 뒤 배달 요청, 실패 뒤 다시 요청) 추가. `assigned` 를 바로 보내면 요청부터 한다.
- 오류 추가: `503 delivery_adapter_error`(어댑터 연결 오류), `409 out_of_service_area`.
- Delivery 칸 추가: `adapter_label, status_label, fail_reason, fail_reason_label, external_ref, attempts, notice`. `GET /api/admin/delivery/calls` 응답에 `has_more`, `?before=`.
- `admin.alert` 의 `payload.kind` 에 `delivery_failed` 추가.
- 주문이 취소·거절되면 `order_status.transition` 이 같은 트랜잭션에서 진행 중 테스트 배달을 취소한다(3.2).

---

## 16. 추천·개인화 항목·메모리 [계약] — personalization-engineer, memory-curator

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/recommendations` | general, senior, guardian(+`for_user_id`, 아이 포함), **child(본인, T036)** | `?for_user_id=&include_more=true&restaurant_id=` | `{for_user_id, cards: [RecoMenu](최대 3), more: [RecoMenu](최대 6), health_note?, disclaimer, zero_result_reason?, log_id, algorithm_version}` — **어르신 메인 화면은 이 응답만으로 그린다**(D28): 카드마다 메뉴와 음식점 이름이 같이 온다 | 403 `link_not_active`, 404 |
| `POST /api/recommendations/feedback` | 같음 | `{log_id?, menu_id, action: "selected"\|"rejected"}` | `{ok}` 주문·취소는 서버가 스스로 기록 | 400 |
| `GET /api/profile` | 본인, guardian(+`for_user_id`: 연결된 구성원) | `?for_user_id=&kind=` | `{items: [ProfileItem], pending_confirmations: [ProfileItem], consent: {health_info: bool, health_info_state: "granted"\|"withdrawn"\|"none"}}` — 건강 정보 동의를 철회했으면 건강·알레르기 항목은 빠진다 | 403 `link_not_active`, 403 `consent_withdrawn`(철회 뒤 `kind` 가 allergy·health_condition·dietary_restriction — T033, S-06) |
| `POST /api/profile/items` | 본인(아동 제외), guardian(연결된 구성원) | `{for_user_id?, kind, key, value?}` | 201 `{item}` — `source` 는 서버가 정한다(본인 `self_stated`, 보호자 `guardian_entered`). **같은 `kind`+`key` 가 이미 쓰이고 있으면 새 줄을 만들지 않고 그 줄을 갱신**한다(응답 `id` 는 기존 것, 이력은 남음 — T033) | 403 `health_consent_required`(건강 정보 동의 없음 — PR-10), 403 `consent_withdrawn`(철회함), 400 `invalid_item` |
| `PATCH /api/profile/items/{id}` · `DELETE …` | 같음 | `{value?}` | `{item}` / `{ok}` 지우면 추천·음성 프롬프트에서 바로 빠진다 | 404 |
| `POST /api/profile/items/{id}/confirm` · `/retract` | 본인, guardian(연결된 구성원) | — | `{item}` 확인 대기(`pending_confirmation`) 항목을 확정 / 철회 | 404, 409 `not_pending` |
| `GET /api/memory` | 본인, guardian(연결된 구성원 — 접근 기록이 남는다) | `?for_user_id=&limit=&before=` | `{notes: [ProfileItem(kind=note 등 대화에서 온 것)], has_more}` | 403 `link_not_active` |
| `PATCH /api/memory/{id}` · `DELETE /api/memory/{id}` | 본인, guardian(연결된 구성원) | `{value}` | `{item}` / `{ok}` | 404 |
| `DELETE /api/memory` | 본인 | `?confirm=true` | `{ok, deleted}` 대화 메모리 전체 삭제 | 400 `confirm_required` |
| `GET /api/admin/recommendations/logs` | admin | `?user_id=&limit=` | `{logs: [{id, user_id, algorithm_version, weights, stages, candidates, result_menu_ids, created_at}]}` | |

- **RecoMenu** = Menu(짧게) + `{reason, restaurant: {id, name, is_demo}, total_preview: {items_amount, delivery_fee, total_amount}, allergy_check}` — 어르신 카드에는 음식점 이름만 간단히 표기하고, 누르면 `POST /api/cart/quick` 으로 간다. 주문할 수 없는 가게(candidate 등)의 메뉴는 추천에 나오지 않는다(1단계). 점수 요소·가중치는 사용자 응답에 넣지 않고 `recommendation_logs` 에 남긴다(운영자·비교 평가용).
- 추천 순서(원문 10.3): ① 배달 가능 지역·영업 상태 ② 품절 ③ 알레르기·필수 제한(**절대 완화하지 않는다**, 수치를 모르면 제외) ④ 보호자 한도·주문 조건(`limits.preview`, `allowed_menu_ids`) ⑤ 음식 선호·최근 주문 ⑥ 시간대·가격 선호 ⑦ 순위 ⑧ 쉬운 추천 이유. 단계마다 남은 후보 수를 `stages` 에 기록한다. 출발점은 `domain/rules.py`(옛 규칙, 테스트 유지).
- 결과가 0개면 `zero_result_reason`(예: `health_conditions_too_strict`)을 주고, 조건을 완화해 채우지 않는다. 아이에게 보호자가 고른 메뉴가 하나도 없으면 `zero_result_reason: "child_menu_not_set"`(T041, D35).
- 건강·알레르기 항목(`is_sensitive`)의 규칙(원문 10.4):
  - LLM(`source: llm_inferred`)은 이 항목을 확정(`confirmed`)하거나 지울 수 없다(서비스 함수가 403 `confirmation_required`) — `pending_confirmation` 으로만 만들 수 있고(스키마가 막는다), 본인 또는 보호자가 화면에서 `confirm`/`retract` 한다.
  - **막는 쪽은 바로, 푸는 쪽은 확인 뒤**: 확인 대기 중인 알레르기도 주문 검사에서는 막는 데 쓰인다(`effective: true`). 지우거나 완화하는 것은 확인을 거쳐야 반영된다.
  - 건강 정보 동의(`consents.health_info`)가 없으면 저장 API 가 403(PR-10). 공개 베타는 합성 데이터만(PR-01).
- 충돌·일시적 기분: 옛 값을 지우지 않고 `superseded` 로 남긴다. "오늘은 생선 말고" 같은 말은 `recent_preference`(+`expires_at`)로 두고 장기 선호를 바꾸지 않는다. 한 번의 행동으로 확정하지 않는다(원문 10.2).
- 아동에게는 행동 기반 개인화 추천을 하지 않는다(아이 요청에서는 행동 항목을 만들지 않는다). **T036(D30·D31)**: 아이도 `GET /api/recommendations` 를 쓴다 — 후보는 보호자가 그 아이에게 고른 메뉴(빼는 메뉴·알레르기 정보 없는 메뉴 제외)뿐이고, 순서는 보호자가 넣은 아이 선호(`category_pref`·`tag_pref`)·보호자가 정한 순서(`guardian_order` 요소)·별점(T037)으로 정한다. 카드 `reason` 은 아이 말투("엄마 아빠가 골라 준 음식이야"). 카드에는 사진·음식점 이름·가격이 있다. 아이는 `for_user_id` 로 다른 사람 것을 볼 수 없다(404). 어르신은 보호자가 정한 허용·빼는 메뉴(`allowed_menu_ids`)를 따른다.
- 음성 비서는 이 절의 서비스 함수를 직접 부른다(18절). 메모리 읽기는 삭제된 것을 뺀 것만.
- **별점 반영(D32, T037)**: ⑥ 뒤에 점수 요소 `popularity` 를 더한다. 메뉴별 평점 = **다른 사용자 리뷰만**(추천받는 사람 본인 리뷰 제외, 상태 visible, 주문 1건의 별점은 그 주문에 담긴 메뉴마다 1표),
  표본 보정 평균 `(C·m + Σr)/(C + n)`(C = `review_popularity_prior` 기본 5, m = 같은 조건의 전체 평균). 요소 값 = `(보정 평균 − m) × review_popularity_weight`(기본 1.0) — 리뷰가 없는 메뉴는 0, 평균보다 낮으면 감점.
  `recommendation_logs.candidates_json` 의 요소 값에 `{avg, n, adjusted, global_mean, is_demo, weight, reason}` 을 남긴다. 이 요소가 가장 큰 이유이고 표본이 `review_reason_min_count`(기본 3)개 이상이며 평균보다 높을 때만
  카드 `reason` = "다른 분들이 좋아했어요(★4.6, 12명)"(데모 리뷰가 섞이면 끝에 "(데모 리뷰)"). 데모 리뷰도 계산에 넣는다.

T033 반영
- `value` 를 안 주거나 `true` 를 주면 `null` 로 저장한다("있음"은 항목이 있다는 것으로 충분 — 화면에 'true' 가 보이지 않게). 글자는 앞뒤 공백을 지운다. 민감 항목의 `false` 는 "이제 없음"(LLM 제안·확인 뒤 반영)에만 쓴다.
- `health_condition` 의 `key` 는 `GET /api/health-conditions` 의 `id`(예: `hypertension`). 이름(`"혈압이 높아요"`)이나 대소문자가 달라도 서버가 `id` 로 바꿔 저장한다. 목록에 없는 조건은 `value.limits` 가 있어야 한다(없으면 400 `invalid_item`).
- LLM 이 이미 확정된 같은 알레르기·건강 항목을 다시 말하면 확인 대기 줄을 또 만들지 않고 기존 항목을 돌려준다.
- 동의 판정은 17절 `privacy.consent_status / require_consent` 하나로 한다.

---

## 17. 개인정보 [계약] — privacy-security-engineer

| 방식·주소 | 역할 | 요청 | 응답 | 오류 |
|---|---|---|---|---|
| `GET /api/consents` | 로그인(아동 것은 보호자가 `?for_user_id=`) | — | `{consents: [{kind, version, granted, given_by: "self"\|"guardian", created_at, withdrawn_at?}], required: [..], optional: [..]}` | |
| `POST /api/consents` | 본인(아동 제외), guardian(아동 것) | `{for_user_id?, kind: "health_info"\|"voice_llm"\|"stored_method", granted: true}` | 201 `{consent}` 시각·문서 버전 저장 | 400 `invalid_consent` |
| `POST /api/consents/{kind}/withdraw` | 같음 | `{for_user_id?}` | `{ok, effects: [..]}` 철회하면 그 정보 사용을 멈추고 파기한다(PR-11). 무엇이 지워졌는지 알려 준다. 그 뒤 해당 정보 조회는 403 `consent_withdrawn` | 409 `consent_required_for_service`(필수 동의는 탈퇴로) |
| `GET /api/privacy/access-log` | 본인(아동 것은 보호자) | `?limit=&before=` | `{entries: [{actor_name, actor_role, scope, action, resource, via, created_at}], has_more}` 누가 내 정보를 봤는지(PR-35) | |
| `GET /api/privacy/export` | 본인 | — | `{user, family_link?, addresses, orders, profile_items, consents, access_log, exported_at}` 본인 데이터만(PR-21) | |
| `POST /api/privacy/requests` | 본인, guardian(아동 것) | `{kind: "access"\|"correction"\|"deletion"\|"suspension"\|"account_deletion", detail?}` | 201 `{request: {id, kind, status: "received", received_at, due_at}}` 기한은 접수일 + 10일(설정값) | 400 |
| `GET /api/privacy/requests` | 본인 | — | `{requests: [...]}` | |
| `DELETE /api/me` | 본인(아동·보호자가 만든 계정 제외 — 보호자가 구성원 삭제로) | `{password?, confirm: true}` | `{ok}` 계정 삭제 요청 접수 + 모든 세션 종료. 파기 범위·보존 항목은 처리방침대로 | 400 `confirm_required`, 409 `has_active_orders` |
| `GET /api/legal/documents` | 누구나 | — | `{documents: [{kind: "privacy"\|"terms"\|"refund", version, url, is_draft: true, note: "법률 전문가 검토가 필요한 초안"}]}` | |

- 이미 [구현] 인 것(6절): 가족 연결 본인 동의, 연결 해제, 접근 기록 쓰기(`core.access.require_view`), 감사 기록, 로그 가리기, 세션·시도 제한. 이 절은 그 위에 열람·내보내기·철회·삭제를 더한다.
- 광고성 동의 종류는 스키마에 없다(PR-03). 위치 정보는 받지 않는다(PR-04).
- 계정 삭제: `users`·프로필·메모리 줄을 지우고, 법령상 남겨야 하는 주문·결제 기록은 이름 등을 뺀 최소 항목만 분리해 남긴다(PR-23 — 보존 기간은 확인 필요).
- 처리방침·이용약관·환불 정책 화면(`/shared/legal/…`)은 초안이고 "법률 전문가 검토가 필요한 문서"라고 표시한다. 푸터에서 항상 연결(PR-24).

T033 반영(변경 요청 T028)
- `DELETE /api/me`: `users` 줄은 주문·감사 기록이 가리키므로 지우지 못한다 → 이름·아이디·비밀번호를 지운 '탈퇴한 사용자' 껍데기로 남기고, 보존할 주문은 `retained_order_records` 로 분리한다. 오류 추가: 400 `wrong_password`, 409 `family_members_remain`(보호자는 구성원 정리 뒤 삭제), 403 `forbidden_role`(아동·보호자가 만든 계정·음식점·운영자).
- `GET /api/consents` 응답에 `for_user_id`, `state: {kind: "granted"|"withdrawn"|"none"}`, 각 동의에 `id`. 동의·요청 API 의 `for_user_id` 는 보호자 → 자기 가족 아동만.
- 건강 정보 동의 철회 뒤 `GET /api/profile?kind=<건강 항목>` 은 403 `consent_withdrawn`, 저장도 403 `consent_withdrawn`(16절).

---

## 18. 음성 [계약] — voice-lead, speech-engineer

| 방식·주소 | 역할 | 내용 |
|---|---|---|
| `GET /api/voice/config` | 로그인 | `{available, reason?: "no_api_key"\|"model_unavailable"\|"role_not_supported", roles: ["senior", "guardian"], voice_rate, needs_consent: bool}` — 쓸 수 없으면 화면은 음성 버튼을 숨기지 않고 "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"를 보인다. 화면 주문은 그대로 된다 |
| `WS /ws/voice?slot=<slot>` | senior, guardian(아동은 미정) | **쿠키 세션으로 인증**한다(주소에 역할·접속 번호를 적던 방식은 없앰). 세션이 없으면 닫기 코드 4401, 역할이 안 되면 4403 |

- 연결 1개 = 로그인한 사용자 1명. 음성 어댑터는 **그 사용자의 Actor 로** 서비스 함수를 직접 부르거나(주문 만들기: `services.orders.create(via="voice")`), 같은 프로세스 안에서 계약 HTTP 경로를 그 사용자 세션으로 부른다(T033, 변경 요청 T029 — 어느 쪽이든 화면 API 와 같은 권한 검사 경로). 브라우저가 올린 설정·주문을 믿는 통로(`sync_up`)는 없다.
- 메시지(기존 흐름 유지): 올림 `start` `text` `audio` `speak` `silence` / 내림 `say` `audio` `heard` `thinking` `listen` `done` `busy` `error`.
  새로: `{"type": "changed", "what": "orders"|"cart"|"settings"|"profile"}`(화면이 해당 API 를 다시 읽는다), `{"type": "ui", "screen": "...", "order_id"?: "ord_…"}`(화면 이동 제안).
  `sync`·`sync_up`·`/api/memory` 통째 교체·`/api/reset`·`/api/check` 는 없앴다.
- 쓰기는 두 단계: `prepare_*` → 사용자의 "네" → 실행. 확인 번호는 서버가 발급·검증한다(`action_confirmations`, 3.3). LLM 에게 번호를 보여 주지 않는다. 금액·한도·알레르기·주문 상태는 서버가 정한다.
- 모델 이름(LLM·STT·TTS)은 환경 변수(D10). 기존 모델의 종료 일정 때문에 교체는 CEO 결정(C01) 뒤.
- 외부 LLM 으로 대화를 보내는 것은 `voice_llm` 동의가 있어야 한다(17절). 동의 전의 음성 요청은 `error` 메시지 `consent_required` 로 거부한다(FR-137).

툴 ↔ 서비스 함수(툴 계약 v1.0 은 voice-lead 가 `docs/voice/tool_contract.md` 에 확정)

| 툴 | 부르는 것(화면 API 와 같은 서비스) |
|---|---|
| `get_context` | `auth.me` + 가족 연결 + 진행 중 주문 + `ui_settings`(안내 속도) |
| `search_restaurants` / `search_menus` / `get_menu_detail` | 10절 catalog 서비스(`orderable`, `not_orderable_reason`, `allergy_check` 그대로) |
| `get_recommendations` | 16절 |
| `get_spending_limit` | `limits.preview` / 13절 `LimitStatus` |
| `prepare_order` → `place_order` | 장바구니 서비스 → `confirmations.prepare` → (네) → `confirmations.consume` → 주문 만들기(`via="voice"`). 결과: 주문 또는 승인 대기 |
| `get_order_status` | 11.2 주문 조회(저장된 상태) |
| `prepare_cancel` → `cancel_order` | 확인 번호 → 주문 취소 |
| `acknowledge_arrival` | `POST /api/orders/{id}/ack` 와 같은 서비스 |
| `list_orders` / `list_notifications` | 11.2 / 8절 |
| `get_approval_status` / `prepare_approval_response` → `respond_approval`(보호자) | 13절 |
| `get_settings` / `prepare_settings_change` → `apply_settings_change` | 16절 개인화 항목·7절 화면 설정. 건강·알레르기는 확인 대기로만 |
| 메모리 읽기·쓰기 제안 | 16절(`llm_inferred`, 민감 항목은 `pending_confirmation`) |
| `rate_order(order_id?, stars 0..5)` | `POST /api/orders/{id}/review`(`order_id` 없으면 `GET /api/reviews/pending` 의 첫 주문). **확인 질문 없이 바로 저장**(돈이 오가지 않음 — D32) |
| `open_screen` | 서버 호출 아님 → `ui` 메시지 |

별점 묻기(D32, T037): 화면이 `review.prompt` 이벤트를 받으면 음성 세션이 먼저 "방금 드신 ○○ 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?"라고 묻는다(`say` 에 `expects: "stars"`).
다음 말에서 숫자를 규칙으로 알아들으면(LLM 없이 — "별 네 개", "4개", "다섯", "0점") `rate_order` 로 저장한다. "나중에"면 저장하지 않고, 두 번 못 알아들으면 평소 대화로 넘어간다.
세션 함수는 `VoiceSession.ask_review(emit, payload)`. 웹소켓 올림 메시지 `{"type": "review_prompt", "order_id"?}` 로 이 함수를 부르는 연결은 `routers/voice.py` 에 아직 없다(변경 요청 T037).

오류 봉투의 코드는 이 문서의 오류 코드를 그대로 쓴다(예: `limit_daily_exceeded`, `restaurant_not_orderable`, `allergy_unknown`, `approval_expired`). 서버 연결이 안 되면 `backend_unavailable`.

---

## 19. 운영자 [계약] — backend-engineer

모두 `admin` 만. 다른 사람의 정보를 열면 접근 기록이 남는다. 운영자 계정은 서버 환경 변수로만 만든다(비밀번호를 문서·화면에 적지 않는다).

| 방식·주소 | 요청 | 응답 |
|---|---|---|
| `GET /api/admin/merchant-applications` | `?status=` | `{applications: [...]}` |
| `POST /api/admin/merchant-applications/{id}/approve` · `/reject` | `{note?}` | `{application, restaurant?}` 승인: 가게 생성 또는 candidate 연결 → `onboarding`, 신청자를 가게 계정(`restaurant_staff` owner)으로 연결하고 `merchant_applications.restaurant_id` 를 기록 |
| `GET /api/admin/restaurants` | `?status=&q=&verify_status=` | `{restaurants: [Restaurant + admin_approved + source]}` |
| `PATCH /api/admin/restaurants/{id}` | `{status?, admin_approved?, verify_status?, source_notes?}` | `{restaurant}` — `partner` 로 바꾸려면 제휴 근거 메모가 필수(409 `partner_requires_evidence`). `demo` 는 시드로만 |
| `GET /api/admin/restaurants/{id}/menus` · `PATCH /api/admin/menus/{id}` | `{verify_status?, allergens?, is_available?}` | 메뉴 정보 검증 |
| `GET /api/admin/users` · `GET /api/admin/users/{id}` | `?role=&q=&status=` | `{users: [User + status + family?]}` 건강·메모리 내용은 없음 |
| `POST /api/admin/users/{id}/suspend` · `/restore` | `{reason}` | `{user}` 세션도 끝난다 |
| `GET /api/admin/families` · `GET /api/admin/families/{id}` | | `{families: [{id, name, guardian, member_count}]}` / 구성원·연결 상태 |
| `GET /api/admin/orders` · `GET /api/admin/orders/{id}` | `?status=&restaurant_id=&from=&to=&refund_pending=true` | `{orders: [Order + payment + delivery]}` |
| `POST /api/admin/orders/{id}/cancel` | `Idempotency-Key`. `{reason_code, note}` — `reason_code` 는 서버 기준 7개: `customer_request` `store_issue` `delivery_issue` `payment_issue` `duplicate` `test_cleanup` `etc`(그 밖은 400 `invalid_request`). `note` 1~500자 필수 | `{order}` 어느 진행 단계에서든. 결제했으면 커밋 뒤 전액 환불(`payments.request_full_refund(conn=)`), 결제 전이면 결제·한도 예약 정리, 진행 중 테스트 배달 취소 |
| `GET /api/admin/payments` | `?status=&from=&to=` | `{payments: [Payment + failure_kind + failure_code], consistency_violations}` |
| `GET /api/admin/failures` | `?kind=order\|payment\|delivery\|server&from=&to=` | `{order_failures: [...], payment_failures: [...], adapter_errors: [...], server_errors: [{request_id, path, error_type, created_at}]}` 서비스 장애·주문 실패 기록 |
| `GET /api/admin/inquiries` · `POST /api/admin/inquiries/{id}/reply` · `/close` | `{body}` | 고객 문의 관리 |
| `GET /api/admin/access-log` · `GET /api/admin/audit-log` | `?subject_user_id=&actor_user_id=&action=&from=&to=` | 개인정보 접근 기록 / 감사 기록 |
| `GET /api/admin/privacy-requests` · `POST /api/admin/privacy-requests/{id}/complete` · `/reject` | `{result_note}` | 기한(10일) 넘은 것 표시 |
| `GET /api/admin/metrics` | `?from=&to=` | `{users_by_role, active_users, orders: {count, by_status, completed, canceled, rejected}, approvals: {requested, approved, rejected, expired}, payments: {paid_amount, refunded_amount}, voice_orders, is_test: true}` 서비스 이용 지표 |
| `GET /api/admin/stats/restaurants` | `?from=&to=` | `{rows: [{restaurant_id, name, order_count, gross_amount, refund_amount}], is_test: true}` 음식점별 주문량·매출 |
| `POST /api/admin/demo/reset` | `{confirm: true}` | `{ok}` 데모 계정의 주문·알림 등을 처음 상태로(데모 데이터만. `BM_DEMO_SEED=1` 일 때만) |
| `POST /api/admin/orders/{id}/cancel-request/approve` · `/reject` | `{note?}` | `{order}` 고객의 취소 요청을 운영자가 처리(D16) |
| `GET /api/admin/settings` · `PUT /api/admin/settings` | `{candidate_public?, merchant_accept_timeout_min?, approval_ttl_min?, payment_ttl_min?, week_start?, cancel_after_accept?, refund_restores_order_day?}` | `{settings}` 운영 설정(아래 표). 바꾸면 감사 기록이 남는다 |
| `GET /api/admin/service-areas` · `POST …` · `PATCH /api/admin/service-areas/{id}` | `{sigungu, dong, active?}` | `{areas}` 허용 행정동 목록(D24) |

운영 설정(`core.runtime_settings` [구현] — 표 `app_settings`, 줄이 없으면 기본값)

| 이름 | 기본 | 뜻 | 결정 |
|---|---|---|---|
| `candidate_public` | true | 제휴 전 음식점을 공개 화면에 보인다("입점 준비 중", 주문 불가, 메뉴마다 출처) | D26 |
| `merchant_accept_timeout_min` | 5 | 음식점이 이 시간 안에 접수하지 않으면 자동 취소·환불 | D22 |
| `approval_ttl_min` / `payment_ttl_min` | 15 / 15 | 보호자 승인·결제 대기 유효 시간(분) | D18 |
| `week_start` | 0(월요일 0시, 한국 시간) | 주간 한도의 시작 | D18 |
| `cancel_after_accept` | "request" | 접수 뒤 주문한 쪽의 취소: 취소 요청 → 음식점·운영자 승인 | D16 |
| `refund_restores_order_day` | true | 환불은 주문한 날의 한도를 되살린다 | D18 |

세션 유지 시간·시도 제한·초대 번호 유효 시간은 서버 환경 변수다(`.env.example`).

---

## 20. 원문 7~12절 기능 대응 점검

원문의 항목을 하나씩 대조했다. 빠진 것이 보이면 변경 요청으로 알려 주세요.

**7.1 계정·역할** — 6개 유형: `users.role`(5절) · 권한 구분: 아키텍처 7절 표, `core/access` · 보호자 1명이 여러 구성원: 6절 [구현]

**7.2 일반 배달 기능**

| 원문 | 엔드포인트 |
|---|---|
| 회원가입·로그인 | 5절 [구현] |
| 주소 등록·변경, 서비스 가능 지역 확인 | 9절 |
| 카테고리 탐색, 음식점·메뉴 검색, 가격·카테고리·배달 가능 필터 | `GET /api/categories` `/api/restaurants` `/api/search`(일반·보호자 화면 — D28) |
| 음식점 상세, 메뉴 사진·가격·설명 | `GET /api/restaurants/{id}` `/api/menus/{id}` |
| 메뉴 옵션·수량, 장바구니, 금액·배달비 계산 | 11.1 |
| 할인·쿠폰 구조 | 11.4 + `Cart.coupon` |
| 주문 전 최종 확인 | `GET /api/cart` → `POST /api/orders {confirm: true}` |
| 결제 | 14절 |
| 주문 상태 조회 | `GET /api/orders/{id}` + 8절 이벤트 |
| 주문 취소·환불 | `POST /api/orders/{id}/cancel`(접수 전 바로 취소 / 접수 뒤 취소 요청 — D16) + 14절 환불 |
| 주문 내역, 재주문 | `GET /api/orders`, `POST /api/orders/{id}/reorder` |
| 즐겨찾기, 리뷰·평점 | 10절 |
| 알림 | 8절 [구현] |
| 고객 문의 | 11.5, 12절, 19절 |
| 배달·포장 | `Cart.fulfillment`, 상태 `picked_up` |
| 가짜 리뷰 금지·데모 구분 | `rating: null`, `Review.is_demo` |

**7.3 음식점 관리자**(12절): 입점 신청·계정 생성 `POST /api/merchant/applications` · 정보 등록·수정 `PATCH restaurants/{rid}` · 영업시간 `PUT …/hours` · 메뉴 등록·수정·삭제·가격·옵션 `menus`·`option-groups` · 품절 `PUT …/sold-out` · 신규 주문 실시간 확인 `GET …/orders` + 이벤트 · 접수·거절 `accept`·`reject` · 예상 조리 시간 `accept {prep_minutes}` · 조리 완료·배달 상태 `ready`·`dispatch`·`complete` · 주문 내역 `GET …/orders?status=all` · 판매·정산 `sales`·`settlements` · 고객 문의 `inquiries`. "가게가 상태를 바꾸면 사용자·보호자 화면에 반영": 3.2 + 8절 [구현, 테스트 있음].

**7.4 서비스 관리자**(19절): 입점 승인·거절 · 음식점·메뉴 검증 · 사용자·가족 관리 · 주문 현황 · 결제 상태 · 장애·주문 실패 기록(`failures`) · 문의 관리 · 개인정보 접근 기록 · 이용 지표(`metrics`) · 음식점별 주문량·매출(`stats/restaurants`). 관리자 권한 분리: `role=admin`, 가입 불가.

**8.1 보호자 결제 한도**(13절): 건당·하루·주간·월간 · 일정 금액 이상 승인(`approval_threshold`) · 주문 가능 시간대(`allowed_hours`) · 주문 가능 음식점·메뉴(`allowed-restaurants`·`allowed-menus`) · 일시 중지·권한 해제(`pause`·`revoke-payment`) · 남은 한도 안내(`GET /api/limits/me`, `Cart.limit`) · 한도 도달 시 차단 또는 승인 요청(`over_limit_action`) · 백엔드 검사·동시성(3.1 같은 트랜잭션, `BEGIN IMMEDIATE`).

**8.2 보호자 승인**(13절): 요청 → 보호자 알림(`approval.requested`) → 승인·거절 → 결제·주문 · 유효기간(`expires_at`) · 중복 승인 방지(`approval_not_pending`) · 금액 변경 시 재승인(주문 내용 해시, `approval_superseded`).

**8.3 PG 결제**(14절): 결제 요청 `POST …/payments` · 승인 `return/success` · 금액 검증 · 실패 처리(`failed`·`unknown`) · 중복 결제 방지(멱등키·진행 중 1건) · 주문 취소 · 부분·전체 환불 · 웹훅 검증·중복 처리 · 결제–주문 일관성(아키텍처 4절 표) · 테스트만(`is_test`) · 카드번호 미저장 · 키는 환경 변수.

**9.1 고령자 모드**: 적은 추천(`cards` 최대 3, 메뉴 + 음식점 이름 — D28) · 한 번 눌러 담기(`POST /api/cart/quick`) · 주문 전 재확인(`Cart`: 음식·수량·총액 — D23) · 음성 안내·주문(18절) · 쉬운 취소(`cancel`) · 보호자에게 도움 요청(`POST /api/help-requests` [구현]) · 쉬운 상태 표현(`status_label`·`status_desc`·`timeline_step`) · 글자·버튼 크기·음성 속도(7절 [구현]) · 나머지는 화면.

**9.2 아동 모드**(11.3): 허용 음식만(`GET /api/child/menus`) · 주문 가능 시간·금액 제한(3.1) · 알레르기 차단 · 선택 결과 전달·승인 후 결제(`child/requests` → 13절) · 주소 변경 제한(9절 403) · 요청과 결제 구분(ChildRequest) · 미취학 항상 승인(`always_require_approval_locked`) · 외부 링크·광고 없음은 화면.

**9.3 보호자 화면**: 구성원 추가·삭제·유형(6절 [구현]) · 가족별 한도(13절) · 건강·선호 설정(16절) · 승인·거절(13절) · 주문 내역·지출(`GET /api/orders?for_user_id=`, `…/spending`) · 맞춤 화면 설정(7절 [구현]) · 개인정보 공유 설정(**CEO 결정 D27 로 제외**: 항목별 공유 끄기는 만들지 않는다. 연결 동의·해제·접근 기록은 6절·17절) · 메모리 확인·관리(16절).

**10.1~10.5 개인화**(16절·18절): 정보 구분 = `ProfileItem.kind` 15종 + 주문 내역 + `ui_settings` · 출처·시각·확인 상태 · 충돌·일시 선호(`superseded`, `recent_preference`) · 행동 반영(`recommendation_feedback`) · 추천 8단계·점수 기록(`recommendation_logs`) · 실제 정보와 추정치 구분(`Nutrition.confidence`) · 정보 없으면 안전하다고 하지 않음(`AllergyCheck`) · LLM 이 건강 정보를 임의 변경 못 함(확인 절차) · 음성: 한도 안내·승인 요청·검색·실제 주문 상태·정정·취소·확인 후 실행(18절 툴 표).

**11 개인정보**: 본인 공유 동의·연결 해제(6절 [구현]) · 주문 내역 공유 범위 설정(**D27 로 제외** — 완료 보고에 'CEO 결정으로 제외'로 적는다) · 건강 정보 접근 분리(`health_info` 별도 동의, 접근 기록의 `health` 분류) · 메모리 열람·수정·삭제(16절) · 결제 권한 해제(13절) · 삭제 요청(17절) · 권한 검증(`core/access` [구현]) · 가족 코드 대입 방지·로그인 시도 제한·세션 만료·로그아웃·안전한 해시(5절 [구현]) · 로그 노출 방지(`core/audit` [구현]) · 최소 수집(아동 프로필 칸) · 아동 보호자 동의(`child_guardian` 동의 기록 [구현]).

**12 통합 흐름과 예외**

| 예외 | 어디서 어떻게 |
|---|---|
| 음식점 주문 거절 | `reject` → `store_rejected` + 전액 환불 |
| 영업 종료 / 메뉴 품절 | 409 `restaurant_closed` / `sold_out` (장바구니 `checks`, 주문 재검사) |
| 결제 실패 | 결제 `failed`, 주문은 `awaiting_payment` 유지 후 `payment_failed` |
| 결제 한도 초과 | 409 `limit_*_exceeded` 또는 승인 요청(`over_limit`) |
| 보호자 승인 거절 / 유효기간 만료 | `approval_rejected` / `approval_expired` + 예약 해제 |
| 중복 주문 요청 | `Idempotency-Key`, `order_in_progress` |
| 배달 가능 지역 외 | 409 `out_of_service_area` |
| 주문 취소 / 환불 요청 | `cancel`: 접수 전 바로 취소·전액 환불, 접수 뒤 취소 요청 → 가게·운영자 승인, 조리 시작 뒤 가게·운영자만(D16) |
| 음식점 무응답 | 5분 안에 접수하지 않으면 자동 취소·환불(`merchant_no_response`, D22) |
| 네트워크 오류 | 멱등키로 같은 요청 다시 보내기, 폴링은 다음 주기에 이어 받음 |
| 음성 인식 오류 | 18절(인식 결과 되묻기, 두 번 실패하면 화면으로) |
| 음식점·배달 연결 오류 | `delivery_adapter_calls(ok=0)` + `admin.alert`, 주문은 `ready` 유지 |

---

## 21. 요구사항 번호 대응

**아동 UX T-1~T-17**(`docs/05_child_ux_requirements.md`): T-1·T-2 13·14절(보호자만) · T-3 `core/access`, 11.3(자기 것만) · T-4 `GET /api/child/menus` + `menu_not_allowed` · T-5 `preschool_approval_locked`, `auto_approve_within_limits` 기본 false · T-6 3.1 차단 코드 + 알레르기 · T-7 3.1 같은 트랜잭션(동시성 테스트는 payment-engineer) · T-8 13절 승인 오류 코드 · T-9 9절 403 · T-10 ChildRequest·6절(구성원 응답) · T-11~T-16 화면(값은 `monitoring_notice`, `is_test`, `message_key`) · T-17 사람 참여자가 있을 때만.

**개인정보 PR-01~37**(`docs/07_privacy_requirements.md`): PR-01 아동 프로필 칸·고지 문구 · PR-02 `is_test` · PR-03 광고 종류 없음 · PR-04 GPS 없음 · PR-10 동의 기록·`health_consent_required` · PR-11 `withdraw` · PR-12·PR-14 6절 [구현] · PR-13(항목별 공유 범위)은 **CEO 결정 D27 로 제외** · PR-15 아키텍처 7절 + 404 규칙 · PR-16 `child_cannot_change`, `child_guardian` 동의 · PR-20 16절 메모리 · PR-21 `export` · PR-22 `privacy/requests`(기한 설정값) · PR-23 `DELETE /api/me` · PR-24 `legal/documents` · PR-30 scrypt [구현] · PR-31 로그인 시도 제한 [구현] · PR-32 초대 번호 [구현] · PR-33 세션 [구현] · PR-34 로그 가리기 [구현] · PR-35 `access_log` 쓰기 [구현], 열람 17절 · PR-36 카드 칸 없음 [구현] · PR-37 서버가 결정.

**접근성**(`docs/05_accessibility_requirements.md`): 설정 필드 7절 [구현] · 도움 요청 8절 [구현] · A11 세션 만료 시각 `Me.session` · A16 `GET /api/cart` 확인 → `confirm: true`.

---

## 22. PRD 수용 기준의 "거부"와 응답 코드

`docs/01_product_requirements.md` 의 수용 기준에 나오는 "거부된다"·"이유 코드"가 어떤 응답인지 모았다. 테스트는 HTTP 상태와 `error.code` 를 같이 확인한다.

| FR | 상황 | 응답 |
|---|---|---|
| FR-002 | 필수 동의 없이 가입 | 400 `invalid_signup` (`fields.agree`) [구현] |
| FR-004·005 | 틀린 로그인 / 여러 번 실패 | 401 `login_failed` / 429 `rate_limited` [구현] |
| FR-006 | 만료·이미 쓴 초대 번호 / 연속 오입력 | 401 `invite_code_invalid` / 429 `rate_limited` [구현] |
| FR-009 | 아동 세션이 프로필·설정을 바꿈 | 403 `child_cannot_change` 또는 `forbidden_role` [구현] |
| FR-010 | 데모 스위치가 꺼졌는데 데모 로그인 | 404 `not_found` [구현] |
| FR-013 | 서비스 지역 밖 주소로 배달 주문 | 409 `out_of_service_area` |
| FR-015 | 아동·어르신 세션이 주소를 만들거나 바꿈 | 403 `forbidden_role` |
| FR-021 | candidate·contacted·onboarding 가게에 담기·주문 | 409 `restaurant_not_orderable` (`reason: "not_partner"`) |
| FR-022·066·068 | 영업 종료·임시 휴무 / 품절 / 판매 중지 | 409 `restaurant_closed` / `sold_out` / `menu_unavailable` |
| FR-028 | 최소 주문 금액 미달 | 409 `below_minimum` (`shortfall`) |
| FR-030 | 조건에 안 맞는 쿠폰 | 409 `coupon_not_applicable` |
| FR-033 | 주문 재검증(조건별) | 위 코드들 + `price_unknown` `option_invalid` `address_required` `allergy_blocked` `allergy_unknown` `health_blocked` `order_in_progress` + 한도 코드(3.1) |
| FR-039 | 어르신·아동 세션이 한도 설정을 바꿈 | 403 `forbidden_role` |
| FR-040~042 | 한도 초과(차단 설정) / 일시 중지 / 시간 밖 / 허용 범위 밖 | 409 `limit_per_order_exceeded` `limit_daily_exceeded` `limit_weekly_exceeded` `limit_monthly_exceeded` / `payment_paused` / `outside_allowed_hours` / `restaurant_not_allowed` `menu_not_allowed` |
| FR-043 | 승인 두 번·만료 뒤 승인·내용이 바뀐 승인 | 409 `approval_not_pending` / `approval_expired` / `approval_superseded` |
| FR-046 | 서명이 틀리거나 5분 지난 웹훅 | 401 |
| FR-048·072 | 허용되지 않은·순서를 건너뛴 상태 변경 | 409 `invalid_transition` [구현] |
| FR-052 | 조리 시작 뒤 주문한 쪽의 취소 | 409 `cannot_cancel`(접수 뒤~조리 전에는 거부가 아니라 취소 요청으로 접수 — D16 로 FR-052 의 "접수 뒤 거부"가 바뀜) |
| FR-060 | 끝나지 않은 주문·남의 주문에 리뷰 / 두 번째 리뷰 | 409 `order_not_completed` · 404 / 409 `review_exists` |
| FR-086 | 운영자가 아닌데 데모 초기화 | 403 `forbidden_role` |
| FR-099~101 | 아동: 허용 목록 밖 / 시간 밖 / 한도 초과 요청 | 409 `menu_not_allowed` / `outside_allowed_hours` / `limit_*_exceeded` (+ 아동용 `message_key`) |
| FR-100 | 아동 세션이 승인·결제·한도 변경 | 403 `forbidden_role` |
| FR-115 | (D27 로 제외) 공유 범위 변경 | 해당 API 없음(404) |
| FR-123 | LLM 이 건강·알레르기 항목을 직접 확정·삭제 | 403 `confirmation_required`(항목은 `pending_confirmation` 으로 남는다) |
| FR-124 | 본인이 아닌데 메모리 열람 | 404(다른 가족) / 403 `link_not_active` |
| FR-137 | 동의 전 음성 요청 | 웹소켓 `error` 메시지 `consent_required`, `GET /api/voice/config` 의 `needs_consent: true` |
| FR-139 | 철회한 정보 조회 | 403 `consent_withdrawn` |
| FR-151 | 광고성 알림 보내기 | 종류 자체가 없다(`events.emit` 에 marketing 종류를 넣으면 거부 — 구현 때 단위 테스트) |
| FR-050·069 | 상태 반영 10초 안 | 1.7 — 폴링 3초(5초 이하), 이벤트는 상태 변경과 같은 트랜잭션에서 쌓임 [구현] |

PRD 와 다른 점(변경 요청 대신 여기 적는다 — Manager 가 정한 결정이 PRD 보다 뒤에 나왔다): FR-021 의 "candidate 공개는 기본 꺼짐" → D26 으로 기본 켜짐 / FR-052 "접수 뒤 거부" → D16 으로 취소 요청 / FR-115 → D27 로 제외.

---

## 23. 열려 있는 결정

정해진 것: 취소 범위(D16), 한도 초과 기본값(D17), 유효 시간·주 시작(D18), 세션 길이(D19), 일반 사용자 결제(D21), 무접수 자동 취소(D22), 어르신·아이 장바구니 화면 없음(D23), 서비스 지역(D24), candidate 공개(D26), 공유 범위 설정 없음(D27), 화면 역할 분리(D28).

아직 열려 있는 것(API 모양에 영향)

1. 한도를 한 번도 정하지 않은 어르신의 기본 동작(한도 없음으로 볼지, 주문 전 설정을 요구할지) — payment-engineer.
2. 알레르기 정보가 없는 메뉴를 일반 사용자가 확인 후 주문할 수 있게 할지(`acknowledge_unknown_allergy`) — safety-checker.
3. 초등 저학년 "조건 안 자동 승인"을 공개 서비스에서 열지 — CEO.
4. 음성: 아동 모드 지원 여부, 확인 질문 문장을 서버가 만들지 — voice-lead.
5. 결제 완료 주소를 로그인 없이 승인까지 진행하는 것 — privacy-security-engineer.
6. 음식점이 보는 고객 표시(`customer_label`)에 무엇을 담을지 — merchant-system-engineer, privacy-security-engineer.
7. 취소 요청에 음식점이 답하지 않을 때(자동 승인? 운영자에게 넘김?)의 시간과 동작 — product-planner. 지금: 답이 없으면 그대로 진행되고 운영자 화면에 보인다.
8. 어르신이 스스로 가입한 계정을 나중에 보호자와 연결하는 방법, 공동 보호자 — product-planner(스키마는 가능, API 없음).
9. 운영자 데모 계정(`BM_DEMO_ADMIN`)을 공개 배포에서 켤지와 그 권한 범위 — CEO(FR-010 은 여섯 유형 모두 데모를 요구하지만, 켜면 누구나 운영자 화면에 들어온다).
10. 아동 프로필의 보호자 동의 확인 방법(시행령 제17조의2) — 법률 검토. 베타는 체크 표시만 기록(합성 데이터 전제).
