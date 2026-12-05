"""결제·환불·웹훅·정리 작업 (T025, 계약 14절, 결제 설계 P07~P22). 모두 모의 PG(mock) — 실제 돈 없음."""
from __future__ import annotations

import re
import threading
from datetime import timedelta

import pytest
from conftest import err
from test_payments_helpers import H, checkout, confirm_calls, order_status, pay_row, place, res_status, setup_member

from app.core import clock as app_clock, config, jobs
from app.core.db import tx
from app.services import order_status as os_, payments, pg


def _general_order(api, db, qty=1, price=8000):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "비빔밥", price)
    o = place(api, db, u.user_id, rid, [(mid, qty)], after=False)
    return u, rid, mid, o


def _pay_general(api, db, u, o):
    b = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p1"))
    r = checkout(u, b["payment"])
    assert "result=paid" in r.headers["location"], r.headers["location"]
    return b["payment"]["id"]


def test_config_is_test(client):
    c = client.get("/api/payments/config").json()
    assert c["provider"] == "mock" and c["is_test"] is True and c["stored_method_supported"] is True and "테스트" in c["test_notice"]


def test_checkout_flow_and_idempotency_P07(api, db):
    u, rid, mid, o = _general_order(api, db)
    url = f"/api/orders/{o['public_id']}/payments"
    assert err(u.post(url)) == "idempotency_key_required"
    bodies = [u.post(url, headers=H("same")) for _ in range(10)]
    assert {r.status_code for r in bodies} == {201} and all(r.json() == bodies[0].json() for r in bodies)
    p = bodies[0].json()["payment"]
    assert p["is_test"] and p["amount"] == 10000 and p["next_action"] == "open_checkout" and p["checkout"]["kind"] == "redirect"
    assert api.count("payments", "order_id = ?", (o["id"],)) == 1
    r = u.post(url, headers=H("other"))
    assert r.status_code == 409 and err(r) == "payment_in_progress" and r.json()["error"]["payment"]["id"] == p["id"]
    page = u.get(p["checkout"]["params"]["url"]).text
    assert "밥마중 테스트 결제창 · 실제 결제가 아닙니다" in page and "card" not in page.lower() and "cvc" not in page.lower()
    r = checkout(u, p)
    assert r.status_code == 302 and r.headers["location"].startswith("/app/?payment=" + p["id"])
    got = u.ok("GET", f"/api/payments/{p['id']}")["payment"]
    assert got["status"] == "paid" and got["method_label"] == "테스트 결제수단" and got["next_action"] == "none"
    assert order_status(db, o["id"]) == "paid" and res_status(db, o["id"]) == "captured"
    assert err(u.post(url, headers=H("again"))) == "order_not_awaiting_payment"
    assert confirm_calls(db) == 1


