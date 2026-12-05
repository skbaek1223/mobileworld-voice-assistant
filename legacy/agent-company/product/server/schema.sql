-- 밥마중 프로토타입 백엔드 스키마 (SQLite). 연습용 데이터만 저장한다. 실제 개인정보·결제 정보 없음.
-- 시각은 모두 1970-01-01 기준 밀리초(앱의 Date.now() 와 같은 단위).
PRAGMA foreign_keys = ON;

-- 보호자 계정. 비밀번호 원문은 저장하지 않는다 (salt + PBKDF2-SHA256 해시).
CREATE TABLE IF NOT EXISTS guardians (
  id            TEXT PRIMARY KEY,          -- 로그인 아이디 (영어 소문자·숫자 4~12자, 데모는 "demo")
  name          TEXT NOT NULL,
  password_salt TEXT NOT NULL,             -- 16바이트 무작위, 16진
  password_hash TEXT NOT NULL,             -- pbkdf2_hmac('sha256', 비밀번호, salt, 반복 수), 16진
  hash_iter     INTEGER NOT NULL,
  is_demo       INTEGER NOT NULL DEFAULT 0,
  created_at    INTEGER NOT NULL
);

-- 가족(어르신 한 분). 보호자 한 명이 한 가족을 등록한다. code = 어르신 로그인용 6자리 가족 코드.
CREATE TABLE IF NOT EXISTS families (
  code          TEXT PRIMARY KEY CHECK (length(code) = 6 AND code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'),
  guardian_id   TEXT NOT NULL UNIQUE REFERENCES guardians(id) ON DELETE CASCADE,
  parent_name   TEXT NOT NULL,             -- 화면에 부를 이름 (예: "어머니")
  created_at    INTEGER NOT NULL
);

-- 보호자 설정 (가족마다 1행). 목록 값은 JSON 배열 글자.
CREATE TABLE IF NOT EXISTS settings (
  family_code          TEXT PRIMARY KEY REFERENCES families(code) ON DELETE CASCADE,
  parent_name          TEXT NOT NULL,
  guardian_title       TEXT NOT NULL,
  address              TEXT NOT NULL,      -- 지어낸 주소 (연습용)
  payment              TEXT NOT NULL,      -- 결제 표시값 "가상 카드 A|B" (실제 카드 정보 없음)
  preferred_categories TEXT NOT NULL DEFAULT '[]',
  allergies            TEXT NOT NULL DEFAULT '[]',
  required_tags        TEXT NOT NULL DEFAULT '[]',
  preferred_tags       TEXT NOT NULL DEFAULT '[]',
  health_conditions    TEXT NOT NULL DEFAULT '[]',  -- health_rules.json 의 조건 id
  platform             TEXT NOT NULL,      -- platforms.json 의 id (pa|pb|pc)
  updated_at           INTEGER NOT NULL
);

-- 로그인 세션. 토큰 원문은 응답으로만 주고, 여기엔 SHA-256 해시만 둔다.
CREATE TABLE IF NOT EXISTS sessions (
  token_hash    TEXT PRIMARY KEY,
  role          TEXT NOT NULL CHECK (role IN ('guardian', 'parent')),
  guardian_id   TEXT REFERENCES guardians(id) ON DELETE CASCADE,
  family_code   TEXT REFERENCES families(code) ON DELETE CASCADE,
  created_at    INTEGER NOT NULL,
  expires_at    INTEGER                    -- NULL = 계속 로그인 유지 (어르신)
);

-- 식사 주문 (모의). 상태는 저장하지 않고 created_at 과 지금 시각으로 계산한다.
CREATE TABLE IF NOT EXISTS orders (
  id                TEXT PRIMARY KEY,      -- "o<생성 ms>" (앱과 같은 형식, 겹치면 "-2" 등)
  family_code       TEXT NOT NULL REFERENCES families(code) ON DELETE CASCADE,
  menu_id           TEXT NOT NULL,
  menu_name         TEXT NOT NULL,
  category          TEXT NOT NULL,
  price             INTEGER NOT NULL,
  address           TEXT NOT NULL,
  payment           TEXT NOT NULL,
  ordered_by        TEXT NOT NULL CHECK (ordered_by IN ('parent', 'guardian')),
  platform          TEXT NOT NULL,
  platform_order_id TEXT NOT NULL,         -- 어댑터가 돌려준 주문번호
  created_at        INTEGER NOT NULL,
  cancelled_at      INTEGER,
  acknowledged_at   INTEGER
);
CREATE INDEX IF NOT EXISTS orders_family_created ON orders (family_code, created_at);

-- 모의 플랫폼 호출 기록 (어댑터가 받은 '원래 형식' 응답을 그대로 남긴다 — 형식 변환 확인용)
CREATE TABLE IF NOT EXISTS platform_calls (
  seq           INTEGER PRIMARY KEY AUTOINCREMENT,
  platform      TEXT NOT NULL,
  op            TEXT NOT NULL,             -- listMenus | placeOrder | cancel
  request_json  TEXT,
  response_json TEXT NOT NULL,
  at            INTEGER NOT NULL
);
