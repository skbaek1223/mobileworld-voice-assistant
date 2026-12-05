"""공격자 관점 보안 점검(T028). 소유: privacy-security-engineer.

PR-12·14·15(권한 분리), PR-16(아동 권한), PR-30(해시), PR-31(로그인 제한), PR-32(초대 번호), PR-33(세션), PR-34(로그 가리기),
PR-36(카드 정보), CSRF. 결과와 재현 방법은 docs/09_security_test_results.md.

다른 담당이 지금 만드는 API(주문·결제·승인·한도·개인화)는 **경로가 등록돼 있을 때만** 공격해 본다. 없으면 그 항목만 건너뛴다
(구현 전 404 를 "막혔다"로 세지 않기 위해).
"""
from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Match

from app.core import access, audit, security
from app.core.db import tx
from app.core.deps import Actor
from app.core.errors import ApiError
from app.main import create_app

from conftest import PASSWORD, err

SECRET_PW = "Zebra-Secret-Pw-9981"
CARD = "4111111111111111"
HEALTH = "희귀알레르기카슈넛"


def route_exists(app, method: str, path: str) -> bool:
    scope = {"type": "http", "path": path, "method": method, "root_path": ""}
    for r in app.router.routes:
        if getattr(r, "name", "") in ("api_not_found", "web"):
            continue
        if r.matches(scope)[0] == Match.FULL:
            return True
    return False


def actor_of(user_id: int, role: str) -> Actor:
    return Actor(user_id=user_id, role=role, display_name="x", child_age_band=None, managed=False, is_demo=False,
                 session_id=0, session_kind="password", session_expires_at="", session_idle_expires_at="")


# ------------------------------------------------------------------ 1. 다른 가족의 정보(PR-15) — 404
def test_other_family_cannot_see_or_touch_members(api):
    a = api.family(seniors=1, children=["preschool"])
    b = api.guardian()
    mid, child_mid = a.seniors[0].member_id, a.children[0].member_id
    probes = [("GET", f"/api/family/members/{mid}"), ("PATCH", f"/api/family/members/{mid}"), ("DELETE", f"/api/family/members/{mid}"),
              ("POST", f"/api/family/members/{mid}/invite"), ("GET", f"/api/family/members/{mid}/sessions"),
              ("DELETE", f"/api/family/members/{child_mid}/sessions"), ("GET", f"/api/family/members/{mid}/ui-settings"),
              ("PUT", f"/api/family/members/{mid}/ui-settings")]
    for method, path in probes:
        kw = {"json": {"display_name": "해킹"}} if method == "PATCH" else {"json": {"font_scale": 1.5}} if method == "PUT" else {}
        r = b.request(method, path, **kw)
        assert (r.status_code, err(r)) == (404, "not_found"), (method, path)
    # 피해 가족은 그대로
    assert len(a.guardian.ok("GET", "/api/family")["members"]) == 2
    # 다른 가족 구성원 id 를 아무리 바꿔도 404(있는지조차 알 수 없음): 없는 id 와 응답이 같다
    r1, r2 = b.get(f"/api/family/members/{mid}"), b.get("/api/family/members/999999")
    assert r1.status_code == r2.status_code == 404 and r1.json() == r2.json()


@pytest.mark.parametrize("scope", ["orders", "health", "memory", "spending"])
def test_require_view_other_family_404_for_every_scope(api, db, scope):
    a = api.family(seniors=1)
    b = api.guardian()
    with pytest.raises(ApiError) as e:
        access.require_view(db, actor_of(b.user_id, "guardian"), a.seniors[0].user_id, scope)
    assert e.value.status == 404
    # 어르신끼리·음식점도 남의 정보를 볼 수 없다
    s2 = api.family(seniors=1).seniors[0]
    for role, uid in (("senior", s2.user_id), ("merchant", api.user("merchant"))):
        with pytest.raises(ApiError) as e:
            access.require_view(db, actor_of(uid, role), a.seniors[0].user_id, scope)
        assert e.value.status == 404


