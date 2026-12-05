"""음식점 관리자(계약 12절) 테스트 — merchant-system-engineer (T024).

입점 신청 → (운영자 승인: 19절 담당이 만드는 중이라 DB 로 직접 흉내) → 가게 정보·영업시간 → 메뉴·옵션·품절 → 주문 접수·조리·완료,
거절·취소·취소 요청·미접수 자동 취소(D22), 판매·정산(테스트 결제 기준), 문의·리뷰 답글, 다른 가게 404.
"""
from __future__ import annotations

import json

from app.core import clock as app_clock, jobs
from app.core.db import tx
from conftest import PASSWORD, err


def _approve_application(api, application_id: int) -> int:
    """운영자 승인(19절, backend-engineer 구현 예정)을 DB 로 흉내: 가게를 만들고 신청자를 연결, partner·승인으로."""
    a = api.row("SELECT * FROM merchant_applications WHERE id = ?", (application_id,))
    rid = api.restaurant(status="partner", name=a["business_name"], open_all_day=False)
    now = app_clock.now_iso()
    with tx(api.conn):
        api.conn.execute("UPDATE merchant_applications SET status = 'approved', restaurant_id = ?, updated_at = ? WHERE id = ?",
                         (rid, now, application_id))
        api.conn.execute("INSERT INTO restaurant_staff(restaurant_id, user_id, staff_role, created_at) VALUES (?,?, 'owner', ?)",
                         (rid, a["applicant_user_id"], now))
    return rid


def _apply_body(**kw):
    b = {"login_id": "shop0001", "password": PASSWORD, "owner_name": "홍사장", "business_name": "테스트 죽집",
         "road_address": "서울 성북구 안암로 1 (테스트)", "phone": "02-000-0000", "category": "죽", "agree_terms": True, "agree_privacy": True}
    b.update(kw)
    return b


def _paid_order(api, shop, menu_id=None, *, fulfillment="delivery", qty=1):
    fam = api.family(seniors=1)
    mid = menu_id or api.menu(shop.restaurant_id, "김치찌개", 8000, allergens=["대두"])
    o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, qty)], status="paid", fulfillment=fulfillment)
    return fam, o


