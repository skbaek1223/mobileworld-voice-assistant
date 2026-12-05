# 00. 기존 밥마중(v5) 시스템 분석

- 작업: T002 (Phase 0) · 담당: developer · 작성일: 2026-12-04
- 근거: `legacy/` 안의 코드를 직접 읽고, 사본(`tests/_runs/baseline/`)에서 테스트를 실제로 돌린 결과. 숫자는 `docs/00_baseline_test_results.md`에 있다.
- 범위: 원문 4절 12개 항목 중 음성(STT·LLM·TTS, 메모리)은 T003(voice-lead) 담당이라 뺐다. 여기서는 앱이 음성 서버와 만나는 접점만 적는다(13절).
- 표기: 코드에서 확인한 것은 `파일:줄`로 적었다. 확인하지 못하고 짐작한 것은 **(추정)**, 확인 못 한 것은 **미확인**으로 적었다.

## 0. 한눈에 보기

기존 밥마중은 **세 덩어리**로 되어 있다.

| 덩어리 | 위치 | 무엇인가 | 지금 배포에서 쓰이나 |
|---|---|---|---|
| ① v5 앱 | `legacy/agent-company/product/app/` (11/16 수정본은 `legacy/running_app_1116/`) | 빌드 없는 HTML/CSS/JS. 서버 없이 브라우저 저장소(localStorage)만으로 동작 | **쓰인다** (화면) |
| ② v5 프로토타입 백엔드 | `legacy/agent-company/product/server/` | Python 표준 라이브러리 `http.server` + SQLite. API 23개, 테이블 6개 | **안 쓰인다** (8443에서 `/api/health` → 404, 직접 확인) |
| ③ 음성 웹앱 서버 | `legacy/voice/assistant/webapp/` | FastAPI + uvicorn. ①의 파일을 **보낼 때 글자를 바꿔 끼워서**(이름·색·사진·음성 위젯) 서빙하고, 웹소켓으로 설정·주문을 맞춘다 | **쓰인다** (서버13 127.0.0.1:8443) |

핵심 발견 (v6 설계에 바로 영향을 주는 것):

1. **배포된 서비스는 SQLite를 쓰지 않는다.** 실행 중인 것은 ①+③ 조합이고, 주문·설정은 브라우저 저장소와 ③의 JSON 파일(`state/family.json`)에만 있다. ②는 테스트 안에서만 돈다.
2. **같은 업무 규칙이 세 군데에 따로 구현돼 있다**: `mock_api.js`(브라우저), `rules.py`(②), `voice/assistant/neulbab/logic.py`(③). 서로 같은지 대조하는 테스트로 맞춰 왔다.
3. **사용자가 실제로 보는 화면은 ① 파일 그대로가 아니다.** ③이 파일을 보낼 때 문자열 치환으로 디자인 B안 고정, 감색 테마, 음식 사진, 한 번 누르면 로그인, 3개씩 넘겨 보기 등을 덧씌운다(`webapp/server.py:75-292`). 원본 줄이 바뀌면 조용히 빠지는 구조라 깨지기 쉽다.
4. **저장된 기존 사용자 데이터는 사실상 없다.** SQLite DB 파일은 어디에도 없고, 배포 서버의 `family.json`은 `{"settings": null, "orders": []}`(32바이트)이다. 옮길 것은 시드 데이터(메뉴·영양·건강 기준·데모 계정)뿐이다.
5. **결제는 구현돼 있지 않다.** "가상 카드 A/B"라는 표시 글자 하나뿐이고 금액 기록·한도·승인·취소 환불이 없다.
6. **주문 상태는 저장하지 않고 시간으로 계산한다**(0·10·20·30초). 음식점이 상태를 바꾸는 길이 없다.
7. **보호자 1명 ↔ 가족 1개 ↔ 어르신 1명** 구조다(`schema.sql:19` `guardian_id UNIQUE`). 아동·일반 사용자·음식점·관리자 역할이 없다.
8. 기준선 테스트는 v5 원본에서 **전부 통과**했다. 11/16 실행본은 기능 테스트는 전부 통과하지만 `split.html` 수정 때문에 **정적 검사 6건 + UI 점검 1건이 실패**한다.

## 1. 분석 대상

`legacy/PROVENANCE.txt` 그대로:

| 사본 | 출처 |
|---|---|
| `legacy/agent-company/` | agent-company HEAD 579d8bb + 미커밋 변경 137개(v5 실행 결과, 2026-11-06) |
| `legacy/running_app_1116/` | `bapmajung_web/app` (v5 앱 + 11/16 가입 흐름 수정). 실행 중인 폴더와 `diff -rq` 결과 차이 없음(12/4 확인) |
| `legacy/voice/` | mobileworld-voice-assistant d189890 + `server.py` 수정 2건 |

v5 앱과 11/16 실행본의 차이는 파일 2개뿐이다(`diff -rq`):
- `login.js`: `?start=parent`로 열리면 연습용 번호를 받지 않고, 이 기기에서 가입해 받은 가족 번호만 받는다(+21줄).
- `split.html`: 나란히 보기를 "오른쪽 보호자 가입 → 가족 번호 → 왼쪽 어르신 입력" 순서 시연용으로 바꿨다. 창 높이에 맞춘 휴대폰 틀, `/api/reset` 호출(음성 서버용) 추가.
- 그 밖에 백업 파일 `login.js.orig`, `split.html.bak`이 같이 들어 있다(`login.js.orig`는 v5 `login.js`와 같음).

## 2. 프론트엔드 구조 (① v5 앱)

### 2.1 파일

