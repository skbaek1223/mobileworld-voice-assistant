"""아동 간편 주문·구성원별 메뉴 설정·데모 가족(T036, D30·D31)."""
from __future__ import annotations

import uuid

from conftest import err

from app import seed
from app.services import auth


def _idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


def _kid(api, *, band="lower_elementary", allowed=(), daily_max=None, each_order=False, consent=True, fam=None):
    """보호자 + 아이 1명. 아이에게 허용 메뉴·한도·무인 결제 동의를 보호자 API 로 정한다."""
    fam = fam or api.family(seniors=0, children=[])
    g = fam.guardian
    kid = api.add_member(g, "child", band=band)
    api.address(kid.user_id, created_by=g.user_id)
    base = f"/api/family/members/{kid.member_id}/limits"
    g.ok("PUT", base + "/allowed-menus", json={"menus_mode": "allowlist", "menu_ids": list(allowed)})
    body = {"require_approval_each_order": each_order}
    if daily_max is not None:
        body["daily_max"] = daily_max
    g.ok("PUT", base, json=body)
    if consent:
        g.ok("PUT", f"/api/family/members/{kid.member_id}/stored-method", json={"agree": True})
    return fam, g, kid


def _order(kid, menu_id):
    kid.ok("POST", "/api/cart/quick", json={"menu_id": menu_id})
    return kid.post("/api/orders", json={"confirm": True}, headers=_idem())


def test_outside_allowed_menu_rejected(api):
    rid = api.restaurant()
    ok_menu = api.menu(rid, "잔치국수", 7000, allergens=[])
    other = api.menu(rid, "소불고기", 8000, allergens=[])
    fam, g, kid = _kid(api, allowed=[ok_menu], daily_max=20000)
    r = kid.post("/api/cart/quick", json={"menu_id": other})
    assert r.status_code == 409 and err(r) == "menu_not_allowed"
    # 아이는 장바구니에 직접 담기·바꾸기·다시 주문을 쓸 수 없다(보기와 한 번 누르기만)
    assert err(kid.post("/api/cart/items", json={"menu_id": ok_menu, "quantity": 1})) == "forbidden_role"
    assert err(kid.put("/api/cart", json={"fulfillment": "pickup"})) == "forbidden_role"
    assert kid.post("/api/cart/quick", json={"menu_id": ok_menu, "quantity": 2}).status_code == 400
    # 허용 메뉴를 하나도 안 골랐으면 아무것도 주문할 수 없다
    fam2, g2, kid2 = _kid(api, allowed=[], daily_max=20000)
    assert err(kid2.post("/api/cart/quick", json={"menu_id": ok_menu})) == "child_menu_not_set"     # D35 새 코드
    assert kid2.ok("GET", "/api/recommendations")["cards"] == []


def test_within_limit_orders_directly_and_hides_money_details(api, db):
    rid = api.restaurant()
    mid = api.menu(rid, "잔치국수", 7000, allergens=[])
    fam, g, kid = _kid(api, band="preschool", allowed=[mid], daily_max=20000)
    cart = kid.ok("GET", "/api/cart")["cart"]
    assert cart["items"] == []
    cart = kid.ok("POST", "/api/cart/quick", json={"menu_id": mid})["cart"]
    assert cart["checks"]["can_order"] is True
    assert "remaining" not in cart["limit"] and "payment_mode" not in cart["limit"] and cart["limit"]["requires_approval"] is False
    r = kid.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["next"]["action"] == "none" and body["next"]["payment_id"] is None
    o = body["order"]
    assert o["status"] == "paid" and o["ordered_by"] == "self"
    assert "placed_by" not in o and set(o["payment"]) == {"status"}
    # 본인 주문 목록·상세·진행 중
    lst = kid.ok("GET", "/api/orders")["orders"]
    assert [x["id"] for x in lst] == [o["id"]]
    assert kid.ok("GET", f"/api/orders/{o['id']}")["order"]["id"] == o["id"]
    assert len(kid.ok("GET", "/api/orders/active")["orders"]) == 1
    # 접수 전이면 아이가 취소할 수 있다(전액 환불)
    c = kid.ok("POST", f"/api/orders/{o['id']}/cancel", json={}, headers=_idem())
    assert c["result"] == "canceled" and c["order"]["status"] == "canceled"
    # 다른 사람 주문은 볼 수 없다
    sib = api.add_member(g, "child", band="lower_elementary")
    assert kid.get(f"/api/orders?for_user_id={sib.user_id}").status_code in (403, 404)
    assert kid.post(f"/api/orders/{o['id']}/reorder", json={}).status_code == 403


