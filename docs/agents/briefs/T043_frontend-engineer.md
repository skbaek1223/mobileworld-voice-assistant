# T043 — 나란히 보기 2분할 · 시작 화면 '혼자 주문하기' → '가게 사장님' (담당: frontend-engineer)
결정 **D37** (decision_log.md). 먼저 `CLAUDE.md`, `_common.md`, `_web_common.md`.
1. `web/split.html`: 화면을 **세로로 둘로 나눈다. 왼쪽 = 보호자, 오른쪽 = 어르신 또는 어린이**(오른쪽 위 토글 [어르신][어린이], 기본 어르신, 고른 것은 주소 #senior/#child 로도 열림). 세 번째 칸(음식점·일반)은 없앤다. 두 칸이 창 높이에 맞게 최대한 크게(휴대폰 390×844 비율 유지, 가로 스크롤 없음). 데모 로그인은 지금처럼 역할별 슬롯(X-BM-Slot)으로 자동: 보호자 이정민, 어르신 김순자, 어린이 하늘. 좁은 화면(폭 < 820)에서는 위아래로 쌓기.
2. `web/index.html` 시작 화면: '혼자 주문하기' 버튼을 **'가게 사장님으로 시작 — 주문을 받고 관리해요'**(→ 기존 사장님 로그인·데모 사장님 계정)으로 바꾼다. 가입 화면의 역할 선택에서도 '혼자 주문하기'(general)를 뺀다(서버·/app/ 경로는 그대로 둠, 화면 진입점만 제거). '나란히 보기' 버튼 문구를 '보호자·어르신 나란히 보기'로, 시작 화면 위쪽에 잘 보이게.
3. 사장님 아이콘은 `web/shared/brand/` 에 있으면 쓰고, 없으면 기존 아이콘 스타일로 단순한 SVG 하나 추가.
4. 점검: `tests/web/check_index.py` 와 split 관련 점검 갱신·통과, 실제 서버(포트 8669, 새 DB)로 캡처 `docs/06_design_captures/v6_d37_split_1440.png`(1440×900), `v6_d37_split_child_1440.png`, `v6_d37_index_start.png`(390×844).
쓸 수 있는 파일: `web/index.html`, `web/split.html`, `web/shared/brand/`, `tests/web/check_index.py`(+ split 점검), 캡처. 서버 파일 금지.
