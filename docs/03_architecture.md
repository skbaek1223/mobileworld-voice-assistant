# 03. 밥마중 플랫폼(v6) 아키텍처

- 작업: T016 (Phase 3 기반) · 담당: backend-engineer · 작성일: 2026-12-04
- 같이 볼 문서: API 계약 `docs/03_api_contract.md`(화면·도메인 담당은 이것만 보면 된다), 스키마 `backend/app/db/schema.sql`, 실행법 `backend/README.md`
- 표기: **[구현]** = 이번 작업에서 코드와 테스트까지 있는 것. **[계약]** = 스키마와 API 계약만 있고 코드는 담당자가 만들 것. 구현하지 않은 API 는 404 다(가짜 응답 없음).
- 근거 결정: D02(스택), D05(폴링), D06(배포), D09(화면 설정), D10(음성 모델), D11(서버가 결정·워커 1개), D12(토스 테스트 키), D13(한도·승인·결제 소유),
  D16(취소 규칙), D17·D18(한도 기본값·유효 시간), D19(세션 길이), D21(일반 사용자 결제), D22(무접수 자동 취소), D23(어르신·아이 장바구니 화면 없음), D24(서비스 지역 = 허용 행정동),
  **CEO 결정** D26(candidate 공개), D27(공유 범위 설정 없음), D28(탐색은 보호자·일반 화면에서만).

## 1. 한눈에 보기

```mermaid
flowchart LR
  subgraph 브라우저["브라우저 (빌드 없는 HTML/CSS/JS, PWA)"]
    A["/ 역할 선택·로그인"]; B["/app/ 일반"]; C["/senior/ 어르신"]; D["/child/ 아이"]
    E["/guardian/ 보호자"]; F["/merchant/ 음식점"]; G["/admin/ 운영자"]
  end
  subgraph 서버["FastAPI 앱 1개 · uvicorn 워커 1개"]
    M["main.py<br/>라우터 자동 등록 · CSRF(Origin) · 오류 모양"]
    R["routers/&lt;도메인&gt;.py<br/>HTTP: 입력 검사 · 역할 검사"]
    S["services/&lt;도메인&gt;.py<br/>업무 처리 · 트랜잭션"]
    DM["domain/<br/>순수 규칙: 옛 rules.py · 주문 상태 기계 · 금액 · 알레르기 판정"]
    CO["core/<br/>config · db · security · deps · access · events · audit · ratelimit · idempotency · jobs"]
    V["voice/ (음성팀)<br/>/ws/voice → 서비스 함수 직접 호출"]
    J["jobs 스레드 1개<br/>만료 정리 · 결제 확정 · 데모 자동 진행"]
  end
  DB[("SQLite (WAL)<br/>쓰기 = BEGIN IMMEDIATE")]
  PG["PaymentProvider<br/>mock(기본) / toss_test"]
  DL["테스트 배달 어댑터"]
  LLM["외부 LLM·STT·TTS<br/>(모델 이름은 환경 변수)"]
  브라우저 -- "/api/* JSON + HttpOnly 쿠키<br/>GET /api/events 폴링(3초)" --> M --> R --> S
  브라우저 -- "WebSocket /ws/voice (쿠키로 인증)" --> V --> S
  S --> DM; S --> CO --> DB; J --> S
  S -. "트랜잭션 밖에서 호출" .-> PG
  S -.-> DL
  V -.-> LLM
  M -- "정적 파일 web/" --> 브라우저
```

핵심 원칙
1. **결정은 서버가 한다.** 권한·결제 한도·알레르기 판정·금액·주문 상태 변경은 `services/`·`domain/` 에만 있다. 화면과 LLM 은 요청만 한다(헌장 5절, PR-37).
2. **규칙은 한 벌.** v5 는 같은 규칙이 3벌(mock_api.js·rules.py·음성 logic.py)이었다. v6 는 화면도 음성도 같은 서비스 함수를 탄다.
3. **쓰기는 한 프로세스에서, 한 줄로.** 워커 1개 + WAL + `busy_timeout` 5초 + 쓰기 트랜잭션 `BEGIN IMMEDIATE`(`core/db.tx`). "읽고 → 판단하고 → 쓰는" 일(한도 검사·상태 변경)이 서로 끼어들지 못한다. 20개 스레드 동시 실행 테스트로 확인했다(`tests/api/test_infra.py`).
4. **상태는 저장한다.** 주문 상태는 `orders.status` 에 있고 바꾼 기록이 `order_status_history` 에 남는다. 시간이 지났다고 저절로 넘어가지 않는다(예외: demo 음식점의 "데모 자동 진행" 스위치, 기록에 `demo_auto` 로 남고 화면에 표시).
5. **테스트 모드만.** 실결제·실배달 경로가 코드에 없다. `orders.is_test`·`payments.is_test` 는 1 만 들어간다(스키마 CHECK). `live_` 키가 환경 변수에 있으면 서버가 뜨지 않는다.
6. **모르는 것은 모른다고.** 값이 없으면 NULL 이고, 알레르기 판정 결과에 "안전"은 없다(`blocked` / `unknown` / `not_listed`).

## 2. 모듈과 소유자

여럿이 동시에 일해도 같은 파일을 고치지 않게 나눴다. **굵은 글씨 = 그 사람만 고친다.**

