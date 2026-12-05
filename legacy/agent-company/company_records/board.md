# 작업 보드

형식: `- T<번호> | <Phase> | <담당 agent> | <제목> | 상태: TODO/DOING/REVIEW/DONE/BLOCKED | 시도: n`
Manager만 수정합니다.

## P1 Research
- T1 | P1 | researcher | 시장·고령층 디지털 격차 조사 (market.md) | 상태: DONE | 시도: 1
- T2 | P1 | researcher | 경쟁 서비스 조사 (competitors.md) | 상태: DONE | 시도: 1
- T3 | P1 | researcher | 고령자 UI 선행연구·가이드라인 (ui_guidelines.md) | 상태: DONE | 시도: 1

## 게이트
- G1 | 리서치 근거로 기획 착수 | 상태: PROVISIONAL (CEO 부재, 권고안대로 진행)
- G2 | 명세로 개발 착수 | 상태: PROVISIONAL (CEO 부재, 권고안대로 진행)

## P2 Product
- T4 | P2 | product-planner | PRD(페르소나·사용자 흐름·MoSCoW) (prd.md) | 상태: DONE | 시도: 1
- T5 | P2 | product-planner | 화면 명세 (screens.md) | 상태: DONE | 시도: 1
- T6 | P2 | product-planner | 수용 기준 (acceptance.md) | 상태: DONE | 시도: 1

## P3 Dev
- T7 | P3 | developer | 정적 앱 구현(index/parent/child.html, style.css, mock_api.js, data/menus.json) + run_tests.py | 상태: DONE | 시도: 1

## P4 QA
- T8 | P4 | qa-tester | 테스트·ui_lint 실행, 수용 기준 대비 판정 (qa/report_1.md) | 상태: DONE | 시도: 2 (판정 PASS, 파일은 Manager 전사)

## 게이트 (계속)
- G3 | 사용성 테스트 배포 | 상태: PROVISIONAL (CEO 부재, 조건부 승인 권고안대로 진행)

## P5 Report
- T9 | P5 | manager | metrics.py 실행 + company/report.md 작성, 완료 조건 확인 후 STATUS=DONE | 상태: DONE | 시도: 1

---
# v2 (2026-10-25, CEO 결정 반영: G1 APPROVED · G2 APPROVED 조건부 · G3 REJECTED)
- G1 | 상태: APPROVED (CEO) / G2 | 상태: APPROVED 조건부 (CEO) / G3 | 상태: REJECTED (CEO) → v2 재작업

## v2 카드
- T10 | P1 | fact-checker | 제안서·리서치 통계 원문 검증 (research/fact_check.md) | 상태: DONE | 시도: 1
- T11 | P2 | designer | 카테고리·메뉴 SVG, 디자인 토큰, design.md (product/app/assets/, company/artifacts/product/design.md) | 상태: DONE | 시도: 1
- T12 | P2 | product-planner | prd/screens/acceptance v2 개정 (R1~R4, e2e 계약, fact_check 반영) | 상태: DONE | 시도: 1
- T13 | P3 | developer | v2 구현 (R1~R4, e2e 계약 data-testid, SVG 적용) + run_tests + e2e | 상태: DONE | 시도: 1 (run_tests 94/94, e2e run_3 5/5)
- T14 | P4 | ux-tester | e2e S1~S5 실행·캡처 확인·페르소나 점검 (qa/ux_<n>.md) | 상태: DONE | 시도: 1 (ux_1 PASS, run_4 5/5, 낮음 4)
- T15 | P4 | qa-tester | 3종 판정: Dev 테스트 + QA 동작 테스트 + e2e (qa/qa_<n>.md) | 상태: DONE | 시도: 1 (qa_1 PASS: Dev 94/94, QA 88/88, e2e 5/5)
- T16 | 게이트 | manager | e2e 직접 실행·캡처 3장 확인 → G3 재요청 + briefing_G3.md | 상태: DONE | 시도: 1 (run_5 5/5, 캡처 4장 확인)
- G3 (v2 재요청) | 사용성 테스트 배포 | 상태: PROVISIONAL (CEO 부재, 권고안대로 진행)
- T17 | P5 | manager | metrics.py + v2 report.md(v1 QA가 놓친 결함, v1 대비 지표) → STATUS=DONE | 상태: DONE | 시도: 1 (v2-12 조건 충족, STATUS=DONE)

