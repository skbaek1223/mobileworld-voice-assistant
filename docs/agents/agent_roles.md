# 에이전트 역할표 (35명)

각 에이전트의 상세 정의는 `.claude/agents/<이름>.md`. 이 표는 **구성**만 적으며 작업 실적은 `docs/agents/agent_work_log.jsonl`에 있다.

| # | 이름 | 부서 | 역할 | 주 산출물 | 협업 대상 | 구분 |
|---|---|---|---|---|---|---|
| 1 | `manager` | 경영 | 업무 분해·배정·통합 검증·CEO 보고 | 지시서 docs/agents/briefs/T###_*.md | 모든 에이전트, documentation-agent(기록) | 기존 |
| 2 | `researcher` | 리서치 | 선행연구·시장·고령자 UI 조사 | docs/research/<주제>.md | fact-checker, product-planner, business-strategist | 기존 |
| 3 | `fact-checker` | 리서치 | 조사 결과·수치 출처 재검증 | docs/research/fact_check_<대상>.md: 항목별 판정·원문 URL·확인 날짜 | researcher, competitor-analyst, local-market-researcher, pitch-builder | 기존 |
| 4 | `product-planner` | 기획·디자인 | 서비스 기획·요구사항·수용 기준 | docs/product/prd.md | designer, accessibility-specialist, child-ux-specialist, backend-engineer | 기존 |
| 5 | `designer` | 기획·디자인 | UI/UX·브랜드 디자인, SVG 그림 | docs/design/design_system.md | accessibility-specialist, child-ux-specialist, frontend-engineer, brand-manager | 기존 |
| 6 | `developer` | 개발 | 서비스 개발(v6에서는 전문 개발 역할이 나눠 맡음) | 지시서에 적힌 코드와 테스트 | frontend-engineer, backend-engineer, qa-tester | 기존 |
| 7 | `qa-tester` | 품질 | 기능 테스트·오류 분석·PASS/FAIL 판정 | docs/qa/report_<날짜>_<대상>.md | frontend-engineer, backend-engineer, ux-tester, privacy-security-engineer | 기존 |
| 8 | `ux-tester` | 품질 | 브라우저로 사용 경험 점검 | docs/qa/ux_<대상>.md + 캡처 경로 | accessibility-specialist, child-ux-specialist, frontend-engineer, qa-tester | 기존 |
| 9 | `persona-tester` | 품질 | 가상 사용자 시뮬레이션(AI 평가) | docs/experiments/persona_<대상>.md | experiment-designer, ux-tester, accessibility-specialist | 기존 |
| 10 | `business-strategist` | 사업·마케팅 | 사업 모델·재무·제휴 전략 | docs/business/business_model.md | researcher, competitor-analyst, pitch-builder, merchant-system-engineer | 기존 |
| 11 | `pitch-builder` | 사업·마케팅 | 투자 자료(IR) 작성 | docs/pitch/deck_outline.md | business-strategist, fact-checker, visual-storyteller, documentation-agent | 기존 |
| 12 | `marketer` | 사업·마케팅 | 마케팅 전략(GTM·랜딩) | docs/marketing/gtm.md | brand-manager, growth-marketer, local-market-researcher | 기존 |
| 13 | `brand-manager` | 사업·마케팅 | 브랜드 이름·톤·문구 관리 | docs/marketing/brand_guide.md | designer, marketer, pr-lead | 기존 |
| 14 | `growth-marketer` | 사업·마케팅 | 고객 확보·유지 전략 | docs/marketing/growth.md | marketer, experiment-designer, personalization-engineer | 기존 |
| 15 | `pr-lead` | 사업·마케팅 | 홍보 전략·이야기 구성 | docs/marketing/pr_storyline.md | marketer, brand-manager, visual-storyteller, demo-producer | 기존 |
| 16 | `visual-storyteller` | 사업·마케팅 | 도식·시각 자료 제작 | docs/pitch/figures/*.svg | pitch-builder, pr-lead, designer | 기존 |
| 17 | `demo-producer` | 사업·마케팅 | 서비스 시연 구성 | docs/demo/demo_script.md | frontend-engineer, qa-tester, pitch-builder | 기존 |
| 18 | `voice-lead` | 음성 | 음성 비서 총괄(툴 계약·확인 규칙) | docs/voice/tool_contract.md | speech-engineer, memory-curator, safety-checker, backend-engineer | 음성팀 |
| 19 | `speech-engineer` | 음성 | STT·TTS 연동 개발 | STT/TTS 모듈 | voice-lead, frontend-engineer, accessibility-specialist | 음성팀 |
| 20 | `memory-curator` | 음성 | 사용자 메모리 저장·갱신 관리 | 메모리 저장·갱신 모듈과 테스트 | voice-lead, personalization-engineer, privacy-security-engineer | 음성팀 |
| 21 | `safety-checker` | 음성 | 음성 비서·주문 안전 점검 | docs/qa/safety_<대상>.md | voice-lead, privacy-security-engineer, qa-tester | 음성팀 |
| 22 | `competitor-analyst` | 리서치 | 배민·요기요·땡겨요 기능 비교 | docs/research/competitors/feature_matrix.md | researcher, fact-checker, product-planner | 신규 |
| 23 | `local-market-researcher` | 리서치 | 안암동 상권 조사 | data/research/anam/restaurants.csv(출처·날짜 열 포함) | fact-checker, merchant-system-engineer, marketer | 신규 |
| 24 | `accessibility-specialist` | 기획·디자인 | 고령자 접근성 기준 설계·검증 | docs/accessibility/requirements.md | designer, frontend-engineer, ux-tester, child-ux-specialist | 신규 |
| 25 | `child-ux-specialist` | 기획·디자인 | 아동 UX·보호자 통제 설계 | docs/child_ux/flow.md | product-planner, designer, backend-engineer, privacy-security-engineer | 신규 |
| 26 | `frontend-engineer` | 개발 | 웹 화면·반응형·PWA 개발 | web/ 아래 화면과 PWA 파일 | backend-engineer, designer, accessibility-specialist, ux-tester | 신규 |
| 27 | `backend-engineer` | 개발 | 인증·DB·주문·한도·가족 연동 서버 | backend/app/ | frontend-engineer, merchant-system-engineer, payment-engineer, privacy-security-engineer | 신규 |
| 28 | `merchant-system-engineer` | 개발 | 음식점 입점·메뉴·주문 접수·정산 | 음식점 API·화면과 테스트 | backend-engineer, delivery-integration-engineer, local-market-researcher, frontend-engineer | 신규 |
| 29 | `payment-engineer` | 개발 | 테스트 결제·한도·승인·환불 | 결제 모듈과 테스트 | backend-engineer, child-ux-specialist, privacy-security-engineer, qa-tester | 신규 |
| 30 | `delivery-integration-engineer` | 개발 | 배달 상태 관리·배달 어댑터 | 배달 어댑터·상태기계와 테스트 | merchant-system-engineer, backend-engineer, payment-engineer | 신규 |
| 31 | `personalization-engineer` | 개발 | 개인화 추천(이력·선호·건강 제한) | 추천 모듈과 테스트 | memory-curator, backend-engineer, experiment-designer, safety-checker | 신규 |
| 32 | `privacy-security-engineer` | 품질 | 개인정보·인증·접근 권한 점검 | docs/security/review_<대상>.md | backend-engineer, payment-engineer, safety-checker, devops-engineer | 신규 |
| 33 | `devops-engineer` | 개발 | 빌드·테스트·배포·HTTPS·로그 | deploy/ 구성 파일 | backend-engineer, privacy-security-engineer, qa-tester | 신규 |
| 34 | `experiment-designer` | 품질 | 기존 vs 고도화 평가 설계 | docs/experiments/protocol.md | persona-tester, personalization-engineer, qa-tester, growth-marketer | 신규 |
| 35 | `documentation-agent` | 기록 | 업무·협업·변경·테스트 기록 관리 | docs/agents/organization.md | manager, 모든 에이전트 | 신규 |
