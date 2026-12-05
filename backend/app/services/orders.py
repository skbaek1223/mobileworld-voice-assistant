"""주문 만들기·보기·취소·확인·다시 주문(계약 11.2). 소유: backend-engineer (T022).

주문 만들기 순서(아키텍처 4절, 계약 3.1):
  ┌ 트랜잭션(BEGIN IMMEDIATE) ─ 멱등키 → 장바구니 다시 검사 → 금액 계산 → orders·order_items 넣기
  │   → limits.check_and_reserve(막히면 LimitBlocked → 전부 되돌리고 order_failures 에 기록)
  │   → 승인 필요하면 awaiting_approval + approvals.create_for_order → record_created → 장바구니 비우기
  └ 커밋 → payments.after_order_created(트랜잭션 밖) → 멱등 응답 저장
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from ..core import access, clock, errors, events, idempotency, runtime_settings, security
from ..core.contracts import LimitBlocked, OrderDraft
from ..core.db import tx
from ..domain import money
from ..domain import order_state as S
from . import cart as cart_svc
from . import order_status

log = logging.getLogger("bapmajung.orders")

CANCEL_REASONS = ("changed_mind", "wrong_order", "too_long", "etc")
STALE_IN_PROGRESS_SEC = 60          # 처리 중 표시가 이보다 오래 남았는데 주문이 있으면(서버가 중간에 멈춘 경우) 그 주문으로 마무리한다


# ---------------------------------------------------------------- 보기
def _user_brief(conn, uid: int | None) -> dict | None:
    if uid is None:
        return None
    u = conn.execute("SELECT id, display_name FROM users WHERE id = ?", (uid,)).fetchone()
    return {"id": u["id"], "display_name": u["display_name"]} if u else None


def cancel_mode(conn, status: str) -> str:
    mode = S.cancel_mode(status)
    if mode == "request" and runtime_settings.get(conn, "cancel_after_accept") != "request":
        return "none"
    return mode


def _payment_next_action(status: str) -> str:
    return {"pending": "open_checkout", "confirming": "wait", "unknown": "wait"}.get(status, "none")


def serialize(conn, o, *, short: bool = False) -> dict:
    r = conn.execute("SELECT id, name, status FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
    rows = conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall()
    out = {
        "id": o["public_id"], "status": o["status"], "status_label": S.STATUS_LABELS[o["status"]], "status_desc": S.STATUS_DESC[o["status"]],
        "timeline_step": S.TIMELINE_STEP.get(o["status"]), "is_active": S.is_active(o["status"]), "is_test": True,
        "user": _user_brief(conn, o["user_id"]), "placed_by": _user_brief(conn, o["placed_by_user_id"]),
        "ordered_by": o["ordered_by"], "via": o["via"],
        "restaurant": {"id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo"},
        "fulfillment": o["fulfillment"],
        "amounts": {"items_amount": o["items_amount"], "delivery_fee": o["delivery_fee"], "discount_amount": o["discount_amount"],
                    "total_amount": o["total_amount"]},
        "cancel_mode": cancel_mode(conn, o["status"]), "refund_pending": bool(o["refund_pending"]),
        "created_at": o["created_at"], "updated_at": o["updated_at"],
    }
    if short:
        out["items"] = [{"name": i["menu_name"], "quantity": i["quantity"]} for i in rows]
        return out
    out["items"] = [{"menu_id": i["menu_id"], "name": i["menu_name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                     "options": json.loads(i["options_json"] or "[]"), "options_amount": i["options_amount"], "line_amount": i["line_amount"]}
                    for i in rows]
    deadline = None
    if o["status"] == "paid":
        deadline = clock.iso(clock.parse(o["status_changed_at"]) + timedelta(minutes=int(runtime_settings.get(conn, "merchant_accept_timeout_min"))))
    out.update({
        "address_text": o["address_snapshot"], "request_note": o["request_note"], "est_prep_minutes": o["est_prep_minutes"],
        "est_ready_at": o["est_ready_at"], "accept_deadline_at": deadline,
        "cancel_request": ({"status": o["cancel_request_status"], "requested_at": o["cancel_requested_at"], "reason": o["cancel_request_reason"],
                            "resolved_at": o["cancel_request_resolved_at"]} if o["cancel_request_status"] else None),
        "cancel": ({"reason_code": o["cancel_reason_code"], "reason_text": o["cancel_reason_text"], "at": o["canceled_at"]}
                   if o["canceled_at"] else None),
        "acknowledged_at": o["acknowledged_at"],
        "approval": None, "payment": None, "delivery": None, "review_id": None,
        "history": order_status.history(conn, o["id"]),
    })
    a = conn.execute("SELECT public_id, status, expires_at, reasons_json FROM approval_requests WHERE order_id = ? ORDER BY id DESC LIMIT 1",
                     (o["id"],)).fetchone()
    if a:
        out["approval"] = {"id": a["public_id"], "status": a["status"], "expires_at": a["expires_at"],
                           "reasons": json.loads(a["reasons_json"] or "[]")}      # T039: 승인 사유(same_item_qty 등)
    p = conn.execute("SELECT public_id, status FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1", (o["id"],)).fetchone()
    if p:
        out["payment"] = {"id": p["public_id"], "status": p["status"], "next_action": _payment_next_action(p["status"])}
    d = conn.execute("SELECT adapter, is_test, status, eta_at FROM deliveries WHERE order_id = ?", (o["id"],)).fetchone()
    if d:
        out["delivery"] = {"adapter": d["adapter"], "is_test": bool(d["is_test"]), "status": d["status"], "eta_at": d["eta_at"]}
    rv = conn.execute("SELECT id FROM reviews WHERE order_id = ? AND status <> 'deleted'", (o["id"],)).fetchone()
    if rv:
        out["review_id"] = rv["id"]
    return out


def load_visible(conn, actor, public_id: str, *, action: str = "view"):
    """주문의 주인·넣은 사람·결제 책임자·연결된 보호자만 본다. 아니면 404(있는지 알려 주지 않는다)."""
    o = order_status.get_order_by_public_id(conn, public_id) if isinstance(public_id, str) else None
    if o is None:
        raise errors.not_found("주문을 찾을 수 없어요")
    if actor.user_id in (o["user_id"], o["placed_by_user_id"], o["payer_user_id"]):
        if actor.user_id != o["user_id"] and actor.role == "guardian" and access.can_view(conn, actor, o["user_id"]):
            # 보호자가 구성원의 주문을 볼 때는 접근 기록을 남긴다
            access.require_view(conn, actor, o["user_id"], "orders", action=action, resource=o["public_id"])
        return o
    if actor.role == "guardian":
        try:
            access.require_view(conn, actor, o["user_id"], "orders", action=action, resource=o["public_id"])
        except errors.ApiError:
            raise errors.not_found("주문을 찾을 수 없어요")
        return o
    raise errors.not_found("주문을 찾을 수 없어요")


def for_viewer(out: dict, actor) -> dict:
    """아이에게 보내는 주문 모양: 결제 id·다음 결제 동작·결제 책임자 정보를 뺀다(T-10). 메뉴 가격은 보인다(D30 카드와 같다)."""
    if actor is None or actor.role != "child":
        return out
    if out.get("payment"):
        out["payment"] = {"status": out["payment"]["status"]}
    out.pop("placed_by", None)
    return out


def get(conn, actor, public_id: str) -> dict:
    with tx(conn):
        return for_viewer(serialize(conn, load_visible(conn, actor, public_id)), actor)


def _kst_day_start_utc(day: str) -> str:
    from datetime import date, datetime
    d = date.fromisoformat(day)
    return clock.iso(datetime(d.year, d.month, d.day, tzinfo=clock.KST))


def list_orders(conn, actor, *, for_user_id: int | None, active: bool | None, status: str | None, date_from: str | None,
                date_to: str | None, limit: int, before: str | None) -> dict:
    with tx(conn):
        subj = access.resolve_subject(conn, actor, for_user_id, "orders", action="view", resource="orders")
        where, params = ["user_id = ?"], [subj]
        if active:
            where.append(f"status IN ({','.join('?' * len(S.IN_PROGRESS))})")
            params += list(S.IN_PROGRESS)
        if status:
            sts = [s for s in status.split(",") if s]
            if any(s not in S.STATUSES for s in sts):
                raise errors.bad_request(fields={"status": "모르는 주문 상태예요"})
            where.append(f"status IN ({','.join('?' * len(sts))})")
            params += sts
        try:
            if date_from:
                where.append("created_at >= ?")
                params.append(_kst_day_start_utc(date_from))
            if date_to:
                from datetime import date
                nxt = (date.fromisoformat(date_to) + timedelta(days=1)).isoformat()
                where.append("created_at < ?")
                params.append(_kst_day_start_utc(nxt))
        except ValueError:
            raise errors.bad_request(fields={"from": "날짜는 YYYY-MM-DD 로 보내 주세요"})
        if before:
            b = conn.execute("SELECT id FROM orders WHERE public_id = ?", (before,)).fetchone()
            if b is None:
                raise errors.bad_request(fields={"before": "모르는 주문 id 예요"})
            where.append("id < ?")
            params.append(b["id"])
        rows = conn.execute(f"SELECT * FROM orders WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", params + [limit + 1]).fetchall()
        return {"orders": [for_viewer(serialize(conn, o, short=True), actor) for o in rows[:limit]], "has_more": len(rows) > limit}


def list_active(conn, actor, *, for_user_id: int | None) -> dict:
    with tx(conn):
        subj = access.resolve_subject(conn, actor, for_user_id, "orders", action="view", resource="orders.active")
        rows = conn.execute(f"SELECT * FROM orders WHERE user_id = ? AND status IN ({','.join('?' * len(S.IN_PROGRESS))}) ORDER BY id DESC",
                            (subj, *S.IN_PROGRESS)).fetchall()
        return {"orders": [for_viewer(serialize(conn, o), actor) for o in rows]}


# ---------------------------------------------------------------- 만들기
def record_failure(conn, *, user_id: int, placed_by_user_id: int, restaurant_id: int | None, code: str, amount: int | None,
                   items: list, via: str) -> None:
    """막힌 주문은 줄을 만들지 않고 order_failures 에 남긴다(개인정보 없이 메뉴 id·수량만)."""
    detail = {"items": [{"menu_id": i["menu_id"], "quantity": i["quantity"]} for i in items]}
    try:
        with tx(conn):
            conn.execute("INSERT INTO order_failures(user_id, placed_by_user_id, restaurant_id, reason_code, amount, detail_json, via, created_at)"
                         " VALUES (?,?,?,?,?,?,?,?)",
                         (user_id, placed_by_user_id, restaurant_id, code, amount, json.dumps(detail), via, clock.now_iso()))
    except Exception:
        log.exception("order_failures 기록 실패")


def _family_id(conn, user_id: int) -> int | None:
    r = conn.execute("SELECT family_id FROM family_members WHERE user_id = ? AND status = 'active' LIMIT 1", (user_id,)).fetchone()
    return r["family_id"] if r else None


def insert_order(conn, ev: cart_svc.Evaluation, *, placed_by_user_id: int, idem_key: str | None, via: str):
    """검사를 통과한 내용으로 orders·order_items 를 넣고 한도 예약·승인 요청까지 한다(부른 쪽 트랜잭션 안).
    LimitBlocked 는 그대로 던진다(부른 쪽이 되돌린다). (order_id, decision, approval_id) 를 돌려준다."""
    limits, approvals, _payments = cart_svc.require_payment_modules()
    spec, r = ev.spec, ev.restaurant
    subj = spec.for_user_id
    amounts = ev.amounts
    now = clock.now_iso()
    pid = security.new_public_id("ord")
    snap = money.snapshot_hash(user_id=subj, restaurant_id=r["id"], fulfillment=spec.fulfillment, lines=ev.lines, amounts=amounts)
    ordered_by = "self" if placed_by_user_id == subj else "guardian"
    fam = _family_id(conn, subj)
    oid = conn.execute(
        """INSERT INTO orders(public_id, user_id, placed_by_user_id, ordered_by, family_id, restaurant_id, fulfillment, status, status_changed_at,
                              items_amount, delivery_fee, discount_amount, total_amount, user_coupon_id, address_id, address_snapshot,
                              request_note, snapshot_hash, idempotency_key, via, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,'awaiting_payment',?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (pid, subj, placed_by_user_id, ordered_by, fam, r["id"], spec.fulfillment, now, amounts["items_amount"], amounts["delivery_fee"],
         amounts["discount_amount"], amounts["total_amount"], spec.user_coupon_id if amounts["discount_amount"] > 0 else None,
         ev.address["id"] if (ev.address is not None and spec.fulfillment == "delivery") else None,
         cart_svc.address_text(ev.address) if spec.fulfillment == "delivery" else None,
         spec.request_note, snap, idem_key, via, now, now)).lastrowid
    for l in ev.lines:
        conn.execute("""INSERT INTO order_items(order_id, menu_id, menu_name, food_category, unit_price, quantity, options_json, options_amount, line_amount)
                        VALUES (?,?,?,?,?,?,?,?,?)""",
                     (oid, l["menu_id"], l["menu_name"], l["food_category"], l["unit_price"], l["quantity"],
                      json.dumps(l["options"], ensure_ascii=False), l["options_amount"], l["line_amount"]))
    order_status.order_feedback(conn, oid, "ordered")          # 추천 기록(같은 트랜잭션)
    draft = OrderDraft(order_id=oid, public_id=pid, user_id=subj, placed_by_user_id=placed_by_user_id, ordered_by=ordered_by,
                       family_id=fam, restaurant_id=r["id"], menu_ids=ev.menu_ids, total_amount=amounts["total_amount"],
                       snapshot_hash=snap, via=via)
    decision = limits.check_and_reserve(conn, draft)
    if decision.payer_user_id is not None:
        conn.execute("UPDATE orders SET payer_user_id = ? WHERE id = ?", (decision.payer_user_id, oid))
    approval_id = None
    if decision.requires_approval:
        # 처음 만드는 줄의 시작 상태를 정하는 것(상태 이동이 아니다 — 기록 첫 줄은 아래 record_created 가 남긴다)
        conn.execute("UPDATE orders SET status = 'awaiting_approval' WHERE id = ?", (oid,))
        approval_id = approvals.create_for_order(conn, draft, decision)
    if amounts["discount_amount"] > 0 and spec.user_coupon_id is not None:
        conn.execute("UPDATE user_coupons SET status = 'used', used_at = ?, order_id = ? WHERE id = ? AND status = 'available'",
                     (now, oid, spec.user_coupon_id))
    order_status.record_created(conn, oid, actor_type="customer" if ordered_by == "self" else "guardian", actor_user_id=placed_by_user_id)
    return oid, decision, approval_id


