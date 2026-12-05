# 밥마중 v5 보고서: 31장 투자 발표 자료 (마케팅팀·홍보부 신설)

작성: Manager, 2026-11-06 (v5 Cycle 8). 이전 보고서는 `archive/v4/company/report.md`(v4), `archive/v3/`, `archive/v2/`에 있습니다.
v5에서는 CEO가 준 31장 발표 구성(`company/inputs/v5_deck_outline.md`)을 빈칸 없이 채웠습니다. 서비스 이름은 "늘밥"에서 **"밥마중"**으로 바꿨습니다.
조직은 17명입니다. 기존 12명에 신설 마케팅팀(brand-manager, growth-marketer)과 신설 홍보부(pr-lead, visual-storyteller, demo-producer)를 더했습니다.
v4까지의 기능(R1~R4, U1~U9, H·P·AB·UT·L, e2e S1~S9)은 하나도 빼지 않았습니다.
경로 `pitch/`, `pr/`, `marketing/`, `business/`, `research/`, `qa/`는 `company/artifacts/` 아래에 있습니다.

## 1. 31장 담당·산출물 표
덱은 `pitch/bapmajung_pitch.pptx`(정확히 31장)이고 `pitch/build_deck_v5.py`로 빌드했습니다. 렌더는 `pitch/render/slide-01.png`~`slide-31.png`이고, 31장을 확인한 기록은 `pitch/deck_check_v5.md`에 있습니다. 원고는 `pitch/slides/s<NN>.md`입니다.

| # | 제목 | 주 담당 | 원고 | 주요 그림 |
|---|---|---|---|---|
| 1 | 밥마중: 따뜻한 밥 한 끼, 가족이 챙겨 드려요 | brand-manager | s01.md | marketing/brand/logo.png |
| 2 | 한 끼의 식사가 걱정되는 가족들 | designer | s02.md | pitch/comic/comic_4cut.png |
| 3 | 문제 정의: 고령자의 식사 관리 공백 | researcher | s03.md | 숫자 카드 |
| 4 | 왜 지금 해결해야 하는가? | researcher | s04.md | pr/visuals/trend_aging.png |
| 5 | 기존 서비스는 무엇을 놓치고 있는가? | researcher | s05.md | 비교표 |
| 6 | 밥마중: 식사 주문을 가족 돌봄으로 연결하다 | product-planner | s06.md | 표 |
| 7 | 하나의 서비스, 두 명의 사용자 | product-planner | s07.md | qa/screens/run_3 캡처 |
| 8 | 누가 고객이고 누가 비용을 지불하는가? | business-strategist | s08.md | B2C·B2B·B2B2C 비교표 |
| 9 | 시장 규모와 사업 기회 | business-strategist | s09.md | pr/visuals/tam_sam_som.png |
| 10 | 수익 모델과 예상 경제성 | business-strategist | s10.md | pr/visuals/breakeven_chart.png |
| 11 | 왜 기존 배달 플랫폼이 직접 만들지 않을까? | business-strategist | s11.md | pr/visuals/build_vs_adopt.png |
| 12 | 밥마중의 브랜드 아이덴티티 | brand-manager | s12.md | marketing/brand/logo_mark.png |
| 13 | 시니어를 위한 UI/UX 설계 원칙 | designer | s13.md | qa/screens/run_3/34_S6_more_confirm.png |
| 14 | 어르신과 보호자를 위한 맞춤형 UI | designer | s14.md | qa/screens/run_3·run_4 캡처 |
| 15 | 사용자 여정과 서비스 이용 흐름 | product-planner | s15.md | pr/visuals/user_journey.png |
| 16 | AI 기반 디자인 A/B 테스트 | ux-tester | s16.md | run_3·run_4 A·B 캡처 |
| 17 | AI 에이전트를 활용한 사용자 테스트 | persona-tester | s17.md | qa/persona/run_2 캡처 |
| 18 | AI 에이전트가 함께 만드는 1인 스타트업 | pr-lead | s18.md | pr/visuals/org_chart.png |
| 19 | AI 기반 창업 프로세스 | pr-lead | s19.md | pr/visuals/process.png |
| 20 | AI 코딩 개발 환경과 협업 방식 | developer | s20.md | pr/visuals/dev_workflow.png |
| 21 | 밥마중의 시스템 아키텍처 | developer | s21.md | pr/visuals/architecture.png |
| 22 | 백엔드 설계와 핵심 기능 구현 | developer | s22.md | 표 |
| 23 | AI 기반 개발의 효율성과 기술적 타당성 | pr-lead | s23.md | 숫자 카드 |
| 24 | 밥마중의 서비스 통합 구조 | developer | s24.md | pr/visuals/integration.png |
| 25 | 실제 서비스 시연 | demo-producer | s25.md | pr/demo/sc1_strip.png 등 |
| 26 | 서비스 검증 및 사업화 가능성 분석 | qa-tester | s26.md | pr/visuals/validation_steps.png |
| 27 | 플랫폼 확장 및 경쟁우위 확보 전략 | business-strategist | s27.md | 표 |
| 28 | 초기 고객 확보 및 마케팅 전략 | growth-marketer | s28.md | pr/visuals/growth_funnel.png |
| 29 | 투자 유치 제안 및 자금 활용 계획 | business-strategist | s29.md | pr/visuals/use_of_funds.png |
| 30 | 사업 성장 로드맵과 예상 투자 수익 | business-strategist | s30.md | pr/visuals/roadmap.png |
| 31 | Why 밥마중? — 투자해야 하는 이유 | pr-lead | s31.md | 로고 + 표 |