def test_success_url_five_times_confirms_once_P08(api, db):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    r = checkout(u, p, follow_return=False)
    ret = r.headers["location"]
    barrier = threading.Barrier(5)
    out = []

    def hit():
        c = api.anon()                                        # 로그인 쿠키 없이도 DB 대조가 맞으면 승인
        barrier.wait()
        out.append(c.get(ret, follow_redirects=False).status_code)

    ts = [threading.Thread(target=hit) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == [302] * 5
    assert confirm_calls(db) == 1 and pay_row(db, o["id"])["status"] == "paid"


@pytest.mark.parametrize("field", ["amount", "orderId"])
def test_tampered_return_never_confirms_P09(api, db, field):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    loc = checkout(u, p, follow_return=False).headers["location"]
    if field == "amount":
        bad = loc.replace("amount=10000", "amount=100")
        r = u.get(bad, follow_redirects=False)
        assert "result=failed" in r.headers["location"]
        row = pay_row(db, o["id"])
        assert row["status"] == "failed" and row["failure_kind"] == "tampered"
        assert api.count("audit_log", "action = 'payment.security.return_mismatch'") == 1
    else:
        bad = re.sub(r"orderId=[^&]+", "orderId=ord_fake-1", loc)
        r = u.get(bad, follow_redirects=False)
        assert r.headers["location"] == "/?payment_result=failed" and pay_row(db, o["id"])["status"] == "pending"
    assert confirm_calls(db) == 0 and order_status(db, o["id"]) == "awaiting_payment"


def test_declined_then_new_attempt_P12(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_declined")
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert o["next"].next_action == "wait_guardian_payment"
    rows = db.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY attempt_no", (o["id"],)).fetchall()
    assert [r["status"] for r in rows] == ["failed", "pending"] and rows[0]["failure_code"] == "REJECT_CARD_PAYMENT"
    assert rows[0]["pg_order_id"] != rows[1]["pg_order_id"] and rows[0]["confirm_idem_key"] != rows[1]["confirm_idem_key"]
    assert order_status(db, o["id"]) == "awaiting_payment"
    ev = api.events(g, types=("payment.failed", "payment.requested"))
    assert {e["type"] for e in ev} == {"payment.failed", "payment.requested"}
    pv = g.ok("GET", f"/api/payments/{rows[0]['public_id']}")["payment"]
    assert pv["message_key"] == "payment.declined" and pv["failure"]["code"] == "REJECT_CARD_PAYMENT"
    assert "failure" not in s.ok("GET", f"/api/payments/{rows[0]['public_id']}")["payment"]    # PG 오류 코드는 보호자에게만
    r = checkout(g, g.ok("GET", f"/api/payments/{rows[1]['public_id']}")["payment"])           # 보호자가 결제창으로 다시
    assert "result=paid" in r.headers["location"] and order_status(db, o["id"]) == "paid"


def test_timeout_then_paid_reconciled_P10(api, db, clock):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_timeout_then_paid")
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert pay_row(db, o["id"])["status"] == "unknown" and order_status(db, o["id"]) == "awaiting_payment"
    assert s.ok("GET", f"/api/payments/{pay_row(db, o['id'])['public_id']}")["payment"]["message_key"] == "payment.checking"
    jobs.run_once("payments.reconcile", db)
    assert pay_row(db, o["id"])["status"] == "paid" and order_status(db, o["id"]) == "paid"
    assert api.count("mock_pg_payments") == 1 and api.count("payments", "order_id = ?", (o["id"],)) == 1


def test_timeout_then_failed_then_reservation_expires_P11(api, db, clock):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_timeout_then_failed")
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    jobs.run_once("payments.reconcile", db)
    rows = db.execute("SELECT status FROM payments WHERE order_id = ? ORDER BY attempt_no", (o["id"],)).fetchall()
    assert rows[0][0] == "failed" and res_status(db, o["id"]) == "held" and order_status(db, o["id"]) == "awaiting_payment"
    clock.advance(minutes=40)                                     # 결제 대기·예약 모두 지남
    jobs.run_once("payments.reconcile", db)
    jobs.run_once("payments.reconcile", db)
    assert order_status(db, o["id"]) == "payment_failed" and res_status(db, o["id"]) == "released"


def _paid_member_order(api, db, consent="mock_pm_ok", qty=1):
    fam, g, s, rid, mid = setup_member(api, consent=consent, limits_body={"daily_max": 50000})
    shop = api.merchant(restaurant_id=rid)
    o = place(api, db, s.user_id, rid, [(mid, qty)])
    assert order_status(db, o["id"]) == "paid"
    return fam, g, s, rid, mid, shop, o, pay_row(db, o["id"])


def test_full_cancel_restores_limit_P15(api, db):
    fam, g, s, rid, mid, shop, o, p = _paid_member_order(api, db)
    assert s.ok("GET", "/api/limits/me")["status"]["daily"]["used"] == 10000
    assert s.post(f"/api/payments/{p['public_id']}/cancel", json={"reason": "x"}, headers=H("c")).status_code == 403
    b = g.ok("POST", f"/api/payments/{p['public_id']}/cancel", json={"reason": "잘못 주문"}, headers=H("c"))
    assert b["payment"]["status"] == "refunded" and b["payment"]["refunds"][0]["status"] == "done" and b["payment"]["refunds"][0]["is_test"]
    assert g.ok("POST", f"/api/payments/{p['public_id']}/cancel", json={"reason": "잘못 주문"}, headers=H("c")) == b
    o2 = db.execute("SELECT status, refund_pending FROM orders WHERE id = ?", (o["id"],)).fetchone()
    assert tuple(o2) == ("canceled", 0)
    assert s.ok("GET", "/api/limits/me")["status"]["daily"]["used"] == 0          # 한도 되살아남
    assert api.events(s, types=("payment.refunded",))
    assert payments.consistency_violations(db) == {k: 0 for k in payments.consistency_violations(db)}


def test_partial_refunds_and_over_refund_P15_P16(api, db):
    fam, g, s, rid, mid, shop, o, p = _paid_member_order(api, db, qty=2)          # 18000
    url = f"/api/payments/{p['public_id']}/refunds"
    r1 = shop.ok("POST", url, 201, json={"amount": 5000, "reason": "품절 1개"}, headers=H("r1"))
    assert r1["payment"]["status"] == "partial_refunded" and r1["refund"]["amount"] == 5000
    assert shop.ok("POST", url, 201, json={"amount": 5000, "reason": "품절 1개"}, headers=H("r1")) == r1   # P16 같은 키
    assert api.count("refunds", "payment_id = ?", (p["id"],)) == 1
    r = shop.post(url, json={"amount": 14000, "reason": "더"}, headers=H("r2"))
    assert r.status_code == 409 and err(r) == "refund_exceeds_balance"
    r2 = shop.ok("POST", url, 201, json={"amount": 13000, "reason": "전부"}, headers=H("r3"))
    assert r2["payment"]["status"] == "refunded" and r2["payment"]["refunded_amount"] == 18000
    assert err(shop.post(url, json={"amount": 1, "reason": "더"}, headers=H("r4"))) == "payment_not_refundable"
    assert api.merchant().post(url, json={"amount": 1, "reason": "x"}, headers=H("r5")).status_code == 404   # 다른 가게
    assert g.post(url, json={"amount": 1, "reason": "x"}, headers=H("r6")).status_code == 403
    assert db.execute("SELECT refunded_amount FROM limit_reservations WHERE order_id = ?", (o["id"],)).fetchone()[0] == 18000
    assert payments.consistency_violations(db) == {k: 0 for k in payments.consistency_violations(db)}


def test_request_full_refund_contract(api, db):
    fam, g, s, rid, mid, shop, o, p = _paid_member_order(api, db)
    with tx(db):
        os_.transition(db, o["id"], "store_rejected", actor_type="merchant", actor_user_id=shop.user_id)
    assert db.execute("SELECT refund_pending FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == 1
    out = payments.request_full_refund(o["id"], reason="가게 거절", requested_by_user_id=None)
    assert out["status"] == "done" and out["refund_id"].startswith("rfd_")
    assert payments.request_full_refund(o["id"], reason="가게 거절", requested_by_user_id=None) == out     # 두 번 불러도 1건
    assert api.count("refunds", "payment_id = ?", (p["id"],)) == 1
    assert db.execute("SELECT refund_pending FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == 0
    assert payments.request_full_refund(999999, reason="x", requested_by_user_id=None)["status"] == "no_payment"


def test_refund_failure_keeps_refund_pending(api, db, clock):
    fam, g, s, rid, mid, shop, o, p = _paid_member_order(api, db, consent="mock_pm_refund_fail")
    with tx(db):
        os_.transition(db, o["id"], "canceled", actor_type="guardian", actor_user_id=g.user_id)
    out = payments.request_full_refund(o["id"], reason="취소", requested_by_user_id=g.user_id)
    assert out["status"] == "failed"
    assert db.execute("SELECT refund_pending FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == 1   # "환불 완료"라고 하지 않는다
    admin = api.admin()
    assert api.events(admin, types=("refund.failed",))
    assert pay_row(db, o["id"])["status"] == "paid"


def test_paid_after_order_canceled_compensates_P17(api, db):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    loc = checkout(u, p, follow_return=False).headers["location"]
    with tx(db):                                                  # 결제창에 있는 동안 주문이 취소됨
        payments.on_order_canceled(db, o["id"], by_user_id=u.user_id, reason="x")
        os_.transition(db, o["id"], "canceled", actor_type="customer", actor_user_id=u.user_id)
    assert pay_row(db, o["id"])["status"] == "canceled" and res_status(db, o["id"]) == "released"
    u.get(loc, follow_redirects=False)                            # 결제 취소됨 → 승인 호출 없음
    assert confirm_calls(db) == 0
    # 다른 경로: 승인 중(confirming)에 취소되고 PG 는 완료 → 보상 전액 취소
    u2, rid2, mid2, o2 = _general_order(api, db)
    p2 = u2.ok("POST", f"/api/orders/{o2['public_id']}/payments", 201, headers=H("p"))["payment"]
    loc2 = checkout(u2, p2, follow_return=False).headers["location"]
    key = re.search(r"paymentKey=([^&]+)", loc2).group(1)
    row = pay_row(db, o2["id"])
    with tx(db):
        db.execute("UPDATE payments SET status = 'confirming', provider_payment_key = ? WHERE id = ?", (key, row["id"]))
        payments.on_order_canceled(db, o2["id"], by_user_id=u2.user_id, reason="x")
        os_.transition(db, o2["id"], "canceled", actor_type="customer", actor_user_id=u2.user_id)
    payments._call_confirm(db, row["id"])
    assert pay_row(db, o2["id"])["status"] == "refunded" and order_status(db, o2["id"]) == "canceled"
    assert api.count("audit_log", "action = 'payment.compensation_refund'") == 1


def _webhook(api, db, prov, key, oid, status="DONE", **kw):
    headers, raw = prov.make_webhook(payment_key=key, pg_order_id=oid, status=status, **kw)
    return api.anon().post("/api/webhooks/pg/mock", content=raw, headers=headers)


def test_webhook_dedup_and_before_confirm_response_P13(api, db):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    loc = checkout(u, p, follow_return=False).headers["location"]
    key = re.search(r"paymentKey=([^&]+)", loc).group(1)
    row = pay_row(db, o["id"])
    prov = payments.provider(db)
    with tx(db):                                                  # 우리는 confirming 으로 표시했고 PG 는 승인했는데 응답이 아직 안 옴
        db.execute("UPDATE payments SET status = 'confirming', provider_payment_key = ? WHERE id = ?", (key, row["id"]))
    prov.confirm(provider_payment_key=key, pg_order_id=row["pg_order_id"], amount=row["amount"], idempotency_key=row["confirm_idem_key"])
    rs = [_webhook(api, db, prov, key, row["pg_order_id"], event_id="ev-1", retried=i) for i in range(7)]
    assert [r.status_code for r in rs] == [200] * 7 and [r.json()["duplicate"] for r in rs] == [False] + [True] * 6
    assert api.count("payment_webhook_events") == 1
    assert pay_row(db, o["id"])["status"] == "paid" and order_status(db, o["id"]) == "paid"
    payments._call_confirm(db, row["id"])                         # 늦게 온 승인 응답 → 변화 없음
    _webhook(api, db, prov, key, row["pg_order_id"], status="IN_PROGRESS", event_id="ev-0")   # 순서 뒤바뀐 옛 이벤트
    assert pay_row(db, o["id"])["status"] == "paid"
    assert api.count("order_status_history", "order_id = ? AND to_status = 'paid'", (o["id"],)) == 1
    assert api.count("audit_log", "action = 'payment.compensation_refund'") == 0


def test_webhook_signature_and_age_P14(api, db, clock):
    u, rid, mid = None, None, None
    prov = payments.provider(db)
    headers, raw = prov.make_webhook(payment_key="mockpay_x", pg_order_id="ord_x-1", status="DONE")
    c = api.anon()
    assert c.post("/api/webhooks/pg/mock", content=raw + b" ", headers=headers).status_code == 401
    bad = dict(headers)
    bad["tosspayments-webhook-signature"] = "v1:AAAA"
    assert c.post("/api/webhooks/pg/mock", content=raw, headers=bad).status_code == 401
    h2, raw2 = prov.make_webhook(payment_key="mockpay_x", pg_order_id="ord_x-1", status="DONE",
                                 sent_at=app_clock.now() - timedelta(minutes=6))
    assert c.post("/api/webhooks/pg/mock", content=raw2, headers=h2).status_code == 401
    assert c.post("/api/webhooks/pg/toss_test", content=raw, headers=headers).status_code == 404
    assert api.count("payment_webhook_events") == 0
    ok = c.post("/api/webhooks/pg/mock", content=raw, headers=headers)             # 서명 맞음 + 모르는 결제 → ignored
    assert ok.status_code == 200
    assert api.row("SELECT status, error FROM payment_webhook_events")[0] == "ignored"


def test_live_key_refused_P18(monkeypatch):
    with pytest.raises(RuntimeError):
        pg.check_env({"TOSS_SECRET_KEY": "live_sk_abc"})
    with pytest.raises(RuntimeError):
        config.load_settings({"TOSS_CLIENT_KEY": "live_ck_abc", "BM_SECRET_KEY": "x" * 40})
    assert pg.choose({"PAYMENT_PROVIDER": "toss_test"}) == "mock" and pg.fallback_reason == "toss_test_keys_missing"
    assert pg.choose({"PAYMENT_PROVIDER": "toss_test", "TOSS_CLIENT_KEY": "test_ck_1", "TOSS_SECRET_KEY": "test_sk_1"}) == "toss_test"
    pg.choose({})


def test_roles_cannot_pay_P22(api, db):
    fam, g, c, rid, mid = setup_member(api, child_band="lower_elementary")
    o = place(api, db, c.user_id, rid, [(mid, 1)])
    url = f"/api/orders/{o['public_id']}/payments"
    assert c.post(url, headers=H("x")).status_code == 403
    fam2, g2, s2, rid2, mid2 = setup_member(api)
    o2 = place(api, db, s2.user_id, rid2, [(mid2, 1)])
    assert s2.post(f"/api/orders/{o2['public_id']}/payments", headers=H("x")).status_code == 403
    assert g.post(f"/api/orders/{o2['public_id']}/payments", headers=H("x")).status_code == 404          # 다른 가족
    r = g2.post(f"/api/orders/{o2['public_id']}/payments", headers=H("x"))
    assert r.status_code == 409 and err(r) == "approval_required"


def test_no_card_numbers_or_secrets_in_db_P19_P20(api, db, settings):
    fam, g, s, rid, mid, shop, o, p = _paid_member_order(api, db)
    shop.ok("POST", f"/api/payments/{p['public_id']}/refunds", 201, json={"amount": 1000, "reason": "부분"}, headers=H("r"))
    u, rid2, mid2, o2 = _general_order(api, db)
    _pay_general(api, db, u, o2)
    text = "\n".join(str(tuple(r)) for t in ("payments", "refunds", "mock_pg_payments", "mock_pg_refunds", "payment_webhook_events",
                                              "audit_log", "events", "stored_method_consents", "api_idempotency")
                     for r in db.execute(f"SELECT * FROM {t}"))
    assert not re.search(r"(?<!\d)\d{13,19}(?!\d)", text)
    assert "test_sk" not in text and "live_" not in text and "Authorization" not in text
    cols = {r[1] for t in ("payments", "refunds", "stored_method_consents", "mock_pg_payments") for r in db.execute(f"PRAGMA table_info({t})")}
    assert not any(w in c for c in cols for w in ("card_number", "cvc", "expiry"))
    v = payments.consistency_violations(db)
    assert v == {k: 0 for k in v}, v


def test_pending_payment_expires(api, db, clock):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    clock.advance(minutes=16)
    jobs.run_once("payments.reconcile", db)
    got = u.ok("GET", f"/api/payments/{p['id']}")["payment"]
    assert got["status"] == "expired" and got["message_key"] == "payment.expired"
    assert u.post("/mockpg/authorize", data={"orderId": pay_row(db, o["id"])["pg_order_id"], "action": "approve"},
                  follow_redirects=False).headers["location"].startswith("/api/payments/return/fail")


def test_cancel_pending_payment_keeps_order(api, db):
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    b = u.ok("POST", f"/api/payments/{p['id']}/cancel", json={"reason": "다시"}, headers=H("c"))
    assert b["payment"]["status"] == "canceled" and order_status(db, o["id"]) == "awaiting_payment"
    p2 = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p2"))["payment"]
    assert p2["id"] != p["id"]
    r = u.post("/mockpg/authorize", data={"orderId": pay_row(db, o["id"])["pg_order_id"], "action": "cancel"}, follow_redirects=False)
    fail = u.get(r.headers["location"], follow_redirects=False)
    assert "result=canceled" in fail.headers["location"] and pay_row(db, o["id"])["status"] == "canceled"
    assert err(u.post(f"/api/payments/{p['id']}/cancel", json={"reason": "x"}, headers=H("c2"))) == "payment_not_cancelable"


def test_s05_return_urls_cannot_change_someone_elses_payment(api, db):
    """보안 점검 S-05: 결제 돌아오는 주소(GET, 로그인 없이 부를 수 있음)로 남의 대기 중 결제를 바꿀 수 없다."""
    u, rid, mid, o = _general_order(api, db)
    p = u.ok("POST", f"/api/orders/{o['public_id']}/payments", 201, headers=H("p"))["payment"]
    row = pay_row(db, o["id"])
    assert row["pg_order_id"] != f"{o['public_id']}-1" and len(row["pg_order_id"]) <= 64     # 짐작할 수 없는 PG 주문번호
    anon, stranger = api.anon(ip="203.0.113.9"), api.general()
    for c in (anon, stranger):
        for oid in (f"{o['public_id']}-1", row["pg_order_id"]):
            c.get(f"/api/payments/return/fail?orderId={oid}&code=USER_CANCEL", follow_redirects=False)
        c.get(f"/api/payments/return/success?paymentKey=mockpay_fake&orderId={row['pg_order_id']}&amount=1", follow_redirects=False)
    assert pay_row(db, o["id"])["status"] == "pending" and confirm_calls(db) == 0
    assert api.count("audit_log", "action = 'payment.security.return_fail_unverified'") == 2
    # 결제 책임자 본인의 브라우저(쿠키 있음)에서 온 취소는 반영된다
    r = u.get(f"/api/payments/return/fail?orderId={row['pg_order_id']}&code=USER_CANCEL", follow_redirects=False)
    assert "result=canceled" in r.headers["location"] and pay_row(db, o["id"])["status"] == "canceled"
    assert p["id"] == row["public_id"]