def after_commit_next(conn, order_id: int, approval_id: str | None, placed_by_user_id: int) -> dict:
    """커밋 뒤 payments.after_order_created 를 불러 화면이 다음에 할 일을 정한다."""
    mods = cart_svc.payment_modules()
    nxt = None
    if mods is not None:
        try:
            nxt = mods[2].after_order_created(order_id, conn=conn)
        except Exception:            # 던지지 않는 약속(3.1). 어겨도 주문은 이미 만들어졌으니 상태로 안내한다
            log.exception("payments.after_order_created 실패 order=%s", order_id)
    o = order_status.get_order(conn, order_id)
    if nxt is not None:
        return {"action": nxt.next_action, "payment_id": nxt.payment_id, "approval_id": nxt.approval_id or approval_id}
    if o["status"] == "awaiting_approval":
        action = "wait_approval"
    elif o["status"] == "awaiting_payment":
        action = "open_checkout" if o["payer_user_id"] == placed_by_user_id else "wait_guardian_payment"
    else:
        action = "none"
    return {"action": action, "payment_id": None, "approval_id": approval_id}


def _finish_stale(conn, actor, endpoint: str, key: str) -> dict | None:
    """처리 중 표시만 남고 응답이 저장되지 않은 경우(서버가 커밋 뒤에 멈춤) — 만들어진 주문으로 응답을 마무리한다."""
    r = conn.execute("SELECT state, created_at FROM api_idempotency WHERE user_id = ? AND endpoint = ? AND idem_key = ?",
                     (actor.user_id, endpoint, key)).fetchone()
    if not r or r["state"] != "in_progress":
        return None
    if (clock.now() - clock.parse(r["created_at"])).total_seconds() < STALE_IN_PROGRESS_SEC:
        return None
    o = conn.execute("SELECT * FROM orders WHERE placed_by_user_id = ? AND idempotency_key = ?", (actor.user_id, key)).fetchone()
    if o is None:
        return None
    nxt = after_commit_next(conn, o["id"], None, actor.user_id)
    body = {"order": serialize(conn, o), "next": nxt}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 201, body)
    return body


