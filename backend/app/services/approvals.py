"""보호자 승인 (payment-engineer, D13·D17·D18). 계약 3.1·13절.

접점 함수(계약 3.1):
    create_for_order(conn, draft, decision) -> 'apr_…'     주문 만들기 트랜잭션 안. 보호자에게 approval.requested
    cancel_for_order(conn, order_id, *, reason)            주문 취소 트랜잭션 안. 대기 중 승인을 canceled

- 주문당 대기 중 승인 1건(ux_approval_one_pending). 승인·거절은 `UPDATE … WHERE status='pending'` 이 1줄을 바꾼 요청만 반영된다
  → 두 번 눌러도, 승인과 거절이 동시에 와도 한 번만.
- 유효기간이 지났으면 expired(주문 approval_expired, 예약 해제). 주문 내용 해시가 승인 요청 때와 다르면 superseded.
- 승인 → 주문 awaiting_payment → (트랜잭션 밖) 결제 시작. 거절 → 주문 approval_rejected + 예약 해제.
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..core import clock, errors, events, idempotency, jobs, runtime_settings, security
from ..core.contracts import LimitDecision, OrderDraft
from ..core.db import tx
from . import limits, order_status

REJECT_REASONS = ("not_meal_time", "already_ate", "too_expensive", "etc")


def _family_of(conn, user_id: int):
    r = conn.execute("SELECT id, family_id FROM family_members WHERE user_id = ? AND status <> 'unlinked' AND member_role IN ('senior','child')",
                     (user_id,)).fetchone()
    return r


def create_for_order(conn, draft: OrderDraft, decision: LimitDecision) -> str:
    """같은 트랜잭션 안. approval_requests 에 pending 한 줄 + 보호자 알림. 공개 id 를 돌려준다."""
    m = _family_of(conn, draft.user_id)
    family_id = draft.family_id or (m["family_id"] if m else None)
    if family_id is None:
        raise errors.conflict("no_payer", "결제해 줄 보호자가 아직 연결되지 않았어요")
    s = limits.settings_row(conn, draft.user_id)
    now = clock.now()
    pid = security.new_public_id("apr")
    conn.execute(
        """INSERT INTO approval_requests(public_id, order_id, family_id, requester_user_id, reasons_json, amount, order_snapshot_hash,
                                         status, expires_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?, 'pending', ?,?,?)""",
        (pid, draft.order_id, family_id, draft.user_id, json.dumps(list(decision.approval_reasons)), int(draft.total_amount),
         draft.snapshot_hash, clock.iso(now + timedelta(minutes=int(s["approval_ttl_min"]))), clock.iso(now), clock.iso(now)))
    name = conn.execute("SELECT display_name FROM users WHERE id = ?", (draft.user_id,)).fetchone()[0]
    guardians = [g for g in [decision.payer_user_id] if g] + _guardians(conn, family_id)
    events.emit(conn, "approval.requested", user_ids=guardians, order_id=draft.order_id,
                payload={"approval_id": pid, "order_id": draft.public_id, "is_test": True}, notify=True,
                title="주문 확인 요청", body=f"{name}님이 주문을 확인해 달라고 했어요(테스트 주문)")
    return pid


def cancel_for_order(conn, order_id: int, *, reason: str) -> None:
    """주문 취소 트랜잭션 안: 대기 중 승인을 canceled 로."""
    now = clock.now_iso()
    conn.execute("UPDATE approval_requests SET status = 'canceled', reject_reason_code = coalesce(reject_reason_code, ?), updated_at = ?"
                 " WHERE order_id = ? AND status = 'pending'", ((reason or "")[:40] or None, now, order_id))


def _guardians(conn, family_id: int) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT user_id FROM family_members WHERE family_id = ? AND member_role = 'guardian' AND status = 'active'", (family_id,))]


# ---------------------------------------------------------------------------- 보기
def view(conn, a) -> dict:
    o = conn.execute("SELECT o.public_id, o.restaurant_id, r.name AS rname FROM orders o JOIN restaurants r ON r.id = o.restaurant_id"
                     " WHERE o.id = ?", (a["order_id"],)).fetchone()
    u = conn.execute("SELECT display_name FROM users WHERE id = ?", (a["requester_user_id"],)).fetchone()
    m = conn.execute("SELECT id FROM family_members WHERE user_id = ? AND family_id = ?", (a["requester_user_id"], a["family_id"])).fetchone()
    items = [{"name": r["menu_name"], "quantity": r["quantity"], "line_amount": r["line_amount"]}
             for r in conn.execute("SELECT menu_name, quantity, line_amount FROM order_items WHERE order_id = ? ORDER BY id", (a["order_id"],))]
    return {"id": a["public_id"], "order_id": o["public_id"], "status": a["status"], "reasons": json.loads(a["reasons_json"]),
            "amount": a["amount"], "requester": {"user_id": a["requester_user_id"], "member_id": m[0] if m else None,
                                                 "display_name": u[0] if u else None},
            "restaurant": {"id": o["restaurant_id"], "name": o["rname"]}, "items": items, "expires_at": a["expires_at"],
            "responded_at": a["responded_at"], "reject_reason_code": a["reject_reason_code"], "created_at": a["created_at"], "is_test": True}


def _guardian_family_ids(conn, actor) -> list[int]:
    return [r[0] for r in conn.execute("SELECT family_id FROM family_members WHERE user_id = ? AND member_role = 'guardian' AND status = 'active'",
                                       (actor.user_id,))]


def list_for_guardian(conn, actor, status: str = "pending", limit: int = 30, before: str | None = None) -> dict:
    if status not in ("pending", "all"):
        raise errors.bad_request("invalid_request", "status 는 pending 또는 all 이에요", fields={"status": "값을 다시 확인해 주세요"})
    limit = max(1, min(100, int(limit)))
    fams = _guardian_family_ids(conn, actor)
    if not fams:
        return {"approvals": [], "pending_count": 0, "has_more": False}
    expire_due(conn)
    q = f"SELECT * FROM approval_requests WHERE family_id IN ({','.join('?' * len(fams))})"
    p: list = list(fams)
    if status == "pending":
        q += " AND status = 'pending'"
    if before:
        b = conn.execute("SELECT id FROM approval_requests WHERE public_id = ?", (before,)).fetchone()
        if b:
            q += " AND id < ?"
            p.append(b[0])
    rows = conn.execute(q + " ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    pending = conn.execute(f"SELECT count(*) FROM approval_requests WHERE status = 'pending' AND family_id IN ({','.join('?' * len(fams))})",
                           fams).fetchone()[0]
    return {"approvals": [view(conn, a) for a in rows[:limit]], "pending_count": pending, "has_more": len(rows) > limit}


def get_for_actor(conn, actor, public_id: str):
    """보호자(그 가족) 또는 요청한 어르신. 아동은 라우터에서 403. 남의 것은 404."""
    a = conn.execute("SELECT * FROM approval_requests WHERE public_id = ?", (public_id,)).fetchone()
    if not a:
        raise errors.not_found("승인 요청을 찾을 수 없어요")
    if actor.role == "guardian" and a["family_id"] in _guardian_family_ids(conn, actor):
        return a
    if actor.role == "senior" and a["requester_user_id"] == actor.user_id:
        return a
    raise errors.not_found("승인 요청을 찾을 수 없어요")


# ---------------------------------------------------------------------------- 만료·내용 변경
def _expire_one(conn, a, *, actor_type: str = "system") -> None:
    cur = conn.execute("UPDATE approval_requests SET status = 'expired', updated_at = ? WHERE id = ? AND status = 'pending'",
                       (clock.now_iso(), a["id"]))
    if cur.rowcount != 1:
        return
    o = order_status.get_order(conn, a["order_id"])
    if o and o["status"] == "awaiting_approval":
        order_status.transition(conn, a["order_id"], "approval_expired", actor_type=actor_type, reason_code="approval_expired")
        limits.release(conn, a["order_id"])
    events.emit(conn, "approval.expired", user_ids=[a["requester_user_id"]] + _guardians(conn, a["family_id"]), order_id=a["order_id"],
                payload={"approval_id": a["public_id"], "is_test": True})


def expire_due(conn) -> int:
    """유효기간이 지난 대기 중 승인을 expired 로(정리 작업·조회 때). 바꾼 수."""
    now = clock.now_iso()
    due = conn.execute("SELECT * FROM approval_requests WHERE status = 'pending' AND expires_at <= ?", (now,)).fetchall()
    n = 0
    for a in due:
        with tx(conn):
            fresh = conn.execute("SELECT * FROM approval_requests WHERE id = ?", (a["id"],)).fetchone()
            if fresh["status"] == "pending" and fresh["expires_at"] <= clock.now_iso():
                _expire_one(conn, fresh)
                n += 1
    return n


def _supersede_if_changed(conn, a) -> bool:
    o = order_status.get_order(conn, a["order_id"])
    if o and (o["snapshot_hash"] != a["order_snapshot_hash"] or o["total_amount"] != a["amount"]):
        conn.execute("UPDATE approval_requests SET status = 'superseded', updated_at = ? WHERE id = ? AND status = 'pending'",
                     (clock.now_iso(), a["id"]))
        return True
    return False


def _state_error(status: str):
    if status == "expired":
        return errors.conflict("approval_expired", "시간이 지나서 승인할 수 없어요. 다시 요청해 달라고 해 주세요")
    if status == "superseded":
        return errors.conflict("approval_superseded", "주문 내용이 바뀌어서 다시 확인해야 해요")
    return errors.conflict("approval_not_pending", "이미 처리된 요청이에요")


# ---------------------------------------------------------------------------- 승인·거절
def respond(conn, actor, public_id: str, *, approve: bool, reason_code: str | None, idem_key: str | None) -> tuple[int, dict]:
    """보호자의 승인/거절. (HTTP 상태, 응답) 을 돌려준다. 같은 멱등키로 다시 오면 처음 응답 그대로."""
    from . import payments
    key = idempotency.check_key(idem_key)
    endpoint = "approvals." + ("approve" if approve else "reject") + ":" + public_id
    if reason_code is not None and reason_code not in REJECT_REASONS:
        raise errors.bad_request("invalid_request", "거절 이유를 다시 골라 주세요", fields={"reason_code": "값을 다시 확인해 주세요"})
    body_for_hash = {"reason_code": reason_code}
    payments.remember_db(conn)
    # 먼저 만료·내용 변경을 반영해 커밋한다(그 뒤의 409 가 같은 결과를 계속 돌려주게)
    with tx(conn):
        saved = conn.execute("SELECT state FROM api_idempotency WHERE user_id = ? AND endpoint = ? AND idem_key = ?",
                             (actor.user_id, endpoint, key)).fetchone()
        a = get_for_actor(conn, actor, public_id)
        if actor.role != "guardian":
            raise errors.forbidden("forbidden_role", "보호자만 할 수 있는 일이에요")
        if not saved and a["status"] == "pending":
            if a["expires_at"] <= clock.now_iso():
                _expire_one(conn, a)
            else:
                _supersede_if_changed(conn, a)
    with tx(conn):
        s = idempotency.begin(conn, actor.user_id, endpoint, key, body_for_hash)
        if s:
            return s.status, s.body
        a = get_for_actor(conn, actor, public_id)
        if a["status"] != "pending":
            raise _state_error(a["status"])
        now = clock.now_iso()
        cur = conn.execute("UPDATE approval_requests SET status = ?, responded_by_user_id = ?, responded_at = ?, reject_reason_code = ?,"
                           " updated_at = ? WHERE id = ? AND status = 'pending'",
                           ("approved" if approve else "rejected", actor.user_id, now, None if approve else reason_code, now, a["id"]))
        if cur.rowcount != 1:
            raise _state_error("approved")
        reasons = json.loads(a["reasons_json"])
        if approve:
            order_status.transition(conn, a["order_id"], "awaiting_payment", actor_type="guardian", actor_user_id=actor.user_id,
                                    expect_from="awaiting_approval")
            if "over_limit" in reasons:
                conn.execute("UPDATE limit_reservations SET over_limit_approved = 1 WHERE order_id = ?", (a["order_id"],))
            limits.extend(conn, a["order_id"], int(runtime_settings.get(conn, "payment_ttl_min")) + 5)
        else:
            order_status.transition(conn, a["order_id"], "approval_rejected", actor_type="guardian", actor_user_id=actor.user_id,
                                    reason_code=reason_code, expect_from="awaiting_approval")
            limits.release(conn, a["order_id"])
        events.emit(conn, "approval.resolved", user_ids=[a["requester_user_id"]], order_id=a["order_id"],
                    payload={"approval_id": a["public_id"], "status": "approved" if approve else "rejected", "is_test": True})
        from ..core import audit
        audit.audit(conn, "approval." + ("approve" if approve else "reject"), actor_user_id=actor.user_id, target_type="approval",
                    target_id=a["public_id"], detail={"reason_code": reason_code})
    nxt = {"action": "none"}
    if approve:
        pn = payments.start_after_approval(a["order_id"], payer_user_id=actor.user_id, conn=conn)
        nxt = {"action": pn.next_action, "payment_id": pn.payment_id}
    a = conn.execute("SELECT * FROM approval_requests WHERE id = ?", (a["id"],)).fetchone()
    body = {"approval": view(conn, a), "order": payments.order_brief(conn, a["order_id"])}
    if approve:
        body["next"] = nxt
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 200, body)
    return 200, body


def _job(conn) -> None:
    expire_due(conn)


jobs.register("approvals.expire", 30, _job)
