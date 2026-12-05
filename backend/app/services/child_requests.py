"""아동 "먹고 싶어요" 요청(계약 11.3, 아동 UX F1·F2). 소유: backend-engineer (T022).

- 아동은 주문·결제를 하지 않고 요청만 한다. 데이터는 주문과 같은 표(orders)를 쓰고, 아동에게는 줄인 모양(ChildRequest)만 준다.
- 아동 응답에는 금액·결제수단·한도 숫자·보호자 정보가 없다(T-10). 오류 문구도 아동용 짧은 문장이다.
- 요청할 수 있는 메뉴 = 보호자가 허용한 메뉴 중 지금 주문할 수 있고 알레르기 겹침·정보 없음이 아닌 것.
  허용 메뉴 = limits.allowed_menu_ids(허용 목록 모드일 때) 또는, 모드가 'all' 이면 보호자가 고른 limit_allowed_menus 줄
  (T021 메뉴 상세의 아동 판정과 같은 기준). 고른 것이 하나도 없으면 아동에게는 아무것도 보이지 않는다.
"""
from __future__ import annotations

import logging

from ..core import errors, idempotency
from ..core.contracts import LIMIT_BLOCK_CODES
from ..core.db import tx
from ..domain import order_state as S
from . import cart as cart_svc
from . import order_status
from . import orders as orders_svc

log = logging.getLogger("bapmajung.child_requests")

# 아동 문구표(아동 UX 5절). (미취학, 저학년)
TEXT = {
    "sent": ("엄마한테 물어봤어요. 기다려요.", "보호자님께 물어봤어요. 대답을 기다려요."),
    "approved": ("좋대요!", "보호자님이 좋다고 했어요."),
    "rejected": ("오늘은 안 먹기로 했어요. 다른 걸 골라 볼까요?", "이번에는 주문하지 않기로 했어요. 다른 음식을 골라 볼 수 있어요."),
    "limit": ("오늘은 여기까지예요.", "오늘 주문 가능한 금액을 다 썼어요. 내일 다시 볼 수 있어요(보호자님이 정한 날에 따라 달라요)."),
    "closed_time": ("지금은 쉬는 시간이에요.", "지금은 주문 요청을 할 수 없는 시간이에요."),
    "sold_out": ("이 음식은 지금 없어요. 다른 걸 골라요.", "지금은 이 음식을 주문할 수 없어요. 다른 음식을 골라 볼까요?"),
    "expired": ("대답이 없었어요. 나중에 다시 해요.", "시간이 지나서 요청이 끝났어요. 나중에 다시 요청할 수 있어요."),
    "test": ("이건 연습이에요. 진짜 음식은 안 와요.", "테스트 주문이에요. 실제 음식은 배달되지 않아요."),
}
EMPTY_TEXT = ("아직 고를 수 있는 음식이 없어요.", "아직 고를 수 있는 음식이 없어요. 보호자님께 말해 보세요.")
WAIT_TEXT = ("기다리는 요청이 있어요.", "기다리는 요청이 있어요. 대답이 오면 알려 줄게요.")

# 오류 코드 → (아동에게 보내는 코드, message_key)
_CODE_MAP = {
    "menu_not_allowed": ("menu_not_allowed", "sold_out"), "restaurant_not_allowed": ("menu_not_allowed", "sold_out"),
    "allergy_blocked": ("menu_not_allowed", "sold_out"), "allergy_unknown": ("menu_not_allowed", "sold_out"),
    "health_blocked": ("menu_not_allowed", "sold_out"), "price_unknown": ("menu_not_allowed", "sold_out"),
    "option_invalid": ("menu_not_allowed", "sold_out"),
    "sold_out": ("sold_out", "sold_out"), "menu_unavailable": ("sold_out", "sold_out"),
    "restaurant_closed": ("restaurant_closed", "closed_time"), "restaurant_not_orderable": ("restaurant_closed", "closed_time"),
    "delivery_unavailable": ("restaurant_closed", "closed_time"), "pickup_unavailable": ("restaurant_closed", "closed_time"),
    "address_required": ("restaurant_closed", "closed_time"), "out_of_service_area": ("restaurant_closed", "closed_time"),
    "below_minimum": ("restaurant_closed", "closed_time"), "amount_invalid": ("restaurant_closed", "closed_time"),
    "outside_allowed_hours": ("outside_allowed_hours", "closed_time"), "payment_paused": ("payment_paused", "closed_time"),
    "payment_revoked": ("payment_paused", "closed_time"), "no_payer": ("payment_paused", "closed_time"),
    "limit_per_order_exceeded": ("limit_per_order_exceeded", "limit"), "limit_daily_exceeded": ("limit_daily_exceeded", "limit"),
    "limit_weekly_exceeded": ("limit_weekly_exceeded", "limit"), "limit_monthly_exceeded": ("limit_monthly_exceeded", "limit"),
    "re_request_too_soon": ("re_request_too_soon", "sent"), "order_in_progress": ("order_in_progress", "sent"),
}
_STATUS_KEY = {"requested": "sent", "approved": "approved", "ordered": "approved", "rejected": "rejected", "expired": "expired",
               "canceled": "rejected"}


