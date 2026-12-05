"""아동은 보호자가 고른 메뉴만(T041, D35).

menus_mode 가 'all' 이든 'allowlist' 든 아이는 limit_allowed_menus(빼는 메뉴 제외)만 추천·간편 주문·장바구니·주문 생성·한도 판단을 통과한다.
고른 메뉴가 없으면 child_menu_not_set. 어르신은 기존 동작(모드 'all' = 제한 없음) 그대로.
"""
from __future__ import annotations

import uuid

import pytest
from conftest import err
from test_payments_helpers import place

from app.core import errors
from app.core.contracts import LimitBlocked
from app.core.db import tx
from app.services import limits


def _idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


def _kid(api, *, mode="all", allowed=(), excluded=None, daily_max=20000):
    fam = api.family(seniors=0, children=[])
    g = fam.guardian
    kid = api.add_member(g, "child", band="lower_elementary")
    api.address(kid.user_id, created_by=g.user_id)
    base = f"/api/family/members/{kid.member_id}/limits"
    body = {"menus_mode": mode, "menu_ids": list(allowed)}
    if excluded is not None:
        body["excluded_menu_ids"] = list(excluded)
    g.ok("PUT", base + "/allowed-menus", json=body)
    g.ok("PUT", base, json={"daily_max": daily_max})
    g.ok("PUT", f"/api/family/members/{kid.member_id}/stored-method", json={"agree": True})
    return g, kid


def _shop(api):
    rid = api.restaurant()
    ok = api.menu(rid, "잔치국수", 7000, allergens=[], description="멸치 육수 국수")
    other = api.menu(rid, "치즈돈가스", 9000, allergens=["우유", "밀"])
    return rid, ok, other


def _reco_ids(kid) -> set:
    r = kid.ok("GET", "/api/recommendations")
    return {c["menu_id"] if "menu_id" in c else c["id"] for c in r["cards"] + r["more"]}


@pytest.mark.parametrize("mode", ["all", "allowlist"])
def test_outside_picks_blocked_everywhere(api, db, mode):
    rid, ok, other = _shop(api)
    g, kid = _kid(api, mode=mode, allowed=[ok])
    # 추천: 고른 메뉴만
    ids = _reco_ids(kid)
    assert other not in ids and ok in ids
    # 한도 접점: 아이 허용 집합은 모드와 상관없이 고른 메뉴
    assert limits.allowed_menu_ids(db, kid.user_id) == {ok}
    # 간편 주문
    r = kid.post("/api/cart/quick", json={"menu_id": other})
    assert r.status_code == 409 and err(r) == "menu_not_allowed"
    # 보호자가 아이 장바구니에 담기·간편 주문
    assert err(g.post("/api/cart/items", json={"for_user_id": kid.user_id, "menu_id": other, "quantity": 1})) == "menu_not_allowed"
    assert err(g.post("/api/cart/quick", json={"for_user_id": kid.user_id, "menu_id": other})) == "menu_not_allowed"
    # 주문 생성: 장바구니 줄을 DB 에서 바꿔치기해도 서버가 막는다
    kid.ok("POST", "/api/cart/quick", json={"menu_id": ok})
    with tx(db):
        db.execute("""UPDATE cart_items SET menu_id = ? WHERE cart_id IN
                      (SELECT id FROM carts WHERE user_id = ? AND for_user_id = ?)""", (other, kid.user_id, kid.user_id))
    cart = kid.ok("GET", "/api/cart")["cart"]
    assert cart["checks"]["can_order"] is False and "menu_not_allowed" in [p["code"] for p in cart["checks"]["problems"]]
    r = kid.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 409 and err(r) == "menu_not_allowed"
    assert db.execute("SELECT count(*) FROM orders WHERE user_id = ?", (kid.user_id,)).fetchone()[0] == 0
    # 한도 판단(limits._evaluate → check_and_reserve)도 따로 막는다
    with pytest.raises(LimitBlocked) as e:
        place(api, db, kid.user_id, rid, [(other, 1)])
    assert e.value.code == "menu_not_allowed"


