# 04. 결제 모듈 설계안 (T009, payment-engineer)

- 작성일: 2026-12-04 · 상태: **설계안(구현 전)**. 이 문서의 코드는 아직 만들어지지 않았고 테스트도 돌리지 않았다.
- 근거 조사: `docs/research/pg_research.md` (이하 "조사"). CEO 지시 원문: `docs/00_project_brief.md` 8절·12절.
- 표의 DB·API 는 **제안**이다. `backend/app/db/schema.sql`, `docs/03_api_contract.md` 는 소유자(backend-engineer)가 확정한다.

## 1. 목표와 지킬 원칙

1. 실제 돈은 절대 움직이지 않는다. 이 설계에는 **실결제 경로가 없다.** `live_` 로 시작하는 키가 들어오면 서버가 시작을 거부한다.
2. 결제 금액, 한도, 승인 여부, 주문 상태는 **항상 백엔드가 정한다.** 화면과 음성 비서(LLM)는 요청만 한다.
3. 카드번호·유효기간·보안코드(CVC)·카드 비밀번호는 **받지도 저장하지도 않는다.** 밥마중 화면에는 카드 입력 칸이 없다.
4. 모든 결제 화면과 기록에 **"테스트 결제"** 임을 표시한다.
5. 결과를 모를 때는 추측하지 않고 PG 에 조회해서 확정한다.
6. 아이는 결제 책임자가 될 수 없다. 결제 책임자(payer)는 가족에 연결된 보호자뿐이다.

## 2. 조사에서 나온 제약 (설계의 전제)

| 제약 | 설계에 미치는 영향 |
|---|---|
| 토스 테스트 환경에는 테스트용 카드번호가 없다. 승인 성공까지 가려면 사람이 자기 카드로 인증해야 한다(조사 2-1, 5-2). | 자동 테스트는 전부 내부 모의 PG(`mock`)로 한다. |
| 가입 없이 쓰던 문서용 테스트 키는 문서에서 내려갔다(조사 2-1, 5-0). | `toss_test` 는 CEO 가 발급한 테스트 키가 환경 변수에 있을 때만 켠다. 기본값은 `mock`. |
| 일반 결제는 결제할 때마다 **카드 주인의 인증**이 필요하다. 보호자 없이 보호자 카드로 결제하려면 자동결제(빌링) 계약이 필요하고, 정기 구독형이 아니면 정책적으로 제한된다(조사 3절). | 결제 방식을 둘로 나눈다(4절). 무인 결제는 `mock` 에서만 동작하고, 실제 PG 에서는 `외부 권한 및 계약 필요`로 표시한다. |
| 인증 뒤 10분 안에 승인해야 한다. 결제창은 30분 유효(조사 2-2). | 결제 대기 시간과 만료 정리 작업(9절). |
| 웹훅은 최대 7번 다시 오고, 본문을 그대로 믿으면 안 된다(조사 2-7). | 서명 검증 + 중복 판정 + PG 재조회(8절). |
| 문서와 실제 응답이 다를 수 있다(멱등키 301자 → 500, 조사 5-1). | 모르는 응답은 `unknown` 으로 두고 조회로 확정(9절). |

## 3. 구성

```
backend/app/payments/
  provider.py      # PaymentProvider 인터페이스, 공통 자료형, 오류 분류
  mock.py          # 내부 모의 PG (항상 사용 가능)
  toss_test.py     # 토스페이먼츠 테스트 환경 (test_ 키가 있을 때만)
  registry.py      # 환경 변수로 구현 선택, live_ 키 거부
  service.py       # 결제 만들기·승인·취소·환불 (주문·한도와 한 트랜잭션으로 묶는 곳)
  limits.py        # 한도 예약·확정·해제 (BEGIN IMMEDIATE)
  webhooks.py      # 웹훅 수신: 서명 검증 → 저장 → 200 → 비동기 처리
  reconcile.py     # 만료 정리, 결과 모르는 결제 확정
  routes.py        # HTTP 엔드포인트
tests/payments/    # 11절의 테스트
```

담당 경계 제안: `payments/` 전체와 한도 예약(`limits.py`)은 payment-engineer, 주문·승인 요청·가족·인증은 backend-engineer. 한도 **설정 화면·API** 는 backend-engineer 가 갖고, 결제 모듈은 그 설정을 읽기만 한다. (역할표에 "한도"가 양쪽에 있어 Manager 결정이 필요하다.)

## 4. 결제 방식 두 가지

| 방식 | 뜻 | `mock` | `toss_test` | 실제 PG |
|---|---|---|---|---|
| `guardian_present` | 보호자가 자기 기기에서 결제창을 열어 직접 인증한다(일반결제) | 지원(모의 결제창) | 지원(토스 테스트 결제창, 사람이 카드 인증) | 전자결제 계약 필요 |
| `stored_method` | 보호자가 미리 등록·동의한 결제수단으로, 보호자가 자리에 없어도 한도 안에서 결제한다 | 지원(**테스트 결제수단 토큰**만, 카드 정보 없음) | **미지원** | 자동결제(빌링) 또는 브랜드페이 **추가 계약·심사 필요**. 허용 여부 미확인 |

- 한도 안 주문이라도 구현이 `stored_method` 를 지원하지 않으면 **"보호자 결제 요청"** 으로 바뀐다(보호자에게 알림 → 보호자가 결제창에서 인증).
- `stored_method` 를 쓰려면 보호자의 동의 기록(누가, 언제, 어떤 문구에 동의했는지)이 있어야 한다. 동의가 없거나 보호자가 "결제 일시 중지"를 켜면 쓸 수 없다.
- 화면에는 "등록한 테스트 결제수단(실제 카드 아님)"이라고 보여 준다. 실제 보호자 카드 자동 결제가 되는 것처럼 보이게 하지 않는다.

