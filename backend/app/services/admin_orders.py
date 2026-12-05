"""운영자: 주문·결제 현황, 주문 취소·취소 요청 처리, 장애·주문 실패 기록, 이용 지표, 음식점별 통계 — 계약 19절. 소유: backend-engineer (T023).

결제·한도·승인 쪽 함수(payment-engineer)는 계약 3절 이름으로 부른다. 그 모듈이 아직 없으면(동시 개발 중) 건너뛰고,
주문에는 refund_pending=1 이 남아 이 화면의 `refund_pending=true` 목록에 보인다(환불이 끝났다고 표시하지 않는다).
"""
from __future__ import annotations

import importlib
import json
import logging

from ..core import audit, clock, errors, events, idempotency
from ..core.db import tx
from ..core.deps import Actor
from ..domain import order_state as S
from ..services import order_status
from .admin import _jload, _user_brief, add_range, clamp_limit, page, time_range

log = logging.getLogger("bapmajung.admin")

CANCEL_REASONS = ("customer_request", "store_issue", "delivery_issue", "payment_issue", "duplicate", "test_cleanup", "etc")
PAID_PAYMENT = ("paid", "partial_refunded")
FAILED_PAYMENT = ("failed", "unknown", "expired")
EVER_PAID_SQL = "(o.status IN ({}) OR EXISTS (SELECT 1 FROM order_status_history h WHERE h.order_id = o.id AND h.to_status = 'paid'))".format(
    ",".join("'%s'" % s for s in S.PAID_STATES))


def _contract_fn(module: str, name: str):
    """다른 담당의 접점 함수(계약 3절). 모듈이 아직 없으면 None."""
    full = f"{__package__}.{module}"
    try:
        mod = importlib.import_module(full)
    except ModuleNotFoundError as exc:
        if exc.name != full:          # 모듈은 있는데 그 안에서 깨졌으면 숨기지 않는다
            raise
        return None
    return getattr(mod, name, None)


# ---------------------------------------------------------------- 모양
def _payment_brief(p) -> dict | None:
    if not p:
        return None
    return {"id": p["public_id"], "status": p["status"], "is_test": True, "provider": p["provider"], "mode": p["mode"], "amount": p["amount"],
            "refunded_amount": p["refunded_amount"], "method_label": p["method_label"], "failure_kind": p["failure_kind"],
            "failure_code": p["failure_code"], "attempt_no": p["attempt_no"], "created_at": p["created_at"], "paid_at": p["paid_at"]}


def _latest_payment(conn, order_id: int):
    return conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY attempt_no DESC, id DESC LIMIT 1", (order_id,)).fetchone()


