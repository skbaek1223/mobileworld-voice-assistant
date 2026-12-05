-- T037 (backend-engineer, 결정 D32): 별점 0개 허용 + "별점 주기" 알림 기록.
-- 1) reviews.rating 의 허용 범위를 1~5 → 0~5 로 넓힌다. SQLite 는 CHECK 를 ALTER 로 못 바꾸므로 표를 새로 만들어 옮긴다.
--    기존 줄은 그대로(id 포함) 옮긴다 — 1~5 인 값은 새 범위에도 맞는다. reviews 를 가리키는 다른 표는 없다.
CREATE TABLE reviews_v110 (
  id                  INTEGER PRIMARY KEY,
  order_id            INTEGER NOT NULL UNIQUE,
  restaurant_id       INTEGER NOT NULL REFERENCES restaurants(id),
  user_id             INTEGER NOT NULL REFERENCES users(id),
  rating              INTEGER NOT NULL CHECK (rating BETWEEN 0 AND 5),
  body                TEXT,
  is_demo             INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
  status              TEXT NOT NULL DEFAULT 'visible' CHECK (status IN ('visible','hidden','deleted')),
  merchant_reply      TEXT,
  merchant_replied_at TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
INSERT INTO reviews_v110(id, order_id, restaurant_id, user_id, rating, body, is_demo, status, merchant_reply, merchant_replied_at, created_at, updated_at)
  SELECT id, order_id, restaurant_id, user_id, rating, body, is_demo, status, merchant_reply, merchant_replied_at, created_at, updated_at FROM reviews;
DROP TABLE reviews;
ALTER TABLE reviews_v110 RENAME TO reviews;
CREATE INDEX IF NOT EXISTS ix_reviews_restaurant ON reviews(restaurant_id, status);
CREATE INDEX IF NOT EXISTS ix_reviews_user ON reviews(user_id, status);

-- 2) 별점 주기 알림(review.prompt)을 보낸 기록. 주문 1건에 1번만 보낸다(order_id 가 열쇠).
CREATE TABLE IF NOT EXISTS review_prompts (
  order_id   INTEGER PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- 받은 사람 = 그 주문을 먹은 사람(orders.user_id)
  event_id   INTEGER,
  sent_at    TEXT NOT NULL
);

-- 메뉴별 별점 계산(order_items → reviews)용
CREATE INDEX IF NOT EXISTS ix_order_items_menu ON order_items(menu_id);
