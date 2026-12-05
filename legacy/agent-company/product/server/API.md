# 밥마중 프로토타입 API (v5-proto-1)

- 기본 주소: 서버와 같은 출처(`http://127.0.0.1:8765`). 요청·응답은 JSON(UTF-8). 시각은 모두 밀리초(앱 `Date.now()`와 같음).
- 인증: 로그인 응답의 `token`을 `Authorization: Bearer <token>` 헤더로 보낸다. 보호자 세션 30일, 어르신 세션은 만료 없음(로그인 유지).
- 오류 형식: `{"error": {"code": "...", "message": "쉬운 말 안내", "errors": {...}(입력 오류일 때)}}`
- 주문 상태는 저장하지 않고 `createdAt`과 지금 시각으로 계산한다: 0초 접수(received) → 10초 조리중(cooking) → 20초 배달중(delivering) → 30초 도착(arrived). 취소는 접수 단계의 최근 주문만.
- 연습용: 실제 결제·주문·배달앱 호출 없음.

## 목록 (엔드포인트 23개 — 아래 표의 묶은 줄 포함)
| 방식 | 경로 | 누가 | 하는 일 |
|---|---|---|---|
| GET | `/api/health` | 누구나 | 서버 모드 확인 |
| POST | `/api/auth/signup` | 누구나 | 보호자 가입(+선택: 부모님 등록) |
| POST | `/api/auth/login` | 누구나 | 보호자 로그인 |
| POST | `/api/auth/parent-login` | 누구나 | 어르신 가족 코드 로그인 |
| POST | `/api/auth/logout` | 로그인 | 이 세션 끝내기 |
| GET | `/api/me` | 로그인 | 내 역할·가족 |
| POST | `/api/family` | 보호자 | 부모님 등록, 6자리 가족 코드 발급 |
| GET | `/api/family` | 로그인 | 가족 정보 |
| GET | `/api/settings` | 로그인 | 보호자 설정 읽기 |
| PUT | `/api/settings` | 보호자 | 보호자 설정 저장 |
| GET | `/api/menus` | 누구나 | 메뉴(`data/menus.json`) |
| GET | `/api/nutrition` | 누구나 | 영양 수치·출처(`data/nutrition.json`) |
| GET | `/api/health-rules` | 누구나 | 건강 조건(`data/health_rules.json`) |
| GET | `/api/platforms` | 누구나 | 모의 배달앱 3개(`data/platforms.json`) |
| GET | `/api/platforms/{id}/menus` | 누구나 | 그 배달앱의 원래 응답 + 공통 형식 변환 결과 |
| GET | `/api/recommendations` | 로그인 | 추천 3개·다른 메뉴 6개·B안 후보·건강 안내 |
| POST | `/api/orders` | 로그인 | 주문 생성(어르신 → parent, 보호자 → guardian) |
| GET | `/api/orders`, `/api/orders/latest`, `/api/orders/{id}` | 로그인 | 주문 내역(최신이 앞)·최근 주문·한 건 |
| POST | `/api/orders/{id}/cancel`, `/api/orders/{id}/ack` | 로그인 | 취소(접수 단계만)·도착 확인 |
| GET | `/api/notifications` | 보호자 | 알림함(최신이 앞) |

## 예

### GET /api/health
```json
{"ok": true, "service": "bapmajung", "mode": "server", "version": "v5-proto-1", "now": 1762394400000, "statusTimesSec": [0, 10, 20, 30]}
```

### POST /api/auth/signup
요청 `{"name": "박보호", "id": "park77", "password": "pw1234", "parentName": "아버지"}` (`parentName`은 선택)
→ 201 `{"token": "…", "role": "guardian", "guardian": {"id": "park77", "name": "박보호"}, "family": {"familyCode": "583201", "parentName": "아버지"}}`
입력 오류 → 400 `{"error": {"code": "invalid", "message": "입력을 확인해 주세요", "errors": {"id": "이미 있는 아이디예요. 다른 아이디를 넣어 주세요"}}}`

### POST /api/auth/login
요청 `{"id": "demo", "password": "demo1234"}` → 200 `{"token": "…", "role": "guardian", "guardian": {"id": "demo", "name": "이정민"}, "family": {"familyCode": "246810", "parentName": "어머니"}}`
틀림 → 401 `{"error": {"code": "mismatch", "message": "아이디나 비밀번호가 맞지 않아요. 다시 확인해 주세요"}}`

