"""주문 API(계약 11.2) — T022.

결제 쪽 접점 함수(계약 3.1: limits·approvals·payments)는 payment-engineer 가 동시에 만들고 있어서, 여기서는
테스트 전용 가짜(FakePay)를 `services.cart.payment_modules` 에 끼워 주문 쪽 동작만 검증한다.
진짜 모듈과 합친 검사(동시 주문 2개가 한도를 넘지 못함 등)는 QA 단계에서 다시 돈다. 맨 아래 한 개는 진짜 모듈이 있을 때만 돈다.
"""
from __future__ import annotations

import json

import pytest

from app.core import clock as app_clock
from app.core.contracts import LimitBlocked, LimitDecision, LimitPreview, PaymentNext
from app.core.db import connect, tx
from app.services import cart as cart_svc
from app.services import order_status
from conftest import err


class FakePay:
    """limits·approvals·payments 세 모듈 역할을 한 객체가 한다(테스트 전용, 실제 결제 없음)."""

    def __init__(self, db_path):
        self.db_path = db_path
        self.calls: list[tuple] = []
        self.block: str | None = None              # 이 코드로 LimitBlocked
        self.require_approval: bool | None = None  # None = 아이면 승인 필요
        self.auto_pay = False                      # after_order_created 에서 바로 paid
        self.allowed: dict = {}                    # user_id → 허용 메뉴 id 집합

    # ---- limits
    def check_and_reserve(self, conn, draft):
        assert conn.in_transaction, "주문 트랜잭션 안에서 불러야 한다"
        self.calls.append(("reserve", draft))
        if self.block:
            raise LimitBlocked(self.block, "막혔어요")
        payer = self._payer(conn, draft.user_id)
        need = self.require_approval if self.require_approval is not None else self._role(conn, draft.user_id) == "child"
        return LimitDecision(reservation_id=len(self.calls), payer_user_id=payer,
                             payment_mode="stored_method" if payer != draft.placed_by_user_id else "guardian_present",
                             requires_approval=need, approval_reasons=("child_always",) if need else (), remaining=None,
                             expires_at=app_clock.now_iso())

    def preview(self, conn, *, user_id, placed_by_user_id, restaurant_id, menu_ids, total_amount):
        self.calls.append(("preview", user_id, total_amount))
        need = self.require_approval if self.require_approval is not None else self._role(conn, user_id) == "child"
        return LimitPreview(allowed=self.block is None, block_code=self.block, requires_approval=need,
                            approval_reasons=("threshold",) if need else (), payer_user_id=None, payment_mode="stored_method",
                            remaining={"per_order": None, "daily": 50000, "weekly": None, "monthly": None})

    def allowed_menu_ids(self, conn, user_id, restaurant_id=None):
        return self.allowed.get(user_id)

    # ---- approvals
    def create_for_order(self, conn, draft, decision):
        self.calls.append(("approval", draft.order_id))
        return "apr_fake%d" % draft.order_id

    def cancel_for_order(self, conn, order_id, *, reason):
        self.calls.append(("approval_cancel", order_id, reason))

    # ---- payments
    def after_order_created(self, order_id, conn=None):
        self.calls.append(("after_created", order_id))
        conn = connect(self.db_path)          # 다른 연결에서 주문이 보여야 한다 = 커밋 뒤에 불렸다
        try:
            o = order_status.get_order(conn, order_id)
            assert o is not None, "after_order_created 는 주문 트랜잭션을 커밋한 뒤에 불러야 한다"
            if o["status"] == "awaiting_approval":
                return PaymentNext("wait_approval", None, "apr_fake%d" % order_id)
            if self.auto_pay:
                order_status.transition(conn, order_id, "paid", actor_type="payment")
                return PaymentNext("none", "pay_fake%d" % order_id)
            return PaymentNext("open_checkout" if o["payer_user_id"] == o["placed_by_user_id"] else "wait_guardian_payment",
                               "pay_fake%d" % order_id)
        finally:
            conn.close()

    def on_order_canceled(self, conn, order_id, *, by_user_id, reason):
        assert conn.in_transaction
        self.calls.append(("on_canceled", order_id, reason))

    def request_full_refund(self, order_id, *, reason, requested_by_user_id, conn=None):
        self.calls.append(("refund", order_id, reason))
        return {"refund_id": "rfd_fake", "status": "processing"}

    # ---- 도우미
    @staticmethod
    def _role(conn, uid):
        return conn.execute("SELECT role FROM users WHERE id = ?", (uid,)).fetchone()[0]

    @staticmethod
    def _payer(conn, uid):
        from app.core import access
        g = access.guardians_of(conn, uid)
        return g[0] if g else uid

    def names(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def pay(monkeypatch, settings, app):
    fake = FakePay(settings.db_path)
    monkeypatch.setattr(cart_svc, "payment_modules", lambda: (fake, fake, fake))
    return fake


def H(key="k1"):
    return {"Idempotency-Key": key}


def shop(api, **kw):
    rid = api.restaurant(**kw)
    return rid


def ready_general(api, price=8000, qty=2, **menu_kw):
    """일반 사용자 + 주소 + 가게 + 메뉴 + 장바구니에 담김."""
    u = api.general()
    api.address(u.user_id)
    rid = shop(api)
    mid = api.menu(rid, "김치찌개", price, **menu_kw)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": qty})
    return u, rid, mid


def add_allergy(db, user_id, key, status="confirmed"):
    now = app_clock.now_iso()
    with tx(db):
        db.execute("""INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, created_at, updated_at)
                      VALUES (?, 'allergy', ?, 'true', 'guardian_entered', ?, 1, ?, ?)""", (user_id, key, status, now, now))


# ---------------------------------------------------------------- 만들기
def test_order_requires_key_and_confirm(api, pay):
    u, _, _ = ready_general(api)
    assert err(u.post("/api/orders", json={"confirm": True})) == "idempotency_key_required"
    r = u.post("/api/orders", json={}, headers=H())
    assert r.status_code == 400 and err(r) == "confirm_required"
    assert err(u.post("/api/orders", json={"confirm": True, "price": 1}, headers=H("x"))) == "invalid_request"


def test_general_order_created_idempotent(api, pay, db):
    u, rid, mid = ready_general(api)
    b1 = u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("same"))
    o = b1["order"]
    assert o["status"] == "awaiting_payment" and o["is_test"] is True
    assert o["amounts"] == {"items_amount": 16000, "delivery_fee": 2000, "discount_amount": 0, "total_amount": 18000}
    assert o["ordered_by"] == "self" and o["via"] == "app" and o["cancel_mode"] == "direct"
    assert o["items"][0]["line_amount"] == 16000 and o["address_text"].startswith("성북구 안암동")
    assert b1["next"]["action"] == "open_checkout"          # 일반 사용자는 본인이 결제 책임자(D21)
    assert [c for c in pay.names() if c in ("reserve", "after_created")] == ["reserve", "after_created"]
    # 같은 키 + 같은 내용 → 처음 응답 그대로, 주문 1건
    for _ in range(3):
        assert u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H("same")) == b1
    assert api.count("orders", "placed_by_user_id = ?", (u.user_id,)) == 1
    # 같은 키 + 다른 내용 → 422
    r = u.post("/api/orders", json={"confirm": True, "acknowledge_unknown_allergy": True}, headers=H("same"))
    assert r.status_code == 422 and err(r) == "idempotency_key_reused"
    # 장바구니는 비었다
    c = u.ok("GET", "/api/cart")["cart"]
    assert c["items"] == [] and c["checks"]["can_order"] is False
    # 상태 기록 첫 줄 + 이벤트
    assert o["history"][0]["status"] == "awaiting_payment" and o["history"][0]["from"] is None
    assert api.events(u, types=("order.created",))


