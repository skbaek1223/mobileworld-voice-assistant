# T042 — 고령자 홈: 추천 3개를 한 화면에 (담당: frontend-engineer)
결정 **D36**. 먼저 `CLAUDE.md`, `_common.md`, `_web_common.md`, `docs/05_accessibility_requirements.md`, `legacy/voice/docs/webapp-ui.md`(특히 60~80행의 3줄 레이아웃).
1. `web/senior/` 홈(추천 카드)과 '다른 메뉴 보기' 페이지: 메뉴를 줄형(왼쪽 큰 사진 약 96px, 이름 28px 안팎, 가격, 오른쪽 화살표)으로, 3개가 390×844 에서 스크롤 없이 보이게. 상단 바·제목·3줄·[도움 요청][말하기] 가 첫 화면 안. '이전 주문 내역 볼 수 있어요' 같은 배너는 줄이거나 아래로. 추천 이유('좋아하시는 국·찌개')는 한 줄로.
2. 360×640 에서도 3줄이 모두 보이거나 최소한 3번째 줄 이름까지 보이는지 확인·보고(A10).
3. 글자 하한·터치 60px·대비(05 문서)와 기존 기능(설정, 다른 메뉴, 최근 먹은 것, 도움 요청, 말하기, 주문 흐름) 유지. 확인 화면도 주문하기 버튼이 첫 화면에 있는지 확인.
4. `tests/web/check_senior.py` 에 '홈에서 3개 메뉴 줄과 도움 요청·말하기의 bottom ≤ 844(390×844)' 자동 검사 추가·통과. 캡처 `docs/06_design_captures/v6_d36_senior_home.png`(390×844, 전체 페이지 아님), `v6_d36_senior_home_360.png`(360×640).
쓸 수 있는 파일: `web/senior/` 만, `tests/web/check_senior.py`, 캡처. web/app·guardian·child·shared 는 T040 이 고치는 중이라 건드리지 않는다(공통 CSS 가 필요하면 senior.css 안에서). 서버 파일 금지. 포트 8668.