---
# v3 (2026-10-25, CEO 지시: CEO2 고령자 UI 조사 반영 U1~U9) — G3 (v2 재요청) APPROVED (CEO)

## v3 카드
- T18 | P2 | product-planner | prd/screens/acceptance v3 개정 (U1~U9, S6·ux 판단 연결) | 상태: DONE | 시도: 1 (AC-V3-01~24, PA-M 신설, 문구 교체표 29항목)
- T19 | P2 | designer | U3 스큐어모픽 SVG 재작성 + tokens(22px·24px·대비) + design.md v3 | 상태: DONE | 시도: 1 (SVG 21개, design.md 9절)
- T20 | P3 | developer | v3 구현 (U1~U9, more-menus 화면, 쉬운 말) + run_tests + e2e S1~S6 | 상태: DONE | 시도: 1 (run_tests 112/112, ui_lint 0, e2e run_2 6/6)
- T21 | P4 | ux-tester | e2e S1~S6 + U2·U3·U7·U8 캡처 판단 (qa/ux_<n>.md) | 상태: DONE | 시도: 1 (ux_2 PASS, run_3 6/6, 낮음 4)
- T22 | P4 | qa-tester | 3종 판정(S6 포함) (qa/qa_<n>.md) | 상태: DONE | 시도: 1 (qa_2 PASS: Dev 112/112, QA 52/52, e2e run_3 6/6, 낮음 4)
- T23 | 게이트 | manager | e2e 직접 실행·캡처 3장 확인 → G4 요청 + briefing_G4.md(U1~U9 반영표) | 상태: DONE | 시도: 1 (run_4 6/6, 캡처 4장 직접 확인)
- G4 | v3 UI로 사용성 테스트 | 상태: PROVISIONAL (CEO 부재, 권고안대로 진행)
- T24 | P5 | manager | metrics.py + v3 report.md → STATUS=DONE | 상태: DONE | 시도: 1 (v3-7 조건 충족, run_4 이후 코드 변경 없음, STATUS=DONE)


---
# v4 (2026-11-05, CEO 지시: 교수님 피드백 반영 — 사업 모델·IR·피치덱·마케팅 + 건강 맞춤·플랫폼 어댑터·디자인 A/B·가상 사용자 테스트)
- G4 | 상태: PROVISIONAL (CEO 미결정, v4 진행에는 영향 없음)