def test_senior_order_paid_by_guardian(api, pay, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    api.address(s.user_id, created_by=fam.guardian.user_id)
    rid = shop(api)
    mid = api.menu(rid, "된장찌개", 9000, allergens=[])
    pay.auto_pay = True
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    b = s.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H())
    assert b["order"]["status"] == "paid" and b["next"]["action"] == "none"
    row = api.row("SELECT payer_user_id, ordered_by FROM orders WHERE public_id = ?", (b["order"]["id"],))
    assert row["payer_user_id"] == fam.guardian.user_id and row["ordered_by"] == "self"
    assert b["order"]["accept_deadline_at"] is not None       # 가게가 5분 안에 접수해야 하는 시각(D22)
    # 어르신은 진행 중 주문이 있으면 새 주문 불가(D5)
    s.ok("POST", "/api/cart/quick", json={"menu_id": mid})
    r = s.post("/api/orders", json={"confirm": True}, headers=H("second"))
    assert r.status_code == 409 and err(r) == "order_in_progress"


def test_guardian_orders_for_senior_and_approval(api, pay, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    api.address(s.user_id, created_by=g.user_id)
    rid = shop(api)
    mid = api.menu(rid, "죽", 7000, allergens=[])
    g.ok("POST", "/api/cart/items", 201, json={"for_user_id": s.user_id, "menu_id": mid, "quantity": 1})
    pay.require_approval = True
    b = g.ok("POST", "/api/orders", 201, json={"for_user_id": s.user_id, "confirm": True}, headers=H())
    assert b["order"]["status"] == "awaiting_approval" and b["order"]["ordered_by"] == "guardian"
    assert b["next"] == {"action": "wait_approval", "payment_id": None, "approval_id": "apr_fake%d" % api.row(
        "SELECT id FROM orders WHERE public_id = ?", (b["order"]["id"],))["id"]}
    assert "approval" in pay.names()
    # 어르신 본인도 같은 주문을 본다
    assert s.ok("GET", f"/api/orders/{b['order']['id']}")["order"]["placed_by"]["id"] == g.user_id


def test_limit_blocked_records_failure_and_keeps_cart(api, pay):
    u, rid, mid = ready_general(api)
    pay.block = "limit_daily_exceeded"
    r = u.post("/api/orders", json={"confirm": True}, headers=H())
    assert r.status_code == 409 and err(r) == "limit_daily_exceeded"
    assert api.count("orders", "placed_by_user_id = ?", (u.user_id,)) == 0
    f = api.row("SELECT * FROM order_failures WHERE placed_by_user_id = ?", (u.user_id,))
    assert f["reason_code"] == "limit_daily_exceeded" and f["amount"] == 18000
    assert json.loads(f["detail_json"]) == {"items": [{"menu_id": mid, "quantity": 2}]}
    assert len(u.ok("GET", "/api/cart")["cart"]["items"]) == 1     # 장바구니는 그대로
    # 같은 키로 다시 보내면(막힌 응답은 저장되지 않는다) 다시 검사한다
    pay.block = None
    assert u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H())["order"]["status"] == "awaiting_payment"


