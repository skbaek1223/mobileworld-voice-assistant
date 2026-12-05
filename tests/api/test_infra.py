"""기반 장치: 쓰기 트랜잭션 직렬화, 마이그레이션 실행기, 멱등키, 로그 가리기, 주기 작업, 금액 계산, 알레르기 판정."""
import logging
import threading

import pytest

from app.core import audit, db as app_db, idempotency, jobs
from app.core.db import tx
from app.core.errors import ApiError
from app.domain import money, safety


def test_wal_and_foreign_keys_are_on(db):
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA busy_timeout").fetchone()[0] >= 1000


def test_begin_immediate_serializes_check_then_write(settings, db):
    """한도 검사처럼 '읽고 → 판단하고 → 쓰는' 일을 20개 스레드가 동시에 해도 한도를 넘지 않는다(원문 8.1 의 바탕)."""
    db.execute("CREATE TABLE t_spend (amount INTEGER)")
    limit, each, n = 50000, 8000, 20
    barrier, results = threading.Barrier(n), []

    def worker():
        conn = app_db.connect(settings.db_path)
        try:
            barrier.wait()
            with tx(conn):
                used = conn.execute("SELECT coalesce(sum(amount), 0) FROM t_spend").fetchone()[0]
                if used + each > limit:
                    results.append("blocked")
                    return
                conn.execute("INSERT INTO t_spend VALUES (?)", (each,))
                results.append("ok")
        finally:
            conn.close()

    threads = [threading.Thread(target=worker) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    total = db.execute("SELECT coalesce(sum(amount), 0) FROM t_spend").fetchone()[0]
    assert results.count("ok") == limit // each == 6 and results.count("blocked") == n - 6
    assert total == 48000 <= limit


def test_tx_rolls_back_and_nests(db):
    db.execute("CREATE TABLE t_x (v INTEGER)")
    with pytest.raises(ValueError):
        with tx(db):
            db.execute("INSERT INTO t_x VALUES (1)")
            with tx(db):                      # 안쪽은 바깥 트랜잭션에 얹힌다
                db.execute("INSERT INTO t_x VALUES (2)")
            raise ValueError
    assert db.execute("SELECT count(*) FROM t_x").fetchone()[0] == 0 and not db.in_transaction


def test_migrations_apply_once_in_order_and_roll_back_on_error(tmp_path):
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE IF NOT EXISTS base_t (id INTEGER PRIMARY KEY);", encoding="utf-8")
    mig = tmp_path / "migrations"
    mig.mkdir()
    (mig / "200_payments_b.sql").write_text("ALTER TABLE base_t ADD COLUMN b TEXT; INSERT INTO base_t(b) VALUES ('from-200');", encoding="utf-8")
    (mig / "100_merchant_a.sql").write_text("ALTER TABLE base_t ADD COLUMN a TEXT;", encoding="utf-8")
    (mig / "notes.txt").write_text("무시되는 파일", encoding="utf-8")
    conn = app_db.connect(tmp_path / "m.db")
    assert app_db.migrate(conn, schema, mig) == ["000_base", "100_merchant_a", "200_payments_b"]
    assert app_db.migrate(conn, schema, mig) == []                                  # 두 번째는 할 일이 없다
    assert conn.execute("SELECT count(*) FROM base_t").fetchone()[0] == 1           # 한 번만 적용됐다
    (mig / "150_late.sql").write_text("CREATE TABLE late_t (x);", encoding="utf-8")   # 나중에 낀 번호도 적용된다
    assert app_db.migrate(conn, schema, mig) == ["150_late"]
    (mig / "300_bad.sql").write_text("CREATE TABLE half_t (x); INSERT INTO no_such_table VALUES (1);", encoding="utf-8")
    with pytest.raises(Exception):
        app_db.migrate(conn, schema, mig)
    assert conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'half_t'").fetchone()[0] == 0     # 실패한 파일은 통째로 취소
    assert [r[0] for r in conn.execute("SELECT name FROM schema_migrations ORDER BY name")] == ["000_base", "100_merchant_a", "150_late", "200_payments_b"]
    conn.close()


def test_changed_applied_migration_warns(tmp_path, caplog):
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE IF NOT EXISTS base_t (id INTEGER PRIMARY KEY);", encoding="utf-8")
    conn = app_db.connect(tmp_path / "m.db")
    app_db.migrate(conn, schema, tmp_path / "none")
    schema.write_text("CREATE TABLE IF NOT EXISTS base_t (id INTEGER PRIMARY KEY, extra TEXT);", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="bapmajung.db"):
        assert app_db.migrate(conn, schema, tmp_path / "none") == []
    assert "000_base" in caplog.text
    conn.close()


def test_real_schema_has_every_domain_table(db):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for t in ("users", "sessions", "families", "family_members", "invites", "app_settings", "addresses", "service_areas",
              "restaurants", "menus", "menu_option_groups", "menu_options", "carts", "cart_items", "orders", "order_items",
              "order_status_history", "payments", "refunds", "limit_reservations", "spending_limits", "approval_requests",
              "coupons", "reviews", "favorites", "inquiries", "events", "profile_items", "consents", "access_log", "audit_log",
              "deliveries", "recommendation_logs", "privacy_requests", "error_log", "ui_settings"):
        assert t in tables, t
    cols = {r[1] for t in ("payments", "refunds", "stored_method_consents", "users") for r in db.execute(f"PRAGMA table_info({t})")}
    assert not [c for c in cols if any(w in c for w in ("card_number", "cvc", "cvv", "expiry", "card_no"))]     # 카드 정보 칸이 없다(PR-36)


def test_schema_refuses_real_payments_and_unsafe_health_changes(api, db):
    fam = api.family(seniors=1)
    rid = api.restaurant()
    o = api.order(fam.seniors[0].user_id, rid, [(api.menu(rid, "죽", 7000), 1)])
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):                 # 실결제(is_test=0)는 넣을 수 없다
        db.execute("""INSERT INTO payments(public_id, order_id, attempt_no, provider, is_test, mode, payer_user_id, pg_order_id, amount, status,
                      order_snapshot_hash, confirm_idem_key, expires_at, created_at, updated_at)
                      VALUES ('pay_x', ?, 1, 'mock', 0, 'stored_method', ?, 'x-1', 7000, 'pending', 'h', 'k', 't', 't', 't')""", (o["id"], fam.guardian.user_id))
    with pytest.raises(sqlite3.IntegrityError):                 # 건강·알레르기 항목은 LLM 추정만으로 '확인됨'이 될 수 없다(원문 10.4)
        db.execute("""INSERT INTO profile_items(user_id, kind, key, source, confirm_status, is_sensitive, created_at, updated_at)
                      VALUES (?, 'allergy', '새우', 'llm_inferred', 'confirmed', 1, 't', 't')""", (fam.seniors[0].user_id,))
    db.execute("""INSERT INTO profile_items(user_id, kind, key, source, confirm_status, is_sensitive, created_at, updated_at)
                  VALUES (?, 'allergy', '새우', 'llm_inferred', 'pending_confirmation', 1, 't', 't')""", (fam.seniors[0].user_id,))
    with pytest.raises(sqlite3.IntegrityError):                 # 주문 합계는 항목 + 배달비 − 할인과 같아야 한다
        db.execute("UPDATE orders SET total_amount = total_amount - 1 WHERE id = ?", (o["id"],))


