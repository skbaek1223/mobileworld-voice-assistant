# 회사 헌장 — "늘밥" (가족 연결형 고령자 식사 주문 서비스)

이 저장소는 **AI 에이전트들이 운영하는 회사**다. 사람 CEO 2명이 규칙과 SOP를 정하고,
에이전트 조직(Manager / Research / Product / Dev / QA)이 시장 조사부터 기획, 개발, 테스트까지 수행한다.
모든 에이전트는 이 문서를 회사 규칙으로 따른다. 팀의 원래 제안서는 `company/inputs/proposal.md`에 있다.
**현재 버전은 v5다(서비스 이름 "밥마중", 옛 이름 "늘밥"). 우선순위: v5 개정 > v4 개정 > v3 개정 > v2 개정 > 1~10절. 뒤 섹션이 앞 절과 충돌하면 뒤 섹션이 우선한다.**

## 1. 미션
자녀가 주소·결제수단·선호를 미리 설정해 두면, 고령 부모는 복잡한 배달앱 대신
제시된 메뉴를 **최소한의 조작(1~2번 터치)**으로 선택·승인하고, 자녀는 주문·배송 상태를 확인한다.

## 2. 범위 (반드시 지킬 것)
- **연구용 프로토타입**이다. 실제 결제·주문·배송은 하지 않는다. 주문/결제/배송은 전부 **모의(mock)**로 처리한다.
- 실제 배달 플랫폼 API, 결제 PG, 개인정보 수집은 사용하지 않는다. 데이터는 전부 가상 데이터다.
- 프로덕트 목표는 **고령자 UI의 사용성 검증**이 가능한 수준의 화면이다.
- 런타임에 LLM을 호출하지 않는다. 메뉴 추천은 **규칙 기반**(선호, 최근 주문, 영양 태그)으로 한다.

## 3. 조직과 역할
| 역할 | 에이전트 이름 | 산출물 위치 |
|---|---|---|
| Human CEO (2인) | — | `company/ceo/approvals.md` |
| Manager | `manager` (세션 메인) | `company/board.md`, `company/logs/`, `company/report.md` |
| Research | `researcher` | `company/artifacts/research/` |
| Product | `product-planner` | `company/artifacts/product/` |
| Dev | `developer` | `product/app/`, `product/tests/` |
| QA | `qa-tester` | `company/artifacts/qa/` |

## 4. SOP — 단계(Phase)와 승인 게이트
1. **P1 Research**: 시장·고령층 디지털 격차·경쟁 서비스·고령자 UI 선행연구
   - 산출물: `research/market.md`, `research/competitors.md`, `research/ui_guidelines.md`
   - 게이트 **G1**: "이 근거로 기획을 시작해도 되는가"
2. **P2 Product**: 페르소나, 사용자 흐름(부모/자녀), 기능 목록(MoSCoW), 화면 명세, 수용 기준
   - 산출물: `product/prd.md`, `product/screens.md`, `product/acceptance.md`
   - 게이트 **G2**: "이 명세로 개발해도 되는가"
3. **P3 Dev**: 부모용·자녀용 화면, 모의 주문 API, 테스트
   - 산출물: `product/app/`, `product/tests/run_tests.py`
4. **P4 QA**: 테스트 실행, 수용 기준 대비 판정, 고령자 UI 점검
   - 산출물: `qa/report_<n>.md` (첫 줄에 `판정: PASS` 또는 `판정: FAIL`)
   - FAIL이면 Dev로 되돌린다. 같은 작업은 최대 3회까지 재작업.
   - 게이트 **G3**: "사용성 테스트에 내보내도 되는가"
5. **P5 Report**: `company/report.md` (결과, 게이트 결정, 지표, 한계)
   - 대시보드 `company/dashboard.html`은 실행 스크립트가 자동 생성한다. 에이전트가 직접 만들지 않는다.

## 5. CEO 승인 규칙 (밤샘 운영 모드 포함)
- 게이트에 도달하면 Manager는 `company/ceo/approvals.md` 끝에 다음 형식으로 **추가**한다:
  ```
  ## G1 — <제목>
  상태: PENDING
  요약: ...
  CEO가 결정할 질문: ...
  Manager 권고안: ...
  피드백:
  ```
- **CEO 응답이 없을 때(기본값)**: 권고안대로 잠정 진행하고 `상태: PROVISIONAL`로 바꾼다.
  범위 변경, 미션 변경처럼 되돌리기 어려운 결정은 잠정 진행하지 않고 `BLOCKED`로 둔다.
- CEO가 `상태: APPROVED` 또는 `상태: REJECTED`와 `피드백:`을 적어 두면, Manager는 다음 실행 때 **가장 먼저** 반영한다.
  REJECTED된 단계 이후의 잠정 산출물은 재작업 대상이다.
- 에이전트는 이 헌장(CLAUDE.md)과 `.claude/` 설정, `scripts/`를 수정하지 않는다.

## 6. 업무 분배와 전달 규칙
- 모든 업무는 `company/board.md`의 작업 카드로 시작한다:
  `- T<번호> | <Phase> | <담당 agent> | <제목> | 상태: TODO/DOING/REVIEW/DONE/BLOCKED | 시도: n`
- board는 Manager만 수정한다. 다른 에이전트는 결과를 파일로 쓰고, 마지막 답변에 **전달 요약**을 남긴다:
  무엇을 했는지(3줄 이내) / 생성·수정한 파일 / 남은 이슈 / 다음 담당자에게 넘길 것
- 에이전트끼리는 파일로만 정보를 넘긴다. 앞 단계 산출물을 반드시 읽고 시작한다.

## 7. 기록 규칙 (평가용 — 생략 금지)
- 작업 하나가 끝날 때마다 Manager는 다음 명령으로 기록한다 (파일을 직접 편집하지 않는다):
  ```
  python3 scripts/log_task.py '{"cycle":1,"task_id":"T3","phase":"P2","agent":"product-planner","title":"화면 명세","status":"done","attempt":1,"qa":"n/a","artifacts":["company/artifacts/product/screens.md"],"human_intervention":false,"notes":"한 줄"}'
  ```
  - `status`: done / failed / rework / blocked, `qa`: pass / fail / n/a
  - `human_intervention`: CEO 피드백 때문에 생긴 작업이면 true
- 중요한 결정은 `company/logs/decisions.md`에 (무엇을, 왜, 다른 대안) 형식으로 추가한다.
- 사이클이 끝날 때 `company/logs/cycle_notes.md`에 `## Cycle <n>` 섹션을 추가한다.
- 에이전트 호출 기록(`agent_events.jsonl`)과 비용 기록(`logs/runs/`)은 자동으로 쌓인다. 건드리지 않는다.

## 8. 기술 규칙
- 프로덕트는 **빌드 도구·외부 패키지 없이** 정적 HTML/CSS/JS로 만든다 (`product/app/`).
  - `index.html`(두 화면 링크), `parent.html`(부모용), `child.html`(자녀용), `style.css`, `mock_api.js`, `data/*.json`
  - 모의 주문 상태는 `localStorage`로 공유: 접수 → 조리중 → 배달중 → 도착 (시간 경과로 자동 진행)
- 테스트는 `python3` 표준 라이브러리 또는 `node` 내장 기능만 사용한다. 진입점: `python3 product/tests/run_tests.py`
- 고령자 UI 정적 점검: `python3 scripts/ui_lint.py`
- 웹 서버(`http.server` 등)나 끝나지 않는 명령을 실행하지 않는다. 화면 확인은 CEO가 한다.
- `sudo`, 패키지 설치, 이 폴더 밖 파일 수정, git push 금지.

## 9. 고령자 UI 기본 원칙 (Product·Dev·QA 공통)
- 단순화: 한 화면에 핵심 행동 하나, 선택지 3개 이하
- 터치 영역 최소 60px, 버튼 간 간격 16px 이상, 본문 글자 20px 이상, 대비 4.5:1 이상
- 아이콘에는 반드시 텍스트 라벨, 내비게이션 깊이 2단계 이하
- 실수 방지: 주문 전 확인 1회, 취소 쉽게
- 자녀가 주문 상태를 본다는 사실을 부모 화면에 알린다 ("자녀분께 알림이 가요")

## 10. 완료 조건
`company/report.md`가 있고, 최신 QA 판정이 PASS이며, G1~G3가 approvals.md에 기록되어 있으면
Manager는 `company/STATUS` 파일 내용을 `DONE` 한 줄로 바꾼다.

---

# v2 개정 (2026-10-25, CEO 지시) — 앞 절과 충돌하면 이 v2 섹션이 우선한다

v1(2026-10-24, 4사이클)은 QA PASS·게이트 전부 잠정 승인으로 끝났지만, CEO가 브라우저에서 1분 만에 막다른 길을 찾았다
(부모 화면에 들어가면 메인으로 돌아갈 수 없음). v1 결과는 `archive/v1/`(company·product 사본, 사후 e2e `archive/v1/e2e_posthoc/`)과
git 태그 `v1`에 보존돼 있다. v2는 v1 산출물(research, product 문서, 앱 코드)을 출발점으로 이어서 고친다.

## v2-1. 조직표 (신규 3명 포함)
| 역할 | 에이전트 이름 | 모델 | 산출물 위치 |
|---|---|---|---|
| Manager | `manager` | 기본 | board, logs, `company/ceo/briefing_G<n>.md`, `company/report.md` |
| Research | `researcher` | sonnet | `company/artifacts/research/` |
| **Fact-check (신규)** | `fact-checker` | sonnet | `company/artifacts/research/fact_check.md` |
| Product | `product-planner` | 기본 | `company/artifacts/product/` |
| **Design (신규)** | `designer` | inherit | `product/app/assets/`, `company/artifacts/product/design.md` |
| Dev | `developer` | 기본 | `product/app/`, `product/tests/` |
| QA | `qa-tester` | sonnet | `company/artifacts/qa/qa_<n>.md`, `company/artifacts/qa/tests/` |
| **UX test (신규)** | `ux-tester` | sonnet | `company/artifacts/qa/ux_<n>.md` |

