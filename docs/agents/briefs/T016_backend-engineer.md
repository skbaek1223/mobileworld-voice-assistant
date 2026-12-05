# T016 — Phase 3 기반: 아키텍처·DB·API 계약 + 백엔드 기반 구현 (담당: backend-engineer)
## 목표
여러 엔지니어가 **서로 파일을 건드리지 않고 동시에** 개발할 수 있도록, 공유 계약(구조·스키마·API)과 실제로 도는 백엔드 기반을 만든다.
이 작업이 끝나면 음식점·결제·배달·개인화·보안·음성·프론트 담당이 병렬로 들어온다. 계약이 모호하면 전체가 흔들리니 구체적으로 쓴다.
## 입력 자료 (전부 읽을 것)
- 원문 `docs/00_project_brief.md` 7~12절, 14절, 18절 / 결정 `docs/agents/decision_log.md` (D02, D05, D06, D09, D10)
- 기존 분석: `docs/00_existing_system_analysis.md`(특히 15절), `docs/00_feature_inventory.md`, `docs/00_voice_memory_analysis.md`, `docs/research/voice_integration_plan.md`
- 요구사항: `docs/05_accessibility_requirements.md`, `docs/05_child_ux_requirements.md`(테스트 조건 T-1~T-17), `docs/07_privacy_requirements.md`(PR-01~37),
  `docs/research/deployment_options.md`, `docs/04_payment_design.md`(payment-engineer 가 작성 중 — 있으면 따르고, 없으면 원문 8절로 초안을 잡고 "payment-engineer 확정 예정" 표시)
- 기존 코드: `legacy/agent-company/product/server/`(rules.py, adapters.py, schema.sql, tests/), `legacy/running_app_1116/data/`
## Manager 가 정한 것 (바꾸려면 전달 요약에 이유를 적고 일단 따른다)
1. FastAPI 앱 1개, uvicorn 워커 1개, SQLite WAL + busy_timeout, 쓰기는 `BEGIN IMMEDIATE`, 엔드포인트는 동기 `def`.
2. 폴더와 소유(병렬 작업을 위한 규칙):
   - `backend/app/main.py`, `backend/app/core/`(config, db, security, deps, events, errors, audit), `backend/app/db/schema.sql` — backend-engineer 소유
   - `backend/app/domain/` — DB·HTTP 와 분리된 순수 로직(legacy rules.py 이식, 주문 상태 기계, 금액 계산)
   - `backend/app/routers/<도메인>.py`, `backend/app/services/<도메인>.py` — 도메인 담당자 소유. **main.py 는 routers 패키지를 자동으로 훑어 `router` 를 등록**한다(공유 파일을 여러 명이 고치지 않게).
   - 스키마 추가는 `backend/app/db/migrations/NNN_<도메인>.sql` 을 번호 순서로 자동 적용하는 작은 실행기를 둔다(도메인 담당이 schema.sql 을 안 건드리게).
   - `backend/app/voice/` — 음성팀, `web/` — 프론트, `tests/api/test_<도메인>.py` — 각 담당과 QA
3. 사용자 유형 6개: general, senior, child(연령대: 미취학/초등 저학년), guardian, merchant, admin. 보호자 1명이 가족 구성원 N명을 등록.
4. 인증: 서버 세션(무작위 토큰, HttpOnly 쿠키 + 세션 테이블, 만료·로그아웃), 비밀번호 scrypt 해시(표준 라이브러리), 로그인 시도 제한,
   어르신·아동 기기 연결은 **초대 번호**(만료·시도 제한·1회용 여부는 설계해서 근거와 함께), 역할은 항상 서버가 결정.
5. 음식점 상태 candidate/contacted/onboarding/partner/demo. 주문 가능 = (partner 또는 demo) + 운영자 승인 + 영업 중. candidate 는 "입점 준비 중(주문 불가)" 목록으로만.
   demo 음식점은 legacy `menus.json`(직접 만든 메뉴 12개)로 만들고 화면·API 에 데모라고 표시. 실제 조사 데이터(`data/raw/*.csv`, 나중에 `data/anam_restaurant_candidates.csv`)는 candidate 로 적재.
6. 주문: 서버 장바구니(한 번에 한 음식점), 주문 항목·옵션, 배달/포장, 배달비·최소 주문 금액, 쿠폰 구조, 주문 생성 멱등키, **저장되는 상태 + 상태 변경 기록**,
   상태는 음식점 관리자와 테스트 배달 어댑터가 바꾼다. 시간으로 저절로 넘어가는 것은 demo 음식점의 "데모 자동 진행" 스위치를 켰을 때만(화면에 표시).
