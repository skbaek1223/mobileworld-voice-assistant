# T041 — 아동은 보호자가 고른 메뉴만 (담당: backend-engineer)
결정 **D35**. 먼저 `CLAUDE.md`, `_common.md`, `_dev_common.md`.
1. 아이(role child)는 모든 서버 경로에서 `limit_allowed_menus` 에 보호자가 넣은 메뉴(빼는 메뉴 제외)만: 추천(`recommendations`), 장바구니·간편 주문(`cart.member_allowed_menu_ids` 등), 주문 생성, `limits._evaluate`(지금은 menus_mode=='allowlist' 일 때만 막음 → 아이는 모드와 상관없이 막기, 차단 코드 `menu_not_allowed`). 고른 메뉴가 하나도 없으면 차단 코드 `child_menu_not_set`(계약에 추가, 아이 화면용 쉬운 문구는 프론트).
2. 보호자가 아이 메뉴를 고르는 API 응답(구성원 메뉴 설정·후보 목록)에 메뉴별로 확인된 정보만: description, 알레르기 정보와 그 출처(있으면), 그리고 `nutrition: null`(당류·지방 수치 자료 없음 — 지어내지 말 것). 이미 있으면 그대로.
3. 아이에게 가는 응답의 금액 필드는 D33 대로(서버는 보내되 화면에서 숨김) — 바꾸지 않는다.
4. 기존 테스트가 '아이 + 모드 all' 을 전체 허용으로 가정하면 D35 에 맞게 고치고 이유를 전달 요약에 적는다.
5. 테스트 `tests/api/test_child_allowlist.py`: 모드 all·allowlist 둘 다 허용 밖 메뉴 → 추천에 없음·장바구니/간편 주문/주문 생성 차단, 고른 메뉴 없음 → child_menu_not_set, 허용 메뉴는 한도 안이면 바로 주문(D30), 어르신은 기존 동작 유지. 전체 `pytest tests/api -q` 실제 출력.
쓸 수 있는 파일: `backend/app/services/{limits,cart,orders,recommendations,family}.py`, `backend/app/routers/` 해당 파일, `tests/api/`, `docs/03_api_contract.md`, handoff_log. web/ 은 frontend 가 고친다. 포트 8667.