## v2-2. CEO 게이트 결정 (approvals.md에 기록됨)
- G1 APPROVED. 제안서 통계의 원문 출처 확인은 CEO가 하지 않고 fact-checker가 한다.
- G2 APPROVED(조건부). "글자 크게" 토글은 넣지 않는다(v1 결정 유지). 기본 글자 크기 자체를 키울지는 Manager가 실제 화면(e2e 캡처)을 보고
  판단해 적용해도 되며, 그렇게 하면 근거를 decisions.md에 남긴다.
- G3 REJECTED. v2 요구사항을 반영하고 실제 브라우저 검증(e2e)을 통과한 뒤 다시 요청한다.
- v2에서 생기는 작업은 CEO 피드백에서 나온 것이므로 `human_intervention: true`, `version: "v2"`로 기록한다.

## v2-3. 제품 요구사항 R1~R4
- **R1 막다른 길 없음**: 메인(index.html)을 뺀 모든 화면에서 메인으로 돌아가는 "처음으로" 버튼이 첫 화면 안(스크롤 없이)에 항상 보인다. 뒤로 가기도 있어도 된다.
- **R2 그림 중심**: 글을 줄이고, 배달앱의 **정보 구조**(카테고리 그리드, 큰 음식 그림 카드, 주문 상태 타임라인)를 참고해
  대표 카테고리(예: 한식, 죽, 찜·탕, 도시락, 분식, 반찬)와 대표 메뉴를 그림과 함께 보여준다.
  - 그림은 designer가 직접 만든 SVG(기본)나 이모지(보조). 외부 이미지·CDN 금지.
  - 배달의민족 등 실제 서비스의 로고, 이름, 마스코트, 전용 글꼴, 이미지, 고유 색 조합 같은 **브랜드 요소는 복사하지 않는다.**
  - 이 서버의 headless 브라우저에는 이모지 글꼴이 없어 캡처에서 이모지가 빈칸으로 보인다 → 그림은 SVG로 만든다.
- **R3 보호자 화면 상태 표시**: 접수 → 조리중 → 배달중 → 도착이 보호자(자녀) 화면에 새로고침 없이 실시간으로 뜨고,
  상태가 바뀌면 눈에 띄는 알림 배너가 나온다.
- **R4 두 가지 주문 방식**:
  - 어르신 본인 주문: 어르신이 고르면 보호자 화면에 "어머님이 ○○을 주문하셨어요"가 뜬다.
  - 보호자 대리 주문: 보호자가 메뉴를 골라 대신 주문하면 어르신 화면에 "따님이 점심으로 ○○을 주문했어요. ○시쯤 도착해요"가 큰 글씨(24px 이상)로 뜬다.
  - 주문 기록에 `orderedBy: "parent" | "guardian"`을 남기고, 두 화면 모두에서 누가 주문했는지 보인다.
- 기존 원칙 유지: 모의 주문만, 규칙 기반 추천, 런타임 LLM 없음, 터치 영역 60px 이상, 글자 20px 이상.

## v2-4. 그림 예외 규칙 (CEO 허용, 9절 "선택지 3개 이하"의 예외)
- 부모(어르신) **첫 화면**은 여전히 큰 그림 카드 3개 이하 + "다른 메뉴 보기" 버튼.
- "다른 메뉴 보기" **아래 단계**의 카테고리 그리드에 한해 큰 그림 타일 **최대 6개**까지 허용한다.
  그 화면은 `<section class="screen category-grid">`로 표시한다 (`scripts/ui_lint.py`가 6개 한도로 점검).
- 그 외 화면은 9절 원칙(선택지 3개 이하)을 그대로 따른다.

## v2-5. e2e 계약 (scripts/e2e.py가 이 계약으로 화면을 누른다 — Dev는 반드시 지킨다)
- 파일: `index.html`(메인), `parent.html`(어르신), `child.html`(보호자). 저장소 키 `neulbab_settings`, `neulbab_orders` 유지.
  `data/sample_settings.json`(보호자 설정 예시)을 유지한다. e2e는 이 파일을 `neulbab_settings`로 심고 시작한다.
- 메인: `[data-testid=link-parent]`, `[data-testid=link-child]`
- 메인 외 모든 화면: `[data-testid=home-button]` — 첫 화면 안에 보이고, 누르면 `index.html`로 간다.
- 어르신 첫 화면: `[data-testid=menu-card]`(3개 이하, 안에 `[data-testid=menu-name]`), `[data-testid=more-menus]`("다른 메뉴 보기")
  → 카테고리 그리드 `[data-testid=category-tile]`(6개 이하)
- 어르신 주문: 카드 선택 → 확인 화면 `[data-testid=btn-order]`("주문하기")
- 두 화면 공통 상태: `[data-testid=order-status]` + `data-status="received|cooking|delivering|arrived"`
- 두 화면 공통 주문자: `[data-testid=ordered-by]` + `data-ordered-by="parent|guardian"` (+ 사람이 읽는 문구)
- 보호자 화면: 상태 변경 배너 `[data-testid=status-banner]`, 대리 주문 시작 `[data-testid=guardian-order-start]`
  → `[data-testid=menu-card]` 선택 → `[data-testid=guardian-btn-order]`
- 어르신 화면의 대리 주문 알림: `[data-testid=proxy-order-notice]` (메뉴 이름, "○시쯤" 도착 시각, 글자 24px 이상)
- 상태는 `Date.now()` 기준으로 계산하고 `setInterval`/`storage` 이벤트로 새로고침 없이 갱신한다 (e2e는 가짜 시계로 시간을 앞당긴다).
- 시나리오: S1 메인→어르신→추천→주문→메인 복귀 / S2 어르신 주문→보호자 화면 상태·본인 주문 / S3 보호자 대리 주문→어르신 알림 /
  S4 모든 화면 메인 버튼(막다른 길) / S5 배달중·도착까지 실시간 변경 + 보호자 배너

## v2-6. 브라우저 검증 의무
- `python3 scripts/e2e.py`는 스크립트 안에서 임시 웹서버를 빈 포트에 띄우고 끝나면 반드시 끈다. 8절의 "웹 서버 실행 금지"는
  에이전트가 직접 서버를 띄우는 것을 금지하는 뜻이며, e2e.py 실행은 허용된다.
- 캡처는 `company/artifacts/qa/screens/run_<n>/`(390×844), 결과는 같은 폴더의 `result.json`, `summary.md`.
- developer는 넘기기 전에, ux-tester는 검증 때, Manager는 G3 요청 전에 e2e를 실행한다.
- **Manager는 G3를 올리기 전에 반드시 e2e를 직접 실행해 S1~S5 전부 PASS를 확인하고, 캡처를 3장 이상 Read로 직접 열어 본 뒤
  그 경로를 G3 요청과 briefing_G3.md에 첨부한다. e2e가 하나라도 실패하면 G3를 올리지 않는다.**
- ux-tester 보고서에는 "시뮬레이션이라 실제 사용자 테스트를 대신하지 못한다"는 문장을 넣는다.
- 에이전트는 밤샘 중 패키지(Playwright 포함)를 설치하지 않는다. e2e.py가 "도구 오류"를 내면 BLOCKED로 두고 CEO에게 알린다.

## v2-7. QA 독립성
- QA 판정은 세 가지가 모두 통과해야 PASS: **Dev 테스트 + QA 자체 테스트 + e2e 결과(ux-tester 보고서)**.
- qa-tester는 `company/artifacts/qa/tests/`에 node로 `mock_api.js`의 추천 함수·상태 전이·주문자 기록을 **실제로 실행해 보는** 동작 테스트를 직접 쓴다.
  코드 문자열만 확인하는 테스트는 인정하지 않는다.
- qa-tester(`qa_<n>.md`)와 ux-tester(`ux_<n>.md`) 보고서는 **본인이 파일로 쓴다.** Manager가 대신 쓰면 그 사실을 파일 머리·decisions.md·log_task notes에 남긴다.
- **파일 이름 규칙**: Claude Code는 서브에이전트가 이름이 `report`·`summary`·`findings`·`analysis`로 시작하는 `.md` 파일을 쓰는 것을 막는다
  (내장 규칙 `^(REPORT|SUMMARY|FINDINGS|ANALYSIS).*\.md$`, 대소문자 무시). v1 QA 보고서(`report_1.md`)가 이 때문에 막혔다.
  서브에이전트 산출물은 이 이름을 쓰지 않는다. (4절의 `qa/report_<n>.md`는 v2부터 `qa/qa_<n>.md`로 바뀐다. Manager가 쓰는 `company/report.md`는 해당 없음.)
- 최신 QA 판정 = 번호가 가장 큰 `qa_<n>.md`의 첫 줄. v1의 `report_1.md`는 참고용 기록이다.

## v2-8. CEO 부담 줄이기 — 브리핑 형식
게이트마다 Manager가 `company/ceo/briefing_G<n>.md`를 한 장으로 쓴다:
```
# G<n> 브리핑 — <제목>
결론: <한 줄>
화면: (캡처 3장 이내, 상대 경로 링크) ../artifacts/qa/screens/run_<n>/<파일>.png
결정할 질문: 1) ... 2) ...   (최대 2개)
권고안: ...
승인 문구 (approvals.md에 그대로 붙여넣기):
  상태: APPROVED
  피드백: <권고안대로 진행>
```
- 출처 확인, 문서 불일치 정리 같은 잡무는 CEO에게 올리지 않고 담당 에이전트(fact-checker, product-planner 등)에게 맡긴다.
- CEO 응답이 없을 때 잠정 진행(PROVISIONAL)하는 5절 규칙은 유지한다. 단 G3는 e2e가 전부 통과해야만 올릴 수 있다.

## v2-9. v2 작업 흐름
1. CEO 결정 반영(approvals.md 확인) → v2 카드 작성 (fact-check, design, PRD 개정, Dev, UX, QA, G3 재요청, 보고서)
2. fact-checker(통계 검증)와 designer(SVG·tokens·design.md)는 병렬 가능
3. product-planner가 prd/screens/acceptance를 R1~R4·e2e 계약·fact_check 결과로 개정 (G2가 APPROVED이므로 새 게이트 없이 진행, decisions.md에 기록)
4. developer 구현 → ux-tester(e2e·캡처·페르소나) → qa-tester(3종 판정) → FAIL이면 재작업 (최대 3회)
5. QA PASS → Manager가 e2e 직접 실행·캡처 확인 → G3 재요청 + briefing_G3.md
6. P5: `company/report.md`를 v2 보고서로 새로 쓴다. **"v1 QA가 놓친 결함" 절**과 v1 대비 v2 지표 표(`python3 scripts/metrics.py`)를 반드시 넣는다.

