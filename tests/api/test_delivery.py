"""배달(API 계약 15절, T026): 테스트 배달 어댑터, 손으로 넘기기, 잘못된 전이 거부, 연결 오류·배달 불가 지역, 데모 자동 진행."""
import pytest

from app.core import jobs
from app.core.db import tx
from app.services import delivery, order_status
from app.services.delivery_adapters import NOTICE
from app.services.delivery_adapters import test_adapter as the_adapter

from conftest import err


@pytest.fixture(autouse=True)
def _reset_adapter():
    the_adapter().reset()
    yield
    the_adapter().reset()


def _setup(api, status="ready", fulfillment="delivery", in_area=None, **shop_kw):
    fam = api.family(seniors=1)
    shop = api.merchant(**shop_kw)
    mid = api.menu(shop.restaurant_id, "들깨미역국 정식", 8500)
    o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status=status, fulfillment=fulfillment)
    if in_area is not None:
        aid = api.address(fam.seniors[0].user_id, in_area=in_area, created_by=fam.guardian.user_id)
        with tx(api.conn):
            api.conn.execute("UPDATE orders SET address_id = ? WHERE id = ?", (aid, o["id"]))
    return fam, shop, o


def _adv(c, o, to, expect=200):
    return c.request("POST", f"/api/delivery/test/orders/{o['public_id']}/advance", json={"to": to}) if expect is None else \
        c.ok("POST", f"/api/delivery/test/orders/{o['public_id']}/advance", expect, json={"to": to})


def _status(api, o):
    return api.row("SELECT status FROM orders WHERE id = ?", (o["id"],))["status"]


def test_adapters_list_marks_test(api):
    shop, a = api.merchant(), api.admin()
    for c in (shop, a):
        body = c.ok("GET", "/api/delivery/adapters")
        assert body == {"adapters": [{"id": "test", "label": "테스트 배달 어댑터", "is_test": True, "available": True}]}
    r = api.guardian().get("/api/delivery/adapters")
    assert r.status_code == 403 and err(r) == "forbidden_role"


def test_adapter_outage_env_shows_unavailable(api, monkeypatch):
    monkeypatch.setenv("BM_TEST_DELIVERY_OUTAGE", "1")
    assert api.admin().ok("GET", "/api/delivery/adapters")["adapters"][0]["available"] is False


def test_full_manual_flow_by_merchant(api):
    fam, shop, o = _setup(api)
    body = _adv(shop, o, "requested")
    assert body["delivery"]["status"] == "requested" and body["delivery"]["is_test"] is True
    assert body["delivery"]["notice"] == NOTICE and body["delivery"]["external_ref"].startswith("TEST-DLV-")
    assert body["order"]["status"] == "ready"                         # 요청·배차는 주문 상태를 바꾸지 않는다
    assert _adv(shop, o, "assigned")["order"]["status"] == "ready"
    body = _adv(shop, o, "picked_up")
    assert body["order"]["status"] == "delivering" and body["order"]["timeline_step"] == 2
    body = _adv(shop, o, "delivered")
    assert body["delivery"]["status"] == "delivered" and body["order"]["status"] == "delivered"
    assert body["order"]["is_test"] is True
    hist = body["order"]["history"]
    assert [h["status"] for h in hist] == ["ready", "delivering", "delivered"]
    assert all(h["actor_type"] == "delivery_adapter" for h in hist[1:])
    # 어댑터 호출 4번이 모두 기록됐다
    assert api.count("delivery_adapter_calls", "order_id = ? AND ok = 1", (o["id"],)) == 4
    # 주문을 받는 사람들(보호자 포함)과 가게에 delivery.updated 이벤트
    ev = api.events(fam.guardian, types=("delivery.updated",))
    assert [e["payload"]["status"] for e in ev] == ["requested", "assigned", "picked_up", "delivered"]
    assert all(e["payload"]["is_test"] for e in ev)
    assert len(api.events(shop, types=("delivery.updated",))) == 4


def test_assigned_directly_requests_first(api):
    _fam, shop, o = _setup(api)
    body = _adv(shop, o, "assigned")
    assert body["delivery"]["status"] == "assigned"
    assert [r["op"] for r in api.conn.execute("SELECT op FROM delivery_adapter_calls WHERE order_id = ? ORDER BY id", (o["id"],))] == ["request", "advance"]