def order_view(conn, o, *, full: bool = False) -> dict:
    items = conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall()
    r = conn.execute("SELECT id, name, status FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
    d = conn.execute("SELECT * FROM deliveries WHERE order_id = ?", (o["id"],)).fetchone()
    out = {
        "id": o["public_id"], "status": o["status"], "status_label": S.STATUS_LABELS[o["status"]], "status_desc": S.STATUS_DESC[o["status"]],
        "is_active": S.is_active(o["status"]), "is_test": True, "user": _user_brief(conn, o["user_id"]),
        "placed_by": _user_brief(conn, o["placed_by_user_id"]), "payer": _user_brief(conn, o["payer_user_id"]), "ordered_by": o["ordered_by"],
        "via": o["via"], "family_id": o["family_id"],
        "restaurant": {"id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo"} if r else None,
        "fulfillment": o["fulfillment"],
        "amounts": {"items_amount": o["items_amount"], "delivery_fee": o["delivery_fee"], "discount_amount": o["discount_amount"],
                    "total_amount": o["total_amount"]},
        "cancel_mode": S.cancel_mode(o["status"]), "refund_pending": bool(o["refund_pending"]),
        "cancel_request": None if not o["cancel_request_status"] else {
            "status": o["cancel_request_status"], "requested_at": o["cancel_requested_at"], "reason": o["cancel_request_reason"],
            "resolved_at": o["cancel_request_resolved_at"]},
        "cancel": None if not o["canceled_at"] else {"reason_code": o["cancel_reason_code"], "reason_text": o["cancel_reason_text"],
                                                     "at": o["canceled_at"], "by": _user_brief(conn, o["canceled_by_user_id"])},
        "payment": _payment_brief(_latest_payment(conn, o["id"])),
        "delivery": None if not d else {"adapter": d["adapter"], "is_test": bool(d["is_test"]), "status": d["status"], "eta_at": d["eta_at"]},
        "legacy": o["legacy_ref"] is not None, "created_at": o["created_at"], "updated_at": o["updated_at"],
    }
    if full:
        out["items"] = [{"menu_id": i["menu_id"], "name": i["menu_name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                         "options": _jload(i["options_json"], []), "options_amount": i["options_amount"], "line_amount": i["line_amount"]}
                        for i in items]
        out["address_text"] = o["address_snapshot"]
        out["request_note"] = o["request_note"]
        out["est_prep_minutes"], out["est_ready_at"] = o["est_prep_minutes"], o["est_ready_at"]
        out["history"] = order_status.history(conn, o["id"])
        out["payments"] = [_payment_brief(p) for p in conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY attempt_no", (o["id"],))]
        out["refunds"] = [{"id": f["public_id"], "amount": f["amount"], "reason": f["reason"], "status": f["status"], "failure_code": f["failure_code"],
                           "created_at": f["created_at"], "done_at": f["done_at"], "is_test": True}
                          for f in conn.execute("SELECT f.* FROM refunds f JOIN payments p ON p.id = f.payment_id WHERE p.order_id = ? ORDER BY f.id",
                                                (o["id"],))]
        res = conn.execute("SELECT * FROM limit_reservations WHERE order_id = ?", (o["id"],)).fetchone()
        out["limit_reservation"] = None if not res else {"status": res["status"], "amount": res["amount"], "refunded_amount": res["refunded_amount"]}
        ap = conn.execute("SELECT * FROM approval_requests WHERE order_id = ? ORDER BY id DESC LIMIT 1", (o["id"],)).fetchone()
        out["approval"] = None if not ap else {"id": ap["public_id"], "status": ap["status"], "expires_at": ap["expires_at"]}
        out["delivery_calls"] = [{"adapter": c["adapter"], "op": c["op"], "ok": bool(c["ok"]), "error": c["error"], "created_at": c["created_at"]}
                                 for c in conn.execute("SELECT * FROM delivery_adapter_calls WHERE order_id = ? ORDER BY id", (o["id"],))]
    else:
        out["items"] = [{"name": i["menu_name"], "quantity": i["quantity"]} for i in items]
    return out


def _order_or_404(conn, public_id: str):
    o = order_status.get_order_by_public_id(conn, public_id)
    if not o:
        raise errors.not_found("주문을 찾을 수 없어요")
    return o


# ---------------------------------------------------------------- 주문 목록·상세
def list_orders(conn, *, status=None, restaurant_id=None, frm=None, to=None, refund_pending=None, user_id=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        sts = [s.strip() for s in status.split(",") if s.strip()]
        if any(s not in S.STATUSES for s in sts):
            raise errors.bad_request(fields={"status": "없는 주문 상태예요"})
        where.append("o.status IN (%s)" % ",".join("?" * len(sts)))
        p += sts
    if restaurant_id is not None:
        where.append("o.restaurant_id = ?")
        p.append(int(restaurant_id))
    if user_id is not None:
        where.append("(o.user_id = ? OR o.placed_by_user_id = ?)")
        p += [int(user_id)] * 2
    if refund_pending is not None:
        where.append("o.refund_pending = ?")
        p.append(1 if refund_pending else 0)
    lo, hi = time_range(frm, to)
    add_range(where, p, "o.created_at", lo, hi)
    if before:
        b = order_status.get_order_by_public_id(conn, before)
        if not b:
            raise errors.bad_request(fields={"before": "목록에서 받은 주문 id 를 넣어 주세요"})
        where.append("o.id < ?")
        p.append(b["id"])
    rows = conn.execute(f"SELECT o.* FROM orders o WHERE {' AND '.join(where)} ORDER BY o.id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda o: order_view(conn, o))
    return {"orders": items, "has_more": more, "is_test": True}


def get_order(conn, actor: Actor, public_id: str) -> dict:
    o = _order_or_404(conn, public_id)
    with tx(conn):
        for uid in {o["user_id"], o["placed_by_user_id"]}:
            audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=uid, scope="orders",
                             action="view", resource=f"order:{public_id}")
    return {"order": order_view(conn, o, full=True)}


# ---------------------------------------------------------------- 취소·취소 요청
def _after_commit_refund(conn, order_id: int, actor: Actor, reason: str) -> None:
    o = order_status.get_order(conn, order_id)
    if not o["refund_pending"]:
        return
    fn = _contract_fn("payments", "request_full_refund")
    if fn is None:
        log.warning("payments.request_full_refund 가 아직 없어 환불 요청을 건너뜀(주문 %s, refund_pending 유지)", o["public_id"])
        return
    try:
        fn(order_id, reason=reason, requested_by_user_id=actor.user_id, conn=conn)
    except Exception as exc:          # 계약: 던지지 않는다. 던져도 취소는 이미 커밋됐다 — 운영자 화면에 refund_pending 으로 남는다
        log.error("환불 요청 실패(주문 %s): %s", o["public_id"], type(exc).__name__)


def _cancel_in_tx(conn, o, actor: Actor, *, reason_code: str, note: str | None) -> dict:
    """운영자 취소(트랜잭션 안). 결제 전이면 결제·예약 정리, 결제 후면 refund_pending=1(transition 이 표시)."""
    res = order_status.transition(conn, o["id"], "canceled", actor_type="admin", actor_user_id=actor.user_id, reason_code=reason_code,
                                  note=note, expect_from=o["status"])
    fn = _contract_fn("approvals", "cancel_for_order")
    if fn:
        fn(conn, o["id"], reason="admin_canceled")
    fn = _contract_fn("payments", "on_order_canceled")
    if fn:
        fn(conn, o["id"], by_user_id=actor.user_id, reason=reason_code)
    fn = _contract_fn("delivery", "on_order_canceled")          # 진행 중 테스트 배달 취소(안 불러도 배달 정리 작업이 한다)
    if fn:
        fn(conn, o["id"])
    if o["user_coupon_id"] is not None:                          # 쓴 쿠폰 되돌리기(주문 취소와 같은 규칙)
        conn.execute("UPDATE user_coupons SET status = 'available', used_at = NULL, order_id = NULL WHERE id = ? AND order_id = ?",
                     (o["user_coupon_id"], o["id"]))
    if o["cancel_request_status"] == "pending":
        conn.execute("""UPDATE orders SET cancel_request_status = 'approved', cancel_request_resolved_at = ?, cancel_request_resolved_by_user_id = ?
                        WHERE id = ?""", (clock.now_iso(), actor.user_id, o["id"]))
    return res


def cancel_order(conn, actor: Actor, public_id: str, idem_key: str | None, body: dict) -> tuple[int, dict]:
    key = idempotency.check_key(idem_key)
    reason_code = body.get("reason_code")
    if reason_code not in CANCEL_REASONS:
        raise errors.bad_request(fields={"reason_code": "취소 사유를 골라 주세요: " + ", ".join(CANCEL_REASONS)})
    note = (body.get("note") or "").strip()
    if not note or len(note) > 500:
        raise errors.bad_request("invalid_request", "취소 메모를 500자 이하로 적어 주세요", fields={"note": "취소 메모를 적어 주세요"})
    endpoint = f"admin.orders.cancel:{public_id}"
    with tx(conn):
        saved = idempotency.begin(conn, actor.user_id, endpoint, key, {"reason_code": reason_code, "note": note})
        if saved:
            return saved.status, saved.body
        o = _order_or_404(conn, public_id)
        if o["status"] in S.TERMINAL:
            raise errors.conflict("invalid_transition", "이미 끝난 주문이라 취소할 수 없어요")
        _cancel_in_tx(conn, o, actor, reason_code=reason_code, note=note)
        audit.audit(conn, "admin.order.cancel", actor_user_id=actor.user_id, target_type="order", target_id=public_id,
                    detail={"from": o["status"], "reason_code": reason_code})
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=o["user_id"], scope="orders",
                         action="update", resource=f"order:{public_id}")
        body_out = {"order": order_view(conn, order_status.get_order(conn, o["id"]), full=True)}
        idempotency.finish(conn, actor.user_id, endpoint, key, 200, body_out)
    _after_commit_refund(conn, o["id"], actor, "admin_canceled")
    return 200, {"order": order_view(conn, order_status.get_order(conn, o["id"]), full=True)}


def resolve_cancel_request(conn, actor: Actor, public_id: str, approve: bool, note: str | None) -> dict:
    """고객의 취소 요청(D16)을 운영자가 승인(→ 취소 + 환불) 또는 거절(주문 계속)."""
    note = (note or "").strip()[:500] or None
    with tx(conn):
        o = _order_or_404(conn, public_id)
        if o["cancel_request_status"] != "pending":
            raise errors.conflict("no_cancel_request", "기다리는 취소 요청이 없어요")
        now = clock.now_iso()
        if approve:
            if o["status"] in S.TERMINAL:
                raise errors.conflict("invalid_transition", "이미 끝난 주문이에요")
            _cancel_in_tx(conn, o, actor, reason_code="customer_request", note=note or o["cancel_request_reason"])
        else:
            conn.execute("""UPDATE orders SET cancel_request_status = 'rejected', cancel_request_resolved_at = ?, cancel_request_resolved_by_user_id = ?,
                            updated_at = ? WHERE id = ?""", (now, actor.user_id, now, o["id"]))
        status = "approved" if approve else "rejected"
        aud = events.order_audience(conn, o["id"])
        events.emit(conn, "order.cancel_request_resolved", user_ids=aud["user_ids"], order_id=o["id"],
                    payload={"order_id": public_id, "status": status}, notify=True,
                    title="취소 요청이 받아들여졌어요" if approve else "취소 요청이 받아들여지지 않았어요",
                    body="주문을 취소했어요. 결제했다면 환불이 진행돼요" if approve else "주문은 계속 진행돼요. 궁금하면 문의를 남겨 주세요")
        events.emit(conn, "order.cancel_request_resolved", restaurant_id=aud["restaurant_id"], order_id=o["id"],
                    payload={"order_id": public_id, "status": status})
        audit.audit(conn, f"admin.order.cancel_request.{'approve' if approve else 'reject'}", actor_user_id=actor.user_id,
                    target_type="order", target_id=public_id, detail={"order_status": o["status"]})
    if approve:
        _after_commit_refund(conn, o["id"], actor, "customer_request")
    return {"order": order_view(conn, order_status.get_order(conn, o["id"]), full=True)}


# ---------------------------------------------------------------- 결제 현황·일관성
def consistency_violations(conn) -> list[dict]:
    """주문–결제–한도 예약 조합 점검(아키텍처 4절 표). 옛 기록(legacy_ref)은 뺀다. 읽기만 한다."""
    out = []
    rows = conn.execute("SELECT id, public_id, status, total_amount, refund_pending FROM orders WHERE legacy_ref IS NULL").fetchall()
    pays: dict[int, list] = {}
    for p in conn.execute("SELECT order_id, status, amount FROM payments"):
        pays.setdefault(p["order_id"], []).append(p)
    resv = {r["order_id"]: r for r in conn.execute("SELECT order_id, status, amount, refunded_amount FROM limit_reservations")}
    for o in rows:
        ps = pays.get(o["id"], [])
        paid = [p for p in ps if p["status"] in PAID_PAYMENT]
        refunded = [p for p in ps if p["status"] == "refunded"]
        rv = resv.get(o["id"])
        st = o["status"]
        problems = []
        if st in S.PRE_PAYMENT:
            if paid or refunded:
                problems.append("결제 전 상태인데 결제 완료 기록이 있음")
            if rv and rv["status"] != "held":
                problems.append("한도 예약이 held 가 아님")
        elif st in S.PAID_STATES:
            if len(paid) != 1:
                problems.append("결제 완료 주문인데 paid 결제가 %d건" % len(paid))
            elif paid[0]["amount"] != o["total_amount"]:
                problems.append("결제 금액과 주문 금액이 다름")
            if rv and rv["status"] != "captured":
                problems.append("한도 예약이 captured 가 아님")
        elif st in ("canceled", "store_rejected") and (paid or refunded):
            if paid and not o["refund_pending"]:
                problems.append("결제 후 취소인데 환불도 환불 대기 표시도 없음")
            if rv and refunded and not paid and (rv["status"] != "captured" or rv["refunded_amount"] != rv["amount"]):
                problems.append("환불 끝난 주문의 한도 예약이 되돌려지지 않음")
        elif st in S.DONE_FAIL:
            if paid or refunded:
                problems.append("결제 전에 끝난 주문인데 결제 완료 기록이 있음")
            if rv and rv["status"] != "released":
                problems.append("한도 예약이 released 가 아님")
        for pr in problems:
            out.append({"order_id": o["public_id"], "status": st, "problem": pr})
    return out


def list_payments(conn, *, status=None, frm=None, to=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        sts = [s.strip() for s in status.split(",") if s.strip()]
        where.append("p.status IN (%s)" % ",".join("?" * len(sts)))
        p += sts
    lo, hi = time_range(frm, to)
    add_range(where, p, "p.created_at", lo, hi)
    if before:
        b = conn.execute("SELECT id FROM payments WHERE public_id = ?", (before,)).fetchone()
        if not b:
            raise errors.bad_request(fields={"before": "목록에서 받은 결제 id 를 넣어 주세요"})
        where.append("p.id < ?")
        p.append(b["id"])
    rows = conn.execute(f"""SELECT p.*, o.public_id AS order_public_id FROM payments p JOIN orders o ON o.id = p.order_id
                            WHERE {' AND '.join(where)} ORDER BY p.id DESC LIMIT ?""", p + [limit + 1]).fetchall()

    def view(r):
        v = _payment_brief(r)
        v["order_id"] = r["order_public_id"]
        v["payer"] = _user_brief(conn, r["payer_user_id"])
        return v
    items, more = page(rows, limit, view)
    counts = {r[0]: r[1] for r in conn.execute("SELECT status, count(*) FROM payments GROUP BY status")}
    refunds = {r[0]: r[1] for r in conn.execute("SELECT status, count(*) FROM refunds GROUP BY status")}
    attention = {"payment_unknown": counts.get("unknown", 0), "refund_failed": refunds.get("failed", 0),
                 "refund_unknown": refunds.get("unknown", 0),
                 "refund_pending_orders": conn.execute("SELECT count(*) FROM orders WHERE refund_pending = 1").fetchone()[0]}
    return {"payments": items, "has_more": more, "counts": counts, "refund_counts": refunds, "attention": attention,
            "consistency_violations": consistency_violations(conn), "is_test": True}


# ---------------------------------------------------------------- 장애·주문 실패 기록
FAILURE_KINDS = ("order", "payment", "delivery", "server")


def failures(conn, *, kind=None, frm=None, to=None, limit=None) -> dict:
    if kind and kind not in FAILURE_KINDS:
        raise errors.bad_request(fields={"kind": "order·payment·delivery·server 가운데 하나예요"})
    limit = clamp_limit(limit, 50)
    lo, hi = time_range(frm, to)
    out = {"order_failures": [], "payment_failures": [], "refund_failures": [], "adapter_errors": [], "server_errors": []}

    def q(sql_where: str, table_sql: str, col: str):
        where, p = [sql_where], []
        add_range(where, p, col, lo, hi)
        return conn.execute(f"{table_sql} WHERE {' AND '.join(where)} ORDER BY {col} DESC LIMIT ?", p + [limit]).fetchall()

    if kind in (None, "order"):
        out["order_failures"] = [
            {"id": r["id"], "reason_code": r["reason_code"], "user": _user_brief(conn, r["user_id"]), "placed_by": _user_brief(conn, r["placed_by_user_id"]),
             "restaurant_id": r["restaurant_id"], "amount": r["amount"], "detail": _jload(r["detail_json"], {}), "via": r["via"],
             "created_at": r["created_at"]}
            for r in q("1=1", "SELECT * FROM order_failures", "created_at")]
    if kind in (None, "payment"):
        out["payment_failures"] = [
            dict(_payment_brief(r), order_id=r["order_public_id"], updated_at=r["updated_at"])
            for r in q("p.status IN ('failed','unknown','expired')",
                       "SELECT p.*, o.public_id AS order_public_id FROM payments p JOIN orders o ON o.id = p.order_id", "p.updated_at")]
        out["refund_failures"] = [
            {"id": r["public_id"], "order_id": r["order_public_id"], "amount": r["amount"], "status": r["status"], "failure_code": r["failure_code"],
             "created_at": r["created_at"], "is_test": True}
            for r in q("f.status IN ('failed','unknown')",
                       "SELECT f.*, o.public_id AS order_public_id FROM refunds f JOIN payments p ON p.id = f.payment_id JOIN orders o ON o.id = p.order_id",
                       "f.created_at")]
    if kind in (None, "delivery"):
        def adapter_row(r):
            o = conn.execute("SELECT public_id FROM orders WHERE id = ?", (r["order_id"],)).fetchone() if r["order_id"] else None
            return {"id": r["id"], "adapter": r["adapter"], "op": r["op"], "order_id": o["public_id"] if o else None, "error": r["error"],
                    "created_at": r["created_at"]}
        out["adapter_errors"] = [adapter_row(r) for r in q("ok = 0", "SELECT * FROM delivery_adapter_calls", "created_at")]
    if kind in (None, "server"):
        out["server_errors"] = [{"request_id": r["request_id"], "method": r["method"], "path": r["path"], "status": r["status"],
                                 "error_type": r["error_type"], "created_at": r["created_at"]}
                                for r in q("1=1", "SELECT * FROM error_log", "created_at")]
    return out


# ---------------------------------------------------------------- 이용 지표·음식점별 통계
def metrics(conn, *, frm=None, to=None) -> dict:
    lo, hi = time_range(frm, to)

    def rng(col, alias=""):
        where, p = [], []
        add_range(where, p, f"{alias}{col}", lo, hi)
        return (" AND " + " AND ".join(where)) if where else "", p

    users_by_role = {r[0]: r[1] for r in conn.execute("SELECT role, count(*) FROM users WHERE status <> 'deleted' GROUP BY role")}
    w, p = rng("last_seen_at")
    active_users = conn.execute(f"SELECT count(DISTINCT user_id) FROM sessions WHERE 1=1{w}", p).fetchone()[0]
    w, p = rng("created_at")
    by_status = {r[0]: r[1] for r in conn.execute(f"SELECT status, count(*) FROM orders WHERE 1=1{w} GROUP BY status", p)}
    voice = conn.execute(f"SELECT count(*) FROM orders WHERE via = 'voice'{w}", p).fetchone()[0]
    ap = {r[0]: r[1] for r in conn.execute(f"SELECT status, count(*) FROM approval_requests WHERE 1=1{w} GROUP BY status", p)}
    w2, p2 = rng("paid_at")
    paid_amount = conn.execute(f"SELECT coalesce(sum(amount), 0) FROM payments WHERE paid_at IS NOT NULL{w2}", p2).fetchone()[0]
    w3, p3 = rng("coalesce(done_at, created_at)")
    refunded_amount = conn.execute(f"SELECT coalesce(sum(amount), 0) FROM refunds WHERE status = 'done'{w3}", p3).fetchone()[0]
    return {
        "range": {"from": lo, "to": hi},
        "users_by_role": {r: users_by_role.get(r, 0) for r in ("general", "senior", "child", "guardian", "merchant", "admin")},
        "active_users": active_users,
        "orders": {"count": sum(by_status.values()), "by_status": by_status,
                   "completed": sum(by_status.get(s, 0) for s in S.DONE_OK), "canceled": by_status.get("canceled", 0),
                   "rejected": by_status.get("store_rejected", 0)},
        "approvals": {"requested": sum(ap.values()), "approved": ap.get("approved", 0), "rejected": ap.get("rejected", 0),
                      "expired": ap.get("expired", 0)},
        "payments": {"paid_amount": paid_amount, "refunded_amount": refunded_amount},
        "voice_orders": voice,
        "is_test": True,
        "note": "테스트·데모 데이터 기준이에요. 실제 결제·배달은 없어요",
    }


def restaurant_stats(conn, *, frm=None, to=None) -> dict:
    """결제까지 간 주문(지금 결제 후 상태이거나 기록에 paid 가 있는 주문)만 센다. 매출 = 그 주문 금액 합, 환불 = 끝난 환불 합."""
    lo, hi = time_range(frm, to)
    where, p = [EVER_PAID_SQL], []
    add_range(where, p, "o.created_at", lo, hi)
    rows = conn.execute(
        f"""SELECT r.id, r.name, r.status, count(o.id) AS n, coalesce(sum(o.total_amount), 0) AS gross,
                   coalesce(sum((SELECT coalesce(sum(f.amount), 0) FROM refunds f JOIN payments pp ON pp.id = f.payment_id
                                 WHERE pp.order_id = o.id AND f.status = 'done')), 0) AS refund
            FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
            WHERE {' AND '.join(where)} GROUP BY r.id ORDER BY gross DESC, r.id""", p).fetchall()
    return {"rows": [{"restaurant_id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo", "order_count": r["n"],
                      "gross_amount": r["gross"], "refund_amount": r["refund"], "net_amount": r["gross"] - r["refund"]} for r in rows],
            "range": {"from": lo, "to": hi}, "is_test": True, "note": "테스트·데모 데이터 기준이에요"}
