-- 같은 메뉴 여러 개 주문 시 보호자 승인(D34, T039 backend-engineer)
-- 구성원별 기준 개수. 이번 주문 수량 + 최근 60분 안 그 구성원 주문(취소·실패·거절·만료 제외)의 같은 메뉴 수량이
-- 이 값 이상이면 승인 사유 'same_item_qty'. NULL = 끄기. 기존 행은 기본값 3 으로 채워진다(다른 열은 그대로).
ALTER TABLE spending_limits ADD COLUMN same_item_qty_threshold INTEGER DEFAULT 3
  CHECK (same_item_qty_threshold IS NULL OR same_item_qty_threshold BETWEEN 2 AND 20);
