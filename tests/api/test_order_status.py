"""주문 상태 기계(순수 규칙)와 상태 바꾸기 함수(기록·이벤트·환불 표시)."""
import threading

import pytest

from app.core import db as app_db
from app.core.db import tx
from app.core.errors import ApiError
from app.domain import order_state as S
from app.services import order_status


def test_state_names_match_schema(db):
    sql = db.execute("SELECT sql FROM sqlite_master WHERE name = 'orders'").fetchone()[0]
    for s in S.STATUSES:
        assert f"'{s}'" in sql
    assert set(S.STATUS_LABELS) == set(S.STATUS_DESC) == set(S.STATUSES)
    assert set(S.TERMINAL) | set(S.IN_PROGRESS) == set(S.STATUSES)


def test_no_way_out_of_final_states_and_every_state_reachable():
    for frm in S.TERMINAL:
        assert [k for k in S.TRANSITIONS if k[0] == frm] == []
    reachable = {"awaiting_approval", "awaiting_payment"} | {to for (_f, to) in S.TRANSITIONS}
    assert reachable == set(S.STATUSES)


def test_who_may_change_what():
    ok = S.can_transition
    assert ok("paid", "accepted", "merchant") and not ok("paid", "accepted", "customer")
    assert ok("awaiting_payment", "paid", "payment") and not ok("awaiting_payment", "paid", "merchant")
    assert not ok("awaiting_payment", "accepted", "merchant")              # 결제 전 주문은 가게가 접수할 수 없다
    assert not ok("awaiting_approval", "paid", "payment")                 # 승인을 건너뛰고 결제될 수 없다
    assert ok("awaiting_approval", "awaiting_payment", "guardian") and not ok("awaiting_approval", "awaiting_payment", "customer")
    assert ok("paid", "canceled", "customer") and not ok("accepted", "canceled", "customer")     # 접수 뒤에는 직접 취소 불가
    assert S.customer_can_cancel("paid") and not S.customer_can_cancel("cooking")
    # D16: 접수 전에는 바로 취소, 접수 뒤에는 취소 요청, 조리 시작 뒤에는 음식점·운영자만
    assert [S.cancel_mode(s) for s in ("awaiting_approval", "awaiting_payment", "paid", "accepted", "cooking", "ready", "delivering", "delivered")] == \
        ["direct", "direct", "direct", "request", "none", "none", "none", "none"]
    assert ok("accepted", "canceled", "merchant") and ok("cooking", "canceled", "merchant") and ok("cooking", "canceled", "admin")
    assert not ok("cooking", "canceled", "customer") and not ok("cooking", "canceled", "guardian")
    assert ok("paid", "canceled", "system")                               # D22: 음식점이 5분 안에 접수하지 않으면 자동 취소
    assert ok("ready", "delivering", "delivery_adapter", "delivery") and not ok("ready", "delivering", "delivery_adapter", "pickup")
    assert ok("ready", "picked_up", "merchant", "pickup") and not ok("ready", "picked_up", "merchant", "delivery")
    # 시간이 지났다고 저절로 넘어가는 길은 demo_auto(데모 자동 진행)뿐이고, system 은 진행 단계를 올릴 수 없다
    assert not any(a == "system" for (f, to), actors in S.TRANSITIONS.items() for a in actors
                   if to in ("accepted", "cooking", "ready", "delivering", "delivered", "picked_up", "paid"))
    assert S.needs_refund("paid", "canceled") and S.needs_refund("accepted", "canceled")
    assert S.needs_refund("paid", "store_rejected") and not S.needs_refund("awaiting_payment", "canceled")
    assert [S.child_request_status(s) for s in ("awaiting_approval", "awaiting_payment", "approval_rejected", "approval_expired", "cooking")] == \
        ["requested", "approved", "rejected", "expired", "ordered"]


def _order(api, status="paid", **kw):
    fam = api.family(seniors=1)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "들깨미역국 정식", 8500)
    o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status=status, **kw)
    return fam, shop, o


def test_full_delivery_path_writes_history_and_events(api, db):
    fam, shop, o = _order(api, "awaiting_payment")
    assert api.events(shop, types=("order.created", "order.status_changed")) == []       # 결제 전 주문은 가게에 보이지 않는다
    steps = [("paid", "payment", None), ("accepted", "merchant", shop.user_id), ("cooking", "merchant", shop.user_id),
             ("ready", "merchant", shop.user_id), ("delivering", "delivery_adapter", None), ("delivered", "delivery_adapter", None)]
    for to, actor, uid in steps:
        out = order_status.transition(db, o["id"], to, actor_type=actor, actor_user_id=uid, est_prep_minutes=15 if to == "accepted" else None)
        assert out["to"] == to and out["refund_pending"] is False
    row = db.execute("SELECT * FROM orders WHERE id = ?", (o["id"],)).fetchone()
    assert (row["status"], row["est_prep_minutes"], row["refund_pending"]) == ("delivered", 15, 0) and row["est_ready_at"]
    hist = order_status.history(db, o["id"])
    assert [h["status"] for h in hist] == ["awaiting_payment", "paid", "accepted", "cooking", "ready", "delivering", "delivered"]
    assert [h["actor_type"] for h in hist][1:] == [a for _, a, _ in steps] and hist[0]["from"] is None
    # 어르신과 연결된 보호자가 같은 상태를 받는다 — 음식점이 바꾸면 사용자·보호자 화면에 반영(원문 7.3)
    for c in (fam.seniors[0], fam.guardian):
        got = [e["payload"]["status"] for e in api.events(c, types=("order.status_changed",)) if e["payload"]["order_id"] == o["public_id"]]
        assert got == ["paid", "accepted", "cooking", "ready", "delivering", "delivered"]
    shop_events = api.events(shop, types=("order.status_changed",))
    assert [e["payload"]["status"] for e in shop_events][0] == "paid" and shop_events[0]["title"] == "새 주문이 들어왔어요"
    assert all(e["payload"]["is_test"] is True for e in shop_events)