@pytest.mark.parametrize("case,code", [("sold_out", "sold_out"), ("closed", "restaurant_closed"), ("min", "below_minimum"),
                                       ("area", "out_of_service_area"), ("price", "price_unknown")])
def test_revalidation_codes(api, pay, db, case, code):
    """FR-033: 장바구니에 담은 뒤 조건이 바뀌어도 주문 때 서버가 다시 검사한다."""
    u = api.general()
    aid = api.address(u.user_id, in_area=(case != "area"))
    rid = shop(api, min_order_amount=30000 if case == "min" else 0)
    mid = api.menu(rid, "비빔밥", 9000)
    u.ok("POST", "/api/cart/items", 201, json={"menu_id": mid, "quantity": 1})
    with tx(db):
        if case == "sold_out":
            db.execute("UPDATE menus SET sold_out = 1 WHERE id = ?", (mid,))
        elif case == "closed":
            db.execute("UPDATE restaurants SET open_state = 'closed_today' WHERE id = ?", (rid,))
        elif case == "price":
            db.execute("UPDATE menus SET price = NULL WHERE id = ?", (mid,))
    r = u.post("/api/orders", json={"confirm": True}, headers=H())
    assert r.status_code == 409 and err(r) == code, r.text
    if case == "min":
        assert r.json()["error"]["shortfall"] == 21000
    assert api.count("order_failures", "reason_code = ?", (code,)) == 1
    assert aid


