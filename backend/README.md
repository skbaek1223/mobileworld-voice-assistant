# 밥마중 플랫폼(v6) 백엔드

FastAPI 앱 1개 + SQLite(WAL). 구조·권한·상태 기계는 `docs/03_architecture.md`, API 는 `docs/03_api_contract.md`(화면 담당은 이것만 본다).

## 실행

```bash
scripts/run_dev.sh 8610          # 개발 서버 (포트는 자기 대역에서 고른다)
curl http://127.0.0.1:8610/healthz
kill "$(cat var/run_dev_8610.pid)"   # 끄기 — 이름으로 죽이지 않는다(pkill -f 금지)
```

- 워커는 1개다(SQLite 쓰기를 한 프로세스에서만). `--workers` 를 올리지 않는다.
- 포트마다 DB 가 따로다: `var/dev_<포트>.db`. 처음부터 다시 하려면 그 파일(과 `-wal`, `-shm`)을 지운다. **`schema.sql` 이 바뀌면 개발 DB 는 지우고 다시 만든다**(뜰 때 경고가 나온다).
- 개발 중 API 문서: `http://127.0.0.1:<포트>/api/docs`. 기준은 `docs/03_api_contract.md` 다.
- 환경 변수는 `.env.example` 참고. `.env` 가 있으면 `run_dev.sh` 가 읽는다. 비밀값을 코드·문서·커밋에 적지 않는다.
- 운영(`BM_ENV=prod`): `BM_SECRET_KEY` 필수, `BM_COOKIE_SECURE=1`, 터널 뒤라면 `BM_TRUST_PROXY_HEADERS=1`, `BM_DEMO_ADMIN=0`.

### 데모 계정 (BM_DEMO_SEED=1 일 때만 생긴다. 전부 지어낸 이름·주소)

| 유형 | 들어가는 법 |
|---|---|
| 보호자 | 아이디 `demo` / 비밀번호 `demo1234` |
| 어르신(김순자), 아이 2명(하늘: 초등 저학년, 별: 미취학) | 비밀번호가 없다 → `GET /api/auth/demo-accounts` 로 목록을 받아 `POST /api/auth/demo-login {"user_id": …}`, 또는 보호자로 초대 번호를 발급해 `POST /api/auth/invite/redeem` |
| 일반 사용자 | `demouser` / `demo1234` |
| 데모 가게 사장님 | `demostore` / `demo1234` (가게: "밥마중 데모 식당", 메뉴 12개) |
| 데모 운영자 | `demoadmin` / `demo1234` — `BM_DEMO_ADMIN=1` 일 때만(run_dev.sh 는 켠다. 공개 배포에서는 끈다) |
| 진짜 운영자 | `BM_ADMIN_LOGIN_ID`·`BM_ADMIN_PASSWORD` 환경 변수가 둘 다 있을 때만 만들어진다 |

실제 조사 음식점 29곳·메뉴 429개(`data/anam_*_candidates.csv`)는 `candidate`(입점 준비 중, 주문 불가)로 들어간다.

## 테스트

```bash
.venv/bin/python -m pytest tests/api -q            # 전체
.venv/bin/python -m pytest tests/api/test_family.py -q -x
```

- `tests/api/conftest.py` 가 임시 DB 앱, 가짜 시계, 역할별 로그인 도우미, 데이터 공장을 준다(파일 머리말에 쓰는 법).
  ```python
  def test_merchant_accepts(api, db):
      fam = api.family(seniors=1, children=["preschool"])      # 보호자 + 어르신 + 아이(연결됨)
      shop = api.merchant()                                    # 음식점 계정 + 주문 가능한 가게
      mid = api.menu(shop.restaurant_id, "김치찌개", 8000, allergens=["대두"])
      o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="paid")
      shop.ok("POST", f"/api/merchant/orders/{o['public_id']}/accept", json={"prep_minutes": 15})
      assert api.events(fam.guardian, types=("order.status_changed",))      # 보호자에게 이벤트가 갔다
  ```