# ============================================================ 입점 → 메뉴 → 주문 접수 (전체 흐름)
def test_onboarding_menu_order_flow(api, client):
    # 1) 입점 신청 = 계정 생성 + 신청서. 응답은 Me + application, 쿠키로 바로 로그인 상태
    body = client.ok("POST", "/api/merchant/applications", 201, json=_apply_body())
    assert body["user"]["role"] == "merchant" and body["user"]["home_path"] == "/merchant/"
    assert body["application"]["status"] == "submitted" and body["test_mode"] is True
    assert client.ok("GET", "/api/merchant/applications/mine")["applications"][0]["business_name"] == "테스트 죽집"
    assert client.ok("GET", "/api/merchant/restaurants")["restaurants"] == []           # 승인 전에는 가게가 없다
    admin_ev = api.events(api.admin(), types=("merchant.application_updated",))
    assert admin_ev and admin_ev[0]["payload"]["status"] == "submitted"

    # 2) 운영자 승인(흉내) 뒤 가게 정보·영업시간
    rid = _approve_application(api, body["application"]["id"])
    shops = client.ok("GET", "/api/merchant/restaurants")["restaurants"]
    assert [s["id"] for s in shops] == [rid]
    r = client.ok("GET", f"/api/merchant/restaurants/{rid}")["restaurant"]
    assert r["orderable"] is False and r["not_orderable_reason"] == "hours_unknown"     # 영업시간이 없으면 주문 불가
    r = client.ok("PATCH", f"/api/merchant/restaurants/{rid}", json={"description": "부드러운 죽", "min_order_amount": 8000,
                                                                     "delivery_fee": 1500, "prep_minutes_default": 15})["restaurant"]
    assert (r["description"], r["min_order_amount"], r["delivery_fee"], r["prep_minutes_default"]) == ("부드러운 죽", 8000, 1500, 15)
    r = client.ok("PUT", f"/api/merchant/restaurants/{rid}/hours",
                  json={"hours": [{"weekday": d, "open_time": "00:00", "close_time": "24:00"} for d in range(7)]})["restaurant"]
    assert r["orderable"] is True and r["open_now"] is True and len(r["hours"]) == 7

    # 3) 메뉴: 알레르기 정보 없음(null) / 옵션 / 품절
    m = client.ok("POST", f"/api/merchant/restaurants/{rid}/menus", 201, json={
        "name": "전복죽", "price": 12000, "category_name": "죽", "tags": ["부드러운음식"],
        "option_groups": [{"name": "양", "min_select": 1, "max_select": 1, "options": [{"name": "보통"}, {"name": "많이", "price_delta": 2000}]}]})["menu"]
    assert m["allergens"] is None and m["allergen_status"] == "unknown"             # 정보가 없으면 "정보 없음"
    assert m["category"]["name"] == "죽" and m["option_groups"][0]["options"][1]["price_delta"] == 2000 and m["orderable"] is True
    m2 = client.ok("POST", f"/api/merchant/restaurants/{rid}/menus", 201, json={"name": "흰죽", "price": 7000, "allergens": []})["menu"]
    assert m2["allergens"] == [] and m2["allergen_status"] == "declared"
    m = client.ok("PATCH", f"/api/merchant/menus/{m['id']}", json={"price": 13000, "allergens": ["조개류"]})["menu"]
    assert m["price"] == 13000 and m["allergens"] == ["조개류"] and m["allergen_status"] == "declared"
    m2 = client.ok("PUT", f"/api/merchant/menus/{m2['id']}/sold-out", json={"sold_out": True})["menu"]
    assert m2["sold_out"] is True and m2["orderable"] is False and m2["not_orderable_reason"] == "sold_out"
    listed = client.ok("GET", f"/api/merchant/restaurants/{rid}/menus")
    assert {x["name"] for x in listed["menus"]} == {"전복죽", "흰죽"} and listed["menu_categories"][0]["name"] == "죽"
    assert any(e["type"] == "menu.changed" for e in api.events(client))

    # 4) 신규 주문 → 가게가 이벤트로 받는다 → 목록 → 접수(예상 조리 시간) → 조리 → 완료 → 배달 → 도착
    client.user_id = body["user"]["id"]
    last = client.ok("GET", "/api/events")["last_id"]
    fam = api.family(seniors=1)
    o = api.order(fam.seniors[0].user_id, rid, [(m["id"], 1)], status="paid")
    ev = api.events(client, after=last, types=("order.status_changed",))
    assert ev and ev[0]["payload"]["status"] == "paid" and ev[0]["notify"] is True
    lst = client.ok("GET", f"/api/merchant/restaurants/{rid}/orders?status=new")
    assert lst["counts"] == {"new": 1, "in_progress": 0} and lst["orders"][0]["id"] == o["public_id"]
    mo = lst["orders"][0]
    assert mo["customer_label"] == "어르신 고객" and mo["accept_deadline_at"] and mo["is_test"] is True
    assert "user" not in mo and "payment" not in mo and "placed_by" not in mo          # 이름·결제 정보 없음

    g_last = fam.guardian.ok("GET", "/api/events")["last_id"]
    od = client.ok("POST", f"/api/merchant/orders/{o['public_id']}/accept", json={"prep_minutes": 20})["order"]
    assert od["status"] == "accepted" and od["est_prep_minutes"] == 20 and od["est_ready_at"]
    g_ev = api.events(fam.guardian, after=g_last, types=("order.status_changed",))
    assert g_ev and g_ev[-1]["payload"]["status"] == "accepted"                        # 보호자 화면에 반영
    assert err(client.post(f"/api/merchant/orders/{o['public_id']}/ready")) == "invalid_transition"   # 순서 건너뛰기 409
    for path, st in (("start-cooking", "cooking"), ("ready", "ready"), ("dispatch", "delivering"), ("complete", "delivered")):
        assert client.ok("POST", f"/api/merchant/orders/{o['public_id']}/{path}")["order"]["status"] == st
    full = client.ok("GET", f"/api/merchant/orders/{o['public_id']}")["order"]
    assert [h["status"] for h in full["history"]] == ["paid", "accepted", "cooking", "ready", "delivering", "delivered"]
    assert all(h["actor_type"] == "merchant" for h in full["history"][1:])
    done = client.ok("GET", f"/api/merchant/restaurants/{rid}/orders?status=done")
    assert [x["id"] for x in done["orders"]] == [o["public_id"]]

    # 5) 메뉴 삭제: 목록에서 빠지고 주문 기록은 남는다
    assert client.ok("DELETE", f"/api/merchant/menus/{m['id']}") == {"ok": True}
    assert m["id"] not in [x["id"] for x in client.ok("GET", f"/api/merchant/restaurants/{rid}/menus")["menus"]]
    assert client.ok("GET", f"/api/merchant/orders/{o['public_id']}")["order"]["items"][0]["name"] == "전복죽"


