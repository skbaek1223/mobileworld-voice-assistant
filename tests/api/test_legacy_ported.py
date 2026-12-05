"""기존(v5) 백엔드 테스트 20개를 v6 로 옮긴 것. 원본: legacy/agent-company/product/server/tests/test_server.py

옮긴 방법(테스트 이름은 원본과 같다)
  - 서버·인증 테스트 12개: v6 API 로 같은 것을 확인한다(주소·오류 코드가 바뀐 곳은 주석에 적음).
  - 설정·추천·주문 규칙 테스트 5개: 그 API(추천·주문)는 다음 작업에서 만들므로, 옮겨 온 규칙 함수(app.domain.rules)와
    v6 기반 함수(상태 기계·접근 권한)로 같은 규칙을 확인한다. API 수준 확인은 그 도메인 테스트가 맡는다.
  - 화면 규칙 대조 2개: node 로 옛 mock_api.js 를 돌려 app.domain.rules 와 결과를 대조한다(배달앱 어댑터 부분은 뺐다).
  - 모의 배달앱 3종 테스트 1개: v6 에서 그 기능 자체가 '테스트 배달 어댑터'로 대체된다(기능 목록 F1·B8) → 건너뜀으로 표시.
v6 에서 일부러 달라진 동작: 어르신 세션도 만료된다(길게), 가족 번호 6자리 로그인 → 초대 번호 8자리(1회용),
비밀번호 4자 → 8자, 토큰은 응답 본문이 아니라 HttpOnly 쿠키.
"""
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.core import access, db as app_db, deps
from app.domain import order_state as S, rules as R
from app.main import create_app
from app.services import order_status
from conftest import PASSWORD, ROOT, Client, err

APP_DIR = ROOT / "legacy" / "running_app_1116"
T0 = 1762394400000  # 2025-11-06 고정 시각(원본과 같음)
pytestmark = pytest.mark.skipif(not (APP_DIR / "data" / "menus.json").exists(), reason="legacy 폴더가 없음")


@pytest.fixture
def demo(settings):
    st = settings.with_(demo_seed=True, demo_login=True)
    app = create_app(st)
    with TestClient(app):
        conn = app_db.connect(st.db_path)
        yield app, st, conn
        conn.close()


def demo_guardian(app) -> Client:
    c = Client(app, raise_server_exceptions=False)
    assert c.post("/api/auth/login", json={"login_id": "demo", "password": "demo1234"}).status_code == 200
    return c


# ------------------------------------------------------------------ TestBasics (5)
def test_health(client):
    """v5 /api/health(서버 모드 감지용) → v6 /healthz(운영용, DB 확인). 옛 주소는 없앴다."""
    r = client.get("/healthz")
    assert (r.status_code, r.json()["ok"], r.json()["service"]) == (200, True, "bapmajung")
    assert client.get("/api/health").status_code == 404
    assert R.STATUS_TIMES_SEC == [0, 10, 20, 30]
    assert [t for _s, t in S.DEMO_AUTO_PLAN["delivery"] if _s in ("accepted", "cooking", "delivering", "delivered")] == [0, 10, 20, 30]


