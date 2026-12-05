"""시드(데모 가족·데모 음식점·조사 음식점)와 옛 자료 가져오기. 여러 번 돌려도 결과가 같아야 한다."""
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.core import db as app_db, security
from app.main import create_app
from conftest import ROOT, Client

LEGACY = ROOT / "legacy" / "running_app_1116" / "data"
pytestmark = pytest.mark.skipif(not (LEGACY / "menus.json").exists(), reason="legacy 데이터 폴더가 없음")


def _load_script():
    spec = importlib.util.spec_from_file_location("import_legacy", ROOT / "scripts" / "import_legacy.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["import_legacy"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def demo_app(settings):
    st = settings.with_(demo_seed=True, demo_login=True)
    app = create_app(st)
    with TestClient(app):
        yield app, st


def test_demo_seed_contents(demo_app):
    app, st = demo_app
    conn = app_db.connect(st.db_path)
    r = conn.execute("SELECT * FROM restaurants WHERE status = 'demo'").fetchall()
    assert len(r) == 1 and r[0]["admin_approved"] == 1 and "데모" in r[0]["name"] and "실제 가게가 아니고" in r[0]["description"]
    menus = conn.execute("SELECT * FROM menus WHERE restaurant_id = ? ORDER BY code", (r[0]["id"],)).fetchall()
    legacy = json.loads((LEGACY / "menus.json").read_text(encoding="utf-8"))
    assert [(m["code"], m["name"], m["price"], bool(m["is_available"])) for m in menus] == \
        [(m["id"], m["name"], m["price"], m["available"]) for m in legacy]                      # 옛 메뉴 12개 그대로
    assert all(m["allergen_status"] == "declared" for m in menus)
    assert json.loads(menus[1]["allergens_json"]) == ["고등어"] and json.loads(menus[0]["tags_json"]) == ["저염", "부드러운음식"]
    n = conn.execute("SELECT n.* FROM menu_nutrition n JOIN menus m ON m.id = n.menu_id WHERE m.code = 'm01'").fetchone()
    assert n["sodium_mg"] == 666 and n["confidence"] == "low"                                    # 추정치 표시가 따라온다
    m12 = conn.execute("SELECT n.* FROM menu_nutrition n JOIN menus m ON m.id = n.menu_id WHERE m.code = 'm12'").fetchone()
    assert m12["sodium_mg"] is None                                                              # 모르는 값은 NULL 그대로
    assert conn.execute("SELECT count(*) FROM health_conditions").fetchone()[0] == 4
    assert conn.execute("SELECT count(*) FROM restaurant_hours WHERE restaurant_id = ?", (r[0]["id"],)).fetchone()[0] == 7
    assert conn.execute("SELECT count(*) FROM users WHERE role = 'admin'").fetchone()[0] == 0    # 운영자 계정은 시드로 만들지 않는다
    assert conn.execute("SELECT count(*) FROM users WHERE is_demo = 0").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM reviews").fetchone()[0] == 0                       # 가짜 리뷰를 만들지 않는다
    assert [tuple(r) for r in conn.execute("SELECT sigungu, dong FROM service_areas ORDER BY id")] == [("성북구", "안암동"), ("성북구", "종암동"), ("동대문구", "제기동")]
    addr = conn.execute("SELECT * FROM addresses WHERE is_demo = 1").fetchall()
    assert len(addr) == 6 and all(a["dong"] == "안암동" and a["service_area_id"] and "데모 주소" in a["detail"] for a in addr)
    # T033: 데모 메뉴 12개에 예시 사진(파일이 실제로 있음), 로그인 계정에 약관·개인정보 동의 기록(S-07)
    assert [(m["image_path"], m["image_is_example"]) for m in menus] == [(f"/shared/img/sample_menus/{m['code']}.jpg", 1) for m in menus]
    assert all((ROOT / "web" / m["image_path"].lstrip("/")).exists() for m in menus)
    for login in ("demo", "demouser", "demostore"):
        kinds = {r[0] for r in conn.execute("SELECT c.kind FROM consents c JOIN users u ON u.id = c.user_id WHERE u.login_id = ? AND c.granted = 1", (login,))}
        assert {"terms", "privacy"} <= kinds, login
    conn.close()


def test_real_restaurants_are_candidates_only(demo_app):
    app, st = demo_app
    conn = app_db.connect(st.db_path)
    rows = conn.execute("SELECT * FROM restaurants WHERE external_ref LIKE 'raw:%'").fetchall()
    import csv
    src_r = list(csv.DictReader(open(ROOT / "data" / "anam_restaurant_candidates.csv", encoding="utf-8-sig")))
    src_m = list(csv.DictReader(open(ROOT / "data" / "anam_menu_candidates.csv", encoding="utf-8-sig")))
    assert len(rows) == len(src_r) >= 20                                                         # 최종 후보 파일의 행 수 그대로
    assert {r["status"] for r in rows} == {"candidate"} and all(r["admin_approved"] == 0 for r in rows)
    assert all(r["source_url"] and r["verified_date"] and r["verify_status"] for r in rows)       # 출처·확인 날짜가 따라온다
    assert {r["verify_status"] for r in rows} <= {"확인됨", "부분확인"} and all(r["service_category"] for r in rows)
    assert all(r["min_order_amount"] is None and r["delivery_fee"] is None for r in rows)         # 빈칸은 '확인 못 함' — 0 으로 채우지 않는다
    menus = conn.execute("SELECT m.* FROM menus m JOIN restaurants r ON r.id = m.restaurant_id WHERE r.external_ref LIKE 'raw:%'").fetchall()
    assert len(menus) == len(src_m) and all(m["allergen_status"] == "unknown" and m["allergens_json"] is None for m in menus)
    assert sum(m["price"] is None for m in menus) == sum(not (m["price_krw"] or "").strip() for m in src_m)   # 가격을 못 찾은 메뉴는 NULL
    assert all(m["source_url"] and m["verified_date"] for m in menus) and any(m["price_note"] for m in menus)   # 메뉴마다 출처(D26)
    assert conn.execute("SELECT count(*) FROM restaurant_staff s JOIN restaurants r ON r.id = s.restaurant_id WHERE r.status <> 'demo'").fetchone()[0] == 0
    conn.close()


def test_seed_is_idempotent(demo_app):
    app, st = demo_app
    conn = app_db.connect(st.db_path)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    snap = lambda: {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    before = snap()
    seed.bootstrap(conn, st)
    seed.bootstrap(conn, st)
    assert snap() == before
    conn.close()


def test_demo_accounts_can_log_in(demo_app):
    app, st = demo_app
    c = Client(app)
    b = c.ok("POST", "/api/auth/login", json={"login_id": "demo", "password": "demo1234"})
    assert (b["user"]["role"], b["user"]["is_demo"]) == ("guardian", True)
    members = c.ok("GET", "/api/family")["members"]
    assert [(m["member_role"], m["child_age_band"], m["status"]) for m in members] == \
        [("senior", None, "active"), ("senior", None, "active"), ("child", "lower_elementary", "active"),
         ("child", "preschool", "active")]                                    # D31(T036): 어르신 2명(김순자·박영호) + 아이 2명
    for login in ("demouser", "demostore"):
        assert Client(app).post("/api/auth/login", json={"login_id": login, "password": "demo1234"}).status_code == 200
    # 데모로 둘러보기: 비밀번호가 없는 어르신·아이 데모 계정도 들어갈 수 있다(데모 계정만, 운영자 제외)
    accounts = Client(app).ok("GET", "/api/auth/demo-accounts")["accounts"]
    assert {a["role"] for a in accounts} == {"guardian", "senior", "child", "general", "merchant"}       # 데모 운영자는 BM_DEMO_ADMIN 을 켰을 때만
    senior = next(a for a in accounts if a["role"] == "senior")
    s = Client(app)
    me = s.ok("POST", "/api/auth/demo-login", json={"user_id": senior["user_id"]})
    assert (me["user"]["role"], me["session"]["kind"], me["family"]["link_status"]) == ("senior", "demo", "active")
    # 초대 번호로도 데모 어르신 기기를 연결할 수 있다
    code = c.ok("POST", f"/api/family/members/{members[0]['id']}/invite", 201)["invite"]["code"]
    assert Client(app).ok("POST", "/api/auth/invite/redeem", json={"code": code})["user"]["id"] == senior["user_id"]


def test_demo_login_refuses_real_and_admin_accounts(demo_app):
    app, st = demo_app
    conn = app_db.connect(st.db_path)
    now = "2026-12-04T03:00:00.000Z"
    real = conn.execute("INSERT INTO users(role, login_id, display_name, created_at, updated_at) VALUES ('general', 'real0001', '실사용자', ?, ?)", (now, now)).lastrowid
    real_admin = conn.execute("INSERT INTO users(role, login_id, display_name, created_at, updated_at) VALUES ('admin', 'adm00001', '운영자', ?, ?)", (now, now)).lastrowid
    flagged = conn.execute("INSERT INTO users(role, login_id, display_name, is_demo, created_at, updated_at) VALUES ('admin', 'adm00002', '운영자', 1, ?, ?)", (now, now)).lastrowid
    conn.close()
    for uid in (real, real_admin, flagged, 999999):           # 데모 운영자 스위치가 꺼져 있으면 운영자 역할로는 들어갈 수 없다
        assert Client(app).post("/api/auth/demo-login", json={"user_id": uid}).status_code == 404


def test_demo_admin_only_with_its_own_switch(settings, tmp_path):
    """PRD FR-010 은 여섯 유형 모두 데모로 들어가게 한다. 운영자 데모는 따로 켜야 한다(공개 배포에서는 끈다)."""
    st = settings.with_(db_path=tmp_path / "da.db", demo_seed=True, demo_login=True, demo_admin=True)
    app = create_app(st)
    with TestClient(app):
        accounts = Client(app).ok("GET", "/api/auth/demo-accounts")["accounts"]
        assert {a["role"] for a in accounts} == {"guardian", "senior", "child", "general", "merchant", "admin"}
        admin = next(a for a in accounts if a["role"] == "admin")
        me = Client(app).ok("POST", "/api/auth/demo-login", json={"user_id": admin["user_id"]})
        assert (me["user"]["role"], me["user"]["is_demo"], me["user"]["home_path"]) == ("admin", True, "/admin/")


def test_admin_is_created_only_from_env(settings, tmp_path):
    st = settings.with_(db_path=tmp_path / "a.db", admin_login_id="opsadmin", admin_password="ops-secret-pw-77")
    app = create_app(st)
    with TestClient(app):
        c = Client(app)
        assert c.ok("POST", "/api/auth/login", json={"login_id": "opsadmin", "password": "ops-secret-pw-77"})["user"]["role"] == "admin"
    weak = settings.with_(db_path=tmp_path / "b.db", admin_login_id="opsadmin", admin_password="short")
    with TestClient(create_app(weak)):
        conn = app_db.connect(weak.db_path)
        assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == 0        # 규칙에 안 맞는 비밀번호로는 만들지 않는다
        conn.close()


def _make_v5_db(path: Path):
    """v5 프로토타입 백엔드의 스키마로 가짜 DB 를 만든다(실제 사용자 자료가 없어 테스트용으로 만든 값)."""
    import hashlib
    schema = (ROOT / "legacy" / "agent-company" / "product" / "server" / "schema.sql").read_text(encoding="utf-8")
    c = sqlite3.connect(path)
    c.executescript(schema)
    salt = "00112233445566778899aabbccddeeff"
    h = hashlib.pbkdf2_hmac("sha256", b"oldpw1234", bytes.fromhex(salt), 120000).hex()
    t0 = 1762394400000
    c.execute("INSERT INTO guardians VALUES ('kim01', '김보호', ?, ?, 120000, 0, ?)", (salt, h, t0))
    c.execute("INSERT INTO families VALUES ('135790', 'kim01', '아버지', ?)", (t0,))
    c.execute("INSERT INTO settings VALUES ('135790', '아버지', '아드님', '대전시 한빛구 행복로 12', '가상 카드 A', ?, ?, ?, ?, ?, 'pb', ?)",
              ('["생선"]', '["새우"]', '["저염"]', '["부드러운음식"]', '["hypertension"]', t0))
    c.execute("INSERT INTO orders VALUES ('o1', '135790', 'm01', '들깨미역국 정식', '국·찌개', 8500, '대전시 한빛구 행복로 12', '가상 카드 A', 'parent', 'pb', '123', ?, NULL, ?)", (t0 + 1000, t0 + 40000))
    c.execute("INSERT INTO orders VALUES ('o2', '135790', 'm02', '고등어구이 정식', '생선', 9500, '대전시 한빛구 행복로 12', '가상 카드 A', 'guardian', 'pb', '124', ?, ?, NULL)", (t0 + 90000, t0 + 95000))
    c.execute("INSERT INTO platform_calls(platform, op, request_json, response_json, at) VALUES ('pb', 'placeOrder', '{}', '{\"code\": 200}', ?)", (t0 + 1000,))
    c.commit()
    c.close()


def test_import_v5_db_twice_gives_same_result(settings, tmp_path):
    mod = _load_script()
    v5 = tmp_path / "v5.db"
    _make_v5_db(v5)
    first = mod.run(settings, v5_db=v5)
    assert first["v5_db"] == {"guardians": 1, "families": 1, "orders": 2, "profile_items": 5, "adapter_calls": 1}
    second = mod.run(settings, v5_db=v5)
    assert second["added_rows"] == {} and second["total_rows"] == first["total_rows"]          # 다시 돌려도 늘지 않는다
    assert second["v5_db"] == {"guardians": 0, "families": 0, "orders": 0, "profile_items": 0, "adapter_calls": 0}

    conn = app_db.connect(settings.db_path)
    u = conn.execute("SELECT * FROM users WHERE login_id = 'kim01'").fetchone()
    assert u["role"] == "guardian" and u["password_hash"].startswith("pbkdf2_sha256$120000$")
    m = conn.execute("SELECT m.*, s.display_name FROM family_members m JOIN users s ON s.id = m.user_id WHERE m.member_role = 'senior' AND m.created_by_user_id = ?", (u["id"],)).fetchone()
    assert (m["display_name"], m["status"], m["guardian_title"]) == ("아버지", "invited", "아드님")     # 본인 동의 전이라 연결은 꺼져 있다
    a = conn.execute("SELECT * FROM addresses WHERE user_id = ?", (m["user_id"],)).fetchone()
    assert a["detail"].startswith("대전") and a["dong"] is None and a["service_area_id"] is None    # 동을 모르는 옛 주소 → 서비스 준비 지역
    items = {(r["kind"], r["key"]): (r["source"], r["confirm_status"], r["is_sensitive"]) for r in conn.execute("SELECT * FROM profile_items WHERE user_id = ?", (m["user_id"],))}
    assert items[("allergy", "새우")] == ("import_legacy", "unconfirmed", 1) and items[("health_condition", "hypertension")][2] == 1
    assert items[("category_pref", "생선")] == ("import_legacy", "unconfirmed", 0)
    orders = {r["legacy_ref"]: r for r in conn.execute("SELECT * FROM orders WHERE legacy_ref LIKE 'v5:%'")}
    assert (orders["v5:o1"]["status"], orders["v5:o1"]["ordered_by"], orders["v5:o1"]["total_amount"]) == ("delivered", "self", 8500)
    assert (orders["v5:o2"]["status"], orders["v5:o2"]["ordered_by"], orders["v5:o2"]["placed_by_user_id"]) == ("canceled", "guardian", u["id"])
    assert orders["v5:o1"]["acknowledged_at"] and orders["v5:o1"]["created_at"].startswith("2025-11-06")
    assert conn.execute("SELECT count(*) FROM payments").fetchone()[0] == 0                         # 옛 기록에는 결제가 없었다 — 지어내지 않는다
    assert conn.execute("SELECT count(*) FROM delivery_adapter_calls WHERE adapter = 'legacy:pb'").fetchone()[0] == 1
    conn.close()

    # 가져온 보호자는 옛 비밀번호로 로그인되고, 그때 해시가 새 방식으로 바뀐다
    app = create_app(settings)
    with TestClient(app):
        c = Client(app)
        assert c.post("/api/auth/login", json={"login_id": "kim01", "password": "wrong-old-pw"}).status_code == 401
        assert c.ok("POST", "/api/auth/login", json={"login_id": "kim01", "password": "oldpw1234"})["user"]["display_name"] == "김보호"
        conn = app_db.connect(settings.db_path)
        new_hash = conn.execute("SELECT password_hash FROM users WHERE login_id = 'kim01'").fetchone()[0]
        conn.close()
        assert new_hash.startswith("scrypt$") and security.verify_password("oldpw1234", new_hash)
        assert c.ok("GET", "/api/family")["members"][0]["status"] == "invited"


def test_import_voice_family_json(settings, tmp_path):
    mod = _load_script()
    fj = tmp_path / "family.json"
    fj.write_text(json.dumps({"settings": {"parentName": "어머니", "guardianTitle": "따님", "address": "서울 성북구 안암동 (가져온 주소)",
                                           "allergies": ["땅콩"], "preferredCategories": ["죽"]},
                              "orders": [{"id": "o9", "menuId": "m04", "menuName": "전복죽", "category": "죽", "price": 10000,
                                          "orderedBy": "parent", "createdAt": 1762394400000, "cancelled": True}]}, ensure_ascii=False), encoding="utf-8")
    mod.run(settings)                                           # 데모 가족을 먼저 만든다
    r1 = mod.run(settings, family_json=fj, guardian="demo")
    assert r1["family_json"]["orders"] == 1 and r1["family_json"]["profile_items"] == 2
    r2 = mod.run(settings, family_json=fj, guardian="demo")
    assert r2["added_rows"] == {}
    empty = tmp_path / "empty.json"
    empty.write_text('{"settings": null, "orders": []}', encoding="utf-8")     # 지금 배포 서버의 family.json 모양(비어 있음)
    fresh = settings.with_(db_path=tmp_path / "fresh.db")
    mod.run(fresh)
    assert mod.run(fresh, family_json=empty, guardian="demo")["added_rows"] == {}       # 빈 파일로는 아무것도 생기지 않는다
    conn = app_db.connect(settings.db_path)
    o = conn.execute("SELECT * FROM orders WHERE legacy_ref = 'voice:o9'").fetchone()
    assert o["status"] == "canceled"
    conn.close()