| 파일 | 줄 수 | 역할 |
|---|---|---|
| `index.html` | 51 | 시연 허브. 두 역할이 다 로그인돼 있을 때만 보임. A/B 디자인 고르기 링크 |
| `login.html` + `login.js` | 101 + 111(11/16본 132) | 역할 고르기(lg-0) → 보호자 아이디·비밀번호(lg-g) / 어르신 6자리 키패드(lg-p) |
| `signup.html` | 147 | 보호자 가입 3단계: 이름·아이디·비밀번호 → 부모님 호칭 → 가족 번호 발급 |
| `parent.html` + `parent.js` | 107 + 224 | 어르신 화면: pa-1 추천 → pa-m 다른 메뉴 → pa-2 확인 → pa-3 상태 |
| `child.html` + `child.js` | 248 + 418 | 보호자 화면: ch-1 설정, ch-2 홈(상태), ch-3·ch-4 대리 주문, ch-5 영양 정보, ch-h 내역, ch-n 알림, ch-my 내 정보 |
| `split.html` | 111(11/16본 149) | 두 화면을 iframe으로 나란히 보는 시연 도구 |
| `mock_api.js` | 980 | **모든 로직**. 추천·건강 필터·상태·취소·알림·문구·모의 로그인·저장소. DOM을 쓰지 않는 순수 함수라 node로 테스트한다 |
| `common.js` | 106 | DOM 도우미(카드, 줄, 타임라인, 화면 전환) |
| `server_sync.js` | 307 | ②가 앱을 서빙할 때만 켜지는 서버 연결(아래 2.4) |
| `adapters/pa.js·pb.js·pc.js` | 64·68·66 | 모의 배달앱 어댑터 3종(브라우저 쪽) |
| `style.css`, `assets/tokens.css` | 466 + 토큰 | 디자인 토큰(색·글자·간격). 모든 글자 22px 이상, 터치 60px 이상, 간격 24px 이상 |
| `data/*.json` | 6개 | 메뉴 12개, 영양, 건강 기준 4개, 플랫폼 3개, 데모 계정, 예시 설정 |
| `assets/` | 파일 36개(SVG 33, PNG 2, CSS 1) | 메뉴 그림 m01~m13(메뉴 데이터는 m12까지 — m13은 어디서도 쓰이지 않음), 상태·탭·카테고리·플랫폼 그림, 앱 아이콘 |
| `manifest.webmanifest` | 16 | PWA 매니페스트. **서비스 워커는 없다**(앱 폴더에 `serviceWorker` 등록 코드 없음) |

### 2.2 동작 방식
- 화면 전환: 한 HTML 안에 `<section class="screen" id="...">`를 여러 개 두고 `hidden`으로 바꾼다. 화면 id는 18개(lg 3, su 3, pa 4, ch 8).
- 스크립트는 `<script src>` 순서 로딩(모듈·번들러 없음): 어댑터 3개 → `mock_api.js` → `server_sync.js` → `runGuard()` 동기 실행 → `common.js` → 화면 JS.
- 데이터 내장: `file://`에서는 `fetch`가 막히므로 `data/*.json` 내용을 `mock_api.js` 안에 그대로 넣어 둔다(`mock_api.js:11-35`). `product/tests/embed_data.py`가 다시 만들고, `run_tests.py`가 파일 값과 같은지 검사한다.
- 실시간 갱신: 1초마다 `setInterval` + `storage` 이벤트로 localStorage를 다시 읽어 그린다(`parent.js:217`, `child.js:414`). 같은 브라우저의 두 탭끼리만 연동된다.
- 디자인 A/B: `localStorage.neulbab_variant`(`a`|`b`). A안 = 카드 3장, B안 = 큰 카드 1장씩.
- 테스트용 표식: `data-testid`가 139종 있다(e2e 계약, `CLAUDE_v5.md` v2-5·v3-2·v4-4).

### 2.3 브라우저 저장소 키 (전부 localStorage)

| 키 | 내용 | 비고 |
|---|---|---|
| `neulbab_settings` | 보호자 설정 1개(주소·결제 표시값·선호·알레르기·태그·건강 조건·플랫폼·가족 번호) | 지금 펼쳐 둔 가족 것 |
| `neulbab_orders` | 주문 배열(최신이 뒤) | 상태는 들어 있지 않음 |
| `neulbab_session` | `{guardian:{id}, parent:{familyCode}, loggedInAt}` | 두 역할 동시 로그인 가능 |
| `neulbab_accounts` | 이 기기에서 가입한 보호자 계정 목록 | 비밀번호는 **FNV-1a 32비트 "연습용 해시"**(`mock_api.js:692-700`) — 보안 수단 아님 |
| `neulbab_families` | 다른 가족의 설정·주문 보관본 | 한 기기 = 한 가족 전환용 |
| `neulbab_family` | 지금 펼친 가족 번호 | |
| `neulbab_variant` | 디자인 A/B | |
| `bapmajung_server_tokens` | ② 서버 토큰(역할별) | 서버 모드에서만 |
| `nb_code`, `nb_demo` | ③ 음성 서버 접속 코드, 방문자 id | 음성 위젯이 씀 |

### 2.4 서버 모드 연결 (`server_sync.js`)
- ②가 정적 파일을 줄 때 힌트 쿠키 `bapmajung_server=1`을 붙인다(`server.py:511-515`). 앱은 이 쿠키가 있을 때만 `/api/health`를 묻고 서버 모드가 된다(`server_sync.js:29-33, 86-92`).
- 서버 모드에서도 **이 기기에 먼저 쓰고**(화면이 바로 반응) 순서대로 API로 보낸 뒤, 서버가 거절하면 이 기기에서 지운다(`server_sync.js:163-176`). 2초마다 서버 값을 가져와 localStorage를 덮는다(`PULL_MS = 2000`).
- 화면 코드(`parent.js`, `child.js`)는 서버 모드를 모른다. `NeulbapAPI`의 함수 5개(createOrder, saveSettings, cancelOrder, acknowledgeOrder, logout)를 감싸는 방식이다.
- 배포 서버(③)는 힌트 쿠키를 주지 않으므로 **배포 환경에서 이 코드는 꺼져 있다**(12/4 headless 확인: `hinted=false`, `server_sync_on=false`).

### 2.5 배포될 때 ③이 덧씌우는 것 (원본 파일에는 없음)
`legacy/voice/assistant/webapp/server.py`의 `restyle_page`·`restyle_text`(247-292, 230-244)가 파일을 보낼 때 바꾼다:

| 바꾸는 것 | 방법 |
|---|---|
| 디자인 B안 고정, A/B 고르기 삭제 | `<head>`에 `localStorage.neulbab_variant='b'` 스크립트 삽입(75-81), 정규식으로 고르기 영역 삭제 |
| 테마색 `#8E3210` → `#C2410C`, `/voice/theme.css` 추가 | 문자열 치환 |
| 음식 그림 SVG → 사진 `/voice/menus/mNN.jpg` | `mock_api.js`의 `menuPic` 함수 줄을 통째로 치환. 사진 12장은 위키미디어 공용(CC0 3, CC BY 2.0 3, CC BY-SA 2.0 5, CC BY-SA 4.0 1 — `static/menus/credits.json`) |
| 한 번 누르면 로그인(키패드·비밀번호 없음) | `login.html`에 클릭 가로채기 스크립트 삽입(124-135) |
| 어르신 첫 화면 3개씩 넘겨 보기, 도착 30초 뒤 자동 복귀 | `parent.js`의 특정 줄을 치환(원본이 바뀌면 경고만 남기고 빠짐, 239-241) |
| 음성 위젯, 남은 시간 한 줄, 브랜드 머리띠, 전체 화면 메타 | `</body>`·`<head>` 앞뒤에 삽입 |
| 연습용 안내 문구 일부 삭제 | 문자열 치환 |