def create(conn, actor, *, idem_key: str | None, for_user_id: int | None, confirm: bool, acknowledge_unknown_allergy: bool,
           via: str = "app") -> tuple[int, dict]:
    """POST /api/orders. (HTTP 상태, 응답 본문). 음성 어댑터도 이 함수를 부른다(via='voice')."""
    key = idempotency.check_key(idem_key)
    if not confirm:
        raise errors.bad_request("confirm_required", "주문 내용을 확인한 뒤 주문해 주세요")
    endpoint = "orders.create"
    req = {"for_user_id": for_user_id, "confirm": True, "acknowledge_unknown_allergy": bool(acknowledge_unknown_allergy), "via": via}
    stale = _finish_stale(conn, actor, endpoint, key)
    if stale is not None:
        return 201, stale
    ev = None
    subj = actor.user_id
    try:
        with tx(conn):
            saved = idempotency.begin(conn, actor.user_id, endpoint, key, req)
            if saved:
                return saved.status, saved.body
            subj = cart_svc.resolve_for(conn, actor, for_user_id, log_access=True, action="update")
            ev = cart_svc.evaluate(conn, cart_svc.spec_of(conn, actor.user_id, subj), with_preview=False)
            if ev.problems:
                cart_svc.raise_problem(ev.problems[0])
            if ev.warnings and not acknowledge_unknown_allergy:
                p = dict(ev.warnings[0])
                p["message"] = "알레르기 정보가 확인되지 않은 메뉴가 있어요. 확인한 뒤 다시 주문해 주세요"
                cart_svc.raise_problem(p)
            oid, _decision, approval_id = insert_order(conn, ev, placed_by_user_id=actor.user_id, idem_key=key, via=via)
            cart_svc.empty_after_order(conn, ev.spec.cart_id)
    except errors.ApiError as e:
        if e.status == 409 and e.code not in ("idempotency_in_progress",):
            record_failure(conn, user_id=subj, placed_by_user_id=actor.user_id, restaurant_id=ev.spec.restaurant_id if ev else None,
                           code=e.code, amount=ev.amounts["total_amount"] if ev else None, items=ev.spec.items if ev else [], via=via)
        raise
    nxt = after_commit_next(conn, oid, approval_id, actor.user_id)
    if actor.role == "child":
        nxt = child_next(nxt)
    body = {"order": for_viewer(serialize(conn, order_status.get_order(conn, oid)), actor), "next": nxt}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 201, body)
    return 201, body