## 5. `PaymentProvider` 인터페이스

```python
# backend/app/payments/provider.py (설계안)
from dataclasses import dataclass
from typing import Literal, Mapping, Protocol

ProviderStatus = Literal["pending", "paid", "failed", "expired", "canceled", "partial_refunded", "refunded"]

@dataclass(frozen=True)
class Capabilities:
    stored_method: bool        # 보호자 없이 결제(무인) 가능한가
    partial_refund: bool
    webhooks: bool

@dataclass(frozen=True)
class PaymentRequest:          # 요청
    pg_order_id: str           # 시도마다 새로 만든 주문번호 (6~64자, 영문·숫자·-_=)
    amount: int                # 원. 서버가 계산한 값
    order_name: str            # "김치찌개 외 1건" (개인정보 넣지 않음)
    customer_key: str          # 보호자별 무작위 ID(UUID). 이름·전화번호 금지
    mode: Literal["guardian_present", "stored_method"]
    stored_method_token: str | None
    success_url: str
    fail_url: str

@dataclass(frozen=True)
class CheckoutSession:         # 요청 결과: 브라우저가 다음에 할 일
    kind: Literal["sdk", "redirect", "none"]   # toss_test=sdk, mock=redirect, 무인 결제=none
    params: Mapping[str, str | int]            # 클라이언트 키·금액 등. 시크릿 값 없음
    expires_at: str

@dataclass(frozen=True)
class ProviderPayment:         # PG 가 말하는 결제의 현재 모습 (우리 DB 와 대조하는 기준)
    provider_payment_key: str
    pg_order_id: str
    status: ProviderStatus
    total_amount: int
    balance_amount: int        # 아직 환불되지 않은 금액
    merchant_id: str | None
    method_label: str | None   # "카드" 등 표시용. 카드번호는 담지 않는다
    approved_at: str | None
    refunds: tuple["ProviderRefund", ...]

@dataclass(frozen=True)
class ProviderRefund:
    transaction_key: str
    amount: int
    status: Literal["done", "processing", "failed"]

@dataclass(frozen=True)
class WebhookEvent:
    dedup_key: str             # eventId, 없으면 본문 해시
    event_type: str
    provider_payment_key: str | None
    pg_order_id: str | None

class ProviderError(Exception):
    kind: Literal["declined", "expired", "already_processed", "not_found", "invalid_request",
                  "config", "unavailable", "unknown"]
    provider_code: str | None  # 예: REJECT_CARD_PAYMENT
    retry_same_key: bool       # 같은 멱등키로 다시 보내도 되는가

class PaymentProvider(Protocol):
    name: Literal["mock", "toss_test"]
    is_test: bool              # 두 구현 모두 True
    capabilities: Capabilities

    def request_payment(self, req: PaymentRequest) -> CheckoutSession: ...
    def confirm(self, *, provider_payment_key: str, pg_order_id: str, amount: int,
                idempotency_key: str) -> ProviderPayment: ...
    def get_payment(self, provider_payment_key: str) -> ProviderPayment: ...
    def cancel(self, *, provider_payment_key: str, reason: str,
               idempotency_key: str) -> ProviderPayment: ...                 # 전액 취소
    def refund(self, *, provider_payment_key: str, amount: int, refundable_amount: int,
               reason: str, idempotency_key: str) -> ProviderPayment: ...    # 부분 환불
    def verify_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> WebhookEvent: ...
```

- `confirm`·`cancel`·`refund` 는 **멱등키가 필수 인자**다. 같은 작업을 다시 시도할 때는 DB 에 저장해 둔 같은 키를 쓴다.
- `verify_webhook` 은 서명이 틀리면 예외를 던진다. 반환값에는 금액이 없다. 금액과 상태는 `get_payment` 로 다시 확인한다.
- 오류는 `kind` 로 묶어서 처리한다. `unavailable`·`unknown` 은 "결과 모름"이므로 9절의 확정 절차로 간다.

### 5-1. 구현 `mock` (내부 모의 PG)

- 외부 통신이 없다. "PG 쪽 장부"를 따로 둔다(`mock_pg_payments`, `mock_pg_refunds`, `mock_pg_idempotency`). 우리 결제 표와 분리돼 있어서 `get_payment` 가 진짜 PG 조회처럼 **독립된 기준**이 된다.
- `guardian_present`: `/mockpg/checkout` 모의 결제창으로 보낸다. 화면에는 "밥마중 테스트 결제창 · 실제 결제가 아닙니다"와 금액, **[테스트 결제 승인] [취소]** 버튼만 있다. 카드 입력 칸은 없다. 승인하면 토스와 같은 모양으로 `success_url?paymentKey=…&orderId=…&amount=…` 로 돌아온다.
- `stored_method`: 테스트 결제수단 토큰으로 바로 결제한다.
- 실패·지연을 일부러 만들 수 있다(자동 테스트용).

| 테스트 결제수단 토큰 | 동작 |
|---|---|
| `mock_pm_ok` | 승인 성공 |
| `mock_pm_declined` | 카드사 거절(`declined`) |
| `mock_pm_insufficient` | 잔액·한도 부족(`declined`) |
| `mock_pm_timeout_then_paid` | 승인 응답은 시간 초과인데 PG 장부에는 결제 완료 → 9절 확정 절차 검증용 |
| `mock_pm_timeout_then_failed` | 승인 응답 시간 초과, PG 장부에는 실패 |
| `mock_pm_refund_fail` | 승인은 되고 환불이 실패 |

- 웹훅: 토스와 같은 헤더 이름·서명 방식(HMAC-SHA256, `{본문}:{전송시각}`)으로 우리 웹훅 처리 함수를 호출한다. 중복 전송, 늦은 전송, 순서 뒤바뀜, 틀린 서명, 5분 넘은 전송시각을 테스트에서 만들 수 있다.
- 실결제처럼 보이지 않게: 결제 키는 `mockpay_` 로 시작하고, 영수증·내역에 "테스트(모의 PG)"라고 적는다.

