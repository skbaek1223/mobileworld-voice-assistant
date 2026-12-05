-- 밥마중 플랫폼(v6) 기반 스키마 — 소유: backend-engineer (T016)
--
-- 규칙
--   * 이 파일은 "000_base" 로 한 번만 적용된다. 도메인 담당은 이 파일을 고치지 않고
--     backend/app/db/migrations/NNN_<도메인>_<설명>.sql 을 추가한다(번호 대역은 backend/README.md).
--   * 시각: UTC, 글자 'YYYY-MM-DDTHH:MM:SS.mmmZ' (app.core.clock.iso). 글자 순서 = 시간 순서.
--     한도 기간·영업시간처럼 "하루"가 필요한 계산은 한국 시간(KST)으로 바꿔서 한다.
--   * 금액: 원 단위 정수. 화면이 보낸 금액은 쓰지 않고 서버가 계산한다.
--   * 참/거짓: INTEGER 0/1. 목록·객체: *_json 칸에 JSON 글자.
--   * 정보가 없으면 NULL 이다. NULL 을 "없음/안전함"으로 읽지 않는다(헌장 2-5).
--   * 카드번호·유효기간·보안코드·카드 비밀번호 칸은 어디에도 없다(원문 8.3, PR-36).
--   * 주문·결제·환불·승인은 public_id(무작위 글자)를 API 의 id 로 쓴다. 정수 id 는 서버 안에서만 쓴다.
PRAGMA foreign_keys = ON;

-- ============================================================ 1. 계정·세션
CREATE TABLE IF NOT EXISTS users (
  id                  INTEGER PRIMARY KEY,
  role                TEXT NOT NULL CHECK (role IN ('general','senior','child','guardian','merchant','admin')),
  login_id            TEXT UNIQUE,                 -- 영어 소문자·숫자 4~20자. 보호자가 만든 구성원(managed)은 NULL
  password_hash       TEXT,                        -- 'scrypt$N$r$p$salt$hash' (옛 데이터는 'pbkdf2_sha256$...'). 원문 저장 안 함
  password_changed_at TEXT,
  display_name        TEXT NOT NULL,               -- 화면에 보이는 이름(별명 가능). 아동은 실명 강제 없음
  child_age_band      TEXT CHECK (child_age_band IN ('preschool','lower_elementary')),
  managed             INTEGER NOT NULL DEFAULT 0 CHECK (managed IN (0,1)),  -- 1 = 보호자가 만든 계정(비밀번호 없음, 초대 번호로 기기 연결)
  status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended','deleted')),
  is_demo             INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  deleted_at          TEXT,
  CHECK ((role = 'child') = (child_age_band IS NOT NULL)),
  CHECK (managed = 0 OR role IN ('senior','child'))
);

CREATE TABLE IF NOT EXISTS sessions (
  id              INTEGER PRIMARY KEY,
  token_hash      TEXT NOT NULL UNIQUE,            -- 쿠키 값의 SHA-256. 원문은 저장하지 않는다
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind            TEXT NOT NULL CHECK (kind IN ('password','device','demo')),  -- device = 초대 번호로 연결한 어르신·아동 기기(30일, 쓸 때마다 연장 — D19)
  device_label    TEXT,                            -- 기기 구분용 짧은 글자(브라우저 종류). 개인 식별값 아님
  invite_id       INTEGER,                         -- 이 세션을 만든 초대 번호
  created_at      TEXT NOT NULL,
  last_seen_at    TEXT NOT NULL,
  idle_expires_at TEXT NOT NULL,                   -- 쓰지 않으면 끝나는 시각(쓸 때마다 늘어남)
  expires_at      TEXT NOT NULL,                   -- 무조건 끝나는 시각
  revoked_at      TEXT,
  revoked_reason  TEXT                             -- logout | logout_all | password_changed | guardian_revoked | unlinked | admin | account_deleted
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id, revoked_at);

