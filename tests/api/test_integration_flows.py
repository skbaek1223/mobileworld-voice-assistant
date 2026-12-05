"""통합 흐름(T033): 가짜 모듈 없이 실제 주문·한도·승인·결제(모의 PG)·가게·테스트 배달·운영자 모듈을 HTTP 로 잇는다.

1. 어르신 주문 → 보호자 승인 → 결제(모의 PG) → 가게 접수·조리·완료 → 테스트 배달 → 도착
2. 결제 뒤 운영자 취소 → 전액 환불(결제 refunded, 한도 되살아남, refund_pending 0)
3. 동시 주문 2개가 한 사람의 한도를 다툼 → 1건만 만들어지고 예약도 1건
그 밖: 고객 취소 요청이 가게로 가는지, 주문·취소가 추천 기록에 남는지, 취소 때 진행 중 테스트 배달이 취소되는지.
"""
from __future__ import annotations

import threading

from conftest import err
from test_payments_helpers import H, checkout

from app.services import admin_orders, payments


def _senior_family(api, *, limits: dict | None = None):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    api.address(s.user_id, created_by=g.user_id)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "전복죽", 8000, allergens=[])
    if limits:
        g.ok("PUT", f"/api/family/members/{s.member_id}/limits", json=limits)
    return fam, g, s, shop, mid


def _status(api, public_id: str) -> str:
    return api.row("SELECT status FROM orders WHERE public_id = ?", (public_id,))["status"]


def _paid_general_order(api):
    u = api.general()
    api.address(u.user_id)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "김치찌개", 9000, allergens=[])
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1})
    b = u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("o1"))
    assert b["next"]["action"] == "open_checkout" and b["next"]["payment_id"]          # 결제는 주문 직후 결제 모듈이 연다
    pay = u.ok("GET", f"/api/payments/{b['next']['payment_id']}")["payment"]
    assert "result=paid" in checkout(u, pay).headers["location"]
    return u, shop, mid, b["order"]["id"], pay["id"]


# ---------------------------------------------------------------- 1. 어르신 → 보호자 승인 → 결제 → 가게 → 테스트 배달 → 도착
def test_senior_order_guardian_approval_payment_merchant_delivery(api, db):
    fam, g, s, shop, mid = _senior_family(api)
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    b = s.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("senior-1"))
    oid = b["order"]["id"]
    # 무인 결제 동의가 없는 어르신 → 보호자 결제 승인 요청(결정: 한도 없는 어르신도 payment_request)
    assert b["order"]["status"] == "awaiting_approval" and b["next"]["action"] == "wait_approval"
    apr = b["next"]["approval_id"]
    assert apr and apr.startswith("apr_")
    assert any(e["payload"].get("approval_id") == apr for e in api.events(g, types=("approval.requested",)))
    assert shop.ok("GET", f"/api/merchant/restaurants/{shop.restaurant_id}/orders")["orders"] == []     # 결제 전에는 가게에 안 보인다

    a = g.ok("POST", f"/api/approvals/{apr}/approve", headers=H("apr-1"))
    assert a["approval"]["status"] == "approved" and a["next"]["action"] == "open_checkout"
    pay = g.ok("GET", f"/api/payments/{a['next']['payment_id']}")["payment"]
    assert pay["is_test"] is True and pay["amount"] == 10000                       # 8000 + 배달비 2000
    assert "result=paid" in checkout(g, pay).headers["location"]
    assert _status(api, oid) == "paid"

    listed = shop.ok("GET", f"/api/merchant/restaurants/{shop.restaurant_id}/orders")["orders"]
    assert [o["id"] for o in listed] == [oid]
    assert shop.ok("POST", f"/api/merchant/orders/{oid}/accept", json={"prep_minutes": 15})["order"]["status"] == "accepted"
    shop.ok("POST", f"/api/merchant/orders/{oid}/start-cooking")
    assert shop.ok("POST", f"/api/merchant/orders/{oid}/ready")["order"]["status"] == "ready"
    for to in ("requested", "assigned", "picked_up", "delivered"):
        d = shop.ok("POST", f"/api/delivery/test/orders/{oid}/advance", json={"to": to})
        assert d["delivery"]["is_test"] is True
    assert d["order"]["status"] == "delivered" and _status(api, oid) == "delivered"

    o = s.ok("GET", f"/api/orders/{oid}")["order"]
    assert [h["status"] for h in o["history"]] == ["awaiting_approval", "awaiting_payment", "paid", "accepted", "cooking", "ready",
                                                   "delivering", "delivered"]
    assert o["payment"]["status"] == "paid" and o["is_test"] is True
    # 보호자·어르신 모두 진행 알림을 받았다
    assert any(e["payload"].get("status") == "delivered" for e in api.events(g, types=("order.status_changed",)))
    assert any(e["payload"].get("status") == "delivered" for e in api.events(s, types=("order.status_changed",)))
    # 주문은 추천 기록(ordered)에 남는다
    assert api.count("recommendation_feedback", "user_id = ? AND menu_id = ? AND action = 'ordered'", (s.user_id, mid)) == 1
    assert admin_orders.consistency_violations(db) == []


