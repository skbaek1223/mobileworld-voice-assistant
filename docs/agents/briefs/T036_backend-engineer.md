# T036 — 아동 간편 주문·구성원별 메뉴 설정·데모 가족 확대 (담당: backend-engineer)
결정 **D30, D31**(decision_log) 구현. 기존 코드·계약을 읽고 최소 변경으로.
1. child 역할도 `POST /api/cart/quick`·`GET /api/cart`·`POST /api/orders`·`GET /api/orders(본인)`·주문 취소(접수 전)를 쓸 수 있게. 서버 검사: 허용 메뉴(`limits.allowed_menu_ids`), 주문 가능 시간, 일시 중지, 알레르기, 한도.
   한도 초과 또는 구성원 설정 `require_approval_each_order`(보호자가 켜고 끔, 기본 꺼짐)면 기존 승인 흐름(awaiting_approval). 아동 응답에는 금액 남은 한도·결제수단을 넣지 않는다(기존 규칙 유지).
   기존 `/api/child/requests` 는 지우지 말고 그대로 두되 화면은 새 흐름을 쓴다.
2. 결제: 데모 가족 구성원 전원에 보호자의 테스트 결제수단·무인 결제 동의를 시드해서 한도 안 주문은 보호자 승인 없이 바로 결제(모의 PG)되게. 실제 가입한 가족은 보호자가 동의를 켜야 한다(기존 규칙).
3. 어르신에게도 보호자가 허용 메뉴(또는 제외 메뉴)를 정할 수 있게(구성원마다 다름). 추천은 그 설정을 따른다.
4. `GET /api/recommendations` 를 child 역할에도: 허용 메뉴 안에서 카드(사진·음식점 이름·가격), 어르신과 다른 기준(아동 선호 태그·보호자 허용).
5. 데모 시드: 보호자 1명 + 어르신 2명(김순자, 박영호) + 아동 2명(하늘 초등 저학년, 별 미취학). 구성원마다 다른 한도(예: 김순자 1만2천원, 박영호 1만5천원, 하늘 9천원, 별 7천원)와 허용 메뉴. demo-accounts 에 모두 나오게.
6. 계약 문서 해당 절 갱신, 테스트 `tests/api/test_child_quick_order.py`(허용 밖 거부, 한도 안 바로 주문, 한도 초과 승인, 승인 켬, 다른 아이 메뉴 차이).
쓸 수 있는 파일: `backend/`(cart, orders, child_requests, limits, payments, recommendations, family, seed 관련), `tests/api/`, `docs/03_api_contract.md`. 리뷰·평점·음성은 다른 담당(T037)이 동시에 고친다 — `services/reviews.py`, `backend/app/voice/` 는 건드리지 않는다. recommendations.py 는 T037 도 점수 요소 하나를 더하니, 너는 역할·허용 메뉴 부분만 고치고 T037 이 popularity 요소를 넣을 자리를 함수로 남겨 둬라. 포트 8662. 전체 `pytest tests/api` 실패 0.