-- 로그인·초대 번호 시도 기록(시도 제한용). IP 는 원문 대신 서버 비밀값으로 만든 키만 둔다.
CREATE TABLE IF NOT EXISTS auth_attempts (
  id       INTEGER PRIMARY KEY,
  kind     TEXT NOT NULL CHECK (kind IN ('login','invite')),
  subject  TEXT NOT NULL DEFAULT '',               -- login: 아이디(소문자), invite: ''
  ip_key   TEXT NOT NULL,
  success  INTEGER NOT NULL CHECK (success IN (0,1)),
  at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_auth_attempts ON auth_attempts(kind, at);

-- ============================================================ 2. 가족·초대 번호·공유 범위
CREATE TABLE IF NOT EXISTS families (
  id             INTEGER PRIMARY KEY,
  name           TEXT NOT NULL,
  owner_user_id  INTEGER NOT NULL UNIQUE REFERENCES users(id),   -- 가족을 만든 보호자. 보호자 1명 = 가족 1개, 구성원은 N명
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS family_members (
  id                  INTEGER PRIMARY KEY,
  family_id           INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  user_id             INTEGER NOT NULL REFERENCES users(id),
  member_role         TEXT NOT NULL CHECK (member_role IN ('guardian','senior','child','general')),
  relation_label      TEXT,                        -- 보호자가 부르는 말: "어머니", "첫째"
  guardian_title      TEXT,                        -- 구성원 화면에서 보호자를 부르는 말: 자녀분/따님/아드님/보호자/엄마/아빠
  status              TEXT NOT NULL CHECK (status IN ('invited','pending_consent','active','unlinked')),
                                                   -- invited: 프로필만 있음 / pending_consent: 기기는 연결됐고 본인 동의 대기(어르신)
                                                   -- active: 연결됨 / unlinked: 해제됨(되돌리지 않는다)
  created_by_user_id  INTEGER REFERENCES users(id),
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  consented_at        TEXT,
  unlinked_at         TEXT,
  unlinked_by_user_id INTEGER REFERENCES users(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_family_members_one_link ON family_members(user_id) WHERE status <> 'unlinked';
CREATE INDEX IF NOT EXISTS ix_family_members_family ON family_members(family_id, status);

-- (D27, CEO 결정) 주문 내역 등의 공유 범위를 끄고 켜는 기능은 만들지 않는다. 연결이 active 면 보호자가 구성원의 정보를 본다.
--  본인 동의(consents.family_link), 연결 해제(status='unlinked'), 접근 기록(access_log)은 그대로 둔다.

-- 초대 번호: 숫자 8자리, 15분, 1회용. 번호 원문은 저장하지 않는다(서버 비밀값으로 만든 HMAC 만).
CREATE TABLE IF NOT EXISTS invites (
  id                 INTEGER PRIMARY KEY,
  family_id          INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  member_id          INTEGER NOT NULL REFERENCES family_members(id) ON DELETE CASCADE,
  code_hmac          TEXT NOT NULL,
  created_by_user_id INTEGER NOT NULL REFERENCES users(id),
  created_at         TEXT NOT NULL,
  expires_at         TEXT NOT NULL,
  used_at            TEXT,
  used_session_id    INTEGER,
  revoked_at         TEXT
);
CREATE INDEX IF NOT EXISTS ix_invites_code ON invites(code_hmac);
CREATE UNIQUE INDEX IF NOT EXISTS ux_invites_one_open ON invites(member_id) WHERE used_at IS NULL AND revoked_at IS NULL;

-- 사용자별 화면 설정(D09). 허용 값은 app.services.ui_settings 가 검사한다.
CREATE TABLE IF NOT EXISTS ui_settings (
  user_id            INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  font_scale         REAL NOT NULL DEFAULT 1.0,    -- 1.0 / 1.25 / 1.5
  button_scale       REAL NOT NULL DEFAULT 1.0,    -- 1.0 / 1.2 / 1.47 (60 / 72 / 88px)
  voice_rate         REAL NOT NULL DEFAULT 1.0,    -- 0.8 / 1.0 / 1.2
  voice_enabled      INTEGER NOT NULL DEFAULT 1 CHECK (voice_enabled IN (0,1)),
  voice_autoplay     INTEGER NOT NULL DEFAULT 0 CHECK (voice_autoplay IN (0,1)),  -- 화면에 들어오면 자동으로 읽어 주기(아동·고령자)
  updated_at         TEXT NOT NULL,
  updated_by_user_id INTEGER REFERENCES users(id)
);

-- 어르신의 "보호자에게 도움 요청"(접근성 A15)
CREATE TABLE IF NOT EXISTS help_requests (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id),
  family_id     INTEGER NOT NULL REFERENCES families(id),
  screen        TEXT,                              -- 어느 화면에서 눌렀는지(화면 이름)
  order_id      INTEGER,                           -- 관련 주문(있으면)
  status        TEXT NOT NULL DEFAULT 'sent' CHECK (status IN ('sent','seen','resolved')),
  created_at    TEXT NOT NULL,
  seen_at       TEXT,
  seen_by_user_id INTEGER REFERENCES users(id)
);

-- ============================================================ 3. 주소·서비스 지역
-- 서비스 지역 = 허용 행정동 목록(D24). 주소는 "동 선택 + 상세 주소"로 받고, 좌표 계산(지오코딩)은 하지 않는다.
CREATE TABLE IF NOT EXISTS service_areas (
  id       INTEGER PRIMARY KEY,
  sigungu  TEXT NOT NULL,                          -- '성북구'
  dong     TEXT NOT NULL,                          -- '안암동'
  note     TEXT,
  active   INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  UNIQUE (sigungu, dong)
);

CREATE TABLE IF NOT EXISTS addresses (
  id                 INTEGER PRIMARY KEY,
  user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,  -- 이 주소로 받는 사람
  label              TEXT NOT NULL DEFAULT '집',
  sigungu            TEXT,                         -- 고른 구. NULL = 동을 고르지 않은 옛 자료
  dong               TEXT,                         -- 고른 행정동
  detail             TEXT NOT NULL,                -- 상세 주소(도로명·건물·동호수)
  entrance_note      TEXT,                         -- 문 앞 요청(자유 글자는 일반·보호자만)
  service_area_id    INTEGER REFERENCES service_areas(id),  -- NULL = 서비스 준비 지역(아직 배달 안 됨)
  is_default         INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)),
  is_demo            INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
  created_by_user_id INTEGER REFERENCES users(id), -- 아동·어르신 주소는 보호자가 만든다
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  deleted_at         TEXT
);
CREATE INDEX IF NOT EXISTS ix_addresses_user ON addresses(user_id, deleted_at);

-- ============================================================ 4. 음식점·메뉴
CREATE TABLE IF NOT EXISTS restaurants (
  id                  INTEGER PRIMARY KEY,
  external_ref        TEXT UNIQUE,                 -- 가져오기용 열쇠: 'demo:main', 'raw:A01'
  name                TEXT NOT NULL,
  status              TEXT NOT NULL CHECK (status IN ('candidate','contacted','onboarding','partner','demo')),
  admin_approved      INTEGER NOT NULL DEFAULT 0 CHECK (admin_approved IN (0,1)),
  approved_at         TEXT,
  approved_by_user_id INTEGER REFERENCES users(id),
  open_state          TEXT NOT NULL DEFAULT 'auto' CHECK (open_state IN ('auto','paused','closed_today')),
  category            TEXT,                        -- 출처에 적힌 업종 그대로
  service_category    TEXT,                        -- 밥마중 분류: 죽 / 한식·백반 / 국밥·탕 / 생선구이 / 도시락 / 국수·면 / 분식 / 기타
  description         TEXT,
  phone               TEXT,                        -- 가게 대표 번호(공개 정보일 때만)
  road_address        TEXT,
  service_area_id     INTEGER REFERENCES service_areas(id),
  hours_text          TEXT,                        -- 조사한 영업시간 글자 그대로(확인 전)
  delivery_available  INTEGER CHECK (delivery_available IN (0,1)),  -- NULL = 미확인
  takeout_available   INTEGER CHECK (takeout_available IN (0,1)),
  min_order_amount    INTEGER CHECK (min_order_amount >= 0),
  delivery_fee        INTEGER CHECK (delivery_fee >= 0),
  prep_minutes_default INTEGER,
  demo_auto_progress  INTEGER NOT NULL DEFAULT 0 CHECK (demo_auto_progress IN (0,1)),  -- "데모 자동 진행" 스위치
  image_path          TEXT,
  image_is_example    INTEGER NOT NULL DEFAULT 0 CHECK (image_is_example IN (0,1)),
  -- 조사 출처(실제 음식점). 데모 음식점은 NULL
  source_url          TEXT,
  source_type         TEXT,
  second_source_url   TEXT,                        -- 독립된 두 번째 출처(있을 때만)
  verified_date       TEXT,
  verify_status       TEXT,                        -- '확인됨' / '부분확인' / '미확인'
  area_flag           TEXT,                        -- 조사자가 주소만 보고 붙인 '중심'/'가장자리'(서비스 지역 판정과는 별개)
  source_notes        TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  CHECK (demo_auto_progress = 0 OR status = 'demo')
);
CREATE INDEX IF NOT EXISTS ix_restaurants_status ON restaurants(status, admin_approved);

CREATE TABLE IF NOT EXISTS restaurant_staff (
  restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  staff_role    TEXT NOT NULL DEFAULT 'owner' CHECK (staff_role IN ('owner','staff')),
  created_at    TEXT NOT NULL,
  PRIMARY KEY (restaurant_id, user_id)
);

-- 요일별 영업시간(한국 시간). weekday 0=월 … 6=일. 줄이 없으면 "영업시간 정보 없음"(= 영업 중으로 보지 않는다).
CREATE TABLE IF NOT EXISTS restaurant_hours (
  id            INTEGER PRIMARY KEY,
  restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  weekday       INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
  open_time     TEXT,                              -- 'HH:MM'
  close_time    TEXT,                              -- 'HH:MM' (open 보다 이르면 다음 날 새벽까지)
  break_start   TEXT,
  break_end     TEXT,
  closed        INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0,1)),
  UNIQUE (restaurant_id, weekday)
);

