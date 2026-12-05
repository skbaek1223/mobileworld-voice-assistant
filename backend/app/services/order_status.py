"""주문 상태 바꾸기 — 상태를 바꾸는 코드는 여기 `transition` 하나뿐이다. 소유: backend-engineer.

음식점(접수·거절·조리·완료), 결제(승인·결제 확정·실패), 배달 어댑터(배달 시작·도착), 운영자, 정리 작업이
모두 이 함수를 부른다. 이 함수가 하는 일:
  1) 허용되는 이동인지 검사(app.domain.order_state)  2) orders.status 변경  3) order_status_history 한 줄
  4) 주문한 사람·보호자·가게에 이벤트(알림)  5) 결제 후 취소·거절이면 refund_pending=1
환불 요청(PG 호출)은 하지 않는다 — 부른 쪽이 커밋한 뒤 payment 서비스에 맡긴다.
"""
from __future__ import annotations

from datetime import timedelta

import logging

from ..core import clock, errors, events
from ..core.db import tx
from ..domain import order_state as S

NOTIFY_CUSTOMER = {"awaiting_approval", "awaiting_payment", "accepted", "cooking", "delivering", "delivered", "picked_up", "ready",
                   "approval_rejected", "approval_expired", "payment_failed", "canceled", "store_rejected"}
NOTIFY_RESTAURANT = {"paid": ("새 주문이 들어왔어요", "주문을 확인하고 접수해 주세요"),
                     "canceled": ("주문이 취소됐어요", "접수 전에 주문이 취소됐어요")}


log = logging.getLogger("bapmajung.orders")


