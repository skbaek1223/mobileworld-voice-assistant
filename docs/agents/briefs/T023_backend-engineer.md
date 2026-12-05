# T023 — 서비스 운영자(관리자) 기능 (담당: backend-engineer)
계약 **19절** 전부: 입점 신청 승인·거절, 음식점·메뉴 정보 검증 표시, 사용자·가족 계정 관리(정지), 주문·결제 현황, 장애·주문 실패 기록, 고객 문의 관리, 개인정보 접근 기록 조회,
이용 지표, 음식점별 주문량·매출 통계, 운영 설정(candidate_public 등). 관리자 권한은 일반·음식점과 완전히 분리(admin 만).
다른 도메인 테이블은 읽기만(스키마는 이미 있음). 쓸 수 있는 파일: `backend/app/routers/admin*.py`, `backend/app/services/admin*.py`, `backend/app/db/migrations/090_*.sql`, `tests/api/test_admin*.py`. 포트 8642.