## v4 카드
- T25 | P1 | researcher | 시장 규모·고령 1인 가구·실버푸드/배달 시장·유사 기업 투자 사례 (research/market_v4.md) | 상태: DONE | 시도: 1 (핵심 숫자 N1~N14, 투자 사례 7건, 확인 불가 항목 표시)
- T26 | P1 | researcher | 공개 영양 데이터·질환별 식사 기준 → product/app/data/nutrition.json·health_rules.json 초안 + research/health_data.md | 상태: DONE | 시도: 1 (JSON 유효, 조건 4개, 값은 USDA+논문 추정치·null 다수)
- T46 | P1 | researcher | nutrition.json null 값 보강(공공데이터포털 음식 영양성분 표준데이터 등 재시도) — T36 전에 | 상태: DONE | 시도: 1 (m05·m10·m11 채움(2차 사이트 경유), m12 null, 조건별 통과 3~5개)
- T27 | P1 | researcher | 배달 플랫폼 연동 현황(공개 API·제휴·B2B 사례) (research/platforms.md) | 상태: DONE | 시도: 1 (대리 주문 공개 API 미발견, "6개월"은 추정으로 처리)
- T28 | PI | designer | 피치덱 4컷 만화 SVG·PNG (pitch/comic/) | 상태: DONE | 시도: 1 (comic_4koma.png 16:9, Manager 직접 확인)
- T29 | PB | business-strategist | B1~B3 사업 모델·해자·재무·투자 제안 (business/business_model.md, moat.md, financials.md/.json, model.py) | 상태: DONE | 시도: 1 (주력 B2B, 시드 4억·지분 20%, 배수 0.22/2.26/10.92 — CEO 확정 필요)
- T30 | PB | business-strategist | 연동 명세서·제휴 제안서 (business/integration_spec.md, partnership_proposal.md) | 상태: DONE | 시도: 1 (어댑터 4함수·pa/pb/pc 응답 차이, 일정 23~31주 추정, 수익배분률 financials와 맞춤 필요)
- T31 | PB | fact-checker | 사업 숫자 검증 (research/fact_check_v4.md 1부) | 상태: DONE | 시도: 1 (72건: 확인 55·다름 2·불가 12·가정표시 3, 계산 오류 0)
- T47 | PB | business-strategist | fact_check_v4 1부 반영: W1·W2 수정, W3~W9 출처, X1~X5 불일치(제휴 파일럿 연동비, 수익배분률 명시 등) | 상태: DONE | 시도: 1 (재무 숫자 불변, fixes_T47.md)
- T32 | 게이트 | manager | G5 요청 + briefing_G5.md | 상태: DONE | 시도: 1 (G5 PROVISIONAL — 주력 모델·투자액 CEO 확정 필요)
- G5 | 사업 모델·투자 제안 | 상태: PROVISIONAL
- T48 | P2 | product-planner | L(로그인부터 앱처럼) 명세: prd/screens/acceptance에 로그인·회원가입·가족 연결·로그인 유지·로그아웃, S9 연결 (CEO 추가 지시) | 상태: DONE | 시도: 1 (F46~F59, AC-V4-L01~L23, 데모 demo/demo1234/246810)
- T49 | P2 | designer | L 화면 시각 명세(시작·로그인·어르신 키패드 가족 코드) design.md 보강 + 앱 아이콘 | 상태: DONE | 시도: 1 (v4-L 절, SVG 7·아이콘 PNG 2, tokens v4-L)
- T33 | P2 | product-planner | prd/screens/acceptance v4 (H·P·AB) + product/ab_test_plan.md | 상태: DONE | 시도: 1 (AC-V4-01~31, B안=한 번에 한 메뉴, design.md v4는 T34에서)
- T34 | P2 | designer | B안 디자인·새 메뉴 그림 (assets, design.md v4) | 상태: DONE | 시도: 1 (design.md 10절, v4 토큰, m13·배지 3·건강 아이콘; m13 영양 값 필요)
- T35 | P1 | researcher | 실제 사람 A/B 설문 키트 (research/ab_survey.md) | 상태: DONE | 시도: 1 (결과 빈 표·미실시 명시, 캡처 경로는 T36 후 채움)
- T36 | P3 | developer | H·P·AB·L 구현 + Dev 테스트 + e2e A·B S1~S9 (T48·T49 후) | 상태: DONE | 시도: 1 (run_tests 154/154, ui_lint 0, e2e A run_3 9/9, B run_4 9/9; 탭바 비고정·m13 제외)
- T37 | P4 | ux-tester | e2e A·B + U2·U3·U7·U8·H 문구 판단 (qa/ux_<n>.md) | 상태: DONE | 시도: 1 (ux_3 PASS, A run_5 9/9·B run_6 9/9, 중간 2: 탭바 스크롤 아래·어르신 화면 의료 고지 없음)
- T38 | P4 | persona-tester | A/B 가상 사용자 테스트 6명+ (qa/persona/persona_<n>.md/.json) | 상태: DONE | 시도: 1 (persona_1: 성공 A·B 100%, SUS A 76.7·B 80.4, 선호 B3·A1·동률2, 권고 B)
- T39 | P4 | qa-tester | 3종 판정(A·B S1~S9) (qa/qa_<n>.md) | 상태: DONE | 시도: 1 (qa_3 PASS, 중간 2 D-01·D-02 → T50)
- T40 | P4 | manager | 기본 디자인(A/B) 결정 → decisions.md | 상태: DONE | 시도: 1 (B안 잠정, 코드 기본값 a 유지, 설문 후 재결정)
- T50 | P3 | developer | qa_3 D-01~D-05 수정(탭 바 첫 화면, 어르신 의료 고지, 호칭 기본값, 건강 조건 안내, 플랫폼 표시·문구) + e2e A·B S1~S9 | 상태: DONE | 시도: 1 (run_tests 157/157, ui_lint 0, A run_7·B run_8 9/9)
- T51 | P4 | ux-tester | T50 후 재검증 (qa/ux_4.md) | 상태: DONE | 시도: 1 (ux_4 PASS, A run_9·B run_10 9/9, 낮음 6)
- T53 | P2 | product-planner | screens/acceptance CH-2 버튼 목록·카드 이름 T50 반영 (문서만) | 상태: DONE | 시도: 1 (약 40줄, D-04 숫자 없는 문구 유지)
- T52 | P4 | qa-tester | T50 후 재판정 (qa/qa_4.md) | 상태: DONE | 시도: 1 (qa_4 PASS: Dev 157, QA 211+52+18, e2e 9/9·9/9; 낮음만)
- T41 | PM | marketer | GTM·랜딩·홍보 카드 (marketing/gtm.md, marketing/assets/, product/landing/) | 상태: DONE | 시도: 1 (gtm.md, 랜딩, 카드 3장; 채널 CAC는 새 가정 → T43)
- T42 | PI | pitch-builder | IR 메모 + 피치덱 + 렌더 확인 (pitch/ir_memo.md, neulbab_pitch.pptx, build_deck.py, deck_check.md) | 상태: DONE | 시도: 1 (16장, 만화 2~3장, 렌더 16장 확인·문제 0, 숫자 목록 deck_numbers.md)
- T43 | PI | fact-checker | 덱·IR 숫자 검증 (research/fact_check_v4.md 2부, "틀린 수치 0") | 상태: DONE | 시도: 1 (2부: 틀린 수치 1 X-1, 가정 표시 필요 2 G-1·G-2, 참고 S-1·S-2, 재무 계산 오류 0 → T54)
- T54 | PI | pitch-builder | fact_check_v4 2부 반영(X-1 슬8 노트, G-1 슬2 노트, G-2 슬4 카드·노트, S-1 슬3 노트 메뉴/조건, S-2 슬14 노트) → build_deck 재실행·재렌더·deck_check 갱신 | 상태: DONE | 시도: 1 (노트 5장·슬4 카드만, S-1은 조건을 "씹기 어려워요"로, fixes_T54.md)
- T55 | PI | fact-checker | T54 고친 줄만 재확인 → "틀린 수치 0" 기록 | 상태: DONE | 시도: 1 (3부: 5건 모두 해결, 틀린 수치 0)
- T56 | PI | designer | 만화 3컷 보호자 설정 체크 항목 "혈압이 높아요" → "씹기 어려워요"(S-1 노트와 맞춤) + PNG 재생성 | 상태: DONE | 시도: 1 (panel_3·comic_4koma·4cut PNG 갱신)
- T57 | PI | pitch-builder | T56 만화로 build_deck 재실행·재렌더·슬2~3 확인 | 상태: DONE | 시도: 1 (16장·숫자 101 유지, 슬2·3·16 확인)
- T44 | 게이트 | manager | e2e A·B 직접 실행, 슬라이드 확인 → G6 + briefing_G6.md | 상태: DONE | 시도: 1 (A run_11 9/9, B run_12 9/9, 슬라이드 2·3·9·14 직접 확인)
- G6 | IR·피치덱으로 투자 발표 | 상태: PROVISIONAL (주력 모델·투자액 CEO 확정 필요)
- T45 | P5 | manager | metrics.py + v4 report.md → STATUS=DONE | 상태: DONE | 시도: 1 (v4 report.md, 완료 조건 v4-10 전부 충족, run_12 뒤 product/app 변경 없음)

