# 모든 지시서에 공통으로 적용되는 것
- 프로젝트 루트: `/mnt/raid6/jiminj0420/coursework/bapmajung-platform` (이하 모든 경로는 여기 기준)
- 먼저 읽기: `CLAUDE.md`(회사 헌장), 자기 역할 정의 `.claude/agents/<이름>.md`(있으면), 이 지시서, 지시서의 "입력 자료".
- 오늘 날짜: 2026-12-04. 조사 사실에는 출처 URL과 확인 날짜를 붙인다.
- 웹 조사 도구: WebSearch(목록에 없으면 ToolSearch 로 `select:WebSearch`). 페이지 읽기는 WebFetch 가 있으면 그것,
  없으면 `curl -sL --max-time 25 -A "Mozilla/5.0" <URL>` 뒤 텍스트 추출, 또는 Playwright(python3, headless Chromium).
  사람이 보는 속도로(같은 사이트 연속 요청 사이 2초 이상), 공개 페이지만. 로그인·차단 우회 금지. 외부 요청에 사용자·프로젝트 개인정보를 넣지 않는다.
- 끝낼 때: `python3 scripts/log_task.py ...` 1건 + 마지막 답변에 전달 요약(15줄 이내, 헌장 4절 형식).
- 막히면 멈추지 말고 할 수 있는 데까지 하고, 못 한 것과 이유를 정확히 적는다. 지어내지 않는다.