- 시간이 필요한 테스트는 `clock.advance(minutes=16)`, `clock.set_kst(2026, 12, 7, 9, 0)`. 코드에서 시각은 `app.core.clock` 로만 얻는다.
- 자기 도메인 테스트는 `tests/api/test_<도메인>.py` 에 둔다. `conftest.py` 는 backend-engineer 만 고친다.
- 옛(v5) 백엔드 테스트 20개는 `tests/api/test_legacy_ported.py` 로 옮겼다(19개 실행, 1개는 기능이 대체돼 건너뜀).

## 폴더

```
backend/app/
  main.py            앱 만들기 · 라우터 자동 등록 · CSRF · 정적 서빙            (backend-engineer)
  core/              config runtime_settings db clock security deps access events audit ratelimit idempotency jobs errors contracts
  db/schema.sql      기반 스키마(000_base)                                     (backend-engineer 만 고친다)
  db/migrations/     NNN_<도메인>_<설명>.sql  ← 도메인 담당이 추가
  domain/            순수 규칙: rules(옛 rules.py) order_state money safety
  routers/<도메인>.py   HTTP(입력 검사·역할 검사)                              ← 도메인 담당이 추가
  services/<도메인>.py  업무 처리·트랜잭션                                     ← 도메인 담당이 추가
  voice/             음성팀
  seed.py            기준·데모 데이터
```

## 새 라우터 더하기 (main.py 를 고치지 않는다)

1. `backend/app/routers/<도메인>.py` 를 만든다. 서버가 뜰 때 이 폴더를 훑어 `router` 를 자동으로 등록한다(`_` 로 시작하는 파일은 제외).
2. 처리는 `backend/app/services/<도메인>.py` 에 둔다(음성 어댑터가 같은 함수를 부를 수 있게 HTTP 와 나눈다).

```python
# backend/app/routers/merchant.py
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from ..core import deps
from ..core.deps import Actor
from ..services import merchant

router = APIRouter(prefix="/api/merchant", tags=["merchant"])

class AcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")     # 모르는 칸은 400
    prep_minutes: int

@router.post("/orders/{order_id}/accept")
def accept(order_id: str, body: AcceptIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("merchant"))):
    return {"order": merchant.accept(conn, actor, order_id, body.prep_minutes)}
```

지킬 것
- 엔드포인트는 `def`(동기)로 쓴다. `async def` 안에서 sqlite 를 부르면 다른 요청이 멈춘다.
- 쓰기는 `with tx(conn):` 안에서(`from ..core.db import tx`). 읽고 → 판단하고 → 쓰는 일은 한 트랜잭션에 넣는다. 외부 호출(PG 등)은 트랜잭션 **밖**에서.
- 역할은 `deps.require_roles(...)`, 다른 사람의 정보는 `access.require_view(...)`(접근 기록이 남는다), 자기 가게·자기 가족이 아닌 것은 404.
- 오류는 `raise errors.ApiError(409, "code", "화면에 보여도 되는 쉬운 한국어")` 또는 `errors.conflict(...)` 등. 코드 이름은 계약 문서에 적힌 것을 쓴다.
- 주문 상태는 `order_status.transition(...)` 으로만 바꾼다. 이벤트는 `events.emit(...)`, 감사 기록은 `audit.audit(...)`.
- 시각은 `clock.now()`, 운영 값(5분·15분 등)은 `runtime_settings.get(conn, "이름")`, 주기 작업은 `jobs.register("이름", 초, fn)`.
- 구현하지 않은 API 에 가짜 응답을 두지 않는다(없으면 404 가 맞다).
- 모듈이 import 에서 깨지면 개발·테스트에서는 그 라우터만 빠지고 `/api/meta` 의 `routers_failed` 에 이름이 보인다(운영에서는 서버가 뜨지 않는다).