| 위치 | 내용 | 소유 | 상태 |
|---|---|---|---|
| **`backend/app/main.py`** | 앱 만들기, 라우터 자동 등록, CSRF·보안 헤더, 정적 서빙, 없는 API 404/405 | backend-engineer | [구현] |
| **`backend/app/core/`** | `config`(환경 변수) `runtime_settings`(운영 설정) `db`(연결·tx·마이그레이션) `clock`(시계) `security`(scrypt·토큰·초대 번호) `deps`(Actor·역할 검사) `access`(가족 접근 권한) `events` `audit`(감사·접근·오류 기록, 로그 가리기) `ratelimit` `idempotency` `jobs`(주기 작업) `errors` `contracts`(도메인 접점 자료형) | backend-engineer | [구현] |
| **`backend/app/db/schema.sql`** | 전 도메인 기반 스키마(표 56개) | backend-engineer | [구현] |
| `backend/app/db/migrations/NNN_<도메인>_*.sql` | 도메인별 스키마 추가(번호 대역은 5절) | 각 도메인 담당 | 실행기 [구현] |
| `backend/app/domain/` | DB·HTTP 없는 순수 규칙: `rules`(v5 rules.py 그대로), `order_state`, `money`, `safety` | backend-engineer (도메인 담당이 자기 파일을 더할 수 있음) | [구현] |
| `backend/app/routers/system.py` `auth.py` `family.py` `ui_settings.py` `events.py` | 상태 확인, 인증, 가족·초대 번호, 화면 설정, 이벤트·알림·도움 요청 | backend-engineer | [구현] |
| `backend/app/services/auth.py` `family.py` `ui_settings.py` `order_status.py` | 위 라우터의 처리 + **주문 상태 바꾸기 함수** | backend-engineer | [구현] |
| `routers/`·`services/` 의 `addresses` `catalog` `cart` `orders` `inquiries` `admin` | 주소, 음식점·메뉴 조회, 장바구니, 주문, 문의, 운영자 | backend-engineer | [계약] 다음 작업 |
| `routers/`·`services/` 의 `merchant` | 입점 신청, 가게·메뉴·영업시간, 주문 접수, 정산 | merchant-system-engineer | [계약] |
| `routers/`·`services/` 의 `limits` `approvals` `payments` + `app/payments/`(PG 구현) | 한도 설정·검사·예약, 보호자 승인, 결제·환불·웹훅(D13) | payment-engineer | [계약] |
| `routers/`·`services/` 의 `delivery` | 테스트 배달 어댑터, 배달 상태 | delivery-integration-engineer | [계약] |
| `routers/`·`services/` 의 `recommendations` `profile` `memory` | 추천 8단계, 개인화 항목, 대화 메모리 | personalization-engineer, memory-curator | [계약] |
| `routers/`·`services/` 의 `privacy` | 동의, 접근 기록 열람, 내보내기, 삭제 요청 | privacy-security-engineer | [계약] |
| `backend/app/voice/` | `/ws/voice`, 음성 어댑터(서비스 함수 호출) | voice-lead, speech-engineer | [계약] |
| `backend/app/seed.py`, `scripts/import_legacy.py` | 기준·데모 데이터, 옛 자료 가져오기 | backend-engineer | [구현] |
| `web/` (`shared/` 는 designer) | 화면 | frontend-engineer, designer | — |
| **`tests/api/conftest.py`** | 임시 DB 앱, 가짜 시계, 역할별 로그인 도우미, 데이터 공장 | backend-engineer | [구현] |
| `tests/api/test_<도메인>.py` | 도메인 테스트 | 각 담당과 qa-tester | 기반 128개(127 통과 · 1 건너뜀) [구현] |

라우터 자동 등록: `main.py` 가 `app/routers/` 의 모듈을 이름 순서로 import 해 `router` 를 등록한다. 새 도메인은 **파일 하나를 더하면** 붙는다.
개발·테스트에서는 한 모듈이 깨져도 나머지는 뜨고(여럿이 같은 폴더에서 일하므로) 깨진 이름이 `/api/meta` 의 `routers_failed` 에 보인다. 운영(`BM_ENV=prod`)에서는 깨진 모듈이 있으면 서버가 뜨지 않는다.

## 3. 데이터 모델

```mermaid
erDiagram
  users ||--o{ sessions : "로그인"
  users ||--o| ui_settings : "화면 설정"
  users ||--o{ addresses : "받는 주소"
  users ||--o{ profile_items : "개인화 항목"
  users ||--o{ consents : "동의"
  families ||--|{ family_members : "구성원"
  users ||--o{ family_members : ""
  family_members ||--o{ invites : "초대 번호"
  users ||--o| spending_limits : "한도(구성원별)"
  restaurants ||--o{ menus : ""
  restaurants ||--o{ restaurant_hours : ""
  restaurants ||--o{ restaurant_staff : "음식점 계정"
  menus ||--o{ menu_option_groups : ""
  menu_option_groups ||--|{ menu_options : ""
  menus ||--o| menu_nutrition : "영양(추정치 표시)"
  users ||--o{ carts : ""
  carts ||--o{ cart_items : ""
  users ||--o{ orders : "먹을 사람"
  restaurants ||--o{ orders : ""
  orders ||--|{ order_items : ""
  orders ||--|{ order_status_history : "상태 변경 기록"
  orders ||--o| limit_reservations : "한도 예약"
  orders ||--o{ approval_requests : "보호자 승인"
  orders ||--o{ payments : "결제 시도"
  payments ||--o{ refunds : ""
  orders ||--o| deliveries : ""
  orders ||--o| reviews : ""
  users ||--o{ events : "받는 이벤트·알림"
  users ||--o{ access_log : "내 정보를 누가 봤나"
```

묶음별 표(전체 56개, 칸 설명은 `schema.sql` 주석)

| 묶음 | 표 |
|---|---|
| 계정·세션 | `users` `sessions` `auth_attempts` |
| 가족 | `families` `family_members` `invites` `ui_settings` `help_requests` |
| 주소 | `service_areas` `addresses` |
| 음식점·메뉴 | `restaurants` `restaurant_staff` `restaurant_hours` `menu_categories` `menus` `menu_option_groups` `menu_options` `menu_nutrition` `health_conditions` `merchant_applications` |
| 탐색 부가 | `favorites` `reviews` `inquiries` `inquiry_messages` |
| 장바구니·쿠폰 | `carts` `cart_items` `coupons` `user_coupons` |
| 주문 | `orders` `order_items` `order_status_history` `order_failures` |
| 한도·승인·결제 | `spending_limits` `limit_allowed_restaurants` `limit_allowed_menus` `limit_reservations` `approval_requests` `payments` `refunds` `payment_webhook_events` `api_idempotency` `stored_method_consents` |
| 배달 | `deliveries` `delivery_adapter_calls` |
| 개인화 | `profile_items` `profile_item_history` `action_confirmations` `recommendation_logs` `recommendation_feedback` |
| 개인정보·운영 | `consents` `access_log` `privacy_requests` `audit_log` `error_log` `app_settings` |
| 이벤트 | `events` |