def test_static_serving(settings, tmp_path):
    """옛 앱 폴더를 화면 폴더로 놓고 원본과 같은 것을 확인한다: 파일 그대로, 종류, 없는 파일 404, 폴더 밖 차단."""
    app = create_app(settings.with_(web_dir=APP_DIR, db_path=tmp_path / "s.db"))
    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
        assert r.content == (APP_DIR / "index.html").read_bytes()
        r = c.get("/mock_api.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        r = c.get("/assets/menus/m01.svg")
        assert (r.status_code, r.headers["content-type"]) == (200, "image/svg+xml")
        assert c.get("/nope.html").status_code == 404
        assert c.get("/../PROVENANCE.txt").status_code == 404
        assert c.get("/%2e%2e/PROVENANCE.txt").status_code == 404


def test_unknown_and_method(client):
    assert client.get("/api/nothing").status_code == 404
    r = client.post("/api/ui-settings/options", json={})
    assert (r.status_code, err(r)) == (405, "method_not_allowed")


def test_bad_json(client):
    r = client.post("/api/auth/login", content=b"{nope", headers={"Content-Type": "application/json"})
    assert r.status_code == 400


def test_public_data_same_as_app_files(demo):
    """v5 는 데이터 파일을 그대로 내려 줬다. v6 는 DB 에 넣는다 → DB 내용이 파일과 같은지 본다(배달앱 목록은 없앰)."""
    _app, _st, conn = demo
    data = R.load_data(str(APP_DIR))
    rows = conn.execute("SELECT m.* FROM menus m JOIN restaurants r ON r.id = m.restaurant_id WHERE r.status = 'demo' ORDER BY m.code").fetchall()
    as_legacy = [{"id": m["code"], "name": m["name"], "category": m["food_category"], "price": m["price"],
                  "nutritionTags": json.loads(m["tags_json"]), "allergens": json.loads(m["allergens_json"]),
                  "available": bool(m["is_available"]), "description": m["description"]} for m in rows]
    assert as_legacy == data["menus"]
    for c in data["health_rules"]["conditions"]:
        h = conn.execute("SELECT * FROM health_conditions WHERE id = ?", (c["id"],)).fetchone()
        assert (h["label"], h["note"], json.loads(h["limits_json"]), json.loads(h["require_tags_json"])) == (c["label"], c["note"], c["limits"], c["requireTags"])
        assert h["is_medical_standard"] == 0
    for mid, n in data["nutrition"]["menus"].items():
        got = conn.execute("SELECT n.* FROM menu_nutrition n JOIN menus m ON m.id = n.menu_id WHERE m.code = ?", (mid,)).fetchone()
        for k in ("kcal", "sodium_mg", "sugars_g", "protein_g", "potassium_mg"):
            assert got[k] == n[k], (mid, k)                     # 모르는 값(null)은 NULL 그대로


# ------------------------------------------------------------------ TestAuth (7)
def test_demo_seeded_and_password_hashed(demo):
    app, _st, conn = demo
    g = demo_guardian(app)
    me = g.get("/api/me").json()
    assert (me["user"]["role"], me["user"]["login_id"], me["family"]["member_role"]) == ("guardian", "demo", "guardian")
    senior = g.get("/api/family").json()["members"][0]
    sample = R.load_data(str(APP_DIR))["sample_settings"]
    items = {}
    for r in conn.execute("SELECT kind, key FROM profile_items WHERE user_id = ?", (senior["user_id"],)):
        items.setdefault(r["kind"], []).append(r["key"])
    assert items == {"allergy": sample["allergies"], "required_tag": sample["requiredTags"],
                     "category_pref": sample["preferredCategories"], "tag_pref": sample["preferredTags"]}
    row = conn.execute("SELECT password_hash FROM users WHERE login_id = 'demo'").fetchone()
    tokens = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert "demo1234" not in row[0] and row[0].startswith("scrypt$")
    assert g.cookies.get("bm_sid") not in tokens               # 토큰 원문은 저장하지 않는다


def test_seed_runs_once(demo):
    app, st, conn = demo
    n = conn.execute("SELECT count(*) FROM users").fetchone()[0]
    seed.seed_demo(conn, st)
    assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == n
    demo_guardian(app)


def test_login_errors(demo):
    app, st, _conn = demo
    c = Client(app, raise_server_exceptions=False)
    r = c.post("/api/auth/login", json={"login_id": "demo", "password": "wrong"})
    assert (r.status_code, r.json()["error"]["message"]) == (401, R.LOGIN_TEXT["mismatch"])     # 문구는 옛것 그대로
    r = c.post("/api/auth/login", json={"login_id": "", "password": ""})
    assert (r.status_code, err(r), r.json()["error"]["message"]) == (400, "empty_credentials", R.LOGIN_TEXT["empty"])
    r = c.post("/api/auth/invite/redeem", json={"code": "123"})                                  # v5 parent-login(6자리) → 초대 번호(8자리)
    assert (r.status_code, r.json()["error"]["message"]) == (400, "번호 8자리를 모두 눌러 주세요")
    r = c.post("/api/auth/invite/redeem", json={"code": "99999999"})
    assert (r.status_code, err(r)) == (401, "invite_code_invalid")
    assert c.post("/api/auth/parent-login", json={"familyCode": "246810"}).status_code == 404     # 옛 가족 번호 로그인은 없다


def test_signup_validation(demo):
    app, _st, _conn = demo
    c = Client(app, raise_server_exceptions=False)
    r = c.post("/api/auth/signup", json={"display_name": "", "login_id": "A!", "password": "12", "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 400
    assert set(r.json()["error"]["fields"]) == {"display_name", "login_id", "password"}
    assert r.json()["error"]["fields"]["display_name"] == R.SIGNUP_TEXT["name"]
    r = c.post("/api/auth/signup", json={"display_name": "가", "login_id": "demo", "password": PASSWORD, "agree_terms": True, "agree_privacy": True})
    assert r.json()["error"]["fields"]["login_id"] == R.SIGNUP_TEXT["idTaken"]


def test_auth_required_and_roles(api):
    anon = api.anon()
    for m, p in (("GET", "/api/me"), ("GET", "/api/family"), ("GET", "/api/notifications"), ("POST", "/api/auth/logout-all"),
                 ("GET", "/api/events"), ("PUT", "/api/ui-settings")):
        assert anon.request(m, p, json={} if m != "GET" else None).status_code == 401, p
    anon.cookies.set("bm_sid", "garbage")
    assert anon.get("/api/me").status_code == 401
    fam = api.family(seniors=1)
    senior = fam.seniors[0]                                       # 어르신은 보호자 전용 API 를 쓸 수 없다
    assert senior.post("/api/family/members", json={"member_role": "senior", "display_name": "x"}).status_code == 403
    assert senior.get("/api/help-requests").status_code == 403
    assert senior.post(f"/api/family/members/{senior.member_id}/invite").status_code == 403


def test_guardian_session_expires_parent_stays(api, clock):
    """v5: 보호자 30일 만료, 어르신은 끝없이 유지. v6(D19): 보호자 14일, 어르신 기기는 쓰는 동안 유지되지만 30일 안 쓰면 끝난다."""
    fam = api.family(seniors=1)
    for _ in range(31):
        clock.advance(hours=24)
        fam.seniors[0].get("/api/me")
        last_g = fam.guardian.get("/api/me")
    assert last_g.status_code == 401
    assert fam.seniors[0].get("/api/me").status_code == 200       # 31일 뒤에도 어르신은 로그인 유지
    clock.advance(days=31)
    assert fam.seniors[0].get("/api/me").status_code == 401       # (달라진 점) 30일 넘게 안 쓰면 끝난다


def test_logout(api):
    g = api.guardian()
    assert g.post("/api/auth/logout").status_code == 200
    assert g.get("/api/me").status_code == 401


# ------------------------------------------------------------------ TestSettingsAndRecommend (3)
def test_settings_validation_and_save():
    """옛 설정 검증·정리 규칙(규칙 함수 수준). v6 의 설정 API 는 주소·개인화·한도 API 로 나뉜다."""
    data = R.load_data(str(APP_DIR))
    assert set(R.validate_settings({"address": " ", "payment": "진짜카드"})) == {"address", "payment"}
    assert R.validate_settings({"address": "a", "payment": "가상 카드 A"}) == {}
    s = R.normalize_settings({"address": " 대전 ", "payment": "가상 카드 B", "platform": "pc", "healthConditions": ["hypertension", "unknown"],
                              "guardianTitle": "따님"}, T0, data["health_rules"], data["platforms"], "246810")
    assert (s["address"], s["platform"], s["healthConditions"], s["guardianTitle"], s["familyCode"]) == ("대전", "pc", ["hypertension"], "따님", "246810")
    assert R.normalize_settings({"address": "a", "payment": "가상 카드 A", "platform": "zz"}, T0, data["health_rules"], data["platforms"], "1")["platform"] == "pa"


def test_health_limits_never_relaxed():
    data = R.load_data(str(APP_DIR))
    rules_, nutrition, menus = data["health_rules"], data["nutrition"], data["menus"]
    for cond in rules_["conditions"]:
        cid = cond["id"]
        settings = {"address": "a", "payment": "가상 카드 A", "healthConditions": [cid]}
        args = (menus, settings, [], T0, rules_, nutrition)
        shown = R.recommend(*args) + R.more_menus(*args) + R.candidate_list(*args)
        assert shown, cid
        assert R.health_note_text(settings, rules_) == cond["note"]
        assert R.HEALTH_DISCLAIMER == "의사·영양사 상담을 대신하지 않아요"
        for m in shown:
            n = nutrition["menus"][m["id"]]
            for k, lim in cond["limits"].items():
                assert n[k] is not None, (cid, m["id"])            # 수치를 모르면 추천하지 않는다
                assert n[k] <= lim["max"], (cid, m["id"])
            for t in cond["requireTags"]:
                assert t in m["nutritionTags"]
        bad = [m for m in menus if m["available"] and not R.passes_filter(m, {"healthConditions": [cid]}, rules_, nutrition)]
        assert all(m["id"] not in {x["id"] for x in shown} for m in bad)     # 기준을 넘는 메뉴는 어디에도 나오지 않는다


@pytest.mark.skip(reason="v6 에서 대체됨(기능 목록 F1·B8): 모의 배달앱 3종(가·나·다)을 없애고 '테스트 배달 어댑터' 하나로 바꾼다. "
                         "어댑터 형식·호출 기록 테스트는 delivery-integration-engineer 의 tests/api/test_delivery.py 가 맡는다.")
def test_platform_menus_formats_differ():
    pass


# ------------------------------------------------------------------ TestOrders (2)
def test_status_progress_cancel_and_platform_ids(api, db):
    """옛 '시간으로 계산하는 상태' 규칙은 그대로 옮겨졌고(데모 자동 진행 시간표로만 씀), v6 의 실제 상태는 저장된 값이다."""
    o = {"id": "o1", "menuId": "m01", "createdAt": T0}
    seen = [R.get_status(o, T0 + int(sec * 1000)) for sec in (0, 9.999, 10, 19.999, 20, 29.999, 30, 600)]
    assert seen == ["received", "received", "cooking", "cooking", "delivering", "delivering", "arrived", "arrived"]
    assert R.can_cancel(o, T0 + 5000) is True and R.can_cancel(o, T0 + 10000) is False
    assert R.get_status(dict(o, cancelledAt=T0 + 5000), T0 + 6000) == "cancelled"
    # v6: 접수 전(paid)에는 취소되고, 조리 중에는 취소할 수 없고, 도착 뒤 '확인했어요'는 상태가 아니라 시각이다
    fam = api.family(seniors=1)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "들깨미역국 정식", 8500)
    a = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="paid")
    assert order_status.transition(db, a["id"], "canceled", actor_type="customer")["to"] == "canceled"
    with pytest.raises(Exception) as e:
        order_status.transition(db, a["id"], "canceled", actor_type="customer")       # 두 번 취소는 안 된다
    assert e.value.code == "invalid_transition"
    b = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="cooking")
    with pytest.raises(Exception) as e:
        order_status.transition(db, b["id"], "canceled", actor_type="customer")
    assert e.value.code == "invalid_transition" and not S.customer_can_cancel("cooking")
    assert "acknowledged_at" in {r[1] for r in db.execute("PRAGMA table_info(orders)")}