### 5-2. 구현 `toss_test` (토스페이먼츠 테스트 환경)

| 인터페이스 | 토스 API (조사 2절) |
|---|---|
| `request_payment` | 호출 없음. 브라우저 SDK 에 넘길 값(클라이언트 키, `orderId`, 금액, `successUrl`, `failUrl`)만 만든다. `stored_method` 요청은 거절한다 |
| `confirm` | `POST /v1/payments/confirm` + `Idempotency-Key` |
| `get_payment` | `GET /v1/payments/{paymentKey}` |
| `cancel` | `POST /v1/payments/{paymentKey}/cancel` (`cancelReason`) + `Idempotency-Key` |
| `refund` | 같은 주소에 `cancelAmount`, `refundableAmount` 추가 |
| `verify_webhook` | `tosspayments-webhook-signature` 를 보안 키로 검증, 전송시각 5분 초과면 거부 |

- 켜지는 조건: `PAYMENT_PROVIDER=toss_test` 이고 `TOSS_CLIENT_KEY`·`TOSS_SECRET_KEY` 가 둘 다 `test_` 로 시작할 때. 하나라도 없으면 `mock` 으로 돌아가고 그 사실을 로그와 상태 확인 API 에 남긴다. **`live_` 로 시작하면 서버 시작을 거부한다.**
- 시간 제한: 연결 5초, 응답 30초. 넘으면 `unknown`.
- 오류 분류(조사 2-4): `REJECT_CARD_PAYMENT`·`REJECT_CARD_COMPANY`·`INVALID_STOPPED_CARD`·`EXCEED_MAX_*` → `declined` / `NOT_FOUND_PAYMENT_SESSION` → `expired` / `ALREADY_PROCESSED_PAYMENT`·`ALREADY_CANCELED_PAYMENT`·`DUPLICATED_REQUEST` → `already_processed`(조회로 확정) / `UNAUTHORIZED_KEY`·`INVALID_API_KEY`·`API_KEY_ACCESS_DENIED` → `config`(운영자 알림, 사용자에게는 "지금은 결제할 수 없어요") / `IDEMPOTENT_REQUEST_PROCESSING`·5xx·시간 초과·모르는 코드 → `unknown`.
- 승인 응답을 받으면 `status == DONE`, `totalAmount == 우리 금액`, `orderId == pg_order_id`, 통화 `KRW` 를 다시 확인한다. 다르면 즉시 전액 취소하고 보안 사건으로 기록한다.
- 지금 확인된 범위(조사 5절): 결제창 열기, 구매자 취소, 오류 응답까지. **승인 성공·취소 성공·웹훅은 미확인**이라 이 구현의 표시는 사람이 손으로 확인하기 전까지 `부분 구현`이다.

### 5-3. 환경 변수

| 이름 | 뜻 | 비고 |
|---|---|---|
| `PAYMENT_PROVIDER` | `mock`(기본) 또는 `toss_test` | |
| `TOSS_CLIENT_KEY` | 테스트 클라이언트 키 | 브라우저에 내려가는 공개 값 |
| `TOSS_SECRET_KEY` | 테스트 시크릿 키 | 서버에만. 로그·응답·문서·커밋 금지 |
| `TOSS_SECURITY_KEY` | 웹훅 서명 검증용 보안 키 | 없으면 토스 웹훅을 받지 않는다(서명 없는 웹훅은 처리 금지) |
| `PAYMENT_RETURN_BASE_URL` | `successUrl`·`failUrl` 의 앞부분 | 배포 주소 |
| `MOCK_PG_SECRET` | 모의 PG 웹훅 서명 키 | 없으면 시작할 때 무작위 생성 |

`.env` 는 커밋하지 않는다. `.env.example` 에는 이름만 적고 값은 비운다.

## 6. 데이터 (제안)

금액은 모두 원 단위 정수다. 시각은 UTC 로 저장하고, 한도 기간(하루·주·월)은 한국 시간으로 계산한다.

