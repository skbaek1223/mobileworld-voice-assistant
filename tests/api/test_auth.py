"""가입·로그인·로그아웃·내 정보·비밀번호·역할 검사."""
import pytest
from conftest import PASSWORD, err


def test_signup_creates_guardian_with_family_and_session(api, db):
    c = api.anon()
    r = c.post("/api/auth/signup", json={"role": "guardian", "login_id": "Park77", "password": "pw-park-1234",
                                         "display_name": "박보호", "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["user"]["role"], b["user"]["login_id"], b["user"]["home_path"]) == ("guardian", "park77", "/guardian/")
    assert b["family"]["member_role"] == "guardian" and b["family"]["link_status"] == "active"
    assert b["session"]["kind"] == "password" and b["test_mode"] is True
    assert c.get("/api/me").json()["user"]["id"] == b["user"]["id"]
    # 약관·개인정보 동의가 버전과 함께 남는다(PR-10)
    kinds = {r["kind"]: r["version"] for r in db.execute("SELECT kind, version FROM consents WHERE user_id = ?", (b["user"]["id"],))}
    assert set(kinds) == {"terms", "privacy"} and all(kinds.values())


def test_signup_validation_messages(api):
    c = api.anon()
    r = c.post("/api/auth/signup", json={"role": "guardian", "login_id": "A!", "password": "12", "display_name": ""})
    assert (r.status_code, err(r)) == (400, "invalid_signup")
    assert set(r.json()["error"]["fields"]) == {"display_name", "login_id", "password", "agree"}
    api.signup("guardian", login_id="taken001")
    r = c.post("/api/auth/signup", json={"role": "general", "login_id": "taken001", "password": PASSWORD, "display_name": "가",
                                         "agree_terms": True, "agree_privacy": True})
    assert r.json()["error"]["fields"] == {"login_id": "이미 있는 아이디예요. 다른 아이디를 넣어 주세요"}
    r = c.post("/api/auth/signup", json={"role": "general", "login_id": "samepw01", "password": "samepw01", "display_name": "가",
                                         "agree_terms": True, "agree_privacy": True})
    assert "password" in r.json()["error"]["fields"]


@pytest.mark.parametrize("role", ["child", "merchant", "admin", "root"])
def test_signup_cannot_choose_privileged_or_child_role(api, role):
    r = api.anon().post("/api/auth/signup", json={"role": role, "login_id": "sneaky01", "password": PASSWORD, "display_name": "가",
                                                 "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 400 and "role" in r.json()["error"]["fields"]


def test_password_is_stored_as_salted_scrypt(api, db):
    a = api.signup("general", login_id="hashme01", password="same-password-1")
    b = api.signup("general", login_id="hashme02", password="same-password-1")
    rows = [r[0] for r in db.execute("SELECT password_hash FROM users WHERE id IN (?,?)", (a.user_id, b.user_id))]
    assert all(h.startswith("scrypt$") and "same-password-1" not in h for h in rows)
    assert rows[0] != rows[1]                       # salt 가 달라 같은 비밀번호도 해시가 다르다(PR-30)
    tokens = [r[0] for r in db.execute("SELECT token_hash FROM sessions")]
    assert a.cookies.get("bm_sid") not in tokens    # 세션 토큰 원문은 저장하지 않는다


def test_login_logout_and_generic_error(api):
    api.signup("guardian", login_id="login001")
    c = api.anon()
    r = c.post("/api/auth/login", json={"login_id": "", "password": ""})
    assert (r.status_code, err(r)) == (400, "empty_credentials")
    wrong = c.post("/api/auth/login", json={"login_id": "login001", "password": "wrong-pass-1"})
    nobody = c.post("/api/auth/login", json={"login_id": "nobody99", "password": "wrong-pass-1"})
    assert wrong.status_code == nobody.status_code == 401
    assert wrong.json() == nobody.json()            # 아이디가 있는지 없는지 응답으로 알 수 없다(PR-31)
    r = c.post("/api/auth/login", json={"login_id": " LOGIN001 ", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["login_id"] == "login001"
    assert c.post("/api/auth/logout").json() == {"ok": True}
    r = c.get("/api/me")
    assert (r.status_code, err(r)) == (401, "not_authenticated")


def test_session_cookie_flags(api):
    c = api.anon()
    r = c.post("/api/auth/signup", json={"role": "general", "login_id": "cookie01", "password": PASSWORD, "display_name": "가",
                                         "agree_terms": True, "agree_privacy": True})
    sc = r.headers["set-cookie"].lower()
    assert sc.startswith("bm_sid=") and "httponly" in sc and "samesite=lax" in sc and "path=/" in sc
    assert "bm_sid" not in r.text and c.cookies.get("bm_sid") not in r.text      # 토큰은 본문에 없다


def test_cookie_secure_flag_when_https(settings, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app(settings.with_(cookie_secure=True, db_path=tmp_path / "s.db"))
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"role": "general", "login_id": "secure01", "password": PASSWORD, "display_name": "가",
                                             "agree_terms": True, "agree_privacy": True})
        assert "secure" in r.headers["set-cookie"].lower()


def test_auth_required_and_role_guard(api):
    anon = api.anon()
    for m, p in (("GET", "/api/me"), ("GET", "/api/family"), ("POST", "/api/family/members"), ("GET", "/api/events"),
                 ("GET", "/api/notifications"), ("GET", "/api/ui-settings"), ("POST", "/api/auth/logout-all"), ("GET", "/api/auth/sessions")):
        assert anon.request(m, p, json={} if m == "POST" else None).status_code == 401, p
    anon.cookies.set("bm_sid", "garbage-token")
    r = anon.get("/api/me")
    assert (r.status_code, err(r)) == (401, "session_expired")
    general = api.general()
    r = general.post("/api/family/members", json={"member_role": "senior", "display_name": "x"})
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    assert general.get("/api/help-requests").status_code == 403


def test_role_comes_from_server_not_request(api):
    """요청에 역할을 적어 보내도 서버는 세션의 역할만 본다."""
    general = api.general()
    r = general.get("/api/me", headers={"X-Role": "admin"}, params={"role": "admin"})
    assert r.json()["user"]["role"] == "general"
    r = general.patch("/api/me", json={"display_name": "새이름", "role": "admin"})
    assert r.status_code == 400                      # 모르는 칸은 거절
    assert general.patch("/api/me", json={"display_name": "새이름"}).json()["user"]["display_name"] == "새이름"


def test_change_password_revokes_other_sessions(api):
    a = api.signup("guardian", login_id="chpw0001")
    other = api.login("chpw0001")
    r = a.post("/api/auth/password", json={"current_password": "nope-nope-1", "new_password": "new-password-9"})
    assert (r.status_code, err(r)) == (400, "wrong_password")
    r = a.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "short"})
    assert (r.status_code, err(r)) == (400, "invalid_password")
    r = a.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "new-password-9"})
    assert r.json() == {"ok": True, "revoked_other_sessions": 1}
    assert a.get("/api/me").status_code == 200       # 지금 기기는 유지
    assert other.get("/api/me").status_code == 401   # 다른 기기는 로그아웃(PR-33)
    assert api.anon().post("/api/auth/login", json={"login_id": "chpw0001", "password": PASSWORD}).status_code == 401
    api.login("chpw0001", "new-password-9")


def test_sessions_list_and_revoke_one(api):
    a = api.signup("guardian", login_id="sess0001")
    b = api.login("sess0001")
    lst = a.ok("GET", "/api/auth/sessions")["sessions"]
    assert len(lst) == 2 and sum(s["current"] for s in lst) == 1
    other = next(s for s in lst if not s["current"])
    assert a.delete(f"/api/auth/sessions/{other['id']}").status_code == 200
    assert b.get("/api/me").status_code == 401 and a.get("/api/me").status_code == 200
    stranger = api.general()
    mine = a.ok("GET", "/api/auth/sessions")["sessions"][0]
    assert stranger.delete(f"/api/auth/sessions/{mine['id']}").status_code == 404     # 남의 세션은 못 끈다


def test_logout_all(api):
    a = api.signup("guardian", login_id="outall01")
    b = api.login("outall01")
    assert a.post("/api/auth/logout-all").json()["revoked"] == 2
    assert a.get("/api/me").status_code == 401 and b.get("/api/me").status_code == 401


def test_slot_cookies_let_two_roles_share_one_browser(api):
    """한 브라우저(쿠키 통)에서 X-BM-Slot 으로 어르신·보호자 화면이 따로 로그인한다(나란히 보기)."""
    api.signup("guardian", login_id="slotg001")
    api.signup("general", login_id="slotu001")
    browser = api.anon()
    browser.ok("POST", "/api/auth/login", json={"login_id": "slotg001", "password": PASSWORD}, headers={"X-BM-Slot": "guardian"})
    browser.ok("POST", "/api/auth/login", json={"login_id": "slotu001", "password": PASSWORD}, headers={"X-BM-Slot": "app"})
    assert browser.get("/api/me", headers={"X-BM-Slot": "guardian"}).json()["user"]["role"] == "guardian"
    assert browser.get("/api/me", headers={"X-BM-Slot": "app"}).json()["user"]["role"] == "general"
    assert browser.get("/api/me").status_code == 401                              # 기본 쿠키에는 로그인하지 않았다
    assert browser.get("/api/me", headers={"X-BM-Slot": "nonsense"}).status_code == 401
    browser.post("/api/auth/logout", headers={"X-BM-Slot": "app"})
    assert browser.get("/api/me", headers={"X-BM-Slot": "guardian"}).status_code == 200


def test_suspended_and_deleted_accounts_cannot_login(api, db):
    a = api.signup("general", login_id="susp0001")
    db.execute("UPDATE users SET status = 'suspended' WHERE id = ?", (a.user_id,))
    assert a.get("/api/me").status_code == 401       # 이미 로그인한 세션도 막힌다
    r = api.anon().post("/api/auth/login", json={"login_id": "susp0001", "password": PASSWORD})
    assert (r.status_code, err(r)) == (403, "account_suspended")
    db.execute("UPDATE users SET status = 'deleted' WHERE id = ?", (a.user_id,))
    assert api.anon().post("/api/auth/login", json={"login_id": "susp0001", "password": PASSWORD}).status_code == 401


def test_demo_login_only_when_enabled(api, settings, tmp_path):
    assert api.anon().get("/api/auth/demo-accounts").status_code == 404
    assert api.anon().post("/api/auth/demo-login", json={"user_id": 1}).status_code == 404


def test_audit_log_has_no_secrets(api, db):
    api.signup("guardian", login_id="audit001", password="super-secret-pw-1")
    api.login("audit001", "super-secret-pw-1")
    text = " ".join(r[0] for r in db.execute("SELECT detail_json FROM audit_log"))
    actions = {r[0] for r in db.execute("SELECT action FROM audit_log")}
    assert {"auth.signup", "auth.login"} <= actions and "super-secret-pw-1" not in text