def test_order_rules(api):
    data = R.load_data(str(APP_DIR))
    sample, menus = data["sample_settings"], {m["id"]: m for m in data["menus"]}
    ok = lambda mid: R.passes_filter(menus[mid], sample, data["health_rules"], data["nutrition"])
    assert ok("m01") is True
    assert ok("m03") is False                                     # 새우 알레르기
    assert ok("m10") is False                                     # 판매 안 함
    active = [{"id": "o1", "menuId": "m01", "menuName": "들깨미역국 정식", "createdAt": T0}]
    assert R.can_guardian_order(active, T0 + 5000) is False       # 음식이 오는 중에는 보호자 대리 주문을 막는다
    assert R.can_guardian_order(active, T0 + 30000) is True       # 도착하면 가능
    assert R.TEXT["guardianBlocked"].startswith("지금 음식이 오고 있어요")
    # 다른 가족의 주문·정보는 보이지 않는다(v6: 접근 권한 함수가 404 로 답한다)
    mine, other = api.family(seniors=1), api.family(seniors=1)
    actor = deps.load_actor(api.conn, api.settings, other.guardian.cookies.get("bm_sid"))
    with pytest.raises(Exception) as e:
        access.require_view(api.conn, actor, mine.seniors[0].user_id, "orders")
    assert e.value.status == 404
    assert access.can_view(api.conn, actor, other.seniors[0].user_id, "orders") is True