7. 실시간: 이벤트 테이블 + `GET /api/events?after=<id>` 폴링(D05). 사용자·보호자·음식점·운영자 각각 자기에게 온 이벤트만 받는다.
8. 결제·한도·승인: 한도 검사와 한도 예약은 주문 생성과 **같은 트랜잭션**. 승인 요청(유효기간, 중복 승인 방지, 금액이 바뀌면 재승인). PG 는 `PaymentProvider` 인터페이스(mock / toss_test).
9. 개인화: 프로필·선호·메모리에 출처·생성 시각·수정 시각·확인 상태. 건강·알레르기 정보는 LLM 이 직접 못 바꾸고 확인 절차를 거친다. 추천은 원문 10.3의 8단계 순서, 점수 요소·가중치를 기록.
10. 개인정보: 본인 동의 기록, 공유 범위(주문·건강·메모리별), 접근 기록, 삭제 요청, 가족 연결 해제, 로그 마스킹.
11. 음성: `/ws/voice` 는 세션으로 인증하고, 어댑터가 서비스 함수를 직접 부른다(브라우저가 올린 상태를 믿지 않는다). 모델 이름은 환경 변수(D10).
12. 사용자별 UI 설정(font_scale, button_scale, voice_rate, voice_enabled), `GET /healthz`(DB SELECT 1), 오류 기록, `.env.example`, 데모 시드는 환경 변수로 켜고 끔.
13. 화면 주소: `/`(역할 선택·로그인), `/app/`(일반), `/senior/`, `/child/`, `/guardian/`, `/merchant/`, `/admin/`, `/shared/`(공통 CSS·JS). `web/` 를 정적으로 서빙.
14. API 는 `/api/...` JSON. 오류는 `{"error": {"code": "...", "message": "화면에 보여도 되는 한국어"}}` 로 통일.
## 만들 것
A. `docs/03_architecture.md` — 구성도(mermaid), 모듈과 소유자 표, 데이터 모델(ERD mermaid), 주문 상태 기계(상태·전이·누가 바꾸는지·취소/환불 규칙), 인증·세션,
   **역할별 권한 표**, 이벤트 종류, 기존 기능 대응표(`00_feature_inventory.md`의 기능이 v6 어디로 가는지 — 빠지는 기능이 없게), 마이그레이션, 미해결 쟁점.
B. `backend/app/db/schema.sql` — 전 도메인 스키마(사용자·가족·주소·음식점·메뉴·옵션·장바구니·주문·결제·한도·승인·쿠폰·리뷰·즐겨찾기·문의·알림/이벤트·개인화·동의·접근 기록·세션·감사).
C. `docs/03_api_contract.md` — **모든 엔드포인트**: 메서드, 경로, 허용 역할, 요청, 응답, 오류 코드. 도메인별로 묶고 담당 에이전트 이름을 적는다
   (catalog/cart/orders: backend-engineer, merchant: merchant-system-engineer, payments·limits·approvals: payment-engineer, delivery: delivery-integration-engineer,
   personalization·memory: personalization-engineer, privacy: privacy-security-engineer, voice: voice-lead, admin: backend-engineer). 프론트는 이 문서만 보고 화면을 만든다.
D. 실제로 도는 기반 코드: 앱 뼈대, core 전부, 인증(가입·로그인·로그아웃·내 정보), 가족·구성원 관리, 초대 번호 발급·사용, UI 설정, 이벤트 폴링, healthz,
   마이그레이션 실행기, 시드(데모 가족·데모 음식점·candidate 적재), `scripts/import_legacy.py`(여러 번 돌려도 같은 결과), legacy `rules.py` 이식 + 기존 테스트 20개 이식.
   **구현하지 않은 도메인에 가짜 응답을 돌려주는 임시 엔드포인트를 만들지 않는다.**
E. 테스트: `tests/api/conftest.py`(임시 DB 앱, 역할별 로그인 도우미 — 다른 담당들이 그대로 쓴다), 인증·가족·초대 번호·시도 제한·세션 만료·이벤트·healthz 테스트.
F. `scripts/run_dev.sh <포트>`, `.env.example`, `backend/README.md`(실행·테스트 방법, 새 라우터·마이그레이션 추가 방법).
## 쓸 수 있는 파일·폴더
`docs/03_architecture.md`, `docs/03_api_contract.md`, `backend/`(requirements.txt 포함), `tests/api/`, `scripts/run_dev.sh`, `scripts/import_legacy.py`, `.env.example`
개발 서버 포트는 8610~8619. 프로젝트 `.venv`(`.venv/bin/python`, 이미 fastapi·uvicorn·httpx·pytest·openai 등 설치됨)를 쓴다. 새 패키지가 꼭 필요하면 requirements.txt 에 이유와 함께 적고 `uv pip install --python .venv/bin/python <패키지>`.
## 완료 조건
- `.venv/bin/python -m pytest tests/api -q` 통과(숫자를 적는다), 서버가 뜨고 `/healthz` 가 200, 시드 후 데모 계정으로 로그인이 된다(직접 확인).
- API 계약에 원문 7~12절의 기능이 빠짐없이 대응된다(대응표로 직접 점검).
- 전달 요약에: 다음 담당들이 바로 시작할 수 있는지, 계약에서 아직 열려 있는 결정, CEO 확인이 필요한 것.
