# T021 — 주소·서비스 지역, 음식점·메뉴·검색·즐겨찾기·리뷰 (담당: backend-engineer)
계약 **9절, 10절** 전부 구현. candidate 공개(D26: 메뉴마다 source·price_note), `candidate_public` 설정, 정렬·필터, 리뷰는 배달 완료 주문만·데모 리뷰 표시, 평점 없으면 null.
D28: 고령자·아동 세션은 음식점 목록·검색이 필요 없으므로 계약대로 권한 처리.
쓸 수 있는 파일: `backend/app/routers/{addresses,catalog,favorites,reviews}.py`, `backend/app/services/{addresses,catalog,favorites,reviews}.py`, `backend/app/db/migrations/010_*.sql`, `tests/api/test_{addresses,catalog,favorites,reviews}.py`. 포트 8640.