# ------------------------------------------------------------------ TestFullScenario (1)
def test_signup_code_parent_login_order_status_notifications(api, db, clock):
    data = R.load_data(str(APP_DIR))
    # 1) 보호자 가입(구성원 없음)
    c = api.anon()
    b = c.ok("POST", "/api/auth/signup", 201, json={"role": "guardian", "display_name": "박보호", "login_id": "park77", "password": "pw-park-1234",
                                                    "agree_terms": True, "agree_privacy": True})
    assert c.ok("GET", "/api/family")["members"] == []
    # 2) 부모님 등록 → 초대 번호(8자리, 무작위)
    m = c.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": "아버지", "relation_label": "아버지"})["member"]
    code = c.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
    assert len(code) == 8 and code.isdigit() and code != "246810"
    # 3) 다시 로그인해도 가족이 이어진다
    c2 = api.login("PARK77 ", "pw-park-1234")
    assert c2.ok("GET", "/api/family")["members"][0]["id"] == m["id"]
    # 4) 어르신이 번호로 들어오고 연결을 받아들인다
    p = api.anon()
    p.ok("POST", "/api/auth/invite/redeem", json={"code": code})
    p.ok("POST", f"/api/me/family-links/{m['id']}/accept")
    # 5) 건강 조건(씹기 어려움)에 맞는 추천 — 옮겨 온 규칙으로 확인
    settings = {"parentName": "아버지", "address": "서울 성북구 안암동 (테스트 주소)", "payment": "가상 카드 A", "healthConditions": ["chewing"]}
    args = (data["menus"], settings, [], T0, data["health_rules"], data["nutrition"])
    cards, more = R.recommend(*args), R.more_menus(*args)
    assert 1 <= len(cards) <= 3 and len(more) <= 6
    assert R.health_note_text(settings, data["health_rules"]) == "부드럽게 드실 수 있는 음식으로 골랐어요"
    # 6) 어르신 주문 → 가게가 상태를 바꾸면 보호자 화면에 온다(저장된 상태)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, cards[0]["name"], cards[0]["price"])
    o = api.order(m["user_id"], shop.restaurant_id, [(mid, 1)], status="paid")
    for to in ("accepted", "cooking", "ready"):
        order_status.transition(db, o["id"], to, actor_type="merchant", actor_user_id=shop.user_id)
    order_status.transition(db, o["id"], "delivering", actor_type="delivery_adapter")
    got = [e["payload"]["status"] for e in api.events(c2, types=("order.status_changed",))]
    assert got == ["accepted", "cooking", "ready", "delivering"]
    # 7) 알림 문구(옛 문구·조사 처리 그대로)
    name = cards[0]["name"]
    order = {"id": "o1", "menuId": cards[0]["id"], "menuName": name, "orderedBy": "parent", "createdAt": T0}
    n = R.notice_list([order], T0 + 25000, settings)
    assert [x["status"] for x in n] == ["delivering", "cooking", "received"]
    assert n[-1]["text"] == "아버님이 %s 주문하셨어요" % (name + R.obj_particle(name))
    n = R.notice_list([order], T0 + 35000, settings)
    assert (n[0]["status"], n[0]["text"]) == ("arrived", "아버님 댁에 도착했어요")
    # 8) 보호자 대리 주문은 누가 넣었는지 남는다
    o2 = api.order(m["user_id"], shop.restaurant_id, [(mid, 1)], status="paid", placed_by=b["user"]["id"])
    row = db.execute("SELECT ordered_by, placed_by_user_id FROM orders WHERE id = ?", (o2["id"],)).fetchone()
    assert (row["ordered_by"], row["placed_by_user_id"]) == ("guardian", b["user"]["id"])
    n = R.notice_list([dict(order, orderedBy="guardian")], T0 + 1000, settings)
    assert n[0]["text"].startswith("내가 ") and n[0]["text"].endswith(" 대신 주문했어요")
    # 9) 어르신은 쓰는 동안 계속 로그인 유지(원본은 90일 뒤 확인 — v6 는 30일 안에 한 번은 써야 한다)
    for _ in range(3):
        clock.advance(days=29)
        assert p.ok("GET", "/api/me")["user"]["role"] == "senior"