## v5 카드 (2026-11-06, CEO 지시: 31장 발표 자료 + 마케팅팀·홍보부, 이름 밥마중)
### 병렬 1
- T58 | PM | brand-manager | 브랜드 가이드·로고·로고마크·슬로건·rename_checklist + 원고 s01·s12 | 상태: DONE | 시도: 1 (늘밥 70줄/31파일 남음 → T64·T66·T68; run_tests manifest 검사도 함께 수정)
- T59 | P3 | developer | 프로토타입 백엔드 BE (product/server/: schema·API·README·unittest) — 앱 연동은 T66 | 상태: DONE | 시도: 1 (API 23·테이블 6·서버 테스트 20/20, Manager 재실행 PASS; product/app 미변경)
- T60 | PR | pr-lead | storyline.md 초안 (31장 장별 한 문장·섹션 연결·15분 배분) | 상태: DONE | 시도: 1 (31장·905초·숫자 일관성 표; 창업자 수 표기 CEO 확인)
- T61 | P1 | researcher | 원고 s03~s05 (+필요한 보강 조사) | 상태: DONE | 시도: 1 (market_v5.md; 2차 보도 수치 → T76 대조, s04 차트 → T67)
### 병렬 2
- T62 | PB | business-strategist | B2B2C 비교·손익분기 추가 + 원고 s08~s11·s27·s29·s30 | 상태: DONE | 시도: 1 (그림 요청 6종 → 도식 2차; financials 등 본문 늘밥 남음)
- T63 | P2 | product-planner | 원고 s06·s07·s15 | 상태: DONE | 시도: 1 (캡처는 archive/v4 경로 → T73 교체)
- T64 | P2 | designer | 만화·앱 아이콘 이름 변경 + 원고 s02·s13·s14 | 상태: DONE | 시도: 1 (comic·icon 늘밥 0줄; tokens.css 주석·design.md는 T66/추후)
- T65 | PM | growth-marketer | growth_plan.md·ai_marketing.md + 원고 s28 | 상태: DONE | 시도: 1 (gtm 반영할 점 → T68, growth_funnel.png → 도식 2차)
- T67 | PR | visual-storyteller | 도식 1차 (org_chart·process·dev_workflow·user_journey·roadmap 등) + visuals/index.md | 상태: DONE | 시도: 1 (4장 수정 후 재확인·_t 시험파일 정리는 도식 2차에서)
### 제품 사슬
- T66 | P3 | developer | 이름 변경 N(product/app) + BE 앱 연동 + test_backend_integration.py + e2e A·B | 상태: DONE | 시도: 1 (run_tests 160/160, server 20/20, BE 통합 13/13, e2e A run_1·B run_2 각 9/9, 늘밥 grep 0줄 — UX·QA 대기)
- T68 | PM | marketer | 랜딩·홍보 카드 이름 변경 + gtm 갱신 + team_check.md | 상태: DONE | 시도: 1 (랜딩·카드 늘밥 0줄, team_check 17항목; financials.json 문자열 늘밥 → business-strategist)
- T79 | PR | visual-storyteller | 도식 2차 (roadmap·breakeven·growth_funnel·원고 그림 요청, 1차 수정 4장 재확인, _t 정리) | 상태: DONE | 시도: 1 (8장 신규·숫자 불일치 0; _t 시험파일은 rm 권한 거부로 남음, architecture 점선은 T66 후 갱신)
- T69 | P4 | ux-tester | e2e A·B S1~S9 판정 (ux_5.md) + 원고 s16 | 상태: DONE | 시도: 2 (1차 Bash 거부 → Manager가 e2e A run_3·B run_4 9/9 실행, ux_5 PASS 본인 작성, 낮음 6)
- T70 | P4 | qa-tester | 3종 + BE 테스트 2종 + grep 0줄 판정 (qa_5.md) + 원고 s26 | 상태: DONE | 시도: 1 (qa_5 PASS 본인 작성: 160·309·9/9·9/9·20·13·grep 0, 결함 0)
- T71 | P4 | persona-tester | 짧은 재확인 + 원고 s17 | 상태: DONE | 시도: 1 (persona_2: 6명 A·B 100%, SUS A 78.3·B 82.1, B 유지; N1 중간 데모 번호 노출 → 발표 후 백로그)
### 원고·조립
- T72 | P3 | developer | 원고 s20~s22·s24 + dev_notes_v5 | 상태: DONE | 시도: 1 (실측 160·20·13; architecture 실선 갱신 요청, integration_spec 어댑터 표 불일치·늘밥 → business-strategist)
- T73 | PR | demo-producer | 시연 시나리오 캡처·demo_script + 원고 s25 | 상태: DONE | 시도: 1 (시나리오 4·17컷·strip 4장, Manager sc1 확인)
- T74 | PR | pr-lead | 원고 s18·s19·s23·s31 (예산 때문에 문서 3종은 T80으로 분리) | 상태: DONE | 시도: 1 (31/31 원고 완성; v5 지표는 완료 후 재확정)
- T80 | PR | pr-lead | press_release·investor_qna·presenter_script (31장 원고 완성 후) | 상태: DONE | 시도: 1 (Q&A 19문, 대본 895초; SUS 표기 기준 차이·가족 번호/코드 용어 → T75 전 정리)
- T81 | PR | visual-storyteller | architecture.svg 실선 갱신(T72 요청) + s26 검증 4단계 도식 | 상태: DONE | 시도: 1 (architecture 실선·validation_steps 신규, Read 확인; s26 숫자 불일치 → T83)
- T83 | P4 | qa-tester | 원고 s26 숫자를 최신 persona_2(29/29, SUS A 78.3·B 82.1)에 맞춤 + 표 5행 이내 | 상태: DONE | 시도: 1 (옛 숫자 0개; 어르신 SUS v4 재사용 각주 → T75)
- T84 | P3 | developer | 원고 s21 `## 그림`에 남은 처리된 요청 문구 정리 | 상태: DONE | 시도: 1 (product 미변경)
- T82 | PB | business-strategist | integration_spec 어댑터 응답 표를 실제 adapters와 맞춤 + business 문서 늘밥→밥마중 | 상태: DONE | 시도: 1 (표=adapters 코드, 늘밥 이력 3줄만, 재무 숫자 해시 동일)
- T75 | PI | pitch-builder | build_deck_v5 → bapmajung_pitch.pptx 31장 + 렌더 확인 + deck_numbers_v5 + ir_memo 갱신 | 상태: DONE | 시도: 1 (31장·렌더 31장 확인·숫자 190행; s07·s13·s14 v4 캡처 → T85·T86 후 재빌드 T87)
- T85 | P2 | product-planner | 원고 s07 캡처 경로 v4→v5(run_3·run_4) | 상태: DONE | 시도: 1
- T86 | P2 | designer | 원고 s13·s14 캡처 경로 v4→v5(run_3·run_4) | 상태: DONE | 시도: 1
- T87 | PI | pitch-builder | T85·T86 반영 재빌드·재렌더(7·13·14장 확인)·deck_check_v5 갱신 | 상태: DONE | 시도: 1 (7·13·14장 밥마중 캡처, Manager slide-14 확인)
- T76 | PI | fact-checker | fact_check_v5 (원고·덱·IR 숫자, "틀린 수치 0") | 상태: DONE | 시도: 1 (208건: 틀린 1(S25 40초), 확인 불가 3, 보완 K1~K7 → T88~T94, 재빌드 T95, 재확인 T96)
- T88 | PR | demo-producer | W1: s25·demo_script "약 40초"→"약 30초" | 상태: DONE | 시도: 1 (40초 grep 0)
- T89 | P4 | qa-tester | K1·K2: s26 서버 20/20·통합 13/13 분리, SUS 6명 전체·어르신 v4 재사용 각주 | 상태: DONE | 시도: 1
- T90 | PR | pr-lead | K3·K4·K7: s19·s23 v5 건수 시점 통일/제거, 개입 "기록 수", s23·s31 표 밖 숫자 등록 | 상태: DONE | 시도: 1 (v5 값은 발표 직전 metrics로 교체 — T78 때)
- T91 | PB | business-strategist | K7: s09·s10 표 밖 숫자(2.95조·2.36조·196.5만·245.6만·1.9만) 숫자 표 등록 | 상태: DONE | 시도: 1
- T92 | P2 | product-planner | K5: s06 출처 경로 archive/v4 run_11 → run_3 | 상태: DONE | 시도: 1
- T93 | PM | growth-marketer | K6: s28 SKT 93곳 "2023-05 기준" 표기 | 상태: DONE | 시도: 1
- T94 | P1 | researcher | K7: s04 표 밖 숫자 숫자 표 등록 | 상태: DONE | 시도: 1
- T97 | P3 | developer | K7: s20 서브에이전트 16명 숫자 표 등록 | 상태: DONE | 시도: 1
- T95 | PI | pitch-builder | T88~T94·T97 반영 재빌드·재렌더(바뀐 장 확인)·deck_numbers_v5·deck_check_v5 갱신 | 상태: DONE | 시도: 1 (31장, 19·23·25·26·31 확인, 40초·33/33 0건; 대본 25·26장 단어 수정 포함, Manager slide-26 확인)
- T96 | PI | fact-checker | fact_check_v5 재확인(W1·K1~K7) → "틀린 수치 0" | 상태: DONE | 시도: 1 (틀린 0·확인 불가 3·K6 문구 잔존)
- T77 | 게이트 | manager | e2e A·B·BE 직접 실행, 슬라이드 5장 확인 → G7 + briefing_G7.md | 상태: DONE | 시도: 1 (A run_5·B run_6 9/9, BE 20·13, grep 0, 슬라이드 6장 확인, G7 PROVISIONAL)
- T78 | P5 | manager | metrics.py + v5 report.md → STATUS=DONE | 상태: DONE | 시도: 1