설계에서 정한 것
- **사용자 유형 6개**는 `users.role` 하나다(general, senior, child, guardian, merchant, admin). 아동은 `child_age_band`(preschool / lower_elementary)가 꼭 있다.
- **보호자 1명 : 구성원 N명.** v5 의 `families.guardian_id UNIQUE`(1:1)를 `families`(보호자당 1개) + `family_members`(N명)로 바꿨다. 보호자가 만든 구성원 계정은 `users.managed=1`(비밀번호 없음)이고 초대 번호로 기기를 연결한다.
- **시각**은 UTC 글자 `YYYY-MM-DDTHH:MM:SS.mmmZ`. 한도 기간·영업시간은 한국 시간으로 계산한다. 모든 코드는 `core/clock` 에서 시각을 얻는다(테스트가 시간을 움직인다).
- **id**: 주문·결제·환불·승인은 추측할 수 없는 공개 id(`ord_…` `pay_…` `rfd_…` `apr_…`)를 API 에 쓴다. 나머지는 정수 id + 권한 검사.
- **음식점 상태** `candidate / contacted / onboarding / partner / demo`. 주문 가능 = (partner 또는 demo) + `admin_approved=1` + 영업 중 + `open_state='auto'`. 조사한 실제 음식점(`data/anam_restaurant_candidates.csv` 29곳·메뉴 429개)은 전부 candidate 로 들어가고 가져오기 파일로는 partner·demo 를 만들 수 없다. candidate 는 공개 화면에 "입점 준비 중"으로 보이고(D26, 운영 설정 `candidate_public`) 메뉴마다 조사 출처·확인 날짜가 붙는다. 주문은 서버가 거부한다.
- **서비스 지역** = 허용 행정동 목록(`service_areas`, 기본 성북구 안암동·종암동, 동대문구 제기동 — D24). 주소는 "구·동 고르기 + 상세 주소"이고 좌표 계산은 하지 않는다. 목록 밖이면 "서비스 준비 지역".
- **가족 안의 열람**: 연결이 active 면 보호자가 구성원의 주문 내역을 본다. 항목별로 끄는 공유 범위 표는 없다(D27). 본인 동의(`consents.family_link`)·연결 해제·접근 기록은 있다.
- **운영 설정**(`app_settings` + `core/runtime_settings`): 5분·15분 같은 결정값을 코드에 박지 않고 기본값 + 운영자 변경으로 둔다.
- **메뉴 알레르기**: `allergen_status='unknown'`(정보 없음, `allergens_json` NULL)과 `'declared'`(가게가 알린 목록, 빈 목록 포함)를 구분한다. v5 는 둘을 구분하지 않고 통과시켰다(분석 7.4).
- **개인화 항목**(`profile_items`)마다 출처(`source`)·만든 시각·고친 시각·확인 상태(`confirm_status`)가 있다. 건강·알레르기 항목이 LLM 추정만으로 `confirmed` 가 되는 것은 스키마가 막는다.
- **카드 정보 칸은 없다.** 결제수단은 `mock_pm_ok` 같은 테스트 토큰뿐이다.

## 4. 주문 상태 기계

상태 이름은 결제 설계안(`docs/04_payment_design.md` 7-2)과 한 벌이다. 표는 `backend/app/domain/order_state.py`, 바꾸는 함수는 `backend/app/services/order_status.py::transition` **하나뿐**이다.

```mermaid
stateDiagram-v2
  [*] --> awaiting_approval: 승인 필요(아동·기준 금액 이상·한도 초과 승인 요청·보호자 결제 요청)
  [*] --> awaiting_payment: 승인 불필요
  awaiting_approval --> awaiting_payment: 보호자 승인
  awaiting_approval --> approval_rejected: 보호자 거절
  awaiting_approval --> approval_expired: 유효기간 지남(정리 작업)
  awaiting_payment --> paid: 결제 확정(테스트 결제)
  awaiting_payment --> payment_failed: 결제 실패·대기 시간 지남
  awaiting_payment --> awaiting_approval: 주문 내용이 바뀌어 다시 승인
  paid --> accepted: 음식점 접수(예상 조리 시간)
  paid --> store_rejected: 음식점 거절 → 전액 환불
  accepted --> cooking: 음식점
  cooking --> ready: 조리 완료
  ready --> delivering: 테스트 배달 어댑터·가게 직접 배달
  ready --> picked_up: 포장 전달(포장 주문)
  delivering --> delivered: 도착
  awaiting_approval --> canceled: 본인·보호자 취소
  awaiting_payment --> canceled: 본인·보호자 취소
  paid --> canceled: 접수 전 취소 · 5분 무접수 자동 취소 → 전액 환불
  accepted --> canceled: 취소 요청 승인 또는 음식점·운영자 → 환불
  cooking --> canceled: 음식점·운영자만
  delivered --> [*]
  picked_up --> [*]
```

| 지금 → 다음 | 누가 바꿀 수 있나(`actor_type`) | 메모 |
|---|---|---|
| awaiting_approval → awaiting_payment / approval_rejected | guardian, payment | 승인 API(payment-engineer)가 부른다 |
| awaiting_approval → approval_expired | system, payment | 정리 작업 |
| awaiting_approval·awaiting_payment → canceled | customer, guardian, admin, system | 결제 전 취소: PG 호출 없음, 예약 released |
| awaiting_payment → paid / payment_failed | payment (실패는 system 도) | 결제 확정과 **같은 트랜잭션**에서 예약 captured |
| awaiting_payment → awaiting_approval | payment | 금액·메뉴가 바뀌면 재승인(원문 8.2) |
| paid → accepted / store_rejected | merchant, admin (접수는 demo_auto 도) | 가게에는 paid 부터 보인다 |
| paid → canceled | customer, guardian, admin, system | **접수 전까지만** 주문한 쪽이 바로 취소(전액 환불). system = 음식점이 5분(`merchant_accept_timeout_min`) 안에 접수하지 않음(D22) |
| accepted → cooking → ready | merchant, demo_auto, admin | |
| accepted → canceled | merchant, admin | 접수 뒤에는 주문한 쪽이 **취소 요청**(`orders.cancel_request_status='pending'`)을 보내고 음식점·운영자가 승인하면 이 이동이 일어난다(D16) |
| ready → delivering → delivered | delivery_adapter, merchant, demo_auto, admin | 배달 주문만 |
| ready → picked_up | merchant, demo_auto, admin | 포장 주문만 |
| cooking·ready → canceled | merchant, admin (ready 는 system 도) | 조리 시작 뒤에는 음식점·운영자만 취소(D16) |
| delivering → canceled | admin, system | 배달 사고 처리 |