```sql
-- 한도 예약: 주문 1건에 1줄. 예약한 순간부터 한도에서 차감된 것으로 센다.
CREATE TABLE limit_reservations (
  id              INTEGER PRIMARY KEY,
  order_id        INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  member_user_id  INTEGER NOT NULL,              -- 주문한 가족(어르신·아이)
  amount          INTEGER NOT NULL CHECK (amount > 0),
  refunded_amount INTEGER NOT NULL DEFAULT 0 CHECK (refunded_amount BETWEEN 0 AND amount),
  status          TEXT NOT NULL CHECK (status IN ('held','captured','released')),
  over_limit_approved INTEGER NOT NULL DEFAULT 0, -- 보호자가 한도 초과를 승인한 주문
  counted_at      TEXT NOT NULL,                 -- 한도 기간 계산 기준(주문 요청 시각)
  expires_at      TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- 결제: 주문 1건에 여러 번 시도할 수 있지만 진행 중인 것은 1건뿐.
CREATE TABLE payments (
  id              INTEGER PRIMARY KEY,
  public_id       TEXT NOT NULL UNIQUE,          -- 화면·API 에 쓰는 무작위 ID
  order_id        INTEGER NOT NULL REFERENCES orders(id),
  attempt_no      INTEGER NOT NULL,
  provider        TEXT NOT NULL CHECK (provider IN ('mock','toss_test')),
  is_test         INTEGER NOT NULL DEFAULT 1 CHECK (is_test = 1),  -- 실결제 구현 없음
  mode            TEXT NOT NULL CHECK (mode IN ('guardian_present','stored_method')),
  payer_user_id   INTEGER NOT NULL,              -- 결제 책임자(보호자)
  pg_order_id     TEXT NOT NULL UNIQUE,          -- PG 에 보내는 주문번호(시도마다 새로)
  provider_payment_key TEXT UNIQUE,              -- PG 가 준 결제 키. 받은 그대로(최대 200자)
  amount          INTEGER NOT NULL CHECK (amount > 0),
  refunded_amount INTEGER NOT NULL DEFAULT 0 CHECK (refunded_amount BETWEEN 0 AND amount),
  status          TEXT NOT NULL CHECK (status IN
    ('pending','confirming','unknown','paid','partial_refunded','refunded','failed','expired','canceled')),
  order_snapshot_hash TEXT NOT NULL,             -- 결제를 만들 때의 주문 내용(메뉴·수량·금액) 해시
  confirm_idem_key TEXT NOT NULL,                -- PG 승인 호출용 멱등키(재시도 때 같은 값)
  method_label    TEXT,                          -- '카드' 같은 표시용 글자만
  failure_kind TEXT, failure_code TEXT,
  expires_at TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, paid_at TEXT,
  UNIQUE (order_id, attempt_no)
);
CREATE UNIQUE INDEX ux_payments_one_active ON payments(order_id)
  WHERE status IN ('pending','confirming','unknown','paid','partial_refunded');

CREATE TABLE refunds (
  id              INTEGER PRIMARY KEY,
  public_id       TEXT NOT NULL UNIQUE,
  payment_id      INTEGER NOT NULL REFERENCES payments(id),
  amount          INTEGER NOT NULL CHECK (amount > 0),
  reason          TEXT NOT NULL,
  requested_by_user_id INTEGER,                  -- 시스템 자동 환불이면 NULL
  status          TEXT NOT NULL CHECK (status IN ('processing','unknown','done','failed')),
  idem_key        TEXT NOT NULL UNIQUE,          -- PG 취소 호출용 멱등키
  provider_transaction_key TEXT,
  failure_code TEXT, created_at TEXT NOT NULL, done_at TEXT
);

-- 웹훅: 본문은 저장하지 않는다(해시와 필요한 값만). 같은 이벤트는 한 번만 들어간다.
CREATE TABLE payment_webhook_events (
  id              INTEGER PRIMARY KEY,
  provider        TEXT NOT NULL,
  dedup_key       TEXT NOT NULL,
  event_type      TEXT NOT NULL,
  provider_payment_key TEXT, pg_order_id TEXT,
  transmission_id TEXT, transmission_time TEXT, retried_count INTEGER,
  body_sha256     TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('received','processed','ignored','error')),
  error TEXT, received_at TEXT NOT NULL, processed_at TEXT,
  UNIQUE (provider, dedup_key)
);

-- 우리 API 의 멱등키(화면이 같은 요청을 두 번 보내도 한 번만 처리)
CREATE TABLE api_idempotency (
  user_id INTEGER NOT NULL, endpoint TEXT NOT NULL, idem_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('in_progress','done')),
  response_status INTEGER, response_body TEXT, created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, endpoint, idem_key)
);

-- 무인 결제 동의(mock 테스트 결제수단용. 카드 정보 없음)
CREATE TABLE stored_method_consents (
  id INTEGER PRIMARY KEY, guardian_user_id INTEGER NOT NULL, member_user_id INTEGER NOT NULL,
  provider TEXT NOT NULL, method_token TEXT NOT NULL,   -- 'mock_pm_ok' 같은 테스트 토큰
  consent_text_version TEXT NOT NULL, consented_at TEXT NOT NULL, revoked_at TEXT
);
```

저장하지 않는 것: 카드번호(가려진 번호 포함), 유효기간, CVC, 카드 비밀번호, 생년월일, PG 응답 원문, 웹훅 본문 원문, `Authorization` 헤더. 영수증이 필요하면 그때 PG 에서 조회한다.

## 7. 상태와 일관성

### 7-1. 결제 상태

| 상태 | 뜻 | 토스 상태와의 대응 |
|---|---|---|
| `pending` | 결제를 만들었고 보호자 인증을 기다린다 | `READY`, `IN_PROGRESS` |
| `confirming` | 승인 요청을 보내는 중(한 요청만 이 상태로 바꿀 수 있다) | `IN_PROGRESS` |
| `unknown` | 승인 요청의 결과를 모른다(시간 초과·5xx). 조회로 확정해야 한다 | 조회 전까지 모름 |
| `paid` | 결제 완료 | `DONE` |
| `partial_refunded` | 일부 환불됨 | `PARTIAL_CANCELED` |
| `refunded` | 전액 환불됨 | `CANCELED` |
| `failed` | 승인 실패(거절·금액 불일치 등) | `ABORTED` |
| `expired` | 시간 안에 인증·승인이 안 됨 | `EXPIRED` |
| `canceled` | 결제되기 전에 취소됨(구매자가 결제창을 닫음, 주문 취소) | 해당 없음 |

허용되는 이동: `pending → confirming → paid`, `confirming → failed | unknown`, `unknown → paid | failed | expired`, `pending → expired | canceled`, `paid → partial_refunded → refunded`, `paid → refunded`. 그 밖의 이동은 코드가 거부한다. `failed`·`expired`·`canceled`·`refunded` 는 끝 상태다.

### 7-2. 주문–결제–한도 예약 상태표

주문 상태 이름은 제안이다(주문·배달 담당과 맞춘다). 핵심은 **세 가지가 항상 아래 표의 조합 안에 있어야 한다**는 것이다.

