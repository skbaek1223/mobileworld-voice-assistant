"""한도 설정·검사·예약 (T025, 계약 3.1·13절, D17·D18·D21)."""
from __future__ import annotations

import threading

import pytest
from conftest import err
from test_payments_helpers import H, place, res_status, setup_member

from app.core import db as app_db
from app.core.contracts import LimitBlocked, OrderDraft
from app.core.db import tx
from app.services import limits


def test_general_user_pays_self_no_limits(api, db):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "비빔밥", 9000)
    o = place(api, db, u.user_id, rid, [(mid, 1)])
    d = o["decision"]
    assert d.payer_user_id == u.user_id and d.payment_mode == "guardian_present" and not d.requires_approval
    assert res_status(db, o["id"]) == "held"
    assert o["next"].next_action == "open_checkout" and o["next"].payment_id.startswith("pay_")
    assert u.ok("GET", "/api/limits/me")["status"] is None


def test_senior_without_settings_needs_guardian_payment(api, db):
    """열린 결정 1: 한도를 정하지 않은 어르신 = 금액 한도 없음. 무인 결제 동의가 없으면 payment_request 승인."""
    fam, g, s, rid, mid = setup_member(api)
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert o["decision"].approval_reasons == ("payment_request",) and o["decision"].payer_user_id == g.user_id
    assert o["next"].next_action == "wait_approval" and o["next"].approval_id == o["approval_id"]


