# T025 — 한도·보호자 승인·결제·환불·웹훅 (담당: payment-engineer)
계약 **13절, 14절, 3.1 접점 함수** 전부 + `docs/04_payment_design.md`. 결정 D12(옛 토스 키 금지, mock PG 기본, toss_test 는 test_ 키 환경 변수 있을 때만·live_ 키면 시작 거부), D13(이 도메인 소유), D17(초과=승인 요청, 일시중지·시간 밖·허용 범위 밖은 차단, 미취학 항상 승인), D18(유효 15분, 주 시작 월 0시 KST, 환불은 주문일 한도 복원), D20 은 D27로 대체(공유 끄기 없음), D21(일반 사용자 본인 결제).
한도 예약·확정·해제는 트랜잭션 안에서, 동시 주문 테스트(스레드 2개) 필수. 멱등키, 주문당 진행 중 결제 1건, 웹훅 서명·중복 처리, 금액 위변조 거부. 카드번호 저장 금지.
**접점 함수(계약 3.1)를 가장 먼저 만들어라** — T022(주문)가 동시에 이것을 부른다.
쓸 수 있는 파일: `backend/app/routers/{limits,approvals,payments,webhooks}.py`, `backend/app/services/{limits,approvals,payments}.py`, `backend/app/services/pg/`, `backend/app/db/migrations/040_*.sql`, `tests/api/test_{limits,approvals,payments}*.py`. 포트 8644.