@pytest.mark.parametrize("mode", ["all", "allowlist"])
def test_picked_menu_orders_directly_within_limit(api, db, mode):
    rid, ok, other = _shop(api)
    g, kid = _kid(api, mode=mode, allowed=[ok])
    cart = kid.ok("POST", "/api/cart/quick", json={"menu_id": ok})["cart"]
    assert cart["checks"]["can_order"] is True and cart["limit"]["requires_approval"] is False
    assert "remaining" not in cart["limit"]                       # D33: 남은 한도는 아이에게 안 보낸다
    r = kid.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 201, r.text
    assert r.json()["next"]["action"] == "none" and r.json()["order"]["status"] == "paid"      # D30: 한도 안이면 바로


@pytest.mark.parametrize("mode", ["all", "allowlist"])
def test_no_picks_child_menu_not_set(api, db, mode):
    rid, ok, other = _shop(api)
    g, kid = _kid(api, mode=mode, allowed=[])
    rec = kid.ok("GET", "/api/recommendations")
    assert rec["cards"] == [] and rec["more"] == [] and rec["zero_result_reason"] == "child_menu_not_set"
    assert limits.allowed_menu_ids(db, kid.user_id) == set()
    r = kid.post("/api/cart/quick", json={"menu_id": ok})
    assert r.status_code == 409 and err(r) == "child_menu_not_set"
    assert err(g.post("/api/cart/items", json={"for_user_id": kid.user_id, "menu_id": ok, "quantity": 1})) == "child_menu_not_set"
    with pytest.raises(errors.ApiError) as e:
        place(api, db, kid.user_id, rid, [(ok, 1)])
    assert e.value.code == "child_menu_not_set" and e.value.status == 409
    lim = g.ok("GET", f"/api/family/members/{kid.member_id}/limits")["limits"]
    assert lim["child_menu_set"] is False and lim["allowed_menus"] == []


def test_picked_but_all_excluded_is_not_set(api, db):
    rid, ok, other = _shop(api)
    g, kid = _kid(api, mode="all", allowed=[ok], excluded=[ok])
    assert err(kid.post("/api/cart/quick", json={"menu_id": ok})) == "child_menu_not_set"


def test_senior_mode_all_unchanged(api, db):
    rid, ok, other = _shop(api)
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    assert limits.allowed_menu_ids(db, s.user_id) is None          # 어르신: 모드 'all' = 제한 없음(기존 그대로)
    o = place(api, db, s.user_id, rid, [(other, 1)])
    assert o["decision"].payer_user_id == g.user_id
    lim = g.ok("GET", f"/api/family/members/{s.member_id}/limits")["limits"]
    assert lim["child_menu_set"] is None


def test_menu_candidates_and_settings_show_only_confirmed_info(api, db):
    rid, ok, other = _shop(api)
    unknown = api.menu(rid, "모르는메뉴", 6000)                     # 알레르기 정보 없음
    cand = api.restaurant(status="candidate")
    cand_menu = api.menu(cand, "후보 가게 메뉴", 8000, allergens=[])
    g, kid = _kid(api, mode="all", allowed=[ok])
    r = g.ok("GET", f"/api/family/members/{kid.member_id}/limits/menu-candidates")
    by = {m["id"]: m for m in r["menus"]}
    assert cand_menu not in by                                      # 제휴 전 가게는 후보 아님(D26)
    assert r["is_child"] is True and r["nutrition_note"]
    for m in by.values():
        assert m["nutrition"] is None                               # 당류·지방 수치를 지어내지 않는다
    assert by[ok]["description"] == "멸치 육수 국수" and by[ok]["picked"] is True and by[ok]["selectable"] is True
    assert by[ok]["allergen_source"]["kind"] == "demo_data"         # 데모 가게의 예시 표시라고 밝힌다
    assert by[other]["allergens"] == ["우유", "밀"] and by[other]["picked"] is False
    assert by[unknown]["allergens"] is None and by[unknown]["allergen_source"] is None
    assert by[unknown]["selectable"] is False and by[unknown]["not_selectable_reason"] == "allergy_unknown"
    lim = g.ok("GET", f"/api/family/members/{kid.member_id}/limits")["limits"]
    assert [m["id"] for m in lim["allowed_menus"]] == [ok] and lim["allowed_menus"][0]["nutrition"] is None
    assert lim["child_menu_set"] is True
    # 아이·남의 보호자는 못 본다
    assert kid.get(f"/api/family/members/{kid.member_id}/limits/menu-candidates").status_code == 403
    assert api.guardian().get(f"/api/family/members/{kid.member_id}/limits/menu-candidates").status_code in (403, 404)