취소·환불 규칙(D16 — 값은 운영 설정. 환불 정책 문서는 법률 검토가 필요한 초안으로 따로 만든다)
- 주문한 쪽이 누르는 "취소"는 상태에 따라 셋 중 하나다(`order_state.cancel_mode`): 접수 전 = 바로 취소 / 접수 뒤(`accepted`) = 취소 요청 / 조리 시작 뒤 = 앱에서는 불가.
- 결제 전 취소: 돈이 움직이지 않았다. 진행 중 결제 `canceled`, 한도 예약 `released`.
- 결제 후 취소·거절(`paid` 이상 → `canceled`/`store_rejected`): `transition` 이 `orders.refund_pending=1` 로 표시한다. 부른 쪽이 커밋한 뒤 `payments.request_full_refund` 를 부르고, 환불이 끝나면 결제 `refunded` + 예약 `refunded_amount=amount` + `refund_pending=0`. 환불이 실패하면 `refund_pending` 이 남아 운영자 화면에 보이고, 사용자에게 "환불 완료"라고 하지 않는다.
- 부분 환불(일부 메뉴 품절 등): 주문 상태는 그대로, 결제 `partial_refunded`.
- "확인했어요"(도착 확인)는 상태가 아니라 `orders.acknowledged_at` 시각이다.
- 한도·규칙으로 막힌 주문은 **주문 줄을 만들지 않는다**(결제 설계안의 `blocked`). API 는 409 로 답하고 `order_failures` 에 남긴다.

주문–결제–한도 예약이 항상 지켜야 하는 조합(결제 설계안 7-2 를 v6 상태 이름으로)

| 주문 상태 | 결제 | 한도 예약 |
|---|---|---|
| awaiting_approval | 없음 | held |
| awaiting_payment | 없음 / pending / confirming / unknown (+ 지난 시도의 failed·expired·canceled) | held |
| paid · accepted · cooking · ready · delivering · delivered · picked_up | paid / partial_refunded, `payment.amount = order.total_amount` | captured |
| approval_rejected · approval_expired · payment_failed · canceled(결제 전) | 없음 / failed / expired / canceled | released |
| canceled(결제 후) · store_rejected | refunded (끝나기 전에는 paid/partial_refunded + `refund_pending=1`) | captured, `refunded_amount = amount` |

예외: `orders.legacy_ref` 가 있는 줄은 v5 에서 가져온 옛 기록이다(결제가 없던 시절). 일관성 점검에서 뺀다.

주문 만들기 순서(한도 예약 → 승인 → 결제 → 확정/해제. 함수 모양은 API 계약 3절, `core/contracts.py`)
```
POST /api/orders (Idempotency-Key)
  ┌ 트랜잭션(BEGIN IMMEDIATE) ───────────────────────────────────────────────
  │ 멱등키 확인 → 장바구니 다시 검사(영업·품절·옵션·지역·최소 금액·알레르기) → 금액 계산(domain.money)
  │ orders·order_items 넣기 → limits.check_and_reserve(conn, draft)   ← payment-engineer. 막히면 LimitBlocked → 전부 취소
  │ 승인이 필요하면 status=awaiting_approval + approvals.create_for_order(...)  아니면 awaiting_payment
  │ order_status.record_created(...) (기록 첫 줄 + 이벤트) → 장바구니 비우기 → 멱등 응답 저장
  └ 커밋 ───────────────────────────────────────────────────────────────────
  payments.after_order_created(order_id)   ← 트랜잭션 밖(PG 호출). 무인 결제면 여기서 paid 까지
```

## 5. 마이그레이션

- 서버가 뜰 때 `core/db.migrate` 가 ① `schema.sql`(이름 `000_base`) ② `db/migrations/NNN_*.sql` 을 **이름 순서로, 아직 안 한 것만** 적용하고 `schema_migrations` 에 적는다.
- 파일 하나 = 트랜잭션 하나. 중간에 실패하면 그 파일은 통째로 취소되고 서버가 뜨지 않는다. 나중에 낀 작은 번호도 적용된다(이름으로 관리).
- 이미 적용한 파일을 고치면 경고가 나온다 → 개발 DB 는 지우고 다시 만들고, 운영 DB 는 새 번호를 더한다.
- 번호 대역(T033 에서 실제에 맞춤, 자세한 표는 `backend/README.md`): 010·020·090 backend-engineer(카탈로그·주문·운영자) / 030 merchant / 040 payment / 050 delivery / 060 personalization·memory / 070 privacy / 080 voice / 900–999 devops·qa. 각 대역은 10개(예: 040–049).
- **기존 데이터 보존**: 옮길 실제 사용자 데이터는 없다(분석 5.2 — DB 파일 없음, 배포 서버 `family.json` 은 비어 있음). 그래도 길은 만들어 두었다: `scripts/import_legacy.py` 가 (가) 시드 자료, (나) v5 SQLite, (다) 음성 서버 `family.json` 을 가져오고 두 번 돌려도 결과가 같다(테스트용 가짜 DB 로 검증). 가족 번호·세션·결제 표시값은 옮기지 않는다(이유는 스크립트 머리말). `legacy/` 와 실행 중인 8443 서버는 건드리지 않는다.
- PostgreSQL 로 옮겨야 할 때를 대비해 SQL 은 표준에 가깝게 쓰고 DB 접근은 `core/db` 로 모았다(전환 조건은 `docs/research/deployment_options.md` 4절).

## 6. 인증과 세션

| 항목 | v5 | v6 [구현] |
|---|---|---|
| 비밀번호 | PBKDF2 12만 회, 최소 4자 | **scrypt**(N=2^15, r=8, p=1, salt 16바이트, 표준 라이브러리), 최소 8자. 옛 PBKDF2 해시는 검증만 하고 로그인에 성공하면 scrypt 로 바꾼다 |
| 세션 | Bearer 토큰(브라우저 저장소) | 무작위 토큰을 **HttpOnly · SameSite=Lax 쿠키**(`bm_sid`)로. DB 에는 SHA-256 만. HTTPS 뒤에서는 Secure(`BM_COOKIE_SECURE=1`) |
| 만료 | 보호자 30일, 어르신 무기한 | D19: 어르신·아이 기기 **30일**(쓸 때마다 다시 30일, 계속 써도 365일 뒤에는 번호를 다시 받음) / 보호자·일반 **14일** / 음식점·운영자 **12시간**. 만료 시각은 `/api/me` 에 있다(만료 전 안내용, 접근성 A11) |
| 로그아웃 | 이 세션만 | 이 세션 / 모든 기기 / 기기 하나 / 보호자가 구성원 기기 로그아웃. 비밀번호를 바꾸면 다른 세션은 모두 끝난다 |
| 로그인 시도 제한 | 없음 | 10분 안에 (아이디+접속 주소) 5회, (아이디) 20회, (접속 주소) 30회 실패하면 429 + `Retry-After`. 없는 아이디도 같은 응답·같은 시간(가짜 해시 계산) |
| 역할 | 접속자가 고르는 길이 있었음(음성) | 항상 세션에서 읽는다. 요청에 적힌 역할은 무시(모르는 칸은 400) |
| CSRF | 없음 | 쓰기 요청의 `Origin` 이 우리 주소가 아니면 403(`csrf_origin`) + SameSite 쿠키 + JSON 본문만 |
| 한 브라우저 두 역할 | localStorage 에 두 역할 | `X-BM-Slot` 헤더(app/senior/child/guardian/merchant/admin)로 쿠키 이름을 나눈다 → 나란히 보기(split) 시연 가능 |
| 접속 주소 기록 | — | 원문 대신 서버 비밀값으로 만든 키만 저장 |