def child_next(nxt: dict) -> dict:
    """아이는 결제창을 열지 않는다. 보호자가 결제해야 하면 '기다리기'로 보인다."""
    action = nxt["action"]
    if action in ("open_checkout", "wait_guardian_payment"):
        action = "wait_approval" if nxt.get("approval_id") else "wait_guardian_payment"
    return {"action": action, "payment_id": None, "approval_id": nxt.get("approval_id")}


# ---------------------------------------------------------------- 취소·확인·다시 주문
def _restore_coupon(conn, o) -> None:
    if o["user_coupon_id"] is not None:
        conn.execute("UPDATE user_coupons SET status = 'available', used_at = NULL, order_id = NULL WHERE id = ? AND order_id = ?",
                     (o["user_coupon_id"], o["id"]))


def cancel_direct(conn, o, *, actor_type: str, actor_user_id: int, reason_code: str | None, reason_text: str | None,
                  reason: str = "canceled_by_customer") -> dict:
    """접수 전 바로 취소(부른 쪽 트랜잭션 안). 승인 요청 취소·결제 정리는 payment 접점 함수로."""
    _limits, approvals, payments = cart_svc.require_payment_modules()
    approvals.cancel_for_order(conn, o["id"], reason=reason)
    res = order_status.transition(conn, o["id"], "canceled", actor_type=actor_type, actor_user_id=actor_user_id,
                                  reason_code=reason_code, note=reason_text, expect_from=o["status"])
    payments.on_order_canceled(conn, o["id"], by_user_id=actor_user_id, reason=reason)
    _restore_coupon(conn, o)
    return res


