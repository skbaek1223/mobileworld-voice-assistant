-- 개인화 설정값과 조회용 색인 (T027, personalization-engineer)
-- 원문 10.2 "한 번의 행동으로 확정하지 않음" 의 반복 기준 등은 코드에 박지 않고 이 표에서 읽는다.
-- core/runtime_settings 는 backend-engineer 소유라 따로 둔다. 값을 바꾸려면 이 표의 줄을 고친다(운영자 화면 연결은 다음 단계).

CREATE TABLE IF NOT EXISTS personalization_settings (
  key        TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  note       TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO personalization_settings(key, value_json, note, updated_at) VALUES
  ('behavior_repeat_threshold', '3',  '같은 행동(주문·거절·취소)이 이 횟수 이상일 때만 행동 기반 선호로 반영한다', '2026-12-05T00:00:00.000Z'),
  ('behavior_window_days',      '30', '행동을 세는 기간(일)', '2026-12-05T00:00:00.000Z'),
  ('recent_preference_hours',   '24', '"오늘은 생선 말고" 같은 일시 선호가 유지되는 시간', '2026-12-05T00:00:00.000Z'),
  ('recent_order_days',         '3',  '최근 주문 감점(옛 규칙 RECENT_MS)과 같은 기간(일)', '2026-12-05T00:00:00.000Z');

CREATE INDEX IF NOT EXISTS ix_profile_items_user_kind ON profile_items(user_id, kind, deleted_at);
CREATE INDEX IF NOT EXISTS ix_profile_item_history_item ON profile_item_history(item_id);
CREATE INDEX IF NOT EXISTS ix_reco_feedback_user ON recommendation_feedback(user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_reco_logs_user ON recommendation_logs(user_id, id);
