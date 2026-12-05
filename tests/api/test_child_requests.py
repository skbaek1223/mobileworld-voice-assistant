"""아동 "먹고 싶어요" 요청(계약 11.3) — T022. 결제 쪽 접점은 test_orders.FakePay 로 흉내 낸다."""
from __future__ import annotations

import json

from app.core.db import tx
from conftest import err
from test_orders import H, add_allergy, pay  # noqa: F401  (pay 는 fixture)

MONEY_WORDS = ("amount", "price", "total", "payment", "remaining", "guardian", "payer")


def no_money(obj) -> bool:
    """아동 응답에 금액·결제·보호자 정보 칸이 없는지(T-10)."""
    text = json.dumps(obj, ensure_ascii=False)
    return not any(f'"{w}' in text for w in MONEY_WORDS)


def setup(api, band="lower_elementary"):
    fam = api.family(seniors=0, children=[band])
    kid = fam.children[0]
    api.address(kid.user_id, created_by=fam.guardian.user_id)
    rid = api.restaurant()
    return fam, kid, rid


def test_child_menus_only_allowed_and_safe(api, pay, db):
    fam, kid, rid = setup(api)
    m_ok = api.menu(rid, "주먹밥", 3000, allergens=[])
    m_unknown = api.menu(rid, "모르는 것", 3000)                  # 알레르기 정보 없음 → 아이에게는 숨김
    m_egg = api.menu(rid, "계란말이", 4000, allergens=["난류"])
    m_not = api.menu(rid, "허용 안 함", 3000, allergens=[])
    add_allergy(db, kid.user_id, "난류")
    # 보호자가 고른 것이 없으면 아무것도 보이지 않는다
    b = kid.ok("GET", "/api/child/menus")
    assert b["menus"] == [] and b["empty_message"] and b["orderable_now"] is False and b["is_test"] is True
    # 모드가 'all'(allowed_menu_ids=None)이어도 보호자가 고른 limit_allowed_menus 줄이 허용 음식이다
    with tx(db):
        db.execute("INSERT INTO limit_allowed_menus(member_user_id, menu_id, sort_order) VALUES (?,?,0)", (kid.user_id, m_ok))
    assert [m["id"] for m in kid.ok("GET", "/api/child/menus")["menus"]] == [m_ok]
    pay.allowed[kid.user_id] = {m_ok, m_unknown, m_egg}
    b = kid.ok("GET", "/api/child/menus")
    assert [m["id"] for m in b["menus"]] == [m_ok] and b["orderable_now"] is True
    assert set(b["menus"][0]) == {"id", "name", "restaurant_name", "image_url", "image_is_example"} and no_money(b)
    assert m_not
    # 보호자가 결제를 멈추면 orderable_now false + 아이 문구 열쇠
    pay.block = "payment_paused"
    b = kid.ok("GET", "/api/child/menus")
    assert b["orderable_now"] is False and b["message_key"] == "closed_time"


def test_child_request_flow(api, pay):
    fam, kid, rid = setup(api)
    mid = api.menu(rid, "주먹밥", 3000, allergens=[])
    pay.allowed[kid.user_id] = {mid}
    assert err(kid.post("/api/child/requests", json={"menu_id": mid})) == "idempotency_key_required"
    b = kid.ok("POST", "/api/child/requests", 201, json={"menu_id": mid}, headers=H("r1"))
    req = b["request"]
    assert req["status"] == "requested" and req["message_key"] == "sent" and req["is_test"] is True
    assert req["items"] == [{"menu_id": mid, "name": "주먹밥", "image_url": None}] and no_money(b)
    assert kid.ok("POST", "/api/child/requests", 201, json={"menu_id": mid}, headers=H("r1")) == b       # 멱등
    o = api.row("SELECT * FROM orders WHERE public_id = ?", (req["id"],))
    assert o["status"] == "awaiting_approval" and o["user_id"] == kid.user_id and o["payer_user_id"] == fam.guardian.user_id
    assert "approval" in pay.names()
    # 보호자는 주문으로 본다(금액 포함)
    go = fam.guardian.ok("GET", f"/api/orders/{req['id']}")["order"]
    assert go["amounts"]["items_amount"] == 3000 and go["status"] == "awaiting_approval"
    # 아이의 목록·한 건
    assert [r["id"] for r in kid.ok("GET", "/api/child/requests")["requests"]] == [req["id"]]
    assert kid.ok("GET", f"/api/child/requests/{req['id']}")["request"]["status"] == "requested"
    # 기다리는 요청이 있으면 새 요청 불가
    r = kid.post("/api/child/requests", json={"menu_id": mid}, headers=H("r2"))
    assert r.status_code == 409 and err(r) == "order_in_progress" and r.json()["error"]["message_key"] == "sent"
    # 승인 전이면 스스로 거둘 수 있다
    c = kid.ok("POST", f"/api/child/requests/{req['id']}/cancel")["request"]
    assert c["status"] == "canceled" and ("approval_cancel", o["id"], "canceled_by_child") in pay.calls
    assert err(kid.post(f"/api/child/requests/{req['id']}/cancel")) == "cannot_cancel"
    # 남의 요청은 404
    other_kid = api.add_member(fam.guardian, "child")
    assert other_kid.get(f"/api/child/requests/{req['id']}").status_code == 404