def test_invalid_moves_are_rejected_and_nothing_changes(api, db):
    _fam, shop, o = _order(api, "paid")
    for to, actor in (("cooking", "merchant"), ("delivered", "delivery_adapter"), ("accepted", "customer"), ("paid", "payment")):
        with pytest.raises(ApiError) as e:
            order_status.transition(db, o["id"], to, actor_type=actor)
        assert (e.value.status, e.value.code) == (409, "invalid_transition")
    with pytest.raises(ApiError) as e:
        order_status.transition(db, 999999, "accepted", actor_type="merchant")
    assert e.value.status == 404
    with pytest.raises(ApiError) as e:
        order_status.transition(db, o["id"], "accepted", actor_type="merchant", est_prep_minutes=0)
    assert e.value.code == "invalid_prep_minutes"
    with pytest.raises(ApiError):
        order_status.transition(db, o["id"], "accepted", actor_type="merchant", expect_from="awaiting_payment")
    assert db.execute("SELECT status FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == "paid"
    assert len(order_status.history(db, o["id"])) == 1 and not db.in_transaction


def test_cancel_after_payment_marks_refund_pending(api, db):
    fam, shop, o = _order(api, "paid")
    out = order_status.transition(db, o["id"], "store_rejected", actor_type="merchant", actor_user_id=shop.user_id,
                                  reason_code="sold_out", note="재료가 떨어졌어요")
    assert out["refund_pending"] is True
    row = db.execute("SELECT * FROM orders WHERE id = ?", (o["id"],)).fetchone()
    assert (row["status"], row["refund_pending"], row["cancel_reason_code"], row["canceled_by_user_id"]) == ("store_rejected", 1, "sold_out", shop.user_id)
    ev = [e for e in api.events(fam.seniors[0], types=("order.status_changed",)) if e["payload"]["status"] == "store_rejected"]
    assert ev and ev[0]["notify"] and "가게" in ev[0]["body"]

    _f2, _s2, o2 = _order(api, "awaiting_payment")
    assert order_status.transition(db, o2["id"], "canceled", actor_type="customer")["refund_pending"] is False     # 결제 전 취소는 환불할 것이 없다


def test_pickup_order_ends_with_picked_up(api, db):
    _fam, shop, o = _order(api, "paid", fulfillment="pickup")
    assert o["delivery_fee"] == 0
    for to in ("accepted", "cooking", "ready"):
        order_status.transition(db, o["id"], to, actor_type="merchant")
    with pytest.raises(ApiError):
        order_status.transition(db, o["id"], "delivering", actor_type="delivery_adapter")
    assert order_status.transition(db, o["id"], "picked_up", actor_type="merchant")["to"] == "picked_up"


def test_transition_joins_callers_transaction(api, db):
    """부른 쪽 트랜잭션이 취소되면 상태 변경·기록·이벤트도 같이 취소된다(주문·결제·한도를 한 트랜잭션으로 묶기 위한 성질)."""
    _fam, _shop, o = _order(api, "paid")
    before = db.execute("SELECT count(*) FROM events").fetchone()[0]
    with pytest.raises(RuntimeError):
        with tx(db):
            order_status.transition(db, o["id"], "accepted", actor_type="merchant")
            raise RuntimeError("뒤에서 실패")
    assert db.execute("SELECT status FROM orders WHERE id = ?", (o["id"],)).fetchone()[0] == "paid"
    assert len(order_status.history(db, o["id"])) == 1
    assert db.execute("SELECT count(*) FROM events").fetchone()[0] == before


def test_two_requests_racing_only_one_wins(api, settings):
    """음식점이 접수와 거절을 동시에 눌러도 하나만 반영된다."""
    _fam, _shop, o = _order(api, "paid")
    results, barrier = [], threading.Barrier(8)

    def worker(i):
        conn = app_db.connect(settings.db_path)
        try:
            barrier.wait()
            order_status.transition(conn, o["id"], "accepted" if i % 2 else "store_rejected", actor_type="merchant")
            results.append("ok")
        except ApiError as e:
            results.append(e.code)
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["invalid_transition"] * 7 + ["ok"]
    assert len(order_status.history(api.conn, o["id"])) == 2
