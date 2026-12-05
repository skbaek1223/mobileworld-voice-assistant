"""밥마중 프로토타입 백엔드 (Python 표준 라이브러리만: http.server, sqlite3, json, hashlib, secrets).

실행 (사람용, README.md 참고):  python3 product/server/server.py --port 8765
- /api/*  : JSON API (API.md)
- 그 밖    : product/app/ 정적 파일 (같은 출처라 앱이 /api/health 로 서버 모드를 알아챌 수 있다)
연습용 프로토타입이다. 실제 결제·주문·배달앱 호출·개인정보 없음.
"""
import argparse
import contextlib
import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rules as R  # noqa: E402
from adapters import AdapterError, make_adapters  # noqa: E402

VERSION = "v5-proto-1"
DEFAULT_DB = os.path.join(HERE, "data", "bapmajung.db")
HASH_ITER = 120_000
GUARDIAN_SESSION_MS = 30 * 24 * 3600 * 1000      # 보호자 30일
MAX_BODY = 64 * 1024
HINT_COOKIE = "bapmajung_server"   # app/server_sync.js 와 같은 이름
LIST_FIELDS = [("preferredCategories", "preferred_categories"), ("allergies", "allergies"),
               ("requiredTags", "required_tags"), ("preferredTags", "preferred_tags"),
               ("healthConditions", "health_conditions")]

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("text/javascript", ".js")


class ApiError(Exception):
    def __init__(self, status, code, message, extra=None):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}


# ---------------------------------------------------------------- 비밀번호·토큰
def hash_password(password, salt_hex, iterations=HASH_ITER):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations).hex()


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 저장소
class Store:
    """SQLite 저장소. 요청마다 새 연결을 쓰고, 쓰기는 lock 으로 한 번에 하나씩."""

    def __init__(self, db_path, data, clock):
        self.db_path, self.data, self.clock = db_path, data, clock
        self.lock = threading.RLock()
        d = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(d, exist_ok=True)
        with self.conn() as c, open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as f:
            c.executescript(f.read())
        self.seed_demo()

    @contextlib.contextmanager
    def conn(self):
        """연결을 열고, 문제 없이 끝나면 commit, 예외면 rollback, 마지막에 닫는다."""
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    # -- 데모 계정 (demo_accounts.json + sample_settings.json), 처음 한 번
    def seed_demo(self):
        D, S = self.data["demo_accounts"], self.data["sample_settings"]
        with self.lock, self.conn() as c:
            if c.execute("SELECT 1 FROM guardians WHERE id=?", (D["guardian"]["id"],)).fetchone():
                return
            now = self.clock()
            salt = secrets.token_hex(16)
            c.execute("INSERT INTO guardians VALUES (?,?,?,?,?,1,?)", (D["guardian"]["id"], D["guardian"]["name"], salt,
                      hash_password(D["guardian"]["password"], salt), HASH_ITER, now))
            code = str(D["parent"]["familyCode"])
            c.execute("INSERT INTO families VALUES (?,?,?,?)", (code, D["guardian"]["id"], S.get("parentName") or "어머니", now))
            s = R.normalize_settings(S, S.get("updatedAt") or now, self.data["health_rules"], self.data["platforms"], code)
            self._write_settings(c, code, s)

    def _write_settings(self, c, code, s):
        c.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            code, s["parentName"], s["guardianTitle"], s["address"], s["payment"],
            *[json.dumps(s[k], ensure_ascii=False) for k, _ in LIST_FIELDS], s["platform"], s["updatedAt"]))

    @staticmethod
    def settings_from_row(r):
        if not r:
            return None
        s = {"parentName": r["parent_name"], "guardianTitle": r["guardian_title"], "address": r["address"],
             "payment": r["payment"]}
        for k, col in LIST_FIELDS:
            s[k] = json.loads(r[col])
        s["platform"], s["familyCode"], s["updatedAt"] = r["platform"], r["family_code"], r["updated_at"]
        return s

    @staticmethod
    def order_from_row(r):
        return {"id": r["id"], "menuId": r["menu_id"], "menuName": r["menu_name"], "category": r["category"],
                "price": r["price"], "address": r["address"], "payment": r["payment"], "orderedBy": r["ordered_by"],
                "platform": r["platform"], "platformOrderId": r["platform_order_id"], "createdAt": r["created_at"],
                "cancelled": r["cancelled_at"] is not None, "cancelledAt": r["cancelled_at"],
                "acknowledgedAt": r["acknowledged_at"], "familyCode": r["family_code"]}