### 초대 번호 설계와 근거

v5 의 6자리 가족 번호는 **어르신의 유일한 로그인 수단**이었고 만료·시도 제한이 없었다. v6 는 번호의 역할을 "기기 연결"로 줄였다.

| 정한 것 | 값 | 근거 |
|---|---|---|
| 모양 | 숫자 **8자리**(화면에는 `1234 5678`) | 어르신 키패드 입력을 유지하면서 경우의 수를 100배로. 6자리(10^6)면 열린 번호 20개·전체 시도 한도 60회/10분에서도 하루에 약 16% 확률로 어느 하나가 맞는다. 8자리면 약 0.17%(= 144구간 × 60 × 20 / 10^8) |
| 유효 시간 | **15분**(`BM_INVITE_TTL_MIN`) | 옆에서 불러 주고 바로 넣는 용도. 짧을수록 대입할 시간이 없다 |
| 사용 횟수 | **1회용** | 번호가 다시 로그인 수단이 되지 않게(PR-32). 새 기기는 보호자가 새 번호를 발급 |
| 동시에 열린 번호 | 구성원당 1개(새로 발급하면 앞의 것은 무효) | 잃어버린 번호가 남지 않게 |
| 시도 제한 | 접속 주소당 5회/10분 + **서비스 전체 60회/10분** | 주소를 바꿔 가며 대입하는 것을 전체 한도로 막는다. 대신 누군가 일부러 계속 틀리면 10분 동안 모두의 기기 연결이 막힌다(안전한 쪽으로 실패). 값은 환경 변수 |
| 저장 | 번호 원문은 저장하지 않고 서버 비밀값으로 만든 HMAC 만 | DB 가 새도 번호를 되찾을 수 없다. 그래서 번호는 발급 응답에서 한 번만 보인다 |
| 실패 응답 | 틀림·만료·이미 씀·무효를 구분하지 않는다 | 어떤 번호가 있었는지 알려 주지 않게 |
| 받는 것 | 그 구성원의 **기기 세션** | 번호는 버려지고 세션(만료·로그아웃 가능)이 남는다 |

연결 뒤 흐름(PR-12·14, D27): 어르신은 번호를 넣은 뒤 **본인이 연결을 받아들여야**(`pending_consent → active`) 보호자가 볼 수 있다. 연결되면 보호자는 주문 내역을 그대로 본다(항목별 공유 끄기는 CEO 결정으로 만들지 않는다). 화면은 받아들이기 전에 그 사실을 알리고, 연결 중에는 "보호자가 볼 수 있어요"를 계속 보인다. 언제든 끊을 수 있고 그 순간 접근이 막힌다. 보호자가 본 일은 접근 기록에 남는다. 아동은 보호자가 관리하므로 프로필을 만들 때 보호자 동의를 기록하고 번호를 넣으면 바로 연결된다(아동은 끊거나 바꿀 수 없다).

## 7. 역할별 권한

○ 가능 · △ 조건부 · — 불가(403, 다른 가족이면 404). 검사는 전부 서버(`core/deps.require_roles`, `core/access`)에서 한다.

| 할 일 | 일반 | 어르신 | 아이 | 보호자 | 음식점 | 운영자 |
|---|---|---|---|---|---|---|
| 스스로 가입(아이디·비밀번호) | ○ | ○(보통은 보호자가 등록) | — | ○ | 입점 신청으로 | 환경 변수로만 |
| 초대 번호로 기기 연결 | — | ○ | ○ | — | — | — |
| 가족 구성원 추가·수정·삭제, 초대 번호 발급, 구성원 기기 로그아웃 | — | — | — | ○(자기 가족) | — | 조회만 |
| 가족 연결 받아들이기·끊기 | — | ○(본인 것) | —(보호자 관리) | — | — | — |
| 자기 화면 설정 바꾸기 | ○ | ○ | — | ○ + 구성원 것 | ○ | ○ |
| 주소 만들기·바꾸기 | ○ | —(보호자가) | — | ○(자기·구성원) | — | — |
| 음식점 목록·검색·가게별 메뉴 둘러보기(D28) | ○ | —(추천 메뉴만: 메뉴 + 음식점 이름) | —(허용 음식 그림만) | ○ | ○ | ○ |
| 장바구니·주문 | ○ | ○(장바구니 화면 없이 추천 → 확인 → 주문, D23) | △ "먹고 싶어요" 요청만 | ○(자기·대리) | — | — |
| 주문 보기 | 본인 | 본인 | 본인 요청(금액·결제 없음) | 본인 + 연결된 구성원(접근 기록) | 자기 가게, 결제된 것부터 | 전부(접근 기록) |
| 주문 취소 | △ 접수 전 바로 / 접수 뒤 취소 요청 | △ 같음 | △ 요청 취소(승인 전) | △ 같음 | 거절·취소 요청 승인·조리 뒤 취소 | ○ |
| 한도·허용 음식·시간·일시 중지 설정(가족 구성원에게만 적용 — 일반 사용자는 한도 없음, D21) | — | — | — | ○ | — | — |
| 남은 한도 보기 | — | ○ | —(금액 숫자 없음) | ○ | — | — |
| 승인·거절 | — | — | — | ○ | — | — |
| 결제 실행·결제수단 동의 | 본인 결제 | — | — | ○ | — | — |
| 환불 | 취소로 | 취소로 | — | 취소로 | 부분 환불 | ○ |
| 주문 상태 바꾸기(접수·조리·완료) | — | — | — | — | ○(자기 가게) | ○ |
| 가게·메뉴·영업시간·품절 관리 | — | — | — | — | ○(자기 가게) | 검증·승인 |
| 입점 신청 승인·거절, 음식점 상태 변경 | — | — | — | — | — | ○ |
| 건강·알레르기 항목 넣기·확정 | 본인 | 본인 | — | 연결된 구성원 | — | — |
| 메모리 보기·고치기·지우기 | 본인 | 본인 | — | 연결된 구성원 | — | — |
| 지출 현황 | 본인 | 본인 | — | 연결된 구성원 | 자기 가게 매출 | 통계 |
| 내 정보 접근 기록 보기 | ○ | ○ | 보호자가 | ○ | — | 전체 |
| 리뷰 쓰기 | △ 배달·포장 완료 주문 | —(화면에 없음) | — | △ | 답글 | 숨김 |
| 문의 | ○ | 도움 요청 | — | ○ | 자기 가게 문의 답변 | ○ |
| 음성 비서 | — | ○ | 미정(10절) | ○ | — | — |
| 사용자·가족·주문·결제·실패 기록·지표 | — | — | — | — | — | ○ |

