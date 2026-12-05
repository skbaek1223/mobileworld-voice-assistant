# 밥마중 플랫폼 v6 — 조직 구성

기준: `docs/00_project_brief.md` 2·3절, `CLAUDE.md` 1절. 이 문서는 **구성**만 적는다(작업 실적은 `agent_work_log.jsonl`).

## 구분별 인원 (총 35명)
| 구분 | 인원 | 설명 |
|---|---|---|
| 기존 | 17 | v5까지 있던 에이전트(Manager 포함). 정의는 `legacy/agent-company/agents/`에서 가져와 v6 경로에 맞게 고침 |
| 음성팀 | 4 | voice-lead, speech-engineer, memory-curator, safety-checker. v5 발표 조직도에만 있었고 정의 파일이 없어 `legacy/voice/`의 실제 코드·문서를 읽고 새로 정의 |
| 신규 | 14 | v6 신설(브리프 3.2절). competitor-analyst 등 14명 |

## 조직도 (텍스트)
```
Manager (CEO 직속)
├─ 경영 (1명)
├─ 리서치 (4명)
│   ├─ researcher  [기존]
│   ├─ fact-checker  [기존]
│   ├─ competitor-analyst  [신규]
│   ├─ local-market-researcher  [신규]
├─ 기획·디자인 (4명)
│   ├─ product-planner  [기존]
│   ├─ designer  [기존]
│   ├─ accessibility-specialist  [신규]
│   ├─ child-ux-specialist  [신규]
├─ 개발 (8명)
│   ├─ developer  [기존]
│   ├─ frontend-engineer  [신규]
│   ├─ backend-engineer  [신규]
│   ├─ merchant-system-engineer  [신규]
│   ├─ payment-engineer  [신규]
│   ├─ delivery-integration-engineer  [신규]
│   ├─ personalization-engineer  [신규]
│   ├─ devops-engineer  [신규]
├─ 품질 (5명)
│   ├─ qa-tester  [기존]
│   ├─ ux-tester  [기존]
│   ├─ persona-tester  [기존]
│   ├─ privacy-security-engineer  [신규]
│   ├─ experiment-designer  [신규]
├─ 음성 (4명)
│   ├─ voice-lead  [음성팀]
│   ├─ speech-engineer  [음성팀]
│   ├─ memory-curator  [음성팀]
│   ├─ safety-checker  [음성팀]
├─ 사업·마케팅 (8명)
│   ├─ business-strategist  [기존]
│   ├─ pitch-builder  [기존]
│   ├─ marketer  [기존]
│   ├─ brand-manager  [기존]
│   ├─ growth-marketer  [기존]
│   ├─ pr-lead  [기존]
│   ├─ visual-storyteller  [기존]
│   ├─ demo-producer  [기존]
├─ 기록 (1명)
│   ├─ documentation-agent  [신규]
```

## 조직도 (mermaid)
```mermaid
flowchart TD
  CEO[CEO] --> M[manager]
  M --> D1["리서치"]
  D1 --> researcher["researcher"]
  D1 --> fact_checker["fact-checker"]
  D1 --> competitor_analyst["competitor-analyst"]
  D1 --> local_market_researcher["local-market-researcher"]
  M --> D2["기획·디자인"]
  D2 --> product_planner["product-planner"]
  D2 --> designer["designer"]
  D2 --> accessibility_specialist["accessibility-specialist"]
  D2 --> child_ux_specialist["child-ux-specialist"]
  M --> D3["개발"]
  D3 --> developer["developer"]
  D3 --> frontend_engineer["frontend-engineer"]
  D3 --> backend_engineer["backend-engineer"]
  D3 --> merchant_system_engineer["merchant-system-engineer"]
  D3 --> payment_engineer["payment-engineer"]
  D3 --> delivery_integration_engineer["delivery-integration-engineer"]
  D3 --> personalization_engineer["personalization-engineer"]
  D3 --> devops_engineer["devops-engineer"]
  M --> D4["품질"]
  D4 --> qa_tester["qa-tester"]
  D4 --> ux_tester["ux-tester"]
  D4 --> persona_tester["persona-tester"]
  D4 --> privacy_security_engineer["privacy-security-engineer"]
  D4 --> experiment_designer["experiment-designer"]
  M --> D5["음성"]
  D5 --> voice_lead["voice-lead"]
  D5 --> speech_engineer["speech-engineer"]
  D5 --> memory_curator["memory-curator"]
  D5 --> safety_checker["safety-checker"]
  M --> D6["사업·마케팅"]
  D6 --> business_strategist["business-strategist"]
  D6 --> pitch_builder["pitch-builder"]
  D6 --> marketer["marketer"]
  D6 --> brand_manager["brand-manager"]
  D6 --> growth_marketer["growth-marketer"]
  D6 --> pr_lead["pr-lead"]
  D6 --> visual_storyteller["visual-storyteller"]
  D6 --> demo_producer["demo-producer"]
  M --> D7["기록"]
  D7 --> documentation_agent["documentation-agent"]
```

## 부서별 인원
| 부서 | 인원 | 구성원 |
|---|---|---|
| 경영 | 1 | manager |
| 리서치 | 4 | researcher, fact-checker, competitor-analyst, local-market-researcher |
| 기획·디자인 | 4 | product-planner, designer, accessibility-specialist, child-ux-specialist |
| 개발 | 8 | developer, frontend-engineer, backend-engineer, merchant-system-engineer, payment-engineer, delivery-integration-engineer, personalization-engineer, devops-engineer |
| 품질 | 5 | qa-tester, ux-tester, persona-tester, privacy-security-engineer, experiment-designer |
| 음성 | 4 | voice-lead, speech-engineer, memory-curator, safety-checker |
| 사업·마케팅 | 8 | business-strategist, pitch-builder, marketer, brand-manager, growth-marketer, pr-lead, visual-storyteller, demo-producer |
| 기록 | 1 | documentation-agent |

부서 구분은 이 문서에서 보기 쉽게 묶은 것이며, 브리프 3절의 역할 이름과 1:1로 대응한다(Research=researcher, Fact-check=fact-checker, IR Builder=pitch-builder, Dev=developer 등).

## 실행 방식 (헌장 1절)
- **Manager** = 메인 Claude Code 세션. 업무 분해·배정·통합 검증·CEO 보고. `docs/agents/task_board.md`는 Manager만 고친다.
- **전문 에이전트** = `.claude/agents/<이름>.md`에 역할 정의. Manager가 Agent 도구로 서브에이전트를 띄우고, 서브에이전트는 자기 역할 정의 파일과 작업 지시서(`docs/agents/briefs/T###_*.md`)를 먼저 읽고 일한다.
- 에이전트끼리는 **파일로만** 주고받는다. 앞 단계 산출물을 읽고 시작하고, 끝나면 전달 요약을 남긴다.
- Agent Teams 기능은 이 실행 환경에서 쓰지 않는다.
- 서로 독립적인 업무는 병렬로 맡기고, 같은 파일을 동시에 수정하지 않도록 지시서마다 쓸 수 있는 파일·폴더를 나눈다.
- 개발 에이전트가 만든 코드는 별도의 QA(qa-tester)·보안(privacy-security-engineer) 에이전트가 검증한다.

## 상세
- 35명 한 줄 표: `docs/agents/agent_roles.md`
- 개별 정의: `.claude/agents/`