→ v6에서는 이 치환들을 **실제 소스 파일에 반영**해야 한다. 지금 CEO가 보고 승인한 "최신 화면"은 ①+11/16 수정+이 치환을 합친 것이다(캡처: `tests/_runs/baseline/deployed_8443/`).

## 3. 백엔드 구조 (② v5 프로토타입 백엔드)

| 파일 | 줄 수 | 내용 |
|---|---|---|
| `server.py` | 559 | `ThreadingHTTPServer` + 손으로 짠 라우팅. `Store`(SQLite), `App`(업무 규칙 연결), `Handler`(HTTP) |
| `rules.py` | 355 | `mock_api.js`를 옮긴 순수 함수(추천·건강·상태·취소·알림·검증). DB·네트워크 없음 |
| `adapters.py` | 227 | 모의 배달앱 어댑터 3종(서버 쪽) |
| `schema.sql` | 77 | 테이블 6개 |
| `API.md`, `README.md` | 99, 68 | API 목록·예, 실행법 |
| `tests/test_server.py` | 447 | unittest 20개 |

확인한 특징:
- 외부 패키지 없음(Python 표준 라이브러리만). 프로젝트 `.venv`(Python 3.12.12)에서도 테스트 20개가 그대로 통과한다(직접 실행).
- 인증: `Authorization: Bearer <토큰>`. 토큰은 `secrets.token_urlsafe(32)`, DB에는 SHA-256 해시만(`server.py:56-57, 180-185`).
- 비밀번호: salt 16바이트 + PBKDF2-HMAC-SHA256 120,000회(`server.py:32, 52-53`), 비교는 `hmac.compare_digest`(268).
- 세션: 보호자 30일, **어르신은 만료 없음**(`expires_at NULL`, `server.py:33, 183`).
- 권한: 역할 검사(`need="guardian"`)와 가족 범위 검사(`WHERE id=? AND family_code=?`, `server.py:404`)가 있다.
- 동시성: 요청마다 새 SQLite 연결 + 쓰기는 프로세스 안 `threading.RLock` 하나로 직렬화(`server.py:61-86`). **WAL 설정 없음**, `BEGIN IMMEDIATE` 없음. 프로세스가 둘이면 보장이 안 된다.
- 오류 형식: `{"error": {"code", "message"(쉬운 말), "errors"(입력 오류)}}`. 예상 못 한 오류는 500 + 예외 종류 이름만.
- 정적 파일: 같은 서버가 `product/app/`을 서빙. 경로 탈출은 `realpath`로 막음(`server.py:500-507`).
- 없는 것: HTTPS, 속도 제한, 계정 잠금, 로그인 시도 제한, CSRF 대책, 접근 기록, 관리자 기능(`README.md` 보안 메모에 스스로 적혀 있음).
- 데모 계정(`demo`/`demo1234`, 가족 번호 `246810`)을 처음 실행 때 **무조건** 넣는다(`server.py:89-101`).

## 4. 계정·가족 구조

같은 개념이 실행 방식에 따라 세 가지로 구현돼 있다.

| | 이 기기 모드(①만) | 서버 모드(①+②) | 지금 배포(①+③) |
|---|---|---|---|
| 보호자 계정 | `neulbab_accounts`(브라우저), 연습용 해시 | `guardians` 테이블, PBKDF2 | 이 기기 모드와 같음. 단 로그인은 "한 번 누르기"로 건너뜀 |
| 어르신 로그인 | 6자리 가족 번호(이 기기에 있는 번호 또는 데모 번호) | `POST /api/auth/parent-login`(번호가 곧 인증 수단) | 건너뜀(이 기기의 가족으로 바로 들어감) |
| 가족 번호 발급 | 시각에서 계산: `100000 + (now % 900000)`(`mock_api.js:789-795`) — 예측 가능 | `secrets.randbelow`(무작위, `server.py:193-199`) | 이 기기 모드와 같음 |
| 가족 구조 | 계정 1개 = 가족 번호 1개 = 어르신 1명 | `families.guardian_id UNIQUE` → 보호자 1 : 가족 1 | 서버에는 "가족 1개"(또는 방문자별 1개)만 있음 |
| 다른 기기 연동 | 안 됨(같은 브라우저 탭끼리만) | 됨(2초 가져오기) | 됨(웹소켓, 접속 코드 필요) |
| 접근 통제 | 없음(브라우저 저장소) | 토큰 + 역할 + 가족 범위 | 6자리 접속 코드 하나(서버 전체 공용) |

- 역할은 `guardian`(보호자)과 `parent`(어르신) 둘뿐이다. 아동·일반 사용자·음식점·운영자 없음.
- 어르신의 개인정보 공유 동의, 공유 범위, 연결 해제 기능은 없다(보호자가 어르신 화면을 로그아웃시키는 버튼만 있음, `child.js:379-383`).
- 보안상 약한 점(서버 모드 기준): 어르신 로그인은 6자리 숫자 하나뿐이고 **시도 제한이 없어** 무작위 대입이 가능하다. 어르신 세션은 만료되지 않는다. 보호자 비밀번호 최소 4자.

## 5. SQLite 스키마와 기존 데이터

### 5.1 테이블 6개 (`schema.sql`)

| 테이블 | 키 | 주요 칸 | 메모 |
|---|---|---|---|
| `guardians` | `id`(로그인 아이디) | name, password_salt, password_hash, hash_iter, is_demo, created_at | |
| `families` | `code`(6자리, CHECK) | guardian_id **UNIQUE** → guardians, parent_name | 가족 번호가 기본 키이자 로그인 수단 |
| `settings` | `family_code` | parent_name, guardian_title, address, payment(표시 글자), preferred_categories·allergies·required_tags·preferred_tags·health_conditions(JSON 글자), platform, updated_at | 가족마다 1행 |
| `sessions` | `token_hash` | role(guardian\|parent), guardian_id, family_code, created_at, expires_at(NULL=무기한) | |
| `orders` | `id`("o<ms>") | family_code, menu_id, menu_name, category, price, address, payment, ordered_by(parent\|guardian), platform, platform_order_id, created_at, cancelled_at, acknowledged_at | **상태 칸 없음**, 메뉴 1개 = 주문 1건, 수량·옵션·배달비·음식점 없음 |
| `platform_calls` | `seq` | platform, op, request_json, response_json, at | 모의 어댑터 호출 기록 |

시각은 전부 밀리초 정수. 외래 키 ON. 인덱스는 `orders(family_code, created_at)` 하나.

