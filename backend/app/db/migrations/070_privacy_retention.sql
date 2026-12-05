-- 개인정보: 계정 삭제(파기) 기록과 법령상 보존 기록의 분리 보관. 소유: privacy-security-engineer (T028)
--
-- PR-23: 회원 삭제 때 개인정보는 파기하고, 법령상 남겨야 하는 주문·결제 기록은 이름·주소 등을 뺀 최소 항목만
--        "다른 개인정보와 분리하여" 남긴다(개인정보 보호법 제21조 제3항). 보존 기간은 확인 필요 → retain_until 은 비워 둔다.

-- 계정 삭제 처리 기록. 무엇을 지웠는지 숫자만 남긴다(지운 내용 자체는 남기지 않는다).
CREATE TABLE IF NOT EXISTS account_deletions (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id),   -- 이름·아이디를 지운 '탈퇴한 사용자' 껍데기 줄
  mode          TEXT NOT NULL CHECK (mode IN ('self','guardian_removed','admin')),
  requested_by_user_id INTEGER REFERENCES users(id),
  requested_at  TEXT NOT NULL,
  purged_at     TEXT,                                    -- NULL = 아직 파기 전(진행 중 주문이 끝나기를 기다림)
  effects_json  TEXT NOT NULL DEFAULT '[]'               -- [{"what": "profile_items", "deleted": 3}, ...]
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_account_deletions_user ON account_deletions(user_id);

-- 법령상 보존 주문 기록(분리 보관). 사람을 알아볼 수 있는 칸(이름·주소·요청 글·user_id)은 없다.
CREATE TABLE IF NOT EXISTS retained_order_records (
  id               INTEGER PRIMARY KEY,
  order_public_id  TEXT NOT NULL UNIQUE,
  order_created_at TEXT NOT NULL,
  final_status     TEXT NOT NULL,
  restaurant_id    INTEGER,
  items_amount     INTEGER NOT NULL,
  delivery_fee     INTEGER NOT NULL,
  discount_amount  INTEGER NOT NULL,
  total_amount     INTEGER NOT NULL,
  paid_amount      INTEGER NOT NULL DEFAULT 0,
  refunded_amount  INTEGER NOT NULL DEFAULT 0,
  is_test          INTEGER NOT NULL DEFAULT 1,
  retained_reason  TEXT NOT NULL,                        -- 'account_deletion'
  retain_until     TEXT,                                 -- 보존 기간 확인 필요(법률 검토) — 정해지면 채운다
  created_at       TEXT NOT NULL
);
