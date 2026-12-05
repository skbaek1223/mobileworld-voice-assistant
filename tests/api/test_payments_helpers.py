"""결제 테스트 공용 도우미(payment-engineer). 테스트 함수는 없다.

주문 API(T022)와 상관없이 접점 함수(계약 3.1)를 주문 서비스와 같은 순서로 부른다:
  주문 줄 넣기 → [트랜잭션] limits.check_and_reserve → (필요하면) awaiting_approval + approvals.create_for_order → 커밋
  → payments.after_order_created
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from app.core.contracts import OrderDraft
from app.core.db import tx
from app.services import approvals, limits, payments


def H(key: str) -> dict:
    return {"Idempotency-Key": key}


def place(api, db, user_id: int, rid: int, items, *, placed_by: int | None = None, after: bool = True) -> dict:
    """주문 한 건 + 한도 예약(+ 승인 요청) + 결제 시작. 막히면 LimitBlocked 를 그대로 던진다(예약 없음)."""
    placed_by = placed_by or user_id
    o = api.order(user_id, rid, items, status="awaiting_payment", placed_by=placed_by)
    row = db.execute("SELECT * FROM orders WHERE id = ?", (o["id"],)).fetchone()
    menu_ids = tuple(r[0] for r in db.execute("SELECT menu_id FROM order_items WHERE order_id = ?", (o["id"],)))
    draft = OrderDraft(order_id=o["id"], public_id=o["public_id"], user_id=user_id, placed_by_user_id=placed_by,
                       ordered_by="self" if placed_by == user_id else "guardian", family_id=row["family_id"], restaurant_id=rid,
                       menu_ids=menu_ids, total_amount=row["total_amount"], snapshot_hash=row["snapshot_hash"])
    apr = None
    with tx(db):
        dec = limits.check_and_reserve(db, draft)
        db.execute("UPDATE orders SET payer_user_id = ? WHERE id = ?", (dec.payer_user_id, o["id"]))
        if dec.requires_approval:
            db.execute("UPDATE orders SET status = 'awaiting_approval' WHERE id = ?", (o["id"],))
            apr = approvals.create_for_order(db, draft, dec)
    nxt = payments.after_order_created(o["id"]) if after else None
    return {"id": o["id"], "public_id": o["public_id"], "total": row["total_amount"], "decision": dec, "approval_id": apr, "next": nxt,
            "draft": draft}


def order_status(db, oid: int) -> str:
    return db.execute("SELECT status FROM orders WHERE id = ?", (oid,)).fetchone()[0]


def res_status(db, oid: int) -> str:
    return db.execute("SELECT status FROM limit_reservations WHERE order_id = ?", (oid,)).fetchone()[0]


def pay_row(db, oid: int):
    return db.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY attempt_no DESC LIMIT 1", (oid,)).fetchone()


def confirm_calls(db) -> int:
    return db.execute("SELECT count(*) FROM mock_pg_calls WHERE op = 'confirm'").fetchone()[0]


def checkout(client, payment_view: dict, *, scenario: str = "mock_pm_ok", follow_return: bool = True):
    """모의 결제창에서 [테스트 결제 승인]을 누르고 결제 완료 주소까지 간다. 마지막 응답(302)을 돌려준다."""
    url = payment_view["checkout"]["params"]["url"]
    order_id = parse_qs(urlparse(url).query)["orderId"][0]
    page = client.get(url)
    assert page.status_code == 200 and "실제 결제가 아닙니다" in page.text
    r = client.post("/mockpg/authorize", data={"orderId": order_id, "action": "approve", "scenario": scenario}, follow_redirects=False)
    assert r.status_code == 303, r.text
    if not follow_return:
        return r
    return client.get(r.headers["location"], follow_redirects=False)


def setup_member(api, *, child_band: str | None = None, consent: str | None = None, limits_body: dict | None = None):
    """보호자 + 구성원(어르신 또는 아이) + 주문 가능한 가게·메뉴. consent 를 주면 무인 결제 동의(테스트 토큰)."""
    fam = api.family(seniors=0 if child_band else 1, children=[child_band] if child_band else [])
    g = fam.guardian
    m = fam.children[0] if child_band else fam.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "죽", 8000, allergens=[])
    if child_band:
        # D35: 아이는 보호자가 고른 메뉴만 주문할 수 있다(모드 'all' 이어도). 결제·승인 테스트의 전제로 그 메뉴를 골라 둔다
        g.ok("PUT", f"/api/family/members/{m.member_id}/limits/allowed-menus", json={"menus_mode": "all", "menu_ids": [mid]})
    if consent:
        g.ok("PUT", f"/api/family/members/{m.member_id}/stored-method", json={"agree": True, "test_token": consent})
    if limits_body:
        g.ok("PUT", f"/api/family/members/{m.member_id}/limits", json=limits_body)
    return fam, g, m, rid, mid