def test_invalid_transitions_rejected(api):
    _fam, shop, o = _setup(api)
    # 배달 요청 전에 픽업·도착 불가
    for to in ("picked_up", "delivered", "failed"):
        r = _adv(shop, o, to, expect=None)
        assert r.status_code == 409 and err(r) == "invalid_transition", to
    _adv(shop, o, "requested")
    r = _adv(shop, o, "requested", expect=None)                       # 두 번 요청
    assert r.status_code == 409 and err(r) == "invalid_transition"
    r = _adv(shop, o, "delivered", expect=None)                       # 단계 건너뛰기
    assert r.status_code == 409 and err(r) == "invalid_transition"
    _adv(shop, o, "assigned")
    _adv(shop, o, "picked_up")
    _adv(shop, o, "delivered")
    for to in ("requested", "assigned", "picked_up", "delivered", "failed"):   # 도착 뒤에는 아무것도
        r = _adv(shop, o, to, expect=None)
        assert r.status_code == 409 and err(r) == "invalid_transition", to
    assert _status(api, o) == "delivered"
    # 모르는 값·모르는 칸은 400
    r = shop.post(f"/api/delivery/test/orders/{o['public_id']}/advance", json={"to": "teleported"})
    assert r.status_code == 400 and err(r) == "invalid_request"
    r = shop.post(f"/api/delivery/test/orders/{o['public_id']}/advance", json={"to": "assigned", "extra": 1})
    assert r.status_code == 400


def test_not_ready_order_cannot_request_delivery(api):
    _fam, shop, o = _setup(api, status="cooking")
    r = _adv(shop, o, "requested", expect=None)
    assert r.status_code == 409 and err(r) == "invalid_transition"
    assert _status(api, o) == "cooking" and api.count("deliveries") == 0


def test_pickup_order_is_not_delivery_order(api):
    _fam, shop, o = _setup(api, fulfillment="pickup")
    r = _adv(shop, o, "requested", expect=None)
    assert r.status_code == 409 and err(r) == "not_delivery_order"


def test_who_may_advance(api):
    fam, shop, o = _setup(api)
    other = api.merchant()
    r = _adv(other, o, "requested", expect=None)                      # 다른 가게 → 404
    assert r.status_code == 404
    for c in (fam.guardian, fam.seniors[0]):
        r = _adv(c, o, "requested", expect=None)
        assert r.status_code == 403 and err(r) == "forbidden_role"
    assert _adv(api.admin(), o, "requested")["delivery"]["status"] == "requested"   # 운영자는 된다
    r = api.anon().post("/api/delivery/test/orders/ord_nope/advance", json={"to": "requested"})
    assert r.status_code == 401
    r = api.admin().post("/api/delivery/test/orders/ord_nope/advance", json={"to": "requested"})
    assert r.status_code == 404


def test_get_delivery_visibility(api):
    fam, shop, o = _setup(api)
    url = f"/api/orders/{o['public_id']}/delivery"
    assert fam.seniors[0].ok("GET", url) == {"delivery": None, "notice": NOTICE}
    _adv(shop, o, "requested")
    for c in (fam.seniors[0], fam.guardian, shop, api.admin()):
        body = c.ok("GET", url)
        assert body["delivery"]["status"] == "requested" and body["delivery"]["adapter"] == "test" and body["notice"] == NOTICE
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ?", (fam.guardian.user_id, fam.seniors[0].user_id)) >= 1
    for c in (api.guardian(), api.merchant(), api.general()):        # 다른 가족·다른 가게·남 → 404
        assert c.get(url).status_code == 404
    assert api.anon().get(url).status_code == 401


def test_merchant_cannot_see_unpaid_order(api):
    _fam, shop, o = _setup(api, status="awaiting_payment")
    assert shop.get(f"/api/orders/{o['public_id']}/delivery").status_code == 404


