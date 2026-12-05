"""밥마중 음성 비서(v6). 소유: voice-lead (계약 18절, 툴 계약 docs/voice/tool_contract.md).

구성
  config.py         모델 이름·키 유무(환경 변수, D10). 키가 없으면 "음성 비서 준비 중"
  confirm.py        예/아니요 판별(옛 assistant/confirm.py 를 그대로 가져옴)
  confirmations.py  두 단계 확인 번호(action_confirmations 표) — prepare / consume
  platform.py       로그인한 사용자의 세션으로 같은 프로세스 안의 계약 API 를 부르는 통로(화면과 같은 권한 검사 경로)
  tools.py          툴 목록(역할별)과 툴 → API 대응, 읽어 줄 문장
  llm.py            툴 고르기(Planner). OpenAI 구현은 키가 있을 때만 쓴다(테스트는 가짜)
  speech.py         STT/TTS(OpenAI). 키가 없으면 만들지 않는다
  session.py        대화 한 번의 흐름: 확인 대기 · 예/아니요 · 툴 반복 · 범위 차단

HTTP·웹소켓 주소는 app/routers/voice.py 에 있다(여기에는 `router` 를 두지 않는다 — 두 번 등록되지 않게).
"""