def order_feedback(conn, order_id: int, action: str) -> None:
    """추천 학습용 주문·취소 기록(recommendations.record_order_feedback, 같은 트랜잭션). 아동은 개인화 추천을 하지 않으므로 남기지 않는다."""
    o = get_order(conn, order_id)
    u = conn.execute("SELECT role FROM users WHERE id = ?", (o["user_id"],)).fetchone()
    if not u or u["role"] == "child":
        return
    from . import recommendations          # 늦게 가져온다(순환 import 방지)
    mids = [r[0] for r in conn.execute("SELECT menu_id FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))]
    recommendations.record_order_feedback(conn, o["user_id"], mids, action)


def _after_cancel(conn, order_id: int) -> None:
    """취소·거절이 된 트랜잭션 안: 진행 중 테스트 배달 취소(delivery.on_order_canceled), 추천 기록(canceled).
    누가 취소하든(고객·보호자·가게·운영자·정리 작업) 여기서 한 번에 부른다. 여러 번 불려도 결과는 같다."""
    from . import delivery
    delivery.on_order_canceled(conn, order_id)
    order_feedback(conn, order_id, "canceled")


def get_order(conn, order_id: int):
    return conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()


def get_order_by_public_id(conn, public_id: str):
    return conn.execute("SELECT * FROM orders WHERE public_id = ?", (public_id,)).fetchone()


def _emit(conn, o, frm: str | None, to: str) -> None:
    aud = events.order_audience(conn, o["id"])
    payload = {"order_id": o["public_id"], "from": frm, "status": to, "is_test": True}
    events.emit(conn, "order.status_changed" if frm else "order.created", user_ids=aud["user_ids"], payload=payload, order_id=o["id"],
                notify=to in NOTIFY_CUSTOMER, title=S.STATUS_LABELS[to], body=S.STATUS_DESC[to])
    # 가게에는 결제가 끝난 주문만 보인다(결제 설계 7-2: 음식점에 주문이 넘어가는 것은 paid 부터)
    if to in S.PAID_STATES or (frm in S.PAID_STATES and to in ("canceled", "store_rejected")):
        t = NOTIFY_RESTAURANT.get(to)
        events.emit(conn, "order.status_changed", restaurant_id=aud["restaurant_id"], payload=payload, order_id=o["id"],
                    notify=bool(t), title=t[0] if t else None, body=t[1] if t else None)


def record_created(conn, order_id: int, *, actor_type: str, actor_user_id: int | None) -> None:
    """주문을 처음 만든 직후(같은 트랜잭션) 한 번 부른다: 기록 첫 줄 + 이벤트."""
    o = get_order(conn, order_id)
    conn.execute("INSERT INTO order_status_history(order_id, from_status, to_status, actor_type, actor_user_id, created_at) VALUES (?,?,?,?,?,?)",
                 (order_id, None, o["status"], actor_type, actor_user_id, clock.now_iso()))
    _emit(conn, o, None, o["status"])


def transition(conn, order_id: int, to_status: str, *, actor_type: str, actor_user_id: int | None = None,
               reason_code: str | None = None, note: str | None = None, est_prep_minutes: int | None = None,
               expect_from: str | tuple | None = None) -> dict:
    """주문 상태를 바꾼다. 부른 쪽의 트랜잭션에 얹힌다(없으면 스스로 연다).

    예외: 404 order 없음 / 409 invalid_transition(허용되지 않는 이동, 또는 그 사이 다른 요청이 먼저 바꿈).
    돌려주는 값: {"order_id", "public_id", "from", "to", "refund_pending"}
    """
    if to_status not in S.STATUSES or actor_type not in S.ACTOR_TYPES:
        raise ValueError("모르는 상태 또는 주체: %s / %s" % (to_status, actor_type))
    with tx(conn):
        o = get_order(conn, order_id)
        if not o:
            raise errors.not_found("주문을 찾을 수 없어요")
        frm = o["status"]
        if expect_from is not None and frm not in ((expect_from,) if isinstance(expect_from, str) else tuple(expect_from)):
            raise errors.conflict("invalid_transition", "주문 상태가 이미 바뀌었어요. 화면을 새로 고쳐 주세요")
        if not S.can_transition(frm, to_status, actor_type, o["fulfillment"]):
            raise errors.conflict("invalid_transition", "지금은 그렇게 바꿀 수 없어요")
        now = clock.now()
        now_s = clock.iso(now)
        sets, params = ["status = ?", "status_changed_at = ?", "updated_at = ?"], [to_status, now_s, now_s]
        refund = S.needs_refund(frm, to_status)
        if refund:
            sets.append("refund_pending = 1")
        if to_status in ("canceled", "store_rejected"):
            sets += ["canceled_at = ?", "canceled_by_user_id = ?", "cancel_reason_code = ?", "cancel_reason_text = ?"]
            params += [now_s, actor_user_id, reason_code, note]
        if to_status == "accepted" and est_prep_minutes is not None:
            if not (1 <= int(est_prep_minutes) <= 180):
                raise errors.bad_request("invalid_prep_minutes", "예상 조리 시간은 1분에서 180분 사이로 넣어 주세요")
            sets += ["est_prep_minutes = ?", "est_ready_at = ?"]
            params += [int(est_prep_minutes), clock.iso(now + timedelta(minutes=int(est_prep_minutes)))]
        cur = conn.execute(f"UPDATE orders SET {', '.join(sets)} WHERE id = ? AND status = ?", params + [order_id, frm])
        if cur.rowcount != 1:
            raise errors.conflict("invalid_transition", "주문 상태가 이미 바뀌었어요. 화면을 새로 고쳐 주세요")
        conn.execute(
            "INSERT INTO order_status_history(order_id, from_status, to_status, actor_type, actor_user_id, reason_code, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (order_id, frm, to_status, actor_type, actor_user_id, reason_code, note, now_s))
        _emit(conn, o, frm, to_status)
        if to_status in ("canceled", "store_rejected"):
            _after_cancel(conn, order_id)
        return {"order_id": order_id, "public_id": o["public_id"], "from": frm, "to": to_status, "refund_pending": bool(refund or o["refund_pending"])}


def history(conn, order_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
    return [{"from": r["from_status"], "status": r["to_status"], "label": S.STATUS_LABELS[r["to_status"]], "actor_type": r["actor_type"],
             "reason_code": r["reason_code"], "at": r["created_at"], "demo_auto": r["actor_type"] == "demo_auto"} for r in rows]