def test_other_family_order_and_health_endpoints_404(api, app):
    a = api.family(seniors=1)
    b = api.guardian()
    s = a.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "죽", 9000, allergens=[])
    o = api.order(s.user_id, rid, [(mid, 1)], status="delivered")
    probes = [("GET", f"/api/orders/{o['public_id']}"), ("GET", f"/api/orders?for_user_id={s.user_id}"),
              ("GET", f"/api/profile?for_user_id={s.user_id}"), ("GET", f"/api/memory?for_user_id={s.user_id}"),
              ("GET", f"/api/family/members/{s.member_id}/spending"), ("GET", f"/api/family/members/{s.member_id}/limits"),
              ("GET", f"/api/recommendations?for_user_id={s.user_id}")]
    tried = 0
    for method, path in probes:
        if not route_exists(app, method, path.split("?")[0]):
            continue
        tried += 1
        r = b.request(method, path)
        assert r.status_code == 404, (method, path, r.status_code, r.text[:200])
        assert r.json().get("error", {}).get("code") == "not_found"
    if tried == 0:
        pytest.skip("주문·개인화 API 가 아직 등록되지 않음")


def test_pending_link_is_403_and_unlinked_is_blocked_immediately(api, db, app):
    fam = api.family(seniors=1, accept=False)              # 어르신이 아직 받아들이지 않음(PR-12)
    g, s = fam.guardian, fam.seniors[0]
    ga = actor_of(g.user_id, "guardian")
    with pytest.raises(ApiError) as e:
        access.require_view(db, ga, s.user_id, "orders")
    assert (e.value.status, e.value.code) == (403, "link_not_active")
    if route_exists(app, "GET", "/api/profile"):
        r = g.get(f"/api/profile?for_user_id={s.user_id}")
        assert (r.status_code, err(r)) == (403, "link_not_active")
    s.ok("POST", f"/api/me/family-links/{s.member_id}/accept")
    with tx(db):
        access.require_view(db, ga, s.user_id, "orders")     # 이제 통과(접근 기록이 남는다)
    s.ok("POST", f"/api/me/family-links/{s.member_id}/unlink")   # PR-14: 끊는 즉시 막힘
    with pytest.raises(ApiError) as e:
        access.require_view(db, ga, s.user_id, "orders")
    assert e.value.status in (403, 404)
    assert g.get(f"/api/family/members/{s.member_id}").status_code == 404


# ------------------------------------------------------------------ 2. 아동 세션의 결제·승인·설정(PR-16) — 403
def test_child_session_is_refused_for_settings_and_family(api):
    fam = api.family(seniors=0, children=["lower_elementary"])
    c = fam.children[0]
    cases = [("PUT", "/api/ui-settings", {"font_scale": 1.5}, ("child_cannot_change",)),
             ("PATCH", "/api/me", {"display_name": "바꿈"}, ("child_cannot_change",)),
             ("POST", "/api/family/members", {"member_role": "child", "display_name": "x", "child_age_band": "preschool", "guardian_consent": True}, ("forbidden_role",)),
             ("POST", f"/api/me/family-links/{c.member_id}/unlink", None, ("child_cannot_change",)),
             ("POST", "/api/consents", {"kind": "health_info", "granted": True}, ("child_cannot_change",)),
             ("DELETE", "/api/me", {"confirm": True}, ("forbidden_role",)),
             ("POST", "/api/help-requests", {}, ("forbidden_role",))]
    for method, path, body, codes in cases:
        r = c.request(method, path, json=body) if body is not None else c.request(method, path)
        assert r.status_code == 403 and err(r) in codes, (method, path, r.status_code, r.text[:200])


def test_child_session_cannot_pay_approve_or_change_limits(api, app):
    fam = api.family(seniors=0, children=["lower_elementary"])
    c, g = fam.children[0], fam.guardian
    rid = api.restaurant()
    mid = api.menu(rid, "주먹밥", 3000, allergens=[])
    o = api.order(c.user_id, rid, [(mid, 1)], status="awaiting_payment")
    probes = [("POST", f"/api/orders/{o['public_id']}/payments", None),
              ("POST", "/api/approvals/apr_doesnotmatter/approve", None),
              ("POST", "/api/approvals/apr_doesnotmatter/reject", {}),
              ("GET", "/api/approvals", None),
              ("PUT", f"/api/family/members/{c.member_id}/limits", {"daily_max": 999999}),
              ("POST", f"/api/family/members/{c.member_id}/limits/resume", None),
              ("PUT", f"/api/family/members/{c.member_id}/stored-method", {"agree": True})]
    tried = 0
    for method, path, body in probes:
        if not route_exists(app, method, path):
            continue
        tried += 1
        r = c.request(method, path, json=body, headers={"Idempotency-Key": "child-attack-1"}) if body is not None else \
            c.request(method, path, headers={"Idempotency-Key": "child-attack-1"})
        assert r.status_code == 403, (method, path, r.status_code, r.text[:200])
    if tried == 0:
        pytest.skip("결제·승인·한도 API 가 아직 등록되지 않음")


