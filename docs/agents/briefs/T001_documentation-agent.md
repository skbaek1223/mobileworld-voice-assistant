# T001 — 조직 구성: 에이전트 정의 35개와 조직 문서 (담당: documentation-agent)
## 목표
CEO 지시(원문 2·3절)대로 v6 조직을 **파일로** 만든다. 기존 조직은 유지하고, 음성팀 4명과 신규 14명을 더한다.
## 입력 자료
- `docs/00_project_brief.md` 2·3절, `CLAUDE.md`
- 기존 정의 17개: `legacy/agent-company/agents/*.md` (형식·말투 참고, 내용은 유지하되 경로·역할을 v6에 맞게 갱신)
- 기존 헌장: `legacy/agent-company/CLAUDE_v5.md` (조직표 v2-1, v4-1, v5-1)
- 음성팀(voice-lead, speech-engineer, memory-curator, safety-checker)은 v5 발표 조직도에만 있고 정의 파일이 없었다.
  음성 코드는 `legacy/voice/assistant/`, 문서는 `legacy/voice/docs/` — 여기서 실제 책임을 읽어 정의한다.
## 만들 것
1. `.claude/agents/<name>.md` 35개 (manager 포함). 이름:
   - 기존 17: manager, researcher, fact-checker, product-planner, designer, developer, qa-tester, ux-tester, persona-tester,
     business-strategist, pitch-builder, marketer, brand-manager, growth-marketer, pr-lead, visual-storyteller, demo-producer
   - 음성팀 4: voice-lead, speech-engineer, memory-curator, safety-checker
   - 신규 14: competitor-analyst, local-market-researcher, accessibility-specialist, child-ux-specialist, frontend-engineer,
     backend-engineer, merchant-system-engineer, payment-engineer, delivery-integration-engineer, personalization-engineer,
     privacy-security-engineer, devops-engineer, experiment-designer, documentation-agent
   - 각 파일: 머리말(name, description, model) + 본문 항목 **역할 / 수행 목표와 책임 범위 / 입력 자료 / 사용 가능한 도구 /
     작업할 파일·폴더 / 산출물 / 검증·완료 조건 / 협업할 에이전트**. 60줄 이내. 헌장 2·3·4절과 어긋나면 안 된다.
   - model: 조사·검증·테스트 역할은 `sonnet`, 설계·개발 역할은 `inherit` (기존 파일의 값은 유지).
   - 폴더 배치는 헌장 5절(backend/, web/, data/, tests/, deploy/, docs/)을 따른다. 기존 정의의 옛 경로(company/artifacts 등)는 새 경로로 바꾼다.
2. `docs/agents/organization.md` — 조직도(텍스트 트리 + mermaid), 부서별 인원, 기존/음성팀/신규 구분, 실행 방식(헌장 1절 그대로).
3. `docs/agents/agent_roles.md` — 35명 한 줄 표: 이름 / 부서 / 역할 / 주 산출물 / 협업 대상 / 구분(기존·음성팀·신규).
## 쓸 수 있는 파일·폴더
`.claude/agents/`, `docs/agents/organization.md`, `docs/agents/agent_roles.md`
(`.claude/` 쓰기가 막히면 `docs/agents/agents_staging/`에 쓰고 전달 요약에 알린다.)
## 완료 조건
- `ls .claude/agents | wc -l` = 35, 모든 파일에 8개 항목이 있다(직접 grep 으로 확인해 숫자를 적는다).
- 실제로 하지 않은 일을 "했다"고 쓰지 않는다. 조직 문서는 "구성"만 적고 작업 실적은 적지 않는다.