# ------------------------------------------------------------------ TestParityWithMockApi (2)
NODE = shutil.which("node")
PARITY_JS = r"""
const A = require(process.argv[1] + "/mock_api.js");
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = cases.map(c => ({
  rec: A.recommend(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  more: A.moreMenus(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  cand: A.candidateList(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  note: c.settings ? A.healthNoteText(c.settings) : "",
  status: c.orders.map(o => A.getStatus(o, c.now)),
  canCancel: c.orders.map(o => A.canCancel(o, c.now)),
  guardianOk: A.canGuardianOrder(c.orders, c.now),
  notices: A.noticeList(c.orders, c.now, c.settings)
}));
process.stdout.write(JSON.stringify(out));
"""


def _cases():
    data = R.load_data(str(APP_DIR))
    sample = data["sample_settings"]
    conds = [c["id"] for c in data["health_rules"]["conditions"]]
    settings_list = [None, sample, dict(sample, allergies=[], requiredTags=[]), {"preferredCategories": ["죽"], "preferredTags": ["고단백"]}]
    settings_list += [dict(sample, requiredTags=[], allergies=[], healthConditions=[c]) for c in conds]
    settings_list += [dict(sample, requiredTags=[], healthConditions=conds[:2]), dict(sample, healthConditions=["nope"])]
    now = T0
    order_sets = [
        [],
        [{"id": "o1", "menuId": "m02", "menuName": "고등어구이 정식", "category": "생선", "price": 9500, "orderedBy": "parent", "createdAt": now - 15000}],
        [{"id": "o1", "menuId": "m01", "menuName": "들깨미역국 정식", "category": "국·찌개", "price": 8500, "orderedBy": "guardian", "createdAt": now - 3 * 24 * 3600 * 1000},
         {"id": "o2", "menuId": "m06", "menuName": "가자미조림 정식", "category": "생선", "price": 9800, "orderedBy": "parent", "createdAt": now - 25000, "cancelled": True, "cancelledAt": now - 20000},
         {"id": "o3", "menuId": "m04", "menuName": "전복죽", "category": "죽", "price": 10000, "orderedBy": "guardian", "createdAt": now - 30000, "acknowledgedAt": now - 1}],
        [{"id": "o4", "menuId": "m08", "menuName": "닭가슴살 채소찜", "price": 9200, "orderedBy": "parent", "createdAt": now - 10000}],
    ]
    cases = [{"settings": s, "orders": os_, "now": now} for s in settings_list for os_ in order_sets]
    cases.append({"settings": sample, "orders": order_sets[1], "now": now - 15000 + 19999})
    return data, cases