보호자의 열람: 연결이 active 인 구성원의 주문 내역·진행 상태·알림을 본다(D27). 연결 전·해제 뒤에는 볼 수 없다(403/404). 운영 설정·서비스 지역·음식점 상태는 운영자만 바꾼다.

## 8. 이벤트 (D05 폴링)

`events` 표에 받는 사람마다 한 줄. 화면은 `GET /api/events?after=<마지막 id>` 를 3초마다(화면이 보일 때만) 부른다. 상태 변경과 이벤트가 같은 트랜잭션에서 쌓이므로 반영 지연은 "폴링 간격 + 다시 읽는 시간"이다(FR-050·069 의 10초 안 — 실제 값은 브라우저 테스트로 잰다). payload 에는 "무엇이 바뀌었는지와 id"만 있고, 자세한 내용은 화면이 해당 API 를 다시 읽는다(권한 없는 값이 이벤트로 새지 않게). `notify=true` 인 것은 알림함(`/api/notifications`)에도 보인다.

| 종류 | 받는 사람 | 알림함 | payload | 내는 곳 |
|---|---|---|---|---|
| `family.device_linked` | 번호를 발급한 보호자 | ○ | member_id, status | [구현] family |
| `family.link_accepted` / `family.link_ended` | 가족의 보호자 | ○ | member_id | [구현] family |
| `ui_settings.changed` | 그 구성원 | | by | [구현] ui_settings |
| `help.requested` | 가족의 보호자 | ○ | help_request_id, member_id, screen, order_id | [구현] |
| `help.seen` | 요청한 어르신 | ○ | help_request_id | [구현] |
| `order.created` / `order.status_changed` | 먹을 사람·넣은 사람·결제 책임자·연결된 보호자 / 그 가게(paid 부터) | ○(주요 상태) | order_id, from, status, is_test | [구현] `order_status` |
| `order.cancel_requested` / `order.cancel_request_resolved` | 그 가게·운영자 / 주문을 받는 사람들 | ○ | order_id, status | backend(주문) |
| `approval.requested` | 가족의 보호자 | ○ | approval_id, order_id | payment-engineer |
| `approval.responded` | 요청한 사람 | ○ | approval_id, order_id, status | payment-engineer |
| `payment.updated` / `refund.updated` | 결제 책임자, 먹을 사람(아이 제외) | 실패·환불만 | payment_id, order_id, status | payment-engineer |
| `limits.changed` | 그 구성원 | | member_id | payment-engineer |
| `delivery.updated` | 주문을 받는 사람들 | | order_id, status, is_test | delivery-integration-engineer |
| `menu.changed` | 그 가게 | | restaurant_id, menu_id | merchant-system-engineer |
| `merchant.application_updated` | 신청자 / 운영자 | ○ | application_id, status | merchant·admin |
| `inquiry.message` | 상대방(사용자·가게·운영자) | ○ | inquiry_id | backend·merchant |
| `review.created` | 그 가게 | ○ | review_id | backend |
| `profile.confirmation_needed` | 본인(또는 `health` 공유 보호자) | ○ | item_id, kind | personalization |
| `privacy.request_updated` | 요청한 사람 / 운영자 | ○ | request_id, status | privacy |
| `admin.alert` | 운영자 | ○ | kind(order_failure / refund_failed / adapter_error …), ref | 각 도메인 |

새 종류를 더할 때는 `<도메인>.<일>` 로 이름 짓고 API 계약의 이벤트 표에 한 줄 더한다(요청은 `change_requests.md`).

## 9. 기존 기능이 v6 에서 가는 곳

`docs/00_feature_inventory.md` 의 78개 항목(A 12 · B 9 · C 9 · D 9 · E 7 · F 3 · G 3 · H 9 · I 6 · J 7 · K 4) 전부를 적었다. "API" 는 계약 문서의 절 번호.

