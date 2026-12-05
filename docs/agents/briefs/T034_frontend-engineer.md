# T034 — 통합 수정: 화면 (담당: frontend-engineer)
세 명이 따로 만든 화면을 하나의 서비스로 맞춘다. 입력: `docs/agents/handoff_log.md` 2026-12-05 절, `docs/agents/change_requests.md`, 각 화면의 `tests/web/check_*.py`.
## 고칠 것
1. 운영자 화면 취소 사유 코드를 서버 기준 7개(`customer_request, store_issue, delivery_issue, payment_issue, duplicate, test_cleanup, etc`)로.
2. 음성 위젯(`web/shared/voice/`)에 어르신 모드: 글자 22px 이상, 자유 입력칸 숨김(버튼·말하기만). 보호자 화면에는 기존대로.
3. 세션 만료 전 경고(접근성 A11): `GET /api/me` 의 session 만료 시각 5분 전에 "계속 쓰기" 안내(어르신·보호자·일반).
4. 모든 화면 푸터에 처리방침·이용약관·환불 정책(`/shared/legal/`) 링크(PR-24), "테스트 결제·시연용" 안내.
5. `web/shared/api.js` 의 `BM.poll` 이 after=0 부터 옛 이벤트를 다 받는 문제: 첫 호출에서 받은 마지막 id 부터 반영하도록 옵션(`skipBacklog: true` 기본) — 이 파일을 고쳐도 된다. 어르신 화면의 임시 거르기는 그대로 둬도 된다.
6. 공통 UI 도우미가 `/merchant/ui.js`, `/app/bm-ui.js` 로 흩어져 있다 — 이번에는 옮기지 말고 그대로 두되, 깨진 참조가 없는지만 확인.
7. 첫 화면(`/`)에서 6개 역할 화면 모두로 들어가는 길과 "데모로 둘러보기"로 각 역할이 한 번에 들어가지는지, 나란히 보기(`/split.html`)가 보호자·어르신·음식점 세 화면을 동시에 띄우는지.
8. 각 화면 점검 스크립트(`tests/web/check_*.py` 6개)를 새 서버로 다시 돌려 전부 통과시킨다(서버 쪽 문제면 T033 담당 파일은 고치지 말고 전달 요약에).
## 쓸 수 있는 파일
`web/`(전부), `tests/web/`, `docs/06_design_captures/`. 서버(`backend/`)는 고치지 않는다(T033 이 동시에 고치는 중). 포트 8661.
