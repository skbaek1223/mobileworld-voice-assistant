"""서버 기본기: healthz, 서비스 정보, 오류 모양, 정적 파일, 라우터 자동 등록, CSRF, 보안 헤더."""
from conftest import err


def test_healthz_checks_db(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    b = r.json()
    assert (b["ok"], b["service"], b["db"]) == (True, "bapmajung", "ok")
    assert b["migrations"] >= 1 and b["time"].endswith("Z")
    assert r.headers["cache-control"] == "no-store"


def test_healthz_fails_when_db_broken(app, client, settings):
    import sqlite3
    conn = sqlite3.connect(settings.db_path)
    conn.execute("DROP TABLE schema_migrations")
    conn.commit()
    conn.close()
    r = client.get("/healthz")
    assert r.status_code == 500 and err(r) == "server_error"
    assert "request_id" in r.json()["error"]


def test_meta_is_public_and_says_test_mode(client):
    b = client.get("/api/meta").json()
    assert b["test_mode"] is True and "테스트" in b["test_notice"]
    assert b["invite_code_digits"] == 8 and b["poll_interval_ms"] > 0
    assert b["routers_failed"] == []
    assert not any("secret" in k or "key" in k for k in b)


def test_all_routers_registered(app):
    assert app.state.routers_failed == {}
    assert {"auth", "events", "family", "system", "ui_settings"} <= set(app.state.routers_loaded)


def test_error_shape_404_405_and_bad_json(client):
    r = client.get("/api/nothing")
    assert (r.status_code, err(r)) == (404, "not_found") and r.json()["error"]["message"]
    r = client.post("/api/me")                       # 주소는 있지만 방식이 다름
    assert (r.status_code, err(r)) == (405, "method_not_allowed")
    r = client.post("/api/auth/login", content=b"{nope", headers={"Content-Type": "application/json"})
    assert (r.status_code, err(r)) == (400, "invalid_json")
    r = client.post("/api/auth/login", json={"login_id": "abcd", "password": "x", "extra_field": 1})
    assert (r.status_code, err(r)) == (400, "invalid_request") and "extra_field" in r.json()["error"]["fields"]


def test_implemented_domains_answer_401_or_200(client, app):
    """모든 도메인이 구현됐다: 로그인 전에는 401(로그인 필요) 또는 공개 경로면 200. 가짜 404 없음."""
    assert app.state.routers_failed == {}
    for domain in ("catalog", "cart", "orders", "payments", "recommendations", "merchant", "admin",
                   "delivery", "personalization", "privacy", "limits", "approvals", "voice"):
        assert domain in app.state.routers_loaded, domain
    public = ("/api/restaurants", "/api/categories", "/api/payments/config")
    for path in public:
        assert client.get(path).status_code == 200, path
    need_login = ("/api/cart", "/api/orders", "/api/orders/active", "/api/recommendations", "/api/profile",
                  "/api/approvals", "/api/merchant/restaurants", "/api/admin/orders", "/api/consents")
    for path in need_login:
        r = client.get(path)
        assert (r.status_code, err(r)) == (401, "not_authenticated"), path
    assert client.get("/api/nothing-here").status_code == 404


def test_static_web_is_served_and_cannot_escape(client, settings):
    (settings.web_dir / "senior").mkdir(parents=True)
    (settings.web_dir / "index.html").write_text("<!doctype html><title>밥마중</title>", encoding="utf-8")
    (settings.web_dir / "senior" / "index.html").write_text("senior", encoding="utf-8")
    (settings.web_dir.parent / "secret.txt").write_text("no", encoding="utf-8")
    r = client.get("/")
    assert r.status_code == 200 and "밥마중" in r.text and "text/html" in r.headers["content-type"]
    assert client.get("/senior/").text == "senior"
    assert client.get("/nope.html").status_code == 404
    assert client.get("/../secret.txt").status_code == 404
    assert client.get("/%2e%2e/secret.txt").status_code == 404


def test_csrf_origin_check(api):
    c = api.anon()
    body = {"login_id": "nobody00", "password": "whatever-123"}
    r = c.post("/api/auth/login", json=body, headers={"Origin": "https://evil.example"})
    assert (r.status_code, err(r)) == (403, "csrf_origin")
    r = c.post("/api/auth/login", json=body, headers={"Origin": "null"})
    assert r.status_code == 403
    r = c.post("/api/auth/login", json=body, headers={"Origin": "http://testserver"})   # 같은 주소
    assert r.status_code == 401
    assert c.get("/api/meta", headers={"Origin": "https://evil.example"}).status_code == 200   # 읽기는 막지 않는다


def test_security_headers(client):
    h = client.get("/api/meta").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "SAMEORIGIN"