def test_signup_cannot_pick_privileged_roles(api):
    c = api.anon()
    for role in ("admin", "merchant", "child"):
        r = c.post("/api/auth/signup", json={"role": role, "login_id": f"x{role}1", "password": PASSWORD, "display_name": "x",
                                              "agree_terms": True, "agree_privacy": True})
        assert (r.status_code, err(r)) == (400, "invalid_signup"), role
    r = c.post("/api/auth/login", json={"login_id": "abcd", "password": "x", "role": "admin"})
    assert (r.status_code, err(r)) == (400, "invalid_request")


def test_demo_admin_is_closed_by_default(app, settings, tmp_path):
    st = settings.with_(db_path=tmp_path / "demo.db", demo_seed=True, demo_login=True, demo_admin=False)
    with TestClient(create_app(st)) as c:
        accounts = c.get("/api/auth/demo-accounts").json()["accounts"]
        assert "admin" not in {a["role"] for a in accounts}


# ------------------------------------------------------------------ 3. 초대 번호 무작위 대입(PR-32) — 429
def test_invite_bruteforce_per_ip_is_429(api):
    fam = api.family(seniors=0)
    g = fam.guardian
    m = g.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": "어르신"})["member"]
    real = g.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
    atk = api.anon(ip="203.0.113.7")
    guesses = [f"{n:08d}" for n in range(10000000, 10000006) if f"{n:08d}" != real]
    codes = [atk.post("/api/auth/invite/redeem", json={"code": x}) for x in guesses[:6]]
    assert [r.status_code for r in codes[:5]] == [401] * 5
    assert {err(r) for r in codes[:5]} == {"invite_code_invalid"}
    assert codes[5].status_code == 429 and err(codes[5]) == "rate_limited" and int(codes[5].headers["Retry-After"]) > 0
    # 막힌 동안에는 맞는 번호도 받지 않는다(맞았는지 알 수 없게)
    r = atk.post("/api/auth/invite/redeem", json={"code": real})
    assert r.status_code == 429


def test_invite_rotating_ips_cannot_lock_out_every_family(api, db):
    """S-02 수정: 서비스 전체 한도로 막지 않는다 — 공격자가 주소 70개로 70회 틀려도 진짜 가족의 연결은 된다.
    대신 전체 실패가 한도(60회/10분)에 닿으면 운영자에게 admin.alert(invite_guessing)가 한 번 간다."""
    a = api.admin()
    for i in range(70):
        r = api.anon(ip=f"198.51.100.{i}").post("/api/auth/invite/redeem", json={"code": f"{20000000 + i:08d}"})
        assert r.status_code == 401, i
    fam = api.family(seniors=0)
    m = fam.guardian.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": "어르신"})["member"]
    code = fam.guardian.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
    api.anon(ip="192.0.2.200").ok("POST", "/api/auth/invite/redeem", json={"code": code})
    alerts = [e for e in api.events(a, types=("admin.alert",)) if e["payload"].get("kind") == "invite_guessing"]
    assert len(alerts) == 1 and alerts[0]["payload"]["failures"] == 60


def test_forwarded_for_trusts_only_the_nearest_proxy_value(api):
    """S-02 수정: 터널 뒤(BM_TRUST_PROXY_HEADERS=1)에서도 X-Forwarded-For 의 앞쪽(클라이언트가 적는 값)은 무시한다.
    마지막 값(가장 가까운 프록시가 붙인 값)이 같으면 같은 접속으로 센다."""
    c = api.anon()
    res = [c.post("/api/auth/invite/redeem", json={"code": f"{40000000 + i:08d}"},
                  headers={"X-Forwarded-For": f"10.9.9.{i}, 203.0.113.77"}).status_code for i in range(6)]
    assert res == [401] * 5 + [429]


def test_forwarded_for_ignored_when_not_trusted(settings, tmp_path):
    st = settings.with_(db_path=tmp_path / "xff.db", trust_proxy_headers=False)
    with TestClient(create_app(st)) as c:
        res = [c.post("/api/auth/invite/redeem", json={"code": f"{30000000 + i:08d}"}, headers={"X-Forwarded-For": f"192.0.2.{i}"}).status_code
               for i in range(6)]
    assert res == [401] * 5 + [429]          # 주소를 바꿔 적어도 같은 접속으로 센다