CREATE TABLE IF NOT EXISTS menu_categories (
  id            INTEGER PRIMARY KEY,
  restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  name          TEXT NOT NULL,
  sort_order    INTEGER NOT NULL DEFAULT 0,
  UNIQUE (restaurant_id, name)
);

CREATE TABLE IF NOT EXISTS menus (
  id               INTEGER PRIMARY KEY,
  restaurant_id    INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  category_id      INTEGER REFERENCES menu_categories(id) ON DELETE SET NULL,
  code             TEXT,                           -- 가게 안에서의 열쇠(옛 메뉴 id 'm01' 등)
  name             TEXT NOT NULL,
  description      TEXT,
  price            INTEGER CHECK (price >= 0),     -- NULL = 가격 미확인(주문 불가)
  food_category    TEXT,                           -- 플랫폼 공통 음식 종류: 국·찌개 / 생선 / 죽 / 고기반찬 / 밥·면 / 분식 …
  tags_json        TEXT NOT NULL DEFAULT '[]',     -- 저염, 당뇨식, 부드러운음식, 고단백 … (가게가 붙인 표시. 의학적 보증 아님)
  allergens_json   TEXT,                           -- NULL = 정보 없음. '[]' = 가게가 "표시할 재료 없음"이라고 알림
  allergen_status  TEXT NOT NULL DEFAULT 'unknown' CHECK (allergen_status IN ('declared','unknown')),
  ingredients_text TEXT,
  is_available     INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0,1)),  -- 판매 중(메뉴판에 있음)
  sold_out         INTEGER NOT NULL DEFAULT 0 CHECK (sold_out IN (0,1)),      -- 오늘 품절
  image_path       TEXT,
  image_is_example INTEGER NOT NULL DEFAULT 0 CHECK (image_is_example IN (0,1)),
  source_url       TEXT,
  source_type      TEXT,
  verified_date    TEXT,
  verify_status    TEXT,
  price_note       TEXT,                           -- 조사 가격의 성격("매장별로 다를 수 있음", "갱신일 미상" 등)
  source_notes     TEXT,
  sort_order       INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  deleted_at       TEXT,
  CHECK ((allergen_status = 'unknown') = (allergens_json IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_menus_code ON menus(restaurant_id, code) WHERE code IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_menus_restaurant ON menus(restaurant_id, deleted_at);

CREATE TABLE IF NOT EXISTS menu_option_groups (
  id          INTEGER PRIMARY KEY,
  menu_id     INTEGER NOT NULL REFERENCES menus(id) ON DELETE CASCADE,
  name        TEXT NOT NULL,
  min_select  INTEGER NOT NULL DEFAULT 0 CHECK (min_select >= 0),
  max_select  INTEGER NOT NULL DEFAULT 1 CHECK (max_select >= 1),
  sort_order  INTEGER NOT NULL DEFAULT 0,
  CHECK (min_select <= max_select)
);
CREATE TABLE IF NOT EXISTS menu_options (
  id           INTEGER PRIMARY KEY,
  group_id     INTEGER NOT NULL REFERENCES menu_option_groups(id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  price_delta  INTEGER NOT NULL DEFAULT 0,
  is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0,1)),
  sort_order   INTEGER NOT NULL DEFAULT 0
);

-- 메뉴 영양 정보. 값이 없으면 NULL(지어내지 않는다). confidence 로 확인된 값과 추정치를 구분한다(원문 10.4).
CREATE TABLE IF NOT EXISTS menu_nutrition (
  menu_id      INTEGER PRIMARY KEY REFERENCES menus(id) ON DELETE CASCADE,
  kcal         REAL, sodium_mg REAL, sugars_g REAL, protein_g REAL, potassium_mg REAL,
  confidence   TEXT NOT NULL CHECK (confidence IN ('verified','medium','low','none')),  -- verified = 가게·공식 자료로 확인, 나머지 = 추정
  basis        TEXT,
  sources_json TEXT NOT NULL DEFAULT '[]',
  updated_at   TEXT NOT NULL
);

-- 건강 조건(기존 health_rules.json). 의학적 기준이 아니다(헌장 2-5) — is_medical_standard 는 0 만 가능.
CREATE TABLE IF NOT EXISTS health_conditions (
  id                  TEXT PRIMARY KEY,            -- hypertension / diabetes / kidney / chewing
  label               TEXT NOT NULL,
  note                TEXT NOT NULL,
  limits_json         TEXT NOT NULL DEFAULT '{}',  -- {"sodium_mg": {"max": 667}}
  require_tags_json   TEXT NOT NULL DEFAULT '[]',
  basis               TEXT,
  sources_json        TEXT NOT NULL DEFAULT '[]',
  is_medical_standard INTEGER NOT NULL DEFAULT 0 CHECK (is_medical_standard = 0),
  sort_order          INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS favorites (
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  created_at    TEXT NOT NULL,
  PRIMARY KEY (user_id, restaurant_id)
);

-- 리뷰: 주문 1건에 1개. 실제 주문이 없는 가게에 리뷰를 만들지 않는다. 데모 주문의 리뷰는 is_demo=1 로 구분해 보여 준다.
CREATE TABLE IF NOT EXISTS reviews (
  id                  INTEGER PRIMARY KEY,
  order_id            INTEGER NOT NULL UNIQUE,
  restaurant_id       INTEGER NOT NULL REFERENCES restaurants(id),
  user_id             INTEGER NOT NULL REFERENCES users(id),
  rating              INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  body                TEXT,
  is_demo             INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
  status              TEXT NOT NULL DEFAULT 'visible' CHECK (status IN ('visible','hidden','deleted')),
  merchant_reply      TEXT,
  merchant_replied_at TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_reviews_restaurant ON reviews(restaurant_id, status);

CREATE TABLE IF NOT EXISTS inquiries (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id),
  target        TEXT NOT NULL CHECK (target IN ('platform','restaurant')),
  restaurant_id INTEGER REFERENCES restaurants(id),
  order_id      INTEGER,
  category      TEXT NOT NULL DEFAULT 'etc',       -- order / payment / refund / account / etc
  title         TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','answered','closed')),
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inquiry_messages (
  id             INTEGER PRIMARY KEY,
  inquiry_id     INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
  author_user_id INTEGER NOT NULL REFERENCES users(id),
  author_role    TEXT NOT NULL,
  body           TEXT NOT NULL,
  created_at     TEXT NOT NULL
);

-- 음식점 입점 신청(merchant-system-engineer 가 구현)
CREATE TABLE IF NOT EXISTS merchant_applications (
  id                  INTEGER PRIMARY KEY,
  applicant_user_id   INTEGER NOT NULL REFERENCES users(id),
  restaurant_id       INTEGER REFERENCES restaurants(id),   -- 이미 candidate 로 있는 가게면 연결
  business_name       TEXT NOT NULL,
  owner_name          TEXT NOT NULL,
  phone               TEXT,
  road_address        TEXT NOT NULL,
  category            TEXT,
  message             TEXT,
  status              TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','reviewing','approved','rejected','withdrawn')),
  reviewed_by_user_id INTEGER REFERENCES users(id),
  review_note         TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);

-- ============================================================ 5. 장바구니·쿠폰
-- 장바구니: 담는 사람(user_id) × 받는 사람(for_user_id) 마다 1개. 한 번에 한 음식점.
CREATE TABLE IF NOT EXISTS carts (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  for_user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- 본인 주문이면 user_id 와 같다
  restaurant_id  INTEGER REFERENCES restaurants(id),
  fulfillment    TEXT NOT NULL DEFAULT 'delivery' CHECK (fulfillment IN ('delivery','pickup')),
  address_id     INTEGER REFERENCES addresses(id),
  user_coupon_id INTEGER,
  request_note   TEXT,
  updated_at     TEXT NOT NULL,
  UNIQUE (user_id, for_user_id)
);
CREATE TABLE IF NOT EXISTS cart_items (
  id           INTEGER PRIMARY KEY,
  cart_id      INTEGER NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
  menu_id      INTEGER NOT NULL REFERENCES menus(id),
  quantity     INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 20),
  options_json TEXT NOT NULL DEFAULT '[]',         -- 고른 옵션 id 목록(정렬해서 저장). 가격은 담지 않는다
  created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS coupons (
  id               INTEGER PRIMARY KEY,
  code             TEXT UNIQUE,
  name             TEXT NOT NULL,
  kind             TEXT NOT NULL CHECK (kind IN ('amount','percent','delivery_fee')),
  value            INTEGER NOT NULL CHECK (value > 0),
  max_discount     INTEGER,
  min_order_amount INTEGER NOT NULL DEFAULT 0,
  restaurant_id    INTEGER REFERENCES restaurants(id),      -- NULL = 모든 가게
  starts_at        TEXT, ends_at TEXT,
  total_limit      INTEGER, per_user_limit INTEGER NOT NULL DEFAULT 1,
  is_demo          INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
  active           INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  created_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_coupons (
  id         INTEGER PRIMARY KEY,
  coupon_id  INTEGER NOT NULL REFERENCES coupons(id),
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status     TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available','used','expired')),
  issued_at  TEXT NOT NULL,
  used_at    TEXT,
  order_id   INTEGER
);

-- ============================================================ 6. 주문
-- 상태 이름은 docs/04_payment_design.md 7-2 와 같다(한 벌). 허용되는 이동은 app.domain.order_state 에만 있다.
CREATE TABLE IF NOT EXISTS orders (
  id                  INTEGER PRIMARY KEY,
  public_id           TEXT NOT NULL UNIQUE,        -- 'ord_' + 무작위. API 의 주문 id
  user_id             INTEGER NOT NULL REFERENCES users(id),   -- 먹을 사람(한도는 이 사람 기준)
  placed_by_user_id   INTEGER NOT NULL REFERENCES users(id),   -- 주문을 넣은 사람(본인 또는 보호자 대리)
  ordered_by          TEXT NOT NULL CHECK (ordered_by IN ('self','guardian')),
  family_id           INTEGER REFERENCES families(id),
  payer_user_id       INTEGER REFERENCES users(id),            -- 결제 책임자(본인 또는 보호자). 아동은 될 수 없다
  restaurant_id       INTEGER NOT NULL REFERENCES restaurants(id),
  fulfillment         TEXT NOT NULL CHECK (fulfillment IN ('delivery','pickup')),
  status              TEXT NOT NULL CHECK (status IN (
                        'awaiting_approval','awaiting_payment','paid','accepted','cooking','ready',
                        'delivering','delivered','picked_up',
                        'approval_rejected','approval_expired','payment_failed','canceled','store_rejected')),
  status_changed_at   TEXT NOT NULL,
  items_amount        INTEGER NOT NULL CHECK (items_amount >= 0),
  delivery_fee        INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
  discount_amount     INTEGER NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
  total_amount        INTEGER NOT NULL CHECK (total_amount >= 0),
  user_coupon_id      INTEGER REFERENCES user_coupons(id),
  address_id          INTEGER REFERENCES addresses(id),
  address_snapshot    TEXT,                        -- 주문 때의 주소 글자(주소를 고쳐도 주문 기록은 그대로)
  request_note        TEXT,
  snapshot_hash       TEXT NOT NULL,               -- 주문 내용(항목·수량·옵션·금액) 해시. 승인·결제가 이것과 대조한다
  idempotency_key     TEXT,
  via                 TEXT NOT NULL DEFAULT 'app' CHECK (via IN ('app','voice')),
  is_test             INTEGER NOT NULL DEFAULT 1 CHECK (is_test = 1),   -- 실주문·실배달 경로 없음
  est_prep_minutes    INTEGER,                     -- 음식점이 넣은 예상 조리 시간
  est_ready_at        TEXT,
  est_arrival_at      TEXT,
  cancel_reason_code  TEXT,
  cancel_reason_text  TEXT,
  canceled_by_user_id INTEGER REFERENCES users(id),
  canceled_at         TEXT,
  refund_pending      INTEGER NOT NULL DEFAULT 0 CHECK (refund_pending IN (0,1)),
  -- 접수 뒤에는 주문한 쪽이 바로 취소하지 못하고 '취소 요청'을 보낸다(D16). 음식점 또는 운영자가 승인·거절한다.
  cancel_request_status      TEXT CHECK (cancel_request_status IN ('pending','approved','rejected')),
  cancel_requested_at        TEXT,
  cancel_requested_by_user_id INTEGER REFERENCES users(id),
  cancel_request_reason      TEXT,
  cancel_request_resolved_at TEXT,
  cancel_request_resolved_by_user_id INTEGER REFERENCES users(id),
  acknowledged_at     TEXT,                        -- 받는 사람의 "확인했어요"
  reorder_of_order_id INTEGER REFERENCES orders(id),
  legacy_ref          TEXT UNIQUE,                 -- 옛 데이터 가져오기 열쇠('v5:<id>')
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  CHECK (total_amount = items_amount + delivery_fee - discount_amount)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_orders_idem ON orders(placed_by_user_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_orders_restaurant ON orders(restaurant_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_orders_family ON orders(family_id, created_at);

CREATE TABLE IF NOT EXISTS order_items (
  id             INTEGER PRIMARY KEY,
  order_id       INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  menu_id        INTEGER REFERENCES menus(id),
  menu_name      TEXT NOT NULL,                    -- 주문 때의 이름·가격을 그대로 남긴다
  food_category  TEXT,
  unit_price     INTEGER NOT NULL CHECK (unit_price >= 0),
  quantity       INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 20),
  options_json   TEXT NOT NULL DEFAULT '[]',       -- [{"group": "밥 양", "name": "많이", "price_delta": 1000}]
  options_amount INTEGER NOT NULL DEFAULT 0,       -- 1개당 옵션 값 합
  line_amount    INTEGER NOT NULL CHECK (line_amount >= 0)   -- (unit_price + options_amount) * quantity
);
CREATE INDEX IF NOT EXISTS ix_order_items_order ON order_items(order_id);

-- 상태 변경 기록(누가·언제·무엇을). 상태를 바꾸는 코드는 app.services.order_status.transition 하나뿐이다.
CREATE TABLE IF NOT EXISTS order_status_history (
  id            INTEGER PRIMARY KEY,
  order_id      INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  from_status   TEXT,                              -- 처음 만들 때는 NULL
  to_status     TEXT NOT NULL,
  actor_type    TEXT NOT NULL CHECK (actor_type IN ('customer','guardian','merchant','admin','payment','delivery_adapter','demo_auto','system')),
  actor_user_id INTEGER REFERENCES users(id),
  reason_code   TEXT,
  note          TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_order_history ON order_status_history(order_id, id);

-- 주문이 만들어지지 못한 기록(한도 차단·품절·영업 종료·지역 밖 등). 운영자 화면의 "주문 실패 기록".
CREATE TABLE IF NOT EXISTS order_failures (
  id                INTEGER PRIMARY KEY,
  user_id           INTEGER REFERENCES users(id),
  placed_by_user_id INTEGER REFERENCES users(id),
  restaurant_id     INTEGER REFERENCES restaurants(id),
  reason_code       TEXT NOT NULL,                 -- API 오류 코드와 같은 값
  amount            INTEGER,
  detail_json       TEXT NOT NULL DEFAULT '{}',    -- 개인정보를 넣지 않는다(메뉴 id·수량 정도)
  via               TEXT NOT NULL DEFAULT 'app',
  created_at        TEXT NOT NULL
);

-- ============================================================ 7. 한도·승인·결제 (구현 소유: payment-engineer, D13)
-- 아래 표는 docs/04_payment_design.md 6절을 반영했다. 모의 PG 의 "PG 쪽 장부"(mock_pg_*)는 payment-engineer 가
-- 자기 마이그레이션(200번대)으로 추가한다.

-- 보호자가 구성원별로 정하는 결제 조건(원문 8.1). 가족 구성원(어르신·아동)에게만 적용된다 — 일반 사용자는 본인이 결제하고 가족 한도가 없다(D21).
-- 결제 일시 중지·주문 가능 시간 밖·허용 범위 밖은 승인 요청 없이 차단하고, 금액 한도 초과만 over_limit_action 을 따른다(D17).
CREATE TABLE IF NOT EXISTS spending_limits (
  member_user_id             INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  family_id                  INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  per_order_max              INTEGER CHECK (per_order_max >= 0),   -- NULL = 한도 없음
  daily_max                  INTEGER CHECK (daily_max >= 0),
  weekly_max                 INTEGER CHECK (weekly_max >= 0),
  monthly_max                INTEGER CHECK (monthly_max >= 0),
  approval_threshold         INTEGER CHECK (approval_threshold >= 0),  -- 이 금액 이상이면 보호자 승인
  always_require_approval    INTEGER NOT NULL DEFAULT 0 CHECK (always_require_approval IN (0,1)),  -- 미취학은 서버가 항상 1 로 본다
  auto_approve_within_limits INTEGER NOT NULL DEFAULT 0 CHECK (auto_approve_within_limits IN (0,1)),  -- 저학년 "조건 안 자동 승인"(기본 꺼짐)
  over_limit_action          TEXT NOT NULL DEFAULT 'request_approval' CHECK (over_limit_action IN ('block','request_approval')),  -- D17: 기본은 승인 요청
  allowed_hours_json         TEXT,                 -- NULL = 언제나. [{"days":[0,1,2,3,4],"start":"11:00","end":"20:00"}] (KST, 0=월)
  restaurants_mode           TEXT NOT NULL DEFAULT 'all' CHECK (restaurants_mode IN ('all','allowlist')),
  menus_mode                 TEXT NOT NULL DEFAULT 'all' CHECK (menus_mode IN ('all','allowlist')),
  paused                     INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1)),   -- 결제 일시 중지
  payment_revoked_at         TEXT,                 -- 결제 권한 해제
  approval_ttl_min           INTEGER NOT NULL DEFAULT 15,
  re_request_wait_min        INTEGER NOT NULL DEFAULT 0,
  week_start                 INTEGER NOT NULL DEFAULT 0 CHECK (week_start BETWEEN 0 AND 6),  -- 0 = 월요일
  set_by_user_id             INTEGER NOT NULL REFERENCES users(id),
  created_at                 TEXT NOT NULL,
  updated_at                 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS limit_allowed_restaurants (
  member_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  restaurant_id  INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  PRIMARY KEY (member_user_id, restaurant_id)
);
CREATE TABLE IF NOT EXISTS limit_allowed_menus (   -- 아동 화면의 "허용 음식" 목록이기도 하다
  member_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  menu_id        INTEGER NOT NULL REFERENCES menus(id) ON DELETE CASCADE,
  sort_order     INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (member_user_id, menu_id)
);

-- 한도 예약: 주문 1건에 1줄. 예약한 순간부터 한도에서 차감된 것으로 센다.
CREATE TABLE IF NOT EXISTS limit_reservations (
  id                  INTEGER PRIMARY KEY,
  order_id            INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  member_user_id      INTEGER NOT NULL REFERENCES users(id),
  amount              INTEGER NOT NULL CHECK (amount > 0),
  refunded_amount     INTEGER NOT NULL DEFAULT 0 CHECK (refunded_amount BETWEEN 0 AND amount),
  status              TEXT NOT NULL CHECK (status IN ('held','captured','released')),
  over_limit_approved INTEGER NOT NULL DEFAULT 0 CHECK (over_limit_approved IN (0,1)),
  counted_at          TEXT NOT NULL,               -- 한도 기간 계산 기준(주문 요청 시각)
  expires_at          TEXT NOT NULL,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_limit_res_member ON limit_reservations(member_user_id, status, counted_at);

-- 보호자 승인 요청(원문 8.2). 주문당 대기 중 요청은 1건.
CREATE TABLE IF NOT EXISTS approval_requests (
  id                   INTEGER PRIMARY KEY,
  public_id            TEXT NOT NULL UNIQUE,       -- 'apr_' + 무작위
  order_id             INTEGER NOT NULL REFERENCES orders(id),
  family_id            INTEGER NOT NULL REFERENCES families(id),
  requester_user_id    INTEGER NOT NULL REFERENCES users(id),
  reasons_json         TEXT NOT NULL,              -- ["child_always","threshold","over_limit","payment_request"] 중 해당하는 것
  amount               INTEGER NOT NULL CHECK (amount > 0),
  order_snapshot_hash  TEXT NOT NULL,              -- 승인 때 주문 내용이 그대로인지 대조. 다르면 superseded 후 재승인
  status               TEXT NOT NULL CHECK (status IN ('pending','approved','rejected','expired','superseded','canceled')),
  responded_by_user_id INTEGER REFERENCES users(id),
  responded_at         TEXT,
  reject_reason_code   TEXT,                       -- 선택형 사유(아동에게는 쉬운 문구로)
  expires_at           TEXT NOT NULL,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_approval_one_pending ON approval_requests(order_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS ix_approval_family ON approval_requests(family_id, status);

-- 결제: 주문 1건에 여러 번 시도할 수 있지만 진행 중인 것은 1건뿐.
CREATE TABLE IF NOT EXISTS payments (
  id                   INTEGER PRIMARY KEY,
  public_id            TEXT NOT NULL UNIQUE,       -- 'pay_' + 무작위
  order_id             INTEGER NOT NULL REFERENCES orders(id),
  attempt_no           INTEGER NOT NULL,
  provider             TEXT NOT NULL CHECK (provider IN ('mock','toss_test')),
  is_test              INTEGER NOT NULL DEFAULT 1 CHECK (is_test = 1),   -- 실결제 구현 없음
  mode                 TEXT NOT NULL CHECK (mode IN ('guardian_present','stored_method')),
  payer_user_id        INTEGER NOT NULL REFERENCES users(id),
  pg_order_id          TEXT NOT NULL UNIQUE,       -- PG 에 보내는 주문번호(시도마다 새로)
  provider_payment_key TEXT UNIQUE,
  amount               INTEGER NOT NULL CHECK (amount > 0),
  refunded_amount      INTEGER NOT NULL DEFAULT 0 CHECK (refunded_amount BETWEEN 0 AND amount),
  status               TEXT NOT NULL CHECK (status IN
                         ('pending','confirming','unknown','paid','partial_refunded','refunded','failed','expired','canceled')),
  order_snapshot_hash  TEXT NOT NULL,
  confirm_idem_key     TEXT NOT NULL,
  method_label         TEXT,                       -- '카드' 같은 표시용 글자만
  failure_kind         TEXT,
  failure_code         TEXT,
  expires_at           TEXT NOT NULL,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL,
  paid_at              TEXT,
  UNIQUE (order_id, attempt_no)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_one_active ON payments(order_id)
  WHERE status IN ('pending','confirming','unknown','paid','partial_refunded');

CREATE TABLE IF NOT EXISTS refunds (
  id                       INTEGER PRIMARY KEY,
  public_id                TEXT NOT NULL UNIQUE,   -- 'rfd_' + 무작위
  payment_id               INTEGER NOT NULL REFERENCES payments(id),
  amount                   INTEGER NOT NULL CHECK (amount > 0),
  reason                   TEXT NOT NULL,
  requested_by_user_id     INTEGER REFERENCES users(id),   -- 시스템 자동 환불이면 NULL
  status                   TEXT NOT NULL CHECK (status IN ('processing','unknown','done','failed')),
  idem_key                 TEXT NOT NULL UNIQUE,
  provider_transaction_key TEXT,
  failure_code             TEXT,
  created_at               TEXT NOT NULL,
  done_at                  TEXT
);

-- 웹훅: 본문은 저장하지 않는다(해시와 필요한 값만). 같은 이벤트는 한 번만 들어간다.
CREATE TABLE IF NOT EXISTS payment_webhook_events (
  id                   INTEGER PRIMARY KEY,
  provider             TEXT NOT NULL,
  dedup_key            TEXT NOT NULL,
  event_type           TEXT NOT NULL,
  provider_payment_key TEXT,
  pg_order_id          TEXT,
  transmission_id      TEXT,
  transmission_time    TEXT,
  retried_count        INTEGER,
  body_sha256          TEXT NOT NULL,
  status               TEXT NOT NULL CHECK (status IN ('received','processed','ignored','error')),
  error                TEXT,
  received_at          TEXT NOT NULL,
  processed_at         TEXT,
  UNIQUE (provider, dedup_key)
);

-- 우리 API 의 멱등키(Idempotency-Key 헤더). app.core.idempotency 가 쓴다.
CREATE TABLE IF NOT EXISTS api_idempotency (
  user_id         INTEGER NOT NULL,
  endpoint        TEXT NOT NULL,
  idem_key        TEXT NOT NULL,
  request_hash    TEXT NOT NULL,
  state           TEXT NOT NULL CHECK (state IN ('in_progress','done')),
  response_status INTEGER,
  response_body   TEXT,
  created_at      TEXT NOT NULL,
  PRIMARY KEY (user_id, endpoint, idem_key)
);

-- 무인 결제 동의(mock 테스트 결제수단용. 카드 정보 없음)
CREATE TABLE IF NOT EXISTS stored_method_consents (
  id                   INTEGER PRIMARY KEY,
  guardian_user_id     INTEGER NOT NULL REFERENCES users(id),
  member_user_id       INTEGER NOT NULL REFERENCES users(id),
  provider             TEXT NOT NULL,
  method_token         TEXT NOT NULL,              -- 'mock_pm_ok' 같은 테스트 토큰
  consent_text_version TEXT NOT NULL,
  consented_at         TEXT NOT NULL,
  revoked_at           TEXT
);

-- ============================================================ 8. 배달 (구현 소유: delivery-integration-engineer)
CREATE TABLE IF NOT EXISTS deliveries (
  id           INTEGER PRIMARY KEY,
  order_id     INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  adapter      TEXT NOT NULL,                      -- 'test'(테스트 배달 어댑터) | 'restaurant_self'(가게 직접 배달)
  is_test      INTEGER NOT NULL DEFAULT 1 CHECK (is_test IN (0,1)),
  external_ref TEXT,
  status       TEXT NOT NULL CHECK (status IN ('requested','assigned','picked_up','delivered','failed','canceled')),
  eta_at       TEXT,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);
-- 어댑터 호출 기록(기존 platform_calls). 연결 오류도 여기 남는다.
CREATE TABLE IF NOT EXISTS delivery_adapter_calls (
  id            INTEGER PRIMARY KEY,
  adapter       TEXT NOT NULL,
  op            TEXT NOT NULL,
  order_id      INTEGER,
  request_json  TEXT,
  response_json TEXT,
  ok            INTEGER NOT NULL CHECK (ok IN (0,1)),
  error         TEXT,
  created_at    TEXT NOT NULL
);

-- ============================================================ 9. 개인화·메모리 (구현 소유: personalization-engineer, memory-curator)
-- 원문 10.1 의 개인화 정보를 "항목" 단위로 둔다. 항목마다 출처·만든 시각·고친 시각·확인 상태가 있다.
CREATE TABLE IF NOT EXISTS profile_items (
  id                   INTEGER PRIMARY KEY,
  user_id              INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind                 TEXT NOT NULL CHECK (kind IN (
                         'basic',              -- 기본 프로필(호칭, 함께 사는 사람 등)
                         'food_like','food_dislike',          -- 장기 음식 선호
                         'recent_preference',  -- 최근·일시 선호("오늘은 생선 말고") — expires_at 을 둔다
                         'category_pref','tag_pref','required_tag',
                         'restaurant_pref','price_pref','time_pattern',
                         'allergy','health_condition','dietary_restriction',   -- 민감 항목(is_sensitive=1)
                         'voice_pref',         -- 안내 속도·설명 수준 등 음성 선호
                         'note')),             -- 대화 메모리(노트)
  key                  TEXT NOT NULL DEFAULT '',   -- 종류 안에서의 이름(예: allergy 의 '새우', health_condition 의 'hypertension')
  value_json           TEXT NOT NULL DEFAULT 'null',
  source               TEXT NOT NULL CHECK (source IN ('self_stated','guardian_entered','expert_entered','behavior','llm_inferred','import_legacy')),
  confirm_status       TEXT NOT NULL CHECK (confirm_status IN ('confirmed','unconfirmed','pending_confirmation','self_corrected','retracted','superseded')),
  is_sensitive         INTEGER NOT NULL DEFAULT 0 CHECK (is_sensitive IN (0,1)),
  evidence_json        TEXT,                       -- 근거(발화 요약, 주문 id 등). 대화 전문은 넣지 않는다
  superseded_by_id     INTEGER REFERENCES profile_items(id),
  expires_at           TEXT,
  created_by_user_id   INTEGER REFERENCES users(id),
  confirmed_by_user_id INTEGER REFERENCES users(id),
  confirmed_at         TEXT,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL,
  deleted_at           TEXT,
  -- 건강·알레르기 항목은 LLM 추정만으로 확정될 수 없다(원문 10.4)
  CHECK (NOT (is_sensitive = 1 AND source = 'llm_inferred' AND confirm_status = 'confirmed')),
  CHECK ((kind IN ('allergy','health_condition','dietary_restriction')) = (is_sensitive = 1))
);
CREATE INDEX IF NOT EXISTS ix_profile_items_user ON profile_items(user_id, kind, deleted_at);

CREATE TABLE IF NOT EXISTS profile_item_history (
  id            INTEGER PRIMARY KEY,
  item_id       INTEGER NOT NULL,
  user_id       INTEGER NOT NULL,
  action        TEXT NOT NULL CHECK (action IN ('create','update','confirm','retract','supersede','delete')),
  before_json   TEXT,
  after_json    TEXT,
  actor_type    TEXT NOT NULL CHECK (actor_type IN ('self','guardian','expert','llm','system')),
  actor_user_id INTEGER REFERENCES users(id),
  created_at    TEXT NOT NULL
);

-- 두 단계 확인(준비 → 확인 → 실행)의 확인 번호. 음성 주문·취소·설정 변경이 쓴다. 한 번만, 짧게, 내용에 묶인다.
CREATE TABLE IF NOT EXISTS action_confirmations (
  id           INTEGER PRIMARY KEY,
  token_hash   TEXT NOT NULL UNIQUE,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind         TEXT NOT NULL,                      -- order / cancel / settings_change / approval_response / profile_change
  payload_json TEXT NOT NULL,
  state_hash   TEXT NOT NULL,                      -- 준비 때의 상태(장바구니·설정). 실행 때 다르면 거절
  via          TEXT NOT NULL DEFAULT 'voice' CHECK (via IN ('voice','app')),
  expires_at   TEXT NOT NULL,
  used_at      TEXT,
  created_at   TEXT NOT NULL
);

-- 추천 기록: 어떤 요소·가중치로 어떤 순위가 나왔는지(원문 10.3).
CREATE TABLE IF NOT EXISTS recommendation_logs (
  id                   INTEGER PRIMARY KEY,
  user_id              INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  requested_by_user_id INTEGER REFERENCES users(id),
  algorithm_version    TEXT NOT NULL,
  weights_json         TEXT NOT NULL,              -- 점수 요소별 가중치
  stages_json          TEXT NOT NULL,              -- 8단계마다 남은 후보 수·제외 이유 집계
  candidates_json      TEXT NOT NULL,              -- 후보별 점수 요소
  result_menu_ids_json TEXT NOT NULL,
  via                  TEXT NOT NULL DEFAULT 'app',
  created_at           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recommendation_feedback (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  menu_id    INTEGER NOT NULL REFERENCES menus(id),
  log_id     INTEGER REFERENCES recommendation_logs(id),
  action     TEXT NOT NULL CHECK (action IN ('shown','selected','rejected','ordered','canceled')),
  created_at TEXT NOT NULL
);

-- ============================================================ 10. 개인정보 (구현 소유: privacy-security-engineer)
CREATE TABLE IF NOT EXISTS consents (
  id               INTEGER PRIMARY KEY,
  user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- 누구의 정보에 대한 동의인지
  kind             TEXT NOT NULL CHECK (kind IN ('terms','privacy','health_info','family_link','voice_llm','stored_method','child_guardian')),
                                                   -- 광고(marketing) 종류는 일부러 없다(PR-03)
  version          TEXT NOT NULL,                  -- 동의한 문서 버전
  granted          INTEGER NOT NULL CHECK (granted IN (0,1)),
  given_by_user_id INTEGER NOT NULL REFERENCES users(id),   -- 본인 또는 법정대리인(아동)
  related_id       INTEGER,                        -- family_link 면 family_members.id
  created_at       TEXT NOT NULL,
  withdrawn_at     TEXT
);
CREATE INDEX IF NOT EXISTS ix_consents_user ON consents(user_id, kind);

-- 접근 기록: 다른 사람의 정보를 보거나 바꾼 일(보호자·운영자·음식점). 정보 주인이 볼 수 있다(PR-35).
CREATE TABLE IF NOT EXISTS access_log (
  id              INTEGER PRIMARY KEY,
  actor_user_id   INTEGER NOT NULL REFERENCES users(id),
  actor_role      TEXT NOT NULL,
  subject_user_id INTEGER NOT NULL REFERENCES users(id),
  scope           TEXT NOT NULL,                   -- orders / health / memory / spending / profile / account
  action          TEXT NOT NULL CHECK (action IN ('view','update','delete','export')),
  resource        TEXT,                            -- 예: 'orders.list', 'order:ord_xxx'
  via             TEXT NOT NULL DEFAULT 'app',
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_access_log_subject ON access_log(subject_user_id, id);

-- 열람·정정·삭제·처리정지 요청(접수일·기한·완료일. 기한 일수는 설정값 — PR-22)
CREATE TABLE IF NOT EXISTS privacy_requests (
  id                 INTEGER PRIMARY KEY,
  user_id            INTEGER NOT NULL REFERENCES users(id),
  kind               TEXT NOT NULL CHECK (kind IN ('access','correction','deletion','suspension','account_deletion')),
  detail             TEXT,
  status             TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received','in_progress','completed','rejected')),
  received_at        TEXT NOT NULL,
  due_at             TEXT NOT NULL,
  completed_at       TEXT,
  result_note        TEXT,
  handled_by_user_id INTEGER REFERENCES users(id)
);

-- 감사 기록: 로그인·가족 연결·설정 변경·권한 변경 같은 중요한 일. detail 에는 비밀값·주소·건강 정보 원문을 넣지 않는다(PR-34).
CREATE TABLE IF NOT EXISTS audit_log (
  id            INTEGER PRIMARY KEY,
  actor_user_id INTEGER,
  actor_type    TEXT NOT NULL DEFAULT 'user',      -- user / system / llm
  action        TEXT NOT NULL,                     -- 'auth.login', 'family.member.create', 'limits.update' …
  target_type   TEXT,
  target_id     TEXT,
  detail_json   TEXT NOT NULL DEFAULT '{}',
  ip_key        TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_action ON audit_log(action, id);

-- 서버 오류 기록(원문 7.4·14절). 메시지는 가린 뒤에 넣는다.
CREATE TABLE IF NOT EXISTS error_log (
  id         INTEGER PRIMARY KEY,
  request_id TEXT,
  method     TEXT,
  path       TEXT,
  status     INTEGER,
  error_type TEXT,
  message    TEXT,
  created_at TEXT NOT NULL
);

-- 운영 설정(운영자가 바꾸는 값). 줄이 없으면 app.core.runtime_settings 의 기본값을 쓴다.
CREATE TABLE IF NOT EXISTS app_settings (
  key                TEXT PRIMARY KEY,           -- candidate_public, merchant_accept_timeout_min, approval_ttl_min, payment_ttl_min …
  value_json         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  updated_by_user_id INTEGER REFERENCES users(id)
);

-- ============================================================ 11. 이벤트·알림 (D05 폴링)
-- 받는 사람마다 한 줄씩 쓴다. id 는 커밋 순서대로 커지므로 "after=<마지막 id>" 로 빠짐없이 이어 받는다.
CREATE TABLE IF NOT EXISTS events (
  id                      INTEGER PRIMARY KEY AUTOINCREMENT,
  recipient_user_id       INTEGER REFERENCES users(id) ON DELETE CASCADE,
  recipient_restaurant_id INTEGER REFERENCES restaurants(id) ON DELETE CASCADE,
  recipient_role          TEXT CHECK (recipient_role IN ('admin')),
  type                    TEXT NOT NULL,           -- 'order.status_changed' 등(계약 문서의 이벤트 표)
  payload_json            TEXT NOT NULL DEFAULT '{}',
  order_id                INTEGER,
  notify                  INTEGER NOT NULL DEFAULT 0 CHECK (notify IN (0,1)),   -- 1 = 알림함에 보인다
  title                   TEXT,
  body                    TEXT,
  read_at                 TEXT,
  created_at              TEXT NOT NULL,
  CHECK ((recipient_user_id IS NOT NULL) + (recipient_restaurant_id IS NOT NULL) + (recipient_role IS NOT NULL) = 1)
);
CREATE INDEX IF NOT EXISTS ix_events_user ON events(recipient_user_id, id);
CREATE INDEX IF NOT EXISTS ix_events_restaurant ON events(recipient_restaurant_id, id);
CREATE INDEX IF NOT EXISTS ix_events_role ON events(recipient_role, id);
