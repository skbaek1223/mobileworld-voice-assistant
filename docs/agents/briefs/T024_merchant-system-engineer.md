# T024 — 음식점 관리자 시스템 (담당: merchant-system-engineer)
계약 **12절** 전부: 입점 신청(계정 생성), 음식점 정보·영업시간·일시 중지, 메뉴·옵션 등록·수정·삭제·품절, 신규 주문 확인(폴링 이벤트), 접수(예상 조리 시간)·거절, 조리 시작·조리 완료,
주문 내역, 판매·정산 내역(수수료 정책 미정 → 테스트 결제 기준 집계만, C07), 고객 문의 확인. 상태 변경은 반드시 `app.services.order_status` 를 통해(사용자·보호자 화면에 이벤트로 반영).
미접수 5분 자동 취소(D22)는 core/jobs 방식을 따라 구현. 다른 가게 주문은 404. 쓸 수 있는 파일: `backend/app/routers/merchant*.py`, `backend/app/services/merchant*.py`, `backend/app/db/migrations/030_*.sql`, `tests/api/test_merchant*.py`. 포트 8643.