def test_child_request_after_approval_shows_ordered(api, pay, db):
    fam, kid, rid = setup(api)
    mid = api.menu(rid, "주먹밥", 3000, allergens=[])
    pay.allowed[kid.user_id] = {mid}
    req = kid.ok("POST", "/api/child/requests", 201, json={"menu_id": mid}, headers=H())["request"]
    from app.services import order_status
    oid = api.row("SELECT id FROM orders WHERE public_id = ?", (req["id"],))["id"]
    with tx(db):
        order_status.transition(db, oid, "awaiting_payment", actor_type="guardian")
    assert kid.ok("GET", f"/api/child/requests/{req['id']}")["request"]["status"] == "approved"
    with tx(db):
        order_status.transition(db, oid, "paid", actor_type="payment")
        order_status.transition(db, oid, "accepted", actor_type="merchant")
    r = kid.ok("GET", f"/api/child/requests/{req['id']}")["request"]
    assert r["status"] == "ordered" and r["order_status_label"] == "접수" and r["timeline_step"] == 0 and r["message_key"] == "approved"


def test_child_request_errors_have_message_keys(api, pay, db):
    fam, kid, rid = setup(api, band="preschool")
    mid = api.menu(rid, "주먹밥", 3000, allergens=[])
    other = api.menu(rid, "다른 것", 3000, allergens=[])
    pay.allowed[kid.user_id] = {mid}
    r = kid.post("/api/child/requests", json={"menu_id": other}, headers=H("a"))
    assert r.status_code == 409 and err(r) == "menu_not_allowed" and r.json()["error"]["message_key"] == "sold_out"
    pay.block = "limit_daily_exceeded"
    r = kid.post("/api/child/requests", json={"menu_id": mid}, headers=H("b"))
    assert err(r) == "limit_daily_exceeded" and r.json()["error"]["message_key"] == "limit"
    assert r.json()["error"]["message"] == "오늘은 여기까지예요."             # 미취학 문구
    assert api.count("order_failures", "user_id = ? AND reason_code = 'limit_daily_exceeded'", (kid.user_id,)) == 1
    pay.block = None
    with tx(db):
        db.execute("UPDATE menus SET sold_out = 1 WHERE id = ?", (mid,))
    r = kid.post("/api/child/requests", json={"menu_id": mid}, headers=H("c"))
    assert err(r) == "sold_out" and r.json()["error"]["message_key"] == "sold_out" and no_money(r.json())
    with tx(db):
        db.execute("UPDATE menus SET sold_out = 0 WHERE id = ?", (mid,))
        db.execute("UPDATE restaurants SET open_state = 'closed_today' WHERE id = ?", (rid,))
    r = kid.post("/api/child/requests", json={"menu_id": mid}, headers=H("d"))
    assert err(r) == "restaurant_closed" and r.json()["error"]["message_key"] == "closed_time"
    assert api.count("orders", "user_id = ?", (kid.user_id,)) == 0


def test_child_cannot_use_order_apis(api, pay):
    fam, kid, rid = setup(api)
    mid = api.menu(rid, "주먹밥", 3000, allergens=[])
    # D30(T036): GET /api/cart·POST /api/cart/quick·/api/orders 는 아이도 쓴다(test_child_quick_order). 담기·쿠폰·문의는 여전히 403
    for method, url in (("PUT", "/api/cart"), ("POST", "/api/cart/items"), ("GET", "/api/coupons"),
                        ("POST", "/api/inquiries")):
        r = kid.request(method, url, json={"confirm": True, "menu_id": mid}, headers=H())
        assert r.status_code == 403 and err(r) == "forbidden_role", (method, url, r.text)
    # 아이 API 는 아이만
    assert err(fam.guardian.get("/api/child/menus")) == "forbidden_role"