def test_child_cannot_cancel_after_accept(api, db):
    rid = api.restaurant()
    mid = api.menu(rid, "잔치국수", 7000, allergens=[])
    fam, g, kid = _kid(api, allowed=[mid], daily_max=20000)
    o = api.order(kid.user_id, rid, [(mid, 1)], status="accepted")
    r = kid.post(f"/api/orders/{o['public_id']}/cancel", json={}, headers=_idem())
    assert r.status_code == 409 and err(r) == "cannot_cancel"


def test_over_limit_goes_to_guardian_approval(api, db):
    rid = api.restaurant()
    mid = api.menu(rid, "새우볶음밥", 8000, allergens=[])     # 8,000 + 배달비 2,000 = 10,000 > 9,000
    fam, g, kid = _kid(api, allowed=[mid], daily_max=9000)
    cart = kid.ok("POST", "/api/cart/quick", json={"menu_id": mid})["cart"]
    assert cart["checks"]["can_order"] is True and cart["limit"]["requires_approval"] is True
    r = _order(kid, mid)
    assert r.status_code == 201, r.text
    assert r.json()["order"]["status"] == "awaiting_approval" and r.json()["next"]["action"] == "wait_approval"
    ap = g.ok("GET", "/api/approvals")["approvals"][0]
    assert "over_limit" in ap["reasons"]
    # 아이는 승인 API 를 쓸 수 없다
    assert kid.get(f"/api/approvals/{ap['id']}").status_code == 403


def test_require_approval_each_order_switch(api, db):
    rid = api.restaurant()
    mid = api.menu(rid, "단호박죽", 7000, allergens=[])
    fam, g, kid = _kid(api, allowed=[mid], daily_max=50000, each_order=True)
    lim = g.ok("GET", f"/api/family/members/{kid.member_id}/limits")["limits"]
    assert lim["require_approval_each_order"] is True and lim["always_require_approval_locked"] is False
    r = _order(kid, mid)
    assert r.status_code == 201 and r.json()["order"]["status"] == "awaiting_approval"
    assert g.ok("GET", "/api/approvals")["approvals"][0]["reasons"][0] == "child_always"
    kid.ok("POST", f"/api/orders/{r.json()['order']['id']}/cancel", json={}, headers=_idem())
    # 보호자가 끄면(미취학도 끌 수 있다 — D30) 한도 안 주문은 바로 결제
    g.ok("PUT", f"/api/family/members/{kid.member_id}/limits", json={"require_approval_each_order": False})
    r = _order(kid, mid)
    assert r.status_code == 201 and r.json()["order"]["status"] == "paid"
    # 동의가 없는 아이(실제 가입한 가족의 기본)는 한도 안이어도 보호자가 결제해야 한다
    fam2, g2, kid2 = _kid(api, allowed=[mid], daily_max=50000, consent=False)
    r = _order(kid2, mid)
    assert r.status_code == 201 and r.json()["order"]["status"] == "awaiting_approval"


def test_children_see_different_menus_and_reco(api, db):
    rid = api.restaurant()
    a = api.menu(rid, "잔치국수", 7000, allergens=[], food_category="밥·면")
    b = api.menu(rid, "단호박죽", 7000, allergens=[], tags=["부드러운음식"])
    c = api.menu(rid, "전복죽", 9000, allergens=[])
    unknown = api.menu(rid, "알레르기모름", 7000)                    # 알레르기 정보 없음 → 아이에게는 안 나온다
    fam = api.family(seniors=0, children=[])
    _, g, k1 = _kid(api, allowed=[a, b, unknown], daily_max=20000, fam=fam)
    _, _, k2 = _kid(api, band="preschool", allowed=[c, b], daily_max=20000, fam=fam)
    r1 = k1.ok("GET", "/api/recommendations")
    r2 = k2.ok("GET", "/api/recommendations")
    ids1 = [x["id"] for x in r1["cards"] + r1["more"]]
    ids2 = [x["id"] for x in r2["cards"] + r2["more"]]
    assert set(ids1) == {a, b} and set(ids2) == {b, c}
    card = r2["cards"][0]
    assert card["id"] == c and card["restaurant"]["name"] and card["price"] == 9000 and "image_url" in card     # 보호자가 정한 순서
    assert card["reason"] == "엄마 아빠가 골라 준 음식이야"
    assert k1.get(f"/api/recommendations?for_user_id={k2.user_id}").status_code == 404
    # 보호자는 아이 화면을 미리 볼 수 있다
    assert {x["id"] for x in g.ok("GET", f"/api/recommendations?for_user_id={k2.user_id}")["cards"]} == {b, c}
    assert err(k1.post("/api/cart/quick", json={"menu_id": c})) == "menu_not_allowed"
    assert err(k2.post("/api/cart/quick", json={"menu_id": a})) == "menu_not_allowed"
    # 아이 추천은 행동 기반 항목을 만들지 않는다
    assert api.count("profile_items", "user_id = ? AND source = 'behavior'", (k1.user_id,)) == 0