def test_invite_code_is_random_8_digits_and_single_use(api):
    fam = api.family(seniors=0)
    g = fam.guardian
    m = g.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": "어르신"})["member"]
    codes = {g.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"] for _ in range(5)}
    assert len(codes) == 5 and all(len(x) == 8 and x.isdigit() for x in codes)
    code = g.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
    assert api.count("invites", "code_hmac = ?", (code,)) == 0          # 원문 저장 안 함
    api.anon().ok("POST", "/api/auth/invite/redeem", json={"code": code})
    r = api.anon(ip="192.0.2.99").post("/api/auth/invite/redeem", json={"code": code})
    assert (r.status_code, err(r)) == (401, "invite_code_invalid")


# ------------------------------------------------------------------ 4. 로그인 시도 제한(PR-31)
def test_login_bruteforce_and_no_account_enumeration(api):
    u = api.general()
    atk = api.anon(ip="203.0.113.50")
    r_exist = atk.post("/api/auth/login", json={"login_id": u.login_id, "password": "wrong-1"})
    r_none = api.anon(ip="203.0.113.51").post("/api/auth/login", json={"login_id": "nobody9999", "password": "wrong-1"})
    assert (r_exist.status_code, r_exist.json()) == (r_none.status_code, r_none.json()) == (401, r_none.json())
    for i in range(4):
        assert atk.post("/api/auth/login", json={"login_id": u.login_id, "password": f"wrong-{i + 2}"}).status_code == 401
    r = atk.post("/api/auth/login", json={"login_id": u.login_id, "password": PASSWORD})
    assert (r.status_code, err(r)) == (429, "rate_limited")      # 6번째는 맞는 비밀번호여도 막힘


# ------------------------------------------------------------------ 5. 세션(PR-33)
def test_session_expiry_logout_and_password_change(api, clock):
    u = api.general()
    other = api.login(u.login_id)
    assert u.get("/api/me").status_code == 200
    u.ok("POST", "/api/auth/password", json={"current_password": PASSWORD, "new_password": "new-pass-5678"})
    r = other.get("/api/me")
    assert (r.status_code, err(r)) == (401, "session_expired")          # 다른 기기는 끊김
    token = u.cookies.get("bm_sid")
    u.ok("POST", "/api/auth/logout")
    replay = api.anon()
    replay.cookies.set("bm_sid", token)
    assert replay.get("/api/me").status_code == 401                     # 로그아웃한 토큰을 다시 써도 안 됨
    fresh = api.login(u.login_id, "new-pass-5678")
    clock.advance(days=14, minutes=1)                                   # 보호자·일반 14일(D19)
    r = fresh.get("/api/me")
    assert (r.status_code, err(r)) == (401, "session_expired")


def test_device_session_idle_expiry_and_guardian_revoke(api, clock):
    fam = api.family(seniors=1)
    s, g = fam.seniors[0], fam.guardian
    s2 = api.add_member(g, "senior")
    g.ok("DELETE", f"/api/family/members/{s2.member_id}/sessions")      # 보호자가 기기 연결을 끊음
    assert s2.get("/api/me").status_code == 401
    clock.advance(days=29)
    assert s.get("/api/me").status_code == 200                          # 쓰면 30일 연장
    clock.advance(days=30, minutes=1)
    assert s.get("/api/me").status_code == 401                          # 30일 안 쓰면 끝


def test_session_cookie_flags_and_token_storage(api, app, db, settings, tmp_path):
    c = api.anon()
    r = c.post("/api/auth/signup", json={"role": "general", "login_id": "cookiecheck1", "password": PASSWORD, "display_name": "쿠키",
                                         "agree_terms": True, "agree_privacy": True})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "path=/" in sc
    token = c.cookies.get("bm_sid")
    assert api.count("sessions", "token_hash = ?", (token,)) == 0 and api.count("sessions", "token_hash = ?", (security.token_hash(token),)) == 1
    st = settings.with_(db_path=tmp_path / "secure.db", cookie_secure=True)
    with TestClient(create_app(st)) as c2:
        r = c2.post("/api/auth/signup", json={"role": "general", "login_id": "cookiecheck2", "password": PASSWORD, "display_name": "쿠키",
                                              "agree_terms": True, "agree_privacy": True})
        assert "secure" in r.headers["set-cookie"].lower()


def test_cannot_revoke_someone_elses_session(api):
    a, b = api.general(), api.general()
    sid_b = b.ok("GET", "/api/auth/sessions")["sessions"][0]["id"]
    r = a.request("DELETE", f"/api/auth/sessions/{sid_b}")
    assert (r.status_code, err(r)) == (404, "not_found")
    assert b.get("/api/me").status_code == 200


# ------------------------------------------------------------------ 6. 비밀번호 해시(PR-30)
def test_passwords_are_salted_scrypt_and_never_plain(api, db):
    a = api.signup("general", password=SECRET_PW)
    b = api.signup("general", password=SECRET_PW)
    ha = api.row("SELECT password_hash FROM users WHERE id = ?", (a.user_id,))[0]
    hb = api.row("SELECT password_hash FROM users WHERE id = ?", (b.user_id,))[0]
    assert ha.startswith("scrypt$") and hb.startswith("scrypt$") and ha != hb
    assert SECRET_PW not in "\n".join(db.iterdump())


# ------------------------------------------------------------------ 7. 로그·기록에 민감 값이 남는지(PR-34, PR-36)
class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


def test_logs_and_db_do_not_keep_password_card_code_or_health(api, db, app):
    grab = _Grab()
    for f in logging.getLogger("bapmajung").filters:
        grab.addFilter(f)
    root = logging.getLogger()
    root.addHandler(grab)
    lg = logging.getLogger("bapmajung")
    lg.addHandler(grab)
    try:
        u = api.signup("general", password=SECRET_PW)
        api.anon(ip="192.0.2.200").post("/api/auth/login", json={"login_id": u.login_id, "password": SECRET_PW + "x"})
        # 카드번호를 몰래 실어 보내도 저장되지 않는다(모르는 칸은 400)
        r = u.post("/api/consents", json={"kind": "health_info", "granted": True, "card_number": CARD})
        assert r.status_code == 400
        u.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})
        if route_exists(app, "POST", "/api/profile/items"):
            u.post("/api/profile/items", json={"kind": "allergy", "key": HEALTH})
        fam = api.family(seniors=0)
        m = fam.guardian.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": "어르신"})["member"]
        code = fam.guardian.ok("POST", f"/api/family/members/{m['id']}/invite", 201)["invite"]["code"]
        api.anon().ok("POST", "/api/auth/invite/redeem", json={"code": code})
        # 일부러 로그를 남겨 본다: 가리기 필터가 비밀번호·카드·번호를 지우는지
        lg.warning("debug password=%s card %s invite code=%s phone 010-1234-5678", SECRET_PW, CARD, code)
        u.ok("DELETE", "/api/me", json={"confirm": True, "password": SECRET_PW})     # 비밀번호가 감사 기록에 들어가지 않는지
    finally:
        root.removeHandler(grab)
        lg.removeHandler(grab)
    text = "\n".join(grab.lines)
    assert grab.lines, "로그가 한 줄도 잡히지 않음"
    for s in (SECRET_PW, CARD, code, "010-1234-5678"):
        assert s not in text, s
    dump = "\n".join(db.iterdump())
    for s in (SECRET_PW, CARD, code, HEALTH):
        assert s not in dump, s
    cols = {r[1] for t in ("payments", "stored_method_consents", "users", "orders")
            for r in db.execute(f"PRAGMA table_info('{t}')")}
    assert not any(w in c for c in cols for w in ("card_number", "cvc", "cvv", "card_no", "expiry"))