숫자 목록은 `pitch/deck_numbers_v5.md`에 있습니다. 숫자 검증은 `research/fact_check_v5.md`에서 했습니다. 처음 208건을 대조했을 때 틀린 수치 1건(S25 "약 40초" → 30초)과 표시 보완 7건이 나왔고, T88~T97에서 고쳤습니다. **T96 재확인에서 틀린 수치 0**이 나왔습니다. 확인 불가 3건(GrandPad 가격, 배민 안내서 약 10만 명, 칼륨 700mg)은 원고에 약한 근거로 표시돼 있습니다. IR 메모 `pitch/ir_memo.md`도 이름 변경, B2B2C 비교, BE를 반영해 고쳤습니다.

## 2. 신설 부서가 한 일
- **마케팅팀** (팀장 marketer)
  - brand-manager: `marketing/brand/brand_guide.md`, `logo.svg/png`, `logo_mark.svg/png`, `slogan.md`(후보 6개 중 "따뜻한 밥 한 끼, 가족이 챙겨 드려요"를 고름), `rename_checklist.md`
  - growth-marketer: `marketing/growth/growth_plan.md`(6개월 퍼널, 채널별 CAC 가정, 복지관·지자체·통신사 제휴 사례와 출처), `growth/ai_marketing.md`(가상 페르소나 반응은 시뮬레이션이라고 표시함)
  - marketer: `marketing/gtm.md`를 갱신하고 랜딩·홍보 카드의 이름을 바꿈. `marketing/team_check.md`에서 17항목의 일관성을 점검함
- **홍보부** (부장 pr-lead)
  - pr-lead: `pr/storyline.md`(31장, 905초 배분), `pr/press_release.md`, `pr/investor_qna.md`(19문), `pr/presenter_script.md`(895초)
  - visual-storyteller: `pr/visuals/`에 도식과 차트를 만듦. 조직도, 프로세스, 개발 흐름, 아키텍처, 통합, 여정, 로드맵, TAM, 손익분기, 퍼널, 자금 사용처, 추세, 검증 4단계가 있고 목록은 `index.md`
  - demo-producer: `pr/demo/`에 시나리오 4개(17컷), 시나리오별 이어 붙인 그림 4장, `demo_script.md`(백업 그림 포함)

## 3. 이름 변경(N)과 백엔드(BE)
- **이름 변경**: 화면 글자, title, manifest, 아이콘, 랜딩, 홍보 카드, 만화를 "밥마중"으로 바꿨습니다. 저장소 키(`neulbab_*`)와 `data-testid`는 그대로 뒀습니다. `grep -rn "늘밥" product/app product/landing company/artifacts/marketing/assets company/artifacts/pitch/comic` 결과는 **0줄**입니다(Manager가 Cycle 8에 직접 확인함).
- **BE**: `product/server/`는 Python 표준 라이브러리(http.server, sqlite3, hashlib)만 씁니다. API 23개, 테이블 6개이고, 문서로 `schema.sql`, `API.md`, `README.md`가 있습니다.
  - 기능: 보호자 가입·로그인(salt+해시), 가족 코드, 어르신 코드 로그인, 설정, 추천, 주문·상태·취소, 알림, 모의 어댑터 3종
  - 앱 동작: file://로 열면 지금처럼 localStorage 모드로 돌아가고, 서버가 함께 서빙할 때만 서버 모드가 됩니다(`product/app/server_sync.js`).
  - 테스트(Manager가 Cycle 8에 직접 실행): 서버 unittest **20/20 OK**, Playwright 통합 테스트 `product/tests/test_backend_integration.py` **13/13 PASS**

## 4. 검증 결과
| 항목 | 결과 | 경로 |
|---|---|---|
| Dev 테스트 | 160/160 | `product/tests/run_tests.py` (T66) |
| QA | qa_5 **PASS**(qa-tester 본인 작성). 자체 동작 테스트 309, 결함 0 | `qa/qa_5.md` |
| UX | ux_5 **PASS**(ux-tester 본인 작성), 낮음 6건 | `qa/ux_5.md` |
| 가상 사용자 | persona_2: 6명, A·B 과제 29/29 성공, SUS(6명 전체) A 78.3·B 82.1. **LLM 시뮬레이션이라 실제 사용자 테스트를 대신하지 못함** | `qa/persona/persona_2.md` |
| e2e (Manager 직접, G7 전) | A안 **run_5 S1~S9 9/9**, B안 **run_6 9/9**. 최소 글자 22px, 터치 64px, 대비 7.22:1 | `qa/screens/run_5/`, `run_6/` |
| 기본 디자인 | B안 유지(v4 결정, persona_2에서도 B 선호). 실제 사람 설문 뒤 다시 정함 | `logs/decisions.md` |