# ============================================================ 입점 신청 검사
def test_application_validation_and_duplicates(api):
    c = api.anon()
    r = c.post("/api/merchant/applications", json=_apply_body(login_id="AB", business_name="", agree_terms=False))
    assert r.status_code == 400 and err(r) == "invalid_application"
    assert {"login_id", "business_name", "agree"} <= set(r.json()["error"]["fields"])
    assert c.post("/api/merchant/applications", json={**_apply_body(), "role": "admin"}).status_code == 400   # 모르는 칸(역할) 거부

    cand = api.restaurant(status="candidate")
    api.anon().ok("POST", "/api/merchant/applications", 201, json=_apply_body(login_id="shopa001", restaurant_id=cand))
    r = api.anon().post("/api/merchant/applications", json=_apply_body(login_id="shopb001", restaurant_id=cand))
    assert r.status_code == 409 and err(r) == "already_applied"
    r = api.anon().post("/api/merchant/applications", json=_apply_body(login_id="shopa001", business_name="다른 가게"))
    assert r.status_code == 400 and "login_id" in r.json()["error"]["fields"]          # 아이디 중복
    demo = api.restaurant(status="demo")
    r = api.anon().post("/api/merchant/applications", json=_apply_body(login_id="shopc001", restaurant_id=demo))
    assert r.status_code == 400 and "restaurant_id" in r.json()["error"]["fields"]     # candidate 가 아닌 가게
    # 신청만으로는 candidate 가게를 다룰 수 없다(운영자 승인 전 연결 없음)
    app_user = api.row("SELECT applicant_user_id FROM merchant_applications WHERE restaurant_id = ?", (cand,))[0]
    shop = api.as_user(app_user)
    assert shop.get(f"/api/merchant/restaurants/{cand}").status_code == 404
    assert api.row("SELECT status FROM restaurants WHERE id = ?", (cand,))[0] == "candidate"