def _py_result(data, c):
    args = (data["menus"], c["settings"], c["orders"], c["now"], data["health_rules"], data["nutrition"])
    return {
        "rec": [m["id"] for m in R.recommend(*args)], "more": [m["id"] for m in R.more_menus(*args)],
        "cand": [m["id"] for m in R.candidate_list(*args)],
        "note": R.health_note_text(c["settings"], data["health_rules"]) if c["settings"] else "",
        "status": [R.get_status(o, c["now"]) for o in c["orders"]],
        "canCancel": [R.can_cancel(o, c["now"]) for o in c["orders"]],
        "guardianOk": R.can_guardian_order(c["orders"], c["now"]),
        "notices": R.notice_list(c["orders"], c["now"], c["settings"]),
    }


@pytest.mark.skipif(not NODE, reason="node 가 없어 mock_api.js 대조를 건너뜀")
def test_same_as_mock_api():
    data, cases = _cases()
    r = subprocess.run([NODE, "-e", PARITY_JS, str(APP_DIR)], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    js = json.loads(r.stdout)
    assert len(js) == len(cases) == 41
    nonempty = 0
    for i, c in enumerate(cases):
        py = json.loads(json.dumps(_py_result(data, c)))
        assert py == js[i], "case %d settings=%s" % (i, c["settings"])
        nonempty += bool(py["rec"])
    assert nonempty > len(cases) // 2                              # 대부분 추천이 실제로 나오는 경우를 대조


@pytest.mark.skipif(not NODE, reason="node 가 없어 mock_api.js 대조를 건너뜀")
def test_constants_same():
    r = subprocess.run([NODE, "-e", "const A=require(process.argv[1]+'/mock_api.js');process.stdout.write(JSON.stringify("
                        "{t:A.STATUS_TIMES_SEC,k:A.STATUS_KEYS,l:A.STATUS_LABELS,d:A.STATUS_DESC,p:A.PAYMENTS,g:A.GUARDIAN_TITLES,"
                        "c:A.MAX_CARDS,m:A.MAX_MORE,r:A.RECENT_MS,lt:A.LOGIN_TEXT,st:A.SIGNUP_TEXT,hd:A.HEALTH_DISCLAIMER,gb:A.TEXT.guardianBlocked}))", str(APP_DIR)],
                       capture_output=True, text=True, timeout=30)
    js = json.loads(r.stdout)
    assert js == {"t": R.STATUS_TIMES_SEC, "k": R.STATUS_KEYS, "l": R.STATUS_LABELS, "d": R.STATUS_DESC, "p": R.PAYMENTS,
                  "g": R.GUARDIAN_TITLES, "c": R.MAX_CARDS, "m": R.MAX_MORE, "r": R.RECENT_MS, "lt": R.LOGIN_TEXT,
                  "st": R.SIGNUP_TEXT, "hd": R.HEALTH_DISCLAIMER, "gb": R.TEXT["guardianBlocked"]}
