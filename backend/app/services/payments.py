"""결제·환불·웹훅·정리 작업 (payment-engineer, D12·D13·D18). 계약 3.1·14절, 결제 설계 7~9절.

접점 함수(계약 3.1):
    after_order_created(order_id) -> PaymentNext                주문 트랜잭션을 커밋한 뒤. 스스로 연결을 연다. 던지지 않는다
    on_order_canceled(conn, order_id, *, by_user_id, reason)    주문 취소 트랜잭션 안. 결제 전이면 진행 중 결제 canceled, 예약 released
    request_full_refund(order_id, *, reason, requested_by_user_id) -> {refund_id, status}   결제 후 취소·거절을 커밋한 뒤. 던지지 않는다

지킬 것(결제 설계 I1~I6)
- PG 호출은 DB 트랜잭션 밖. 순서: ① 트랜잭션: confirming 표시 → ② PG 호출 → ③ 트랜잭션: 결과 반영. 결과를 모르면 unknown → 조회로 확정.
- 결제 확정 = 한 트랜잭션에서 결제 paid + 예약 captured + 주문 paid(order_status.transition).
- 주문당 진행 중 결제 1건(ux_payments_one_active). 승인 호출은 pending→confirming 을 바꾼 요청만.
- 금액은 저장값과 대조한다. 돌아온 금액·주문번호가 다르면 승인하지 않고 failed + 보안 기록.
- 카드번호·유효기간·보안코드는 받지도 저장하지도 않는다. 결제는 모두 테스트(is_test=1).

DB 위치: 접점 함수 중 연결을 받지 않는 것(after_order_created, request_full_refund)은 같은 프로세스에서 마지막으로 본 DB 파일을 연다
(limits.check_and_reserve 등이 remember_db 로 기록). 부르는 쪽이 `conn=` 이나 `db_path=` 를 주면 그것을 쓴다(계약 밖 선택 인자).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import sqlite3
from datetime import timedelta

from ..core import audit, clock, db as core_db, errors, events, idempotency, jobs, runtime_settings, security
from ..core.contracts import PaymentNext
from ..core.db import tx
from ..domain import order_state as S
from . import limits, order_status, pg
from .pg.base import PaymentRequest, ProviderError, ProviderPayment, WebhookRejected

log = logging.getLogger("bapmajung.payments")
ACTIVE = ("pending", "confirming", "unknown", "paid", "partial_refunded")
IN_FLIGHT = ("pending", "confirming", "unknown")
TEST_NOTICE = "테스트 결제예요. 실제로 돈이 나가지 않아요."
STORED_LABEL = "등록한 테스트 결제수단(실제 카드 아님)"
CONSENT_VERSION = "stored-method-test-2026-12-05"
STALE_SEC = 30
_last_db: str | None = None


# ============================================================================ DB 찾기
def _path_of(conn) -> str | None:
    try:
        for r in conn.execute("PRAGMA database_list").fetchall():
            if r[1] == "main" and r[2]:
                return r[2]
    except sqlite3.Error:
        return None
    return None


def remember_db(conn) -> None:
    global _last_db
    p = _path_of(conn)
    if p:
        _last_db = p


def _db_path(conn=None, db_path=None) -> str:
    if db_path:
        return str(db_path)
    if conn is not None:
        p = _path_of(conn)
        if p:
            return p
    if _last_db:
        return _last_db
    from ..core.config import load_settings
    return str(load_settings().db_path)


def provider(conn=None):
    return pg.get(_db_path(conn))


# ============================================================================ 모양
def _message_key(p) -> str | None:
    if p["status"] in ("confirming", "unknown"):
        return "payment.checking"
    if p["status"] == "expired":
        return "payment.expired"
    if p["status"] == "failed":
        return "payment.unavailable" if p["failure_kind"] == "config" else "payment.declined"
    return None


def _next_action(p) -> str:
    if p["status"] == "pending" and p["mode"] == "guardian_present":
        return "open_checkout"
    if p["status"] in ("confirming", "unknown"):
        return "wait"
    return "none"


def refund_view(r, payment_public_id: str) -> dict:
    return {"id": r["public_id"], "payment_id": payment_public_id, "amount": r["amount"], "reason": r["reason"], "status": r["status"],
            "created_at": r["created_at"], "done_at": r["done_at"], "is_test": True}


def _checkout(conn, p) -> dict | None:
    if _next_action(p) != "open_checkout":
        return None
    prov = provider(conn)
    if prov.name == "mock":
        return {"kind": "redirect", "params": {"url": "/mockpg/checkout?orderId=" + p["pg_order_id"], "amount": p["amount"]},
                "expires_at": p["expires_at"]}
    cs = prov.request_payment(_payment_request(conn, p))
    return {"kind": cs.kind, "params": dict(cs.params), "expires_at": cs.expires_at}


def view(conn, p, *, viewer=None) -> dict:
    """Payment (계약 2절). PG 오류 코드는 결제 책임자(보호자)·운영자에게만."""
    o = conn.execute("SELECT public_id FROM orders WHERE id = ?", (p["order_id"],)).fetchone()
    refunds = [refund_view(r, p["public_id"]) for r in conn.execute("SELECT * FROM refunds WHERE payment_id = ? ORDER BY id", (p["id"],))]
    d = {"id": p["public_id"], "order_id": o[0] if o else None, "status": p["status"], "is_test": True, "provider": p["provider"],
         "mode": p["mode"], "amount": p["amount"], "refunded_amount": p["refunded_amount"],
         "method_label": STORED_LABEL if p["mode"] == "stored_method" else p["method_label"],
         "next_action": _next_action(p), "message_key": _message_key(p), "refunds": refunds, "expires_at": p["expires_at"],
         "created_at": p["created_at"], "paid_at": p["paid_at"]}
    is_payer = viewer is not None and viewer.user_id == p["payer_user_id"]
    if is_payer:
        d["checkout"] = _checkout(conn, p)
    if viewer is not None and (viewer.role == "admin" or (is_payer and viewer.role == "guardian")):
        d["failure"] = {"kind": p["failure_kind"], "code": p["failure_code"]} if p["failure_kind"] else None
    return d


def order_brief(conn, order_id: int) -> dict:
    """승인·결제 응답에 넣는 짧은 주문 모양(Order 의 일부 칸). 전체 Order 는 주문 API(GET /api/orders/{id}) 가 준다."""
    o = order_status.get_order(conn, order_id)
    r = conn.execute("SELECT id, name, status FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
    a = conn.execute("SELECT public_id, status, expires_at FROM approval_requests WHERE order_id = ? ORDER BY id DESC LIMIT 1",
                     (order_id,)).fetchone()
    p = conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY attempt_no DESC LIMIT 1", (order_id,)).fetchone()
    return {"id": o["public_id"], "status": o["status"], "status_label": S.STATUS_LABELS[o["status"]], "status_desc": S.STATUS_DESC[o["status"]],
            "is_active": S.is_active(o["status"]), "is_test": True, "refund_pending": bool(o["refund_pending"]),
            "restaurant": {"id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo"},
            "amounts": {"items_amount": o["items_amount"], "delivery_fee": o["delivery_fee"], "discount_amount": o["discount_amount"],
                        "total_amount": o["total_amount"]},
            "approval": {"id": a["public_id"], "status": a["status"], "expires_at": a["expires_at"]} if a else None,
            "payment": {"id": p["public_id"], "status": p["status"], "next_action": _next_action(p)} if p else None}


def config_view() -> dict:
    name = pg.choose()
    return {"provider": name, "is_test": True, "stored_method_supported": name == "mock", "test_notice": TEST_NOTICE,
            "fallback_reason": pg.fallback_reason}


# ============================================================================ 결제 만들기
def _order_name(conn, order_id: int) -> str:
    rows = conn.execute("SELECT menu_name FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
    if not rows:
        return "밥마중 테스트 주문"
    n = rows[0][0][:40]
    return n if len(rows) == 1 else f"{n} 외 {len(rows) - 1}건"


def _return_urls() -> tuple[str, str]:
    base = (os.environ.get("PAYMENT_RETURN_BASE_URL") or "").rstrip("/")
    return base + "/api/payments/return/success", base + "/api/payments/return/fail"


def _customer_key(conn, user_id: int) -> str:
    st_secret = _db_path(conn)          # 이름·전화번호 대신 무작위처럼 보이는 값(사용자 id 의 해시)
    return "ck_" + hashlib.sha256(f"{st_secret}:{user_id}".encode()).hexdigest()[:24]


def _payment_request(conn, p) -> PaymentRequest:
    ok, fail = _return_urls()
    return PaymentRequest(pg_order_id=p["pg_order_id"], amount=p["amount"], order_name=_order_name(conn, p["order_id"]),
                          customer_key=_customer_key(conn, p["payer_user_id"]), success_url=ok, fail_url=fail, expires_at=p["expires_at"])


def _rand_letters(n: int) -> str:
    """추측할 수 없는 글자(숫자를 섞지 않아 카드번호처럼 보이는 긴 숫자열이 생기지 않는다)."""
    import string
    return "".join(secrets.choice(string.ascii_letters) for _ in range(n))


def _insert_payment(conn, o, *, mode: str, payer: int, status: str = "pending"):
    """트랜잭션 안. 새 시도 줄(새 pg_order_id·새 멱등키). 진행 중 결제가 있으면 IntegrityError."""
    n = conn.execute("SELECT coalesce(max(attempt_no), 0) + 1 FROM payments WHERE order_id = ?", (o["id"],)).fetchone()[0]
    now = clock.now()
    ttl = int(runtime_settings.get(conn, "payment_ttl_min"))
    pid = security.new_public_id("pay")
    conn.execute(
        """INSERT INTO payments(public_id, order_id, attempt_no, provider, is_test, mode, payer_user_id, pg_order_id, amount, status,
                                order_snapshot_hash, confirm_idem_key, expires_at, created_at, updated_at)
           VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?,?)""",
        (pid, o["id"], n, provider(conn).name, mode, payer, f"{o['public_id']}-{n}-{_rand_letters(12)}", o["total_amount"], status, o["snapshot_hash"],
         "cf_" + _rand_letters(24), clock.iso(now + timedelta(minutes=ttl)), clock.iso(now), clock.iso(now)))
    return conn.execute("SELECT * FROM payments WHERE public_id = ?", (pid,)).fetchone()


def _check_amount(conn, o) -> None:
    r = limits.reservation(conn, o["id"])
    if o["total_amount"] <= 0 or (r is not None and r["amount"] != o["total_amount"]):
        raise errors.conflict("order_changed", "주문 금액이 바뀌었어요. 주문을 다시 확인해 주세요")


def _open_checkout(conn, p) -> None:
    """트랜잭션 밖. 결제창 세션을 PG 에 알린다(mock 은 장부에 세션, toss 는 호출 없음)."""
    provider(conn).request_payment(_payment_request(conn, p))


def _get_payment(conn, public_id: str):
    return conn.execute("SELECT * FROM payments WHERE public_id = ?", (public_id,)).fetchone()


def _row(conn, pay_id: int):
    return conn.execute("SELECT * FROM payments WHERE id = ?", (pay_id,)).fetchone()


def _start_checkout_payment(conn, order_id: int, payer: int):
    """보호자(결제 책임자)가 결제창으로 결제할 결제 줄을 만든다. 이미 진행 중이면 그것을 돌려준다."""
    with tx(conn):
        o = order_status.get_order(conn, order_id)
        if o["status"] != "awaiting_payment":
            return None
        cur = conn.execute(f"SELECT * FROM payments WHERE order_id = ? AND status IN ({','.join('?' * len(IN_FLIGHT))})",
                           (order_id, *IN_FLIGHT)).fetchone()
        if cur:
            return cur
        p = _insert_payment(conn, o, mode="guardian_present", payer=payer)
    _open_checkout(conn, p)
    return p


def _charge_stored(conn, order_id: int, payer: int, token: str):
    """무인 결제(stored_method, mock 만). 결과가 반영된 결제 줄."""
    with tx(conn):
        o = order_status.get_order(conn, order_id)
        if o["status"] != "awaiting_payment":
            return None
        if conn.execute(f"SELECT 1 FROM payments WHERE order_id = ? AND status IN ({','.join('?' * len(IN_FLIGHT))})",
                        (order_id, *IN_FLIGHT)).fetchone():
            return None
        p = _insert_payment(conn, o, mode="stored_method", payer=payer, status="confirming")
    prov = provider(conn)
    try:
        pp = prov.charge_stored(pg_order_id=p["pg_order_id"], amount=p["amount"], token=token, idempotency_key=p["confirm_idem_key"])
    except ProviderError as e:
        _apply_error(conn, p["id"], e)
    else:
        _apply_provider_payment(conn, p["id"], pp)
    return _row(conn, p["id"])


def _notify_payer_to_pay(conn, order_id: int, payer: int, p=None) -> None:
    with tx(conn):
        events.emit(conn, "payment.requested", user_ids=[payer], order_id=order_id, notify=True, title="결제가 필요해요(테스트 결제)",
                    body="가족의 주문을 결제해 주세요. 실제로 돈이 나가지 않는 테스트 결제예요",
                    payload={"order_id": order_status.get_order(conn, order_id)["public_id"],
                             "payment_id": p["public_id"] if p else None, "is_test": True})


def _stored_token(conn, o, payer: int) -> str | None:
    return limits.stored_method_token(conn, payer, o["user_id"])


def after_order_created(order_id: int, *, conn=None, db_path=None) -> PaymentNext:
    """주문 트랜잭션을 커밋한 뒤. 던지지 않는다(실패는 결제 상태로)."""
    own = None
    try:
        if conn is None or conn.in_transaction:
            own = core_db.connect(_db_path(conn, db_path))
            c = own
        else:
            c = conn
        remember_db(c)
        o = order_status.get_order(c, order_id)
        if not o:
            return PaymentNext("none")
        if o["status"] == "awaiting_approval":
            a = c.execute("SELECT public_id FROM approval_requests WHERE order_id = ? AND status = 'pending'", (order_id,)).fetchone()
            return PaymentNext("wait_approval", None, a[0] if a else None)
        if o["status"] != "awaiting_payment":
            p = c.execute("SELECT public_id FROM payments WHERE order_id = ? ORDER BY attempt_no DESC LIMIT 1", (order_id,)).fetchone()
            return PaymentNext("none", p[0] if p else None)
        res = limits.reservation(c, order_id)
        payer = (res["payer_user_id"] if res and res["payer_user_id"] else None) or o["payer_user_id"] or o["placed_by_user_id"]
        mode = res["payment_mode"] if res and res["payment_mode"] else "guardian_present"
        if o["placed_by_user_id"] == payer:
            p = _start_checkout_payment(c, order_id, payer)
            return PaymentNext("open_checkout" if p is not None else "none", p["public_id"] if p is not None else None)
        token = _stored_token(c, o, payer) if mode == "stored_method" else None
        if token:
            p = _charge_stored(c, order_id, payer, token)
            if p is not None and p["status"] == "paid":
                return PaymentNext("none", p["public_id"])
            if p is not None and p["status"] in ("unknown", "confirming"):
                return PaymentNext("none", p["public_id"])
        p = _start_checkout_payment(c, order_id, payer)
        _notify_payer_to_pay(c, order_id, payer, p)
        return PaymentNext("wait_guardian_payment", p["public_id"] if p is not None else None)
    except Exception as exc:                       # 주문은 이미 커밋됐다 — 결제 실패를 주문 실패로 바꾸지 않는다
        log.error("after_order_created 실패 order=%s: %s", order_id, type(exc).__name__)
        return PaymentNext("none")
    finally:
        if own is not None:
            own.close()


def start_after_approval(order_id: int, *, payer_user_id: int, conn) -> PaymentNext:
    """보호자가 승인한 직후(커밋 뒤). 보호자가 그 자리에 있으므로: 무인 결제 동의가 있으면 바로 결제, 아니면 결제창."""
    try:
        o = order_status.get_order(conn, order_id)
        res = limits.reservation(conn, order_id)
        if res is not None and res["payment_mode"] == "stored_method":
            token = _stored_token(conn, o, payer_user_id)
            if token:
                p = _charge_stored(conn, order_id, payer_user_id, token)
                if p is not None and p["status"] in ("paid", "unknown", "confirming"):
                    return PaymentNext("none" if p["status"] == "paid" else "wait", p["public_id"])
        p = _start_checkout_payment(conn, order_id, payer_user_id)
        return PaymentNext("open_checkout" if p is not None else "none", p["public_id"] if p is not None else None)
    except Exception as exc:
        log.error("start_after_approval 실패 order=%s: %s", order_id, type(exc).__name__)
        return PaymentNext("none")


# ============================================================================ 결과 반영
def _apply_provider_payment(conn, pay_id: int, pp: ProviderPayment) -> str:
    """PG 가 말한 현재 모습을 우리 결제에 반영한다(허용 이동만). 반영한 결과 상태."""
    st = pp.our_status
    if st == "paid":
        return _mark_paid(conn, pay_id, pp)
    if st in ("failed", "expired"):
        return _mark_failed(conn, pay_id, "declined" if st == "failed" else "expired", pp.status, status=st)
    if st in ("refunded", "partial_refunded"):
        _sync_refunds(conn, pay_id, pp)
    return _row(conn, pay_id)["status"]


def _mark_paid(conn, pay_id: int, pp: ProviderPayment) -> str:
    compensate = None
    with tx(conn):
        p = _row(conn, pay_id)
        if p["status"] not in IN_FLIGHT:
            return p["status"]
        o = order_status.get_order(conn, p["order_id"])
        now = clock.now_iso()
        mismatch = pp.total_amount != p["amount"] or pp.pg_order_id != p["pg_order_id"]
        conn.execute("""UPDATE payments SET status = 'paid', provider_payment_key = coalesce(provider_payment_key, ?), method_label = ?,
                        paid_at = ?, updated_at = ? WHERE id = ?""", (pp.provider_payment_key, pp.method_label or "테스트 결제수단",
                                                                    now, now, pay_id))
        if mismatch:
            compensate = "amount_mismatch"
            audit.audit(conn, "payment.security.amount_mismatch", actor_type="system", target_type="payment", target_id=p["public_id"],
                        detail={"ours": p["amount"], "pg": pp.total_amount})
        elif o["status"] != "awaiting_payment" or o["snapshot_hash"] != p["order_snapshot_hash"] or o["total_amount"] != p["amount"]:
            compensate = "order_not_payable"           # 이미 취소·만료됐거나 내용이 바뀐 주문 → 보상 환불
        else:
            order_status.transition(conn, o["id"], "paid", actor_type="payment", expect_from="awaiting_payment")
            limits.capture(conn, o["id"])
            audit.audit(conn, "payment.paid", actor_type="system", target_type="payment", target_id=p["public_id"],
                        detail={"amount": p["amount"], "mode": p["mode"]})
    if compensate:
        _refund_internal(conn, pay_id, reason="자동 취소(" + compensate + ")", requested_by=None, full=True, compensation=True)
        return _row(conn, pay_id)["status"]
    return "paid"


def _mark_failed(conn, pay_id: int, kind: str, code: str | None, *, status: str = "failed") -> str:
    with tx(conn):
        p = _row(conn, pay_id)
        if p["status"] not in IN_FLIGHT:
            return p["status"]
        now = clock.now_iso()
        conn.execute("UPDATE payments SET status = ?, failure_kind = ?, failure_code = ?, updated_at = ? WHERE id = ?",
                     (status, kind, (code or "")[:64] or None, now, pay_id))
        events.emit(conn, "payment.failed", user_ids=[p["payer_user_id"]], order_id=p["order_id"], notify=True,
                    title="결제가 안 됐어요(테스트 결제)", body="다시 결제하거나 주문을 취소할 수 있어요",
                    payload={"payment_id": p["public_id"], "message_key": "payment.expired" if status == "expired" else
                             ("payment.unavailable" if kind == "config" else "payment.declined"), "is_test": True})
        if kind == "config":
            events.emit(conn, "payment.config_error", to_admins=True, payload={"payment_id": p["public_id"]})
    return status


def _mark_unknown(conn, pay_id: int, code: str | None) -> str:
    with tx(conn):
        conn.execute("UPDATE payments SET status = 'unknown', failure_code = ?, updated_at = ? WHERE id = ? AND status IN ('confirming','pending')",
                     ((code or "")[:64] or None, clock.now_iso(), pay_id))
    return "unknown"


def _apply_error(conn, pay_id: int, e: ProviderError) -> str:
    if e.outcome_unknown:
        return _mark_unknown(conn, pay_id, e.provider_code)
    return _mark_failed(conn, pay_id, e.kind, e.provider_code, status="expired" if e.kind == "expired" else "failed")


def _confirm(conn, pay_id: int) -> str:
    """pending → confirming 을 바꾼 요청만 PG 승인을 부른다(설계 8-2 ③)."""
    with tx(conn):
        p = _row(conn, pay_id)
        if p["status"] != "pending":
            return p["status"]
        o = order_status.get_order(conn, p["order_id"])
        if o["snapshot_hash"] != p["order_snapshot_hash"] or o["total_amount"] != p["amount"] or o["status"] != "awaiting_payment":
            conn.execute("UPDATE payments SET status = 'canceled', failure_kind = 'order_changed', updated_at = ? WHERE id = ?",
                         (clock.now_iso(), pay_id))
            return "canceled"
        cur = conn.execute("UPDATE payments SET status = 'confirming', updated_at = ? WHERE id = ? AND status = 'pending'",
                           (clock.now_iso(), pay_id))
        if cur.rowcount != 1:
            return _row(conn, pay_id)["status"]
    return _call_confirm(conn, pay_id)


def _call_confirm(conn, pay_id: int) -> str:
    p = _row(conn, pay_id)
    try:
        pp = provider(conn).confirm(provider_payment_key=p["provider_payment_key"], pg_order_id=p["pg_order_id"], amount=p["amount"],
                                    idempotency_key=p["confirm_idem_key"])
    except ProviderError as e:
        return _apply_error(conn, pay_id, e)
    if pp.status != "DONE":
        return _apply_provider_payment(conn, pay_id, pp)
    return _mark_paid(conn, pay_id, pp)


# ============================================================================ API: 결제 만들기·조회·결제창 복귀
def _actor_type(actor) -> str:
    return {"guardian": "guardian", "admin": "admin"}.get(actor.role, "customer")


def _order_for_payer(conn, actor, order_public_id: str):
    o = order_status.get_order_by_public_id(conn, order_public_id)
    if not o:
        raise errors.not_found("주문을 찾을 수 없어요")
    related = actor.user_id in (o["user_id"], o["placed_by_user_id"], o["payer_user_id"])
    if not related and actor.role == "guardian":
        from ..core import access
        related = access.can_view(conn, actor, o["user_id"], "orders")
    if not related:
        raise errors.not_found("주문을 찾을 수 없어요")
    payer = o["payer_user_id"] or o["placed_by_user_id"]
    if actor.user_id != payer:
        raise errors.forbidden("not_payer", "결제는 결제를 맡은 보호자만 할 수 있어요")
    return o


def create_for_api(conn, actor, order_public_id: str, idem_key: str | None) -> tuple[int, dict]:
    key = idempotency.check_key(idem_key)
    endpoint = "payments.create:" + order_public_id
    remember_db(conn)
    with tx(conn):
        o = _order_for_payer(conn, actor, order_public_id)
        s = idempotency.begin(conn, actor.user_id, endpoint, key, {})
        if s:
            return s.status, s.body
        if o["status"] == "awaiting_approval":
            raise errors.conflict("approval_required", "보호자 승인이 먼저 필요해요")
        if o["status"] != "awaiting_payment":
            raise errors.conflict("order_not_awaiting_payment", "지금은 결제할 수 있는 주문이 아니에요")
        cur = conn.execute(f"SELECT * FROM payments WHERE order_id = ? AND status IN ({','.join('?' * len(IN_FLIGHT))})",
                           (o["id"], *IN_FLIGHT)).fetchone()
        if cur:
            raise errors.ApiError(409, "payment_in_progress", "이미 진행 중인 결제가 있어요", extra={"payment": view(conn, cur, viewer=actor)})
        _check_amount(conn, o)
        p = _insert_payment(conn, o, mode="guardian_present", payer=actor.user_id)
    _open_checkout(conn, p)
    body = {"payment": view(conn, _row(conn, p["id"]), viewer=actor)}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 201, body)
    return 201, body


def get_for_actor(conn, actor, public_id: str):
    p = _get_payment(conn, public_id)
    if not p:
        raise errors.not_found("결제를 찾을 수 없어요")
    if actor.role == "admin" or actor.user_id == p["payer_user_id"]:
        return p
    o = order_status.get_order(conn, p["order_id"])
    if actor.role != "child" and actor.user_id in (o["user_id"], o["placed_by_user_id"]):
        return p
    if actor.role == "merchant" and conn.execute("SELECT 1 FROM restaurant_staff WHERE user_id = ? AND restaurant_id = ?",
                                                 (actor.user_id, o["restaurant_id"])).fetchone():
        return p
    raise errors.not_found("결제를 찾을 수 없어요")


def _result_url(conn, p, result: str) -> str:
    r = conn.execute("SELECT role FROM users WHERE id = ?", (p["payer_user_id"],)).fetchone() if p else None
    home = {"guardian": "/guardian/", "general": "/app/"}.get(r[0] if r else "", "/")
    pid = p["public_id"] if p else ""
    return f"{home}?payment={pid}&result={result}"


def handle_return_success(conn, payment_key: str | None, pg_order_id: str | None, amount: str | None) -> str:
    """결제창에서 돌아옴(로그인 쿠키 없이도 DB 대조가 맞으면 승인 — 열린 결정 5). 돌아갈 화면 주소."""
    remember_db(conn)
    p = conn.execute("SELECT * FROM payments WHERE pg_order_id = ?", (pg_order_id or "",)).fetchone()
    if not p or not payment_key or len(payment_key) > 200:
        return "/?payment_result=failed"
    try:
        amt = int(amount or "")
    except ValueError:
        amt = -1
    genuine = False                     # 돌아온 paymentKey 가 정말 이 PG 주문번호의 것인가(PG 조회로 확인, S-05)
    if amt != p["amount"] or (p["provider_payment_key"] and p["provider_payment_key"] != payment_key):
        try:
            genuine = provider(conn).get_payment(payment_key).pg_order_id == p["pg_order_id"]
        except ProviderError:
            genuine = False
    with tx(conn):
        p = _row(conn, p["id"])
        if p["status"] == "pending":
            tampered = amt != p["amount"] or (p["provider_payment_key"] and p["provider_payment_key"] != payment_key)
            if tampered and not genuine:        # 남이 만든 주소일 수 있다 → 상태는 그대로, 기록만
                audit.audit(conn, "payment.security.return_unverified", actor_type="system", target_type="payment",
                            target_id=p["public_id"], detail={"ours": p["amount"], "returned": amt})
                return _result_url(conn, p, "failed")
            if tampered:
                now = clock.now_iso()
                conn.execute("UPDATE payments SET status = 'failed', failure_kind = 'tampered', failure_code = 'AMOUNT_OR_ORDER_MISMATCH',"
                             " updated_at = ? WHERE id = ?", (now, p["id"]))
                audit.audit(conn, "payment.security.return_mismatch", actor_type="system", target_type="payment", target_id=p["public_id"],
                            detail={"ours": p["amount"], "returned": amt})
                events.emit(conn, "payment.security", to_admins=True, payload={"payment_id": p["public_id"]})
                return _result_url(conn, p, "failed")
            if p["expires_at"] <= clock.now_iso():
                conn.execute("UPDATE payments SET status = 'expired', failure_kind = 'expired', updated_at = ? WHERE id = ?",
                             (clock.now_iso(), p["id"]))
                return _result_url(conn, p, "expired")
            if not p["provider_payment_key"]:
                other = conn.execute("SELECT 1 FROM payments WHERE provider_payment_key = ?", (payment_key,)).fetchone()
                if other:
                    return _result_url(conn, p, "failed")
                conn.execute("UPDATE payments SET provider_payment_key = ?, updated_at = ? WHERE id = ?", (payment_key, clock.now_iso(), p["id"]))
    st = _confirm(conn, p["id"])
    return _result_url(conn, p, {"paid": "paid", "unknown": "checking", "confirming": "checking"}.get(st, st))


def handle_return_fail(conn, code: str | None, pg_order_id: str | None, viewer_user_ids=()) -> str:
    """결제창에서 실패·취소로 돌아옴. 이 주소는 로그인 없이 GET 으로 불릴 수 있다(S-05) — 그래서 상태는
    (1) 요청한 세션이 그 결제의 결제 책임자·주문자·운영자이거나, (2) PG 조회로 실제 실패(ABORTED·EXPIRED)를 확인했을 때만 바꾼다.
    아니면 화면 안내만 하고 결제는 그대로(pending 은 유효 시간이 지나면 정리 작업이 expired 로)."""
    p = conn.execute("SELECT * FROM payments WHERE pg_order_id = ?", (pg_order_id or "",)).fetchone()
    if not p:
        return "/?payment_result=failed"
    user_cancel = code in ("PAY_PROCESS_CANCELED", "USER_CANCEL")
    result = "canceled" if user_cancel else "failed"
    if p["status"] != "pending":
        return _result_url(conn, p, result)
    o = order_status.get_order(conn, p["order_id"])
    allowed = any(uid in (p["payer_user_id"], o["user_id"], o["placed_by_user_id"]) or role == "admin" for uid, role in viewer_user_ids)
    pg_failed = None
    if not allowed:
        try:
            pp = provider(conn).get_payment_by_order(p["pg_order_id"])
            pg_failed = pp.our_status if pp.our_status in ("failed", "expired") else None
        except ProviderError:
            pg_failed = None
        if pg_failed is None:
            with tx(conn):
                audit.audit(conn, "payment.security.return_fail_unverified", actor_type="system", target_type="payment",
                            target_id=p["public_id"], detail={"code": (code or "")[:40]})
            return _result_url(conn, p, result)
    with tx(conn):
        st = pg_failed or ("canceled" if user_cancel else "failed")
        conn.execute("UPDATE payments SET status = ?, failure_kind = ?, failure_code = ?, updated_at = ? WHERE id = ? AND status = 'pending'",
                     (st, "canceled" if st == "canceled" else ("expired" if st == "expired" else "declined"), (code or "")[:64] or None,
                      clock.now_iso(), p["id"]))
    return _result_url(conn, p, result)


# ============================================================================ 취소·환불
def on_order_canceled(conn, order_id: int, *, by_user_id: int | None, reason: str) -> None:
    """주문 취소 트랜잭션 안. 결제 전이면 진행 중(pending) 결제 canceled, 예약 released.
    confirming·unknown 은 PG 결과를 모르므로 건드리지 않는다 — 결과가 paid 로 오면 보상 환불(_mark_paid)."""
    remember_db(conn)
    now = clock.now_iso()
    conn.execute("UPDATE payments SET status = 'canceled', failure_kind = 'order_canceled', updated_at = ? WHERE order_id = ? AND status = 'pending'",
                 (now, order_id))
    limits.release(conn, order_id)


def _refund_internal(conn, pay_id: int, *, reason: str, requested_by: int | None, full: bool, amount: int | None = None,
                     compensation: bool = False, idem: str | None = None):
    """환불 줄을 만들고(트랜잭션) PG 를 부르고(밖) 결과를 반영한다. 환불 줄을 돌려준다."""
    with tx(conn):
        p = _row(conn, pay_id)
        if p["status"] not in ("paid", "partial_refunded"):
            return None
        held = conn.execute("SELECT coalesce(sum(amount),0) FROM refunds WHERE payment_id = ? AND status IN ('done','processing','unknown')",
                            (pay_id,)).fetchone()[0]
        balance = p["amount"] - held
        amt = balance if full else int(amount)
        if amt <= 0:
            return conn.execute("SELECT * FROM refunds WHERE payment_id = ? ORDER BY id DESC LIMIT 1", (pay_id,)).fetchone()
        if amt > balance:
            raise errors.conflict("refund_exceeds_balance", "환불할 수 있는 금액보다 많아요")
        if idem is None:
            n = conn.execute("SELECT count(*) FROM refunds WHERE payment_id = ?", (pay_id,)).fetchone()[0]
            idem = f"rf_{p['public_id']}_{n + 1}"
        rid = security.new_public_id("rfd")
        now = clock.now_iso()
        try:
            conn.execute("""INSERT INTO refunds(public_id, payment_id, amount, reason, requested_by_user_id, status, idem_key, created_at)
                            VALUES (?,?,?,?,?, 'processing', ?, ?)""", (rid, pay_id, amt, reason[:200], requested_by, idem, now))
        except sqlite3.IntegrityError:
            return conn.execute("SELECT * FROM refunds WHERE idem_key = ?", (idem,)).fetchone()
        r = conn.execute("SELECT * FROM refunds WHERE public_id = ?", (rid,)).fetchone()
        if compensation:
            audit.audit(conn, "payment.compensation_refund", actor_type="system", target_type="payment", target_id=p["public_id"],
                        detail={"amount": amt, "reason": reason})
    _call_refund(conn, r["id"], whole=(held == 0 and amt == p["amount"]))
    return conn.execute("SELECT * FROM refunds WHERE id = ?", (r["id"],)).fetchone()


def _call_refund(conn, refund_id: int, *, whole: bool) -> None:
    r = conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
    p = _row(conn, r["payment_id"])
    prov = provider(conn)
    key = p["provider_payment_key"]
    try:
        if key is None:
            key = prov.get_payment_by_order(p["pg_order_id"]).provider_payment_key
        if whole:
            pp = prov.cancel(provider_payment_key=key, reason=r["reason"], idempotency_key=r["idem_key"])
        else:
            done_pg = p["amount"] - conn.execute("SELECT coalesce(sum(amount),0) FROM refunds WHERE payment_id = ? AND status = 'done'",
                                                 (p["id"],)).fetchone()[0]
            pp = prov.refund(provider_payment_key=key, amount=r["amount"], refundable_amount=done_pg, reason=r["reason"],
                             idempotency_key=r["idem_key"])
    except ProviderError as e:
        with tx(conn):
            if e.outcome_unknown:
                conn.execute("UPDATE refunds SET status = 'unknown', failure_code = ? WHERE id = ? AND status = 'processing'",
                             (e.provider_code, refund_id))
            else:
                conn.execute("UPDATE refunds SET status = 'failed', failure_code = ? WHERE id = ? AND status IN ('processing','unknown')",
                             (e.provider_code, refund_id))
                events.emit(conn, "refund.failed", to_admins=True, order_id=p["order_id"],
                            payload={"payment_id": p["public_id"], "refund_id": r["public_id"]}, notify=True,
                            title="테스트 환불 실패", body="환불이 되지 않은 결제가 있어요. 운영자 확인이 필요해요")
        return
    _refund_done(conn, refund_id, pp.refunds[-1].transaction_key if pp.refunds else None)


def _refund_done(conn, refund_id: int, tx_key: str | None) -> None:
    with tx(conn):
        r = conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
        if r["status"] not in ("processing", "unknown"):
            return
        now = clock.now_iso()
        conn.execute("UPDATE refunds SET status = 'done', provider_transaction_key = ?, done_at = ? WHERE id = ?", (tx_key, now, refund_id))
        p = _row(conn, r["payment_id"])
        new_ref = min(p["amount"], p["refunded_amount"] + r["amount"])
        st = "refunded" if new_ref >= p["amount"] else "partial_refunded"
        conn.execute("UPDATE payments SET refunded_amount = ?, status = ?, updated_at = ? WHERE id = ?", (new_ref, st, now, p["id"]))
        limits.add_refund(conn, p["order_id"], r["amount"])
        o = order_status.get_order(conn, p["order_id"])
        if st == "refunded" and o["refund_pending"]:
            conn.execute("UPDATE orders SET refund_pending = 0, updated_at = ? WHERE id = ?", (now, o["id"]))
        aud = events.order_audience(conn, o["id"])
        events.emit(conn, "payment.refunded", user_ids=aud["user_ids"], order_id=o["id"], notify=True, title="테스트 환불이 끝났어요",
                    body="실제로 돈이 오가지 않는 테스트 환불이에요",
                    payload={"order_id": o["public_id"], "payment_id": p["public_id"], "refund_id": r["public_id"], "amount": r["amount"],
                             "is_test": True})


def request_full_refund(order_id: int, *, reason: str, requested_by_user_id: int | None, conn=None, db_path=None) -> dict:
    """결제 후 취소·거절을 커밋한 뒤. 전액 환불을 시작한다. 던지지 않는다(정리 작업이 이어받는다)."""
    own = None
    try:
        if conn is None or conn.in_transaction:
            own = core_db.connect(_db_path(conn, db_path))
            c = own
        else:
            c = conn
        p = c.execute("SELECT * FROM payments WHERE order_id = ? AND status IN ('paid','partial_refunded','refunded') ORDER BY attempt_no DESC LIMIT 1",
                      (order_id,)).fetchone()
        if not p:
            return {"refund_id": None, "status": "no_payment"}
        busy = c.execute("SELECT * FROM refunds WHERE payment_id = ? AND status IN ('processing','unknown') ORDER BY id DESC LIMIT 1",
                         (p["id"],)).fetchone()
        if busy:
            return {"refund_id": busy["public_id"], "status": busy["status"]}
        if p["status"] == "refunded":
            last = c.execute("SELECT * FROM refunds WHERE payment_id = ? AND status = 'done' ORDER BY id DESC LIMIT 1", (p["id"],)).fetchone()
            return {"refund_id": last["public_id"] if last else None, "status": "done"}
        r = _refund_internal(c, p["id"], reason=reason or "주문 취소", requested_by=requested_by_user_id, full=True)
        return {"refund_id": r["public_id"] if r else None, "status": r["status"] if r else "none"}
    except Exception as exc:
        log.error("request_full_refund 실패 order=%s: %s", order_id, type(exc).__name__)
        return {"refund_id": None, "status": "error"}
    finally:
        if own is not None:
            own.close()


def cancel_for_api(conn, actor, public_id: str, reason: str, idem_key: str | None) -> dict:
    key = idempotency.check_key(idem_key)
    endpoint = "payments.cancel:" + public_id
    remember_db(conn)
    refund_after = False
    with tx(conn):
        p = _get_payment(conn, public_id)
        if not p or (actor.role != "admin" and actor.user_id != p["payer_user_id"]):
            raise errors.not_found("결제를 찾을 수 없어요")
        s = idempotency.begin(conn, actor.user_id, endpoint, key, {"reason": reason})
        if s:
            return s.body
        o = order_status.get_order(conn, p["order_id"])
        if p["status"] == "pending":
            conn.execute("UPDATE payments SET status = 'canceled', failure_kind = 'canceled_by_payer', updated_at = ? WHERE id = ?",
                         (clock.now_iso(), p["id"]))
        elif p["status"] in ("paid", "partial_refunded"):
            if o["status"] == "paid":
                order_status.transition(conn, o["id"], "canceled", actor_type=_actor_type(actor), actor_user_id=actor.user_id,
                                        reason_code="payment_canceled", note=reason[:200], expect_from="paid")
                from . import approvals
                approvals.cancel_for_order(conn, o["id"], reason="payment_canceled")
            elif o["status"] not in ("canceled", "store_rejected"):
                raise errors.conflict("payment_not_cancelable", "가게가 주문을 받은 뒤에는 결제를 바로 취소할 수 없어요. 주문 취소 요청을 해 주세요")
            refund_after = True
        else:
            raise errors.conflict("payment_not_cancelable", "지금은 이 결제를 취소할 수 없어요")
    if refund_after:
        request_full_refund(o["id"], reason=reason or "결제 취소", requested_by_user_id=actor.user_id, conn=conn)
    body = {"payment": view(conn, _row(conn, p["id"]), viewer=actor)}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 200, body)
    return body


def refund_for_api(conn, actor, public_id: str, amount, reason: str, idem_key: str | None) -> tuple[int, dict]:
    key = idempotency.check_key(idem_key)
    endpoint = "payments.refund:" + public_id
    remember_db(conn)
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise errors.bad_request("invalid_request", "환불 금액을 다시 확인해 주세요", fields={"amount": "1원 이상 정수로 넣어 주세요"})
    with tx(conn):
        p = _get_payment(conn, public_id)
        if not p:
            raise errors.not_found("결제를 찾을 수 없어요")
        o = order_status.get_order(conn, p["order_id"])
        if actor.role == "merchant" and not conn.execute("SELECT 1 FROM restaurant_staff WHERE user_id = ? AND restaurant_id = ?",
                                                         (actor.user_id, o["restaurant_id"])).fetchone():
            raise errors.not_found("결제를 찾을 수 없어요")
        s = idempotency.begin(conn, actor.user_id, endpoint, key, {"amount": amount, "reason": reason})
        if s:
            return s.status, s.body
        if p["status"] not in ("paid", "partial_refunded"):
            raise errors.conflict("payment_not_refundable", "환불할 수 있는 결제가 아니에요")
        held = conn.execute("SELECT coalesce(sum(amount),0) FROM refunds WHERE payment_id = ? AND status IN ('done','processing','unknown')",
                            (p["id"],)).fetchone()[0]
        if amount > p["amount"] - held:
            raise errors.conflict("refund_exceeds_balance", "환불할 수 있는 금액보다 많아요")
        audit.audit(conn, "payment.refund_request", actor_user_id=actor.user_id, target_type="payment", target_id=public_id,
                    detail={"amount": amount})
    r = _refund_internal(conn, p["id"], reason=reason, requested_by=actor.user_id, full=False, amount=amount,
                         idem=f"rfa_{p['public_id']}_{hashlib.sha256(key.encode()).hexdigest()[:16]}")
    body = {"refund": refund_view(r, p["public_id"]), "payment": view(conn, _row(conn, p["id"]), viewer=actor)}
    with tx(conn):
        idempotency.finish(conn, actor.user_id, endpoint, key, 201, body)
    return 201, body


# ============================================================================ 조회로 맞추기(웹훅·정리 작업)
def _sync_refunds(conn, pay_id: int, pp: ProviderPayment) -> None:
    pg_done = sum(r.amount for r in pp.refunds if r.status == "done")
    ours = conn.execute("SELECT * FROM refunds WHERE payment_id = ? ORDER BY id", (pay_id,)).fetchall()
    done = sum(r["amount"] for r in ours if r["status"] == "done")
    for r in ours:
        if r["status"] in ("processing", "unknown") and done + r["amount"] <= pg_done:
            _refund_done(conn, r["id"], None)
            done += r["amount"]


def sync_payment(conn, pay_id: int) -> str:
    """PG 를 다시 조회한 현재 상태를 기준으로 반영한다(웹훅 본문은 믿지 않는다)."""
    p = _row(conn, pay_id)
    prov = provider(conn)
    try:
        pp = prov.get_payment(p["provider_payment_key"]) if p["provider_payment_key"] else prov.get_payment_by_order(p["pg_order_id"])
    except ProviderError as e:
        if e.kind == "not_found" and p["status"] in IN_FLIGHT and (p["status"] != "pending" or p["expires_at"] <= clock.now_iso()):
            return _mark_failed(conn, pay_id, "expired", e.provider_code, status="expired")
        return p["status"]
    if pp.status == "IN_PROGRESS" and p["status"] in ("confirming", "unknown") and p["provider_payment_key"]:
        return _call_confirm(conn, pay_id)            # 승인 요청이 PG 에 닿지 않았다 → 같은 멱등키로 다시
    if pp.our_status == "pending":
        if p["expires_at"] <= clock.now_iso():
            return _mark_failed(conn, pay_id, "expired", "EXPIRED", status="expired")
        return p["status"]
    if pp.our_status in ("refunded", "partial_refunded") and p["status"] in IN_FLIGHT:
        return _mark_paid(conn, pay_id, pp)
    return _apply_provider_payment(conn, pay_id, pp)


def receive_webhook(conn, provider_name: str, headers, raw_body: bytes) -> int | None:
    """서명 검증 → 중복 판정 → 저장. 새 이벤트면 id, 이미 받은 것이면 None. 서명이 틀리면 WebhookRejected."""
    remember_db(conn)
    prov = provider(conn)
    if prov.name != provider_name:
        raise errors.not_found("없는 주소예요")
    ev = prov.verify_webhook(headers, raw_body)
    with tx(conn):
        try:
            cur = conn.execute(
                """INSERT INTO payment_webhook_events(provider, dedup_key, event_type, provider_payment_key, pg_order_id, transmission_id,
                                                      transmission_time, retried_count, body_sha256, status, received_at)
                   VALUES (?,?,?,?,?,?,?,?,?, 'received', ?)""",
                (provider_name, ev.dedup_key, ev.event_type, (ev.provider_payment_key or "")[:200] or None, (ev.pg_order_id or "")[:64] or None,
                 None, ev.transmission_time, ev.retried_count, hashlib.sha256(raw_body).hexdigest(), clock.now_iso()))
        except sqlite3.IntegrityError:
            return None
    return cur.lastrowid


def process_webhook(conn, event_id: int) -> str:
    e = conn.execute("SELECT * FROM payment_webhook_events WHERE id = ?", (event_id,)).fetchone()
    if not e or e["status"] in ("processed", "ignored"):
        return e["status"] if e else "missing"
    p = None
    if e["provider_payment_key"]:
        p = conn.execute("SELECT * FROM payments WHERE provider_payment_key = ?", (e["provider_payment_key"],)).fetchone()
    if p is None and e["pg_order_id"]:
        p = conn.execute("SELECT * FROM payments WHERE pg_order_id = ?", (e["pg_order_id"],)).fetchone()
    try:
        if p is None:
            st, err = "ignored", "unknown_payment"
        else:
            before = p["status"]
            after = sync_payment(conn, p["id"])
            st, err = ("processed" if after != before else "ignored"), None
    except Exception as exc:
        st, err = "error", type(exc).__name__
    with tx(conn):
        conn.execute("UPDATE payment_webhook_events SET status = ?, error = ?, processed_at = ? WHERE id = ?", (st, err, clock.now_iso(), event_id))
    return st


def process_webhook_bg(db_path: str, event_id: int) -> None:
    conn = core_db.connect(db_path)
    try:
        process_webhook(conn, event_id)
    finally:
        conn.close()


def reconcile(conn) -> dict:
    """정리 작업(결제 설계 9절). 30초마다. 각 항목의 실패는 다음 차례에 다시 한다."""
    remember_db(conn)
    now = clock.now()
    now_s = clock.iso(now)
    stale = clock.iso(now - timedelta(seconds=STALE_SEC))
    out = {"payments": 0, "refunds": 0, "webhooks": 0, "reservations": 0, "refund_pending": 0}

    def _each(rows, fn, k):
        for r in rows:
            try:
                fn(r)
                out[k] += 1
            except Exception as exc:
                log.error("reconcile %s 실패: %s", k, type(exc).__name__)

    _each(conn.execute("SELECT id FROM payments WHERE (status = 'pending' AND expires_at <= ?) OR (status = 'confirming' AND updated_at <= ?)"
                       " OR status = 'unknown'", (now_s, stale)).fetchall(),
          lambda r: sync_payment(conn, r["id"]), "payments")
    _each(conn.execute("SELECT r.id, r.payment_id FROM refunds r WHERE r.status IN ('processing','unknown') AND r.created_at <= ?",
                       (stale,)).fetchall(), lambda r: _resync_refund(conn, r), "refunds")
    _each(conn.execute("SELECT id FROM payment_webhook_events WHERE status IN ('received','error') AND received_at <= ?", (stale,)).fetchall(),
          lambda r: process_webhook(conn, r["id"]), "webhooks")
    _each(conn.execute("""SELECT r.order_id FROM limit_reservations r JOIN orders o ON o.id = r.order_id
                          WHERE r.status = 'held' AND r.expires_at <= ? AND o.status <> 'awaiting_approval'""", (now_s,)).fetchall(),
          lambda r: _expire_reservation(conn, r["order_id"]), "reservations")
    _each(conn.execute("""SELECT o.id FROM orders o JOIN payments p ON p.order_id = o.id AND p.status IN ('paid','partial_refunded')
                          WHERE o.refund_pending = 1 AND NOT EXISTS (SELECT 1 FROM refunds f WHERE f.payment_id = p.id
                          AND f.status IN ('processing','unknown')) AND o.updated_at <= ?""", (stale,)).fetchall(),
          lambda r: request_full_refund(r["id"], reason="정리 작업 환불", requested_by_user_id=None, conn=conn), "refund_pending")
    return out


def _resync_refund(conn, r) -> None:
    p = _row(conn, r["payment_id"])
    prov = provider(conn)
    pp = prov.get_payment(p["provider_payment_key"]) if p["provider_payment_key"] else prov.get_payment_by_order(p["pg_order_id"])
    _sync_refunds(conn, p["id"], pp)


def _expire_reservation(conn, order_id: int) -> None:
    with tx(conn):
        if conn.execute(f"SELECT 1 FROM payments WHERE order_id = ? AND status IN ({','.join('?' * len(IN_FLIGHT))})",
                        (order_id, *IN_FLIGHT)).fetchone():
            return
        o = order_status.get_order(conn, order_id)
        if o["status"] == "awaiting_payment":
            order_status.transition(conn, order_id, "payment_failed", actor_type="system", reason_code="payment_expired")
        if o["status"] in ("awaiting_payment",) + S.DONE_FAIL:
            limits.release(conn, order_id)


jobs.register("payments.reconcile", STALE_SEC, reconcile)


# ============================================================================ 일관성 점검(결제 설계 7-2, P20)
def consistency_violations(conn) -> dict:
    """규칙 I1·I3·I4 에 어긋나는 줄 수. 한도 예약이 있는 주문(결제 흐름을 탄 주문)만 본다. 정상이면 모두 0.
    I1 은 음식점이 부분 환불을 여러 번 해 결제가 refunded 가 된 진행 중 주문(음식점의 전액 보상)도 정상으로 본다."""
    paid = "','".join(S.PAID_STATES)
    q = {
        "I1_paid_order_without_paid_payment": f"""SELECT count(*) FROM orders o JOIN limit_reservations r ON r.order_id = o.id
            WHERE o.status IN ('{paid}') AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.id
            AND p.status IN ('paid','partial_refunded','refunded') AND p.amount = o.total_amount)""",
        "I3_refunds_over_amount": """SELECT count(*) FROM payments p WHERE (SELECT coalesce(sum(amount),0) FROM refunds f WHERE f.payment_id = p.id
            AND f.status IN ('done','processing','unknown')) > p.amount""",
        "I3_refunded_amount_mismatch": """SELECT count(*) FROM payments p WHERE p.refunded_amount <> (SELECT coalesce(sum(amount),0)
            FROM refunds f WHERE f.payment_id = p.id AND f.status = 'done')""",
        "I4_paid_order_not_captured": f"""SELECT count(*) FROM orders o JOIN limit_reservations r ON r.order_id = o.id
            WHERE o.status IN ('{paid}') AND r.status <> 'captured'""",
        "I4_waiting_order_not_held": """SELECT count(*) FROM orders o JOIN limit_reservations r ON r.order_id = o.id
            WHERE o.status IN ('awaiting_approval','awaiting_payment') AND r.status <> 'held'""",
        "I4_unpaid_end_not_released": """SELECT count(*) FROM orders o JOIN limit_reservations r ON r.order_id = o.id
            WHERE o.status IN ('approval_rejected','approval_expired','payment_failed','canceled','store_rejected') AND r.status = 'held'""",
        "money_kept_without_order": """SELECT count(*) FROM orders o JOIN payments p ON p.order_id = o.id
            WHERE o.status IN ('approval_rejected','approval_expired','payment_failed','canceled','store_rejected')
            AND p.status IN ('paid','partial_refunded') AND o.refund_pending = 0""",
        "captured_refund_mismatch": """SELECT count(*) FROM limit_reservations r JOIN payments p ON p.order_id = r.order_id
            AND p.status IN ('paid','partial_refunded','refunded') WHERE r.refunded_amount <> p.refunded_amount""",
    }
    return {k: conn.execute(v).fetchone()[0] for k, v in q.items()}


# ============================================================================ 무인 결제 동의(mock 만)
def stored_method_view(conn, guardian_user_id: int, member_user_id: int) -> dict:
    r = conn.execute("""SELECT * FROM stored_method_consents WHERE guardian_user_id = ? AND member_user_id = ? AND revoked_at IS NULL
                        ORDER BY id DESC LIMIT 1""", (guardian_user_id, member_user_id)).fetchone()
    return {"consent": {"provider": r["provider"], "method_label": STORED_LABEL, "consented_at": r["consented_at"]} if r else None,
            "supported": pg.choose() == "mock"}


def stored_method_put(conn, actor, member_user_id: int, token: str = "mock_pm_ok") -> dict:
    from .pg.mock import TOKENS
    if pg.choose() != "mock":
        raise errors.conflict("stored_method_unsupported", "지금 결제 방식에서는 무인 결제를 쓸 수 없어요(추가 계약 필요)")
    if token not in TOKENS:
        raise errors.bad_request("invalid_request", "테스트 결제수단을 다시 골라 주세요", fields={"test_token": "값을 다시 확인해 주세요"})
    now = clock.now_iso()
    conn.execute("UPDATE stored_method_consents SET revoked_at = ? WHERE guardian_user_id = ? AND member_user_id = ? AND revoked_at IS NULL",
                 (now, actor.user_id, member_user_id))
    conn.execute("""INSERT INTO stored_method_consents(guardian_user_id, member_user_id, provider, method_token, consent_text_version, consented_at)
                    VALUES (?,?, 'mock', ?, ?, ?)""", (actor.user_id, member_user_id, token, CONSENT_VERSION, now))
    audit.audit(conn, "payment.stored_method.consent", actor_user_id=actor.user_id, target_type="user", target_id=member_user_id,
                detail={"version": CONSENT_VERSION})
    return stored_method_view(conn, actor.user_id, member_user_id)


def stored_method_delete(conn, actor, member_user_id: int) -> None:
    conn.execute("UPDATE stored_method_consents SET revoked_at = ? WHERE guardian_user_id = ? AND member_user_id = ? AND revoked_at IS NULL",
                 (clock.now_iso(), actor.user_id, member_user_id))
    audit.audit(conn, "payment.stored_method.revoke", actor_user_id=actor.user_id, target_type="user", target_id=member_user_id)


def mock_checkout_page(conn, pg_order_id: str) -> str | None:
    import html
    prov = provider(conn)
    if prov.name != "mock":
        return None
    s = prov.session(pg_order_id)
    if not s:
        return None
    oid = html.escape(pg_order_id)
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>밥마중 테스트 결제창</title><style>body{{font-family:sans-serif;max-width:420px;margin:24px auto;padding:0 16px;font-size:18px}}
.b{{background:#fef3c7;border:2px solid #b45309;padding:12px;border-radius:8px;font-weight:bold}}
button{{font-size:20px;min-height:56px;width:100%;margin-top:12px;border-radius:8px}}.ok{{background:#9A3309;color:#fff;border:0}}</style></head>
<body><p class="b">밥마중 테스트 결제창 · 실제 결제가 아닙니다</p><h1>{html.escape(s['order_name'])}</h1>
<p>결제 금액(테스트): <strong>{s['amount']:,}원</strong></p><p>카드 정보를 입력하지 않아요. 돈이 나가지 않아요.</p>
<form method="post" action="/mockpg/authorize"><input type="hidden" name="orderId" value="{oid}">
<button class="ok" name="action" value="approve">테스트 결제 승인</button>
<button name="action" value="cancel">취소</button></form></body></html>"""
