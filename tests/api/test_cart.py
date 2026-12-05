"""장바구니 API(계약 11.1) — T022. 결제 쪽 접점은 test_orders.FakePay 로 흉내 낸다."""
from __future__ import annotations

from app.core.db import tx
from conftest import err
from test_orders import pay  # noqa: F401  (fixture)


def test_add_item_amounts_and_checks(api, pay):
    u = api.general()
    rid = api.restaurant(delivery_fee=3000)
    mid = api.menu(rid, "김치찌개", 8000, options=[("밥 양", [("보통", 0), ("많이", 1000)])])
    # 옵션 묶음이 필수인데 안 골랐으면 400
    assert err(u.post("/api/cart/items", json={"menu_id": mid, "quantity": 1})) == "option_invalid"
    groups = api.conn.execute("SELECT o.id, o.name FROM menu_options o JOIN menu_option_groups g ON g.id = o.group_id WHERE g.menu_id = ?",
                              (mid,)).fetchall()
    big = [g["id"] for g in groups if g["name"] == "많이"][0]
    c = u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 2, "option_ids": [big]})["cart"]
    it = c["items"][0]
    assert it["options"] == [{"group": "밥 양", "name": "많이", "price_delta": 1000}] and it["line_amount"] == 18000
    assert c["amounts"] == {"items_amount": 18000, "delivery_fee": 3000, "discount_amount": 0, "total_amount": 21000}
    assert c["is_test"] is True and c["restaurant"]["id"] == rid and c["restaurant"]["is_demo"] is True
    # 주소가 없으면 주문 불가
    assert c["checks"]["can_order"] is False and [p["code"] for p in c["checks"]["problems"]] == ["address_required"]
    api.address(u.user_id)
    c = u.ok("GET", "/api/cart")["cart"]
    assert c["checks"]["can_order"] is True and c["address"]["in_service_area"] is True
    assert c["limit"]["allowed"] is True and "remaining" in c["limit"]          # limits.preview 결과
    # 금액을 보내면 400(모르는 칸)
    assert err(u.post("/api/cart/items", json={"menu_id": mid, "quantity": 1, "option_ids": [big], "price": 1})) == "invalid_request"
    # 같은 메뉴·옵션은 수량이 더해진다
    c = u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1, "option_ids": [big]})["cart"]
    assert len(c["items"]) == 1 and c["items"][0]["quantity"] == 3
    assert err(u.post("/api/cart/items", json={"menu_id": mid, "quantity": 21, "option_ids": [big]})) == "invalid_request"


def test_one_restaurant_at_a_time(api, pay):
    u = api.general()
    r1, r2 = api.restaurant(), api.restaurant()
    m1, m2 = api.menu(r1, "가", 5000), api.menu(r2, "나", 6000)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": m1, "quantity": 1})
    r = u.post("/api/cart/items", json={"menu_id": m2, "quantity": 1})
    assert r.status_code == 409 and err(r) == "cart_restaurant_mismatch"
    c = u.ok("POST", "/api/cart/items", 201, json={"menu_id": m2, "quantity": 1, "replace": True})["cart"]
    assert [i["menu_id"] for i in c["items"]] == [m2] and c["restaurant"]["id"] == r2


def test_add_rejects_unorderable(api, pay, db):
    u = api.general()
    cand = api.restaurant(status="candidate")
    assert err(u.post("/api/cart/items", json={"menu_id": api.menu(cand, "후보", 7000), "quantity": 1})) == "restaurant_not_orderable"
    rid = api.restaurant()
    assert err(u.post("/api/cart/items", json={"menu_id": api.menu(rid, "품절", 7000, sold_out=1), "quantity": 1})) == "sold_out"
    assert err(u.post("/api/cart/items", json={"menu_id": api.menu(rid, "가격모름", None), "quantity": 1})) == "price_unknown"
    assert err(u.post("/api/cart/items", json={"menu_id": api.menu(rid, "안팜", 7000, is_available=0), "quantity": 1})) == "menu_unavailable"
    assert u.post("/api/cart/items", json={"menu_id": 999999, "quantity": 1}).status_code == 404