def test_unknown_allergy_needs_ack_for_general_but_blocks_senior(api, pay, db):
    u, rid, mid = ready_general(api)                       # 메뉴 알레르기 정보 없음(기본)
    add_allergy(db, u.user_id, "새우", status="pending_confirmation")   # 확인 대기 중이어도 막는 데 쓴다
    c = u.ok("GET", "/api/cart")["cart"]
    assert c["checks"]["can_order"] is True and c["checks"]["warnings"][0]["code"] == "allergy_unknown"
    assert err(u.post("/api/orders", json={"confirm": True}, headers=H())) == "allergy_unknown"
    u.ok("POST", "/api/orders", 201, json={"confirm": True, "acknowledge_unknown_allergy": True}, headers=H("ack"))
    # 어르신은 확인해도 안 된다
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    api.address(s.user_id)
    add_allergy(db, s.user_id, "땅콩")
    r = s.post("/api/cart/quick", json={"menu_id": mid})
    assert r.status_code == 409 and err(r) == "allergy_unknown"
    # 알레르기 겹침
    mid2 = api.menu(rid, "땅콩조림", 5000, allergens=["땅콩"])
    assert err(s.post("/api/cart/quick", json={"menu_id": mid2})) == "allergy_blocked"
    assert err(fam.guardian.post("/api/cart/items", json={"for_user_id": s.user_id, "menu_id": mid2, "quantity": 1})) == "allergy_blocked"


