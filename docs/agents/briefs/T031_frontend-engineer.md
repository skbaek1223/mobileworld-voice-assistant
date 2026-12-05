# T031 — 고령자 화면·아동 화면 (담당: frontend-engineer, accessibility-specialist·child-ux-specialist 요구 반영)
`web/senior/`: 기존 v5 흐름 유지(메인 추천 3개 크게 → 확인 1회 → 상태). D28: 음식점 탐색 없음, 메뉴 카드에 음식점 이름만. D23: 장바구니 화면 없음(`POST /api/cart/quick` → 확인 화면에 음식·수량·총액).
한도 초과 시 "자녀분께 허락을 구할게요" 흐름, 쉬운 취소(D16), 도움 요청, 글자·버튼 크기·음성 속도 설정(D09), 가족 연결 알림(monitoring_notice), 큰 상태 표시. 기존 화면 참고: `legacy/running_app_1116/parent.html`.
음성 비서 버튼은 `web/shared/voice/`(voice-lead 담당)가 있으면 붙이고 없으면 "음성 비서 준비 중".
`web/child/`: 보호자가 허용한 음식 그림만, "먹고 싶어요" 요청 → 기다림/허락/거절 화면, 금액·결제수단·다른 가족 정보 없음, 그림·음성 안내 중심, 어두운 패턴 금지.
접근성 자동 점검 C1~C20 중 화면 단위 항목을 `tests/web/check_senior.py`, 아동 T-1~T-17 중 화면 항목을 `tests/web/check_child.py` 로 구현·실행.
쓸 수 있는 파일: `web/senior/`, `web/child/`, `tests/web/check_{senior,child}.py`. 포트 8651.