| 주문 상태 | 허용되는 결제 상태 | 한도 예약 | 설명 |
|---|---|---|---|
| `blocked` (한도·규칙으로 차단) | 결제 없음 | 없음 | 예약도 만들지 않는다 |
| `awaiting_approval` (보호자 승인 대기) | 결제 없음 | `held` | |
| `awaiting_payment` (결제 대기) | 없음 / `pending` / `confirming` / `unknown` (+ 지난 시도의 `failed`·`expired`·`canceled`) | `held` | |
| `paid` → `accepted` → `cooking` → `delivering` → `delivered` | `paid` / `partial_refunded` | `captured` | 음식점에 주문이 넘어가는 것은 여기부터 |
| `approval_rejected`, `approval_expired`, `payment_failed` | 없음 / `failed` / `expired` / `canceled` | `released` | |
| `canceled` (결제 전 취소) | 없음 / `failed` / `expired` / `canceled` | `released` | |
| `canceled`, `store_rejected` (결제 후) | `refunded` (환불이 끝나기 전에는 `paid`/`partial_refunded` + 주문의 `refund_pending=1`) | `captured`, `refunded_amount = amount` | "돈은 받았는데 주문은 없는" 상태를 남기지 않는다 |

규칙:

- **I1.** 주문이 `paid` 이상이면 그 주문의 결제는 `paid`/`partial_refunded` 이고 `payment.amount == order.total` 이다.
- **I2.** 주문 하나에 진행 중 결제는 1건(`ux_payments_one_active`).
- **I3.** `refunds` 중 `done`·`processing`·`unknown` 합계 ≤ `payment.amount`. `payment.refunded_amount` = `done` 합계.
- **I4.** 주문 하나에 한도 예약 1건. `held → captured | released` 만 가능하고 되돌리지 않는다.
- **I5.** 상태를 바꿀 때는 주문·결제·한도 예약을 **한 DB 트랜잭션**에서 같이 바꾸고, 변경 기록(누가·언제·무엇을)을 남긴다.
- **I6.** PG 호출(네트워크)은 DB 트랜잭션 **밖에서** 한다. 순서는 "① 트랜잭션: `confirming` 으로 표시 → ② PG 호출 → ③ 트랜잭션: 결과 반영". ②와 ③ 사이에 서버가 죽으면 9절의 확정 작업이 이어받는다.
- 일관성 점검 명령(`python -m app.payments.reconcile --check`)이 위 규칙에 어긋나는 줄 수를 센다. 정상이면 0.

## 8. 흐름

### 8-1. 한도 예약 → 승인 → 결제 → 확정/해제

```
① 주문 요청 (어르신·아이)        서버가 메뉴 가격으로 금액을 다시 계산 (화면이 보낸 금액은 쓰지 않음)
② 한도 검사 + 예약  [BEGIN IMMEDIATE 한 트랜잭션]
     결제 일시 중지? 주문 가능 시간? 허용 음식점·메뉴? 건당 한도?
     사용액 = 기간(하루·주·월) 안의 예약 중 held·captured 의 (amount − refunded_amount) 합
     사용액 + 이번 금액 ≤ 한도  → 예약 held 생성 → ③
     한도 초과                  → 보호자 설정에 따라 차단(blocked) 또는 "승인 요청"(예약 held, over_limit 표시)
③ 승인이 필요한가?
     일정 금액 이상 / 한도 초과 승인 요청 / 미취학 아동(항상) / 무인 결제 불가(보호자 결제 요청)
     필요 → awaiting_approval, 보호자 알림 → 승인: ④ / 거절·시간 만료: 예약 released, 주문 종료
     불필요 → ④
④ 결제 (awaiting_payment)
     stored_method  : 서버가 바로 결제
     guardian_present: 보호자 기기에서 결제창 → 인증 → 돌아온 값 검증(8-3) → 승인 API
⑤ 확정/해제  [한 트랜잭션]
     결제 성공 → 결제 paid, 예약 captured, 주문 paid (이때 음식점에 전달)
     실패·만료·취소 → 결제 failed 등, 예약은 다시 시도할 수 있는 동안 held 유지,
                      주문이 끝나면(payment_failed·canceled) 예약 released
⑥ 결제 후 취소·환불 → 예약 refunded_amount 증가 (그만큼 한도가 되살아남)
```

- 예약을 **승인·결제보다 먼저** 잡기 때문에, 승인을 기다리는 동안 같은 가족이 다른 주문을 여러 개 넣어도 한도를 넘길 수 없다. 동시 요청은 SQLite 의 쓰기 잠금(`BEGIN IMMEDIATE`, `busy_timeout`)으로 줄 세운다.
- 한도 초과를 보호자가 승인한 주문도 사용액에 포함된다(다음 주문의 남은 한도가 줄어든다).
- 기간 기준은 **주문 요청 시각**(`counted_at`, 한국 시간)이다. 주의 시작은 월요일 0시로 제안한다(설정 가능하게).
- 승인 유효기간 기본 15분, 결제 대기 기본 15분으로 제안한다(음식 주문이라 짧게. 토스의 "인증 뒤 10분 안 승인"과 충돌하지 않는다). 예약 만료 = 두 시간을 더한 값.
- **중복 승인 방지:** 주문당 대기 중 승인 요청은 1건. 승인은 `pending → approved` 를 한 번만 성공시키는 갱신으로 처리한다. 같은 승인을 두 번 눌러도 결과가 같다.
- **금액이 바뀌면 재승인:** 승인 요청에 주문 내용 해시와 금액을 같이 저장한다. 결제 전에 메뉴·수량·금액이 바뀌면 같은 트랜잭션에서 ① 진행 중 결제를 `canceled`, ② 승인을 무효(`superseded`), ③ 예약 금액을 새 금액으로 다시 검사·갱신하고, 새 승인을 받는다. 결제를 만들 때와 승인 API 를 부르기 직전에 해시를 다시 비교한다.

### 8-2. 중복 결제 방지 (네 겹)

