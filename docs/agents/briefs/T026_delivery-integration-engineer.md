# T026 — 테스트 배달 어댑터 (담당: delivery-integration-engineer)
계약 **15절** 전부. 실제 배달대행 API 접근 권한이 없으므로 `DeliveryAdapter` 인터페이스 + `test` 어댑터(화면·응답에 "테스트 배달"). 조리 완료 → 배달 요청 → 배차 → 픽업 → 도착을 운영자/음식점 버튼 또는
데모 자동 진행 스위치(demo 가게에서만, 화면 표시)로 진행. 상태는 `app.services.order_status` 로만 바꾼다. 연결 오류·배달 불가 지역 처리. 실제 배송이 진행 중이라고 표시하지 않는다.
쓸 수 있는 파일: `backend/app/routers/delivery.py`, `backend/app/services/delivery*.py`, `backend/app/db/migrations/050_*.sql`, `tests/api/test_delivery*.py`. 포트 8645.