## v2-10. 기록
- `python3 scripts/log_task.py`에 `"version":"v2"`를 넣는다 (생략하면 v2로 기록됨). `scripts/metrics.py`가 archive/v1과 v2를 나란히 비교한다.
- 파일 편집은 Edit/Write 도구로 한다. `sed -i`, `cat >> <<EOF`, 리다이렉트, `cd ... &&` 조합은 밤샘 권한 목록에 맞지 않아 자동 거부될 수 있다.

## v2-11. 밤샘 실행 설정
- 밤샘 권한·보호 장치는 `.claude/overnight.settings.json`에 있다 (`run_overnight.sh`가 `--settings`로 적용).
  헌장, `.claude/`, `scripts/`, `archive/`, 자동 기록 로그는 수정 금지. 사람이 키트를 고칠 때는 이 설정이 적용되지 않는다.

## v2-12. v2 완료 조건 (10절을 대체)
아래를 모두 만족하면 Manager는 `company/STATUS`를 `DONE`으로 바꾼다:
- `company/report.md`가 v2 보고서다 (제목에 "v2", "v1 QA가 놓친 결함" 절과 v1 대비 v2 지표 표 포함)
- 최신 `qa_<n>.md` 판정 PASS (qa-tester 본인 작성), 최신 `ux_<n>.md` 판정 PASS
- 최신 e2e 실행(`company/artifacts/qa/screens/run_<n>/result.json`)이 S1~S5 전부 통과이고, 그 뒤로 제품 코드를 바꾸지 않았다
- `company/artifacts/research/fact_check.md`가 있다
- G3 재요청이 approvals.md에 있고(PROVISIONAL 또는 APPROVED), `company/ceo/briefing_G3.md`에 직접 확인한 캡처 경로가 있다

---

# v3 개정 (2026-10-25, CEO 지시) — v2 섹션과 앞 절보다 우선한다

v2(2026-10-25, 3사이클)는 R1~R4와 e2e S1~S5를 통과했고 CEO가 **G3 (v2 재요청)를 APPROVED**했다. v2 결과는 `archive/v2/`(company·product)와
git 태그 `v2`에 있다. v3는 **CEO2의 고령자 UI 선행연구 조사**(`company/inputs/ceo2_ui_research.md`)를 UI에 반영하는 개선판이다.
v2 산출물을 출발점으로 고친다. v2 기능(R1~R4, F1~F28 중 Must/Should)은 하나도 빼지 않는다.

## v3-1. CEO2 조사 → v3 UI 요구사항 (U1~U9)
| ID | 요구사항 | 근거 (CEO2 조사) | v2에서 확인된 문제 (archive/v2/e2e_v3criteria) |
|---|---|---|---|
| U1 | **얕고 넓은 메뉴**: "다른 메뉴 보기" 다음 화면에 메뉴 그림 카드(최대 6개)를 **바로** 보여준다. 카테고리 그리드 단계를 없애고, 카테고리는 카드 안 라벨이나 화면 안 구역 제목으로만 쓴다. 어르신이 메뉴를 고르는 경로는 "첫 화면 → (다른 메뉴 보기) → 메뉴 카드 → 확인 → 완료"의 한 줄이다. | 선형 탐색(Lee et al., 2024), 얕고 넓은 메뉴(Sheard, Noyes & Perfect, 2001) | v2는 첫 화면 → 카테고리 그리드 → 카테고리 화면(메뉴 1개뿐인 경우도 있음) → 확인 |
| U2 | **단일 경로**: 한 화면에서 같은 일을 하는 버튼이 둘 이상이면 하나로 합친다(예: 확인 화면의 "다시 고르기"와 "뒤로"). 같은 작업에 우회 경로를 만들지 않는다. "처음으로"(R1)는 모든 화면에 유지한다. | 단일 경로(Petrovčič et al., 2018) | 확인 화면에 "뒤로"와 "다시 고르기"가 함께 있음 |
| U3 | **현실감 있는 그림(스큐어모픽)**: 음식·그릇·상태 그림을 평면 선화 대신 실제 사물처럼 보이게 다시 그린다(그릇의 입체감, 음영·하이라이트, 재료 색과 질감, 바닥 그림자). 상태 그림도 실제 사물(주문서, 냄비와 불, 배달 오토바이·가방, 현관문 앞 봉투). designer가 직접 만든 SVG만 쓴다(사진·외부 이미지·CDN·브랜드 요소 금지, v2-3 유지). | 스큐어모픽 선호(Lee et al., 2024) | v2 그림은 단순 평면 선화 |
| U4 | **그림 + 글자**: 모든 그림·아이콘 옆에 보이는 글자 라벨을 붙인다(그림만 있는 버튼 금지). | Song et al., 2024; Lu et al., 2022 | v2는 대체로 지킴 — 유지 |
| U5 | **큰 터치 영역과 넓은 간격**: 터치 영역 60px 이상 유지, **버튼·카드 사이 간격 24px 이상**(9절 16px에서 확대). | Jin et al., 2007; Gomez-Hernandez et al., 2023 (24px 값은 설계 결정) | 카드 사이 16px |
| U6 | **큰 글씨와 높은 대비**: 화면의 **모든 글자 22px 이상**(시연 안내·보조 문구 포함), 핵심 문구(메뉴명, 상태, 알림)는 26px 이상. 글자 대비 4.5:1 이상 필수, 본문은 7:1 이상 목표. 한국어 단어가 중간에서 끊기지 않게 `body { word-break: keep-all; }`. v2 G2 조건의 Manager 판단(본문 크기 유지)은 이 근거로 대체한다. | 큰 글씨(예: 22pt)와 고대비(Yeh et al., 2020) | 시연 안내 20px, 단어 중간 줄바꿈(v2 낮음 결함 U-01) |
| U7 | **일상 언어**: 축약어·기호 나열·전문 용어 대신 짧은 일상 문장을 쓴다. 예: "시연용 · 실제 주문·결제 없음" → "연습용 화면이에요. 진짜 주문이나 결제는 되지 않아요" / "가상 카드 A (시연용)" → "자녀분이 등록한 카드" / "시연 처음부터 다시 하기" → "처음 상태로 되돌리기". 상태 이름 접수·조리중·배달중·도착(R3)은 유지하되 옆에 쉬운 설명 한 줄. | Sheard, Noyes & Perfect, 2001; Gomez-Hernandez et al., 2023 | "시연용 ·", "가상 카드 A (시연용)" |
| U8 | **화면 정보량 줄이기**: 각 화면에는 지금 할 일에 필요한 정보만 둔다. 어르신 확인 화면은 그림·메뉴명·가격·"자녀분 카드로 결제돼요" 한 줄과 [주문하기]만(주소·선호 문구는 보호자 화면으로). 핵심 행동 버튼(주문하기 등)은 스크롤 없이 첫 화면 안에 보인다. | Nahm et al., 2004 | 확인 화면에 주소·결제·선호 3줄, 일부 버튼·타임라인이 스크롤 아래(v2 낮음 결함 U-02~04) |
| U9 | **기능 보존**: 단순화를 이유로 기능을 빼지 않는다(주문 취소, 다른 메뉴, 대리 주문, 실시간 상태, 설정, 처음으로·뒤로 등 v2 기능 전부 유지). 줄이는 것은 기능이 아니라 상호작용 복잡도(탭 수, 화면 깊이, 한 화면의 선택지·글 양)다. "글자 크게" 토글 제외는 CEO G2 결정대로 유지(필요성은 v3 보고서에서 U6 결과와 함께 다시 검토). | Petrovčič et al., 2018 ("Smart but not adapted enough") | — |

## v3-2. 바뀌는 규칙
- v2-4 그림 예외 개정: 어르신 첫 화면은 큰 그림 카드 3개 이하 + "다른 메뉴 보기"(유지). "다른 메뉴 보기" 다음 화면은 **메뉴 카드** 최대 6개(카테고리 타일 아님).
  그 화면은 `<section class="screen more-menus">`로 표시한다(`scripts/ui_lint.py`가 6개 한도로 점검). 필터를 통과한 메뉴가 6개보다 많으면 추천 점수 순 상위 6개.
- 9절 수치 개정: 본문 글자 20px → **22px**(모든 글자), 버튼 간격 16px → **24px**. 터치 60px, 대비 4.5:1은 유지(본문 7:1 목표).
- e2e 계약(v2-5) 추가: "다른 메뉴" 화면의 카드도 `[data-testid=menu-card]`(안에 `[data-testid=menu-name]`)이고 누르면 바로 확인 화면(`[data-testid=btn-order]`)이 나온다.
  `[data-testid=category-tile]`은 더 이상 쓰지 않는다. 나머지 계약은 그대로.

## v3-3. 브라우저 검증 — S6 추가
`python3 scripts/e2e.py`에 **S6 (v3) 고령자 UI 수치 기준**이 추가됐다. 모든 캡처 화면에서:
글자 22px 이상, 터치 영역 60px 이상, 버튼 간격 24px 이상, 명암 대비 4.5:1 이상, `body` word-break `keep-all`,
확인 화면의 "주문하기"가 스크롤 없이 보임, "다른 메뉴 보기" 다음 화면에 메뉴 카드가 바로 나옴(카테고리 단계 없음).
- v2 앱 기준선: `archive/v2/e2e_v3criteria/` = 5/6 (S6 FAIL: 카테고리 단계, 20px 글자, 16px 간격, keep-all 없음).
- S6 수치는 자동 측정이다. ux-tester는 숫자 외에 **U2(중복 경로), U3(그림이 실제 사물처럼 보이는지), U7(쉬운 말), U8(정보량)**을 캡처로 직접 판단해 보고한다.
- QA PASS 조건(v2-7)의 e2e는 S1~S6 전부 통과를 뜻한다. G4는 e2e S1~S6 전부 통과 후에만 올린다.