# ============================================================ 권한: 역할·다른 가게
def test_role_and_other_restaurant_404(api):
    a, b = api.merchant(), api.merchant()
    mid_b = api.menu(b.restaurant_id, "남의 메뉴", 5000)
    _fam, o_b = _paid_order(api, b, mid_b)
    for method, url, kw in (("GET", f"/api/merchant/restaurants/{b.restaurant_id}", {}),
                            ("PATCH", f"/api/merchant/restaurants/{b.restaurant_id}", {"json": {"name": "x"}}),
                            ("GET", f"/api/merchant/restaurants/{b.restaurant_id}/menus", {}),
                            ("GET", f"/api/merchant/restaurants/{b.restaurant_id}/orders", {}),
                            ("GET", f"/api/merchant/restaurants/{b.restaurant_id}/sales", {}),
                            ("PATCH", f"/api/merchant/menus/{mid_b}", {"json": {"price": 1}}),
                            ("PUT", f"/api/merchant/menus/{mid_b}/sold-out", {"json": {"sold_out": True}}),
                            ("DELETE", f"/api/merchant/menus/{mid_b}", {}),
                            ("GET", f"/api/merchant/orders/{o_b['public_id']}", {}),
                            ("POST", f"/api/merchant/orders/{o_b['public_id']}/accept", {"json": {"prep_minutes": 10}})):
        r = a.request(method, url, **kw)
        assert r.status_code == 404 and err(r) == "not_found", (method, url, r.text)
    assert api.row("SELECT status FROM orders WHERE id = ?", (o_b["id"],))[0] == "paid"
    g = api.guardian()
    assert err(g.get(f"/api/merchant/restaurants/{b.restaurant_id}/orders")) == "forbidden_role"
    assert err(g.post(f"/api/merchant/orders/{o_b['public_id']}/accept", json={"prep_minutes": 5})) == "forbidden_role"
    assert api.anon().get("/api/merchant/restaurants").status_code == 401


def test_unpaid_orders_are_not_visible(api):
    shop = api.merchant()
    fam = api.family(seniors=1)
    mid = api.menu(shop.restaurant_id, "비빔밥", 9000)
    o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="awaiting_payment")
    assert shop.get(f"/api/merchant/orders/{o['public_id']}").status_code == 404
    assert shop.ok("GET", f"/api/merchant/restaurants/{shop.restaurant_id}/orders?status=all")["orders"] == []


# ============================================================ 거절·취소·취소 요청
def test_reject_sets_refund_pending(api):
    shop = api.merchant()
    fam, o = _paid_order(api, shop)
    assert err(shop.post(f"/api/merchant/orders/{o['public_id']}/reject", json={"reason_code": "bad"})) == "invalid_request"
    od = shop.ok("POST", f"/api/merchant/orders/{o['public_id']}/reject", json={"reason_code": "too_busy", "note": "주문이 많아요"})["order"]
    assert od["status"] == "store_rejected" and od["refund_pending"] is True and od["next_actions"] == []
    ev = api.events(fam.seniors[0], types=("order.status_changed",))
    assert ev[-1]["payload"]["status"] == "store_rejected"
    assert err(shop.post(f"/api/merchant/orders/{o['public_id']}/accept", json={"prep_minutes": 5})) == "invalid_transition"


def test_prep_minutes_validation(api):
    shop = api.merchant()
    _fam, o = _paid_order(api, shop)
    for v in (0, 181):
        r = shop.post(f"/api/merchant/orders/{o['public_id']}/accept", json={"prep_minutes": v})
        assert r.status_code == 400 and err(r) == "invalid_prep_minutes"
    assert err(shop.post(f"/api/merchant/orders/{o['public_id']}/accept", json={})) == "invalid_prep_minutes"   # 가게 기본값도 없음
    shop.ok("PATCH", f"/api/merchant/restaurants/{shop.restaurant_id}", json={"prep_minutes_default": 25})
    assert shop.ok("POST", f"/api/merchant/orders/{o['public_id']}/accept", json={})["order"]["est_prep_minutes"] == 25


def test_pickup_complete_and_no_dispatch(api):
    shop = api.merchant()
    _fam, o = _paid_order(api, shop, fulfillment="pickup")
    oid = o["public_id"]
    shop.ok("POST", f"/api/merchant/orders/{oid}/accept", json={"prep_minutes": 10})
    shop.ok("POST", f"/api/merchant/orders/{oid}/start-cooking")
    od = shop.ok("POST", f"/api/merchant/orders/{oid}/ready")["order"]
    assert od["next_actions"][0] == "complete" and od["address_text"] is None
    assert err(shop.post(f"/api/merchant/orders/{oid}/dispatch")) == "invalid_transition"
    assert shop.ok("POST", f"/api/merchant/orders/{oid}/complete")["order"]["status"] == "picked_up"