1. **우리 API 멱등키:** 결제·취소·환불 요청에는 `Idempotency-Key` 헤더가 필수다. 같은 키 + 같은 내용 → 저장해 둔 응답을 그대로 돌려준다. 같은 키 + 다른 내용 → `422`. 처리 중 → `409`.
2. **주문당 진행 중 결제 1건:** `ux_payments_one_active`. 두 번째 결제 만들기는 DB 가 막고, 서버는 이미 있는 결제를 돌려준다.
3. **승인은 한 번만:** `UPDATE payments SET status='confirming' WHERE id=? AND status='pending'` 이 1줄을 바꾼 요청만 PG 를 부른다. `successUrl` 새로 고침, 웹훅과 동시 도착 모두 여기서 걸러진다.
4. **PG 멱등키:** 승인은 `confirm_idem_key`, 환불은 `refunds.idem_key` 를 PG 에 같이 보낸다. 재시도는 항상 같은 키(유효 15일, 300자 이하). 실패 뒤 **새로** 결제를 시도할 때는 새 결제 줄·새 `pg_order_id`(`{주문 공개 ID}-{시도 번호}`)·새 멱등키를 만든다(토스는 승인·취소가 진행된 주문번호를 다시 쓰면 `DUPLICATED_ORDER_ID`).

화면의 버튼 잠금은 편의일 뿐이고, 판단은 위 네 가지가 한다.

### 8-3. 금액 위변조 검증

| 시점 | 검사 | 다르면 |
|---|---|---|
| 주문 요청 | 화면은 메뉴 ID·수량만 보낸다. 금액은 서버가 DB 가격으로 계산 | — |
| 결제 만들기 | `payment.amount = 예약 금액 = 주문 합계`, 주문 내용 해시 저장 | 결제를 만들지 않음 |
| 결제창에서 돌아옴 | 돌아온 `orderId`·`amount` 가 저장해 둔 `pg_order_id`·`amount` 와 같은가, 결제가 `pending` 인가, 만료 전인가 | **승인 API 를 부르지 않는다.** 결제 `failed`(위변조), 보안 기록 |
| 승인 직전 | 주문 내용 해시가 그대로인가 | 결제 `canceled`, 재승인 |
| 승인 응답 | PG 가 말한 금액·주문번호·상태·통화 | 즉시 PG 전액 취소 + 보안 기록 |
| 웹훅 | 본문 금액을 쓰지 않고 `get_payment` 로 다시 확인 | 처리하지 않음 + 보안 기록 |
| 환불 | `amount ≤ 결제 금액 − 진행 중·완료 환불 합계`, PG 에 `refundableAmount` 도 같이 보냄 | 거절 |

### 8-4. 웹훅 처리

```
수신 → ① 원문(raw body) 그대로 서명 검증, 전송시각이 5분 넘게 차이 나면 거부(401)
     → ② dedup_key 계산: 본문에 eventId 가 있으면 그 값, 없으면 본문 SHA-256
          (transmission-id 는 보낼 때마다 바뀌므로 쓰지 않는다)
     → ③ payment_webhook_events 에 INSERT. UNIQUE 충돌이면 이미 받은 이벤트 → 바로 200
     → ④ 200 응답 (10초 제한 안에. 처리는 뒤에서)
     → ⑤ 비동기 처리: get_payment 로 PG 의 현재 상태를 다시 조회
          → 상점 ID·주문번호·금액 대조 → 7-1 의 허용 이동만 적용
```

- 적용은 "이벤트가 말한 상태"가 아니라 **"PG 를 다시 조회한 현재 상태"** 를 기준으로 한다. 그래서 같은 웹훅이 여러 번 오거나, 순서가 뒤바뀌어 오거나, 승인 API 응답보다 먼저 와도 결과가 같다.
- 이미 그 상태면 아무것도 하지 않는다(`ignored`). 우리 쪽에 없는 결제 키면 `ignored` 로 남기고 운영자가 볼 수 있게 한다.
- 처리 중 오류가 나면 `error` 로 남기고, 9절의 확정 작업이 그 결제를 다시 조회한다(PG 의 재전송에만 기대지 않는다).
- `toss_test` 는 `TOSS_SECURITY_KEY` 가 없으면 웹훅 주소 자체를 열지 않는다. 웹훅이 없어도 9절의 조회로 상태는 맞춰진다.
- 가상계좌는 초기 범위 밖이다(넣는다면 `DEPOSIT_CALLBACK` 의 `secret` 비교가 추가로 필요).

### 8-5. 취소와 환불

| 경우 | 처리 |
|---|---|
| 결제 전 주문 취소 | PG 호출 없음. 진행 중 결제 `canceled`, 예약 `released`, 주문 `canceled` |
| 결제 후 전액 취소(음식점 접수 전 본인·보호자 취소, 음식점 거절, 배달 불가) | `refunds` 줄 생성(`processing`) → `provider.cancel` → 성공하면 한 트랜잭션에서 환불 `done`, 결제 `refunded`, 예약 `refunded_amount = amount`, 주문 `canceled`/`store_rejected` |
| 부분 환불(일부 메뉴 품절 등) | `provider.refund(amount, refundable_amount)` → 결제 `partial_refunded`, 예약 `refunded_amount` 증가. 여러 번 가능, 합계가 결제 금액이 되면 `refunded` |
| 환불 결과 모름 | 환불 `unknown` → `get_payment` 의 환불 목록(거래 키·잔액)으로 확정. 다시 보낼 때는 같은 멱등키 |
| 환불 실패 | 환불 `failed`, 주문에 `refund_pending` 유지, 운영자 화면에 표시. 사용자에게 "환불 완료"라고 하지 않는다 |

- 누가 환불을 요청·승인할 수 있는지(본인, 보호자, 음식점, 운영자)와 접수 후 취소 가능 여부는 **환불 정책**의 문제다. 정책 초안은 법률 검토가 필요한 문서로 따로 만든다(원문 11절). 결제 모듈은 권한 검사 결과를 받아 위 절차만 수행한다.
- 테스트 환경에서는 실제 환불이 일어나지 않는다. 화면에는 "테스트 환불"로 표시한다.