def request_refund_after_commit(order_id: int, *, reason: str, by_user_id: int | None, conn=None) -> None:
    mods = cart_svc.payment_modules()
    if mods is None:
        return
    try:
        mods[2].request_full_refund(order_id, reason=reason, requested_by_user_id=by_user_id, conn=conn)
    except Exception:            # 던지지 않는 약속(3.1). 정리 작업이 refund_pending 을 이어받는다
        log.exception("payments.request_full_refund 실패 order=%s", order_id)


def cancel(conn, actor, public_id: str, *, idem_key: str | None, reason_code: str | None, reason_text: str | None) -> dict:
    key = idempotency.check_key(idem_key)
    if reason_code is not None and reason_code not in CANCEL_REASONS:
        raise errors.bad_request(fields={"reason_code": "고를 수 있는 이유가 아니에요"})
    if reason_text is not None and len(reason_text) > 200:
        raise errors.bad_request(fields={"reason_text": "200자까지 쓸 수 있어요"})
    endpoint = "orders.cancel:" + str(public_id)
    req = {"reason_code": reason_code, "reason_text": reason_text}
    refund_oid = None
    with tx(conn):
        saved = idempotency.begin(conn, actor.user_id, endpoint, key, req)
        if saved:
            return saved.body
        o = load_visible(conn, actor, public_id, action="update")
        if actor.role == "child" and o["user_id"] != actor.user_id:
            raise errors.not_found("주문을 찾을 수 없어요")
        actor_type = "guardian" if (actor.role == "guardian" and actor.user_id != o["user_id"]) else "customer"
        mode = cancel_mode(conn, o["status"])
        if actor.role == "child" and mode != "direct":     # D30: 아이는 가게가 받기 전에만 취소(그 뒤는 보호자가)
            raise errors.conflict("cannot_cancel", "가게가 벌써 음식을 준비하고 있어요. 엄마 아빠에게 말해 주세요")
        if mode == "direct":
            res = cancel_direct(conn, o, actor_type=actor_type, actor_user_id=actor.user_id, reason_code=reason_code, reason_text=reason_text)
            result = "canceled"
            if res["refund_pending"]:
                refund_oid = o["id"]
        elif mode == "request":
            if o["cancel_request_status"] is not None:
                raise errors.conflict("cancel_already_requested", "이미 취소를 요청했어요. 가게의 답을 기다려 주세요")
            now = clock.now_iso()
            cur = conn.execute("""UPDATE orders SET cancel_request_status = 'pending', cancel_requested_at = ?, cancel_requested_by_user_id = ?,
                                  cancel_request_reason = ?, updated_at = ? WHERE id = ? AND status = 'accepted' AND cancel_request_status IS NULL""",
                               (now, actor.user_id, reason_text or reason_code, now, o["id"]))
            if cur.rowcount != 1:
                raise errors.conflict("invalid_transition", "주문 상태가 이미 바뀌었어요. 화면을 새로 고쳐 주세요")
            aud = events.order_audience(conn, o["id"])
            payload = {"order_id": o["public_id"], "status": o["status"], "cancel_request": "pending", "is_test": True}
            events.emit(conn, "order.cancel_requested", restaurant_id=aud["restaurant_id"], payload=payload, order_id=o["id"], notify=True,
                        title="취소 요청이 들어왔어요", body="주문한 분이 취소를 요청했어요. 승인 또는 거절해 주세요")
            events.emit(conn, "order.cancel_requested", user_ids=aud["user_ids"], payload=payload, order_id=o["id"], to_admins=True)
            result = "cancel_requested"
        else:
            raise errors.conflict("cannot_cancel", "음식을 만들기 시작해서 앱에서는 취소할 수 없어요. 문의를 남기거나 보호자에게 도움을 요청해 주세요")
        body = {"order": for_viewer(serialize(conn, order_status.get_order(conn, o["id"])), actor), "result": result}
        idempotency.finish(conn, actor.user_id, endpoint, key, 200, body)
    if refund_oid is not None:
        request_refund_after_commit(refund_oid, reason="canceled_by_customer", by_user_id=actor.user_id, conn=conn)
    return body