## v3-4. 게이트 — G4
- **G4 — "v3 개선 UI로 사용성 테스트를 해도 되는가"**: QA PASS 후 Manager가 e2e를 직접 실행해 S1~S6 전부 PASS를 확인하고,
  캡처 3장 이상(어르신 첫 화면, "다른 메뉴" 화면, 확인 화면 또는 보호자 상태 화면)을 직접 열어 본 뒤 approvals.md와 `company/ceo/briefing_G4.md`(v2-8 형식)에 올린다.
- briefing_G4에는 **CEO2 조사 항목별 반영표**(U1~U9 | 무엇을 바꿨나 | 근거 캡처)를 짧게 넣는다.
- CEO 응답이 없으면 권고안대로 PROVISIONAL(5절 유지).

## v3-5. v3 작업 흐름
1. approvals.md 확인(G3 (v2 재요청) APPROVED, v3 지시) → v3 카드 작성 (T18~)
2. product-planner: prd/screens/acceptance를 U1~U9로 개정(수용 기준 추가, 각 기준을 S6 또는 ux 판단 항목과 연결). designer: U3 스큐어모픽 SVG 다시 그리기 + tokens(22px·24px 간격·대비) + design.md 개정. 둘은 병렬 가능
3. developer 구현 → ux-tester(e2e S1~S6 + U2·U3·U7·U8 판단) → qa-tester(3종 판정, S6 포함) → FAIL이면 재작업(최대 3회)
4. QA PASS → Manager가 e2e 직접 실행·캡처 확인 → G4 요청 + briefing_G4.md
5. P5: `company/report.md`를 **v3 보고서**로 새로 쓴다: v3에서 바꾼 것, **CEO2 조사 항목별 반영표(U1~U9, 출처 포함)**, v2→v3 화면 비교(캡처 경로),
   v1·v2·v3 지표 표(`python3 scripts/metrics.py`), 남은 한계. "v1 QA가 놓친 결함" 절은 v2 보고서(archive/v2/company/report.md)를 참조로 짧게 유지.

## v3-6. 기록
- `log_task.py`는 `"version":"v3"` (생략하면 v3). v3 작업은 CEO 지시(CEO2 조사 반영)에서 나왔으므로 `human_intervention: true`.
- 밤샘 설정은 `.claude/overnight.settings.json`(COMPANY_VERSION=v3). 헌장·.claude·scripts·archive 수정 금지(v2-11 유지).

## v3-7. v3 완료 조건 (v2-12를 대체)
아래를 모두 만족하면 Manager는 `company/STATUS`를 `DONE`으로 바꾼다:
- `company/report.md`가 v3 보고서다(제목에 "v3", CEO2 조사 반영표 U1~U9, v1·v2·v3 지표 표 포함)
- 최신 `qa_<n>.md` 판정 PASS(qa-tester 본인 작성), 최신 `ux_<n>.md` 판정 PASS(U2·U3·U7·U8 판단 포함)
- 최신 e2e 실행(`company/artifacts/qa/screens/run_<n>/result.json`)이 **S1~S6 전부 통과**이고, 그 뒤로 제품 코드를 바꾸지 않았다
- G4 요청이 approvals.md에 있고(PROVISIONAL 또는 APPROVED), `company/ceo/briefing_G4.md`에 직접 확인한 캡처 경로와 U1~U9 반영표가 있다

---

# v4 개정 (2026-11-05, CEO 지시: 교수님 피드백) — 모든 앞 섹션보다 우선한다

v3(2026-10-25, 4사이클)는 U1~U9와 e2e S1~S6을 통과했고 G4는 PROVISIONAL이다. 그 뒤 CEO가 직접 시연용 수정(나란히 보기 `split.html`, 상태 10초 간격)을 했다.
v3 결과는 `archive/v3/`와 git 태그 `v3`에 있다. **v4는 "제품을 만드는 회사"에서 "투자를 받는 회사"로 넓힌다.** 입력은 `company/inputs/v4_feedback.md`
(교수님 피드백 원문 + CEO 결정)다. 과제의 본뜻: **1인 창업자가 AI 조직으로 사업 도출 → 제품 → IR·피치덱 → 마케팅까지 해내고, 투자(funding)를 받을 수 있어야 한다.**
발표 청중은 **교수님 = 투자자**다. 모든 사업 산출물은 "이 사람이 투자하겠다고 말하게 하는가"로 판단한다.
v3 기능(R1~R4, U1~U9, split.html, 10초 상태 간격)은 하나도 빼지 않는다.

## v4-1. 조직표 (신규 4명, 총 12명)
| 역할 | 에이전트 이름 | 모델 | 산출물 위치 |
|---|---|---|---|
| **사업 전략 (신규)** | `business-strategist` | 기본 | `company/artifacts/business/` |
| **마케팅 (신규)** | `marketer` | sonnet | `company/artifacts/marketing/`, `product/landing/` |
| **IR·피치덱 (신규)** | `pitch-builder` | 기본 | `company/artifacts/pitch/` |
| **가상 사용자 테스트 (신규)** | `persona-tester` | sonnet | `company/artifacts/qa/persona/` |
| 기존 8명 | manager, researcher, fact-checker, product-planner, designer, developer, qa-tester, ux-tester | (v2-1과 같음) | (v2-1과 같음) |

경로 표기: v4 섹션에서 `business/`, `marketing/`, `pitch/`, `research/`, `qa/`와 `product/<문서>.md`(예: `product/ab_test_plan.md`)는 **`company/artifacts/` 아래**다.
`product/app/`, `product/landing/`, `product/tests/`만 저장소 루트 아래다.

## v4-2. 범위 개정 (2절·v2-3의 일부를 바꾼다)
- **공개 데이터는 실제로 가져온다.** 식품 영양성분(식품의약품안전처 식품영양성분 데이터베이스 등), 한국인 영양소 섭취기준, 질환별 식사 지침 같은
  공개 자료를 researcher가 웹에서 찾아 **수치와 출처 URL을 함께** `product/app/data/`에 넣는다. 앱은 런타임에 외부를 부르지 않는다(데이터는 파일로 넣음).
  찾지 못한 값은 지어내지 않는다. 비슷한 음식 값으로 대신하면 `"basis"`에 그렇게 적는다.
- **주문·결제·배송은 계속 모의다.** 배달의민족·쿠팡이츠·요기요에는 외부 서비스가 고객 대신 주문하는 공개 API가 없고, 앱 자동 조작은 약관 위반이다.
  그래서 **플랫폼 어댑터 구조 + 모의 어댑터 3개**로 "어느 플랫폼에도 붙는다"를 보여주고, 실제 연동에 필요한 것은 연동 명세서·제휴 제안서로 쓴다.
  앱 화면에는 실제 플랫폼 이름·로고를 쓰지 않는다(예: "가 배달앱", "나 배달앱", "다 배달앱"). 사업 문서·피치덱에서는 시장 설명을 위해 실제 회사 이름을 쓸 수 있다.
- 건강 기능은 **의료 조언이 아니다.** 화면과 문서에 "의사·영양사 상담을 대신하지 않아요"를 넣는다. 실제 개인 건강 정보는 쓰지 않는다(보호자가 고르는 질환 항목만).
- 사업 숫자(시장 규모, 매출 추정, 투자 수익 배수)는 **근거 있는 가정**으로만 만든다. 모든 추정치는 가정표와 계산식을 남기고, 확인된 사실과 추정을 구분한다.
  "보장" 같은 말을 쓰지 않는다. 투자 수익 배수는 보수·기준·낙관 3개 시나리오로 보여준다.

## v4-3. 사업 요구사항 B1~B5
| ID | 요구사항 | 산출물 | 담당 |
|---|---|---|---|
| B1 | **사업 모델 도출**: B2C(자녀 구독·건당 수수료) / B2B(배달 플랫폼에 "고령자 모드" 라이선스·API) / B2G(지자체·복지관 돌봄·식사 지원 사업) 중 **주력 모델을 하나 정하고 이유를 쓴다**(교수님 질문 "B2B, B2C 등 어떤 서비스가 될지 예상했는가"에 대한 답). 고객·지불자·사용자 구분, 비즈니스 모델 캔버스, 수익 구조, 단계별 확장 경로 | `business/business_model.md` | business-strategist |
| B2 | **왜 우리인가 (해자)**: "배달 플랫폼이 직접 하면 되지 않나"에 답한다. 플랫폼이 같은 기능을 만들 때 드는 기간·인력 추정(6개월 이상인지 근거와 함께), 우리만 가진 것(플랫폼 무관 어댑터, 실제 영양 데이터 기반 건강 맞춤, 고령자 UI 연구 근거와 검증 기록, 가족 연결 흐름, AI 조직으로 빠르게 고치는 속도 — 이 회사의 v1→v4 기록을 증거로), 플랫폼이 우리를 쓰는 편이 나은 이유 | `business/business_model.md`의 한 절 + `business/moat.md` | business-strategist |
| B3 | **시장·재무·투자 제안**: TAM/SAM/SOM(출처 있는 수치로 계산), 단위 경제(객단가·수수료·CAC·LTV 가정), 5년 매출·비용 추정(가정표 포함, 계산은 python으로 재현 가능하게), **투자 요청액·자금 사용처·마일스톤**, 투자자 수익(지분·예상 기업가치·회수 배수 3개 시나리오), 유사 기업 투자 사례 | `business/financials.md`, `business/financials.json`, `business/model.py` | business-strategist (+ researcher 조사, fact-checker 검증) |
| B4 | **IR 자료와 피치덱**: 사업계획서(IR 메모, 10쪽 이내)와 **PPTX 피치덱 12~16장**. **앞쪽 1~2장에 실제 상황을 보여주는 4컷 만화**(혼자 사는 어르신이 배달앱 앞에서 막히고, 멀리 사는 자녀가 걱정하는 장면 → 늘밥으로 해결)를 넣어 필요성을 보여준다. 이어서 문제 근거 수치, 해결(실제 앱 캡처), 시장, 사업 모델, 왜 우리인가, 검증(A/B·가상 사용자 테스트·e2e), 재무, **투자 요청과 예상 리턴("투자해 주세요")**, 팀(사람 2명 + AI 조직), 마무리. 슬라이드마다 발표 대본(노트) | `pitch/ir_memo.md`, `pitch/neulbab_pitch.pptx`, `pitch/build_deck.py`, `pitch/comic/*.svg·png`, `pitch/render/` | pitch-builder (+ designer 만화) |
| B5 | **마케팅**: 출시 전략(GTM) — 타깃(구매자=자녀, 사용자=어르신, 채널 파트너=복지관·지자체·플랫폼), 채널별 계획과 예산·CAC 가정, 출시 캠페인, 홍보 문구, **랜딩 페이지**(`product/landing/index.html`, 정적, 외부 리소스 금지, 고령자 UI 원칙 적용), 홍보 카드 SVG 3장 이상 | `marketing/gtm.md`, `marketing/assets/`, `product/landing/` | marketer |

