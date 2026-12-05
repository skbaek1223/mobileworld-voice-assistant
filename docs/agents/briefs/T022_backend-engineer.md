# T022 — 장바구니·주문·아동 요청·쿠폰·고객 문의 (담당: backend-engineer)
계약 **11절** 전부 + 3.1 접점 호출. 주문 생성은 한 트랜잭션(BEGIN IMMEDIATE)에서: 장바구니 검증(주문 가능 가게·품절·영업·서비스 지역·알레르기 차단) → 금액 계산(domain/money.py) →
payment 쪽 접점 함수(계약 3.1, payment-engineer 가 동시에 구현 중인 `app.services.payments`/`limits`)로 한도 검사·예약·승인 요청/결제 → 상태 기록·이벤트.
`POST /api/cart/quick`(어르신 추천 한 번 누르기), 아동 "먹고 싶어요" 요청 → 보호자 승인. 멱등키 필수. 취소 규칙 D16.
payment 함수가 아직 없으면 import 를 함수 안에서 하고, 테스트는 conftest 공장으로 결제 상태를 만들어 검증한다. **동시 주문 2개가 한도를 넘지 못하는 테스트**는 payment 와 합쳐진 뒤 QA 가 다시 돈다.
쓸 수 있는 파일: `backend/app/routers/{cart,orders,child_requests,coupons,inquiries}.py`, `backend/app/services/{cart,orders,child_requests,coupons,inquiries}.py`, `backend/app/db/migrations/020_*.sql`, `tests/api/test_{cart,orders,child_requests,coupons,inquiries}.py`. 포트 8641.