### 5.2 기존 데이터 유무 (12/4 확인)
- **SQLite DB 파일이 없다.** `find agent-company bapmajung_web -name "*.db*"` 결과 0개. `product/server/data/`에는 `.gitignore`만 있다. ②는 실행할 때 DB를 새로 만들고, 테스트는 임시 파일을 쓰고 지운다.
- 배포 서버(③)의 상태 파일: `bapmajung_web/state/family.json` = `{"settings": null, "orders": []}`(32바이트, 11/19 수정), `family.memory.json`(1,415바이트, 음성 메모리 — T003 범위, 내용은 열어 보지 않음).
- 방문자 브라우저의 localStorage에 있는 설정·주문은 서버에서 볼 수 없다. 전부 연습용 데이터다.
- 정적 시드 데이터(`product/app/data/`): 메뉴 12개(판매 중 10), 영양 60칸 중 17칸 null, 건강 조건 4개, 모의 플랫폼 3개, 데모 계정 1쌍, 예시 설정 1개(주소 "대전시 한빛구 행복로 12" — 지어낸 주소).

## 6. API 엔드포인트

### 6.1 ② v5 프로토타입 백엔드 — 23개 (`server.py:203-240`, 테스트로 전부 호출 확인)

| 방식 | 경로 | 누가 | 하는 일 |
|---|---|---|---|
| GET | `/api/health` | 누구나 | 서버 모드 확인, 단계 시각 |
| POST | `/api/auth/signup` | 누구나 | 보호자 가입(+부모님 등록) |
| POST | `/api/auth/login` | 누구나 | 보호자 로그인 |
| POST | `/api/auth/parent-login` | 누구나 | 어르신 가족 번호 로그인 |
| POST | `/api/auth/logout` | 로그인 | 이 세션 끝내기 |
| GET | `/api/me` | 로그인 | 내 역할·가족 |
| POST / GET | `/api/family` | 보호자 / 로그인 | 부모님 등록·가족 번호 발급 / 가족 정보 |
| GET / PUT | `/api/settings` | 로그인 / 보호자 | 설정 읽기 / 저장 |
| GET | `/api/menus`, `/api/nutrition`, `/api/health-rules`, `/api/platforms` | 누구나 | 데이터 파일 그대로 |
| GET | `/api/platforms/{id}/menus` | 누구나 | 그 모의 배달앱의 원래 응답 + 공통 형식 |
| GET | `/api/recommendations` | 로그인 | 추천 3·다른 메뉴 6·B안 후보 9·건강 안내 |
| POST | `/api/orders` | 로그인 | 주문 생성(세션 역할이 주문자) |
| GET | `/api/orders`, `/api/orders/latest`, `/api/orders/{id}` | 로그인 | 내역·최근·한 건 |
| POST | `/api/orders/{id}/cancel`, `/api/orders/{id}/ack` | 로그인 | 취소(접수 단계의 최근 주문만)·도착 확인 |
| GET | `/api/notifications` | 보호자 | 알림함(저장하지 않고 계산) |

주문 생성 때 서버가 다시 검사하는 것(`server.py:368-400`): 메뉴 존재, 설정 존재, 알레르기·필수 태그·건강 기준(`passes_filter`), 진행 중 주문 중복, 어댑터 거절(품절).

### 6.2 ③ 음성 웹앱 서버 (지금 8443에서 실제로 응답하는 것)
`GET/PUT /api/memory`, `POST /api/reset`, `GET /api/check`, 웹소켓 `/ws`, 정적 `/voice/*`, `/`·`/index.html` → `/login.html` 넘김, 그 밖의 경로는 앱 파일(치환 후). 자세한 것은 T003 문서.
12/4 직접 확인(GET만): `/` 307, `/login.html` 200, `/parent.html` 200, `/api/health` **404**, `/api/check` 200, `/voice/` 200.

## 7. 추천·건강 필터 로직

구현 위치: 브라우저 `mock_api.js:104-310`, 서버 `rules.py:79-208`(같은 결과인지 `test_server.py`의 `TestParityWithMockApi`가 node로 대조). 런타임에 LLM을 부르지 않는 규칙 기반이다.

### 7.1 순서
1. **필터(절대 완화하지 않음)** — `passes_filter`(`rules.py:142-151`)
   - 판매 중(`available !== false`)
   - 알레르기: 설정의 `allergies`와 메뉴 `allergens`가 하나라도 겹치면 제외
   - 꼭 필요한 태그(`requiredTags`)를 모두 가진 메뉴만
   - 건강 조건: 고른 조건마다 `limits`(영양 수치 한도)와 `requireTags` 모두 충족. **수치가 없으면(null) "모름"으로 보고 제외**
2. **점수** — `score_menu`(`rules.py:167-181`)

| 요소 | 점수 |
|---|---|
| 선호 종류(`preferredCategories`)에 해당 | +3 |
| 선호 태그(`preferredTags`) 1개당(필수 태그와 겹치는 것은 제외) | +1 |
| 최근 3일 안에 같은 메뉴를 주문(취소 제외) | −5 |
| 최근 3일 안에 같은 종류를 주문 | −1 |

3. **정렬**: 점수 내림차순 → 가격 오름차순 → id 오름차순(`rules.py:187`). 무작위 없음.
4. **자르기**: 추천 3개(`MAX_CARDS`), 다른 메뉴 6개(`MAX_MORE`), B안 후보 9개.
5. 추천 이유 한 줄(`reasonFor`, `mock_api.js:304-310`): 선호 종류 → "저염" 태그 → "부드러운음식" 태그 → 기본 문구 순. 건강 효과를 말하는 문구는 쓰지 않는다.

### 7.2 건강 기준값 (`data/health_rules.json`, 1끼 기준)

| 조건 id | 화면 이름 | 기준 | 근거(파일에 적힌 것) |
|---|---|---|---|
| `hypertension` | 혈압이 높아요 | 나트륨 ≤ 667mg | WHO 하루 2,000mg ÷ 3끼 |
| `diabetes` | 혈당이 높아요 | 당류 ≤ 15g | WHO 유리당 에너지 10% 미만을 1끼 600kcal로 환산 |
| `kidney` | 콩팥이 안 좋아요 | 나트륨 ≤ 667mg, 칼륨 ≤ 700mg | 칼륨 700mg은 **설계 가정**(학회 원문 수치 확인 못 함이라고 파일에 적혀 있음) |
| `chewing` | 씹기가 힘드세요 | "부드러운음식" 태그 필수 | 경도 측정값이 없어 태그로 대신 |

