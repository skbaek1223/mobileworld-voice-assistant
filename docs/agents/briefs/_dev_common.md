# 개발 작업 공통 규칙 (2차 개발 — 2026-12-05, 모든 개발 지시서에 적용)
- 기준 문서: **`docs/03_api_contract.md`(API 계약 — 화면과 서버의 유일한 약속)**, `docs/03_architecture.md`, `backend/README.md`(실행·테스트·폴더 규칙), `docs/01_product_requirements.md`(FR, 수용 기준),
  결정 `docs/agents/decision_log.md`(특히 D16~D28: 취소, 한도 초과=보호자 승인, 유효 15분, 세션, 미접수 5분 자동 취소, 고령자·아동 화면에 장바구니 없음, 서비스 지역,
  **D26 candidate 공개(입점 준비 중·주문 불가), D27 공유 끄기 없음, D28 음식점 탐색은 보호자·일반 화면만 / 어르신은 메인 추천 클릭만**).
- 지금 구현돼 있는 것: 계약의 [구현] 절(4~8절: 서비스 정보, 인증·세션, 가족·초대, 화면 설정, 이벤트)과 `core/`, 스키마 56개 테이블, 주문 상태 기계(`app.services.order_status`), 시드.
  [계약] 절이 이번에 각 담당이 구현할 부분이다. **계약에 적힌 경로·요청·응답·오류 코드를 그대로 지킨다.** 계약이 틀렸거나 모자라면 고치지 말고
  `docs/agents/change_requests.md`에 한 줄 적고, 가장 가까운 해석으로 구현한 뒤 전달 요약에 적는다.
- 파일 소유: 지시서의 "쓸 수 있는 파일"만 고친다. 라우터는 `backend/app/routers/<도메인>.py`(main.py 가 자동 등록), 서비스는 `backend/app/services/<도메인>.py`,
  스키마 추가는 `backend/app/db/migrations/<지정 번호>_<도메인>_<설명>.sql`(기존 테이블에 열 추가가 필요하면 ALTER 로). `schema.sql`·`core/`·`main.py`·`conftest.py` 는 고치지 않는다.
- 다른 도메인 함수가 필요하면 계약 3절의 접점 함수 이름으로 import 한다. 아직 없으면(다른 담당이 동시에 만드는 중) 그 함수를 직접 만들지 말고,
  테스트에서는 그 부분을 건너뛰거나 conftest 의 데이터 공장으로 상태를 직접 만든다. 통합은 다음 단계 QA 가 맞춘다.
- 테스트: `tests/api/test_<도메인>*.py`. `.venv/bin/python -m pytest tests/api -q -p no:cacheprovider` 로 **전체**를 돌려 자기 변경이 다른 테스트를 깨지 않는지 확인한다(다른 담당의 미완성 때문에 깨지는 것은 구분해 적는다).
- 개발 서버: 지시서의 포트만, `scripts/run_dev.sh <포트>`, 끝나면 `kill "$(cat var/run_dev_<포트>.pid)"`. pkill 금지. 외부 유료 API·외부 연락 금지.
- 끝내기: `python3 scripts/log_task.py ...` 1건(테스트 숫자 포함) + 전달 요약(15줄 이내). git commit 은 하지 않는다.
