"""같은 메뉴 여러 개 주문 시 보호자 승인(T039, D34).

같은 메뉴 개수 = 이번 주문 수량 + 최근 60분 안 그 구성원 주문(취소·실패·거절·만료 제외) 수량.
기준(same_item_qty_threshold, 기본 3, 2~20, null=끄기) 이상이면 승인 사유 same_item_qty. 보호자가 직접 하는 주문은 해당 없음.
무인 결제 동의(consent)를 넣어 다른 승인 사유(payment_request)가 섞이지 않게 한다.
"""
from __future__ import annotations

import uuid

import pytest
from conftest import err
from test_payments_helpers import place, setup_member

from app.core.db import tx


def _idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


def _reasons(o) -> tuple:
    return o["decision"].approval_reasons


def _done(db, oid: int) -> None:
    """앞 주문을 배달 완료로(어르신·아이는 진행 중 주문이 있으면 새 주문을 못 하므로 API 시나리오에서 쓴다)."""
    with tx(db):
        db.execute("UPDATE orders SET status = 'delivered' WHERE id = ?", (oid,))


def test_default_threshold_and_single_order(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    lim = g.ok("GET", f"/api/family/members/{s.member_id}/limits")["limits"]
    assert lim["same_item_qty_threshold"] == 3                     # 한도를 정한 적 없어도 기본 3
    o2 = place(api, db, s.user_id, rid, [(mid, 2)])
    assert _reasons(o2) == () and not o2["decision"].requires_approval        # 2개 → 바로
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    o3 = place(api, db, s.user_id, rid, [(mid, 3)])
    assert _reasons(o3) == ("same_item_qty",) and o3["approval_id"]         # 한 주문 3개 → 승인
    a = g.ok("GET", f"/api/approvals/{o3['approval_id']}")
    assert a["approval"]["reasons"] == ["same_item_qty"]


def test_other_menus_do_not_add_up(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    other = api.menu(rid, "국수", 7000, allergens=[])
    o = place(api, db, s.user_id, rid, [(mid, 2), (other, 2)])
    assert _reasons(o) == ()                                       # 메뉴마다 따로 센다


def test_within_60_minutes_third_one_needs_approval(api, db, clock):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ()
    clock.advance(minutes=20)
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ()
    clock.advance(minutes=30)
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ("same_item_qty",)   # 50분 안 3번째


def test_after_61_minutes_not_counted(api, db, clock):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 2)])) == ()
    clock.advance(minutes=61)
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ()           # 앞 2개는 61분 전 → 해당 없음


def test_canceled_and_failed_orders_not_counted(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    for st in ("canceled", "payment_failed", "store_rejected", "approval_rejected", "approval_expired"):
        api.order(s.user_id, rid, [(mid, 2)], status=st)
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ()
    api.order(s.user_id, rid, [(mid, 1)], status="delivered")
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ("same_item_qty",)   # 1(배달 완료) + 1 + 1


def test_null_turns_off_and_custom_value(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body={"same_item_qty_threshold": None})
    assert g.ok("GET", f"/api/family/members/{s.member_id}/limits")["limits"]["same_item_qty_threshold"] is None
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 10)])) == ()
    g.ok("PUT", f"/api/family/members/{s.member_id}/limits", json={"same_item_qty_threshold": 5})
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 4)])) == ("same_item_qty",)   # 10(앞 주문) + 4 ≥ 5


