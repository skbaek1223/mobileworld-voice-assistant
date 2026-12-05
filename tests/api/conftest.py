"""API 테스트 공통 도구 (소유: backend-engineer). 모든 담당이 `tests/api/test_<도메인>.py` 에서 그대로 쓴다.

    .venv/bin/python -m pytest tests/api -q

주는 것(fixture)
  settings  테스트용 설정(임시 DB, 빠른 비밀번호 해시, 데모 시드 꺼짐, X-Forwarded-For 신뢰)
  app       FastAPI 앱(임시 DB에 스키마·마이그레이션 적용됨)
  clock     가짜 시계(자동 적용). 2026-12-04 12:00 KST(금) 에서 시작하고 부를 때마다 1ms 씩 간다.
            clock.advance(minutes=16), clock.set_kst(2026, 12, 7, 9, 0)
  client    로그인하지 않은 클라이언트
  db        테스트 DB 연결(sqlite3.Row). 직접 조회·확인용
  api       역할별 로그인 도우미와 데이터 공장(아래 Api 클래스)

자주 쓰는 것
  g = api.guardian()                       # 새 보호자로 가입·로그인한 클라이언트 (g.user_id, g.get/post…)
  fam = api.family(seniors=1, children=["lower_elementary", "preschool"])       # accept=False 면 어르신이 아직 연결을 받아들이지 않은 상태
  fam.guardian / fam.seniors[0] / fam.children[0]      # 각각 로그인된 클라이언트(.user_id, .member_id)
  m = api.merchant()                       # 음식점 계정 + 주문 가능한 데모 가게 (m.restaurant_id)
  a = api.admin()
  rid = api.restaurant(status="candidate") ; mid = api.menu(rid, "김치찌개", 8000, allergens=["대두"])
  o = api.order(fam.seniors[0].user_id, rid, [(mid, 2)], status="paid")     # 주문 한 건을 DB 에 바로 만든다
  api.events(g)                            # 그 사용자에게 온 이벤트 목록

규칙: 이 파일은 backend-engineer 만 고친다. 도우미가 더 필요하면 자기 테스트 파일에 두거나 change_requests.md 에 적는다.
"""
from __future__ import annotations

import itertools
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core import access, clock as app_clock, config, db as app_db, runtime_settings, security  # noqa: E402
from app.core.db import tx  # noqa: E402
from app.domain import money  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services import auth, order_status  # noqa: E402

PASSWORD = "test-pw-1234"
START = datetime(2026, 12, 4, 3, 0, 0, tzinfo=timezone.utc)      # 2026-12-04 12:00 KST, 금요일
_seq = itertools.count(1)


class FakeClock:
    def __init__(self, start=START):
        self.t = start

    def __call__(self):
        self.t += timedelta(milliseconds=1)
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)

    def set(self, dt: datetime):
        self.t = dt.astimezone(timezone.utc)

    def set_kst(self, y, mo, d, h=0, mi=0):
        self.t = datetime(y, mo, d, h, mi, tzinfo=app_clock.KST).astimezone(timezone.utc)


@pytest.fixture(autouse=True)
def clock():
    c = FakeClock()
    app_clock.set_clock(c)
    yield c
    app_clock.set_clock(None)


@pytest.fixture
def settings(tmp_path) -> config.Settings:
    return config.Settings(
        env="test", db_path=tmp_path / "test.db", web_dir=tmp_path / "web", log_dir=tmp_path / "log",
        secret_key="test-secret-" + "0" * 32, scrypt_n=2 ** 10, trust_proxy_headers=True,
        demo_seed=False, demo_login=False)


@pytest.fixture
def app(settings):
    application = create_app(settings)
    with TestClient(application):          # 서버 시작 절차(스키마·기준 데이터)를 한 번 돌린다
        yield application


class Client(TestClient):
    """로그인 상태를 가진 테스트 클라이언트. user_id·member_id 는 로그인 도우미가 채운다."""
    user_id: int | None = None
    member_id: int | None = None
    restaurant_id: int | None = None
    login_id: str | None = None

    def ok(self, method: str, url: str, expect: int = 200, **kw):
        """요청을 보내고 상태 코드를 확인한 뒤 JSON 을 돌려준다."""
        r = self.request(method, url, **kw)
        assert r.status_code == expect, f"{method} {url} → {r.status_code} {r.text}"
        return r.json()


