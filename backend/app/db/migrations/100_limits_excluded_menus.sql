-- 구성원별 '빼는 메뉴'(D31, T036 backend-engineer)
-- 보호자가 어르신·아이마다 허용 메뉴(limit_allowed_menus, menus_mode='allowlist') 또는 빼는 메뉴(이 표)를 정한다.
-- 빼는 메뉴는 menus_mode 와 상관없이 항상 막힌다(허용 목록에 있어도 빠진다). 기존 데이터는 바뀌지 않는다(새 표만 만든다).
CREATE TABLE IF NOT EXISTS limit_excluded_menus (
  member_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  menu_id        INTEGER NOT NULL REFERENCES menus(id) ON DELETE CASCADE,
  created_at     TEXT NOT NULL,
  PRIMARY KEY (member_user_id, menu_id)
);