## v4-4. 제품 요구사항 H·P·AB·UT·L
- **H 건강 맞춤 추천 (domain adaptation)**:
  - `product/app/data/nutrition.json`: `{"menus": {"<메뉴id>": {"kcal":…, "sodium_mg":…, "sugars_g":…, "protein_g":…, "potassium_mg":…, "basis":"1인분 기준·어떤 식품 값을 썼는지", "sources":[{"name":…, "url":"https://…"}]}}}` — **모든 메뉴**에 있어야 하고 출처 URL이 있어야 한다.
  - `product/app/data/health_rules.json`: `{"conditions": [{"id":"hypertension", "label":"혈압이 높아요", "note":"싱겁게 드시도록 골랐어요", "limits": {"sodium_mg": {"max": …}}, "requireTags": […], "sources":[{"name":…, "url":"https://…"}]}]}` — **3개 이상**(예: 고혈압, 당뇨, 콩팥병, 씹기 어려움). `limits`의 키는 nutrition.json의 키와 같다. 기준값은 출처가 있는 1끼 기준이다(하루 기준을 끼니로 나눴으면 그렇게 적는다).
  - 보호자 설정에 건강 상태 선택 `[data-testid=opt-health]`(설정 필드 `healthConditions: ["<id>", …]`). 추천과 "다른 메뉴"는 고른 조건의 `limits`·`requireTags`를 **절대 넘지 않는다**(알레르기 규칙처럼 완화 금지). 조건마다 지키는 메뉴가 1개 이상 있도록 메뉴를 보강해도 된다(designer가 그림 추가).
  - 어르신 첫 화면에 쉬운 말 안내 `[data-testid=health-note]`(예: "혈압을 생각해서 싱겁게 드시도록 골랐어요"). 보호자 화면에는 메뉴별 영양 수치와 출처를 볼 수 있게 한다.
- **P 플랫폼 어댑터**:
  - `product/app/data/platforms.json`: `{"platforms": [{"id":"pa", "label":"가 배달앱", "adapter":"adapters/pa.js", …}]}` — **3개 이상**.
  - `product/app/adapters/`: 공통 인터페이스(메뉴 조회 → 주문 생성 → 상태 조회 → 취소)를 지키는 모의 어댑터. 플랫폼마다 응답 형식을 일부러 다르게 만들고 어댑터가 늘밥 형식으로 바꾼다(실제 연동 때 바뀌는 부분이 어댑터뿐임을 보여주는 것이 목적).
  - 보호자 설정 필드 `platform: "<id>"`. 주문 기록에 `platform`과 어댑터가 돌려준 `platformOrderId`를 남긴다. 보호자 화면에 `[data-testid=order-platform]`(플랫폼 label 포함).
  - `company/artifacts/business/integration_spec.md`: 실제 플랫폼이 열어 줘야 할 API(대리 주문·결제 위임·상태 웹훅·메뉴 영양 정보), 데이터 흐름, 개인정보·보안 고려, 연동 일정 추정. `business/partnership_proposal.md`: 플랫폼에 보내는 제휴 제안서(2쪽).
- **AB 디자인 A/B 테스트**:
  - A안 = 현재 v3 화면. B안 = **가설이 있는 다른 디자인**(예: 한 화면에 한 메뉴만 크게 보여주고 "이걸로 할게요 / 다른 거 볼래요"로 넘기기, 또는 사진 같은 큰 그림+음성 안내 문구 등). product-planner와 designer가 가설·차이점·측정 지표를 `product/ab_test_plan.md`에 먼저 쓴다.
  - 앱은 `localStorage.neulbab_variant`(`"a"`|`"b"`, 없으면 `"a"`)로 디자인을 바꾼다. URL `?variant=b`로 열면 그 값을 저장한다. 메인에 A안·B안 링크를 둔다. **B안도 e2e 계약(v2-5, v3-2, 아래 S7·S8)을 그대로 지킨다**(`menu-card`, `menu-name`, `btn-order`, `home-button` 등).
  - **실제 사람 설문 키트**: `company/artifacts/research/ab_survey.md`(보여줄 화면 캡처 경로, 설문 문항 — 선호·이해도·자신감 5점 척도와 이유, 표본·모집 방법, 분석 방법). 설문은 CEO(사람)가 실제 사람에게 돌린다. 에이전트는 결과를 지어내지 않는다.
- **UT 에이전트 가상 사용자 테스트**:
  - persona-tester가 페르소나 **6명 이상**(어르신 4명 이상: 나이·시력·손떨림·디지털 경험·질환을 다양하게, 보호자 2명 이상)으로 **A안과 B안을 모두** 실제 브라우저에서 과제를 수행한다
    (Playwright로 `file://` 경로를 열거나 캡처를 보며 단계별로 판단). 과제: 본인 주문, "다른 메뉴"에서 고르기, 주문 취소, 보호자 설정(건강·플랫폼)과 대리 주문, 상태 확인.
  - 기록: 과제 성공/실패, 탭 수, 망설인 지점, 소리 내어 생각하기(think-aloud) 메모, 페르소나 관점 SUS 10문항 점수, A/B 선호와 이유.
  - 결과: `company/artifacts/qa/persona/persona_<n>.md` + `persona_<n>.json`. **"LLM 시뮬레이션이라 실제 사용자 테스트를 대신하지 못한다"**를 반드시 쓴다.
  - Manager는 이 결과와 ux 판단으로 **기본 디자인(A 또는 B)을 정하고** decisions.md에 근거를 남긴다. 실제 사람 설문 결과가 나오면 다시 정한다.

- **L 실제 앱처럼 동작 (CEO 추가 지시 2026-11-05)**: 데모는 **로그인부터 시작해 실제 모바일 앱처럼** 동작해야 한다. 서버가 없는 프로토타입이므로 계정·세션은 브라우저 저장소의 **모의 인증**이지만,
  사용자가 겪는 흐름은 진짜 앱과 같아야 한다. 실제 개인정보·실제 비밀번호를 받지 않는다(화면에 "연습용 계정" 안내).
  - **흐름**: 시작 화면(앱 이름·그림, 잠깐 보였다 넘어감) → 로그인 화면 `login.html`(`[data-testid=login-screen]`): "보호자로 시작"`[data-testid=login-role-guardian]` / "어르신으로 시작"`[data-testid=login-role-parent]`.
    - 보호자: 아이디 `[data-testid=input-login-id]`·비밀번호 `[data-testid=input-login-password]`·`[data-testid=btn-login]`, 틀리면 `[data-testid=login-error]`(쉬운 말). 회원가입 `[data-testid=link-signup]` → 가입(이름·아이디·비밀번호) →
      **부모님 등록과 6자리 가족 코드 발급** → 첫 설정(주소·결제·건강·플랫폼) → 보호자 홈. 로그인하면 `child.html`로 간다.
    - 어르신: 아이디·비밀번호 없이 **보호자가 알려준 6자리 가족 코드**를 큰 숫자 키패드(`[data-testid=keypad-0]`~`keypad-9`, 지우기 포함)로 넣고 `[data-testid=btn-login]` → `parent.html`. 한 번 들어오면 **계속 로그인 유지**(다시 묻지 않음).
  - **로그인 전 보호**: 세션 없이 `index.html`·`parent.html`·`child.html`을 열면 로그인 화면이 보이거나 `login.html`로 간다(메뉴·주문 정보가 보이면 안 됨).
  - **세션 저장소 계약**: `localStorage.neulbab_session = {"guardian": {"id": …} | 없음, "parent": {"familyCode": …} | 없음, "loggedInAt": …}`. 한 기기에서 두 역할이 동시에 로그인될 수 있다(시연·split.html용).
    두 역할이 모두 로그인돼 있으면 `index.html`은 지금처럼 `link-parent`·`link-child`를 보여주는 시연 허브다. e2e S1~S8은 이 세션을 심고 시작하고, S9는 빈 상태에서 로그인 흐름을 직접 누른다.
  - **데모 계정**: `product/app/data/demo_accounts.json` = `{"guardian": {"id": "…", "password": "…", "name": …}, "parent": {"familyCode": "6자리", "name": …}}`. 데모 보호자로 로그인하면 `sample_settings.json` 설정이 연결돼 있어야 한다.
    로그인 화면에 "연습용 계정으로 둘러보기" 안내(데모 아이디·코드 표시)를 둔다. 새로 가입한 계정도 같은 기기 안에서 실제로 동작해야 한다(가입 → 로그인 → 코드로 어르신 연결).
  - **앱다운 화면**: 보호자 화면은 아래 탭 내비게이션(홈·주문 내역·알림·내 정보 — `[data-testid=nav-my]` 안에 로그아웃 `[data-testid=btn-logout]`), 주문 내역 목록, 알림함, 화면 전환 애니메이션(짧게), 앱 아이콘과
    `manifest.webmanifest`·theme-color(홈 화면에 추가 가능). 어르신 화면은 U1~U9 그대로 단순하게 유지하고 탭을 늘리지 않는다(로그아웃은 보호자가 대신 하거나 숨은 메뉴).
  - 모든 새 화면도 R1(처음으로 — 로그인 화면은 예외), U5·U6(22px·60px·24px·대비), keep-all, 쉬운 말을 지킨다. e2e S6은 S9 캡처도 함께 잰다.

## v4-5. 브라우저 검증 — S7·S8·S9, A/B
- `python3 scripts/e2e.py`에 **S7(건강 맞춤: 질환마다 보이는 모든 카드가 nutrition.json 수치로 기준 충족, health-note 보임, 출처 URL 있음)**과
  **S8(플랫폼 어댑터: 플랫폼마다 주문 기록에 platform·platformOrderId, 보호자 화면에 order-platform)**이 추가됐다.