## 9. 실패·시간 초과·복구

정리 작업(서버 안에서 30초마다, 한 번에 한 개만 돌게 잠금):

| 대상 | 조건 | 처리 |
|---|---|---|
| 승인 요청 | 유효기간 지남 | `approval_expired`, 예약 `released`, 양쪽에 알림 |
| 결제 `pending` | `expires_at` 지남 | PG 에 결제 키가 있으면 조회 후 확정, 없으면 `expired` |
| 결제 `confirming` | 30초 넘게 그대로(서버가 중간에 죽은 경우) | `get_payment` 로 확정 |
| 결제 `unknown` | 즉시, 그 뒤 간격을 늘려 가며 | `get_payment`. PG 가 완료라고 하면 `paid`, 실패·없음·만료면 `failed`/`expired`. 계속 모르면 운영자 알림 |
| 환불 `processing`·`unknown` | 30초 넘게 그대로 | `get_payment` 의 환불 목록으로 확정 |
| 웹훅 `received`·`error` | 처리 안 됨 | 다시 처리 |
| 예약 `held` | `expires_at` 지남 + 진행 중 결제 없음 | `released`, 주문 종료 |

**보상 처리:** PG 는 결제 완료라고 하는데 우리 주문은 더 이상 결제받을 수 없는 상태(이미 취소·만료, 금액 불일치)라면, 자동으로 PG 전액 취소를 하고 환불 줄을 남긴다.

사용자에게 보이는 말은 쉬운 문장 키로 내려 준다(문구는 UX 담당): `payment.declined`(결제가 안 됐어요), `payment.expired`(시간이 지나서 다시 해야 해요), `payment.checking`(결제를 확인하고 있어요), `payment.unavailable`(지금은 결제할 수 없어요). 원인 코드(PG 오류 코드)는 보호자·운영자 화면에만 보인다.

## 10. API 초안 (backend-engineer 의 계약에 넣어 달라고 요청할 것)

| 메서드·경로 | 누가 | 하는 일 |
|---|---|---|
| `POST /api/orders/{id}/payments` (`Idempotency-Key` 필수) | 보호자(결제 책임자). 무인 결제는 서버 내부 호출 | 결제 만들기. 응답: `{payment_id, status, is_test, amount, next_action: "none"/"open_checkout"/"wait", checkout}` |
| `GET /api/payments/{payment_id}` | 주문자·보호자·운영자 | 상태 조회(화면이 주기적으로 확인) |
| `GET /api/payments/return/success`, `/fail` | PG 가 브라우저를 돌려보내는 주소 | 8-3 검증 → 승인 → 결과 화면으로 이동. 로그인 정보가 없어도 DB 대조가 맞으면 승인은 진행(10분 제한 때문), 결과 화면은 로그인 필요 |
| `POST /api/payments/{payment_id}/cancel` (`Idempotency-Key`) | 정책이 허용한 사람 | 전액 취소 |
| `POST /api/payments/{payment_id}/refunds` (`Idempotency-Key`) | 음식점·운영자 | 부분 환불 |
| `POST /api/webhooks/pg/{provider}` | PG | 8-4 |
| `GET /mockpg/checkout`, `POST /mockpg/authorize` | 보호자 브라우저 | 모의 결제창(`mock` 일 때만 열림) |
| `GET /api/payments/config` | 누구나 | `{provider, is_test: true, stored_method_supported}` — 화면이 "테스트 결제" 표시와 흐름을 정하는 데 쓴다 |

남은 한도 조회, 한도 설정, 승인·거절 API 는 주문·가족 쪽 계약에 둔다. 결제 모듈은 `limits.reserve / capture / release / refund` 함수를 제공한다.

## 11. 테스트 계획 (다음 작업에서 구현 · 현재 **미실행**)

| 번호 | 확인할 것 | 방법 |
|---|---|---|
| P01 | 한도 안 주문 → 예약 → `mock` 무인 결제 → 주문 `paid`, 예약 `captured` | pytest 통합 |
| P02 | 한도 경계에서 같은 가족의 동시 주문 20건 → 한도 안에 드는 건수만 성공, 사용액 ≤ 한도 | 스레드 20개 |
| P03 | 승인 대기 중 추가 주문으로 한도 우회 시도 → 차단 | 통합 |
| P04 | 승인 두 번 누르기, 승인과 거절 동시 → 한 번만 반영 | 동시 요청 |
| P05 | 승인 뒤 금액 변경 → 승인 무효, 재승인 전 결제 불가 | 통합 |
| P06 | 승인·결제 유효기간 만료 → 예약 해제, 주문 종료 | 시계 조작 |
| P07 | 결제 만들기 같은 멱등키 10번 → 결제 1건, 응답 10개 동일 | 통합 |
| P08 | 결제 완료 주소(`successUrl`) 5번 동시 호출 → PG 승인 호출 1번 | 모의 PG 호출 수 |
| P09 | 돌아온 금액·주문번호를 바꿔서 호출 → 승인 호출 0번, 결제 `failed` | 통합 |
| P10 | 승인 시간 초과 뒤 PG 는 완료(`mock_pm_timeout_then_paid`) → 정리 작업이 `paid` 로 확정, 중복 결제 없음 | 통합 |
| P11 | 승인 시간 초과 뒤 PG 는 실패 → `failed`, 예약 유지 후 주문 종료 시 해제 | 통합 |
| P12 | 카드 거절 → 주문 `awaiting_payment` 유지, 새 시도는 새 `pg_order_id` | 통합 |
| P13 | 같은 웹훅 7번, 순서 뒤바뀜, 승인 응답보다 먼저 도착 → 상태 한 번만 바뀜 | 통합 |
| P14 | 서명 틀린 웹훅, 5분 지난 웹훅 → 거부, 상태 변화 없음 | 통합 |
| P15 | 전액 취소, 부분 환불 2번, 초과 환불 시도 → 합계 ≤ 결제 금액, 한도 되살아남 | 통합 |
| P16 | 환불 같은 멱등키 재시도 → 환불 1건 | 통합 |
| P17 | PG 완료인데 주문은 이미 취소 → 자동 전액 취소(보상) | 통합 |
| P18 | `live_` 로 시작하는 키를 넣고 서버 시작 → 시작 거부 | 단위 |
| P19 | 로그·DB 덤프에 시크릿 키, `Authorization`, 16자리 숫자 없음 | 검사 스크립트 |
| P20 | 일관성 점검(7-2) 위반 0줄 — 위 모든 테스트가 끝난 뒤 | 점검 명령 |
| P21 | 브라우저: 보호자 승인 → 모의 결제창 → 완료 화면, 화면마다 "테스트 결제" 표시 | Playwright |
| P22 | 아이·어르신 계정으로 결제·승인 API 직접 호출 → 거부 | 통합 |
| T01 | (`toss_test`, 키가 있을 때만) 결제창 열기, 오류 재현 헤더, 가짜 결제 키 승인 → `expired` 분류 | 실제 호출, 분당 100건 이하 |
| T02 | (`toss_test`, **사람이 직접**) 카드 인증 1회 → 승인 200, 부분 취소, 전액 취소, 웹훅 수신 | 수동 점검표 |

