-- 운영자 기능(T023, backend-engineer) — 운영자가 한 일 가운데 "나중에 점검해야 하는 것"의 기록 표 2개.
-- 다른 도메인 표는 고치지 않는다(읽기만). 감사 기록(audit_log)에도 같은 일이 한 줄씩 남는다.

-- 음식점 상태 변경 기록(FR-078: 실제로 연락·계약하지 않은 음식점을 contacted·partner 로 바꾸지 않았는지 점검하는 근거).
CREATE TABLE IF NOT EXISTS restaurant_status_changes (
  id                 INTEGER PRIMARY KEY,
  restaurant_id      INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
  from_status        TEXT,
  to_status          TEXT NOT NULL,
  from_approved      INTEGER,
  to_approved        INTEGER,
  evidence_note      TEXT,                         -- 제휴·연락 근거 메모(partner 로 바꿀 때 필수)
  application_id     INTEGER REFERENCES merchant_applications(id),   -- 입점 신청 승인으로 바뀐 경우
  changed_by_user_id INTEGER REFERENCES users(id),
  created_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_restaurant_status_changes ON restaurant_status_changes(restaurant_id, id);

-- 계정 정지·복구 기록(FR-079). 정지 중에는 users.status = 'suspended' 이고 세션이 모두 끝난다.
CREATE TABLE IF NOT EXISTS user_suspensions (
  id                   INTEGER PRIMARY KEY,
  user_id              INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  reason               TEXT NOT NULL,
  suspended_by_user_id INTEGER REFERENCES users(id),
  suspended_at         TEXT NOT NULL,
  restore_reason       TEXT,
  restored_by_user_id  INTEGER REFERENCES users(id),
  restored_at          TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_user_suspensions_open ON user_suspensions(user_id) WHERE restored_at IS NULL;