- **S9(L 앱처럼 로그인: 로그인 전 화면 막기, 틀린 비밀번호 안내, 보호자 데모 로그인 → child.html, 어르신 키패드 가족 코드 로그인 → 추천 카드, 로그인 유지, 로그아웃)**이 추가됐다(2026-11-05).
- `python3 scripts/e2e.py --variant b`는 B안으로 같은 검사를 한다. **A안과 B안 모두 S1~S9 전부 통과**해야 한다.
- v3 앱 기준선: `archive/v3/e2e_v4criteria/` = 6/8 (S7·S8 데이터와 기능 없음, S9는 기준선 측정 뒤 추가).
- ux-tester는 A·B 각각 캡처를 보고 v3의 U2·U3·U7·U8 판단을 하고, H의 안내 문구가 쉬운 말인지도 본다.
- 랜딩 페이지(`product/landing/`)는 e2e 대상이 아니다. marketer가 직접 열어 보거나(Playwright로 캡처) ux-tester가 한 번 본다.

## v4-6. 피치덱 제작 규칙
- `pitch/build_deck.py`(python-pptx)로 만든다. 다시 실행하면 같은 덱이 나와야 한다(숫자는 `business/financials.json`에서 읽는다).
- 16:9, 슬라이드마다 핵심 메시지 한 문장(제목) + 그림·숫자 위주, 글은 최소. 한국어 글꼴은 서버에 있는 것(예: "Noto Sans CJK KR", "NanumGothic")을 쓴다.
- 만화: designer가 4컷을 SVG로 직접 그리고(`pitch/comic/`), `python3 scripts/svg2png.py <svg> <png>`로 PNG를 만들어 넣는다. 실제 인물·브랜드를 닮게 그리지 않는다.
- 앱 화면은 e2e 캡처(`company/artifacts/qa/screens/run_<n>/`)를 쓴다. 차트는 python으로 PNG를 만들거나 python-pptx 차트를 쓴다.
- **완성 후 반드시 `python3 scripts/render_deck.py company/artifacts/pitch/neulbab_pitch.pptx`로 렌더링하고, 슬라이드 PNG를 전부 Read로 열어**
  글자 넘침·겹침·잘림·빈 슬라이드가 없는지 확인한다. 문제를 고친 뒤 다시 렌더링한다. 확인 결과를 `pitch/deck_check.md`에 슬라이드별로 쓴다.
- 피치덱과 IR 메모의 모든 숫자는 fact-checker가 `research/fact_check_v4.md`에서 출처·계산과 대조한다. 틀린 숫자가 있으면 고친 뒤 게이트를 올린다.

## v4-7. 게이트 — G5, G6
- **G5 — "이 사업 모델과 투자 제안(주력 모델, 투자 요청액)으로 IR을 만들어도 되는가"**: B1~B3와 fact_check_v4(사업 숫자 부분)가 끝나면 올린다.
  `company/ceo/briefing_G5.md`: 주력 모델과 이유, 투자 요청액·사용처, 3개 시나리오 리턴, "왜 우리인가" 3줄.
- **G6 — "이 IR 자료·피치덱으로 투자 발표를 해도 되는가"**: 피치덱 렌더 확인 + fact-check 통과 + 제품 QA PASS(A·B 모두 e2e S1~S9 PASS) 후 올린다.
  Manager가 직접 e2e(A·B)를 돌리고, 슬라이드 PNG 3장 이상(만화, 사업 모델, 투자 요청)을 Read로 직접 열어 본 뒤 `briefing_G6.md`에 경로를 첨부한다.
- CEO 응답이 없으면 권고안대로 PROVISIONAL(5절 유지). 단 **투자 요청액·주력 모델 같은 사업 결정은 PROVISIONAL로 진행하되 보고서와 브리핑에 "CEO 확정 필요"라고 표시**한다.

## v4-8. v4 작업 흐름 (권장 순서 — 서로 의존하지 않으면 병렬)
1. approvals.md·v4_feedback.md 확인 → v4 카드 작성(T25~)
2. **조사(병렬)**: researcher — (a) 시장 규모·고령 1인 가구·실버푸드/배달 시장·유사 기업 투자 사례 `research/market_v4.md`, (b) 공개 영양 데이터와 질환별 식사 기준 → `nutrition.json`·`health_rules.json` 초안과 `research/health_data.md`, (c) 배달 플랫폼 연동 현황(공개 API·제휴 형태·B2B 사례) `research/platforms.md`
3. **사업(병렬 가능)**: business-strategist B1~B3 → fact-checker(사업 숫자) → **G5**. 같은 때에 product-planner(prd/screens/acceptance v4 + ab_test_plan) · designer(B안 디자인, 새 메뉴 그림, 4컷 만화 SVG)
4. developer: H·P·AB·L 구현 + Dev 테스트 + e2e A·B → ux-tester(A·B) → persona-tester(A·B 가상 사용자 테스트) → qa-tester(3종 판정, A·B 모두 S1~S9). FAIL이면 재작업(최대 3회). 이어서 Manager가 기본 디자인 결정
5. marketer: GTM·랜딩·홍보 카드 (사업 모델이 나온 뒤 언제든)
6. pitch-builder: IR 메모 + 피치덱(만화, 실제 캡처, 재무 차트, persona 결과) → 렌더 확인 → fact-checker(덱 숫자) → 고침
7. Manager: e2e A·B 직접 실행, 슬라이드 확인 → **G6** + briefing_G6.md
8. P5: `company/report.md`를 **v4 보고서**로 새로 쓴다: 교수님 피드백 항목별 대응표(각 항목 → 무엇을 했나 → 산출물 경로), 사업 요약(주력 모델·투자 요청·리턴),
   A/B·가상 사용자 테스트 결과와 기본 디자인 결정, v1~v4 지표 표(`python3 scripts/metrics.py`), 남은 한계(실제 사람 설문 미실시, 실제 플랫폼 연동은 제휴 필요 등), CEO가 할 일.

## v4-9. 기록
- `log_task.py`는 `"version":"v4"`(생략하면 v4), v4 작업은 CEO 지시에서 나왔으므로 `"human_intervention": true`.
- `phase` 값: 사업 `PB`, 마케팅 `PM`, 피치 `PI`, 그 외는 기존(P1~P5).
- 밤샘 설정 `.claude/overnight.settings.json`(COMPANY_VERSION=v4). 헌장·`.claude/`·`scripts/`·`archive/`·`company/inputs/` 수정 금지.
- 서브에이전트 파일 이름 규칙(v2-7: report/summary/findings/analysis로 시작하는 .md 금지)은 그대로다.

## v4-10. v4 완료 조건 (v3-7을 대체)
아래를 모두 만족하면 Manager는 `company/STATUS`를 `DONE`으로 바꾼다 (v4는 연속 실행하지 않는다 — DONE이면 실행기가 멈춘다):
- `company/report.md`가 v4 보고서다(제목에 "v4", 교수님 피드백 대응표, v1~v4 지표 표 포함)
- `business/business_model.md`(주력 모델 결정과 이유, 왜 우리인가), `business/financials.md`·`financials.json`(투자 요청·3개 시나리오 리턴), `business/integration_spec.md`, `business/partnership_proposal.md`가 있다
- `pitch/neulbab_pitch.pptx`(12~16장, 앞쪽에 4컷 만화)와 `pitch/ir_memo.md`, `pitch/deck_check.md`(렌더 확인)가 있고, `research/fact_check_v4.md`에 "틀린 수치 0"이 기록돼 있다
- `marketing/gtm.md`와 `product/landing/index.html`이 있다
- `product/ab_test_plan.md`, `research/ab_survey.md`, 최신 `qa/persona/persona_<n>.md`(A·B, 6명 이상)가 있고 기본 디자인 결정이 decisions.md에 있다
- 최신 `qa_<n>.md` PASS, 최신 `ux_<n>.md` PASS, **A안과 B안의 최신 e2e가 모두 S1~S9 전부 통과**이고 그 뒤로 `product/app`을 바꾸지 않았다
- G5·G6 요청이 approvals.md에 있고(PROVISIONAL 또는 APPROVED) `briefing_G5.md`·`briefing_G6.md`가 있다

# v5 개정 (2026-11-06, CEO 지시: 31장 발표 자료 + 마케팅팀·홍보부 신설) — 모든 앞 섹션보다 우선한다

v4(2026-11-05, 10사이클)는 완료 조건 v4-10을 모두 채웠다(16장 덱, e2e A·B S1~S9, G5·G6 PROVISIONAL). v4 결과는 `archive/v4/`와 git 태그 `v4`에 있다.
**v5의 목표: CEO가 준 31장 발표 구성(`company/inputs/v5_deck_outline.md`)을 빈칸 없이 채운 투자 발표 자료를 만든다.**
기존 에이전트가 맡을 수 있는 슬라이드는 기존 에이전트가, 브랜드·성장 마케팅·홍보(대외 메시지·조직 이야기·도식·시연)는 새 부서가 맡는다.
서비스 이름은 **밥마중**으로 바뀐다(입력 문서 3절). v4까지의 기능·검증(R1~R4, U1~U9, H·P·AB·UT·L, e2e S1~S9)은 하나도 빼지 않는다.

