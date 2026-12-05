# T030 — 첫 화면·로그인·가입·일반 사용자·보호자 화면 (담당: frontend-engineer)
`web/index.html`(역할 선택·로그인·가입·초대 번호 입력·"데모로 둘러보기" — 계약 5절 demo-accounts/demo-login, 나란히 보기 `web/split.html` 도 여기서: 보호자/어르신/음식점을 iframe 으로),
`web/app/`(일반: 홈·주소·카테고리·검색·음식점 목록·상세·메뉴 옵션·장바구니·주문 확인·테스트 결제·주문 상태·내역·재주문·즐겨찾기·리뷰·문의·내 정보),
`web/guardian/`(보호자: 일반 탐색 전부(D28) + 가족 관리·초대 번호·구성원 유형·한도 설정·승인/거절·대신 주문·가족 주문 내역·지출·건강/알레르기 설정(확인 절차)·메모리 확인·도움 요청 알림·연결 해제).
candidate 가게는 "입점 준비 중", 메뉴마다 조사 출처·확인 날짜, 주문 버튼 없음(D26).
쓸 수 있는 파일: `web/index.html`, `web/split.html`, `web/app/`, `web/guardian/`, `web/manifest.webmanifest`, `web/sw.js`(PWA: 설치·오프라인 안내 화면), `tests/web/check_{app,guardian,index}.py`. 포트 8650.