- 이 기준은 **의학적 기준이 아니다**(헌장 2-5, 원문 10.4). 화면에는 "의사·영양사 상담을 대신하지 않아요"가 함께 나온다.
- 영양 수치(`data/nutrition.json`)는 대부분 **추정치**다: 12개 메뉴 중 신뢰도 low 9, medium 2, none 1. 60칸 중 17칸이 null. 출처 URL은 메뉴마다 있다.

### 7.3 기준선 숫자 (v5 사본의 `rules.py`로 직접 계산, `tests/_runs/baseline/logs/reco_baseline.json`)

| 조건 | 필터를 통과하는 메뉴 |
|---|---|
| 조건 없음 | 10개(판매 중 전부) |
| 혈압 | 3개: m01, m08, m09 |
| 혈당 | 5개: m01, m02, m03, m08, m11 |
| 콩팥 | 3개: m01, m08, m09 |
| 씹기 | 5개: m01, m04, m05, m06, m11 |
| 2개 조합 6가지 | 1~3개 |
| 4개 전부 | 1개(m01) |

예시 설정(알레르기 새우, 필수 저염, 선호 생선·국찌개, 선호 태그 부드러운음식): 추천 = m01(4점), m06(4점), m02(3점) / 다른 메뉴 = m04, m08. m01을 1시간 전에 주문했다면 추천 = m06, m02, m04.

### 7.4 확인된 문제
- **"저염" 태그와 나트륨 수치가 맞지 않는다.** m02 고등어구이·m06 가자미조림은 "저염" 태그가 있지만 나트륨 추정치가 889mg으로 혈압 기준(667mg)을 넘는다. m04 전복죽도 "저염"인데 나트륨이 null이다. 태그는 "조리 사양" 가정이고 수치는 다른 음식의 실측값을 빌려 온 것이라 생긴 차이다. m01은 666mg으로 기준에 1mg 차이로 통과한다.
- 알레르기 목록은 화면에 8개(새우·게·달걀·우유·땅콩·밀·대두·고등어)가 있고 메뉴에는 6종만 표시돼 있다. 메뉴의 알레르기 정보가 "없음"이면 안전하다고 보고 통과시킨다(정보 없음과 해당 없음을 구분하지 않음) → 헌장 2-5와 맞지 않으므로 v6에서 고쳐야 한다.
- 개인화는 "선호 종류·태그 + 최근 3일 회피"가 전부다. 시간대, 가격 선호, 음식점 선호, 대화 메모리, 주문 거절 이력은 추천에 쓰이지 않는다(음성 메모리는 T003 참고).

## 8. 모의 배달 플랫폼 어댑터

- 목적: "어느 배달앱에도 붙는다"를 보여 주는 것. 실제 배달앱과는 연결되지 않는다(코드 주석과 화면 안내에 명시).
- 구현: 브라우저 `adapters/pa.js·pb.js·pc.js`, 서버 `adapters.py`(같은 동작).
- 공통 인터페이스: `get_menus()` → `create_order({menuId, price, createdAt})` → `get_status(order, now, times)` → `cancel_order(order, now, times)`.
- 플랫폼마다 "원래 응답" 형식을 일부러 다르게 만들고 어댑터가 공통 형식으로 바꾼다:

| | 가 배달앱(pa) | 나 배달앱(pb) | 다 배달앱(pc) |
|---|---|---|---|
| 메뉴 응답 | `{items:[{itemCode,title,priceWon}]}` | `{data:{menu_list:[{no,nm,amt}]}}` | `[{sku,label:{ko},price:{value,currency}}]` |
| 주문번호 | `PA-<ms>` | `<ms % 10^9>` 숫자 | `nc_<ms 36진수>` |
| 상태 | 영문 코드(ACCEPTED…) | `{step:1~4, canceled}` | `{data:{progress}}` |
| 품절 주문 | 예외 | `{code:409}` | `{ok:false}` |

- 상태는 어댑터도 **시간으로 계산**한다(주문 시각 + 0/10/20/30초). 취소는 첫 단계에서만 OK.
- 서버 쪽은 모든 호출을 `platform_calls` 테이블에 남긴다.
- 화면에는 실제 배달앱 이름·로고를 쓰지 않는다("가/나/다 배달앱").

## 9. 결제 구현 수준

**구현 없음(표시만 있음).**
- 보호자 설정에서 "가상 카드 A / 가상 카드 B" 중 하나를 고른다(`PAYMENTS`, `rules.py:31`). 화면에는 "등록한 첫째/둘째 카드"로 보인다.
- 주문 기록에 그 글자가 복사될 뿐이다(`orders.payment`). 카드 정보, 결제 요청·승인, 금액 검증, 실패 처리, 환불, 한도, 보호자 승인, PG 연동, 웹훅 — 전부 없다.
- 어르신 확인 화면 문구 "자녀분 카드로 결제돼요", 취소 문구 "돈은 나가지 않아요"는 글자일 뿐 처리 로직이 없다.
- 금액은 메뉴 가격 하나(7,000~11,000원). 배달비·최소 주문 금액·쿠폰·수량이 없다.

## 10. 주문 상태·취소·알림

- 단계: 접수(0초) → 조리중(10초) → 배달중(20초) → 도착(30초). 상수 `STATUS_TIMES_SEC = [0, 10, 20, 30]`(`mock_api.js:39`, `rules.py:17`). 원래 [0, 20, 60, 120]이었고 시연용으로 줄였다(주석).
- 상태는 저장하지 않고 `(지금 − 주문 시각)`으로 계산한다(`get_status`, `rules.py:212-223`). 서버 모드에서도 각 브라우저가 자기 시계로 계산한다.
- 취소: 접수 단계의 **가장 최근 주문**만. 취소 확인 질문 1회.
- 진행 중 주문이 있으면 어르신은 새 주문 불가, 보호자 대리 주문도 도착·취소·확인 전에는 막힌다.
- 주문자 기록 `orderedBy: parent | guardian`. 보호자 대리 주문은 어르신 화면에 큰 글씨 알림으로 뜬다.
- 알림함: 주문 기록과 단계 시각으로 그때그때 계산한다(`notice_list`). 읽음 표시·푸시 없음.

## 11. 테스트 코드