## v5-1. 조직표 (신규 2개 부서, 신규 5명, 총 17명)
| 부서 | 역할 | 에이전트 이름 | 모델 | 산출물 위치 |
|---|---|---|---|---|
| **마케팅팀 (신설)** | 팀장 · GTM·랜딩·홍보 카드 (기존 marketer가 팀장) | `marketer` | sonnet | `company/artifacts/marketing/`, `product/landing/` |
| 마케팅팀 | **브랜드 매니저 (신규)** — 네이밍·로고·슬로건·디자인 콘셉트·이름 변경 점검 | `brand-manager` | inherit | `company/artifacts/marketing/brand/` |
| 마케팅팀 | **그로스 마케터 (신규)** — 초기 고객 확보 퍼널·제휴 채널·AI 기반 마케팅 실험 | `growth-marketer` | sonnet | `company/artifacts/marketing/growth/` |
| **홍보부 (신설)** | **홍보부장 (신규)** — 발표 스토리라인·AI 조직 이야기·최종 피치·보도자료·예상 질문·발표 대본 | `pr-lead` | inherit | `company/artifacts/pr/` |
| 홍보부 | **비주얼 스토리텔러 (신규)** — 조직도·프로세스·아키텍처·여정·로드맵 도식(SVG→PNG) | `visual-storyteller` | inherit | `company/artifacts/pr/visuals/` |
| 홍보부 | **시연 프로듀서 (신규)** — 시나리오별 실제 화면 시연 자료·시연 대본·백업 | `demo-producer` | sonnet | `company/artifacts/pr/demo/` |
| 기존 12명 | manager, researcher, fact-checker, product-planner, designer, developer, qa-tester, ux-tester, business-strategist, pitch-builder, persona-tester (+ marketer는 위) | | (v4-1과 같음) | (v4-1과 같음) |

- 부서장(marketer, pr-lead)은 자기 부서 산출물이 서로 맞는지(이름·슬로건·숫자·말투) 마지막에 한 번 맞춰 본다. 부서원끼리도 파일로만 주고받는다(6절).
- 경로 표기: v5 섹션의 `marketing/`, `pr/`, `pitch/`, `business/`, `research/`, `qa/`, `product/<문서>.md`는 **`company/artifacts/` 아래**다. `product/app/`, `product/landing/`, `product/server/`, `product/tests/`만 저장소 루트 아래다.

## v5-2. 슬라이드 담당표 (31장 — 슬라이드 하나에 주 담당 1명)
| # | 제목(원문 그대로) | 주 담당 | 협력 (그림·자료) | 주요 근거 |
|---|---|---|---|---|
| 1 | 밥마중: 따뜻한 밥 한 끼, 가족이 챙겨 드려요 | brand-manager | pr-lead(한 줄 소개) | brand/ |
| 2 | 한 끼의 식사가 걱정되는 가족들 | designer | — | pitch/comic/ (이름 밥마중으로 갱신) |
| 3 | 문제 정의: 고령자의 식사 관리 공백 | researcher | — | research/market*.md, proposal |
| 4 | 왜 지금 해결해야 하는가? | researcher | visual-storyteller(추세 차트) | research/market_v4.md (+보강) |
| 5 | 기존 서비스는 무엇을 놓치고 있는가? | researcher | business-strategist | research/competitors.md, platforms.md |
| 6 | 밥마중: 식사 주문을 가족 돌봄으로 연결하다 | product-planner | — | product/prd.md |
| 7 | 하나의 서비스, 두 명의 사용자 | product-planner | demo-producer(캡처) | prd, e2e 캡처 |
| 8 | 누가 고객이고 누가 비용을 지불하는가? | business-strategist | — | business_model.md (**B2C·B2B·B2B2C 비교표 + 초기 시장 선정**) |
| 9 | 시장 규모와 사업 기회 | business-strategist | growth-marketer(진입 전략) | financials, market_v4 |
| 10 | 수익 모델과 예상 경제성 | business-strategist | visual-storyteller(손익분기 차트 가능) | financials.json, model.py (**손익분기 시나리오**) |
| 11 | 왜 기존 배달 플랫폼이 직접 만들지 않을까? | business-strategist | — | moat.md |
| 12 | 밥마중의 브랜드 아이덴티티 | brand-manager | designer(디자인 토큰) | brand/ |
| 13 | 시니어를 위한 UI/UX 설계 원칙 | designer | — | design.md, ui_guidelines, U1~U9 |
| 14 | 어르신과 보호자를 위한 맞춤형 UI | designer | demo-producer(최신 캡처) | e2e 캡처 |
| 15 | 사용자 여정과 서비스 이용 흐름 | product-planner | visual-storyteller(여정 도식) | prd, screens |
| 16 | AI 기반 디자인 A/B 테스트 | ux-tester | designer(시안 캡처) | ab_test_plan, ab_survey, ux_*.md |
| 17 | AI 에이전트를 활용한 사용자 테스트 | persona-tester | — | qa/persona/, 고친 결함(decisions·board) |
| 18 | AI 에이전트가 함께 만드는 1인 스타트업 | pr-lead | visual-storyteller(조직도) | 헌장 조직표, metrics |
| 19 | AI 기반 창업 프로세스: 아이디어부터 투자 유치까지 | pr-lead | visual-storyteller(프로세스 도식) | tasks.jsonl, board, v5_deck_outline 4절(버전 기록) |
| 20 | AI 코딩 개발 환경과 협업 방식 | developer | visual-storyteller(협업 흐름) | 헌장, .claude/agents, e2e·QA 기록 |
| 21 | 밥마중의 시스템 아키텍처 | developer | visual-storyteller(아키텍처 도식) | product/server/, product/app/ |
| 22 | 백엔드 설계와 핵심 기능 구현 | developer | — | product/server/ (BE) |
| 23 | AI 기반 개발의 효율성과 기술적 타당성 | pr-lead | developer(기술 제약 메모) | metrics.py, archive/v*/ 지표, dev_notes_v5 |
| 24 | 밥마중의 서비스 통합 구조 | developer | visual-storyteller(통합 도식) | BE 연동, adapters, integration_spec |
| 25 | 실제 서비스 시연 | demo-producer | — | pr/demo/ |
| 26 | 서비스 검증 및 사업화 가능성 분석 | qa-tester | business-strategist(경제적 타당성) | qa_*, ux_*, persona, e2e, financials |
| 27 | 플랫폼 확장 및 경쟁우위 확보 전략 | business-strategist | — | integration_spec, partnership_proposal, health_data |
| 28 | 초기 고객 확보 및 마케팅 전략 | growth-marketer | marketer(GTM) | marketing/gtm.md, growth/ |
| 29 | 투자 유치 제안 및 자금 활용 계획 | business-strategist | — | financials |
| 30 | 사업 성장 로드맵과 예상 투자 수익 | business-strategist | visual-storyteller(로드맵) | financials |
| 31 | Why 밥마중? — 투자해야 하는 이유 | pr-lead | — | 앞 30장 전체 |

## v5-3. 슬라이드 원고 규칙 (모든 주 담당 공통)
- 주 담당은 `company/artifacts/pitch/slides/s<NN>.md`(두 자리, s01~s31)를 쓴다. pitch-builder는 이 원고로만 덱을 만든다(원고에 없는 내용을 지어 넣지 않는다).
- 원고 형식 (이 머리말 그대로):
  ```
  # S<NN> | <원문 제목 그대로>
  섹션: <00~04> <섹션 이름>
  담당: <agent> (협력: <agent, …> 또는 없음)
  핵심 메시지: <한 문장 — 슬라이드 부제로 들어간다>
  ## 본문
  (글은 3줄 이내. 또는 숫자 카드 최대 4개 "큰 숫자 | 설명", 또는 표 최대 5행×4열)
  ## 그림
  <저장소 루트 기준 PNG 경로 | 설명>  (여러 개 가능, 없으면 "없음")
  ## 숫자
  | 값 | 뜻 | 출처(파일 또는 URL) | 실측/추정/가정 |
  ## 발표 대본
  (30~60초, 존댓말 구어체)
  ```
- 숫자는 반드시 `## 숫자` 표에 출처와 함께 적는다. 추정·가정은 그렇게 표시한다. 가상 사용자(LLM) 결과는 "가상 사용자 시뮬레이션"이라고 쓴다.
- 그림 PNG는 16:9 슬라이드에 들어갈 크기(가로 1600px 안팎)로 만들고, 만든 사람이 Read로 열어 잘림·겹침·한글 깨짐이 없는지 확인한다.
- 원문 제목은 바꾸지 않는다. 내용이 제목에 못 미치면(예: 실제 사용자 반응이 아직 없음) 빈칸으로 두지 말고 "지금 있는 근거 + 예정"으로 정직하게 쓴다.

## v5-4. 제품 요구사항 — 이름 변경(N)과 프로토타입 백엔드(BE)
- **N 이름 변경**: brand-manager가 `marketing/brand/brand_guide.md`(이름·로고·슬로건·색·말투)와 `marketing/brand/rename_checklist.md`(어느 파일에 "늘밥"이 남아 있는지 grep 목록)를 먼저 만든다.
  developer는 `product/app/`(화면 글자·title·manifest·아이콘 글자·주석), marketer는 `product/landing/`·`marketing/assets/`, designer는 만화·앱 아이콘을 "밥마중"으로 바꾼다.
  **저장소 키(`neulbab_*`)와 `data-testid`는 바꾸지 않는다.** 완료 기준: `grep -rn "늘밥" product/app product/landing company/artifacts/marketing/assets company/artifacts/pitch/comic` 결과 0줄(로고 SVG 포함).
- **BE 프로토타입 백엔드** (developer): `product/server/`에 **Python 표준 라이브러리만**(http.server, sqlite3, json, hashlib 등) 쓰는 백엔드. 외부 패키지 금지.
  - 기능: 보호자 가입·로그인(비밀번호는 salt+해시 저장, 연습용 계정만), 부모님 등록·6자리 가족 코드 발급, 어르신 코드 로그인, 보호자 설정(주소·결제 표시값·건강·플랫폼), 메뉴·추천(앱과 같은 규칙과 데이터 파일 사용), 식사 주문 생성·상태 진행·취소, 보호자 알림 목록, 플랫폼 어댑터(모의 3종, 서버 쪽 구현).
  - 저장: SQLite 파일(`product/server/data/bapmajung.db`, 테스트는 임시 파일). 스키마는 `product/server/schema.sql`, API 목록은 `product/server/API.md`(경로·요청·응답 예).
  - 앱 연동: `product/app/`은 **지금처럼 file://·localStorage 모드로 그대로 동작해야 한다**(e2e 계약). 서버가 앱을 정적 파일로 같이 서빙할 때(같은 출처에서 `/api/health`가 응답할 때)만 서버 모드로 API를 쓴다.
  - 테스트: `product/server/tests/`(unittest, 서버를 테스트 안에서 스레드로 띄우고 끝나면 끈다) — API 전부 + 보호자 가입→코드→어르신 로그인→주문→상태→알림 전체 시나리오.
    `product/tests/test_backend_integration.py`: Playwright로 서버 모드 앱을 열어 보호자 로그인→어르신 주문→보호자 화면 상태 확인까지 실제로 누른다. 두 테스트 모두 `python3`로 실행해 통과.
  - **에이전트는 서버를 터미널에 띄워 둔 채로 두지 않는다**(테스트 안에서만 띄우고 끈다). 실행 방법은 `product/server/README.md`에 사람용으로 쓴다.
  - 실제 결제·실제 주문·실제 플랫폼 호출·실제 개인정보는 없다(2절·v4-2 유지).