def acknowledge(conn, actor, public_id: str) -> dict:
    with tx(conn):
        o = load_visible(conn, actor, public_id)
        if o["user_id"] != actor.user_id:
            raise errors.not_found("주문을 찾을 수 없어요")
        if o["status"] not in S.DONE_OK:
            raise errors.conflict("not_arrived", "아직 음식이 도착하지 않았어요")
        if o["acknowledged_at"] is None:
            now = clock.now_iso()
            conn.execute("UPDATE orders SET acknowledged_at = ?, updated_at = ? WHERE id = ?", (now, now, o["id"]))
            aud = events.order_audience(conn, o["id"])
            others = [u for u in aud["user_ids"] if u != actor.user_id]
            events.emit(conn, "order.acknowledged", user_ids=others, payload={"order_id": o["public_id"], "is_test": True}, order_id=o["id"],
                        notify=True, title="음식을 받았어요", body=f"{actor.display_name}님이 '확인했어요'를 눌렀어요")
        return {"order": for_viewer(serialize(conn, order_status.get_order(conn, o["id"])), actor)}


def _option_ids_by_names(conn, menu_id: int, picked: list) -> list[int] | None:
    ids = []
    for p in picked:
        r = conn.execute("""SELECT o.id FROM menu_options o JOIN menu_option_groups g ON g.id = o.group_id
                            WHERE g.menu_id = ? AND g.name = ? AND o.name = ? AND o.is_available = 1""",
                         (menu_id, p.get("group"), p.get("name"))).fetchone()
        if r is None:
            return None
        ids.append(r["id"])
    return sorted(ids)