def test_merchant_cancel_after_cooking(api):
    shop = api.merchant()
    _fam, o = _paid_order(api, shop)
    oid = o["public_id"]
    assert err(shop.post(f"/api/merchant/orders/{oid}/cancel", json={"reason_code": "etc"})) == "invalid_transition"   # 접수 전은 거절로
    shop.ok("POST", f"/api/merchant/orders/{oid}/accept", json={"prep_minutes": 10})
    shop.ok("POST", f"/api/merchant/orders/{oid}/start-cooking")
    od = shop.ok("POST", f"/api/merchant/orders/{oid}/cancel", json={"reason_code": "sold_out"})["order"]
    assert od["status"] == "canceled" and od["refund_pending"] is True and od["cancel"]["reason_code"] == "sold_out"


def _pending_cancel_request(api, order_id: int, user_id: int):
    """고객의 취소 요청(11.2, backend-engineer 구현 예정)을 DB 로 흉내."""
    with tx(api.conn):
        api.conn.execute("""UPDATE orders SET cancel_request_status = 'pending', cancel_requested_at = ?, cancel_requested_by_user_id = ?,
                            cancel_request_reason = '잘못 주문했어요' WHERE id = ?""", (app_clock.now_iso(), user_id, order_id))


def test_cancel_request_approve_and_reject(api):
    shop = api.merchant()
    fam, o1 = _paid_order(api, shop)
    senior = fam.seniors[0]
    mid = api.menu(shop.restaurant_id, "된장찌개", 7000)
    o2 = api.order(senior.user_id, shop.restaurant_id, [(mid, 1)], status="paid")
    for o in (o1, o2):
        shop.ok("POST", f"/api/merchant/orders/{o['public_id']}/accept", json={"prep_minutes": 10})
    assert err(shop.post(f"/api/merchant/orders/{o1['public_id']}/cancel-request/approve")) == "no_cancel_request"

    _pending_cancel_request(api, o1["id"], senior.user_id)
    _pending_cancel_request(api, o2["id"], senior.user_id)
    od = shop.ok("GET", f"/api/merchant/orders/{o1['public_id']}")["order"]
    assert od["cancel_request"]["status"] == "pending" and "approve_cancel_request" in od["next_actions"]
    od = shop.ok("POST", f"/api/merchant/orders/{o1['public_id']}/cancel-request/approve", json={})["order"]
    assert od["status"] == "canceled" and od["cancel_request"]["status"] == "approved" and od["refund_pending"] is True
    od = shop.ok("POST", f"/api/merchant/orders/{o2['public_id']}/cancel-request/reject")["order"]
    assert od["status"] == "accepted" and od["cancel_request"]["status"] == "rejected"
    res = [e["payload"]["status"] for e in api.events(fam.guardian, types=("order.cancel_request_resolved",))]
    assert sorted(res) == ["approved", "rejected"]                                     # 보호자에게 결과 알림


