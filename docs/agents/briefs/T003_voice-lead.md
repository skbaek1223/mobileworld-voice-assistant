# T003 — Phase 0: 음성 비서·메모리 분석과 기준선 (담당: voice-lead)
## 목표
기존 개인화 음성 비서를 코드로 확인하고, 새 백엔드에 붙이기 위한 접점과 기준선을 정리한다.
## 입력 자료 (읽기 전용)
- 코드: `legacy/voice/assistant/` (session.py, agent.py, speech.py, prompts.py, confirm.py, scope.py, streaming.py,
  neulbab/{logic,memory,mock_app,toolset,fast_paths,adapters,evaluation,benchmark,bench_gen}.py, webapp/{server,voice,__main__}.py, webapp/static/)
- 테스트 `legacy/voice/tests/assistant/`, 문서 `legacy/voice/docs/`, `legacy/voice/README_repo.md`
- 실행 환경(읽기·실행만): `/mnt/raid6/jiminj0420/coursework/bapmajung_web/MobileWorld/.venv/bin/python` (mobile_world 패키지가 설치돼 있음)
  상태 파일 예: `/mnt/raid6/jiminj0420/coursework/bapmajung_web/state/family.json`, `family.memory.json`
## 할 일
1. 코드에서 확인해 적기: STT·LLM·TTS 모델 이름과 호출 위치, 한 번의 말이 처리되는 순서, 도구 목록(toolset), 주문 확인 절차(confirm),
   범위 제한(scope), 빠른 경로(fast_paths), 메모리 저장 형식과 갱신 규칙(memory.py — 충돌·삭제·출처·시간 기록이 있는지),
   추천·건강 필터(logic.py — 앱의 규칙과 같은지), 웹앱 WebSocket 메시지 종류, 화면 위젯(widget.js)과의 동기화, --per-visitor 모드.
2. 의존성: assistant 가 mobile_world 의 다른 부분(runtime.utils.models, agents.implementations 등)에 얼마나 기대는지,
   새 프로젝트 `.venv`에서 돌리려면 무엇이 필요한지(최소 패키지 목록, 복사해야 할 모듈).
3. 접점 설계: `MockNeulbabApp`이 제공하는 메서드·상태를 표로 정리하고, 이를 **새 FastAPI 백엔드를 부르는 어댑터**로 바꿀 때
   필요한 인터페이스(메서드, 입력·출력, 백엔드가 결정해야 하는 것: 한도·권한·알레르기·주문 상태)를 제안한다.
4. 원문 10.5절(개인화 음성 비서 개선 항목)과 비교해 이미 되는 것 / 부분 / 없는 것을 표로.
5. 기준선: 기존 테스트 실행(`cd /mnt/raid6/jiminj0420/coursework/bapmajung_web/MobileWorld && .venv/bin/python -m pytest tests/assistant -q -p no:cacheprovider`;
   그 폴더에 파일을 만들지 말 것). 기존 벤치마크·평가 결과 파일이 있으면 숫자를 옮기고, 없으면 "저장된 결과 없음 + 다시 돌리는 방법".
   **유료 API(OpenAI)는 이 작업에서 부르지 않는다.** `.env`는 읽지 않는다.
## 산출물 (쓸 수 있는 파일)
`docs/00_voice_memory_analysis.md`, `docs/00_voice_baseline.md`, `docs/research/voice_integration_plan.md`
## 완료 조건
모델 이름·파일 위치가 코드 줄 번호와 함께 적혀 있고, 테스트 실행 숫자가 있다.
