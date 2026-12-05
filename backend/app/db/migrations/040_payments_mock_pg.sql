-- T025 payment-engineer: 한도 예약에 결제 책임자·결제 방식 칸 + 모의 PG(mock)의 "PG 쪽 장부".
-- 모의 PG 장부는 우리 결제 표(payments)와 따로 있어서, get_payment 가 진짜 PG 조회처럼 독립된 기준이 된다(결제 설계 5-1).
-- 카드번호·유효기간·보안코드 칸은 없다. 결제수단은 'mock_pm_ok' 같은 테스트 토큰뿐이다.

ALTER TABLE limit_reservations ADD COLUMN payer_user_id INTEGER REFERENCES users(id);
ALTER TABLE limit_reservations ADD COLUMN payment_mode TEXT CHECK (payment_mode IN ('guardian_present','stored_method'));
ALTER TABLE limit_reservations ADD COLUMN approval_reasons_json TEXT NOT NULL DEFAULT '[]';

CREATE INDEX IF NOT EXISTS ix_payments_status ON payments(status, updated_at);
CREATE INDEX IF NOT EXISTS ix_refunds_payment ON refunds(payment_id, status);
CREATE INDEX IF NOT EXISTS ix_approval_requester ON approval_requests(requester_user_id, status, responded_at);

-- 결제창 세션(브라우저가 결제창을 열 때 PG 가 기억하는 값)
CREATE TABLE IF NOT EXISTS mock_pg_sessions (
  pg_order_id  TEXT PRIMARY KEY,
  amount       INTEGER NOT NULL CHECK (amount > 0),
  order_name   TEXT NOT NULL,
  success_url  TEXT NOT NULL,
  fail_url     TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  expires_at   TEXT NOT NULL
);

-- PG 쪽 결제 장부. status 는 토스 이름을 따른다(READY·IN_PROGRESS·DONE·CANCELED·PARTIAL_CANCELED·ABORTED·EXPIRED).
CREATE TABLE IF NOT EXISTS mock_pg_payments (
  payment_key   TEXT PRIMARY KEY,                -- 'mockpay_' + 무작위
  pg_order_id   TEXT NOT NULL UNIQUE,
  amount        INTEGER NOT NULL CHECK (amount > 0),
  balance       INTEGER NOT NULL CHECK (balance >= 0),
  status        TEXT NOT NULL,
  method_label  TEXT NOT NULL DEFAULT '테스트 결제수단',
  token         TEXT NOT NULL DEFAULT 'mock_pm_ok',   -- 동작을 고르는 테스트 토큰
  approved_at   TEXT,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mock_pg_refunds (
  transaction_key TEXT PRIMARY KEY,
  payment_key     TEXT NOT NULL REFERENCES mock_pg_payments(payment_key),
  amount          INTEGER NOT NULL CHECK (amount > 0),
  status          TEXT NOT NULL,                 -- done | failed
  idem_key        TEXT NOT NULL,
  created_at      TEXT NOT NULL
);

-- PG 쪽 멱등키: 같은 키로 다시 오면 처음 결과를 그대로 돌려준다.
CREATE TABLE IF NOT EXISTS mock_pg_idempotency (
  idem_key    TEXT PRIMARY KEY,
  op          TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at  TEXT NOT NULL
);

-- 모의 PG 호출 기록(테스트가 "승인 호출이 몇 번 갔는지" 센다). 개인정보 없음.
CREATE TABLE IF NOT EXISTS mock_pg_calls (
  id          INTEGER PRIMARY KEY,
  op          TEXT NOT NULL,
  pg_order_id TEXT,
  payment_key TEXT,
  at          TEXT NOT NULL
);