def test_connection_error_keeps_order_ready_and_alerts(api):
    fam, shop, o = _setup(api)
    a = api.admin()
    the_adapter().simulate_failure("request")
    r = _adv(shop, o, "requested", expect=None)
    assert r.status_code == 503 and err(r) == "delivery_adapter_error"
    assert _status(api, o) == "ready"
    d = api.row("SELECT * FROM deliveries WHERE order_id = ?", (o["id"],))
    assert d["status"] == "failed" and d["fail_reason"] == "connection_error"
    assert api.count("delivery_adapter_calls", "order_id = ? AND ok = 0", (o["id"],)) == 1
    alerts = api.events(a, types=("admin.alert",))
    assert alerts and alerts[-1]["payload"]["kind"] == "adapter_error" and alerts[-1]["notify"]
    assert any(e["payload"]["status"] == "failed" for e in api.events(shop, types=("delivery.updated",)))
    calls = a.ok("GET", "/api/admin/delivery/calls?ok=false")["calls"]
    assert calls[0]["ok"] is False and calls[0]["op"] == "request" and calls[0]["order_id"] == o["public_id"]
    assert "connection_error" in calls[0]["error"]
    # 화면에서 보이는 배달 정보
    v = fam.guardian.ok("GET", f"/api/orders/{o['public_id']}/delivery")["delivery"]
    assert v["status"] == "failed" and v["fail_reason"] == "connection_error"
    # 다시 요청하면 된다
    body = _adv(shop, o, "requested")
    assert body["delivery"]["status"] == "requested" and body["delivery"]["attempts"] == 2 and body["delivery"]["fail_reason"] is None
    assert len(a.ok("GET", "/api/admin/delivery/calls")["calls"]) == 2


def test_connection_error_on_advance_keeps_states(api):
    _fam, shop, o = _setup(api)
    _adv(shop, o, "assigned")
    the_adapter().simulate_failure("advance")
    r = _adv(shop, o, "picked_up", expect=None)
    assert r.status_code == 503 and err(r) == "delivery_adapter_error"
    assert _status(api, o) == "ready"
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "assigned"
    assert _adv(shop, o, "picked_up")["order"]["status"] == "delivering"


def test_out_of_service_area(api):
    _fam, shop, o = _setup(api, in_area=False)
    a = api.admin()
    r = _adv(shop, o, "requested", expect=None)
    assert r.status_code == 409 and err(r) == "out_of_service_area"
    assert _status(api, o) == "ready"
    d = api.row("SELECT * FROM deliveries WHERE order_id = ?", (o["id"],))
    assert d["status"] == "failed" and d["fail_reason"] == "out_of_service_area"
    alert = api.events(a, types=("admin.alert",))[-1]
    assert alert["payload"] == {"kind": "delivery_failed", "ref": o["public_id"], "reason": "out_of_service_area", "is_test": True}
    assert "테스트 주소" not in (alert["body"] or "")                   # 알림에 주소를 넣지 않는다
    # 서비스 지역 안 주소면 된다
    _f2, shop2, o2 = _setup(api, in_area=True)
    assert _adv(shop2, o2, "requested")["delivery"]["status"] == "requested"


def test_courier_failed_keeps_order_ready_then_admin_cancel(api):
    _fam, shop, o = _setup(api)
    a = api.admin()
    _adv(shop, o, "assigned")
    body = _adv(shop, o, "failed")
    assert body["delivery"]["status"] == "failed" and body["delivery"]["fail_reason"] == "courier_failed"
    assert body["order"]["status"] == "ready"
    assert api.events(a, types=("admin.alert",))[-1]["payload"]["reason"] == "courier_failed"
    # 운영자가 취소 → 결제 후 취소라 환불 표시(환불은 결제 담당)
    res = order_status.transition(api.conn, o["id"], "canceled", actor_type="admin", actor_user_id=a.user_id, reason_code="delivery_failed")
    assert res["refund_pending"] is True


def test_order_cancel_cancels_active_delivery(api):
    _fam, shop, o = _setup(api)
    _adv(shop, o, "assigned")
    order_status.transition(api.conn, o["id"], "canceled", actor_type="admin")
    jobs.run_once("delivery.sync_canceled", api.conn)
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "canceled"
    assert api.row("SELECT op FROM delivery_adapter_calls WHERE order_id = ? ORDER BY id DESC", (o["id"],))["op"] == "cancel"
    jobs.run_once("delivery.sync_canceled", api.conn)                 # 두 번 돌려도 그대로
    assert api.count("delivery_adapter_calls", "order_id = ? AND op = 'cancel'", (o["id"],)) == 1


def test_on_order_canceled_hook_in_caller_transaction(api):
    _fam, shop, o = _setup(api)
    _adv(shop, o, "requested")
    with tx(api.conn):
        order_status.transition(api.conn, o["id"], "canceled", actor_type="merchant")
        delivery.on_order_canceled(api.conn, o["id"])
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "canceled"