## 12. 완료 표시 기준 (헌장 2절-7)

| 항목 | 이 설계대로 구현했을 때 붙일 표시 |
|---|---|
| 한도 예약·승인 순서·중복 방지·금액 검증·웹훅 중복 처리 (`mock`) | P01~P22 통과 시 **테스트 환경 구현 완료** |
| 토스페이먼츠 테스트 환경 연동 (`toss_test`) | 키 없음: **미구현**(코드는 있어도 검증 불가) / T01 만: **부분 구현** / T02 까지: **테스트 환경 구현 완료** |
| 보호자 카드 무인 결제(실제 PG) | **외부 권한 및 계약 필요** |
| 실결제 | **외부 권한 및 계약 필요** (코드 경로 없음) |

## 13. CEO 가 해야 할 일

| 무엇 | 왜 | 근거 |
|---|---|---|
| ① 토스페이먼츠 개발자센터 가입(이메일) 승인 여부 결정 | 체험 상점 테스트 키·보안 키가 있어야 `toss_test` 를 켤 수 있다. 계정 생성은 CEO 승인 사항 | 조사 2-1, 7절 |
| ② 발급한 테스트 키 3개(클라이언트·시크릿·보안)를 서버 `.env` 에 넣기 | 키는 대화·문서·커밋에 적지 않는다 | 5-3 |
| ③ 테스트 환경에서 사람이 카드 인증 1회(T02) 할지 결정 | 승인·취소 성공 경로는 사람만 확인할 수 있다(공식 문서상 출금 없음) | 조사 5-3 |
| ④ 웹훅을 받으려면 고정된 공개 HTTPS 주소 | 웹훅은 외부에서 접근되는 주소만 등록 가능 | 조사 2-7, `docs/research/deployment_options.md` |
| ⑤ 실결제를 원하면: 사업자등록 → 전자결제 신청(사업자등록증 등) → 서류·홈페이지 심사 → 카드사 심사(최대 14일) → 라이브 키, API 키 접근 정책에 서버 공인 IP 등록 | 계약·심사·실결제 활성화는 사람의 권한 | 조사 7절 |
| ⑥ 보호자 카드 무인 결제를 원하면: 토스페이먼츠에 자동결제(빌링)·브랜드페이 도입 문의 | 추가 계약·리스크 검토 필요, 비정기 결제는 제한될 수 있음 | 조사 3절 |
| ⑦ 환불 정책 확정(법률 검토 포함) | 누가 언제까지 취소·환불할 수 있는지는 정책 결정 | 8-5 |

①~③을 하지 않아도 `mock` 으로 전체 흐름(한도 → 승인 → 결제 → 환불)을 시연·검증할 수 있다.

## 14. 다른 담당에게 묻거나 맡길 것

- **backend-engineer:** 6절 표를 `schema.sql` 에, 10절을 `03_api_contract.md` 에 반영. 주문 상태 이름(7-2)과 승인 요청 표의 `order_snapshot_hash`·`amount`·`expires_at` 필드. 한도 모듈 담당 경계.
- **privacy-security-engineer:** 저장하지 않는 값 목록(6절), 로그 가림 규칙, 결제 완료 주소를 로그인 없이 승인까지 진행하는 결정(10절), 웹훅 주소 보호.
- **child-ux-specialist / accessibility-specialist:** 아이·어르신 화면의 "보호자에게 결제를 부탁했어요" 흐름과 9절 문장 키의 실제 문구, "테스트 결제" 표시 위치.
- **devops-engineer:** 정리 작업을 서버 프로세스 하나에서만 돌리는 방법, `.env` 주입, 웹훅용 고정 주소.
- **merchant-system-engineer / delivery-integration-engineer:** 음식점 거절·품절 시 `refunds` 호출 시점, 주문이 `paid` 가 된 뒤에만 음식점에 전달한다는 규칙.

## 15. 정하지 못한 것

- 주의 시작 요일, 승인·결제 유효기간 기본값(8-1 은 제안값).
- 환불이 한도를 되살릴 때 "주문한 날의 사용액"에서 빼는 방식(제안)이 맞는지, 환불한 날 기준이어야 하는지.
- 한도 초과 주문의 기본 동작(차단 / 승인 요청)과 보호자가 바꿀 수 있는 범위.
- 미취학 아동은 항상 승인, 초등 저학년은 한도 안 자동 허용인지(원문 9.2 — 아동 UX 담당 결정).