def test_senior_with_consent_pays_unattended_P01(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body={"daily_max": 30000})
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert o["decision"].payment_mode == "stored_method" and not o["decision"].requires_approval
    assert o["decision"].remaining["daily"] == 20000
    assert o["next"].next_action == "none"
    assert db.execute("SELECT status FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == "paid"
    assert res_status(db, o["id"]) == "captured"
    st = s.ok("GET", "/api/limits/me")
    assert st["status"]["daily"] == {"max": 30000, "used": 10000, "remaining": 20000} and "20,000원" in st["message"]


def test_put_limits_validation_and_roles(api):
    fam, g, s, rid, mid = setup_member(api)
    url = f"/api/family/members/{s.member_id}/limits"
    assert err(g.put(url, json={"daily_max": -1})) == "invalid_limits"
    assert err(g.put(url, json={"daily_max": "많이"})) == "invalid_limits"
    assert err(g.put(url, json={"allowed_hours": [{"days": [7], "start": "11:00", "end": "13:00"}]})) == "invalid_limits"
    assert err(g.put(url, json={"nope": 1})) == "invalid_request"
    r = s.put(url, json={"daily_max": 1000})
    assert r.status_code == 403 and err(r) == "forbidden_role"          # FR-039
    other = api.guardian()
    assert other.put(url, json={"daily_max": 1000}).status_code == 404   # 다른 가족
    b = g.ok("PUT", url, json={"daily_max": 20000, "allowed_hours": [{"days": [0, 1, 2, 3, 4], "start": "11:00", "end": "20:00"}],
                               "over_limit_action": "block"})
    assert b["limits"]["daily_max"] == 20000 and b["limits"]["over_limit_action"] == "block"
    assert b["limits"]["allowed_hours"][0]["days"] == [0, 1, 2, 3, 4] and b["status"]["daily"]["remaining"] == 20000
    assert api.events(s, types=("limits.changed",))
    assert api.count("audit_log", "action = 'limits.update'") == 1


def test_link_not_active_put_409(api):
    fam = api.family(seniors=1, accept=False)
    g, s = fam.guardian, fam.seniors[0]
    r = g.put(f"/api/family/members/{s.member_id}/limits", json={"daily_max": 1000})
    assert r.status_code == 409 and err(r) == "link_not_active"
    assert g.get(f"/api/family/members/{s.member_id}/spending").status_code == 403


def test_preschool_approval_switch_D30(api, db):
    """D30(T036): 미취학 '항상 승인'은 없어졌다. 기본 꺼짐, 보호자가 '주문마다 내 허락 받기'를 켜면 child_always."""
    fam, g, c, rid, mid = setup_member(api, child_band="preschool", consent="mock_pm_ok")
    url = f"/api/family/members/{c.member_id}/limits"
    lim = g.ok("GET", url)["limits"]
    assert lim["always_require_approval"] is False and lim["always_require_approval_locked"] is False
    o = place(api, db, c.user_id, rid, [(mid, 1)])
    assert not o["decision"].requires_approval and o["next"].next_action == "none"
    lim = g.ok("PUT", url, json={"require_approval_each_order": True})["limits"]
    assert lim["always_require_approval"] is True and lim["require_approval_each_order"] is True
    assert err(g.put(url, json={"require_approval_each_order": True, "always_require_approval": False})) == "invalid_limits"
    o = place(api, db, c.user_id, rid, [(mid, 1)])
    assert o["decision"].approval_reasons == ("child_always",)
    # 아동 세션은 한도·승인 API 를 쓸 수 없다(FR-100)
    assert c.get("/api/limits/me").status_code == 403
    assert c.put(url, json={"daily_max": 1}).status_code == 403


def test_lower_elementary_auto_approve(api, db):
    fam, g, c, rid, mid = setup_member(api, child_band="lower_elementary", consent="mock_pm_ok",
                                       limits_body={"auto_approve_within_limits": True, "daily_max": 20000})
    o = place(api, db, c.user_id, rid, [(mid, 1)])
    assert not o["decision"].requires_approval and o["next"].next_action == "none"


@pytest.mark.parametrize("body,code", [
    ({"paused": True}, "payment_paused"),
    ({"allowed_hours": [{"days": [0, 1, 2, 3, 4, 5, 6], "start": "18:00", "end": "20:00"}]}, "outside_allowed_hours"),
    ({"restaurants_mode": "allowlist", "allowed_restaurant_ids": []}, "restaurant_not_allowed"),
    ({"menus_mode": "allowlist", "allowed_menu_ids": []}, "menu_not_allowed"),
    ({"daily_max": 5000, "over_limit_action": "block"}, "limit_daily_exceeded"),
    ({"per_order_max": 5000, "over_limit_action": "block"}, "limit_per_order_exceeded"),
])
def test_blocks_without_reservation(api, db, body, code):
    """D17: 일시 중지·시간 밖·허용 범위 밖·(차단 설정의) 한도 초과는 승인 요청 없이 409. 예약은 만들지 않는다."""
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body=body)   # 시작 시각은 금요일 12:00 KST
    with pytest.raises(LimitBlocked) as e:
        place(api, db, s.user_id, rid, [(mid, 1)])
    assert e.value.code == code and e.value.status == 409
    assert api.count("limit_reservations", "member_user_id = ?", (s.user_id,)) == 0
    pv = limits.preview(db, user_id=s.user_id, placed_by_user_id=s.user_id, restaurant_id=rid, menu_ids=[mid], total_amount=10000)
    assert pv.allowed is False and pv.block_code == code


def test_revoke_and_restore(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok")
    g.ok("POST", f"/api/family/members/{s.member_id}/limits/revoke-payment")
    with pytest.raises(LimitBlocked) as e:
        place(api, db, s.user_id, rid, [(mid, 1)])
    assert e.value.code == "payment_revoked"
    assert g.ok("GET", f"/api/family/members/{s.member_id}/stored-method")["consent"] is None    # 동의도 거둔다
    g.ok("PUT", f"/api/family/members/{s.member_id}/limits", json={"payment_revoked_at": None})
    g.ok("POST", f"/api/family/members/{s.member_id}/limits/pause")
    assert s.ok("GET", "/api/limits/me")["status"]["block_code"] == "payment_paused"
    g.ok("POST", f"/api/family/members/{s.member_id}/limits/resume")
    o = place(api, db, s.user_id, rid, [(mid, 1)])
    assert o["decision"].approval_reasons == ("payment_request",)       # 동의를 거뒀으니 보호자 결제


def test_over_limit_default_requests_approval(api, db):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body={"daily_max": 15000, "approval_threshold": 9000})
    o1 = place(api, db, s.user_id, rid, [(mid, 1)])          # 10000 ≥ 9000 → threshold
    assert o1["decision"].approval_reasons == ("threshold",)
    o2 = place(api, db, s.user_id, rid, [(mid, 1)])          # 대기 중 예약 10000 + 10000 > 15000 → over_limit (P03: 대기 중 예약도 센다)
    assert o2["decision"].approval_reasons == ("over_limit", "threshold")


