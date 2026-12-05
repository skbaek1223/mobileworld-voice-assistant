"""보호자 승인 (T025, 계약 13절, D17·D18, 결제 설계 P03~P06·P22)."""
from __future__ import annotations

import threading

import pytest
from conftest import err
from test_payments_helpers import H, checkout, order_status, pay_row, place, res_status, setup_member

from app.core import jobs
from app.core.contracts import LimitBlocked
from app.core.db import tx
from app.services import approvals, payments


def _child_order(api, db, band="preschool", consent=None, limits_body=None):
    # D30(T036): 미취학 '항상 승인'이 없어졌다 → 이 파일의 승인 흐름은 보호자가 '주문마다 내 허락 받기'를 켠 아이로 본다
    limits_body = {"require_approval_each_order": True} if limits_body is None else limits_body
    fam, g, c, rid, mid = setup_member(api, child_band=band, consent=consent, limits_body=limits_body)
    o = place(api, db, c.user_id, rid, [(mid, 1)])
    return fam, g, c, rid, mid, o


def test_request_visible_to_guardian_not_child(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    assert o["approval_id"].startswith("apr_") and order_status(db, o["id"]) == "awaiting_approval"
    ev = api.events(g, types=("approval.requested",))
    assert ev and ev[0]["payload"]["approval_id"] == o["approval_id"] and ev[0]["notify"]
    lst = g.ok("GET", "/api/approvals")
    assert lst["pending_count"] == 1 and lst["approvals"][0]["reasons"] == ["child_always", "payment_request"]
    a = lst["approvals"][0]
    assert a["amount"] == 10000 and a["items"] == [{"name": "죽", "quantity": 1, "line_amount": 8000}] and a["is_test"] is True
    assert c.get(f"/api/approvals/{o['approval_id']}").status_code == 403          # 아동은 승인 내용을 볼 수 없다
    assert c.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("a")).status_code == 403   # FR-100
    assert api.guardian().get(f"/api/approvals/{o['approval_id']}").status_code == 404           # 다른 가족


def test_senior_sees_own_request_but_cannot_approve(api, db):
    fam, g, s, rid, mid = setup_member(api)
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert s.ok("GET", f"/api/approvals/{o['approval_id']}")["approval"]["status"] == "pending"
    r = s.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("a"))
    assert r.status_code == 403 and err(r) == "forbidden_role"                      # P22


