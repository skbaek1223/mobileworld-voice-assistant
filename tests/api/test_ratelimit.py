"""로그인 시도 제한(PR-31)."""
from conftest import PASSWORD, err


def _fail(c, login_id="limit001"):
    return c.post("/api/auth/login", json={"login_id": login_id, "password": "wrong-pass-00"})


def test_sixth_failure_is_blocked_then_unlocks(api, clock, settings):
    api.signup("guardian", login_id="limit001")
    c = api.anon(ip="10.0.0.1")
    for _ in range(settings.login_max_fail_per_account_ip):
        assert _fail(c).status_code == 401
    r = _fail(c)
    assert (r.status_code, err(r)) == (429, "rate_limited")
    assert int(r.headers["retry-after"]) > 0 and r.json()["error"]["retry_after_sec"] > 0
    r = c.post("/api/auth/login", json={"login_id": "limit001", "password": PASSWORD})
    assert r.status_code == 429                              # 막힌 동안에는 맞는 비밀번호도 안 된다
    other = api.anon(ip="10.0.0.2")
    assert other.post("/api/auth/login", json={"login_id": "limit001", "password": PASSWORD}).status_code == 200   # 다른 곳의 본인은 가능
    clock.advance(minutes=settings.login_window_min + 1)
    assert c.post("/api/auth/login", json={"login_id": "limit001", "password": PASSWORD}).status_code == 200


def test_unknown_account_is_limited_the_same_way(api, settings):
    c = api.anon(ip="10.0.1.1")
    codes = [_fail(c, "ghost001").status_code for _ in range(settings.login_max_fail_per_account_ip + 1)]
    assert codes == [401] * settings.login_max_fail_per_account_ip + [429]


def test_success_resets_the_counter(api, settings):
    api.signup("guardian", login_id="limit002")
    c = api.anon(ip="10.0.2.1")
    for _ in range(settings.login_max_fail_per_account_ip - 1):
        _fail(c, "limit002")
    assert c.post("/api/auth/login", json={"login_id": "limit002", "password": PASSWORD}).status_code == 200
    for _ in range(settings.login_max_fail_per_account_ip - 1):
        assert _fail(c, "limit002").status_code == 401


def test_account_wide_limit_across_many_addresses(api, settings):
    """주소를 바꿔 가며 한 계정을 계속 틀리면 계정 단위로도 막힌다."""
    api.signup("guardian", login_id="limit003")
    n = settings.login_max_fail_per_account
    for i in range(n):
        assert _fail(api.anon(ip=f"10.1.{i // 200}.{i % 200 + 1}"), "limit003").status_code == 401
    assert _fail(api.anon(ip="10.9.9.9"), "limit003").status_code == 429


def test_address_wide_limit_across_many_accounts(api, settings):
    c = api.anon(ip="10.2.0.1")
    for i in range(settings.login_max_fail_per_ip):
        assert _fail(c, f"spray{i:04d}").status_code == 401
    assert _fail(c, "spray9999").status_code == 429


def test_attempt_rows_do_not_store_raw_address(api, db):
    _fail(api.anon(ip="203.0.113.77"), "rawip001")
    row = db.execute("SELECT * FROM auth_attempts").fetchone()
    assert "203.0.113.77" not in " ".join(str(v) for v in tuple(row))
