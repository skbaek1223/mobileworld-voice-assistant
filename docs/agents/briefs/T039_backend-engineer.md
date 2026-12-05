# T039 — 같은 메뉴 여러 개 주문 시 보호자 승인 (담당: backend-engineer)
결정 **D34** (decision_log.md). 먼저 `CLAUDE.md`, `_common.md`, `_dev_common.md` 를 읽는다.
1. 구성원 한도 설정에 `same_item_qty_threshold`(정수 또는 null, 기본 3, 2~20 밖이면 422) 추가. 마이그레이션 `backend/app/db/migrations/120_same_item_qty.sql`(기존 행은 3). 기존 `approval_threshold` 와 같은 GET/PATCH 경로로 읽고 쓴다(`services/limits.py` MONEY_FIELDS 는 금액용이니 별도 처리).
2. `services/limits.py` `_evaluate`: 구성원 주문(보호자가 직접 하는 주문 제외)에서 메뉴별 개수 = 이번 주문 수량 + 최근 60분 안 그 구성원의 주문(취소·실패·거절·만료 제외) 같은 메뉴 수량. 하나라도 ≥ 기준이면 reasons 에 `same_item_qty`. 지금 `menu_ids` 만 넘어오므로 수량을 받을 수 있게 호출부(주문 생성·미리보기·아동/어르신 quick)를 고친다. 기존 동작·테스트는 깨지 않는다.
3. 승인 요청·주문 응답의 `approval_reasons` 에 그대로 실린다. 아동 응답 규칙(D33) 유지.
4. 데모 가족(4명)도 기준 3 으로.
5. `docs/03_api_contract.md` 해당 절에 필드·사유 코드 추가, handoff_log 에 기록.
6. 테스트 `tests/api/test_same_item_qty.py`: 한 주문 3개 → 승인, 2개 → 바로, 60분 안 1개씩 3번째 → 승인, 61분 뒤 → 해당 없음, null 이면 끄기, 보호자 직접 주문은 해당 없음, 422 범위. 전체 `pytest tests/api -q` 실제 출력.
쓸 수 있는 파일: `backend/app/services/{limits,orders,cart,child_requests}.py`, `backend/app/routers/{limits,orders,cart,family}.py`(있는 것만), 마이그레이션 120, 데모 시드 파일, `tests/api/`, `docs/03_api_contract.md`. 화면(web/)은 고치지 않는다(T040 이 동시에 함). 포트 8665.
