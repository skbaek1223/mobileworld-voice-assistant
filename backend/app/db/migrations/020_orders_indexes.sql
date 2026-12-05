-- T022 (backend-engineer): 장바구니·쿠폰·문의·아동 요청 조회용 색인. 표 구조는 바꾸지 않는다.
CREATE INDEX IF NOT EXISTS ix_cart_items_cart ON cart_items(cart_id);
CREATE INDEX IF NOT EXISTS ix_user_coupons_user ON user_coupons(user_id, status);
CREATE INDEX IF NOT EXISTS ix_inquiries_user ON inquiries(user_id, id);
CREATE INDEX IF NOT EXISTS ix_inquiry_messages_inquiry ON inquiry_messages(inquiry_id, id);
CREATE INDEX IF NOT EXISTS ix_order_failures_created ON order_failures(created_at);