# ---------------------------------------------------------------- 2. 운영자 취소 → 환불
def test_admin_cancel_after_payment_refunds(api, db):
    u, shop, mid, oid, pay_id = _paid_general_order(api)
    shop.ok("POST", f"/api/merchant/orders/{oid}/accept", json={"prep_minutes": 10})
    shop.ok("POST", f"/api/merchant/orders/{oid}/start-cooking")
    shop.ok("POST", f"/api/merchant/orders/{oid}/ready")
    shop.ok("POST", f"/api/delivery/test/orders/{oid}/advance", json={"to": "assigned"})
    a = api.admin()
    r = a.post(f"/api/admin/orders/{oid}/cancel", json={"reason_code": "delivery_failed", "note": "x"}, headers=H("ac0"))
    assert (r.status_code, err(r)) == (400, "invalid_request")                    # 서버 기준 사유 코드 7개만
    body = a.ok("POST", f"/api/admin/orders/{oid}/cancel", json={"reason_code": "delivery_issue", "note": "배달 문제(테스트)"},
                headers=H("ac1"))
    assert body["order"]["status"] == "canceled"
    p = u.ok("GET", f"/api/payments/{pay_id}")["payment"]
    assert p["status"] == "refunded" and p["refunded_amount"] == p["amount"] == 11000
    row = api.row("SELECT refund_pending, cancel_reason_code FROM orders WHERE public_id = ?", (oid,))
    assert tuple(row) == (0, "delivery_issue")
    assert api.row("SELECT d.status FROM deliveries d JOIN orders o ON o.id = d.order_id WHERE o.public_id = ?", (oid,))["status"] == "canceled"
    assert api.events(u, types=("payment.refunded",))
    assert api.count("recommendation_feedback", "user_id = ? AND action = 'canceled'", (u.user_id,)) == 1
    assert admin_orders.consistency_violations(db) == []
    assert payments.consistency_violations(db) == {k: 0 for k in payments.consistency_violations(db)}


def test_admin_cancel_of_member_order_restores_limit(api, db):
    fam, g, s, shop, mid = _senior_family(api, limits={"daily_max": 30000})
    g.ok("PUT", f"/api/family/members/{s.member_id}/stored-method", json={"agree": True, "test_token": "mock_pm_ok"})
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    b = s.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("s1"))
    oid = b["order"]["id"]
    assert b["order"]["status"] == "paid"                                           # 무인 결제 동의 + 한도 안
    assert s.ok("GET", "/api/limits/me")["status"]["daily"]["used"] == 10000
    api.admin().ok("POST", f"/api/admin/orders/{oid}/cancel", json={"reason_code": "store_issue", "note": "가게 사정(테스트)"},
                   headers=H("ac"))
    assert _status(api, oid) == "canceled"
    assert s.ok("GET", "/api/limits/me")["status"]["daily"]["used"] == 0
    assert db.execute("SELECT p.status FROM payments p JOIN orders o ON o.id = p.order_id WHERE o.public_id = ?", (oid,)).fetchone()[0] == "refunded"