def test_guardian_direct_order_exempt(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    o = place(api, db, s.user_id, rid, [(mid, 5)], placed_by=g.user_id)
    assert _reasons(o) == () and not o["decision"].requires_approval
    # 보호자가 대신 넣은 주문도 그 구성원이 받는 음식이므로, 구성원이 이어서 하는 주문에는 센다
    assert _reasons(place(api, db, s.user_id, rid, [(mid, 1)])) == ("same_item_qty",)


def test_combined_with_other_reasons(api, db):
    fam, g, s, rid, mid = setup_member(api)                         # 무인 결제 동의 없음 → payment_request
    o = place(api, db, s.user_id, rid, [(mid, 3)])
    assert set(_reasons(o)) == {"same_item_qty", "payment_request"}


@pytest.mark.parametrize("bad", [1, 21, 0, -3, "3", True, 2.5])
def test_out_of_range_422(api, bad):
    fam, g, s, rid, mid = setup_member(api)
    r = g.put(f"/api/family/members/{s.member_id}/limits", json={"same_item_qty_threshold": bad})
    assert r.status_code == 422 and err(r) == "invalid_limits"
    assert "same_item_qty_threshold" in r.json()["error"]["fields"]


def test_range_edges_ok(api):
    fam, g, s, rid, mid = setup_member(api)
    url = f"/api/family/members/{s.member_id}/limits"
    assert g.ok("PUT", url, json={"same_item_qty_threshold": 2})["limits"]["same_item_qty_threshold"] == 2
    assert g.ok("PUT", url, json={"same_item_qty_threshold": 20})["limits"]["same_item_qty_threshold"] == 20
    # 다른 칸만 바꾸면 그대로
    assert g.ok("PUT", url, json={"daily_max": 30000})["limits"]["same_item_qty_threshold"] == 20


def test_senior_api_flow_cart_preview_and_order(api, db):
    """어르신 quick(수량 3) → 장바구니 미리보기·주문 응답·승인 요청에 same_item_qty."""
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    api.address(s.user_id, created_by=g.user_id)
    c = s.ok("POST", "/api/cart/quick", json={"menu_id": mid, "quantity": 3})["cart"]
    assert c["limit"]["requires_approval"] is True and c["limit"]["approval_reasons"] == ["same_item_qty"]
    r = s.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["order"]["status"] == "awaiting_approval" and body["next"]["action"] == "wait_approval"
    assert body["order"]["approval"]["reasons"] == ["same_item_qty"]
    reasons = db.execute("SELECT reasons_json FROM approval_requests WHERE public_id = ?", (body["next"]["approval_id"],)).fetchone()[0]
    assert reasons == '["same_item_qty"]'
    # 2개면 바로(미리보기에서도)
    fam2, g2, s2, rid2, mid2 = setup_member(api, consent="mock_pm_ok")
    api.address(s2.user_id, created_by=g2.user_id)
    c2 = s2.ok("POST", "/api/cart/quick", json={"menu_id": mid2, "quantity": 2})["cart"]
    assert c2["limit"]["requires_approval"] is False and c2["limit"]["approval_reasons"] == []


def test_child_third_quick_order_in_hour_needs_approval(api, db, clock):
    """아이는 한 번에 1개(quick) — 60분 안 같은 메뉴 3번째는 승인. 아이 응답 규칙(D33: remaining 없음)은 그대로."""
    rid = api.restaurant()
    mid = api.menu(rid, "잔치국수", 7000, allergens=[])
    fam = api.family(seniors=0, children=[])
    g = fam.guardian
    kid = api.add_member(g, "child", band="lower_elementary")
    api.address(kid.user_id, created_by=g.user_id)
    g.ok("PUT", f"/api/family/members/{kid.member_id}/limits/allowed-menus", json={"menus_mode": "allowlist", "menu_ids": [mid]})
    g.ok("PUT", f"/api/family/members/{kid.member_id}/stored-method", json={"agree": True})
    for i in range(2):
        kid.ok("POST", "/api/cart/quick", json={"menu_id": mid})
        r = kid.post("/api/orders", json={"confirm": True}, headers=_idem())
        assert r.status_code == 201, r.text
        assert r.json()["next"]["action"] != "wait_approval"
        oid = db.execute("SELECT id FROM orders WHERE public_id = ?", (r.json()["order"]["id"],)).fetchone()[0]
        _done(db, oid)
        clock.advance(minutes=10)
    c = kid.ok("POST", "/api/cart/quick", json={"menu_id": mid})["cart"]
    if c.get("limit") is not None:
        assert "remaining" not in c["limit"]
    r = kid.post("/api/orders", json={"confirm": True}, headers=_idem())
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["next"]["action"] == "wait_approval" and b["next"]["payment_id"] is None
    assert b["order"]["approval"]["reasons"] == ["same_item_qty"]