## 스키마 더하기 (schema.sql 을 고치지 않는다)

`backend/app/db/migrations/NNN_<도메인>_<설명>.sql` 을 더한다. 서버가 뜰 때 아직 적용하지 않은 파일을 **이름 순서로** 한 번씩 적용한다.

- 파일 하나 = 트랜잭션 하나. `BEGIN`/`COMMIT` 은 쓰지 않는다(실행기가 감싼다). 실패하면 그 파일은 통째로 취소되고 서버가 뜨지 않는다.
- 적용된 파일은 고치지 않는다(새 번호로 더한다). 다른 담당의 표에 칸을 더해야 하면 `docs/agents/change_requests.md` 에 적고 그 표의 소유자와 맞춘다.
- 번호 대역(서로 겹치지 않게). 2차 개발(T021~T029) 지시서가 정한 실제 번호다(T033 에서 표를 실제에 맞춤). 같은 도메인의 다음 파일은 `011_`, `041_` 처럼 대역 안에서 잇는다.

| 대역 | 담당·도메인 | 지금 있는 파일 |
|---|---|---|
| 000 | backend-engineer — 기반 스키마(`schema.sql` = `000_base`) | — |
| 010–019 | backend-engineer — 주소·카탈로그·즐겨찾기·리뷰(T021) | 없음 |
| 020–029 | backend-engineer — 장바구니·주문·아동 요청·쿠폰·문의(T022) | `020_orders_indexes.sql` |
| 030–039 | merchant-system-engineer — 음식점 관리자(T024) | 없음 |
| 040–049 | payment-engineer — 한도·승인·결제·환불·웹훅·모의 PG(T025) | `040_payments_mock_pg.sql` |
| 050–059 | delivery-integration-engineer — 배달(T026) | `050_delivery_fail_reason.sql` |
| 060–069 | personalization-engineer, memory-curator — 추천·개인화(T027) | `060_personalization_settings.sql` |
| 070–079 | privacy-security-engineer — 개인정보(T028) | `070_privacy_retention.sql` |
| 080–089 | voice-lead, speech-engineer — 음성(T029) | 없음 |
| 090–099 | backend-engineer — 운영자(T023) | `090_admin_records.sql` |
| 900–999 | devops-engineer, qa-tester | 없음 |

## 옛 자료 가져오기

```bash
.venv/bin/python scripts/import_legacy.py --db var/dev_8610.db                       # 기준·데모 자료(여러 번 돌려도 같다)
.venv/bin/python scripts/import_legacy.py --db … --v5-db 옛DB.db                      # v5 프로토타입 백엔드의 SQLite
.venv/bin/python scripts/import_legacy.py --db … --family-json family.json --guardian demo
```
옮기는 것과 옮기지 않는 것은 스크립트 머리말에 있다. 지금 옮길 실제 사용자 자료는 없다(`docs/00_existing_system_analysis.md` 5.2).

## 의존성

`backend/requirements.txt`. 이번 기반 작업에서 **새 패키지는 넣지 않았다**(비밀번호 해시 scrypt·HMAC·SQLite 모두 표준 라이브러리).
새 패키지가 꼭 필요하면 이유와 함께 requirements.txt 에 적고 `uv pip install --python .venv/bin/python <패키지>`.

## 운영 메모

- 백업: `sqlite3 var/bapmajung.db ".backup '경로/app-YYYYmmdd.db'"`(파일 복사 대신. WAL 일관성). 복구 뒤 `PRAGMA integrity_check`.
- 상태 확인: `GET /healthz`(DB `SELECT 1`). 로그: `var/log/app.log`(날짜별 7일, 비밀번호·토큰·번호는 가려서 남는다). 오류는 `error_log` 표에도 남는다.
- SQLite 파일을 네트워크 디스크에 두지 않는다. 서버를 2대 이상으로 늘려야 하면 PostgreSQL 전환을 검토한다(`docs/research/deployment_options.md` 4절).