def test_allowed_hours_and_next_allowed(api, db, clock):
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok",
                                       limits_body={"allowed_hours": [{"days": [0, 1, 2, 3, 4], "start": "11:00", "end": "13:00"}]})
    clock.set_kst(2026, 12, 5, 12, 0)                        # 토요일 → 막힘, 다음은 월요일 11시
    st = s.ok("GET", "/api/limits/me")["status"]
    assert st["orderable_now"] is False and st["block_code"] == "outside_allowed_hours"
    assert st["next_allowed_at"] == "2026-12-07T02:00:00.000Z"
    clock.set_kst(2026, 12, 7, 11, 30)
    assert s.ok("GET", "/api/limits/me")["status"]["orderable_now"] is True
    assert place(api, db, s.user_id, rid, [(mid, 1)])["next"].next_action == "none"


def test_week_starts_monday_and_refund_restores_order_day(api, db, clock):
    # 같은 메뉴를 1시간 안에 3개 주문하므로 D34(같은 메뉴 승인)는 꺼 둔다 — 이 테스트는 주간 한도만 본다
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body={"weekly_max": 25000, "over_limit_action": "block",
                                                                             "same_item_qty_threshold": None})
    clock.set_kst(2026, 12, 6, 23, 0)                        # 일요일(지난주)
    place(api, db, s.user_id, rid, [(mid, 2)])               # 18000
    clock.set_kst(2026, 12, 7, 9, 0)                         # 월요일 → 새 주
    o = place(api, db, s.user_id, rid, [(mid, 2)])
    assert o["decision"].remaining["weekly"] == 25000 - 18000
    with pytest.raises(LimitBlocked) as e:
        place(api, db, s.user_id, rid, [(mid, 1)])          # 18000 + 10000 > 25000
    assert e.value.code == "limit_weekly_exceeded"
    with tx(db):
        limits.add_refund(db, o["id"], 18000)                # 환불은 주문한 날(이번 주)의 한도를 되살린다
    place(api, db, s.user_id, rid, [(mid, 1)])
    sp = g.ok("GET", f"/api/family/members/{s.member_id}/spending?period=week&date=2026-12-07")
    assert sp["order_count"] == 2 and sp["total_amount"] == 28000 and sp["refunded_amount"] == 18000
    assert sp["limit"] == {"max": 25000, "used": 10000, "remaining": 15000} and sp["is_test"] is True
    assert s.ok("GET", "/api/spending/me?period=week&date=2026-12-07")["order_count"] == 2
    assert g.get(f"/api/family/members/{s.member_id}/spending?period=year").status_code == 400


def _draft(db, api, s, rid, mid):
    o = api.order(s.user_id, rid, [(mid, 1)], status="awaiting_payment")
    row = db.execute("SELECT * FROM orders WHERE id = ?", (o["id"],)).fetchone()
    return OrderDraft(order_id=o["id"], public_id=o["public_id"], user_id=s.user_id, placed_by_user_id=s.user_id, ordered_by="self",
                      family_id=row["family_id"], restaurant_id=rid, menu_ids=(mid,), total_amount=row["total_amount"],
                      snapshot_hash=row["snapshot_hash"])