def test_senior_excluded_and_allowed_menus(api, db):
    rid = api.restaurant()
    a = api.menu(rid, "된장찌개", 8000, allergens=[])
    b = api.menu(rid, "소불고기", 9000, allergens=[])
    fam = api.family(seniors=2)
    g, s1, s2 = fam.guardian, fam.seniors[0], fam.seniors[1]
    g.ok("PUT", f"/api/family/members/{s1.member_id}/limits/allowed-menus", json={"menus_mode": "all", "excluded_menu_ids": [b]})
    g.ok("PUT", f"/api/family/members/{s2.member_id}/limits/allowed-menus", json={"menus_mode": "allowlist", "menu_ids": [b]})
    lim = g.ok("GET", f"/api/family/members/{s1.member_id}/limits")["limits"]
    assert lim["excluded_menu_ids"] == [b] and lim["menus_mode"] == "all"
    assert {x["id"] for x in s1.ok("GET", "/api/recommendations")["cards"]} == {a}
    assert {x["id"] for x in s2.ok("GET", "/api/recommendations")["cards"]} == {b}
    assert err(s1.post("/api/cart/quick", json={"menu_id": b})) == "menu_not_allowed"
    assert err(s2.post("/api/cart/quick", json={"menu_id": a})) == "menu_not_allowed"
    # 보호자가 대신 담아도 주문 때 한도 검사가 빼는 메뉴를 막는다(구성원 본인 주문)
    api.address(s1.user_id, created_by=g.user_id)
    s1.ok("POST", "/api/cart/quick", json={"menu_id": a})
    with_b = s1.post("/api/cart/items", json={"menu_id": b, "quantity": 1})
    assert with_b.status_code == 201
    r = s1.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 409 and err(r) == "menu_not_allowed"


def test_demo_family_seed(api, db, settings):
    from app.core.db import tx
    with tx(db):
        rid = seed.import_demo_restaurant(db, settings)
        ctx = seed.seed_demo_accounts(db, settings, rid)
        ctx2 = seed.seed_demo_accounts(db, settings, rid)          # 두 번 불러도 같다
    assert ctx == ctx2
    names = {r["display_name"]: r for r in db.execute(
        "SELECT u.id, u.display_name, u.role, u.child_age_band FROM family_members m JOIN users u ON u.id = m.user_id"
        " WHERE m.family_id = ? AND m.member_role <> 'guardian'", (ctx["family"],))}
    assert set(names) == {"김순자", "박영호", "하늘", "별"}
    assert names["하늘"]["child_age_band"] == "lower_elementary" and names["별"]["child_age_band"] == "preschool"
    daily = {n: db.execute("SELECT daily_max FROM spending_limits WHERE member_user_id = ?", (r["id"],)).fetchone()[0] for n, r in names.items()}
    assert daily == {"김순자": 12000, "박영호": 15000, "하늘": 9000, "별": 7000}
    for r in names.values():
        assert db.execute("SELECT count(*) FROM stored_method_consents WHERE member_user_id = ? AND revoked_at IS NULL",
                          (r["id"],)).fetchone()[0] == 1
    allowed = {n: {x[0] for x in db.execute("SELECT menu_id FROM limit_allowed_menus WHERE member_user_id = ?", (r["id"],))}
               for n, r in names.items()}
    assert allowed["하늘"] and allowed["별"] and allowed["하늘"] != allowed["별"] and allowed["박영호"]
    assert db.execute("SELECT count(*) FROM limit_excluded_menus WHERE member_user_id = ?", (names["김순자"]["id"],)).fetchone()[0] == 1
    accounts = auth.demo_personas(db)                  # GET /api/auth/demo-accounts 가 그대로 돌려주는 목록(테스트 설정은 데모 로그인 꺼짐)
    shown = {a["display_name"] for a in accounts}
    assert {"김순자", "박영호", "하늘", "별"} <= shown
    # 데모 아이 하늘: 한도 안 메뉴는 보호자 승인 없이 바로 결제(모의 PG)
    kid = api.as_user(names["하늘"]["id"])
    menu = db.execute("SELECT id FROM menus WHERE restaurant_id = ? AND name = '잔치국수'", (rid,)).fetchone()[0]
    r = _order(kid, menu)
    assert r.status_code == 201, r.text
    assert r.json()["order"]["status"] == "paid" and r.json()["next"]["action"] == "none"