| 종류 | 파일 | 무엇을 보나 | 개수 |
|---|---|---|---|
| 로직(node) | `product/tests/logic_test.js` | `mock_api.js` 함수를 실제 호출(추천·상태·취소·문구·설정) | 54 |
| UI(node) | `product/tests/ui_test.js` | `common.js`를 가짜 DOM에서 실행 | 6 |
| v4(node) | `product/tests/v4_test.js` | 건강·어댑터·A/B·로그인·가입 | 34 |
| 진입점 | `product/tests/run_tests.py` | 위 3개 + 마크업·CSS·금지 요소·데이터 일치 정적 검사 66개 | 160(AC 126종) |
| UI 정적 점검 | `scripts/ui_lint.py` | 글자 22px·버튼 60px·선택지 수 | 141항목 |
| 백엔드 | `product/server/tests/test_server.py` | API 전부, 전체 시나리오, `mock_api.js`와 결과 대조 | 20 |
| 브라우저 통합 | `product/tests/test_backend_integration.py` | Playwright로 서버 모드 앱: 두 기기(컨텍스트)가 서버로만 이어짐 | 13단계 |
| e2e | `scripts/e2e.py` | Playwright 시나리오 S1~S9, A·B. 화면마다 글자·터치·간격·대비 자동 측정 | 9×2, 캡처 34·35장 |
| QA 자체(원본에만 있음) | `agent-company/company/artifacts/qa/tests/*.js` | qa-tester가 따로 쓴 동작 테스트 | 52+18+211+28 = 309 |
| 음성 | `legacy/voice/tests/assistant/` 9개 | T003 범위 | — |

특징: 표준 라이브러리와 node 내장 기능만 쓴다(pytest·jest 없음). 서버는 테스트 안에서 띄우고 끈다. 가짜 시계로 시간 진행을 확인한다.
없는 테스트: 동시 주문, 권한 우회(다른 가족 주문 조회는 `TestOrders`/`TestAuth` 일부에서만), 부하, PWA 설치, 실제 기기.

## 12. 에이전트 정의·개발 기록

- 역할 정의 17개: `legacy/agent-company/agents/*.md`(이름·설명·도구·모델을 머리말에 적는 Claude Code 서브에이전트 형식).

| 부서 | 에이전트(모델 지정) |
|---|---|
| 총괄 | manager |
| 조사·기획 | researcher(sonnet), fact-checker(sonnet), product-planner |
| 디자인·개발 | designer(inherit), developer |
| 검증 | qa-tester(sonnet), ux-tester(sonnet), persona-tester(sonnet) |
| 사업·IR | business-strategist(inherit), pitch-builder(inherit) |
| 마케팅팀 | marketer(sonnet), brand-manager(inherit), growth-marketer(sonnet) |
| 홍보부 | pr-lead(inherit), visual-storyteller(inherit), demo-producer(sonnet) |

- 원문 3.1의 Voice Lead·Speech Engineer·Memory Curator·Safety Checker는 이 폴더에 정의 파일이 **없다**(음성 저장소 쪽 작업 — T003 확인 사항).
- 헌장: `legacy/agent-company/CLAUDE_v5.md`(555줄, v1 본문 + v2~v5 개정). 게이트 G1~G7, e2e 계약, 고령자 UI 수치(22px·60px·24px·4.5:1), "QA 3종 판정", 서브에이전트가 `report*`·`summary*` 등으로 시작하는 `.md`를 못 쓰는 규칙이 적혀 있다.
- 기록(`company_records/`): `board.md`(작업 카드), `approvals.md`(게이트), `report.md`(v5 보고서), `metrics.txt`. 원본에는 `company/logs/tasks.jsonl`(41줄), `decisions.md`(120줄), `cycle_notes.md`(448줄), `agent_events.jsonl`, git 태그 v1~v4가 더 있다.
- 버전 이력(`metrics.txt`, 기록된 값 그대로):

| | v1 | v2 | v3 | v4 | v5 |
|---|---|---|---|---|---|
| 날짜 | 10/24 | 10/25 | 10/25 | 11/05 | 11/06 |
| 작업 수 | 9 | 8 | 7 | 33 | 40 |
| e2e 통과율(최신) | 0% | 100% | 100% | 100% | 100% |
| 추정 비용(USD) | 7.21 | 10.16 | 12.91 | 49.69 | 46.12 |
| 한 일 | 첫 프로토타입 | 막다른 길 수정, e2e 도입 | 고령자 UI 연구 반영(U1~U9) | 건강·어댑터·A/B·로그인, 사업·피치 | 이름 변경, 백엔드, 31장 덱 |

- 게이트 상태: G1·G2·G3(재요청) APPROVED, G4~G7 PROVISIONAL.
- 가상 사용자 테스트(v5, persona_2): 6명, A·B 과제 29/29, SUS A 78.3·B 82.1 — **LLM 시뮬레이션**이며 실제 사람 결과가 아니다(`report.md` 4절). 실제 사람 설문은 하지 않았다.
- 배울 점으로 기록된 것: v1은 QA PASS였는데 CEO가 1분 만에 막다른 길을 찾았다 → v2부터 실제 브라우저 e2e와 QA 독립 판정을 넣었다.

## 13. 현재 배포 환경 (12/4 읽기 전용 확인)

| 항목 | 확인한 값 |
|---|---|
| 서버 | 서버13(`nlp-server-13`), 폴더 `/mnt/raid6/jiminj0420/coursework/bapmajung_web/` |
| 프로세스 | `.venv/bin/python -m mobile_world.assistant.webapp --host 127.0.0.1 --port 8443 --state-file ../state/family.json --neulbab-app-dir …/bapmajung_web/app` (+접속 코드, env 파일 인자). pid 145363, 2026-11-18 21:06 시작, 15일째 실행 |
| 원본 서버 | HTTP만(127.0.0.1:8443). TLS 없음 — `server.log`에 "HTTP only" 경고 |
| 공개 주소 | `cloudflared tunnel --url http://127.0.0.1:8443`(pid 145528)의 **임시 주소**(trycloudflare.com 하위, `tunnel.log`에 1개). 프로세스를 다시 띄우면 주소가 바뀐다. 12/3 15:32Z에 연결 오류 후 자동 재연결 기록 |
| 저장 | `state/family.json`(설정·주문, 지금 비어 있음), `state/family.memory.json`(음성 메모리). **가족 1개를 모든 접속자가 공유**(`--per-visitor` 아님) |
| 접근 통제 | 6자리 접속 코드 하나(웹소켓·`/api/memory`·`/api/reset`에 필요). 화면 파일 자체는 코드 없이 열린다 |
| 프로세스 관리 | `server.pid`, `tunnel.pid` 파일만 있음. 자동 재시작 장치는 **미확인**(손으로 띄운 것으로 **추정**) |
| ② SQLite 백엔드 | 배포돼 있지 않음 |

지켜야 할 것: 이 서버와 폴더는 읽기 전용이다(헌장 3절). v6는 다른 포트에서 따로 띄워야 한다.

## 14. 앱이 음성 서버와 만나는 접점 (T003에 넘김)