def test_approve_then_checkout_pays(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    url = f"/api/approvals/{o['approval_id']}/approve"
    assert err(g.post(url)) == "idempotency_key_required"
    b = g.ok("POST", url, headers=H("k1"))
    assert b["approval"]["status"] == "approved" and b["order"]["status"] == "awaiting_payment"
    assert b["next"]["action"] == "open_checkout" and b["next"]["payment_id"].startswith("pay_")
    assert g.ok("POST", url, headers=H("k1")) == b                                  # 같은 키 → 같은 응답
    r = g.post(url, headers=H("k2"))
    assert r.status_code == 409 and err(r) == "approval_not_pending"                # 두 번째 승인
    assert api.events(c, types=("approval.resolved",))
    p = g.ok("GET", f"/api/payments/{b['next']['payment_id']}")["payment"]
    assert p["next_action"] == "open_checkout" and p["mode"] == "guardian_present"
    r = checkout(g, p)
    assert r.status_code == 302 and "result=paid" in r.headers["location"]
    assert order_status(db, o["id"]) == "paid" and res_status(db, o["id"]) == "captured"


def test_approve_with_stored_method_pays_immediately(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db, consent="mock_pm_ok")
    assert o["decision"].approval_reasons == ("child_always",)
    b = g.ok("POST", f"/api/approvals/{o['approval_id']}/approve", headers=H("k"))
    assert b["next"]["action"] == "none" and b["order"]["status"] == "paid"


def test_reject_releases_reservation(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    url = f"/api/approvals/{o['approval_id']}/reject"
    assert g.post(url, json={"reason_code": "bad"}, headers=H("r")).status_code == 400
    b = g.ok("POST", url, json={"reason_code": "already_ate"}, headers=H("r"))
    assert b["approval"]["status"] == "rejected" and b["approval"]["reject_reason_code"] == "already_ate"
    assert b["order"]["status"] == "approval_rejected" and res_status(db, o["id"]) == "released"
    assert err(g.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("x"))) == "approval_not_pending"


def test_approve_and_reject_at_once_P04(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    g2 = api.as_user(g.user_id)
    barrier = threading.Barrier(2)
    out = {}

    def go(name, client, path, body):
        barrier.wait()
        out[name] = client.post(path, json=body, headers=H("same-" + name))

    t1 = threading.Thread(target=go, args=("a", g, f"/api/approvals/{o['approval_id']}/approve", None))
    t2 = threading.Thread(target=go, args=("r", g2, f"/api/approvals/{o['approval_id']}/reject", {"reason_code": "etc"}))
    t1.start(); t2.start(); t1.join(); t2.join()
    codes = sorted(r.status_code for r in out.values())
    assert codes == [200, 409], [r.text for r in out.values()]
    st = api.row("SELECT status FROM approval_requests WHERE public_id = ?", (o["approval_id"],))[0]
    assert st in ("approved", "rejected")
    assert order_status(db, o["id"]) == ("awaiting_payment" if st == "approved" else "approval_rejected")
    assert api.count("order_status_history", "order_id = ? AND from_status = 'awaiting_approval'", (o["id"],)) == 1


def test_double_approve_threads_once(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    clients = [g] + [api.as_user(g.user_id) for _ in range(4)]
    barrier = threading.Barrier(len(clients))
    res = []

    def go(i, cl):
        barrier.wait()
        res.append(cl.post(f"/api/approvals/{o['approval_id']}/approve", headers=H(f"k{i}")).status_code)

    ts = [threading.Thread(target=go, args=(i, cl)) for i, cl in enumerate(clients)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert res.count(200) == 1 and res.count(409) == 4
    assert api.count("payments", "order_id = ?", (o["id"],)) == 1


def test_expired_approval_P06(api, db, clock):
    fam, g, c, rid, mid, o = _child_order(api, db)
    clock.advance(minutes=16)                                  # D18 유효 15분
    r = g.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("k"))
    assert r.status_code == 409 and err(r) == "approval_expired"
    assert order_status(db, o["id"]) == "approval_expired" and res_status(db, o["id"]) == "released"
    assert err(g.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("k2"))) == "approval_expired"


def test_expiry_job(api, db, clock):
    fam, g, c, rid, mid, o = _child_order(api, db)
    clock.advance(minutes=20)
    jobs.run_once("approvals.expire", db)
    assert order_status(db, o["id"]) == "approval_expired" and res_status(db, o["id"]) == "released"
    assert api.events(c, types=("approval.expired",))


def test_superseded_when_order_changes_P05(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    with tx(db):                                               # 결제 전에 주문 내용이 바뀐 상황
        db.execute("UPDATE orders SET snapshot_hash = 'changed' WHERE id = ?", (o["id"],))
    r = g.post(f"/api/approvals/{o['approval_id']}/approve", headers=H("k"))
    assert r.status_code == 409 and err(r) == "approval_superseded"
    assert api.count("payments", "order_id = ?", (o["id"],)) == 0                 # 재승인 전 결제 불가


def test_pending_approval_holds_limit_P03(api, db):
    fam, g, c, rid, mid = setup_member(api, child_band="preschool", limits_body={"daily_max": 15000, "over_limit_action": "block"})
    place(api, db, c.user_id, rid, [(mid, 1)])               # 승인 대기 중에도 10000 예약
    with pytest.raises(LimitBlocked) as e:
        place(api, db, c.user_id, rid, [(mid, 1)])
    assert e.value.code == "limit_daily_exceeded"


def test_cancel_for_order_and_on_order_canceled(api, db):
    fam, g, c, rid, mid, o = _child_order(api, db)
    from app.services import order_status as os_
    with tx(db):
        approvals.cancel_for_order(db, o["id"], reason="customer_cancel")
        payments.on_order_canceled(db, o["id"], by_user_id=g.user_id, reason="customer_cancel")
        os_.transition(db, o["id"], "canceled", actor_type="guardian", actor_user_id=g.user_id)
    assert api.row("SELECT status FROM approval_requests WHERE public_id = ?", (o["approval_id"],))[0] == "canceled"
    assert res_status(db, o["id"]) == "released"
    assert g.ok("GET", "/api/approvals")["pending_count"] == 0
    assert pay_row(db, o["id"]) is None
    assert len(g.ok("GET", "/api/approvals?status=all")["approvals"]) == 1