def test_idempotency_key(db):
    with tx(db):
        assert idempotency.begin(db, 1, "orders.create", "key-1", {"a": 1}) is None
        with pytest.raises(ApiError) as e:                      # 아직 처리 중
            idempotency.begin(db, 1, "orders.create", "key-1", {"a": 1})
        assert (e.value.status, e.value.code) == (409, "idempotency_in_progress")
        idempotency.finish(db, 1, "orders.create", "key-1", 201, {"order": {"id": "ord_x"}})
    saved = idempotency.begin(db, 1, "orders.create", "key-1", {"a": 1})
    assert (saved.status, saved.body) == (201, {"order": {"id": "ord_x"}})         # 같은 키 + 같은 내용 → 저장해 둔 응답
    with pytest.raises(ApiError) as e:
        idempotency.begin(db, 1, "orders.create", "key-1", {"a": 2})               # 같은 키 + 다른 내용
    assert (e.value.status, e.value.code) == (422, "idempotency_key_reused")
    with tx(db):
        assert idempotency.begin(db, 2, "orders.create", "key-1", {"a": 1}) is None   # 다른 사용자의 같은 키는 별개
    with pytest.raises(ApiError) as e:
        idempotency.begin(db, 1, "orders.create", "  ", {})
    assert e.value.code == "idempotency_key_required"


def test_log_masking():
    s = audit.mask_text('login password="hunter2-secret" bm_sid_senior=AbCdEf123; code: 12345678 phone 010-1234-5678 card 1234-5678-9012-3456 test_sk_abcDEF123')
    for secret in ("hunter2-secret", "AbCdEf123", "12345678", "010-1234-5678", "9012", "test_sk_abcDEF123"):
        assert secret not in s
    d = audit.mask_detail({"login_id": "demo", "password": "x", "invite_code": "12345678", "road_address": "서울", "allergies": ["새우"],
                           "reason_code": "sold_out", "nested": {"token": "t", "count": 3}})
    assert d == {"login_id": "demo", "password": "***", "invite_code": "***", "road_address": "***", "allergies": "***",
                 "reason_code": "sold_out", "nested": {"token": "***", "count": 3}}
    rec = logging.LogRecord("bapmajung", logging.INFO, "", 0, "redeem code=%s", ("87654321",), None)
    audit.MaskingFilter().filter(rec)
    assert "87654321" not in rec.getMessage()