1. **파일 서빙·치환**: 음성 서버가 앱 폴더를 읽어 2.5절의 치환을 하고 보낸다. v6 화면 파일이 바뀌면 이 치환은 맞지 않게 된다 → 치환을 없애고 화면 소스에 반영해야 한다.
2. **상태 동기화(웹소켓 `/ws?code=&role=&demo=`)**: 위젯(`static/widget.js`)이 `neulbab_settings`·`neulbab_orders`가 화면에서 바뀌면 `sync_up`으로 올리고, 서버가 `sync`로 내려 주면 localStorage에 덮어쓴 뒤 `storage` 이벤트를 흉내 낸다. 즉 **브라우저 저장소가 두 쪽의 공용 데이터 형식**이다. v6에서 주문·설정이 서버 DB로 가면 이 길은 "음성 서버 → 새 백엔드 API"로 바뀌어야 한다.
3. **HTTP**: `/api/check`(접속 코드 확인), `/api/reset`(11/16 `split.html`이 부름), `/api/memory`(보호자 메모리 화면).
4. **저장소 키**: `nb_code`(접속 코드), `nb_demo`(방문자 id).
5. **규칙 사본**: 음성 쪽 `neulbab/logic.py`·`mock_app.py`·`adapters.py`가 앱 규칙을 따로 구현하고 `tests/assistant/test_neulbab_parity.py`·`neulbab_parity.js`로 대조한다.
6. `server_sync.js`(② 연결)와 음성 위젯은 서로 모른다. 둘을 동시에 켠 구성은 테스트된 적이 없다(**추정**: 같은 키를 서로 덮어써 충돌할 수 있음).

## 15. v6로 옮기기 — 제안

### 15.1 그대로 가져올 것

| 자산 | 이유 | 가져오는 방법 |
|---|---|---|
| `rules.py`의 순수 함수(필터·건강 검사·점수·정렬·조사 처리·알림 문구·가입 검증) | DB·HTTP와 분리돼 있고 테스트 20개+대조 테스트가 있다. Python 3.12에서 통과 확인 | `backend/app/` 아래 모듈로 옮기고, 원문 10.3의 3단계(알레르기·제한)와 5단계(선호·최근 주문) 구현의 출발점으로 쓴다 |
| `health_rules.json`, `nutrition.json` | 출처 URL·근거·null 정책이 이미 적혀 있다 | `data/`로 복사. "추정치·의학적 기준 아님" 표시 유지. 7.4의 태그 불일치는 고친다 |
| `menus.json`(12개) + 메뉴 SVG | 직접 만든 그림이라 권리 문제가 없다 | **demo 음식점**의 메뉴로 넣는다(실제 음식점은 candidate, 주문 불가) |
| `tokens.css`, `style.css` | 감색·쌀색 브랜드, 22px·60px·24px·대비 7:1 기준이 검증돼 있다(e2e S6) | `web/`의 디자인 시스템 기반. 배포본 테마(`voice/static/theme.css`, `#C2410C`)와 합친다(디자인 담당 결정) |
| 어르신 화면 흐름(추천 3개 → 확인 1회 → 상태, 취소 확인, 큰 글씨 대리 주문 알림) | 원문 9.1 고령자 모드 요구와 같고 e2e·가상 사용자 테스트를 거쳤다 | 고령자 모드의 기본 화면으로 유지 |
| 보호자 화면 구성(탭 4개, 설정, 대리 주문, 영양 정보, 내역, 알림) | 원문 9.3의 뼈대 | 가족 여러 명을 고르는 단계만 앞에 추가 |
| 가입 3단계·6자리 키패드 | 어르신이 아이디 없이 들어오는 방식이 검증됨 | 가족 번호를 "연결용 초대 번호"로 역할을 줄이고 시도 제한을 붙인다 |
| 어댑터 구조(공통 인터페이스 + 호출 기록) | 원문 12절 "명시적인 테스트용 배달 어댑터"와 같은 모양 | 이름을 "테스트 배달 어댑터"로 바꾸고 화면에 테스트라고 밝힌다(헌장 2-4) |
| `e2e.py`의 측정 도구(S6 글자·터치·간격·대비, 막다른 길 검사)와 `data-testid` 이름 | v6 접근성 검증·기존 대비 비교(원문 13.3)에 그대로 쓸 수 있다 | `tests/`로 옮겨 새 화면 주소에 맞춘다. 남는 화면은 testid를 유지한다 |
| `ui_lint.py`, `logic_test.js`의 검사 항목 | 회귀 기준 | 규칙이 서버로 가면 pytest로 옮긴다 |
| 음식 사진 12장 + `credits.json` | 출처·라이선스가 적혀 있다 | CC BY·BY-SA는 출처 표시가 필요하다. 실제 음식점 메뉴 사진으로 쓰면 안 되고 "예시 이미지"로 표시(원문 6절). 사용 여부는 디자인·보안 담당 확인 |
| `split.html` 나란히 보기 | 발표 시연 도구 | 정적 검사 6건을 고쳐서 유지 |

### 15.2 바꿔야 할 것

| 지금 | v6 | 이유 |
|---|---|---|
| `http.server` + 손 라우팅 | FastAPI 라우터 | 헌장 5절. 음성 서버가 이미 FastAPI 0.116.1·uvicorn 0.35.0·Python 3.12(배포 venv의 설치 목록으로 확인, 같은 버전이 `backend/requirements.txt`에 있음) |
| 프로세스 안 락 + 요청마다 연결, WAL 없음 | SQLite WAL + `busy_timeout` + 쓰기 트랜잭션 `BEGIN IMMEDIATE` | 결제 한도 동시성(원문 8.1) |
| 상태를 시간으로 계산 | `orders.status` 저장 + 상태 변경 기록 테이블, 음식점·테스트 배달 어댑터가 바꿈 | 원문 12절. 시간 자동 진행은 "데모 자동 진행"으로 명시할 때만 |
| 이 기기에 먼저 쓰고 서버에 나중 전송 | 서버가 먼저 결정, 화면은 서버 응답을 그림 | 헌장 5절(권한·한도·알레르기·상태는 백엔드가 결정) |
| localStorage 모의 로그인, 연습용 해시, 데모 비밀번호가 JS에 내장 | 서버 세션, 비밀번호 안전한 해시, 데모 계정은 서버 시드(환경 변수로 켜고 끔) | 원문 11절 |
| 가족 번호 = 어르신의 유일한 인증, 무기한 세션, 시도 제한 없음 | 초대 번호(만료·시도 제한) + 기기 세션(만료·로그아웃) | 원문 11절 "가족 코드 무작위 대입 방지" |
| 보호자 1 : 어르신 1, 역할 2개 | 가족 구성원 N명, 사용자 유형 6개 | 원문 7.1 |
| 메뉴가 전역 12개, 음식점 없음, 메뉴 1개 = 주문 1건 | 음식점·메뉴·옵션·장바구니·주문 항목·배달비 | 원문 7.2 |
| 결제 = 표시 글자 | 결제 기록·한도·승인·테스트 PG | 원문 8절 |
| 데이터가 JS에 내장(`embed_data.py`) | API로 받음 | file:// 지원을 버리면 필요 없음(아래 15.4) |
| 서빙 때 문자열 치환으로 디자인 변경 | 화면 소스에 직접 반영 | 2.5 — 깨지기 쉬움 |
| 규칙 3벌(JS·rules.py·음성 logic.py) | 백엔드 1벌, 화면과 음성은 API 호출 | 불일치 위험 제거 |
| 알레르기 정보 없으면 통과 | "정보 없음"을 따로 두고 안전하다고 하지 않음 | 헌장 2-5 |
| "연습용 화면이에요" 안내 | "테스트 결제·데모 음식점" 안내 | 헌장 2-3·2-4 |
| 예시 주소 "대전시 한빛구…" | 안암동 서비스 지역 안의 합성 주소 | 원문 1절 |
| 서비스 워커 없음 | 서비스 워커 추가(설치·오프라인 안내 화면) | 원문 14절 PWA |