# ============================================================ 미접수 자동 취소(D22)
def test_auto_cancel_unaccepted_after_timeout(api, db, clock):
    assert "merchant.accept_timeout" in jobs.names()
    shop = api.merchant()
    fam, o = _paid_order(api, shop)
    _fam2, o_acc = _paid_order(api, shop)
    shop.ok("POST", f"/api/merchant/orders/{o_acc['public_id']}/accept", json={"prep_minutes": 10})
    clock.advance(minutes=4)
    jobs.run_once("merchant.accept_timeout", db)
    assert api.row("SELECT status FROM orders WHERE id = ?", (o["id"],))[0] == "paid"
    clock.advance(minutes=1, seconds=1)
    jobs.run_once("merchant.accept_timeout", db)
    row = api.row("SELECT status, cancel_reason_code, refund_pending FROM orders WHERE id = ?", (o["id"],))
    assert tuple(row) == ("canceled", "merchant_no_response", 1)
    assert api.row("SELECT status FROM orders WHERE id = ?", (o_acc["id"],))[0] == "accepted"       # 접수한 주문은 그대로
    h = api.row("SELECT actor_type FROM order_status_history WHERE order_id = ? ORDER BY id DESC", (o["id"],))
    assert h[0] == "system"
    assert api.events(fam.seniors[0], types=("order.status_changed",))[-1]["payload"]["status"] == "canceled"


def test_auto_cancel_uses_runtime_setting(api, db, clock):
    api.setting("merchant_accept_timeout_min", 1)
    shop = api.merchant()
    _fam, o = _paid_order(api, shop)
    od = shop.ok("GET", f"/api/merchant/orders/{o['public_id']}")["order"]
    assert od["accept_deadline_at"] > od["created_at"]
    clock.advance(seconds=61)
    jobs.run_once("merchant.accept_timeout", db)
    assert api.row("SELECT status FROM orders WHERE id = ?", (o["id"],))[0] == "canceled"


# ============================================================ 영업 상태·영업시간·데모 자동 진행
def test_open_state_and_hours(api, clock):
    shop = api.merchant(status="partner", open_all_day=False)
    rid = shop.restaurant_id
    bad = shop.put(f"/api/merchant/restaurants/{rid}/hours", json={"hours": [{"weekday": 0, "open_time": "25:00", "close_time": "10:00"}]})
    assert bad.status_code == 400 and err(bad) == "invalid_hours"
    bad = shop.put(f"/api/merchant/restaurants/{rid}/hours", json={"hours": [{"weekday": 0, "open_time": "09:00", "close_time": "21:00"},
                                                                         {"weekday": 0, "closed": True}]})
    assert err(bad) == "invalid_hours"
    hours = [{"weekday": d, "open_time": "10:00", "close_time": "21:00", "break_start": "15:00", "break_end": "17:00"} for d in range(6)]
    hours.append({"weekday": 6, "closed": True})
    shop.ok("PUT", f"/api/merchant/restaurants/{rid}/hours", json={"hours": hours})
    def at(*t):                                 # 시계를 옮기고 새로 로그인(음식점 세션은 12시간)
        clock.set_kst(*t)
        return api.as_user(shop.user_id)

    def get(*t):
        return at(*t).ok("GET", f"/api/merchant/restaurants/{rid}")["restaurant"]

    assert get(2026, 12, 7, 12, 0)["orderable"] is True                       # 월요일 낮
    r = get(2026, 12, 7, 16, 0)                                                # 쉬는 시간
    assert (r["orderable"], r["not_orderable_reason"]) == (False, "closed")
    assert get(2026, 12, 13, 12, 0)["open_now"] is False                       # 일요일(쉬는 날)
    shop = at(2026, 12, 7, 12, 0)
    r = shop.ok("PUT", f"/api/merchant/restaurants/{rid}/open-state", json={"open_state": "paused"})["restaurant"]
    assert (r["orderable"], r["not_orderable_reason"], r["open_state"]) == (False, "paused", "paused")
    assert shop.put(f"/api/merchant/restaurants/{rid}/open-state", json={"open_state": "x"}).status_code == 400
    assert shop.ok("PUT", f"/api/merchant/restaurants/{rid}/open-state", json={"open_state": "auto"})["restaurant"]["orderable"] is True
    # 새벽까지 여는 가게(닫는 시각이 여는 시각보다 이르면 다음 날 새벽까지)
    shop.ok("PUT", f"/api/merchant/restaurants/{rid}/hours", json={"hours": [{"weekday": 0, "open_time": "18:00", "close_time": "02:00"}]})
    assert get(2026, 12, 8, 1, 0)["open_now"] is True                          # 화요일 새벽 1시 = 월요일 영업
    assert get(2026, 12, 8, 3, 0)["open_now"] is False