def test_closed_hours_shows_restaurant_closed(api, pay, db, clock):
    u = api.general()
    api.address(u.user_id)
    rid = api.restaurant(open_all_day=False)
    with tx(db):
        for wd in range(7):
            db.execute("INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time, break_start, break_end) VALUES (?,?,?,?,?,?)",
                       (rid, wd, "11:00", "21:00", "15:00", "17:00"))
    mid = api.menu(rid, "점심", 8000)
    clock.set_kst(2026, 12, 4, 12, 0)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1})
    clock.set_kst(2026, 12, 4, 16, 0)                            # 쉬는 시간
    c = u.ok("GET", "/api/cart")["cart"]
    assert "restaurant_closed" in [p["code"] for p in c["checks"]["problems"]] and c["restaurant"]["not_orderable_reason"] == "closed"
    clock.set_kst(2026, 12, 4, 22, 0)
    assert u.ok("GET", "/api/cart")["cart"]["checks"]["can_order"] is False
    clock.set_kst(2026, 12, 5, 11, 30)
    assert u.ok("GET", "/api/cart")["cart"]["checks"]["can_order"] is True


def test_overnight_hours(api, pay, db, clock):
    u = api.general()
    api.address(u.user_id)
    rid = api.restaurant(open_all_day=False)
    with tx(db):
        db.execute("INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time) VALUES (?, 4, '18:00', '02:00')", (rid,))
    mid = api.menu(rid, "야식", 9000)
    clock.set_kst(2026, 12, 5, 1, 0)                             # 토요일 새벽 1시 = 금요일 영업의 연장
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1})
    clock.set_kst(2026, 12, 5, 3, 0)
    assert u.ok("GET", "/api/cart")["cart"]["restaurant"]["open_now"] is False


def test_put_fulfillment_address_note(api, pay):
    u = api.general()
    rid = api.restaurant(min_order_amount=10000, delivery_fee=2500)
    mid = api.menu(rid, "국수", 6000)
    out = api.address(u.user_id, in_area=False)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1})
    c = u.ok("GET", "/api/cart")["cart"]
    codes = {p["code"]: p for p in c["checks"]["problems"]}
    assert codes["below_minimum"]["shortfall"] == 4000 and "out_of_service_area" in codes
    c = u.ok("PUT", "/api/cart", json={"fulfillment": "pickup", "request_note": "  문 앞에 두세요 "})["cart"]
    assert c["amounts"]["delivery_fee"] == 0 and c["request_note"] == "문 앞에 두세요" and c["address"] is None
    assert "out_of_service_area" not in [p["code"] for p in c["checks"]["problems"]]
    assert u.put("/api/cart", json={"address_id": 99999}).status_code == 404
    assert u.put("/api/cart", json={"fulfillment": "drone"}).status_code == 400
    assert u.ok("PUT", "/api/cart", json={"address_id": out, "fulfillment": "delivery"})["cart"]["address"]["id"] == out


def test_patch_delete_clear(api, pay):
    u = api.general()
    rid = api.restaurant()
    m1, m2 = api.menu(rid, "가", 5000), api.menu(rid, "나", 6000)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": m1, "quantity": 1})
    c = u.ok("POST", "/api/cart/items", 201, json={"menu_id": m2, "quantity": 1})["cart"]
    i1, i2 = c["items"][0]["id"], c["items"][1]["id"]
    assert u.ok("PATCH", f"/api/cart/items/{i1}", json={"quantity": 4})["cart"]["amounts"]["items_amount"] == 26000
    assert u.patch(f"/api/cart/items/{i1}", json={"quantity": 0}).status_code == 400
    assert [i["id"] for i in u.ok("DELETE", f"/api/cart/items/{i2}")["cart"]["items"]] == [i1]
    assert u.delete(f"/api/cart/items/{i2}").status_code == 404
    c = u.ok("DELETE", "/api/cart")["cart"]
    assert c["items"] == [] and c["restaurant"] is None and c["checks"]["problems"][0]["code"] == "cart_empty"
    # 다른 사람의 장바구니 항목은 404
    other = api.general()
    assert other.patch(f"/api/cart/items/{i1}", json={"quantity": 2}).status_code == 404