def test_unexpected_error_is_logged_masked(app, api, db, monkeypatch):
    from app.services import auth
    def boom(*a, **k):
        raise RuntimeError("실패 password=hunter2-secret")
    monkeypatch.setattr(auth, "me", boom)
    g = api.as_user(api.user("general"))
    r = g.get("/api/me")
    assert r.status_code == 500 and r.json()["error"]["code"] == "server_error" and "hunter2" not in r.text
    row = db.execute("SELECT * FROM error_log").fetchone()
    assert (row["path"], row["status"], row["error_type"]) == ("/api/me", 500, "RuntimeError")
    assert "hunter2-secret" not in row["message"] and row["request_id"] == r.json()["error"]["request_id"]


def test_jobs_registry_runs_registered_job(db):
    ran = []
    jobs.register("test.job", 30, lambda conn: ran.append(conn.execute("SELECT 1").fetchone()[0]))
    assert "test.job" in jobs.names()
    jobs.run_once("test.job", db)
    assert ran == [1]


def test_runtime_settings_defaults_follow_decisions(db):
    from app.core import runtime_settings as rs
    assert rs.all_(db) == {"candidate_public": True, "merchant_accept_timeout_min": 5, "approval_ttl_min": 15, "payment_ttl_min": 15,
                           "week_start": 0, "cancel_after_accept": "request", "refund_restores_order_day": True}
    with tx(db):
        rs.set_(db, "merchant_accept_timeout_min", 3, None)
        rs.set_(db, "candidate_public", False, None)
    assert (rs.get(db, "merchant_accept_timeout_min"), rs.get(db, "candidate_public"), rs.get(db, "approval_ttl_min")) == (3, False, 15)
    for key, bad in (("merchant_accept_timeout_min", 0), ("merchant_accept_timeout_min", "5"), ("candidate_public", 1),
                     ("cancel_after_accept", "always"), ("no_such_setting", 1)):
        with pytest.raises(ApiError) as e:
            rs.set_(db, key, bad, None)
        assert e.value.code == "invalid_setting"
    assert "DEFAULT 'request_approval'" in db.execute("SELECT sql FROM sqlite_master WHERE name = 'spending_limits'").fetchone()[0]   # D17


def test_money_is_computed_by_server_rules():
    lines = [{"menu_id": 1, "unit_price": 8500, "options_amount": 1000, "quantity": 2, "options": [{"name": "많이"}]},
             {"menu_id": 2, "unit_price": 7000, "options_amount": 0, "quantity": 1, "options": []}]
    t = money.totals(lines, fulfillment="delivery", restaurant_fee=2000)
    assert t == {"items_amount": 26000, "delivery_fee": 2000, "discount_amount": 0, "total_amount": 28000}
    assert money.totals(lines, fulfillment="pickup", restaurant_fee=2000)["delivery_fee"] == 0
    assert money.totals(lines, fulfillment="delivery", restaurant_fee=2000, coupon={"kind": "amount", "value": 3000})["total_amount"] == 25000
    assert money.coupon_discount({"kind": "percent", "value": 10, "max_discount": 2000}, 26000, 2000) == 2000
    assert money.coupon_discount({"kind": "delivery_fee", "value": 5000}, 26000, 2000) == 2000
    assert money.coupon_discount({"kind": "amount", "value": 3000, "min_order_amount": 30000}, 26000, 2000) == 0
    assert money.meets_minimum(6999, 7000) is False and money.meets_minimum(7000, 7000) is True
    with pytest.raises(ValueError):
        money.line_amount(8000, 0, 0)
    h1 = money.snapshot_hash(user_id=1, restaurant_id=1, fulfillment="delivery", lines=lines, amounts=t)
    lines[0]["quantity"] = 3
    t2 = money.totals(lines, fulfillment="delivery", restaurant_fee=2000)
    assert h1 != money.snapshot_hash(user_id=1, restaurant_id=1, fulfillment="delivery", lines=lines, amounts=t2)   # 수량이 바뀌면 해시가 바뀐다(재승인)
    assert money.won(28000) == "28,000원"


def test_allergy_check_never_says_safe():
    assert safety.allergy_check(["새우", "달걀"], ["새우"]) == {"result": "blocked", "matched": ["새우"], "info": "declared"}
    assert safety.allergy_check([], ["새우"])["result"] == "not_listed"
    assert safety.allergy_check(None, ["새우"])["result"] == "unknown"           # 정보가 없으면 '모름'
    assert safety.allergy_check(None, [])["result"] == "unknown"
    results = {safety.allergy_check(m, u)["result"] for m in (None, [], ["새우"]) for u in ([], ["새우"])}
    assert results == {"blocked", "unknown", "not_listed"} and "safe" not in results and "ok" not in results
    assert safety.orderable_for("unknown", has_allergies=True, is_child=False) is False
    assert safety.orderable_for("unknown", has_allergies=False, is_child=True) is False     # 아동에게는 정보 없는 메뉴를 숨긴다
    assert safety.orderable_for("unknown", has_allergies=False, is_child=False) is True
    assert safety.orderable_for("blocked", has_allergies=True, is_child=False) is False
