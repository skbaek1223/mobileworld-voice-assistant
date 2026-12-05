# T029 — 음성 비서를 새 백엔드에 연결 (담당: voice-lead)
계약 **18절** + `docs/research/voice_integration_plan.md`. `/ws/voice` 는 세션으로 인증(역할은 서버가 정함), 브라우저가 올린 주문·설정을 믿지 않고 도구가 서비스 함수를 직접 부름.
`legacy/voice/assistant` 의 필요한 부분만 `backend/app/voice/`로 옮김(패키지 이름 정리). 모델 이름은 환경 변수(D10, C01 미결이라 기본값 그대로), **유료 API 호출 금지** — OpenAI 키가 없으면 음성 기능은
"음성 비서 준비 중" 상태로 꺼지고 나머지 서비스는 정상. 테스트는 가짜 LLM/STT/TTS 로 도구 흐름(추천 → 확인 → 주문 요청 → 한도 승인 안내 → 상태 조회 → 정직한 모름 응답)과 확인 없는 주문 불가를 검증.
주문·추천·한도 함수가 동시에 개발 중이면 계약 3절 이름으로 부르고, 없으면 테스트를 건너뛰는 표시를 단다.
쓸 수 있는 파일: `backend/app/voice/`, `backend/app/routers/voice.py`, `backend/app/db/migrations/080_*.sql`, `tests/api/test_voice*.py`, `web/shared/voice/`. 포트 8648.