def reorder(conn, actor, public_id: str, *, replace: bool) -> dict:
    """지난 주문을 장바구니에 다시 담는다. 지금 주문할 수 없는 항목은 빼고 skipped 에 이유를 적는다."""
    with tx(conn):
        o = load_visible(conn, actor, public_id)
        if actor.user_id not in (o["user_id"], o["placed_by_user_id"]):
            raise errors.not_found("주문을 찾을 수 없어요")
        subj_id = cart_svc.resolve_for(conn, actor, o["user_id"])
        subj = cart_svc.load_subject(conn, subj_id)
        c = cart_svc._cart_row(conn, actor.user_id, subj_id, create=True)
        has_items = conn.execute("SELECT 1 FROM cart_items WHERE cart_id = ? LIMIT 1", (c["id"],)).fetchone() is not None
        if has_items and not replace:
            raise errors.conflict("cart_restaurant_mismatch", "장바구니에 담긴 음식이 있어요. 비우고 다시 담을까요?")
        cart_svc._clear_items(conn, c["id"])
        r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
        skipped, added = [], 0
        for it in conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall():
            m = conn.execute("SELECT * FROM menus WHERE id = ?", (it["menu_id"],)).fetchone() if it["menu_id"] else None
            if m is None:
                skipped.append({"name": it["menu_name"], "reason": "menu_unavailable"})
                continue
            chk = cart_svc.menu_check(conn, m, r, subj)
            if chk["code"]:
                skipped.append({"name": it["menu_name"], "reason": chk["code"]})
                continue
            opt_ids = _option_ids_by_names(conn, m["id"], json.loads(it["options_json"] or "[]"))
            if opt_ids is None or cart_svc.resolve_options(conn, m["id"], opt_ids)[0] is None:
                skipped.append({"name": it["menu_name"], "reason": "option_invalid"})
                continue
            conn.execute("INSERT INTO cart_items(cart_id, menu_id, quantity, options_json, created_at) VALUES (?,?,?,?,?)",
                         (c["id"], m["id"], it["quantity"], json.dumps(opt_ids), clock.now_iso()))
            added += 1
        sets = {"fulfillment": o["fulfillment"]}
        if added:
            sets["restaurant_id"] = r["id"]
        if o["address_id"] is not None:
            sets["address_id"] = o["address_id"]
        cart_svc._touch(conn, c["id"], **sets)
        ev = cart_svc.evaluate(conn, cart_svc.spec_of(conn, actor.user_id, subj_id))
        return {"cart": cart_svc.cart_dict(conn, ev, actor), "skipped": skipped}