def test_audit_and_error_records_are_masked(api, db, app):
    with tx(db):
        audit.audit(db, "test.event", actor_user_id=None, detail={"password": SECRET_PW, "allergies": [HEALTH], "address": "안암로 1",
                                                                  "note": "메모", "nested": {"card": CARD}})
    row = api.row("SELECT detail_json FROM audit_log WHERE action = 'test.event'")[0]
    assert SECRET_PW not in row and HEALTH not in row and CARD not in row and "안암로" not in row
    try:
        raise ValueError(f"failed with password={SECRET_PW} card {CARD}")
    except ValueError as exc:
        audit.record_error(app, "rid1", "POST", "/api/x", 500, exc)
    msg = api.row("SELECT message FROM error_log WHERE request_id = 'rid1'")[0]
    assert SECRET_PW not in msg and CARD not in msg
    # 알려진 한계(S-04): 자유 글자 속 건강 정보는 가리지 않는다 — 기록하는 쪽이 칸 이름으로 넘겨야 가려진다
    assert audit.mask_text(f"알레르기: {HEALTH}") == f"알레르기: {HEALTH}"


# ------------------------------------------------------------------ 8. CSRF
def test_cross_site_writes_are_refused(api):
    u = api.general()
    for origin in ("https://evil.example", "null", "http://testserver.evil.example"):
        for method, path, body in (("POST", "/api/consents", {"kind": "health_info", "granted": True}),
                                   ("DELETE", "/api/me", {"confirm": True, "password": PASSWORD}),
                                   ("POST", "/api/auth/logout-all", None), ("PUT", "/api/ui-settings", {"font_scale": 1.5})):
            r = u.request(method, path, json=body, headers={"Origin": origin})
            assert (r.status_code, err(r)) == (403, "csrf_origin"), (origin, method, path)
    assert u.get("/api/me").status_code == 200                     # 아무것도 바뀌지 않음
    assert u.ok("POST", "/api/consents", 201, json={"kind": "voice_llm", "granted": True}, headers={"Origin": "http://testserver"})