| # | 기존 기능 | v6 에서 가는 곳 | 담당 | 상태 |
|---|---|---|---|---|
| A1 | 시작 화면·역할 고르기 | `/`(역할 선택) + `GET /api/me` 의 `home_path` | frontend | 화면 예정 |
| A2 | 보호자 아이디·비밀번호 로그인 | API 5 `POST /api/auth/login`(scrypt·시도 제한) | backend | [구현] |
| A3 | 보호자 가입 3단계 | `POST /api/auth/signup`(약관·개인정보 동의 기록) → `POST /api/family/members` → 초대 번호 | backend | [구현] |
| A4 | 6자리 가족 번호 발급 | 8자리 초대 번호(15분·1회용) `POST /api/family/members/{id}/invite` | backend | [구현] |
| A5 | 어르신 키패드 로그인 | `POST /api/auth/invite/redeem` → 기기 세션(시도 제한) | backend | [구현] |
| A6 | 로그인 유지·역할별 로그아웃 | 기기 세션(90일/365일), `logout` `logout-all` `sessions` | backend | [구현] |
| A7 | 로그인 전 화면 막기 | 모든 API 가 세션을 검사(401) — 화면은 401 이면 로그인으로 | backend·frontend | [구현]·화면 예정 |
| A8 | 역할·가족 범위 권한 검사 | `core/deps.require_roles`, `core/access`(다른 가족 404, 연결 전 403) | backend | [구현] |
| A9 | 한 기기에서 가족 바꾸기 | 없앰(서버가 가족·구성원을 준다). 한 브라우저 두 역할은 `X-BM-Slot` | backend | [구현] |
| A10 | 데모 계정 | 서버 시드(`BM_DEMO_SEED`) — 보호자 demo, 어르신·아이 2명, 일반, 데모 가게 | backend | [구현] |
| A11 | 한 번 누르면 로그인(배포본) | "데모로 둘러보기" `GET /api/auth/demo-accounts` `POST /api/auth/demo-login`(`BM_DEMO_LOGIN`) | backend | [구현] |
| A12 | 보호자가 어르신 화면 로그아웃 | `DELETE /api/family/members/{id}/sessions` + 연결 해제·결제 권한 해제 | backend·payment | [구현]·[계약] |
| B1 | 받는 주소 | API 9 주소록(구·동 고르기 + 상세 주소) + 서비스 지역(허용 행정동) | backend | [계약], 표·판정 함수 [구현] |
| B2 | 결제 카드 고르기(글자) | 테스트 결제수단 동의 + 한도 설정(API 13) | payment | [계약] |
| B3 | 부모님·보호자 호칭 | `family_members.relation_label`·`guardian_title`, 조사 처리 `domain/rules` | backend | [구현] |
| B4 | 좋아하는 종류·선호 태그 | `profile_items`(category_pref, tag_pref) API 16 | personalization | [계약](시드로 데모 값 들어감) |
| B5 | 드시면 안 되는 재료 | `profile_items`(allergy, 민감) + `domain/safety.allergy_check`(정보 없음 = unknown) | personalization | 판정 함수 [구현], API [계약] |
| B6 | 꼭 필요한 태그 | `profile_items`(required_tag) | personalization | [계약] |
| B7 | 건강 상태 4종 + 0개 경고 | `health_conditions` 표(시드) + `profile_items`(health_condition) + 추천 응답의 `zero_result_reason` | personalization | 표 [구현], API [계약] |
| B8 | 배달앱 고르기 | 없앰(독립 플랫폼). 구조는 테스트 배달 어댑터로 | delivery | [계약] |
| B9 | 처음 상태로 되돌리기 | `POST /api/admin/demo/reset`(데모 전용) | backend(admin) | [계약] |
| C1 | 규칙 기반 추천 3개 | API 16 `GET /api/recommendations`(8단계) — 출발점 `domain/rules.rank_menus` | personalization | 규칙 [구현], API [계약] |
| C2 | 다른 메뉴 6개 | 같은 응답의 `more` | personalization | [계약] |
| C3 | 건강 조건 필터(완화 금지) | `domain/rules.health_check`·`passes_filter`(옮김, 테스트 유지) → 추천 3단계 | personalization | 규칙 [구현] |
| C4 | 알레르기·품절·필수 태그 필터 | 추천 2·3단계 + 주문 만들 때 재검사 | personalization·backend | [계약] |
| C5 | 최근 3일 감점 | `domain/rules.score_menu`(옮김) + 취소·거절 이력(`recommendation_feedback`) | personalization | 규칙 [구현] |
| C6 | 건강 안내 한 줄 + 고지 | 추천 응답 `health_note`·`disclaimer`(`rules.HEALTH_DISCLAIMER`) | personalization | [계약] |
| C7 | 추천 이유 한 줄 | 추천 응답 `reason`, 점수 요소는 `recommendation_logs` | personalization | [계약] |
| C8 | 영양 정보·출처 보기 | `GET /api/menus/{id}` 의 `nutrition`(값별 `confidence`·출처) | backend | [계약](데이터는 시드됨) |
| C9 | 디자인 A/B | 없앰(B안 고정). "한 번에 보이는 메뉴 수"는 디자인 결정 | designer | — |
| D1 | 어르신 본인 주문 | 추천 카드 → `POST /api/cart/quick` → 확인(`Cart`) → `POST /api/orders`(API 11, D23·D28) | backend | [계약] |
| D2 | 보호자 대리 주문 + 큰 글씨 알림 | `for_user_id` 장바구니·주문, `ordered_by=guardian`, `order.created` 이벤트 | backend | 이벤트 [구현], API [계약] |
| D3 | 주문 전 확인 화면 | `GET /api/cart`(합계·배달비·남은 한도·승인 필요 여부) | backend·payment | [계약] |
| D4 | 주문 취소 | `POST /api/orders/{id}/cancel`(접수 전 바로 취소, 접수 뒤 취소 요청 — D16) + 환불 | backend·payment | 상태 규칙 [구현], API [계약] |
| D5 | 중복 주문 방지 | `Idempotency-Key`(`core/idempotency`) + 진행 중 주문 검사 | backend | 멱등 장치 [구현] |
| D6 | 도착 확인 | `POST /api/orders/{id}/ack` | backend | [계약] |
| D7 | 누가 주문했는지 | `orders.ordered_by`·`placed_by_user_id` | backend | 스키마 [구현] |
| D8 | 주문 내역 | `GET /api/orders` + 재주문 + 지출 현황 | backend·payment | [계약] |
| D9 | 서버의 주문 재검증 | 주문 만들기 트랜잭션(4절) | backend | [계약] |
| E1 | 4단계 타임라인 + 쉬운 설명 | `domain/order_state` 의 `STATUS_LABELS`·`STATUS_DESC`·`TIMELINE_STEP`, 주문 응답 `timeline` | backend | 문구 [구현] |
| E2 | 상태를 시간으로 자동 진행 | 저장되는 상태 + demo 음식점의 "데모 자동 진행"(`DEMO_AUTO_PLAN`) | backend·delivery | 상태 기계 [구현], 자동 진행 작업 [계약] |
| E3 | 보호자 화면 실시간 갱신 | `GET /api/events` 폴링 | backend | [구현] |
| E4 | 보호자 알림함 | `GET /api/notifications`(저장·읽음) | backend | [구현] |
| E5 | "자녀분께 알림이 가요" 안내 | 연결을 받아들이는 화면의 안내 + `link.monitoring_notice` | backend·frontend | [구현]·화면 예정 |
| E6 | 도착 알림 | `order.status_changed`(delivered, notify) | backend | [구현] |
| E7 | 남은 시간·자동 복귀(배포본) | 주문 응답 `est_ready_at`(음식점이 넣은 예상 조리 시간) | merchant·frontend | 칸 [구현] |
| F1 | 모의 배달앱 3종 | 테스트 배달 어댑터 1종(API 15) | delivery | [계약] |
| F2 | 어댑터 호출 기록 | `delivery_adapter_calls` | delivery | 스키마 [구현] |
| F3 | "주문한 곳·주문번호" 표시 | 주문 응답의 음식점 이름·주문 id | backend | [계약] |
| G1 | 결제 수단 표시 | 결제·한도·승인 전부(API 13·14) | payment | [계약] |
| G2 | 카드 입력칸 없음 | 유지 — 스키마에 카드 칸 없음(테스트로 확인) | payment·frontend | [구현](스키마) |
| G3 | "자녀분 카드로 결제돼요" 문구 | "테스트 결제" 안내(`/api/meta.test_notice`, 응답의 `is_test`) | frontend | 값 [구현] |
| H1 | 디자인 토큰 | `web/shared/tokens.css` | designer | 진행 중(T018) |
| H2 | 모든 화면에 "처음으로" | 화면 | frontend | 화면 예정 |
| H3 | 뒤로 하나 | 화면 | frontend | 화면 예정 |
| H4 | 그림+글자, SVG | 화면. 메뉴 그림은 `code`(m01~m12)로 대응 | designer·frontend | 화면 예정 |
| H5 | 쉬운 말·조사 처리 | `domain/rules`(obj_particle 등, 옮김) + 오류 `message` | backend | [구현] |
| H6 | 보호자 아래 탭 | 화면 | frontend | 화면 예정 |
| H7 | 화면 전환 애니메이션 | 화면 | frontend | 화면 예정 |
| H8 | "연습용 화면" 안내 띠 | "테스트 결제·데모 가게" 안내(`test_mode`, 음식점 `is_demo`) | frontend | 값 [구현] |
| H9 | 글자·버튼 크기 조절(없었음) | `ui_settings`(D09) API 7 | backend | [구현] |
| I1 | PWA 매니페스트 | `web/` + 서비스 워커 | frontend | 화면 예정 |
| I2 | file:// 로 동작 | 없앰(D11) | — | — |
| I3 | 서버 모드 동기화 | 없앰. 폴링만 이어 씀 | backend | [구현] |
| I4 | 나란히 보기 | `X-BM-Slot` 로 한 브라우저 두 로그인 | backend·frontend | 서버 [구현] |
| I5 | 시연 허브 | 역할 선택 화면 + 데모로 둘러보기 | frontend | 화면 예정 |
| I6 | 랜딩 페이지 | 범위 밖(보관) | marketer | — |
| J1 | 비밀번호 해시 | scrypt(`core/security`) | backend | [구현] |
| J2 | 세션 토큰 해시 저장 | 쿠키 세션(`sessions`) | backend | [구현] |
| J3 | 쉬운 말 오류 응답 | `{"error": {"code", "message", "fields"}}`(`core/errors`) | backend | [구현] |
| J4 | 정적 파일 서빙 | `StaticFiles`(`web/`), 폴더 밖 차단 테스트 | backend | [구현] |
| J5 | 쓰기 직렬화 | WAL + `BEGIN IMMEDIATE`(`core/db.tx`) + 동시성 테스트 | backend | [구현] |
| J6 | 가짜 시계 | `core/clock.set_clock`, conftest `clock` | backend | [구현] |
| J7 | 화면 규칙·서버 규칙 대조 | 규칙이 한 벌이라 필요 없음. 옮긴 `rules.py` 가 옛 mock_api.js 와 같은지만 대조(41경우) | backend | [구현] |
| K1 | 음성 위젯 끼워 넣기 | 화면 소스에 정식으로 | frontend·speech | 예정 |
| K2 | 화면 저장소 ↔ 음성 서버 맞추기 | 없앰. 음성 어댑터가 서비스 함수를 부르고 `changed` 알림만 보냄(API 18) | voice | [계약] |
| K3 | 음식 사진·감색 테마·3개씩 보기 | 화면 소스에 반영(사진은 "예시 이미지"·출처 표시: `image_is_example`) | designer·frontend | 칸 [구현] |
| K4 | 나란히 보기의 서버 초기화 | `POST /api/admin/demo/reset` | backend(admin) | [계약] |