run_5·run_6 뒤로 `product/app`은 바꾸지 않았습니다.

## 5. 게이트 결정
| 게이트 | 상태 | 비고 |
|---|---|---|
| G1 / G2 | APPROVED (CEO) | G2는 조건부 승인 |
| G3 | REJECTED → (v2 재요청) APPROVED (CEO) | v1에서 막다른 길이 발견돼 v2에서 e2e를 도입함 |
| G4 | PROVISIONAL | v3 고령자 UI |
| G5 / G6 | PROVISIONAL | 사업 모델·v4 덱. **주력 B2B·시드 4억 원은 CEO 확정 필요** |
| **G7** | **PROVISIONAL** (Cycle 8) | 31장 덱으로 발표해도 되는가. 브리핑: `company/ceo/briefing_G7.md`. Manager가 직접 연 슬라이드: 01·02·12·21·29·31 |

## 6. v1~v5 지표 (`python3 scripts/metrics.py`, 2026-11-06 Cycle 8, T78 기록 전 시점)
| 지표 | v1 | v2 | v3 | v4 | v5 |
|---|---|---|---|---|---|
| 업무 수행률 | 100% | 100% | 100% | 100% | 100% |
| QA 1회차 통과율 | 100% | 100% | 100% | 88% | 100% |
| 재작업 기록 | 0 | 0 | 0 | 1 | 0 |
| 평균 시도 | 1.11 | 1.0 | 1.0 | 1.0 | 1.03 |
| 사람 개입(기록 수) | 0 | 8 | 7 | 34 | 40 |
| e2e 통과율(최신 실행) | 0% | 100% | 100% | 100% | 100% |
| e2e 실행 / 전부 통과 | 1 / 0 | 5 / 4 | 4 / 4 | 12 / 12 | 6 / 6 |
| 추정 비용 (USD) | $7.21 | $10.16 | $12.91 | $49.69 | $44.16 |
| 시간 (분, 사이클 합) | 16.7 | 28.3 | 22.5 | 83.0 | 17.2 |
| 사이클 수 | 4 | 3 | 4 | 10 | 8 |
| 작업 수 | 9 | 8 | 7 | 33 | 39 (+T78 = 40) |

- v5의 "사람 개입"은 CEO 지시에서 나온 기록 수입니다. 사람이 직접 손댄 횟수가 아닙니다.
- v5 시간 17.2분은 실행기가 남긴 기록만 합한 값이라 실제보다 짧을 수 있습니다(사이클 8회 중 오류 1회).
- 덱 19·23장은 v5 값을 "발표 직전 metrics 값으로 교체"로 표시해 두었습니다. 발표 직전에 이 표의 v5 열(또는 그때 다시 돌린 값)을 넣으면 됩니다(decisions.md Cycle 8).

## 7. v1 QA가 놓친 결함 (요약)
v1은 QA가 PASS였지만, CEO가 브라우저에서 1분 만에 막다른 길을 찾았습니다(부모 화면에서 메인으로 돌아갈 수 없음). 이 일로 v2부터 실제 브라우저 e2e(S1~S5)와 QA 3종 판정을 도입했고, 이후 S6~S9를 더했습니다. 자세한 내용은 `archive/v2/company/report.md`와 `archive/v1/e2e_posthoc/`에 있습니다.

## 8. 잘한 점과 한계
- 잘한 점:
  - 원고 → 조립 → 렌더 → 숫자 검증 → 담당자 수정 → 재빌드 사슬이 그대로 돌았습니다. 틀린 숫자 1건을 발표 전에 잡았습니다.
  - 8개 담당에게 병렬로 고치게 해 한 사이클 안에 끝냈습니다.
  - 새 부서 5명이 모두 첫 시도에 산출물을 냈습니다.
- 한계:
  - 실제 사람 설문, 실제 사용자 테스트, 실제 플랫폼 연동은 하지 않았습니다(제휴가 필요함).
  - 사업 숫자는 근거가 있는 가정입니다.
  - LibreOffice 렌더에서는 한글과 문장부호 사이에 빈칸이 보입니다.
  - 일부 표 글자가 11~12pt입니다.
  - 서브에이전트의 Bash와 rm 권한이 가끔 거부됐습니다(`pr/visuals/_t.*` 시험 파일이 남아 있음).
  - persona 결과의 낮음 결함 N1(데모 번호 노출)은 백로그로 남겼습니다.

## 9. CEO가 할 일
1. G7 결정(`company/ceo/briefing_G7.md`). **주력 B2B, 시드 4억 원, 지분 20% 확정**(G5·G6·G7 공통)
2. 발표 PC의 PowerPoint로 `pitch/bapmajung_pitch.pptx`를 열어 보기. 19·23장 v5 값 넣기
3. 창업자 수 표기와 "밥마중" 상표 확인, `pr/visuals/_t.*` 삭제
4. 실제 사람 A/B 설문(`research/ab_survey.md`) 실시
