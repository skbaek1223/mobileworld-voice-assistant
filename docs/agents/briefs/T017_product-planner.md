# T017 — Phase 1 종합: 경쟁 분석 문서·기능 비교표·이용 흐름 분석·PRD (담당: product-planner)
## 목표
세 서비스 조사와 검증 결과를 하나로 묶고, 밥마중 v6 의 **기능 요구사항(PRD)**을 우선순위와 함께 확정한다.
## 입력 자료
- 조사: `docs/01_parts/`의 baemin·yogiyo·ddangyo(.md, _features.csv), `gapfill_baemin_yogiyo.md`, `gapfill_features.csv`
- 검증: `docs/01_parts/factcheck_competitors.md`, `factcheck_competitors.csv` — **fix_suggestion 을 전부 반영**한다(근거 없음 1건은 삭제, 부분 일치 8건은 정정).
- 기존 서비스: `docs/00_feature_inventory.md`, `docs/00_existing_system_analysis.md`, `docs/00_voice_memory_analysis.md`
- 요구: 원문 `docs/00_project_brief.md` 5절(이 작업의 산출물 정의), 7~12절, 16절 / `docs/05_accessibility_requirements.md`, `docs/05_child_ux_requirements.md`,
  `docs/07_privacy_requirements.md`, `docs/04_payment_design.md` / 결정 `docs/agents/decision_log.md`(D05~D13 — PRD 가 이 결정과 어긋나면 안 된다)
- 아키텍처·API 계약은 backend-engineer 가 동시에 작성 중(T016). PRD 는 "무엇을"만 정하고 API 를 정하지 않는다.
## 만들 것
1. `docs/01_competitor_analysis.md` — 서비스별 요약, 공통 핵심 기능, 서비스별 차이, 공식 확인된 정책·수치(출처·날짜), 확인 방법과 한계(앱 전용 미확인 항목 수),
   고령자·아동 관점에서 본 기존 서비스의 어려움(근거가 있는 것만), 밥마중이 가져올 것과 다르게 할 것.
2. `docs/01_feature_comparison.csv` — 26개 기능 × 3개 서비스. 열: feature, baemin, yogiyo, ddangyo(값은 Y / Y(부분) / Y(2차) / N / 미확인), user_goal, typical_flow,
   sources(URL 여러 개는 `;`로), checked_date, bapmajung_plan(밥마중에서 구현할 방식), bapmajung_v5_has(기존 제공 여부: 있음/부분/없음 + 근거 파일),
   priority(P0 베타 필수 / P1 베타 포함 목표 / P2 이후), needs_external(외부 계약·API 필요 여부와 무엇). **미확인을 N 으로 바꾸지 않는다.**
3. `docs/01_user_journey_analysis.md` — 일반 배달앱의 주문 여정(가입 → 주소 → 탐색 → 선택 → 장바구니 → 결제 → 상태 → 완료 → 재주문/리뷰)을 단계별로,
   각 단계에서 세 서비스의 확인된 흐름, 고령자·아동이 막히는 지점(근거 표시), 밥마중의 여정(일반·고령자·아동·보호자·음식점 각각)과 단계 수 목표.
   음식점 쪽 여정(입점 → 메뉴 등록 → 주문 접수 → 조리 → 전달 → 정산)도 포함.
4. `docs/01_product_requirements.md` (PRD) — 요구사항에 번호(FR-001…)를 붙이고 항목마다: 설명, 대상 사용자 유형, 우선순위(P0/P1/P2), 근거(경쟁 서비스·원문 절·요구사항 문서),
   수용 기준(테스트로 확인할 수 있는 문장), 기존 v5 대비(유지/확장/신규), 외부 의존. 영역: 계정·가족, 주소·서비스 지역, 탐색·검색, 음식점·메뉴, 장바구니·주문, 결제·한도·승인,
   주문 상태·취소·환불, 내역·재주문·즐겨찾기·리뷰·알림·문의, 음식점 관리자, 서비스 관리자, 고령자 모드, 아동 모드, 보호자 화면, 개인화·메모리·추천·음성, 개인정보·안전, 배포·PWA.
   끝에: 범위 밖(이번에 하지 않는 것)과 이유, 미해결 질문, 원문 18절 완료 기준 16개와 FR 의 대응표.
## 쓸 수 있는 파일
`docs/01_competitor_analysis.md`, `docs/01_feature_comparison.csv`, `docs/01_user_journey_analysis.md`, `docs/01_product_requirements.md`
(조사 원본 `docs/01_parts/`는 고치지 않는다 — 정정은 종합 문서에 반영하고, 어떤 정정을 반영했는지 competitor_analysis 끝에 표로 남긴다.)
## 완료 조건
CSV 가 csv 모듈로 읽히고 26행이다. PRD 의 모든 FR 에 우선순위와 수용 기준이 있다. 경쟁 서비스의 브랜드·화면을 베끼는 요구가 없다.
전달 요약에 FR 수(P0/P1/P2별)와 반영한 정정 수를 적는다.
