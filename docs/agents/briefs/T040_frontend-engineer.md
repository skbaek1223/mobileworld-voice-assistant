# T040 — 같은 메뉴 여러 개 승인 화면 (담당: frontend-engineer)
결정 **D34**. 먼저 `CLAUDE.md`, `_common.md`, `_web_common.md` 를 읽는다. 서버는 T039 가 동시에 만든다. 약속:
- 구성원 한도 설정 필드 `same_item_qty_threshold`(정수|null, 기본 3, 2~20), 기존 `approval_threshold` 와 같은 GET/PATCH.
- 승인 사유 코드 `same_item_qty` (이번 주문 + 최근 60분 같은 메뉴 개수가 기준 이상).
1. 보호자 구성원 '한도' 탭(`web/guardian/main.js` 의 approval_threshold 입력 옆)에 "같은 메뉴를 이만큼 넘게 시키면 내 승인 받기 (개)" 입력, 비우면 끄기 안내.
2. 사유 문구: `web/app/shop.js` APPROVAL_REASON 에 `same_item_qty: "같은 메뉴를 여러 개 주문하려고 해요"`. 보호자 홈·승인 요청 카드에 다른 사유처럼 표시. 어르신 화면에는 "보호자에게 물어볼게요" 류의 쉬운 말, 아동 화면은 기존 대기 문구.
3. 점검: `tests/web/check_guardian.py` 등 갱신·통과. 마지막에 T039 서버 최신 코드로 띄워서 실측: 데모 어르신 김순자가 같은 메뉴를 60분 안에 3번(또는 수량 3) 주문 → 보호자 홈에 승인 요청이 뜬 화면 캡처 `docs/06_design_captures/v6_d34_guardian_home_same_item.png`(390x844), 한도 탭 캡처 `v6_d34_guardian_limits.png`. 서버가 아직 안 되면 기다렸다가(파일 변경 확인) 다시.
쓸 수 있는 파일: `web/`(guardian, app, senior, child, shared), `tests/web/`, 캡처. 서버 파일은 고치지 않는다. 포트 8666.
