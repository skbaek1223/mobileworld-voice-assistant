# 작업 현황판 (Manager만 수정)

형식: `T번호 | Phase | 담당 | 제목 | 상태(TODO/DOING/REVIEW/DONE/BLOCKED) | 시도 | 산출물`

## 1차 (2026-12-04 시작) — 조직 구성, 기존 분석, 조사 (병렬)
- T001 | 조직 | documentation-agent | 에이전트 정의 35개·조직 문서 | DONE | 1 | .claude/agents/, docs/agents/organization.md
- T002 | P0 | developer | 기존 앱·백엔드 분석, 기준선 테스트 | DONE(기준선: run_tests 160/0, 백엔드 20/0, e2e A·B 9/9) | 1 | docs/00_*.md
- T003 | P0 | voice-lead | 음성 비서·메모리 분석, 기준선 | DONE(기존 테스트 147 통과, 모델 종료 일정 발견 → CEO 확인 C01) | 1 | docs/00_voice_*.md
- T004 | P1 | competitor-analyst | 배달의민족 기능 조사 | DONE(부분: Y 18·미확인 8 — 앱 전용 화면) | 1 | docs/01_parts/baemin.*
- T005 | P1 | competitor-analyst | 요기요 기능 조사 | DONE(부분: Y 18·미확인 8 — 고객 앱 전용 화면은 로그인 필요·차단으로 못 봄) | 1 | docs/01_parts/yogiyo.*
- T006 | P1 | competitor-analyst | 땡겨요 기능 조사 | DONE(2차: Y 9→16, 미확인 17→10 — 남은 10개는 앱 전용 화면) | 2 | docs/01_parts/ddangyo.*
- T007 | P2 | local-market-researcher | 안암 음식점 A(죽·한식·국밥·생선·건강식·도시락) | DONE(2차: 20곳·307메뉴, 확인됨 18·부분확인 2. 건강식 0곳) | 2 | data/raw/*_A.csv
- T008 | P2 | local-market-researcher | 안암 음식점 B(면·분식·아동) | DONE(9곳·122메뉴, 전부 부분확인 — 검증은 fact-checker 예정) | 1 | data/raw/*_B.csv
- T009 | P4 | payment-engineer | PG 테스트 환경 조사·결제 설계안 | DONE(설계안 완료. 실제 승인·취소·웹훅은 계정 없이 확인 불가 → C02) | 1 | docs/04_payment_design.md
- T010 | P7 | privacy-security-engineer | 개인정보·아동·건강정보 요건 조사 | DONE(2차: 법령 8개 원문 대조, PR-01~37. 일부 고시·해석은 '확인 필요'로 남김) | 2 | docs/07_privacy_requirements.md
- T011 | P10 | devops-engineer | 배포 환경 조사 | DONE | 1 | docs/research/deployment_options.md
- T012 | P5 | accessibility-specialist | 고령자 접근성 요구사항 | DONE(KWCAG 원문·정부 가이드는 미확인으로 표시) | 1 | docs/05_accessibility_requirements.md
- T013 | P5 | child-ux-specialist | 아동 모드 요구사항 | DONE | 1 | docs/05_child_ux_requirements.md

## 2차 (2026-12-04) — 보강·종합
- T014 | P1 | researcher | 배민·요기요 앱 전용 화면을 공식 설명 자료로 보강 | DONE(부분: 배민 8개 중 7개 보강, 요기요 3개 부분 보강·5개 미확인) | 1 | docs/01_parts/gapfill_*
- T015 | P1 | fact-checker | 경쟁 서비스 조사 결과 출처 대조 | DONE(64행: 일치 56·부분 일치 7·근거 없음 0·접근 불가 1, 본문 수치 18건 중 근거 없음 1) | 1 | docs/01_parts/factcheck_competitors.*

## 3차 (2026-12-04) — 설계·기반
- T016 | P3 | backend-engineer | 아키텍처·DB·API 계약 + 백엔드 기반 구현 | DONE(12/4 CEO 지시로 멈춤 → 12/5 Manager 확인: 계약 D16~D28 반영, 테스트 127 통과) | 1 | docs/03_*.md, backend/, tests/api/
- T018 | P3·P5 | designer | 디자인 시스템·화면 명세 | DONE(토큰 3모드, 컴포넌트 20묶음, 아이콘 79개, 견본 점검: 가로 스크롤 0·겹침 0·대비 최저 5.18. 화면 적용은 프론트 작업에서) | 1 | web/shared/, docs/06_*.md
- T017 | P1 | product-planner | 경쟁 분석 종합·기능 비교표·이용 흐름·PRD | DONE(FR 165개: P0 130·P1 33·P2 2, 정정 20건 반영) | 1 | docs/01_*.md, docs/01_feature_comparison.csv
- T019 | P2 | fact-checker | 안암 음식점·메뉴 데이터 출처 대조 | DONE(29곳 이름·주소 일치, 가격 416행 전수 대조 불일치 0, B03 확인됨 승격 제안) | 1 | data/raw/factcheck_restaurants.csv, docs/research/anam_factcheck.md
- T020 | P2 | merchant-system-engineer | 안암 후보 데이터 확정·입점 계획 | DONE(음식점 29곳: 확인됨 19·부분확인 10, 메뉴 429행: 확인됨 271·부분확인 158) | 1 | data/anam_*_candidates.csv, docs/02_*.md

## 4차 (2026-12-05) — 병렬 개발 (계약 `docs/03_api_contract.md` 기준)
- T021 | P3 | backend-engineer | 주소·음식점·메뉴·검색·즐겨찾기·리뷰 | DONE(35 통과, 음식점 30곳 중 주문 가능 1곳=데모) | 1 | 계약 9·10절
- T022 | P3·P8 | backend-engineer | 장바구니·주문·아동 요청·쿠폰·문의 | DONE(45 통과, 실제 결제 모듈과 스모크 통과) | 1 | 계약 11절
- T023 | P3 | backend-engineer | 운영자 기능 | DONE(21 통과, 데모 초기화 포함) | 1 | 계약 19절
- T024 | P3 | merchant-system-engineer | 음식점 관리자 | DONE(16 통과, 미접수 자동 취소 작업 포함) | 1 | 계약 12절
- T025 | P4 | payment-engineer | 한도·승인·결제·환불·웹훅 | DONE(56 통과, 동시성 테스트 포함, 보안 S-05 수정, 토스 테스트 연동은 키 없어 미검증) | 1 | 계약 13·14절
- T026 | P8 | delivery-integration-engineer | 테스트 배달 어댑터 | DONE(23 통과, 데모 자동 진행 결제→도착 31초 실측) | 1 | 계약 15절
- T027 | P6 | personalization-engineer | 개인화·메모리·추천 | DONE(27 통과, 추천 8단계 기록, 한도 모듈과 실제 연결 확인) | 1 | 계약 16절
- T028 | P7 | privacy-security-engineer | 개인정보 기능·보안 점검 | DONE(43 통과, 공격 테스트 22항목, 취약점 6건 발견 → 담당에게 되돌림) | 1 | 계약 17절
- T029 | P6 | voice-lead | 음성 비서 연결 | DONE(부분: 테스트 환경 27 통과, 실제 모델 호출은 C01 대기) | 1 | 계약 18절
- T030 | P3 | frontend-engineer | 첫 화면·일반·보호자 화면 | DONE(점검 app 16·guardian 25·index 17단계 통과, 실제 결제까지) | 1 | web/index, app, guardian
- T031 | P5 | frontend-engineer | 고령자·아동 화면 | DONE(접근성 점검 C1~C20 화면 항목 PASS, 아동 25장면 PASS, 승인 반영 3.4초·0.9초) | 1 | web/senior, child
- T032 | P3 | frontend-engineer | 음식점·운영자 화면 | DONE(새 주문 1.3초 반영 실측, 운영자 탭 10개 오류 0) | 1 | web/merchant, admin

## 5차 (2026-12-05) — 통합·검증·배포
- T033 | P8 | backend-engineer | 통합 수정: 서버(연결·보안 S-02/S-06/S-07·통합 흐름 테스트) | DONE(434 통과·실패 0, 통합 흐름 6개) | 1 |
- T034 | P8 | frontend-engineer | 통합 수정: 화면(사유 코드·음성 어르신 모드·만료 경고·푸터·폴링) | DONE(화면 점검 6개 + 통합 27단계 통과) | 1 |
- T035 | P10 | devops(Manager 직접) | 공개 베타 배포(서버13 + 임시 터널) | DONE(공개 주소에서 어르신 주문→승인→테스트 결제→가게→배달→도착 통과) | 1 | deploy/run_beta.sh, tests/web/e2e_public*.py

## 6차 (2026-12-05) — CEO 추가 지시(D30~D32)
- T036 | P5 | backend-engineer | 아동 간편 주문·구성원별 메뉴 설정·데모 가족 4명 | DONE(전체 455 통과, 하늘 바로 결제·별 승인 흐름 실측) | 1 |
- T037 | P6 | backend-engineer(+voice) | 식사 후 별점 요청·0~5점·별점 반영 추천 | DONE(부분: 리뷰 14·음성 32 통과, 음성 연결 분기 1곳 남음) | 1 |
- T038 | P5 | frontend-engineer | 아동 간편 주문 화면·여러 구성원 관리·별점 화면 | DONE(child 12·senior 19·guardian 37·app 16 통과) | 1 |

## 7차 (2026-12-05) — CEO 추가 지시(D34)
- T039 | P5 | backend-engineer | 같은 메뉴 여러 개 주문 시 보호자 승인(서버) | IN_PROGRESS | 1 |
- T040 | P5 | frontend-engineer | 같은 메뉴 여러 개 승인 화면·한도 탭 입력·캡처 | IN_PROGRESS | 1 |
- T041 | P5 | backend-engineer | 아동은 보호자가 고른 메뉴만(D35, 서버 전 경로) | IN_PROGRESS | 1 |
- T040+ | P5 | frontend-engineer | (T040 추가) 아이 메뉴 미설정 안내·금액 숨김 점검·보호자 메뉴 선택 화면 건강 안내 | IN_PROGRESS | 1 |
- T042 | P5 | frontend-engineer | 고령자 홈 추천 3개 한 화면(D36) | IN_PROGRESS | 1 |
- T043 | P5 | frontend-engineer | 나란히 보기 2분할·시작 화면 사장님 진입(D37) | IN_PROGRESS | 1 |
- T044 | P5 | frontend-engineer | 보호자·주문한 사람 양쪽 배달 현황(D38-2) | IN_PROGRESS | 1 |