def test_demo_auto_progress_only_demo(api):
    partner = api.merchant(status="partner")
    r = partner.put(f"/api/merchant/restaurants/{partner.restaurant_id}/demo-auto-progress", json={"enabled": True})
    assert r.status_code == 409 and err(r) == "not_demo_restaurant"
    demo = api.merchant()
    r = demo.ok("PUT", f"/api/merchant/restaurants/{demo.restaurant_id}/demo-auto-progress", json={"enabled": True})["restaurant"]
    assert r["demo_auto_progress"] is True and r["is_demo"] is True and r["status_label"] == "데모 가게"


def test_option_groups_replace_and_validation(api):
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "정식", 9000, options=[("밥 양", [("보통", 0), ("많이", 1000)])])
    m = shop.ok("PUT", f"/api/merchant/menus/{mid}/option-groups", json={"option_groups": [
        {"name": "맵기", "min_select": 1, "max_select": 1, "options": [{"name": "순한맛"}, {"name": "보통맛"}]},
        {"name": "추가", "min_select": 0, "max_select": 2, "options": [{"name": "계란", "price_delta": 500}, {"name": "김", "price_delta": 300}]}]})["menu"]
    assert [g["name"] for g in m["option_groups"]] == ["맵기", "추가"]
    assert api.count("menu_option_groups", "menu_id = ?", (mid,)) == 2
    r = shop.put(f"/api/merchant/menus/{mid}/option-groups", json={"option_groups": [{"name": "x", "min_select": 3, "max_select": 1, "options": [{"name": "a"}]}]})
    assert r.status_code == 400 and err(r) == "invalid_menu"
    r = shop.post(f"/api/merchant/restaurants/{shop.restaurant_id}/menus", json={"name": "가격 이상", "price": -1})
    assert r.status_code == 400 and err(r) == "invalid_menu"
    assert shop.ok("PUT", f"/api/merchant/menus/{mid}/option-groups", json={"option_groups": []})["menu"]["option_groups"] == []


# ============================================================ 판매·정산
def test_sales_and_settlements(api):
    shop = api.merchant(delivery_fee=2000)
    rid = shop.restaurant_id
    m1, m2 = api.menu(rid, "김밥", 4000), api.menu(rid, "라면", 5000)
    fam = api.family(seniors=1)
    uid = fam.seniors[0].user_id
    o1 = api.order(uid, rid, [(m1, 2)], status="paid")          # 8000 + 2000
    o2 = api.order(uid, rid, [(m2, 1)], status="paid")          # 5000 + 2000 → 거절(환불)
    api.order(uid, rid, [(m2, 3)], status="awaiting_payment")   # 결제 전 → 집계에 없음
    shop.ok("POST", f"/api/merchant/orders/{o1['public_id']}/accept", json={"prep_minutes": 5})
    shop.ok("POST", f"/api/merchant/orders/{o2['public_id']}/reject", json={"reason_code": "sold_out"})
    s = shop.ok("GET", f"/api/merchant/restaurants/{rid}/sales?from=2026-12-01&to=2026-12-31")
    assert s["summary"] == {"order_count": 2, "gross_amount": 17000, "refund_amount": 7000, "net_amount": 10000}
    assert s["is_test"] is True and s["rows"][0]["date"] == "2026-12-04"
    s = shop.ok("GET", f"/api/merchant/restaurants/{rid}/sales?group=menu")
    assert s["rows"] == [{"menu_id": m1, "name": "김밥", "quantity": 2, "amount": 8000}]
    assert shop.ok("GET", f"/api/merchant/restaurants/{rid}/sales?from=2026-12-05")["summary"]["order_count"] == 0
    assert err(shop.get(f"/api/merchant/restaurants/{rid}/sales?from=12/01")) == "invalid_request"
    st = shop.ok("GET", f"/api/merchant/restaurants/{rid}/settlements?month=2026-12")
    assert st["settlements"][0]["period_start"] == "2026-12-01" and st["settlements"][-1]["period_end"] == "2026-12-31"
    assert all(x["fee_amount"] is None and x["is_test"] for x in st["settlements"])
    week = [x for x in st["settlements"] if x["period_start"] <= "2026-12-04" <= x["period_end"]][0]
    assert (week["gross_amount"], week["refund_amount"], week["net_amount"]) == (17000, 7000, 10000)
    assert "수수료" in st["note"] and "테스트" in st["note"]
    assert shop.get(f"/api/merchant/restaurants/{rid}/settlements?month=2026-13").status_code == 400