@pytest.mark.parametrize("n", [2, 10])
def test_concurrent_reservations_never_exceed_limit_P02(api, db, settings, n):
    """같은 가족의 동시 주문(스레드 n개). 하루 한도 25000, 주문 10000원 → 2건만 성공, 사용액 ≤ 한도."""
    fam, g, s, rid, mid = setup_member(api, consent="mock_pm_ok", limits_body={"daily_max": 25000 if n > 2 else 15000,
                                                                               "over_limit_action": "block"})
    drafts = [_draft(db, api, s, rid, mid) for _ in range(n)]
    barrier = threading.Barrier(n)
    results = []

    def run(d):
        c = app_db.connect(settings.db_path)
        try:
            barrier.wait()
            with tx(c):
                limits.check_and_reserve(c, d)
            results.append("ok")
        except LimitBlocked as e:
            results.append(e.code)
        finally:
            c.close()

    ts = [threading.Thread(target=run, args=(d,)) for d in drafts]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    want_ok = 2 if n > 2 else 1
    assert results.count("ok") == want_ok and results.count("limit_daily_exceeded") == n - want_ok
    used = db.execute("SELECT sum(amount) FROM limit_reservations WHERE member_user_id = ? AND status = 'held'", (s.user_id,)).fetchone()[0]
    assert used == 10000 * want_ok <= (25000 if n > 2 else 15000)


def test_allowed_menu_ids_and_menu_endpoints(api, db):
    fam, g, c, rid, mid = setup_member(api, child_band="lower_elementary")
    mid2 = api.menu(rid, "김밥", 4000, allergens=[])
    other = api.restaurant()
    mid3 = api.menu(other, "우동", 6000)
    assert limits.allowed_menu_ids(db, c.user_id) == {mid}         # D35: 아이는 모드 'all' 이어도 고른 메뉴만(None = 제한 없음이 아니다)
    b = g.ok("PUT", f"/api/family/members/{c.member_id}/limits/allowed-menus", json={"menus_mode": "allowlist", "menu_ids": [mid2, mid3]})
    assert b["limits"]["allowed_menu_ids"] == [mid2, mid3]
    assert limits.allowed_menu_ids(db, c.user_id) == {mid2, mid3}
    assert limits.allowed_menu_ids(db, c.user_id, rid) == {mid2}
    assert g.put(f"/api/family/members/{c.member_id}/limits/allowed-menus", json={"menus_mode": "allowlist", "menu_ids": [999999]}).status_code == 400
    g.ok("PUT", f"/api/family/members/{c.member_id}/limits/allowed-restaurants", json={"restaurants_mode": "allowlist", "restaurant_ids": [rid]})
    with pytest.raises(LimitBlocked) as e:
        place(api, db, c.user_id, rid, [(mid, 1)])
    assert e.value.code == "menu_not_allowed"
    assert "child_always" not in place(api, db, c.user_id, rid, [(mid2, 1)])["decision"].approval_reasons     # D30


def test_guardian_placed_order_skips_blocks(api, db):
    fam, g, s, rid, mid = setup_member(api, limits_body={"paused": True, "daily_max": 1000, "over_limit_action": "block"})
    o = place(api, db, s.user_id, rid, [(mid, 1)], placed_by=g.user_id)
    assert not o["decision"].requires_approval and o["decision"].payer_user_id == g.user_id
    assert o["next"].next_action == "open_checkout"


def test_child_cannot_be_payer_and_unlinked_no_payer(api, db):
    fam = api.family(seniors=1, accept=False)        # 어르신 동의 전 = 결제 책임자 없음
    s = fam.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "죽", 8000)
    with pytest.raises(LimitBlocked) as e:
        place(api, db, s.user_id, rid, [(mid, 1)])
    assert e.value.code == "no_payer"


def test_stored_method_endpoints(api):
    fam, g, s, rid, mid = setup_member(api)
    url = f"/api/family/members/{s.member_id}/stored-method"
    assert g.ok("GET", url) == {"consent": None, "supported": True}
    c = g.ok("PUT", url, json={"agree": True})["consent"]
    assert c["method_label"] == "등록한 테스트 결제수단(실제 카드 아님)" and c["provider"] == "mock"
    assert g.put(url, json={"agree": False}).status_code == 400
    assert g.put(url, json={"agree": True, "card_number": "4111111111111111"}).status_code == 400    # 카드 칸 없음
    assert g.ok("DELETE", url) == {"ok": True}
    assert g.ok("GET", url)["consent"] is None
    assert s.get(url).status_code == 403
    assert H("x")