def test_csrf_simple_request_without_json_content_type(api):
    """다른 사이트의 <form> 은 Content-Type 을 text/plain·form 으로만 보낼 수 있다(미리 묻지 않는 요청).
    ① Origin 이 붙으면 Origin 검사로 403, ② Origin 이 없어도 서버가 JSON 이 아닌 본문을 400 으로 거절한다(두 겹)."""
    u = api.general()
    body = json.dumps({"kind": "voice_llm", "granted": True})
    r = u.post("/api/consents", content=body, headers={"Content-Type": "text/plain", "Origin": "https://evil.example"})
    assert (r.status_code, err(r)) == (403, "csrf_origin")
    for ctype, content in (("text/plain", body), ("application/x-www-form-urlencoded", "kind=voice_llm&granted=true")):
        r = u.post("/api/consents", content=content, headers={"Content-Type": ctype})
        assert r.status_code == 400, ctype
    assert u.ok("GET", "/api/consents")["state"]["voice_llm"] == "none"


def test_security_headers_on_api(client):
    r = client.get("/api/meta")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "SAMEORIGIN"
    assert r.headers["cache-control"] == "no-store"


# ------------------------------------------------------------------ 9. 찾은 문제의 회귀 테스트(docs/09 S-05·S-06 — T025·T033 에서 고침)
def _pending_payment(api, db):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "죽", 9000, allergens=[])
    o = api.order(u.user_id, rid, [(mid, 1)], status="awaiting_payment")
    u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers={"Idempotency-Key": "s05-pay"})
    return o, db.execute("SELECT * FROM payments WHERE order_id = ?", (o["id"],)).fetchone()


def test_s05_anonymous_return_fail_cannot_cancel_someone_elses_payment(api, db, app):
    if not route_exists(app, "GET", "/api/payments/return/fail"):
        pytest.skip("결제 API 미등록")
    o, p = _pending_payment(api, db)
    # 주문번호(ord_…)는 가게·구성원 화면에도 보인다. pg 주문번호 = 주문번호 + "-1" 이라 짐작할 수 있다
    api.anon(ip="203.0.113.9").get(f"/api/payments/return/fail?orderId={o['public_id']}-1&code=USER_CANCEL", follow_redirects=False)
    assert db.execute("SELECT status FROM payments WHERE id = ?", (p["id"],)).fetchone()[0] == "pending"


def test_s06_profile_read_after_health_withdraw_is_403(api, app):
    if not route_exists(app, "GET", "/api/profile"):
        pytest.skip("개인화 API 미등록")
    u = api.general()
    u.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})
    u.ok("POST", "/api/consents/health_info/withdraw")
    r = u.get("/api/profile?kind=allergy")
    assert (r.status_code, err(r)) == (403, "consent_withdrawn")
    whole = u.ok("GET", "/api/profile")                    # 전체 조회는 건강 항목 없이, 상태를 알려 준다
    assert whole["consent"] == {"health_info": False, "health_info_state": "withdrawn"}
    r = u.post("/api/profile/items", json={"kind": "allergy", "key": "땅콩"})
    assert (r.status_code, err(r)) == (403, "consent_withdrawn")
