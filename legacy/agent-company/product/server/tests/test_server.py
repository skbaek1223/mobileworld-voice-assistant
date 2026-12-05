"""밥마중 백엔드 테스트: 서버를 테스트 안에서 빈 포트에 스레드로 띄우고 끝나면 끈다. DB는 임시 파일."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)
import server as S  # noqa: E402
import rules as R  # noqa: E402

APP_DIR = os.path.normpath(os.path.join(SERVER_DIR, "..", "app"))
T0 = 1762394400000  # 2025-11-06 고정 시각 (가짜 시계)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, sec):
        self.t += int(sec * 1000)


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bapmajung_test_")
        self.clock = Clock(T0)
        self.httpd = S.make_server(port=0, db_path=os.path.join(self.tmp, "t.db"), clock=self.clock)
        self.th = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.th.start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.th.join(5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, method, path, body=None, token=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                b = r.read()
                return r.status, (b if raw else json.loads(b)), r.headers
        except urllib.error.HTTPError as e:
            b = e.read()
            return e.code, (b if raw else json.loads(b)), e.headers

    def demo_guardian(self):
        st, b, _ = self.call("POST", "/api/auth/login", {"id": "demo", "password": "demo1234"})
        self.assertEqual(st, 200, b)
        return b["token"]

    def demo_parent(self):
        st, b, _ = self.call("POST", "/api/auth/parent-login", {"familyCode": "246810"})
        self.assertEqual(st, 200, b)
        return b["token"]


class TestBasics(ServerCase):
    def test_health(self):
        st, b, _ = self.call("GET", "/api/health")
        self.assertEqual((st, b["ok"], b["mode"], b["service"]), (200, True, "server", "bapmajung"))
        self.assertEqual(b["statusTimesSec"], [0, 10, 20, 30])

    def test_static_serving(self):
        st, b, h = self.call("GET", "/", raw=True)
        self.assertEqual(st, 200)
        self.assertIn("text/html", h["Content-Type"])
        with open(os.path.join(APP_DIR, "index.html"), "rb") as f:
            self.assertEqual(b, f.read())
        st, b, h = self.call("GET", "/mock_api.js", raw=True)
        self.assertEqual(st, 200)
        self.assertIn("javascript", h["Content-Type"])
        st, _, h = self.call("GET", "/assets/menus/m01.svg", raw=True)
        self.assertEqual((st, h["Content-Type"]), (200, "image/svg+xml"))
        self.assertEqual(self.call("GET", "/nope.html", raw=True)[0], 404)
        # 앱 폴더 밖은 막는다
        self.assertEqual(self.call("GET", "/../server/server.py", raw=True)[0], 404)
        self.assertEqual(self.call("GET", "/%2e%2e/server/schema.sql", raw=True)[0], 404)

    def test_unknown_and_method(self):
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)
        st, b, _ = self.call("POST", "/api/menus", {})
        self.assertEqual((st, b["error"]["code"]), (405, "method_not_allowed"))

    def test_bad_json(self):
        req = urllib.request.Request(self.base + "/api/auth/login", data=b"{nope", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 400)

    def test_public_data_same_as_app_files(self):
        data = R.load_data(APP_DIR)
        self.assertEqual(self.call("GET", "/api/menus")[1]["menus"], data["menus"])
        self.assertEqual(self.call("GET", "/api/health-rules")[1], data["health_rules"])
        self.assertEqual(self.call("GET", "/api/nutrition")[1], data["nutrition"])
        self.assertEqual(self.call("GET", "/api/platforms")[1]["platforms"], data["platforms"])


class TestAuth(ServerCase):
    def test_demo_seeded_and_password_hashed(self):
        tok = self.demo_guardian()
        st, b, _ = self.call("GET", "/api/me", token=tok)
        self.assertEqual((b["role"], b["guardian"]["id"], b["family"]["familyCode"]), ("guardian", "demo", "246810"))
        st, b, _ = self.call("GET", "/api/settings", token=tok)
        sample = R.load_data(APP_DIR)["sample_settings"]
        for k in ("address", "payment", "allergies", "requiredTags", "preferredCategories", "preferredTags", "updatedAt"):
            self.assertEqual(b["settings"][k], sample[k], k)
        self.assertEqual(b["settings"]["platform"], "pa")
        import sqlite3
        c = sqlite3.connect(self.httpd.app.store.db_path)
        row = c.execute("SELECT password_hash, password_salt FROM guardians WHERE id='demo'").fetchone()
        tokens = [r[0] for r in c.execute("SELECT token_hash FROM sessions")]
        c.close()
        self.assertNotIn("demo1234", row[0])
        self.assertEqual(len(row[1]), 32)
        self.assertNotIn(tok, tokens)  # 토큰 원문은 저장하지 않는다

    def test_seed_runs_once(self):
        self.httpd.app.store.seed_demo()
        self.demo_guardian()

    def test_login_errors(self):
        st, b, _ = self.call("POST", "/api/auth/login", {"id": "demo", "password": "wrong"})
        self.assertEqual((st, b["error"]["message"]), (401, R.LOGIN_TEXT["mismatch"]))
        st, b, _ = self.call("POST", "/api/auth/login", {"id": "", "password": ""})
        self.assertEqual((st, b["error"]["code"]), (400, "empty"))
        st, b, _ = self.call("POST", "/api/auth/parent-login", {"familyCode": "123"})
        self.assertEqual((st, b["error"]["message"]), (400, R.LOGIN_TEXT["codeShort"]))
        st, b, _ = self.call("POST", "/api/auth/parent-login", {"familyCode": "999999"})
        self.assertEqual((st, b["error"]["message"]), (401, R.LOGIN_TEXT["codeMismatch"]))

    def test_signup_validation(self):
        st, b, _ = self.call("POST", "/api/auth/signup", {"name": "", "id": "A!", "password": "12"})
        self.assertEqual(st, 400)
        self.assertEqual(set(b["error"]["errors"]), {"name", "id", "password"})
        st, b, _ = self.call("POST", "/api/auth/signup", {"name": "가", "id": "demo", "password": "1234"})
        self.assertEqual(b["error"]["errors"]["id"], R.SIGNUP_TEXT["idTaken"])

    def test_auth_required_and_roles(self):
        for m, p in (("GET", "/api/me"), ("GET", "/api/settings"), ("GET", "/api/orders"), ("GET", "/api/recommendations"),
                     ("POST", "/api/orders"), ("GET", "/api/notifications"), ("POST", "/api/auth/logout")):
            self.assertEqual(self.call(m, p, {} if m == "POST" else None)[0], 401, p)
        self.assertEqual(self.call("GET", "/api/me", token="garbage")[0], 401)
        ptok = self.demo_parent()
        self.assertEqual(self.call("PUT", "/api/settings", {"address": "x", "payment": "가상 카드 A"}, ptok)[0], 403)
        self.assertEqual(self.call("GET", "/api/notifications", token=ptok)[0], 403)
        self.assertEqual(self.call("POST", "/api/family", {"parentName": "x"}, ptok)[0], 403)

    def test_guardian_session_expires_parent_stays(self):
        g, p = self.demo_guardian(), self.demo_parent()
        self.clock.advance(31 * 24 * 3600)
        self.assertEqual(self.call("GET", "/api/me", token=g)[0], 401)
        self.assertEqual(self.call("GET", "/api/me", token=p)[0], 200)  # 어르신은 계속 로그인 유지

    def test_logout(self):
        g = self.demo_guardian()
        self.assertEqual(self.call("POST", "/api/auth/logout", {}, g)[0], 200)
        self.assertEqual(self.call("GET", "/api/me", token=g)[0], 401)


class TestSettingsAndRecommend(ServerCase):
    def test_settings_validation_and_save(self):
        g = self.demo_guardian()
        st, b, _ = self.call("PUT", "/api/settings", {"address": " ", "payment": "진짜카드"}, g)
        self.assertEqual(set(b["error"]["errors"]), {"address", "payment"})
        st, b, _ = self.call("PUT", "/api/settings", {"address": "a", "payment": "가상 카드 A", "platform": "zz"}, g)
        self.assertEqual(st, 400)
        st, b, _ = self.call("PUT", "/api/settings", {"address": " 대전 ", "payment": "가상 카드 B", "platform": "pc",
                                                      "healthConditions": ["hypertension", "unknown"], "guardianTitle": "따님"}, g)
        self.assertEqual(st, 200, b)
        s = b["settings"]
        self.assertEqual((s["address"], s["platform"], s["healthConditions"], s["guardianTitle"], s["familyCode"]),
                         ("대전", "pc", ["hypertension"], "따님", "246810"))
        self.assertEqual(b["ignoredHealthConditions"], ["unknown"])
        self.assertEqual(self.call("GET", "/api/settings", token=self.demo_parent())[1]["settings"], s)

    def test_health_limits_never_relaxed(self):
        data = R.load_data(APP_DIR)
        g, p = self.demo_guardian(), self.demo_parent()
        ids = [c["id"] for c in data["health_rules"]["conditions"]]
        for cid in ids:
            self.call("PUT", "/api/settings", {"address": "a", "payment": "가상 카드 A", "healthConditions": [cid]}, g)
            b = self.call("GET", "/api/recommendations", token=p)[1]
            shown = b["cards"] + b["more"] + b["candidates"]
            cond = R.condition_by_id(cid, data["health_rules"])
            self.assertEqual(b["healthNote"], cond["note"])
            self.assertEqual(b["healthDisclaimer"], "의사·영양사 상담을 대신하지 않아요")
            for m in shown:
                n = data["nutrition"]["menus"][m["id"]]
                for k, lim in cond["limits"].items():
                    self.assertIsNotNone(n[k], (cid, m["id"]))
                    self.assertLessEqual(n[k], lim["max"], (cid, m["id"]))
                for t in cond["requireTags"]:
                    self.assertIn(t, m["nutritionTags"])
            # 기준을 넘는 메뉴는 주문도 막는다
            bad = [m for m in data["menus"] if m["available"] and not R.passes_filter(m, {"healthConditions": [cid]}, data["health_rules"], data["nutrition"])]
            if bad:
                st, e, _ = self.call("POST", "/api/orders", {"menuId": bad[0]["id"]}, p)
                self.assertEqual((st, e["error"]["code"]), (409, "menu_not_allowed"))

    def test_platform_menus_formats_differ(self):
        raws = {}
        for pid in ("pa", "pb", "pc"):
            st, b, _ = self.call("GET", "/api/platforms/%s/menus" % pid)
            self.assertEqual(st, 200)
            raws[pid] = b["raw"]
            avail = [{"menuId": m["id"], "name": m["name"], "price": m["price"]} for m in R.load_data(APP_DIR)["menus"] if m["available"]]
            self.assertEqual(b["menus"], avail)
        self.assertIn("items", raws["pa"])
        self.assertIn("data", raws["pb"])
        self.assertIsInstance(raws["pc"], list)
        self.assertEqual(self.call("GET", "/api/platforms/zz/menus")[0], 404)


class TestOrders(ServerCase):
    def test_status_progress_cancel_and_platform_ids(self):
        g, p = self.demo_guardian(), self.demo_parent()
        for pid in ("pa", "pb", "pc"):
            self.call("PUT", "/api/settings", {"address": "a", "payment": "가상 카드 A", "platform": pid,
                                               "requiredTags": ["저염"], "allergies": ["새우"]}, g)
            menu = self.call("GET", "/api/recommendations", token=p)[1]["cards"][0]
            st, b, _ = self.call("POST", "/api/orders", {"menuId": menu["id"]}, p)
            self.assertEqual(st, 201, b)
            o = b["order"]
            self.assertEqual((o["orderedBy"], o["platform"], o["status"], o["platformStatus"]), ("parent", pid, "received", "received"))
            now = self.clock()
            self.assertEqual(o["platformOrderId"], {"pa": "PA-%d" % now, "pb": str(now % 1000000000),
                                                    "pc": "nc_" + __import__("adapters")._to36(now)}[pid])
            seen = []
            for sec in (0, 9.999, 10, 19.999, 20, 29.999, 30, 600):
                if sec:
                    self.clock.t = now + int(sec * 1000)
                ob = self.call("GET", "/api/orders/" + o["id"], token=g)[1]["order"]
                self.assertEqual(ob["status"], ob["platformStatus"])
                seen.append(ob["status"])
            self.assertEqual(seen, ["received", "received", "cooking", "cooking", "delivering", "delivering", "arrived", "arrived"])
            # 도착 후 취소 불가, 확인
            self.assertEqual(self.call("POST", "/api/orders/%s/cancel" % o["id"], {}, p)[0], 409)
            self.assertEqual(self.call("POST", "/api/orders/%s/ack" % o["id"], {}, p)[1]["order"]["acknowledgedAt"], self.clock())
            self.clock.advance(60)
        # 접수 단계 취소 → 어댑터도 취소 승인
        menu = self.call("GET", "/api/recommendations", token=p)[1]["cards"][0]
        o = self.call("POST", "/api/orders", {"menuId": menu["id"]}, p)[1]["order"]
        self.clock.advance(5)
        st, b, _ = self.call("POST", "/api/orders/%s/cancel" % o["id"], {}, p)
        self.assertEqual((st, b["order"]["status"], b["order"]["platformStatus"]), (200, "cancelled", "cancelled"))
        self.assertEqual(self.call("POST", "/api/orders/%s/cancel" % o["id"], {}, p)[0], 409)
        # 조리중이 되면 취소 불가
        o2 = self.call("POST", "/api/orders", {"menuId": menu["id"]}, p)[1]["order"]
        self.clock.advance(10)
        st, b, _ = self.call("POST", "/api/orders/%s/cancel" % o2["id"], {}, p)
        self.assertEqual((st, b["error"]["code"]), (409, "cannot_cancel"))
        # 플랫폼 호출 기록(원래 형식)이 남는다
        import sqlite3
        c = sqlite3.connect(self.httpd.app.store.db_path)
        ops = {(r[0], r[1]) for r in c.execute("SELECT platform, op FROM platform_calls")}
        c.close()
        self.assertTrue({("pa", "placeOrder"), ("pb", "placeOrder"), ("pc", "placeOrder"), ("pc", "cancel")} <= ops, ops)

    def test_order_rules(self):
        g, p = self.demo_guardian(), self.demo_parent()
        self.assertEqual(self.call("POST", "/api/orders", {"menuId": "m99"}, p)[0], 404)
        self.assertEqual(self.call("POST", "/api/orders", {"menuId": "m03"}, p)[1]["error"]["code"], "menu_not_allowed")  # 새우 알레르기
        self.assertEqual(self.call("POST", "/api/orders", {"menuId": "m10"}, p)[0], 409)  # 판매 안 함
        st, b, _ = self.call("POST", "/api/orders", {"menuId": "m01", "orderedBy": "guardian"}, p)
        self.assertEqual((st, b["error"]["code"]), (400, "ordered_by_mismatch"))
        o = self.call("POST", "/api/orders", {"menuId": "m01"}, p)[1]["order"]
        self.assertEqual(self.call("POST", "/api/orders", {"menuId": "m02"}, p)[1]["error"]["code"], "order_in_progress")
        st, b, _ = self.call("POST", "/api/orders", {"menuId": "m02"}, g)
        self.assertEqual((st, b["error"]["message"]), (409, R.TEXT["guardianBlocked"]))
        self.clock.advance(30)  # 도착하면 보호자가 대신 주문 가능
        st, b, _ = self.call("POST", "/api/orders", {"menuId": "m02"}, g)
        self.assertEqual((st, b["order"]["orderedBy"]), (201, "guardian"))
        lst = self.call("GET", "/api/orders", token=g)[1]["orders"]
        self.assertEqual([x["id"] for x in lst], [b["order"]["id"], o["id"]])  # 최신이 앞
        self.assertEqual(self.call("GET", "/api/orders/latest", token=p)[1]["order"]["id"], b["order"]["id"])
        # 다른 가족 주문은 안 보인다
        tok = self.call("POST", "/api/auth/signup", {"name": "김", "id": "kim01", "password": "1234", "parentName": "아버지"})[1]["token"]
        self.assertEqual(self.call("GET", "/api/orders/" + o["id"], token=tok)[0], 404)


class TestFullScenario(ServerCase):
    def test_signup_code_parent_login_order_status_notifications(self):
        # 1) 보호자 가입 (가족 없음)
        st, b, _ = self.call("POST", "/api/auth/signup", {"name": "박보호", "id": "park77", "password": "pw1234"})
        self.assertEqual((st, b["family"]), (201, None))
        g = b["token"]
        self.assertEqual(self.call("GET", "/api/recommendations", token=g)[1]["error"]["code"], "no_family")
        # 2) 부모님 등록 → 6자리 가족 코드
        st, b, _ = self.call("POST", "/api/family", {"parentName": "아버지"}, g)
        code = b["family"]["familyCode"]
        self.assertEqual(st, 201)
        self.assertRegex(code, r"^[1-9]\d{5}$")
        self.assertNotEqual(code, "246810")
        self.assertEqual(self.call("POST", "/api/family", {"parentName": "x"}, g)[0], 409)
        # 3) 다시 로그인해도 가족이 이어진다
        b = self.call("POST", "/api/auth/login", {"id": "PARK77 ", "password": "pw1234"})[1]
        g = b["token"]
        self.assertEqual(b["family"]["familyCode"], code)
        # 4) 어르신 코드 로그인 — 설정 전에는 추천 없음
        p = self.call("POST", "/api/auth/parent-login", {"familyCode": code})[1]["token"]
        r = self.call("GET", "/api/recommendations", token=p)[1]
        self.assertEqual((r["hasSettings"], r["cards"]), (False, []))
        # 5) 보호자 설정 (건강: 씹기 어려움, 나 배달앱)
        st, b, _ = self.call("PUT", "/api/settings", {"parentName": "아버지", "address": "부산시 연습구 1", "payment": "가상 카드 A",
                                                      "healthConditions": ["chewing"], "platform": "pb"}, g)
        self.assertEqual(st, 200)
        r = self.call("GET", "/api/recommendations", token=p)[1]
        self.assertTrue(1 <= len(r["cards"]) <= 3 and len(r["more"]) <= 6)
        self.assertEqual(r["healthNote"], "부드럽게 드실 수 있는 음식으로 골랐어요")
        # 6) 어르신 주문 → 보호자 화면에서 상태·주문자
        o = self.call("POST", "/api/orders", {"menuId": r["cards"][0]["id"]}, p)[1]["order"]
        self.assertEqual((o["orderedBy"], o["platform"]), ("parent", "pb"))
        latest = self.call("GET", "/api/orders/latest", token=g)[1]["order"]
        self.assertEqual((latest["id"], latest["status"]), (o["id"], "received"))
        self.clock.advance(25)
        self.assertEqual(self.call("GET", "/api/orders/latest", token=g)[1]["order"]["status"], "delivering")
        # 7) 알림 목록: 접수·조리중·배달중 (최신이 앞)
        n = self.call("GET", "/api/notifications", token=g)[1]["notifications"]
        self.assertEqual([x["status"] for x in n], ["delivering", "cooking", "received"])
        self.assertEqual(n[-1]["text"], "아버님이 %s 주문하셨어요" % (o["menuName"] + R.obj_particle(o["menuName"])))
        self.clock.advance(10)
        n = self.call("GET", "/api/notifications", token=g)[1]["notifications"]
        self.assertEqual((n[0]["status"], n[0]["text"]), ("arrived", "아버님 댁에 도착했어요"))
        # 8) 보호자 대리 주문 → 어르신 쪽 최근 주문이 guardian
        self.call("POST", "/api/orders/%s/ack" % o["id"], {}, p)
        o2 = self.call("POST", "/api/orders", {"menuId": r["cards"][-1]["id"]}, g)[1]["order"]
        mine = self.call("GET", "/api/orders/latest", token=p)[1]["order"]
        self.assertEqual((mine["id"], mine["orderedBy"]), (o2["id"], "guardian"))
        n = self.call("GET", "/api/notifications", token=g)[1]["notifications"]
        self.assertTrue(n[0]["text"].startswith("내가 ") and n[0]["text"].endswith(" 대신 주문했어요"))
        # 9) 어르신은 시간이 지나도 로그인 유지
        self.clock.advance(90 * 24 * 3600)
        self.assertEqual(self.call("GET", "/api/me", token=p)[1]["role"], "parent")


NODE = shutil.which("node")
PARITY_JS = r"""
const A = require(process.argv[1] + "/mock_api.js");
["pa","pb","pc"].forEach(id => A.registerAdapter(require(process.argv[1] + "/adapters/" + id + ".js")));
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = cases.map(c => ({
  rec: A.recommend(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  more: A.moreMenus(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  cand: A.candidateList(A.MENUS, c.settings, c.orders, c.now).map(m => m.id),
  note: c.settings ? A.healthNoteText(c.settings) : "",
  status: c.orders.map(o => A.getStatus(o, c.now)),
  canCancel: c.orders.map(o => A.canCancel(o, c.now)),
  guardianOk: A.canGuardianOrder(c.orders, c.now),
  notices: A.noticeList(c.orders, c.now, c.settings),
  adapters: ["pa","pb","pc"].map(id => { const a = A.getAdapter(id);
    return { menus: a.getMenus(), id: a.createOrder({menuId: "m01", price: 8500, createdAt: c.now}).platformOrderId,
      st: c.orders.map(o => a.getStatus(Object.assign({}, o, {platformOrderId: a.createOrder({menuId: "m01", price: 1, createdAt: o.createdAt}).platformOrderId}), c.now, A.STATUS_TIMES_SEC)) }; })
}));
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node 가 없어 mock_api.js 대조를 건너뜀")
class TestParityWithMockApi(unittest.TestCase):
    """서버 규칙(rules.py·adapters.py) 결과가 앱 mock_api.js·adapters/*.js 와 같은지 node 로 대조한다."""

    def build_cases(self):
        data = R.load_data(APP_DIR)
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
        cases = []
        for s in settings_list:
            for os_ in order_sets:
                cases.append({"settings": s, "orders": os_, "now": now})
        cases.append({"settings": sample, "orders": order_sets[1], "now": now - 15000 + 19999})
        return data, cases

    def py_result(self, data, c):
        from adapters import make_adapters
        args = (data["menus"], c["settings"], c["orders"], c["now"], data["health_rules"], data["nutrition"])
        ads = make_adapters(data["menus"], data["platforms"])

        def st(a, o):
            o2 = dict(o, platformOrderId=a.create_order({"menuId": "m01", "price": 1, "createdAt": o["createdAt"]})["platformOrderId"])
            return a.get_status(o2, c["now"], R.STATUS_TIMES_SEC)
        return {
            "rec": [m["id"] for m in R.recommend(*args)], "more": [m["id"] for m in R.more_menus(*args)],
            "cand": [m["id"] for m in R.candidate_list(*args)],
            "note": R.health_note_text(c["settings"], data["health_rules"]) if c["settings"] else "",
            "status": [R.get_status(o, c["now"]) for o in c["orders"]],
            "canCancel": [R.can_cancel(o, c["now"]) for o in c["orders"]],
            "guardianOk": R.can_guardian_order(c["orders"], c["now"]),
            "notices": R.notice_list(c["orders"], c["now"], c["settings"]),
            "adapters": [{"menus": ads[i].get_menus(), "id": ads[i].create_order({"menuId": "m01", "price": 8500, "createdAt": c["now"]})["platformOrderId"],
                          "st": [st(ads[i], o) for o in c["orders"]]} for i in ("pa", "pb", "pc")],
        }

    def test_same_as_mock_api(self):
        data, cases = self.build_cases()
        r = subprocess.run([NODE, "-e", PARITY_JS, APP_DIR], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        js = json.loads(r.stdout)
        self.assertEqual(len(js), len(cases))
        nonempty = 0
        for i, c in enumerate(cases):
            py = json.loads(json.dumps(self.py_result(data, c)))
            self.assertEqual(py, js[i], "case %d settings=%s" % (i, c["settings"]))
            nonempty += bool(py["rec"])
        self.assertGreater(nonempty, len(cases) // 2)  # 대부분 추천이 실제로 나오는 경우를 대조

    def test_constants_same(self):
        r = subprocess.run([NODE, "-e", "const A=require(process.argv[1]+'/mock_api.js');process.stdout.write(JSON.stringify("
                            "{t:A.STATUS_TIMES_SEC,k:A.STATUS_KEYS,l:A.STATUS_LABELS,d:A.STATUS_DESC,p:A.PAYMENTS,g:A.GUARDIAN_TITLES,"
                            "c:A.MAX_CARDS,m:A.MAX_MORE,r:A.RECENT_MS,lt:A.LOGIN_TEXT,st:A.SIGNUP_TEXT,hd:A.HEALTH_DISCLAIMER,gb:A.TEXT.guardianBlocked}))", APP_DIR],
                           capture_output=True, text=True, timeout=30)
        js = json.loads(r.stdout)
        self.assertEqual(js, {"t": R.STATUS_TIMES_SEC, "k": R.STATUS_KEYS, "l": R.STATUS_LABELS, "d": R.STATUS_DESC, "p": R.PAYMENTS,
                              "g": R.GUARDIAN_TITLES, "c": R.MAX_CARDS, "m": R.MAX_MORE, "r": R.RECENT_MS, "lt": R.LOGIN_TEXT,
                              "st": R.SIGNUP_TEXT, "hd": R.HEALTH_DISCLAIMER, "gb": R.TEXT["guardianBlocked"]})


if __name__ == "__main__":
    unittest.main()