- 이름 변경과 BE로 `product/app`이 바뀌면 v4 검증 사슬을 다시 돈다: Dev 테스트 + e2e A·B S1~S9 → ux-tester → qa-tester(PASS 조건에 BE 테스트 2종 추가).

## v5-5. 새 부서 산출물
- 마케팅팀 (`company/artifacts/marketing/`)
  - brand-manager: `brand/brand_guide.md`, `brand/logo.svg`·`logo.png`(가로형), `brand/logo_mark.svg`·`.png`(아이콘형), `brand/slogan.md`(후보 5개 이상과 고른 이유), `brand/rename_checklist.md`, 슬라이드 s01·s12.
  - growth-marketer: `growth/growth_plan.md`(첫 6개월 퍼널: 인지→방문→사전 신청→첫 주문→유지, 채널별 유입·전환·CAC **가정**은 business 문서와 맞춤, 제휴 채널: 복지관·지자체·보험·통신사 등 실제 사례는 출처 URL), 
    `growth/ai_marketing.md`(AI로 만든 광고 문구 변형과 대상별 메시지, **가상 페르소나 반응 시뮬레이션**은 시뮬레이션이라고 표시, 실제 집행 시 측정 계획), 슬라이드 s28.
  - marketer(팀장): `gtm.md` 이름 변경·growth와 맞춤, 랜딩·홍보 카드 이름 변경과 캡처 갱신, 부서 산출물 일관성 점검 메모 `marketing/team_check.md`.
- 홍보부 (`company/artifacts/pr/`)
  - pr-lead: `storyline.md`(31장 흐름 — 장마다 한 문장, 섹션 연결 문장, 15분 발표 시간 배분), `press_release.md`(보도자료 1쪽), `investor_qna.md`(투자자 예상 질문 15개 이상과 답, 근거 파일),
    `presenter_script.md`(31장 대본 통합본 — 원고 대본을 모아 말투·길이를 맞춤, 장별 예상 초), 슬라이드 s18·s19·s23·s31, s01 한 줄 소개 협력.
  - visual-storyteller: `visuals/` 아래 도식 SVG+PNG — 최소 org_chart(18), process(19), dev_workflow(20), architecture(21), integration(24), user_journey(15), roadmap(30), 그리고 요청받은 차트. 목록 `visuals/index.md`(파일 | 쓰는 슬라이드 | 근거).
    직접 그린 SVG만(외부 이미지·이모지 금지), 밥마중 브랜드 색, `python3 scripts/svg2png.py`로 PNG.
  - demo-producer: `demo/` — 시나리오 3개 이상(어르신 2번 터치 주문, 보호자 가입→가족 코드→어르신 연결, 건강 조건 맞춤 + 다른 플랫폼 주문, 보호자 상태·알림)의 단계별 실제 캡처(Playwright, file:// 또는 BE 테스트와 같은 방식),
    한 장에 들어갈 시나리오 이어 붙인 그림, `demo/demo_script.md`(라이브 시연 순서·말할 것·실패하면 보여줄 백업 그림), 슬라이드 s25. 영상(webm/mp4)은 선택.

## v5-6. 피치덱 (pitch-builder)
- `pitch/build_deck_v5.py` → `pitch/bapmajung_pitch.pptx`: **정확히 31장**, 순서·제목은 v5-2 그대로. 머리띠에 섹션 번호·이름, 부제에 핵심 메시지, 노트에 발표 대본(presenter_script.md가 있으면 그 문장).
  밥마중 로고·색은 brand_guide를 따른다. 원고(slides/s<NN>.md)와 그림 경로만 쓰고, 숫자는 원고의 `## 숫자` 표에 있는 것만 쓴다.
- 렌더 확인: `python3 scripts/render_deck.py company/artifacts/pitch/bapmajung_pitch.pptx` → `pitch/render/slide-NN.png` 31장 **전부 Read로 열어** 확인 → `pitch/deck_check_v5.md`(번호 | 제목 | 확인 결과 | 고친 것).
  render_deck.py가 같은 폴더의 옛 PNG를 지우지 않으면 v4 덱 렌더와 섞이지 않게 확인한다.
- 숫자 목록 `pitch/deck_numbers_v5.md`. fact-checker가 `research/fact_check_v5.md`에 원고·덱·IR 메모의 숫자를 대조하고 "틀린 수치 0"을 기록해야 G7을 올린다.
- `pitch/ir_memo.md`는 이름 변경·B2B2C 비교·BE를 반영해 고친다(10쪽 이내 유지).

## v5-7. 게이트 — G7
- **G7 — "밥마중 31장 발표 자료로 투자 발표를 해도 되는가"**: 31장 렌더 확인 + fact_check_v5 "틀린 수치 0" + QA PASS(A·B e2e S1~S9 + BE 테스트 2종) + 이름 변경 grep 0줄 후 올린다.
  Manager가 직접 e2e(A·B)와 BE 테스트를 돌리고, 슬라이드 PNG 5장 이상(1, 2, 12, 21, 29, 31 중)을 Read로 열어 본 뒤 `company/ceo/briefing_G7.md`에 경로를 첨부한다.
- CEO 응답이 없으면 PROVISIONAL(5절). 이름 변경은 CEO 결정이므로 BLOCKED 대상이 아니다.

## v5-8. v5 작업 흐름 (서로 의존하지 않으면 병렬)
1. v5 입력·approvals 확인 → v5 카드(T58~) 작성: 슬라이드 원고 카드는 담당자별로 묶는다(예: "business-strategist s08~s11·s27·s29·s30").
2. **병렬 1**: brand-manager(브랜드·로고·이름 변경 목록, s01·s12) ∥ developer(BE 구현 + 테스트) ∥ pr-lead(storyline 초안 — 장별 한 문장으로 다른 담당에게 방향 제공) ∥ researcher(s03~s05 원고, 필요한 보강 조사)
3. **병렬 2**: business-strategist(B2B2C 비교 추가, 손익분기, s08~s11·s27·s29·s30) ∥ product-planner(s06·s07·s15) ∥ designer(만화·아이콘 이름 변경, s02·s13·s14) ∥ growth-marketer(growth 2종, s28) ∥ visual-storyteller(도식 1차)
4. developer: 이름 변경(N) 적용 + BE 앱 연동 → Dev 테스트·BE 테스트·e2e A·B → ux-tester → (필요 시 persona-tester 짧은 재확인) → qa-tester. FAIL이면 재작업(최대 3회). marketer: 랜딩·카드 이름 변경 + gtm 갱신 + team_check.
5. 개발 결과로 원고: developer(s20~s22·s24 + dev_notes_v5 기술 제약), ux-tester(s16), persona-tester(s17), qa-tester(s26), demo-producer(시연 자료, s25), visual-storyteller(남은 도식)
6. pr-lead: s18·s19·s23·s31 + press_release·investor_qna·presenter_script(31장 원고가 다 모인 뒤)
7. pitch-builder: build_deck_v5 → 렌더 31장 확인 → fact-checker(fact_check_v5) → 고침 → 재렌더
8. Manager: e2e A·B·BE 테스트 직접 실행, 슬라이드 확인 → **G7** + briefing_G7.md
9. P5: `company/report.md`를 **v5 보고서**로 새로 쓴다: 31장 담당·산출물 표(장 → 담당 → 원고·그림 경로), 신설 부서가 한 일, 이름 변경 결과, BE 요약, v1~v5 지표 표(`python3 scripts/metrics.py`), 한계, CEO가 할 일.

## v5-9. 기록
- `log_task.py`는 `"version":"v5"`, `"human_intervention": true`(CEO 지시에서 나온 작업). `phase`: 사업 PB, 마케팅 PM, 홍보 PR, 피치 PI, 그 외 P1~P5.
- 밤샘 설정 `.claude/overnight.settings.json`(COMPANY_VERSION=v5). 헌장·`.claude/`·`scripts/`·`archive/`·`company/inputs/` 수정 금지. 서브에이전트 파일 이름 규칙(v2-7)은 그대로다.

## v5-10. v5 완료 조건 (v4-10을 대체)
아래를 모두 만족하면 Manager는 `company/STATUS`를 `DONE`으로 바꾼다:
- `pitch/slides/s01.md`~`s31.md` 31개가 모두 있고, 각 원고에 담당·핵심 메시지·본문·숫자 표(숫자가 있으면)·발표 대본이 있다
- `pitch/bapmajung_pitch.pptx`가 **31장**이고 `pitch/deck_check_v5.md`에 31장 모두 확인 기록, `research/fact_check_v5.md`에 "틀린 수치 0"
- 마케팅팀: `marketing/brand/`(brand_guide, logo·logo_mark SVG·PNG, slogan, rename_checklist), `marketing/growth/`(growth_plan, ai_marketing), 갱신된 `gtm.md`, `team_check.md`
- 홍보부: `pr/storyline.md`, `pr/press_release.md`, `pr/investor_qna.md`, `pr/presenter_script.md`, `pr/visuals/`(index.md + 도식 7종 이상), `pr/demo/`(demo_script.md + 시나리오 캡처)
- `product/server/`(schema.sql, API.md, README.md, tests) + `product/tests/test_backend_integration.py` 통과, 이름 변경 grep 0줄
- 최신 `qa_<n>.md` PASS, 최신 `ux_<n>.md` PASS, A·B 최신 e2e S1~S9 전부 통과이고 그 뒤로 `product/app`을 바꾸지 않았다
- G7 요청이 approvals.md에 있고(PROVISIONAL 또는 APPROVED) `briefing_G7.md`가 있다, `company/report.md`가 v5 보고서다