def test_senior_quick_and_limits(api, pay):
    fam = api.family(seniors=1)
    s, g = fam.seniors[0], fam.guardian
    aid = api.address(s.user_id, created_by=g.user_id)
    rid = api.restaurant()
    other = api.menu(rid, "다른 것", 4000, allergens=[])
    mid = api.menu(rid, "전복죽", 12000, allergens=[], options=[("크기", [("보통", 0), ("큰", 3000)])])
    s.ok("POST", "/api/cart/items", 201, json={"menu_id": other, "quantity": 3})
    c = s.ok("POST", "/api/cart/quick", json={"menu_id": mid})["cart"]
    # 장바구니를 비우고 그 메뉴 1개(옵션 기본값)만
    assert [(i["menu_id"], i["quantity"]) for i in c["items"]] == [(mid, 1)]
    assert c["items"][0]["options"] == [{"group": "크기", "name": "보통", "price_delta": 0}]
    assert c["address"]["id"] == aid and c["checks"]["can_order"] is True
    # 어르신은 주소·요청사항을 바꿀 수 없다(자유 입력 없음)
    assert err(s.put("/api/cart", json={"address_id": aid})) == "forbidden_role"
    assert err(s.put("/api/cart", json={"request_note": "x"})) == "forbidden_role"
    assert s.ok("PUT", "/api/cart", json={"fulfillment": "pickup"})["cart"]["fulfillment"] == "pickup"
    # 한도 미리 보기: 막히면 problems 에 한도 코드
    pay.block = "payment_paused"
    c = s.ok("GET", "/api/cart")["cart"]
    assert "payment_paused" in [p["code"] for p in c["checks"]["problems"]] and c["limit"]["allowed"] is False
    pay.block = None
    # 허용 메뉴 밖이면 quick 이 409 menu_not_allowed
    pay.allowed[s.user_id] = {other}
    assert err(s.post("/api/cart/quick", json={"menu_id": mid})) == "menu_not_allowed"


def test_guardian_cart_for_member_and_roles(api, pay):
    fam = api.family(seniors=1, children=["lower_elementary"])
    g, s, kid = fam.guardian, fam.seniors[0], fam.children[0]
    rid = api.restaurant()
    mid = api.menu(rid, "죽", 7000, allergens=[])
    c = g.ok("POST", "/api/cart/items", 201, json={"for_user_id": s.user_id, "menu_id": mid, "quantity": 1})["cart"]
    assert c["for_user_id"] == s.user_id
    assert g.ok("GET", f"/api/cart?for_user_id={s.user_id}")["cart"]["items"][0]["menu_id"] == mid
    assert g.ok("GET", "/api/cart")["cart"]["items"] == []            # 보호자 본인 장바구니는 따로
    # 다른 가족의 보호자·어르신이 for_user_id 로 남의 장바구니를 부르면 404
    assert api.guardian().get(f"/api/cart?for_user_id={s.user_id}").status_code == 404
    assert s.get(f"/api/cart?for_user_id={g.user_id}").status_code == 404
    # 아이는 보기·한 번 누르기만(D30, T036 — 허용 메뉴가 아니면 409), 담기는 403. 가게·운영자는 쓸 수 없다(D23, T-1)
    assert kid.ok("GET", "/api/cart")["cart"]["items"] == []
    assert err(kid.post("/api/cart/quick", json={"menu_id": mid})) == "child_menu_not_set"     # D35: 보호자가 아직 하나도 안 고름
    assert err(kid.post("/api/cart/items", json={"menu_id": mid, "quantity": 1})) == "forbidden_role"
    assert api.merchant().get("/api/cart").status_code == 403
    assert api.anon().get("/api/cart").status_code == 401
    # 연결 동의 전 어르신의 장바구니는 볼 수 없다
    fam2 = api.family(seniors=1, accept=False)
    r = fam2.guardian.get(f"/api/cart?for_user_id={fam2.seniors[0].user_id}")
    assert r.status_code == 403 and err(r) == "link_not_active"