기존 테스트 20개(`legacy/.../tests/test_server.py`)는 `tests/api/test_legacy_ported.py` 로 옮겼다: 19개 실행, 1개(모의 배달앱 3종 형식)는 기능이 대체돼 건너뜀으로 표시.

## 10. 미해결 쟁점 (정해야 할 것)

정해진 것(결정 기록): 취소 범위 D16 · 한도 초과 기본값 D17 · 유효 시간·주 시작 D18 · 세션 길이 D19 · 일반 사용자 결제 D21 · 무접수 자동 취소 D22 · 서비스 지역 D24 · candidate 공개 D26 · 공유 범위 설정 없음 D27 · 화면 역할 분리 D28.

| # | 쟁점 | 지금 값(잠정) | 정할 사람 |
|---|---|---|---|
| 1 | 한도를 한 번도 정하지 않은 어르신의 기본 동작 | 스키마만 있음. 미취학은 항상 승인 | payment-engineer |
| 2 | 알레르기 정보가 없는 메뉴를 일반 사용자가 확인 후 주문할 수 있나 | 어르신·아이는 불가, 일반·보호자 본인은 확인 표시 후 가능 | safety-checker |
| 3 | 초등 저학년 "조건 안 자동 승인"을 공개 서비스에서 열지 | 칸은 있고 기본 꺼짐 | CEO, privacy-security-engineer |
| 4 | 아동 프로필의 보호자 동의 확인 방법(시행령 제17조의2 제1항 중 하나) | 베타는 체크 표시만 기록(합성 데이터 전제) | CEO, 법률 검토 |
| 5 | 취소 요청에 음식점이 답하지 않을 때 | 그대로 진행, 운영자 화면에 보임 | product-planner |
| 6 | 어르신이 스스로 가입한 계정을 나중에 보호자와 연결하는 방법, 공동 보호자 | 없음(스키마는 가능) | product-planner |
| 7 | 어르신이 연결을 끊은 뒤 그 계정(보호자가 만든 계정)의 처리 | 계정은 남고 결제 책임자가 없어 주문 불가(`no_payer`) | privacy-security-engineer |
| 8 | 음성을 아동 모드에 열지, 확인 질문 문장을 누가 만드나 | 미정 | voice-lead, child-ux-specialist |
| 9 | 데모 메뉴 그림·사진 경로 | DB 에는 비워 둠. 화면이 `code`(m01~m12)로 대응 | designer, frontend-engineer |
| 10 | 운영자 데모 계정(`BM_DEMO_ADMIN`)을 공개 배포에서 켤지 | 기본 꺼짐(켜면 누구나 운영자 화면에 들어옴). PRD FR-010 은 여섯 유형 데모를 요구 | CEO |
| 11 | 운영자가 다른 사람 정보를 볼 때의 범위·사유 입력 | 접근 기록만 남김 | privacy-security-engineer |
| 12 | CSP(스크립트 출처 제한) 헤더 | 넣지 않음(화면 구조가 정해진 뒤) | privacy-security-engineer, frontend-engineer |
| 13 | 주기 작업을 프로세스 하나에서만 돌리는 보장 | 워커 1개 전제 | devops-engineer |
| 14 | D27 과 요구사항 PR-13·FR-115(항목별 공유 범위)의 차이 | CEO 결정으로 제외. 완료 보고에 "CEO 결정으로 제외"로 적어야 함 | Manager, privacy-security-engineer |