### 15.3 기존 데이터 보존·마이그레이션

보존할 **사용자 데이터가 없다**(5.2). 그래서 계획은 "시드 옮기기 + 기준선 보존"이다.

1. **기준선 보존**: `legacy/`는 손대지 않는다(이번 작업 앞뒤로 파일 262개의 SHA-1 합이 같음을 확인). 기준선 실행 사본과 결과는 `tests/_runs/baseline/`.
2. **시드 옮기기**(제안, 스키마 소유자인 backend-engineer가 확정):

| 기존 | v6에서 갈 곳(제안) |
|---|---|
| `guardians` | 사용자(유형=보호자) |
| `families.code` | 가족 + 초대 번호(인증과 분리) |
| `settings`의 parent_name·guardian_title | 가족 구성원 프로필 |
| `settings.address` | 주소록 |
| `settings.payment` | 테스트 결제 수단 표시 + 한도 설정(새로 만듦) |
| `settings`의 allergies·health_conditions·required_tags | 건강·알레르기 프로필(본인 동의·보호자 확인 절차 포함) |
| `settings`의 preferred_categories·preferred_tags | 음식 선호(출처·시각을 붙인 개인화 정보) |
| `orders` | 주문 + 주문 항목 + 상태 변경 기록 + 결제 |
| `platform_calls` | 테스트 배달 어댑터 호출 기록 |
| `menus.json`·`nutrition.json` | demo 음식점 메뉴 + 영양 정보(추정치 표시) |
| `demo_accounts.json`·`sample_settings.json` | 데모 가족 시드(공개 베타에서는 환경 변수로 제어) |

3. **가져오기 스크립트**(제안): `scripts/import_legacy.py` — (a) `data/*.json` 시드, (b) v5 `bapmajung.db`가 있으면 위 표대로 옮김, (c) 음성 서버 `family.json` 형식(설정 1개 + 주문 배열)도 읽음. 여러 번 돌려도 같은 결과가 되게 만든다. 지금은 (b)·(c)에 넣을 실제 데이터가 없으므로 테스트용 가짜 DB로 검증한다.
4. **브라우저 저장소**: 새 서비스는 주소(출처)가 달라 옛 `neulbab_*` 값이 보이지 않는다. 같은 주소로 올릴 경우를 대비해 v6는 **새 접두어**를 쓰고 옛 키는 읽지도 지우지도 않는다.
5. **기존 시연 유지**: 8443 서버는 그대로 둔다. v6가 검증될 때까지 "기존 밥마중"으로 비교 테스트에 쓴다(원문 13.1).

### 15.4 스택 결정(헌장 5절, D02)에 대한 의견

**찬성한다.** 근거:
- 기존 두 서버가 모두 Python이고 한쪽은 이미 FastAPI다. `rules.py`·`adapters.py`는 표준 라이브러리만 써서 그대로 옮길 수 있다(`.venv` Python 3.12.12에서 테스트 20/20 통과 — 직접 실행).
- 화면이 빌드 없는 정적 파일이라 기존 e2e·정적 검사 도구를 재사용할 수 있다.
- 실시간 갱신은 이미 "2초마다 가져오기" 방식(`server_sync.js`)이 통합 테스트로 검증돼 있어 D05(폴링)와 맞는다.

반대 근거·주의할 점:
1. **file:// 지원은 포기해야 한다.** v5 계약은 "파일로 열어도 동작"이었고 그래서 데이터 내장·로직 3벌이 생겼다. v6는 서버가 결정해야 하므로 양립할 수 없다. e2e도 항상 서버를 띄워서 돌려야 한다.
2. **SQLite는 쓰는 프로세스가 사실상 하나여야 안전하다.** uvicorn 워커를 여러 개 띄우면 한도 검사 경합을 DB 트랜잭션만으로 막아야 한다. 베타 규모에서는 워커 1개 + WAL + `BEGIN IMMEDIATE`를 권한다. 동시 주문 테스트를 꼭 만든다(기존에 없음).
3. **sqlite3는 동기 라이브러리다.** FastAPI에서 `async def` 안에 그대로 쓰면 다른 요청이 멈춘다. 엔드포인트를 일반 `def`로 두거나(스레드풀 실행) 연결을 요청 단위로 연다.
4. **빌드 없는 JS는 규모가 커지면 관리가 어렵다.** 지금도 `mock_api.js` 한 파일이 980줄이다. 역할이 6개로 늘면 브라우저 기본 ES 모듈(`<script type="module">`)로 파일을 나누는 것을 권한다(번들러 불필요). 로직을 서버로 옮기면 화면 JS는 오히려 줄어든다.
5. 음성 서버와 한 프로세스로 합칠지는 T003 결과를 보고 정해야 한다(음성 쪽은 `mobile_world` 패키지에 기대고 있어 의존성이 크다 — **추정**, T003 확인).

## 16. 확인하지 못한 것

- 배포 서버를 누가 어떻게 띄우는지(자동 재시작 여부) — 미확인.
- 임시 터널 주소가 지금 밖에서 열리는지 — 외부 요청을 보내지 않아 미확인(로컬 8443 응답만 확인).
- 방문자 브라우저에 남아 있는 데이터 — 확인 불가.
- 음성 서버와 ② 백엔드를 함께 켰을 때의 동작 — 시험한 기록을 찾지 못함.
- v5 실행 결과 중 `legacy/`에 없는 원본 자료(`company/artifacts/` 전체, `archive/v1~v4`)는 목록과 QA 테스트만 보았다.