def test_health_blocked_when_value_over(api, pay, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    api.address(s.user_id)
    rid = shop(api)
    mid = api.menu(rid, "짠 국", 8000, allergens=[])
    now = app_clock.now_iso()
    with tx(db):
        cid = db.execute("SELECT id, limits_json FROM health_conditions WHERE limits_json LIKE '%sodium_mg%' LIMIT 1").fetchone()
        if cid is None:
            db.execute("INSERT INTO health_conditions(id, label, note, limits_json) VALUES ('t_salt', '테스트', '테스트', '{\"sodium_mg\": {\"max\": 600}}')")
            cid = ("t_salt", None)
        db.execute("INSERT INTO menu_nutrition(menu_id, sodium_mg, confidence, updated_at) VALUES (?, 99999, 'low', ?)", (mid, now))
        db.execute("""INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, created_at, updated_at)
                      VALUES (?, 'health_condition', ?, 'true', 'guardian_entered', 'confirmed', 1, ?, ?)""", (s.user_id, cid[0], now, now))
    assert err(s.post("/api/cart/quick", json={"menu_id": mid})) == "health_blocked"


# ---------------------------------------------------------------- 보기
def test_visibility_and_access_log(api, pay, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = shop(api)
    mid = api.menu(rid, "국수", 6000)
    o = api.order(s.user_id, rid, [(mid, 1)], status="paid")
    # 보호자: 연결된 구성원 주문을 보고 접근 기록이 남는다
    before = api.count("access_log")
    assert fam.guardian.ok("GET", f"/api/orders/{o['public_id']}")["order"]["user"]["id"] == s.user_id
    assert api.count("access_log") == before + 1
    lst = fam.guardian.ok("GET", f"/api/orders?for_user_id={s.user_id}")
    assert lst["orders"][0]["id"] == o["public_id"] and "history" not in lst["orders"][0]
    assert lst["orders"][0]["items"] == [{"name": "국수", "quantity": 1}]
    # 다른 가족·일반 사용자는 404, 가게·아이는 403
    other = api.guardian()
    assert other.get(f"/api/orders/{o['public_id']}").status_code == 404
    assert other.get(f"/api/orders?for_user_id={s.user_id}").status_code == 404
    assert api.general().get(f"/api/orders/{o['public_id']}").status_code == 404
    assert api.merchant().get(f"/api/orders/{o['public_id']}").status_code == 403
    kid = api.add_member(fam.guardian, "child")
    assert kid.ok("GET", "/api/orders")["orders"] == []                 # D30(T036): 아이는 본인 주문만
    assert kid.get(f"/api/orders/{o['public_id']}").status_code == 404
    assert kid.get(f"/api/orders?for_user_id={s.user_id}").status_code in (403, 404)
    # 진행 중 목록
    assert [x["id"] for x in s.ok("GET", "/api/orders/active")["orders"]] == [o["public_id"]]


def test_list_filters_and_paging(api, pay):
    u = api.general()
    rid = shop(api)
    mid = api.menu(rid, "밥", 5000)
    ids = [api.order(u.user_id, rid, [(mid, 1)], status=st)["public_id"] for st in ("delivered", "paid", "canceled")]
    page = u.ok("GET", "/api/orders?limit=2")
    assert [o["id"] for o in page["orders"]] == [ids[2], ids[1]] and page["has_more"] is True
    page2 = u.ok("GET", f"/api/orders?limit=2&before={ids[1]}")
    assert [o["id"] for o in page2["orders"]] == [ids[0]] and page2["has_more"] is False
    assert [o["id"] for o in u.ok("GET", "/api/orders?active=true")["orders"]] == [ids[1]]
    assert [o["id"] for o in u.ok("GET", "/api/orders?status=delivered")["orders"]] == [ids[0]]
    assert len(u.ok("GET", "/api/orders?from=2026-12-04&to=2026-12-04")["orders"]) == 3
    assert u.ok("GET", "/api/orders?from=2026-12-05")["orders"] == []
    assert u.get("/api/orders?status=nope").status_code == 400


# ---------------------------------------------------------------- 취소(D16)
def test_cancel_before_payment(api, pay):
    u, _, _ = ready_general(api)
    o = u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H())["order"]
    assert err(u.post(f"/api/orders/{o['id']}/cancel", json={})) == "idempotency_key_required"
    b = u.ok("POST", f"/api/orders/{o['id']}/cancel", json={"reason_code": "changed_mind"}, headers=H("c1"))
    assert b["result"] == "canceled" and b["order"]["status"] == "canceled" and b["order"]["refund_pending"] is False
    assert b["order"]["cancel"]["reason_code"] == "changed_mind"
    assert {"approval_cancel", "on_canceled"} <= set(pay.names()) and "refund" not in pay.names()
    assert u.ok("POST", f"/api/orders/{o['id']}/cancel", json={"reason_code": "changed_mind"}, headers=H("c1")) == b   # 같은 키 → 같은 응답
    r = u.post(f"/api/orders/{o['id']}/cancel", json={}, headers=H("c2"))
    assert r.status_code == 409 and err(r) == "cannot_cancel"
    assert err(u.post(f"/api/orders/{o['id']}/cancel", json={"reason_code": "bad"}, headers=H("c3"))) == "invalid_request"


def test_cancel_paid_refunds_after_commit(api, pay):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = shop(api)
    mid = api.menu(rid, "국밥", 9000)
    o = api.order(s.user_id, rid, [(mid, 1)], status="paid")
    b = fam.guardian.ok("POST", f"/api/orders/{o['public_id']}/cancel", json={"reason_code": "wrong_order"}, headers=H())
    assert b["result"] == "canceled" and b["order"]["refund_pending"] is True
    assert ("refund", o["id"], "canceled_by_customer") in pay.calls
    h = b["order"]["history"][-1]
    assert h["status"] == "canceled" and h["actor_type"] == "guardian"
    # 가게에도 취소가 알려졌다
    shop_user = api.merchant(rid)
    assert api.events(shop_user, types=("order.status_changed",))


def test_cancel_after_accept_is_request_then_none(api, pay):
    u = api.general()
    rid = shop(api)
    mid = api.menu(rid, "국밥", 9000)
    o = api.order(u.user_id, rid, [(mid, 1)], status="accepted")
    m = api.merchant(rid)
    b = u.ok("POST", f"/api/orders/{o['public_id']}/cancel", json={"reason_text": "급한 일이 생겼어요"}, headers=H())
    assert b["result"] == "cancel_requested" and b["order"]["status"] == "accepted"
    assert b["order"]["cancel_request"]["status"] == "pending"
    assert api.events(m, types=("order.cancel_requested",))
    assert err(u.post(f"/api/orders/{o['public_id']}/cancel", json={}, headers=H("again"))) == "cancel_already_requested"
    o2 = api.order(u.user_id, rid, [(mid, 1)], status="cooking")
    r = u.post(f"/api/orders/{o2['public_id']}/cancel", json={}, headers=H("cook"))
    assert r.status_code == 409 and err(r) == "cannot_cancel" and "문의" in r.json()["error"]["message"]
    assert u.ok("GET", f"/api/orders/{o2['public_id']}")["order"]["cancel_mode"] == "none"
    # 운영 설정으로 접수 뒤 취소 요청을 끄면 none
    api.setting("cancel_after_accept", "none")
    o3 = api.order(u.user_id, rid, [(mid, 1)], status="accepted")
    assert u.ok("GET", f"/api/orders/{o3['public_id']}")["order"]["cancel_mode"] == "none"


# ---------------------------------------------------------------- 확인·다시 주문
def test_ack(api, pay):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = shop(api)
    mid = api.menu(rid, "죽", 7000)
    o = api.order(s.user_id, rid, [(mid, 1)], status="delivering")
    assert err(s.post(f"/api/orders/{o['public_id']}/ack")) == "not_arrived"
    with tx(api.conn):
        order_status.transition(api.conn, o["id"], "delivered", actor_type="admin")
    b = s.ok("POST", f"/api/orders/{o['public_id']}/ack")
    assert b["order"]["acknowledged_at"] is not None
    assert api.events(fam.guardian, types=("order.acknowledged",))
    assert fam.guardian.post(f"/api/orders/{o['public_id']}/ack").status_code == 404     # 주인만


def test_reorder_skips_unavailable(api, pay, db):
    u = api.general()
    api.address(u.user_id)
    rid = shop(api)
    m1 = api.menu(rid, "김밥", 4000)
    m2 = api.menu(rid, "라면", 5000)
    o = api.order(u.user_id, rid, [(m1, 2), (m2, 1)], status="delivered")
    with tx(db):
        db.execute("UPDATE menus SET sold_out = 1 WHERE id = ?", (m2,))
    b = u.ok("POST", f"/api/orders/{o['public_id']}/reorder", json={})
    assert [(i["menu_id"], i["quantity"]) for i in b["cart"]["items"]] == [(m1, 2)]
    assert b["skipped"] == [{"name": "라면", "reason": "sold_out"}]
    assert err(u.post(f"/api/orders/{o['public_id']}/reorder", json={})) == "cart_restaurant_mismatch"
    assert u.ok("POST", f"/api/orders/{o['public_id']}/reorder", json={"replace": True})["cart"]["items"][0]["quantity"] == 2


def test_coupon_used_and_restored_on_cancel(api, pay, db):
    u, rid, mid = ready_general(api)
    with tx(db):
        db.execute("INSERT INTO coupons(code, name, kind, value, min_order_amount, created_at) VALUES ('T1000', '테스트', 'amount', 1000, 0, ?)",
                   (app_clock.now_iso(),))
    ucid = u.ok("POST", "/api/coupons/redeem", 201, json={"code": "t1000"})["coupon"]["id"]
    c = u.ok("PUT", "/api/cart", json={"user_coupon_id": ucid})["cart"]
    assert c["amounts"]["discount_amount"] == 1000 and c["amounts"]["total_amount"] == 17000
    o = u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H())["order"]
    assert o["amounts"]["total_amount"] == 17000
    assert api.row("SELECT status FROM user_coupons WHERE id = ?", (ucid,))["status"] == "used"
    u.ok("POST", f"/api/orders/{o['id']}/cancel", json={}, headers=H("c"))
    assert api.row("SELECT status FROM user_coupons WHERE id = ?", (ucid,))["status"] == "available"


def test_payment_modules_missing_gives_503(api, monkeypatch):
    monkeypatch.setattr(cart_svc, "payment_modules", lambda: None)
    u, _, _ = ready_general(api)
    r = u.post("/api/orders", json={"confirm": True}, headers=H())
    assert r.status_code == 503 and err(r) == "payment_unavailable"
    assert api.count("orders") == 0


def test_with_real_payment_modules(api):
    """payment-engineer 의 모듈이 다 있을 때만: 일반 사용자 주문 → 본인 결제(open_checkout)."""
    if cart_svc.payment_modules() is None:
        pytest.skip("결제 접점 모듈(limits·approvals·payments)이 아직 없다 — QA 통합 단계에서 다시 돈다")
    u, _, _ = ready_general(api)
    b = u.ok("POST", "/api/orders", 201, json={"confirm": True}, headers=H())
    assert b["order"]["status"] == "awaiting_payment" and b["next"]["action"] == "open_checkout"
    assert api.count("limit_reservations", "order_id = (SELECT id FROM orders WHERE public_id = ?)", (b["order"]["id"],)) == 1
