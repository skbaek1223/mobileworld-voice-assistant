"""쿠폰 구조(계약 11.4, FR-030). 소유: backend-engineer (T022).

- 일반 사용자·보호자만. 어르신·아동 화면에는 쿠폰이 없다. 광고성 쿠폰 알림은 보내지 않는다(PR-03).
- 할인 금액은 장바구니 계산(domain.money.coupon_discount)에서 서버가 정한다.
- 데모 쿠폰(지어낸 것, is_demo=1)은 데모 시드가 켜졌을 때만 만든다.
"""
from __future__ import annotations

from ..core import clock, errors
from ..core.db import tx
from .. import seed
from . import cart as cart_svc

DEMO_COUPONS = (
    # (code, name, kind, value, max_discount, min_order_amount)
    ("DEMO1000", "데모 쿠폰 1,000원 할인", "amount", 1000, None, 8000),
    ("DEMOFREE", "데모 쿠폰 배달비 할인", "delivery_fee", 3000, None, 0),
)


def _rows(conn, user_id: int):
    return conn.execute(
        """SELECT uc.id AS uc_id, uc.status AS uc_status, uc.user_id, c.* FROM user_coupons uc JOIN coupons c ON c.id = uc.coupon_id
           WHERE uc.user_id = ? ORDER BY uc.id DESC""", (user_id,)).fetchall()


def list_(conn, actor, *, status: str | None) -> dict:
    if status is not None and status not in ("available", "used", "expired"):
        raise errors.bad_request(fields={"status": "available, used, expired 중 하나예요"})
    out = [cart_svc.coupon_dict(r) for r in _rows(conn, actor.user_id)]
    if status:
        out = [c for c in out if c["status"] == status]
    return {"coupons": out}


def redeem(conn, actor, code: str) -> dict:
    code = (code or "").strip().upper()
    if not code or len(code) > 40:
        raise errors.bad_request(fields={"code": "쿠폰 번호를 다시 확인해 주세요"})
    with tx(conn):
        c = conn.execute("SELECT * FROM coupons WHERE upper(code) = ?", (code,)).fetchone()
        now = clock.now_iso()
        if c is None or not c["active"] or (c["starts_at"] and c["starts_at"] > now):
            raise errors.ApiError(404, "coupon_not_found", "쿠폰 번호를 찾을 수 없어요")
        if c["ends_at"] and c["ends_at"] <= now:
            raise errors.conflict("coupon_ended", "기간이 끝난 쿠폰이에요")
        mine = conn.execute("SELECT count(*) FROM user_coupons WHERE coupon_id = ? AND user_id = ?", (c["id"], actor.user_id)).fetchone()[0]
        if mine >= int(c["per_user_limit"] or 1):
            raise errors.conflict("coupon_already_have", "이미 받은 쿠폰이에요")
        if c["total_limit"] is not None:
            total = conn.execute("SELECT count(*) FROM user_coupons WHERE coupon_id = ?", (c["id"],)).fetchone()[0]
            if total >= c["total_limit"]:
                raise errors.conflict("coupon_ended", "준비한 쿠폰이 모두 나갔어요")
        ucid = conn.execute("INSERT INTO user_coupons(coupon_id, user_id, status, issued_at) VALUES (?,?, 'available', ?)",
                            (c["id"], actor.user_id, now)).lastrowid
        return {"coupon": cart_svc.coupon_dict(cart_svc.coupon_row(conn, ucid, actor.user_id))}


def _seed_demo_coupons(conn, st, ctx) -> None:
    """데모 쿠폰을 만들고 데모 보호자·일반 사용자에게 하나씩 준다(지어낸 데이터, is_demo=1). 여러 번 돌려도 같다."""
    now = clock.now_iso()
    for code, name, kind, value, maxd, mino in DEMO_COUPONS:
        if not conn.execute("SELECT 1 FROM coupons WHERE code = ?", (code,)).fetchone():
            conn.execute("""INSERT INTO coupons(code, name, kind, value, max_discount, min_order_amount, per_user_limit, is_demo, active, created_at)
                            VALUES (?,?,?,?,?,?,1,1,1,?)""", (code, name, kind, value, maxd, mino, now))
    first = conn.execute("SELECT id FROM coupons WHERE code = ?", (DEMO_COUPONS[0][0],)).fetchone()["id"]
    for uid in (ctx.get("guardian"), ctx.get("general")):
        if uid and not conn.execute("SELECT 1 FROM user_coupons WHERE coupon_id = ? AND user_id = ?", (first, uid)).fetchone():
            conn.execute("INSERT INTO user_coupons(coupon_id, user_id, status, issued_at) VALUES (?,?, 'available', ?)", (first, uid, now))


seed.register_demo_seeder(_seed_demo_coupons)