def _band(actor) -> int:
    return 0 if actor.is_preschool else 1


def child_error(actor, code: str, status: int = 409) -> errors.ApiError:
    out_code, key = _CODE_MAP.get(code, ("sold_out", "sold_out"))
    return errors.ApiError(status, out_code, TEXT[key][_band(actor)], extra={"message_key": key})


def child_allowed(conn, child_id: int):
    """아이가 요청할 수 있는 메뉴 id 집합. 결제 쪽 모듈이 없으면 'unavailable'."""
    allowed = cart_svc.allowed_menu_ids(conn, child_id)
    if allowed is None:
        allowed = {r[0] for r in conn.execute("SELECT menu_id FROM limit_allowed_menus WHERE member_user_id = ?", (child_id,))}
    return allowed


def _menu_rows(conn, ids):
    if not ids:
        return []
    ids = list(ids)
    return conn.execute(f"SELECT * FROM menus WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()


def _allowed_sorted(conn, child_id: int, allowed) -> list:
    """허용 메뉴를 보호자가 정한 순서대로(limit_allowed_menus.sort_order). 그 표에 없으면 id 순."""
    order = {r["menu_id"]: r["sort_order"] for r in conn.execute("SELECT menu_id, sort_order FROM limit_allowed_menus WHERE member_user_id = ?",
                                                                 (child_id,))}
    return sorted(_menu_rows(conn, allowed), key=lambda m: (order.get(m["id"], 10 ** 6), m["id"]))


def menus(conn, actor) -> dict:
    with tx(conn):
        subj = cart_svc.load_subject(conn, actor.user_id)
        allowed = child_allowed(conn, actor.user_id)
        out, first = [], None
        if allowed != "unavailable":
            for m in _allowed_sorted(conn, actor.user_id, allowed):
                r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
                chk = cart_svc.menu_check(conn, m, r, subj)
                if chk["code"] or chk["warning"]:
                    continue
                if first is None:
                    first = (m, r)
                out.append({"id": m["id"], "name": m["name"], "restaurant_name": r["name"], "image_url": m["image_path"],
                            "image_is_example": bool(m["image_is_example"])})
        orderable_now, key = bool(out), None
        if out and cart_svc.has_active_order(conn, actor.user_id):
            orderable_now, key = False, "sent"
        elif first is not None:
            m, r = first
            p = cart_svc.limit_preview(conn, user_id=actor.user_id, placed_by_user_id=actor.user_id, restaurant_id=r["id"],
                                       menu_ids=[m["id"]], total_amount=int(m["price"] or 0) + int(r["delivery_fee"] or 0))
            if p is not None and not p["allowed"] and p.get("block_code") in ("payment_paused", "payment_revoked", "outside_allowed_hours",
                                                                                "no_payer", "limit_daily_exceeded", "limit_weekly_exceeded",
                                                                                "limit_monthly_exceeded"):
                orderable_now, key = False, _CODE_MAP[p["block_code"]][1]
        body = {"menus": out, "empty_message": None if out else EMPTY_TEXT[_band(actor)], "orderable_now": orderable_now,
                "message_key": key, "is_test": True}
        if key:
            body["message"] = WAIT_TEXT[_band(actor)] if key == "sent" else TEXT[key][_band(actor)]
        return body


def serialize(conn, o, actor=None) -> dict:
    st = S.child_request_status(o["status"])
    items = []
    for i in conn.execute("SELECT oi.menu_id, oi.menu_name, m.image_path FROM order_items oi LEFT JOIN menus m ON m.id = oi.menu_id"
                          " WHERE oi.order_id = ? ORDER BY oi.id", (o["id"],)):
        items.append({"menu_id": i["menu_id"], "name": i["menu_name"], "image_url": i["image_path"]})
    return {"id": o["public_id"], "status": st, "items": items,
            "order_status_label": S.STATUS_LABELS[o["status"]] if st == "ordered" else None,
            "timeline_step": S.TIMELINE_STEP.get(o["status"]) if st == "ordered" else None,
            "message_key": _STATUS_KEY.get(st, "sent"), "is_test": True, "created_at": o["created_at"]}


def _child_spec(conn, actor, m, r) -> cart_svc.Spec:
    """아동 요청은 장바구니 표를 쓰지 않는다. 받는 곳: 아동의 기본 주소(서비스 지역)로 배달, 없으면 포장."""
    a = cart_svc.default_address(conn, actor.user_id)
    fulfillment = "delivery"
    if (a is None or a["service_area_id"] is None or r["delivery_available"] != 1) and r["takeout_available"] == 1:
        fulfillment = "pickup"
    return cart_svc.Spec(user_id=actor.user_id, for_user_id=actor.user_id, restaurant_id=r["id"], fulfillment=fulfillment,
                         address_id=a["id"] if (a is not None and fulfillment == "delivery") else None,
                         items=[{"menu_id": m["id"], "quantity": 1, "option_ids": cart_svc.default_option_ids(conn, m["id"])}])


def create(conn, actor, *, idem_key: str | None, menu_id: int) -> tuple[int, dict]:
    key = idempotency.check_key(idem_key)
    endpoint = "child_requests.create"
    ev, oid = None, None
    try:
        with tx(conn):
            saved = idempotency.begin(conn, actor.user_id, endpoint, key, {"menu_id": menu_id})
            if saved:
                return saved.status, saved.body
            allowed = child_allowed(conn, actor.user_id)
            if allowed == "unavailable":
                raise errors.ApiError(503, "payment_unavailable", TEXT["closed_time"][_band(actor)], extra={"message_key": "closed_time"})
            m = conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone()
            if m is None or m["id"] not in allowed:
                raise child_error(actor, "menu_not_allowed")
            r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
            ev = cart_svc.evaluate(conn, _child_spec(conn, actor, m, r), with_preview=False)
            if ev.problems:
                raise child_error(actor, ev.problems[0]["code"])
            if ev.warnings:
                raise child_error(actor, ev.warnings[0]["code"])
            try:
                oid, _decision, approval_id = orders_svc.insert_order(conn, ev, placed_by_user_id=actor.user_id, idem_key=key, via="app")
            except errors.ApiError as e:
                if e.code in LIMIT_BLOCK_CODES:
                    raise child_error(actor, e.code)
                raise
    except errors.ApiError as e:
        if e.status == 409 and e.code != "idempotency_in_progress":
            orders_svc.record_failure(conn, user_id=actor.user_id, placed_by_user_id=actor.user_id,
                                      restaurant_id=ev.spec.restaurant_id if ev else None, code=e.code,
                                      amount=ev.amounts["total_amount"] if ev else None, items=ev.spec.items if ev else [], via="app")
        raise
    orders_svc.after_commit_next(conn, oid, approval_id, actor.user_id)      # 자동 승인(저학년 설정)이면 여기서 결제까지
    body = {"request": serialize(conn, order_status.get_order(conn, oid))}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 201, body)
    return 201, body


def list_(conn, actor, *, limit: int) -> dict:
    rows = conn.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?", (actor.user_id, limit)).fetchall()
    return {"requests": [serialize(conn, o) for o in rows]}


def _own(conn, actor, public_id: str):
    o = order_status.get_order_by_public_id(conn, public_id)
    if o is None or o["user_id"] != actor.user_id:
        raise errors.not_found("찾을 수 없어요")
    return o


def get(conn, actor, public_id: str) -> dict:
    return {"request": serialize(conn, _own(conn, actor, public_id))}


def cancel(conn, actor, public_id: str) -> dict:
    """승인 전(requested)에만 아이가 스스로 요청을 거둘 수 있다."""
    with tx(conn):
        o = _own(conn, actor, public_id)
        if o["status"] != "awaiting_approval":
            raise errors.ApiError(409, "cannot_cancel", "이미 대답이 온 요청이에요." if actor.is_preschool else "이미 보호자님이 대답한 요청이라 거둘 수 없어요.")
        orders_svc.cancel_direct(conn, o, actor_type="customer", actor_user_id=actor.user_id, reason_code="changed_mind", reason_text=None,
                                 reason="canceled_by_child")
        return {"request": serialize(conn, order_status.get_order(conn, o["id"]))}