# ---------------------------------------------------------------- 3. 동시 주문 2개 → 한도
def test_two_concurrent_orders_share_one_limit(api, db):
    """어르신 본인과 보호자(대신 주문)가 같은 순간 주문. 하루 한도 15000원, 주문마다 10000원 → 1건만 된다."""
    fam, g, s, shop, mid = _senior_family(api, limits={"daily_max": 15000, "over_limit_action": "block"})
    g.ok("PUT", f"/api/family/members/{s.member_id}/stored-method", json={"agree": True, "test_token": "mock_pm_ok"})
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    g.ok("POST", "/api/cart/items", 201, json={"for_user_id": s.user_id, "menu_id": mid, "quantity": 1})
    start = threading.Barrier(2)
    out = {}

    def go(name, client, body):
        start.wait()
        out[name] = client.post("/api/orders", json=body, headers=H("race-" + name))

    ts = [threading.Thread(target=go, args=("senior", s, {"confirm": True})),
          threading.Thread(target=go, args=("guardian", g, {"for_user_id": s.user_id, "confirm": True}))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    codes = sorted(r.status_code for r in out.values())
    assert codes == [201, 409], {k: (v.status_code, v.text[:200]) for k, v in out.items()}
    loser = next(r for r in out.values() if r.status_code == 409)
    assert err(loser) in ("order_in_progress", "limit_daily_exceeded")
    assert api.count("orders", "user_id = ?", (s.user_id,)) == 1
    assert api.count("limit_reservations r JOIN orders o ON o.id = r.order_id", "o.user_id = ?", (s.user_id,)) == 1
    assert s.ok("GET", "/api/limits/me")["status"]["daily"]["used"] == 10000
    # 첫 주문이 끝난 뒤에도 남은 한도(5000원)로는 두 번째 10000원 주문이 막힌다
    winner = next(r for r in out.values() if r.status_code == 201).json()["order"]["id"]
    api.admin().ok("POST", f"/api/admin/orders/{winner}/cancel", json={"reason_code": "test_cleanup", "note": "정리"}, headers=H("c"))
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    assert s.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("again"))["order"]["status"] == "paid"
    s2 = api.menu(shop.restaurant_id, "비싼 정식", 14000, allergens=[])
    g.ok("POST", "/api/cart/items", 201, json={"for_user_id": s.user_id, "menu_id": s2, "quantity": 1})
    r = g.post("/api/orders", json={"for_user_id": s.user_id, "confirm": True}, headers=H("over"))
    assert r.status_code == 409 and err(r) in ("order_in_progress", "limit_daily_exceeded")
    assert admin_orders.consistency_violations(db) == []


# ---------------------------------------------------------------- 고객 취소 요청 → 가게
def test_customer_cancel_request_reaches_merchant_and_refunds_on_approve(api, db):
    u, shop, mid, oid, pay_id = _paid_general_order(api)
    shop.ok("POST", f"/api/merchant/orders/{oid}/accept", json={"prep_minutes": 10})
    b = u.ok("POST", f"/api/orders/{oid}/cancel", json={"reason_code": "changed_mind"}, headers=H("cr"))
    assert b["result"] == "cancel_requested"
    ev = api.events(shop, types=("order.cancel_requested",))
    assert len(ev) == 1 and ev[0]["payload"]["order_id"] == oid and ev[0]["notify"] is True
    shop.ok("POST", f"/api/merchant/orders/{oid}/cancel-request/approve", json={})
    assert _status(api, oid) == "canceled"
    assert u.ok("GET", f"/api/payments/{pay_id}")["payment"]["status"] == "refunded"


# ---------------------------------------------------------------- 운영자 입점 승인 → 가게 계정 연결
def test_admin_approves_application_links_staff(api, db):
    rid = api.restaurant(status="candidate")
    m = api.anon()
    b = m.ok("POST", "/api/merchant/applications", 201, json={
        "login_id": "shopowner01", "password": "test-pw-5678", "restaurant_id": rid, "business_name": "테스트 분식",
        "owner_name": "가나다", "road_address": "서울 성북구 안암동 (테스트)", "agree_terms": True, "agree_privacy": True})
    uid, app_id = b["user"]["id"], b["application"]["id"]
    assert m.get(f"/api/merchant/restaurants/{rid}").status_code in (403, 404)          # 승인 전에는 가게를 못 다룬다
    api.admin().ok("POST", f"/api/admin/merchant-applications/{app_id}/approve", json={"note": "확인"})
    row = api.row("SELECT restaurant_id, status FROM merchant_applications WHERE id = ?", (app_id,))
    assert (row["restaurant_id"], row["status"]) == (rid, "approved")
    assert api.count("restaurant_staff", "restaurant_id = ? AND user_id = ? AND staff_role = 'owner'", (rid, uid)) == 1
    assert m.ok("GET", f"/api/merchant/restaurants/{rid}")
