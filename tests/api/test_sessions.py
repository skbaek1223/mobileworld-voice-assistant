"""세션 만료(쓰지 않으면·무조건)와 연장, 기기 세션."""
from conftest import err


def test_session_lengths_by_role(api, clock, settings):
    """D19: 보호자·일반 14일, 음식점·운영자 12시간, 어르신·아이 기기 30일(쓸 때마다 연장)."""
    assert (settings.session_hours_password, settings.session_hours_staff, settings.session_idle_hours_device) == (14 * 24, 12, 30 * 24)
    g, shop, admin = api.guardian(), api.merchant(), api.admin()
    clock.advance(hours=11)
    assert [c.get("/api/me").status_code for c in (g, shop, admin)] == [200, 200, 200]
    clock.advance(hours=2)                                   # 13시간 뒤
    assert [c.get("/api/me").status_code for c in (g, shop, admin)] == [200, 401, 401]
    clock.advance(days=13)                                   # 13일 13시간 뒤: 계속 썼어도 14일이 끝
    assert g.get("/api/me").status_code == 200
    clock.advance(hours=12)
    r = g.get("/api/me")
    assert (r.status_code, err(r)) == (401, "session_expired")


def test_me_reports_expiry_times_for_warning(api, clock):
    fam = api.family(seniors=1)
    s1 = fam.seniors[0].get("/api/me").json()["session"]
    assert s1["idle_expires_at"] < s1["expires_at"]
    clock.advance(hours=2)
    s2 = fam.seniors[0].get("/api/me").json()["session"]
    assert s2["idle_expires_at"] > s1["idle_expires_at"] and s2["expires_at"] == s1["expires_at"]    # 쓰면 늘어난다
    g = fam.guardian.get("/api/me").json()["session"]
    assert g["idle_expires_at"] == g["expires_at"]           # 보호자 세션은 늘어나지 않는다(14일 고정)


def test_device_session_extends_on_use_but_still_expires(api, clock, settings):
    """기존(v5)은 어르신 세션이 끝나지 않았다. v6 는 30일 동안 안 쓰면 끝나고, 쓰면 그때부터 다시 30일이다(PR-33)."""
    fam = api.family(seniors=1)
    senior = fam.seniors[0]
    assert senior.get("/api/me").json()["session"]["kind"] == "device"
    for _ in range(5):                                       # 20일마다 쓰면 100일 뒤에도 유지
        clock.advance(days=20)
        assert senior.get("/api/me").status_code == 200
    assert fam.guardian.get("/api/me").status_code == 401    # 보호자(14일)는 이미 끝났다
    clock.advance(hours=settings.session_idle_hours_device + 1)
    assert senior.get("/api/me").status_code == 401          # 30일 넘게 안 쓰면 끝난다


def test_device_session_has_a_hard_end(api, clock, settings):
    senior = api.family(seniors=1).seniors[0]
    for _ in range(settings.session_abs_hours_device // (24 * 20) + 1):
        clock.advance(days=20)
        last = senior.get("/api/me")
    assert last.status_code == 401                           # 계속 써도 365일 뒤에는 번호를 다시 받아야 한다


def test_expired_session_row_not_reusable_after_logout(api, db):
    a = api.signup("guardian", login_id="exp00004")
    token = a.cookies.get("bm_sid")
    a.post("/api/auth/logout")
    again = api.anon()
    again.cookies.set("bm_sid", token)
    assert again.get("/api/me").status_code == 401           # 로그아웃한 토큰은 다시 쓸 수 없다
    assert db.execute("SELECT revoked_reason FROM sessions").fetchone()[0] == "logout"
