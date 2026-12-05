# T033 — 통합 수정: 서버 (담당: backend-engineer)
12명이 동시에 만든 서버를 하나로 맞춘다. 입력: `docs/agents/handoff_log.md`의 2026-12-05 절(각 담당이 넘긴 일), `docs/agents/change_requests.md`(15줄), `docs/09_security_test_results.md`.
## 고칠 것 (전부)
1. `tests/api/test_system.py::test_unimplemented_domains_are_404_not_fake` — 이제 모든 도메인이 구현됐으니 테스트를 현실에 맞게 고친다(구현된 경로가 401/200 을 주는지 확인하는 테스트로).
2. 보안 S-02: 초대 번호 전체 한도 고갈로 모든 가족이 막히는 문제(전체 한도를 없애거나 가족·번호 단위로), X-Forwarded-For 는 `BM_TRUST_PROXY_HEADERS` 일 때만 **마지막(가장 가까운) 프록시가 붙인 값**만 신뢰. S-06: 건강 정보 동의 철회 뒤 profile 조회는 403 `consent_withdrawn`(privacy.require_consent 사용). S-07: 데모 계정 시드에 약관·개인정보 동의 기록 추가. test_security 의 xfail 표시 정리(S-05 는 해결됨).
3. 운영자 취소 사유 코드: 서버 7개(`customer_request, store_issue, delivery_issue, payment_issue, duplicate, test_cleanup, etc`)가 기준. 화면은 T034 가 맞춘다. 계약에 명시.
4. 초대 번호 redeem: 받은 쿠키의 슬롯을 **번호가 가리키는 구성원의 역할**(senior/child)로 정하고, 요청한 슬롯과 다르면 번호를 소모하지 않고 409 로 알려 주기(또는 올바른 슬롯으로 발급) — 계약에 적는다.
5. 알레르기 등 프로필 항목 중복 저장 방지(같은 kind+key 는 갱신), value 에 true 가 들어오는 문제, health_condition key 형식 — personalization 서비스 파일을 고쳐도 된다.
6. 데모 가게 메뉴 12개에 `image_url`(=/shared/img/sample_menus/m01.jpg …)과 `image_is_example: true` 를 시드로 넣는다(아이 화면·일반 화면 사진).
7. orders·merchant·admin 이 payments 접점을 부를 때 `conn=` 을 넘긴다. 운영자 입점 승인 시 `restaurant_staff` 연결·`merchant_applications.restaurant_id` 기록, 고객 취소 요청 이벤트를 가게도 받게, 주문 생성·취소 때 `recommendations.record_order_feedback` 호출, 주문 취소 때 `delivery.on_order_canceled`.
8. `docs/03_api_contract.md` 에 change_requests 의 승인할 만한 변경을 반영하고, 처리한 줄마다 change_requests.md 에 "처리: …"를 단다. `backend/README.md` 의 마이그레이션 번호 대역표를 실제(010~090)에 맞춘다.
9. **운영자 취소 → 환불**, **동시 주문 2개 한도**, **어르신 주문 → 보호자 승인 → 결제 → 가게 접수 → 테스트 배달 → 도착** 을 실제 모듈로 잇는 통합 테스트를 `tests/api/test_integration_flows.py` 에 만든다.
## 쓸 수 있는 파일
`backend/`(전부), `tests/api/`(전부), `docs/03_api_contract.md`, `docs/03_architecture.md`, `docs/agents/change_requests.md`. `web/` 는 고치지 않는다(T034). 포트 8660.
## 완료 조건
`.venv/bin/python -m pytest tests/api -q -p no:cacheprovider` 실패 0. 고친 항목별 결과를 전달 요약에.