# ---------------------------------------------------------------- 앱 (라우팅·업무 규칙)
class App:
    def __init__(self, db_path=DEFAULT_DB, app_dir=None, clock=None):
        self.app_dir = os.path.abspath(app_dir or R.DEFAULT_APP_DIR)
        self.data = R.load_data(self.app_dir)
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.store = Store(db_path, self.data, lambda: self.clock())
        self.menus_by_id = {m["id"]: m for m in self.data["menus"]}

    # -- 공통 도우미
    def adapters(self, c):
        def log(pid, op, req, resp):
            c.execute("INSERT INTO platform_calls (platform, op, request_json, response_json, at) VALUES (?,?,?,?,?)",
                      (pid, op, json.dumps(req, ensure_ascii=False) if req is not None else None,
                       json.dumps(resp, ensure_ascii=False), self.clock()))
        return make_adapters(self.data["menus"], self.data["platforms"], log)

    def session(self, c, headers, need=None):
        auth = headers.get("Authorization") or ""
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        row = c.execute("SELECT * FROM sessions WHERE token_hash=?", (token_hash(tok),)).fetchone() if tok else None
        if not row or (row["expires_at"] is not None and row["expires_at"] < self.clock()):
            raise ApiError(401, "login_required", "다시 로그인해 주세요")
        sess = {"role": row["role"], "guardianId": row["guardian_id"], "familyCode": row["family_code"], "tokenHash": row["token_hash"]}
        if sess["role"] == "guardian":
            f = c.execute("SELECT code FROM families WHERE guardian_id=?", (sess["guardianId"],)).fetchone()
            sess["familyCode"] = f["code"] if f else None
        if need and sess["role"] != need:
            raise ApiError(403, "wrong_role", "이 기능은 보호자만 쓸 수 있어요" if need == "guardian" else "이 기능은 어르신 화면에서만 써요")
        return sess

    def family_of(self, sess):
        if not sess["familyCode"]:
            raise ApiError(409, "no_family", "먼저 부모님을 등록해 주세요")
        return sess["familyCode"]

    def load_settings(self, c, code):
        return Store.settings_from_row(c.execute("SELECT * FROM settings WHERE family_code=?", (code,)).fetchone())

    def load_orders(self, c, code):
        rows = c.execute("SELECT * FROM orders WHERE family_code=? ORDER BY created_at, rowid", (code,)).fetchall()
        return [Store.order_from_row(r) for r in rows]

    def order_out(self, o, now, c=None):
        out = dict(o)
        out["status"] = R.get_status(o, now)
        out["statusLabel"] = R.STATUS_LABELS[out["status"]]
        out["statusDesc"] = R.STATUS_DESC[out["status"]]
        out["platformStatus"] = make_adapters(self.data["menus"], self.data["platforms"])[o["platform"]].get_status(o, now, R.STATUS_TIMES_SEC)
        out["canCancel"] = R.can_cancel(o, now)
        return out

    def new_session(self, c, role, guardian_id=None, family_code=None):
        tok = secrets.token_urlsafe(32)
        now = self.clock()
        exp = now + GUARDIAN_SESSION_MS if role == "guardian" else None
        c.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?)", (token_hash(tok), role, guardian_id, family_code, now, exp))
        return tok

    def family_out(self, c, code):
        if not code:
            return None
        f = c.execute("SELECT * FROM families WHERE code=?", (code,)).fetchone()
        return {"familyCode": f["code"], "parentName": f["parent_name"]} if f else None

    def issue_code(self, c):
        demo = str(self.data["demo_accounts"]["parent"]["familyCode"])
        for _ in range(1000):
            code = str(100000 + secrets.randbelow(900000))
            if code != demo and not c.execute("SELECT 1 FROM families WHERE code=?", (code,)).fetchone():
                return code
        raise ApiError(503, "code_exhausted", "가족 코드를 만들지 못했어요. 잠시 뒤 다시 해 주세요")

    # -- 라우팅
    def handle(self, method, path, query, headers, body):
        routes = [
            ("GET", "/api/health", self.api_health),
            ("POST", "/api/auth/signup", self.api_signup),
            ("POST", "/api/auth/login", self.api_login),
            ("POST", "/api/auth/parent-login", self.api_parent_login),
            ("POST", "/api/auth/logout", self.api_logout),
            ("GET", "/api/me", self.api_me),
            ("POST", "/api/family", self.api_family_create),
            ("GET", "/api/family", self.api_family_get),
            ("GET", "/api/settings", self.api_settings_get),
            ("PUT", "/api/settings", self.api_settings_put),
            ("GET", "/api/menus", self.api_menus),
            ("GET", "/api/health-rules", self.api_health_rules),
            ("GET", "/api/nutrition", self.api_nutrition),
            ("GET", "/api/platforms", self.api_platforms),
            ("GET", "/api/recommendations", self.api_recommendations),
            ("POST", "/api/orders", self.api_order_create),
            ("GET", "/api/orders", self.api_orders),
            ("GET", "/api/orders/latest", self.api_order_latest),
            ("GET", "/api/notifications", self.api_notifications),
        ]
        for m, p, fn in routes:
            if p == path:
                if m != method:
                    continue
                return fn(headers, body, query)
        parts = path.strip("/").split("/")
        # /api/orders/<id>[/cancel|/ack], /api/platforms/<id>/menus
        if len(parts) >= 3 and parts[:2] == ["api", "orders"] and parts[2] != "latest":
            if len(parts) == 3 and method == "GET":
                return self.api_order_get(headers, parts[2])
            if len(parts) == 4 and method == "POST" and parts[3] in ("cancel", "ack"):
                return (self.api_order_cancel if parts[3] == "cancel" else self.api_order_ack)(headers, parts[2])
        if len(parts) == 4 and parts[:2] == ["api", "platforms"] and parts[3] == "menus" and method == "GET":
            return self.api_platform_menus(parts[2])
        if any(p == path for _, p, _ in routes):
            raise ApiError(405, "method_not_allowed", "이 주소는 이 방식으로 부를 수 없어요")
        raise ApiError(404, "not_found", "없는 주소예요")

    # -- API
    def api_health(self, h, b, q):
        return 200, {"ok": True, "service": "bapmajung", "mode": "server", "version": VERSION, "now": self.clock(),
                     "statusTimesSec": R.STATUS_TIMES_SEC}

    def api_signup(self, h, b, q):
        with self.store.lock, self.store.conn() as c:
            taken = {r["id"] for r in c.execute("SELECT id FROM guardians")}
            v = R.validate_signup(b, taken)
            if not v["ok"]:
                raise ApiError(400, "invalid", "입력을 확인해 주세요", {"errors": v["errors"]})
            gid, now, salt = R.norm_id(b["id"]), self.clock(), secrets.token_hex(16)
            c.execute("INSERT INTO guardians VALUES (?,?,?,?,?,0,?)",
                      (gid, str(b["name"]).strip(), salt, hash_password(str(b["password"]), salt), HASH_ITER, now))
            family = None
            if str(b.get("parentName") or "").strip():
                family = self._create_family(c, gid, b["parentName"])
            tok = self.new_session(c, "guardian", gid)
            return 201, {"token": tok, "role": "guardian", "guardian": {"id": gid, "name": str(b["name"]).strip()}, "family": family}

    def api_login(self, h, b, q):
        gid, pw = R.norm_id(b.get("id")), str(b.get("password") or "")
        if not gid or not pw:
            raise ApiError(400, "empty", R.LOGIN_TEXT["empty"])
        with self.store.lock, self.store.conn() as c:
            g = c.execute("SELECT * FROM guardians WHERE id=?", (gid,)).fetchone()
            if not g or not hmac.compare_digest(hash_password(pw, g["password_salt"], g["hash_iter"]), g["password_hash"]):
                raise ApiError(401, "mismatch", R.LOGIN_TEXT["mismatch"])
            tok = self.new_session(c, "guardian", gid)
            f = c.execute("SELECT code FROM families WHERE guardian_id=?", (gid,)).fetchone()
            return 200, {"token": tok, "role": "guardian", "guardian": {"id": gid, "name": g["name"]},
                         "family": self.family_out(c, f["code"] if f else None)}

    def api_parent_login(self, h, b, q):
        code = str(b.get("familyCode") or "")
        if not (len(code) == 6 and code.isdigit() and code.isascii()):
            raise ApiError(400, "short", R.LOGIN_TEXT["codeShort"])
        with self.store.lock, self.store.conn() as c:
            fam = self.family_out(c, code)
            if not fam:
                raise ApiError(401, "mismatch", R.LOGIN_TEXT["codeMismatch"])
            tok = self.new_session(c, "parent", None, code)
            return 200, {"token": tok, "role": "parent", "family": fam, "keepLoggedIn": True}

    def api_logout(self, h, b, q):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h)
            c.execute("DELETE FROM sessions WHERE token_hash=?", (s["tokenHash"],))
            return 200, {"ok": True}

    def api_me(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            out = {"role": s["role"], "family": self.family_out(c, s["familyCode"])}
            if s["role"] == "guardian":
                g = c.execute("SELECT id, name FROM guardians WHERE id=?", (s["guardianId"],)).fetchone()
                out["guardian"] = {"id": g["id"], "name": g["name"]}
            return 200, out

    def _create_family(self, c, gid, parent_name):
        if c.execute("SELECT 1 FROM families WHERE guardian_id=?", (gid,)).fetchone():
            raise ApiError(409, "family_exists", "이미 부모님을 등록했어요")
        name = str(parent_name or "").strip() or "어머니"
        code = self.issue_code(c)
        c.execute("INSERT INTO families VALUES (?,?,?,?)", (code, gid, name, self.clock()))
        return {"familyCode": code, "parentName": name}

    def api_family_create(self, h, b, q):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h, "guardian")
            return 201, {"family": self._create_family(c, s["guardianId"], b.get("parentName"))}

    def api_family_get(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            return 200, {"family": self.family_out(c, s["familyCode"])}

    def api_settings_get(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            return 200, {"settings": self.load_settings(c, self.family_of(s))}

    def api_settings_put(self, h, b, q):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h, "guardian")
            code = self.family_of(s)
            errors = R.validate_settings(b)
            if errors:
                raise ApiError(400, "invalid", "입력을 확인해 주세요", {"errors": errors})
            unknown = [i for i in (b.get("healthConditions") or []) if not R.condition_by_id(i, self.data["health_rules"])]
            if b.get("platform") and b["platform"] not in [p["id"] for p in self.data["platforms"]]:
                raise ApiError(400, "invalid", "입력을 확인해 주세요", {"errors": {"platform": "고를 수 없는 배달앱이에요"}})
            saved = R.normalize_settings(b, self.clock(), self.data["health_rules"], self.data["platforms"], code)
            self.store._write_settings(c, code, saved)
            return 200, {"settings": saved, "ignoredHealthConditions": unknown}

    def api_menus(self, h, b, q):
        return 200, {"menus": self.data["menus"]}

    def api_health_rules(self, h, b, q):
        return 200, self.data["health_rules"]

    def api_nutrition(self, h, b, q):
        return 200, self.data["nutrition"]

    def api_platforms(self, h, b, q):
        return 200, {"platforms": self.data["platforms"]}

    def api_platform_menus(self, pid):
        if pid not in [p["id"] for p in self.data["platforms"]]:
            raise ApiError(404, "not_found", "없는 배달앱이에요")
        with self.store.lock, self.store.conn() as c:
            a = self.adapters(c)[pid]
            return 200, {"platform": pid, "raw": a.raw_list_menus(), "menus": a.get_menus()}

    def api_recommendations(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            code = self.family_of(s)
            st, orders, now = self.load_settings(c, code), self.load_orders(c, code), self.clock()
            args = (self.data["menus"], st, orders, now, self.data["health_rules"], self.data["nutrition"])
            note = R.health_note_text(st, self.data["health_rules"]) if st else ""
            return 200, {"now": now, "hasSettings": st is not None,
                         "cards": R.recommend(*args), "more": R.more_menus(*args), "candidates": R.candidate_list(*args),
                         "healthNote": note, "healthDisclaimer": R.HEALTH_DISCLAIMER if note else ""}

    def api_order_create(self, h, b, q):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h)
            code = self.family_of(s)
            ordered_by = s["role"]   # 어르신 세션 → parent, 보호자 세션 → guardian
            if b.get("orderedBy") is not None and b["orderedBy"] != ordered_by:
                raise ApiError(400, "ordered_by_mismatch", "주문한 사람이 로그인한 사람과 달라요")
            menu = self.menus_by_id.get(b.get("menuId"))
            if not menu:
                raise ApiError(404, "no_menu", "없는 메뉴예요")
            st, orders, now = self.load_settings(c, code), self.load_orders(c, code), self.clock()
            if not st:
                raise ApiError(409, "no_settings", "아직 자녀분이 설정을 하지 않았어요")
            if not R.passes_filter(menu, st, self.data["health_rules"], self.data["nutrition"]):
                raise ApiError(409, "menu_not_allowed", "설정한 조건(알레르기·건강)에 맞지 않는 메뉴예요")
            if ordered_by == "guardian" and not R.can_guardian_order(orders, now):
                raise ApiError(409, "guardian_blocked", R.TEXT["guardianBlocked"])
            last = orders[-1] if orders else None
            if ordered_by == "parent" and R.is_active(last) and R.get_status(last, now) != "arrived":
                raise ApiError(409, "order_in_progress", "지금 오고 있는 음식이 있어요")
            try:
                placed = self.adapters(c)[st["platform"]].create_order({"menuId": menu["id"], "price": menu["price"], "createdAt": now})
            except AdapterError as e:
                c.commit()  # 호출 기록은 남긴다
                raise ApiError(502, "platform_rejected", "배달앱이 주문을 받지 않았어요. 다른 메뉴를 골라 주세요", {"detail": str(e)})
            oid, n = "o%d" % now, 2
            while c.execute("SELECT 1 FROM orders WHERE id=?", (oid,)).fetchone():
                oid, n = "o%d-%d" % (now, n), n + 1
            c.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                      (oid, code, menu["id"], menu["name"], menu["category"], menu["price"], st["address"], st["payment"],
                       ordered_by, st["platform"], str(placed["platformOrderId"]), now))
            o = Store.order_from_row(c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())
            return 201, {"order": self.order_out(o, now)}

    def _order(self, c, s, oid):
        code = self.family_of(s)
        r = c.execute("SELECT * FROM orders WHERE id=? AND family_code=?", (oid, code)).fetchone()
        if not r:
            raise ApiError(404, "no_order", "없는 주문이에요")
        return Store.order_from_row(r)

    def api_orders(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            now = self.clock()
            orders = self.load_orders(c, self.family_of(s))
            return 200, {"now": now, "orders": [self.order_out(o, now) for o in reversed(orders)]}

    def api_order_latest(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h)
            now = self.clock()
            orders = self.load_orders(c, self.family_of(s))
            return 200, {"now": now, "order": self.order_out(orders[-1], now) if orders else None}

    def api_order_get(self, h, oid):
        with self.store.conn() as c:
            s = self.session(c, h)
            return 200, {"order": self.order_out(self._order(c, s, oid), self.clock())}

    def api_order_cancel(self, h, oid):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h)
            o, now = self._order(c, s, oid), self.clock()
            orders = self.load_orders(c, o["familyCode"])
            if orders[-1]["id"] != o["id"] or not R.can_cancel(o, now):
                raise ApiError(409, "cannot_cancel", "음식을 만들기 시작해서 지금은 취소할 수 없어요")
            if not self.adapters(c)[o["platform"]].cancel_order(o, now, R.STATUS_TIMES_SEC)["ok"]:
                c.commit()
                raise ApiError(409, "cannot_cancel", "배달앱이 취소를 받지 않았어요")
            c.execute("UPDATE orders SET cancelled_at=? WHERE id=?", (now, o["id"]))
            o["cancelled"], o["cancelledAt"] = True, now
            return 200, {"order": self.order_out(o, now)}

    def api_order_ack(self, h, oid):
        with self.store.lock, self.store.conn() as c:
            s = self.session(c, h)
            o, now = self._order(c, s, oid), self.clock()
            c.execute("UPDATE orders SET acknowledged_at=? WHERE id=?", (now, o["id"]))
            o["acknowledgedAt"] = now
            return 200, {"order": self.order_out(o, now)}

    def api_notifications(self, h, b, q):
        with self.store.conn() as c:
            s = self.session(c, h, "guardian")
            code, now = self.family_of(s), self.clock()
            return 200, {"now": now, "notifications": R.notice_list(self.load_orders(c, code), now, self.load_settings(c, code))}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "BapmajungProto/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 테스트 출력이 지저분해지지 않게 조용히
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, status, payload, ctype="application/json; charset=utf-8", head=False, extra_headers=()):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(data)

    def _api(self, method):
        u = urlsplit(self.path)
        body = {}
        n = int(self.headers.get("Content-Length") or 0)
        try:
            if n > MAX_BODY:
                raise ApiError(413, "too_large", "보낸 내용이 너무 커요")
            if n:
                raw = self.rfile.read(n)
                body = json.loads(raw.decode("utf-8"))
                if not isinstance(body, dict):
                    raise ApiError(400, "bad_json", "보낸 내용의 형식이 맞지 않아요")
            status, out = self.server.app.handle(method, u.path.rstrip("/") or "/", u.query, self.headers, body)
        except ApiError as e:
            status, out = e.status, {"error": dict({"code": e.code, "message": e.message}, **e.extra)}
        except (ValueError, UnicodeDecodeError):
            status, out = 400, {"error": {"code": "bad_json", "message": "보낸 내용의 형식이 맞지 않아요"}}
        except Exception as e:  # 예상 못 한 오류도 JSON 으로
            status, out = 500, {"error": {"code": "server_error", "message": "서버에서 문제가 생겼어요", "detail": type(e).__name__}}
        self._send(status, out)

    def _static(self, head=False):
        rel = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
        root = self.server.app.app_dir
        full = os.path.realpath(os.path.join(root, rel))
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not (full == root or full.startswith(root + os.sep)) or not os.path.isfile(full):
            return self._send(404, {"error": {"code": "not_found", "message": "없는 주소예요"}}, head=head)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("json"):
            ctype += "; charset=utf-8"
        # 서버 모드 힌트 쿠키: 앱(server_sync.js)은 이 쿠키가 있을 때만 /api/health 를 물어본다.
        # (file:// 이나 다른 정적 서버에서는 /api/health 를 부르지 않아 404 오류 기록이 생기지 않는다)
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype, head=head,
                       extra_headers=[("Set-Cookie", "%s=1; Path=/; SameSite=Strict" % HINT_COOKIE)])

    def do_GET(self):
        if urlsplit(self.path).path.startswith("/api/"):
            return self._api("GET")
        self._static()

    def do_HEAD(self):
        self._static(head=True)

    def do_POST(self):
        self._api("POST") if urlsplit(self.path).path.startswith("/api/") else self._send(405, {"error": {"code": "method_not_allowed", "message": "이 방식은 쓸 수 없어요"}})

    def do_PUT(self):
        self._api("PUT") if urlsplit(self.path).path.startswith("/api/") else self._send(405, {"error": {"code": "method_not_allowed", "message": "이 방식은 쓸 수 없어요"}})


def make_server(host="127.0.0.1", port=8765, db_path=DEFAULT_DB, app_dir=None, clock=None, verbose=False):
    """서버를 만든다(아직 돌리지 않는다). port=0 이면 빈 포트. 테스트는 이것을 스레드로 돌리고 shutdown() 한다."""
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    httpd.app = App(db_path, app_dir, clock)
    httpd.verbose = verbose
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser(description="밥마중 프로토타입 백엔드 (연습용)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--app-dir", default=None)
    a = ap.parse_args(argv)
    httpd = make_server(a.host, a.port, a.db, a.app_dir, verbose=True)
    print("밥마중 프로토타입 서버: http://%s:%d/  (끝내려면 Ctrl+C)" % (a.host, httpd.server_address[1]))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
