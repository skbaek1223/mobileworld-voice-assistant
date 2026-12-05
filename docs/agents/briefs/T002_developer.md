# T002 — Phase 0: 기존 앱·백엔드·테스트 분석과 기준선 측정 (담당: developer)
## 목표
고도화 전에 기존 밥마중(v5)을 정확히 파악하고, 테스트를 실제로 돌려 **기준선 숫자**를 남긴다.
## 입력 자료 (읽기 전용)
- `legacy/PROVENANCE.txt`
- 앱: `legacy/agent-company/product/app/`(v5), `legacy/running_app_1116/`(서버13에서 실행 중인 최신본, 가입 흐름 수정 포함)
- 백엔드: `legacy/agent-company/product/server/`(server.py, rules.py, adapters.py, schema.sql, API.md)
- 테스트: `legacy/agent-company/product/tests/`, `legacy/agent-company/scripts/e2e.py`, `ui_lint.py`
- 기록: `legacy/agent-company/CLAUDE_v5.md`, `legacy/agent-company/agents/`, `legacy/agent-company/company_records/`
  (더 필요하면 원본 `/mnt/raid6/jiminj0420/coursework/agent-company/company/` 를 읽기만)
- 음성 비서는 T003(voice-lead)가 따로 분석한다. 여기서는 앱이 음성 서버와 만나는 접점(server_sync.js 등)만 적는다.
## 할 일
1. 원문 4절의 12개 항목 중 음성(STT·LLM·TTS, 메모리)을 뺀 것을 코드에서 직접 확인해 정리:
   프론트 구조, 백엔드 구조, 계정·가족 구조, SQLite 스키마와 기존 데이터 유무, API 엔드포인트 목록, 추천·건강 필터 로직(규칙·기준값·파일),
   모의 배달 플랫폼 어댑터, 결제 구현 수준, 테스트 코드, 에이전트 정의·개발 기록, 현재 배포 환경(서버13 127.0.0.1:8443 + trycloudflare 터널).
2. 기준선 테스트를 **직접 실행**: 로직·UI·v4 테스트(node), run_tests.py, 백엔드 통합 테스트, e2e.py(Playwright).
   테스트가 파일을 쓰면 `legacy/`를 더럽히지 말고 `tests/_runs/baseline/`에 사본을 만들어 거기서 돌린다. 포트는 8601~8609만.
   각 테스트: 명령, 통과/실패 수, 걸린 시간, 실패 원인. 못 돌린 것은 "미실행 + 이유".
3. 기능 목록: 기능 / 구현 위치 / 저장 방식(브라우저 localStorage·서버 DB·없음) / 테스트 유무 / v6 처리(유지·확장·대체)와 이유.
4. v6 스택(헌장 5절: FastAPI+SQLite, 빌드 없는 HTML/JS)으로 옮길 때 **그대로 가져올 것**(예: rules.py, health_rules.json, menus.json, 화면)과
   바꿔야 할 것, 기존 데이터 보존·마이그레이션 방법을 제안한다. 스택 결정에 반대 근거가 있으면 적는다.
## 산출물 (쓸 수 있는 파일)
`docs/00_existing_system_analysis.md`, `docs/00_baseline_test_results.md`, `docs/00_feature_inventory.md`, `tests/_runs/baseline/`(실행 사본·로그)
## 완료 조건
세 문서가 있고, 기준선 표에 실제 실행한 명령과 숫자가 있다. 추측은 "추정"이라고 표시.