### POST /api/auth/parent-login
요청 `{"familyCode": "246810"}` → 200 `{"token": "…", "role": "parent", "family": {"familyCode": "246810", "parentName": "어머니"}, "keepLoggedIn": true}`
6자리 아님 → 400 `short`, 없는 코드 → 401 `mismatch`("번호가 맞지 않아요. 자녀분께 번호를 다시 물어봐 주세요")

### POST /api/family (보호자)
요청 `{"parentName": "아버지"}` → 201 `{"family": {"familyCode": "583201", "parentName": "아버지"}}` · 이미 있으면 409 `family_exists`

### PUT /api/settings (보호자)
요청
```json
{"parentName": "어머니", "guardianTitle": "따님", "address": "대전시 연습구 행복로 12", "payment": "가상 카드 A",
 "preferredCategories": ["생선"], "allergies": ["새우"], "requiredTags": ["저염"], "preferredTags": ["부드러운음식"],
 "healthConditions": ["hypertension"], "platform": "pb"}
```
→ 200 `{"settings": {…위 값 + "familyCode": "246810", "updatedAt": 1762394400000}, "ignoredHealthConditions": []}`
(앱 `saveSettings`와 같은 정리: 모르는 건강 조건 id는 빼고 `ignoredHealthConditions`에 알려 줌, 호칭 기본 "자녀분")
주소 없음·결제 표시값이 "가상 카드 A|B"가 아님·모르는 배달앱 → 400 `invalid`

### GET /api/recommendations
→ 200
```json
{"now": 1762394400000, "hasSettings": true,
 "cards": [{"id": "m06", "name": "가자미조림 정식", "category": "생선", "price": 9800, "nutritionTags": ["저염","부드러운음식","고단백"], "allergens": [], "available": true, "description": "…"}],
 "more": [], "candidates": [], "healthNote": "싱겁게 드시도록 골랐어요", "healthDisclaimer": "의사·영양사 상담을 대신하지 않아요"}
```
규칙은 앱 `mock_api.js`의 `recommend`·`moreMenus`·`candidateList`·`healthNoteText`와 같다(필터는 완화하지 않음).

### POST /api/orders
요청 `{"menuId": "m06"}` (선택 `"orderedBy"` — 보내면 로그인 역할과 같아야 함) → 201
```json
{"order": {"id": "o1762394400000", "menuId": "m06", "menuName": "가자미조림 정식", "category": "생선", "price": 9800,
  "address": "대전시 한빛구 행복로 12", "payment": "가상 카드 A", "orderedBy": "parent", "platform": "pb",
  "platformOrderId": "762394400", "createdAt": 1762394400000, "cancelled": false, "cancelledAt": null, "acknowledgedAt": null,
  "familyCode": "246810", "status": "received", "statusLabel": "접수", "statusDesc": "가게에서 주문을 받았어요",
  "platformStatus": "received", "canCancel": true}}
```
409: `menu_not_allowed`(알레르기·필수 태그·건강 기준에 안 맞음), `guardian_blocked`(음식이 오는 중 — 앱 `canGuardianOrder`), `order_in_progress`(어르신 주문이 진행 중), `no_settings`. 404 `no_menu`. 502 `platform_rejected`(판매하지 않는 메뉴 등, 어댑터가 거절).
`platformOrderId` 형식: 가 `PA-<ms>`, 나 `<ms % 10^9>`, 다 `nc_<ms 36진수>` (앱 어댑터와 같음).

### POST /api/orders/{id}/cancel
→ 200 `{"order": {…, "cancelled": true, "status": "cancelled"}}` · 접수 단계가 아니거나 최근 주문이 아니면 409 `cannot_cancel`

### GET /api/notifications (보호자)
→ 200 `{"now": …, "notifications": [{"orderId": "o…", "status": "cooking", "at": 1762394410000, "text": "가자미조림 정식을 만들고 있어요"}, {"orderId": "o…", "status": "received", "at": 1762394400000, "text": "어머님이 가자미조림 정식을 주문하셨어요"}]}`
(앱 `noticeList`와 같은 문구, 주문 기록과 단계 시각으로 계산)

### GET /api/platforms/pc/menus
→ 200 `{"platform": "pc", "raw": [{"sku": "sku-soup-perilla", "label": {"ko": "들깨미역국 정식"}, "price": {"value": 8500, "currency": "KRW"}}, …], "menus": [{"menuId": "m01", "name": "들깨미역국 정식", "price": 8500}, …]}`

## 테이블 (schema.sql, 6개)
`guardians`(보호자, salt+해시) · `families`(가족 코드) · `settings`(보호자 설정) · `sessions`(토큰 해시) · `orders`(모의 주문) · `platform_calls`(모의 배달앱 원래 응답 기록)
