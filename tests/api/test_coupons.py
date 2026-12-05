"""쿠폰 구조(계약 11.4, FR-030) — T022."""
from __future__ import annotations

from datetime import timedelta

from app.core import clock as app_clock
from app.core.db import tx
from app.services import coupons as coupons_svc
from conftest import err
from test_orders import pay  # noqa: F401  (fixture)


def make_coupon(db, code="C1", kind="amount", value=1000, min_order=0, ends_in_days=None, restaurant_id=None, total_limit=None, max_discount=None):
    ends = app_clock.iso(app_clock.now() + timedelta(days=ends_in_days)) if ends_in_days is not None else None
    with tx(db):
        return db.execute("""INSERT INTO coupons(code, name, kind, value, max_discount, min_order_amount, restaurant_id, ends_at, total_limit, created_at)
                             VALUES (?,?,?,?,?,?,?,?,?,?)""",
                          (code, "테스트 쿠폰", kind, value, max_discount, min_order, restaurant_id, ends, total_limit, app_clock.now_iso())).lastrowid


def test_redeem_and_list(api, db, clock):
    u = api.general()
    make_coupon(db, "WELCOME")
    c = u.ok("POST", "/api/coupons/redeem", 201, json={"code": " welcome "})["coupon"]
    assert c["status"] == "available" and c["kind"] == "amount" and c["value"] == 1000 and c["is_demo"] is False
    assert err(u.post("/api/coupons/redeem", json={"code": "WELCOME"})) == "coupon_already_have"
    r = u.post("/api/coupons/redeem", json={"code": "NOPE"})
    assert r.status_code == 404 and err(r) == "coupon_not_found"
    make_coupon(db, "OLD", ends_in_days=-1)
    assert err(u.post("/api/coupons/redeem", json={"code": "OLD"})) == "coupon_ended"
    make_coupon(db, "ONE", total_limit=1)
    api.guardian().ok("POST", "/api/coupons/redeem", 201, json={"code": "ONE"})
    assert err(u.post("/api/coupons/redeem", json={"code": "ONE"})) == "coupon_ended"
    assert [x["id"] for x in u.ok("GET", "/api/coupons?status=available")["coupons"]] == [c["id"]]
    assert u.get("/api/coupons?status=weird").status_code == 400
    # 기간이 지나면 expired 로 보인다
    make_coupon(db, "SOON", ends_in_days=1)
    u.ok("POST", "/api/coupons/redeem", 201, json={"code": "SOON"})
    clock.advance(days=2)
    assert len(u.ok("GET", "/api/coupons?status=expired")["coupons"]) == 1


def test_coupon_roles(api):
    fam = api.family(seniors=1, children=["preschool"])
    assert err(fam.seniors[0].get("/api/coupons")) == "forbidden_role"           # 어르신·아동 화면에는 쿠폰이 없다
    assert err(fam.children[0].post("/api/coupons/redeem", json={"code": "X"})) == "forbidden_role"
    assert fam.guardian.ok("GET", "/api/coupons")["coupons"] == []


def test_coupon_in_cart(api, pay, db):
    u = api.general()
    api.address(u.user_id)
    rid = api.restaurant(delivery_fee=3000)
    other_rid = api.restaurant()
    mid = api.menu(rid, "찌개", 8000)
    make_coupon(db, "MIN", min_order=20000)
    make_coupon(db, "FEE", kind="delivery_fee", value=5000)
    make_coupon(db, "PCT", kind="percent", value=10, max_discount=1000)
    make_coupon(db, "SHOP", restaurant_id=other_rid)
    ids = {code: u.ok("POST", "/api/coupons/redeem", 201, json={"code": code})["coupon"]["id"] for code in ("MIN", "FEE", "PCT", "SHOP")}
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 2})
    assert err(u.put("/api/cart", json={"user_coupon_id": ids["MIN"]})) == "coupon_not_applicable"
    assert err(u.put("/api/cart", json={"user_coupon_id": ids["SHOP"]})) == "coupon_not_applicable"
    a = u.ok("PUT", "/api/cart", json={"user_coupon_id": ids["FEE"]})["cart"]["amounts"]
    assert a == {"items_amount": 16000, "delivery_fee": 3000, "discount_amount": 3000, "total_amount": 16000}
    a = u.ok("PUT", "/api/cart", json={"user_coupon_id": ids["PCT"]})["cart"]["amounts"]
    assert a["discount_amount"] == 1000 and a["total_amount"] == 18000           # 10% = 1,600 → 최대 1,000
    c = u.ok("PUT", "/api/cart", json={"user_coupon_id": None})["cart"]
    assert c["coupon"] is None and c["amounts"]["discount_amount"] == 0
    # 남의 쿠폰은 404
    other = api.general()
    assert other.put("/api/cart", json={"user_coupon_id": ids["FEE"]}).status_code == 404
    # 담은 뒤 조건이 깨지면(수량을 줄여 최소 금액 미달) 주문 불가 문제로 보인다
    make_coupon(db, "MIN2", min_order=16000)
    m2 = u.ok("POST", "/api/coupons/redeem", 201, json={"code": "MIN2"})["coupon"]["id"]
    item = u.ok("PUT", "/api/cart", json={"user_coupon_id": m2})["cart"]["items"][0]["id"]
    c = u.ok("PATCH", f"/api/cart/items/{item}", json={"quantity": 1})["cart"]
    assert "coupon_not_applicable" in [p["code"] for p in c["checks"]["problems"]] and c["amounts"]["discount_amount"] == 0


def test_demo_seeder(api, db):
    g = api.guardian()
    gen = api.general()
    with tx(db):
        coupons_svc._seed_demo_coupons(db, None, {"guardian": g.user_id, "general": gen.user_id})
        coupons_svc._seed_demo_coupons(db, None, {"guardian": g.user_id, "general": gen.user_id})   # 두 번 돌려도 같다
    assert api.count("coupons", "is_demo = 1") == 2
    cs = g.ok("GET", "/api/coupons")["coupons"]
    assert len(cs) == 1 and cs[0]["is_demo"] is True