def test_request_delivery_function_commits_failure_record(api):
    _fam, _shop, o = _setup(api)
    the_adapter().simulate_failure("request")
    from app.services.delivery_adapters import AdapterError
    with pytest.raises(AdapterError):
        delivery.request_delivery(api.conn, o["id"], actor_type="merchant")
    assert not api.conn.in_transaction
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "failed"
    assert delivery.request_delivery(api.conn, o["id"], actor_type="merchant")["status"] == "requested"


# ---------------------------------------------------------------- 데모 자동 진행
def test_demo_auto_progress_follows_plan(api, clock):
    fam, shop, o = _setup(api, status="paid", demo_auto_progress=1)
    run = lambda: jobs.run_once("delivery.demo_auto", api.conn)       # noqa: E731
    run()
    assert _status(api, o) == "accepted"
    clock.advance(seconds=9)
    run()
    assert _status(api, o) == "accepted"                              # 10초 전에는 그대로
    clock.advance(seconds=1)
    run()
    assert _status(api, o) == "cooking"
    clock.advance(seconds=8)
    run()
    assert _status(api, o) == "ready"
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "assigned"
    clock.advance(seconds=2)
    run()
    assert _status(api, o) == "delivering"
    clock.advance(seconds=10)
    run()
    assert _status(api, o) == "delivered"
    hist = fam.seniors[0].ok("GET", f"/api/orders/{o['public_id']}/delivery")
    assert hist["delivery"]["status"] == "delivered" and hist["delivery"]["is_test"]
    rows = api.conn.execute("SELECT to_status, actor_type FROM order_status_history WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall()
    assert [r["to_status"] for r in rows] == ["paid", "accepted", "cooking", "ready", "delivering", "delivered"]
    assert all(r["actor_type"] == "demo_auto" for r in rows[1:])
    run()                                                             # 끝난 주문은 건드리지 않는다
    assert _status(api, o) == "delivered"


def test_demo_auto_catches_up_in_one_run(api, clock):
    _fam, _shop, o = _setup(api, status="paid", demo_auto_progress=1)
    clock.advance(seconds=31)
    jobs.run_once("delivery.demo_auto", api.conn)
    assert _status(api, o) == "delivered"


def test_demo_auto_pickup(api, clock):
    _fam, _shop, o = _setup(api, status="paid", fulfillment="pickup", demo_auto_progress=1)
    clock.advance(seconds=31)
    jobs.run_once("delivery.demo_auto", api.conn)
    assert _status(api, o) == "picked_up" and api.count("deliveries") == 0


def test_no_time_progress_without_switch(api, clock):
    _f1, _s1, o1 = _setup(api, status="paid")                                     # demo 가게지만 스위치 꺼짐
    fam2, shop2 = api.family(seniors=1), api.merchant(status="partner")            # 제휴 가게
    o2 = api.order(fam2.seniors[0].user_id, shop2.restaurant_id, [(api.menu(shop2.restaurant_id, "죽", 7000), 1)], status="paid")
    clock.advance(minutes=5)
    jobs.run_once("delivery.demo_auto", api.conn)
    assert _status(api, o1) == "paid" and _status(api, o2) == "paid"


def test_demo_auto_stops_on_delivery_failure(api, clock):
    _fam, _shop, o = _setup(api, status="paid", demo_auto_progress=1)
    the_adapter().simulate_failure("request")
    clock.advance(seconds=31)
    jobs.run_once("delivery.demo_auto", api.conn)
    assert _status(api, o) == "ready"
    assert api.row("SELECT status FROM deliveries WHERE order_id = ?", (o["id"],))["status"] == "failed"
    clock.advance(seconds=30)
    jobs.run_once("delivery.demo_auto", api.conn)                     # 자동으로 다시 요청하지 않는다
    assert _status(api, o) == "ready"
    assert api.count("delivery_adapter_calls", "order_id = ? AND op = 'request'", (o["id"],)) == 1


def test_admin_calls_paging_and_roles(api):
    _fam, shop, o = _setup(api)
    for to in ("requested", "assigned", "picked_up"):
        _adv(shop, o, to)
    a = api.admin()
    first = a.ok("GET", "/api/admin/delivery/calls?limit=2")
    assert len(first["calls"]) == 2 and first["has_more"] is True
    rest = a.ok("GET", f"/api/admin/delivery/calls?limit=2&before={first['calls'][-1]['id']}")
    assert len(rest["calls"]) == 1 and rest["has_more"] is False
    assert all(c["is_test"] for c in first["calls"] + rest["calls"])
    assert shop.get("/api/admin/delivery/calls").status_code == 403
