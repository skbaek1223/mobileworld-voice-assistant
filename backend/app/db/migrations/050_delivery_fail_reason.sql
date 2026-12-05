-- T026 배달(delivery-integration-engineer): 배달 실패 이유와 요청 횟수.
-- fail_reason: connection_error(어댑터 연결 오류) / out_of_service_area(배달 불가 지역) / courier_failed(배달 실패로 표시)
ALTER TABLE deliveries ADD COLUMN fail_reason TEXT;
ALTER TABLE deliveries ADD COLUMN attempts INTEGER NOT NULL DEFAULT 1;
CREATE INDEX IF NOT EXISTS ix_delivery_calls_ok ON delivery_adapter_calls(ok, id);
CREATE INDEX IF NOT EXISTS ix_deliveries_status ON deliveries(status);