# ============================================================ 문의·리뷰
def test_inquiry_reply_and_review_reply(api):
    shop, other = api.merchant(), api.merchant()
    g = api.guardian()
    now = app_clock.now_iso()
    with tx(api.conn):
        q = api.conn.execute("""INSERT INTO inquiries(user_id, target, restaurant_id, category, title, status, created_at, updated_at)
                                VALUES (?, 'restaurant', ?, 'order', '언제 와요?', 'open', ?, ?)""", (g.user_id, shop.restaurant_id, now, now)).lastrowid
        api.conn.execute("INSERT INTO inquiry_messages(inquiry_id, author_user_id, author_role, body, created_at) VALUES (?,?, 'guardian', '배달이 늦어요', ?)",
                         (q, g.user_id, now))
        q_closed = api.conn.execute("""INSERT INTO inquiries(user_id, target, restaurant_id, category, title, status, created_at, updated_at)
                                       VALUES (?, 'restaurant', ?, 'etc', '끝난 문의', 'closed', ?, ?)""", (g.user_id, shop.restaurant_id, now, now)).lastrowid
    lst = shop.ok("GET", f"/api/merchant/restaurants/{shop.restaurant_id}/inquiries")["inquiries"]
    assert {x["id"] for x in lst} == {q, q_closed} and lst[0]["messages"][0]["mine"] is False
    inq = shop.ok("POST", f"/api/merchant/inquiries/{q}/reply", json={"body": "곧 도착해요"})["inquiry"]
    assert inq["status"] == "answered" and inq["messages"][-1] == {"author_role": "merchant", "body": "곧 도착해요",
                                                                   "created_at": inq["messages"][-1]["created_at"], "mine": True}
    assert api.events(g, types=("inquiry.message",))
    assert err(shop.post(f"/api/merchant/inquiries/{q_closed}/reply", json={"body": "x"})) == "inquiry_closed"
    assert other.post(f"/api/merchant/inquiries/{q}/reply", json={"body": "x"}).status_code == 404

    fam, o = _paid_order(api, shop)
    with tx(api.conn):
        rv = api.conn.execute("""INSERT INTO reviews(order_id, restaurant_id, user_id, rating, body, created_at, updated_at)
                                 VALUES (?,?,?,5,'맛있어요',?,?)""", (o["id"], shop.restaurant_id, fam.seniors[0].user_id, now, now)).lastrowid
    review = shop.ok("POST", f"/api/merchant/reviews/{rv}/reply", json={"body": "감사합니다"})["review"]
    assert review["merchant_reply"] == "감사합니다" and review["order_id"] == o["public_id"] and review["author_name"].endswith("*")
    assert other.post(f"/api/merchant/reviews/{rv}/reply", json={"body": "x"}).status_code == 404
    r = shop.ok("GET", f"/api/merchant/restaurants/{shop.restaurant_id}")["restaurant"]
    assert r["rating"] == {"average": 5.0, "count": 1, "is_demo": False}