def err(response) -> str:
    """오류 응답의 code."""
    return response.json()["error"]["code"]


@pytest.fixture
def db(app, settings):
    conn = app_db.connect(settings.db_path)
    yield conn
    conn.close()


@pytest.fixture
def client(app) -> Client:
    return Client(app, raise_server_exceptions=False)


class Family:
    def __init__(self):
        self.guardian: Client | None = None
        self.family_id: int | None = None
        self.seniors: list[Client] = []
        self.children: list[Client] = []


class Api:
    def __init__(self, app, settings, conn):
        self.app, self.settings, self.conn = app, settings, conn

    # ---------------------------------------------------------- 클라이언트
    def anon(self, ip: str | None = None, slot: str | None = None) -> Client:
        """로그인하지 않은 새 클라이언트. ip 를 주면 그 주소에서 온 것처럼 보낸다(시도 제한 테스트용)."""
        c = Client(self.app, raise_server_exceptions=False)
        if ip:
            c.headers["X-Forwarded-For"] = ip
        if slot:
            c.headers["X-BM-Slot"] = slot
        return c

    def signup(self, role: str = "guardian", *, login_id: str | None = None, password: str = PASSWORD, display_name: str | None = None) -> Client:
        c = self.anon()
        login_id = login_id or f"{role[:5]}{next(_seq):04d}"
        body = c.ok("POST", "/api/auth/signup", 201, json={
            "role": role, "login_id": login_id, "password": password,
            "display_name": display_name or f"테스트{login_id[-4:]}", "agree_terms": True, "agree_privacy": True})
        c.user_id, c.login_id = body["user"]["id"], login_id
        if body["family"]:
            c.member_id = body["family"]["member_id"]
        return c

    def login(self, login_id: str, password: str = PASSWORD, **kw) -> Client:
        c = self.anon(**kw)
        body = c.ok("POST", "/api/auth/login", json={"login_id": login_id, "password": password})
        c.user_id, c.login_id = body["user"]["id"], login_id
        return c

    def guardian(self, **kw) -> Client:
        return self.signup("guardian", **kw)

    def general(self, **kw) -> Client:
        return self.signup("general", **kw)

    def as_user(self, user_id: int, kind: str = "password") -> Client:
        """가입·로그인 API 를 거치지 않고 그 사용자의 세션을 바로 만든다(음식점·운영자·가져온 계정 등)."""
        with tx(self.conn):
            token, _sid, _ = auth.create_session(self.conn, self.settings, user_id, kind)
        c = self.anon()
        c.cookies.set("bm_sid", token)
        c.user_id = user_id
        return c

    def user(self, role: str, *, display_name: str | None = None, login_id: str | None = None, child_age_band: str | None = None,
             managed: bool = False) -> int:
        """사용자 한 줄을 DB 에 바로 만든다. user_id 를 돌려준다."""
        with tx(self.conn):
            n = next(_seq)
            return auth.create_user(self.conn, self.settings, role=role, display_name=display_name or f"{role}{n}",
                                    login_id=None if managed else (login_id or f"{role[:5]}{n:04d}"),
                                    password=None if managed else PASSWORD, child_age_band=child_age_band, managed=managed)

    def admin(self) -> Client:
        return self.as_user(self.user("admin"))

    def merchant(self, restaurant_id: int | None = None, **restaurant_fields) -> Client:
        """음식점 계정. restaurant_id 를 안 주면 주문 가능한 데모 가게를 하나 만든다."""
        uid = self.user("merchant")
        rid = restaurant_id or self.restaurant(**restaurant_fields)
        with tx(self.conn):
            self.conn.execute("INSERT INTO restaurant_staff(restaurant_id, user_id, staff_role, created_at) VALUES (?,?, 'owner', ?)",
                              (rid, uid, app_clock.now_iso()))
        c = self.as_user(uid)
        c.restaurant_id = rid
        return c

    # ---------------------------------------------------------- 가족
    def add_member(self, guardian: Client, role: str = "senior", *, name: str | None = None, band: str | None = None,
                   link: bool = True, accept: bool = True) -> Client:
        """보호자가 구성원을 만들고(실제 API), 초대 번호로 기기를 연결하고, 어르신이면 연결을 받아들인다.
        link=False 면 프로필만 만든다(로그인 안 된 클라이언트가 돌아온다). accept=False 면 어르신 동의 전(pending_consent)."""
        body = {"member_role": role, "display_name": name or ("어르신" if role == "senior" else "아이") + str(next(_seq))}
        if role == "child":
            body.update(child_age_band=band or "lower_elementary", guardian_consent=True)
        m = guardian.ok("POST", "/api/family/members", 201, json=body)["member"]
        c = self.anon()
        c.user_id, c.member_id = m["user_id"], m["id"]
        if not link:
            return c
        code = guardian.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
        c.ok("POST", "/api/auth/invite/redeem", json={"code": code})
        if role == "senior" and accept:
            c.ok("POST", f"/api/me/family-links/{m['id']}/accept")
        return c

    def family(self, seniors: int = 1, children=(), accept: bool = True) -> Family:
        """보호자 1명 + 어르신 N명 + 아이들(연령대 목록). 연결이 끝난(active) 가족이다 — 보호자가 구성원의 주문 내역을 본다(D27)."""
        f = Family()
        f.guardian = self.guardian()
        f.family_id = f.guardian.ok("GET", "/api/family")["family"]["id"]
        for _ in range(seniors):
            f.seniors.append(self.add_member(f.guardian, "senior", accept=accept))
        for band in children:
            f.children.append(self.add_member(f.guardian, "child", band=band))
        return f

    # ---------------------------------------------------------- 데이터 공장(DB 에 바로 넣는다)
    def restaurant(self, *, status: str = "demo", approved: bool | None = None, open_all_day: bool = True, name: str | None = None,
                   delivery_fee: int | None = 2000, min_order_amount: int | None = 0, **fields) -> int:
        """음식점 한 곳. 기본은 주문 가능한 데모 가게(운영자 승인됨, 매일 24시간). status="candidate" 면 주문 불가 가게."""
        now = app_clock.now_iso()
        if approved is None:
            approved = status in ("partner", "demo")
        cols = {"name": name or f"테스트 가게 {next(_seq)}", "status": status, "admin_approved": int(approved),
                "delivery_available": 1, "takeout_available": 1, "delivery_fee": delivery_fee, "min_order_amount": min_order_amount,
                "service_area_id": self.conn.execute("SELECT id FROM service_areas WHERE dong = '안암동'").fetchone()[0],
                "created_at": now, "updated_at": now}
        cols.update(fields)
        with tx(self.conn):
            rid = self.conn.execute(f"INSERT INTO restaurants({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())).lastrowid
            if open_all_day:
                for wd in range(7):
                    self.conn.execute("INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time) VALUES (?,?,'00:00','24:00')", (rid, wd))
        return rid

    def menu(self, restaurant_id: int, name: str | None = None, price: int | None = 8000, *, allergens="unknown", tags=(),
             food_category: str | None = None, options=(), **fields) -> int:
        """메뉴 하나. allergens: "unknown"(정보 없음, 기본) 또는 목록([] = 가게가 '표시할 재료 없음'이라고 알림).
        options: [("밥 양", [("보통", 0), ("많이", 1000)])] 처럼 주면 옵션 묶음을 만든다(각각 1개 필수 선택)."""
        now = app_clock.now_iso()
        cols = {"restaurant_id": restaurant_id, "name": name or f"메뉴{next(_seq)}", "price": price, "food_category": food_category,
                "tags_json": json.dumps(list(tags), ensure_ascii=False),
                "allergens_json": None if allergens == "unknown" else json.dumps(list(allergens), ensure_ascii=False),
                "allergen_status": "unknown" if allergens == "unknown" else "declared", "created_at": now, "updated_at": now}
        cols.update(fields)
        with tx(self.conn):
            mid = self.conn.execute(f"INSERT INTO menus({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())).lastrowid
            for gname, opts in options:
                gid = self.conn.execute("INSERT INTO menu_option_groups(menu_id, name, min_select, max_select) VALUES (?,?,1,1)", (mid, gname)).lastrowid
                for i, (oname, delta) in enumerate(opts):
                    self.conn.execute("INSERT INTO menu_options(group_id, name, price_delta, sort_order) VALUES (?,?,?,?)", (gid, oname, delta, i))
        return mid

    def address(self, user_id: int, *, in_area: bool = True, created_by: int | None = None, default: bool = True) -> int:
        """주소 한 줄. in_area=True 면 서비스 지역(성북구 안암동), False 면 서비스 준비 지역(목록 밖의 동)."""
        now = app_clock.now_iso()
        area = self.conn.execute("SELECT id FROM service_areas WHERE dong = '안암동'").fetchone()[0]
        sigungu, dong = ("성북구", "안암동") if in_area else ("해운대구", "우동")
        with tx(self.conn):
            return self.conn.execute(
                """INSERT INTO addresses(user_id, label, sigungu, dong, detail, service_area_id, is_default, is_demo, created_by_user_id, created_at, updated_at)
                   VALUES (?, '집', ?, ?, '(테스트 주소) 101호', ?, ?, 1, ?, ?, ?)""",
                (user_id, sigungu, dong, area if in_area else None, int(default), created_by or user_id, now, now)).lastrowid

    def setting(self, key: str, value) -> None:
        """운영 설정 값을 바꾼다(예: api.setting("merchant_accept_timeout_min", 1))."""
        with tx(self.conn):
            runtime_settings.set_(self.conn, key, value, None)

    def order(self, user_id: int, restaurant_id: int, items, *, status: str = "paid", placed_by: int | None = None,
              payer: int | None = None, fulfillment: str = "delivery") -> dict:
        """주문 한 건을 DB 에 바로 만든다(주문 API·결제를 거치지 않는다). items: [(menu_id, 수량)].
        금액은 app.domain.money 로 계산하고, 상태 기록 첫 줄과 이벤트도 실제와 같게 남긴다.
        주의: 결제·한도 예약 줄은 만들지 않는다. 그것이 필요한 테스트는 결제 담당의 도우미로 따로 만든다."""
        placed_by = placed_by or user_id
        lines = []
        for menu_id, qty in items:
            m = self.conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone()
            lines.append({"menu_id": menu_id, "menu_name": m["name"], "food_category": m["food_category"], "unit_price": m["price"],
                          "options_amount": 0, "quantity": qty, "options": []})
        r = self.conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
        amounts = money.totals(lines, fulfillment=fulfillment, restaurant_fee=r["delivery_fee"])
        fam = self.conn.execute("SELECT family_id FROM family_members WHERE user_id = ? AND status = 'active'", (user_id,)).fetchone()
        if payer is None:
            g = access.guardians_of(self.conn, user_id)
            payer = g[0] if g else user_id
        now = app_clock.now_iso()
        pid = security.new_public_id("ord")
        with tx(self.conn):
            oid = self.conn.execute(
                """INSERT INTO orders(public_id, user_id, placed_by_user_id, ordered_by, family_id, payer_user_id, restaurant_id, fulfillment,
                                      status, status_changed_at, items_amount, delivery_fee, discount_amount, total_amount, snapshot_hash,
                                      created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pid, user_id, placed_by, "self" if placed_by == user_id else "guardian", fam[0] if fam else None, payer, restaurant_id,
                 fulfillment, status, now, amounts["items_amount"], amounts["delivery_fee"], amounts["discount_amount"], amounts["total_amount"],
                 money.snapshot_hash(user_id=user_id, restaurant_id=restaurant_id, fulfillment=fulfillment, lines=lines, amounts=amounts),
                 now, now)).lastrowid
            for l in lines:
                self.conn.execute(
                    """INSERT INTO order_items(order_id, menu_id, menu_name, food_category, unit_price, quantity, options_amount, line_amount)
                       VALUES (?,?,?,?,?,?,0,?)""",
                    (oid, l["menu_id"], l["menu_name"], l["food_category"], l["unit_price"], l["quantity"], l["unit_price"] * l["quantity"]))
            order_status.record_created(self.conn, oid, actor_type="customer" if placed_by == user_id else "guardian", actor_user_id=placed_by)
        return {"id": oid, "public_id": pid, **amounts, "status": status}

    # ---------------------------------------------------------- 확인 도우미
    def events(self, c: Client, after: int = 0, types: tuple = ()) -> list[dict]:
        ev = c.ok("GET", f"/api/events?after={after}&limit=200")["events"]
        return [e for e in ev if not types or e["type"] in types]

    def row(self, sql: str, params=()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def count(self, table: str, where: str = "1=1", params=()) -> int:
        return self.conn.execute(f"SELECT count(*) FROM {table} WHERE {where}", params).fetchone()[0]


@pytest.fixture
def api(app, settings, db) -> Api:
    return Api(app, settings, db)
