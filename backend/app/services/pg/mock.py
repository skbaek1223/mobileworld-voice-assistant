"""내부 모의 PG(mock) — 외부 통신 없음, 실제 돈 없음. "PG 쪽 장부"는 mock_pg_* 표(마이그레이션 040).

결제 키는 'mockpay_' 로 시작한다. 결제수단은 테스트 토큰뿐이다(카드 정보 없음).

| 토큰 | 동작 |
|---|---|
| mock_pm_ok                  | 승인 성공 |
| mock_pm_declined            | 카드사 거절(declined) |
| mock_pm_insufficient        | 잔액·한도 부족(declined) |
| mock_pm_timeout_then_paid   | 승인 응답은 시간 초과(unknown)인데 장부에는 결제 완료 |
| mock_pm_timeout_then_failed | 승인 응답 시간 초과, 장부에는 실패 |
| mock_pm_refund_fail         | 승인은 되고 환불이 실패 |

웹훅 서명: HMAC-SHA256(secret, f"{본문}:{전송시각}") → base64, 헤더 `tosspayments-webhook-signature: v1:<값>`,
`tosspayments-webhook-transmission-time: <유닉스 초>`. 5분 넘게 차이 나면 거부.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import timedelta

from ...core import clock
from .base import (Capabilities, CheckoutSession, PaymentRequest, ProviderError, ProviderPayment, ProviderRefund,
                   WebhookEvent, WebhookRejected)

TOKENS = ("mock_pm_ok", "mock_pm_declined", "mock_pm_insufficient", "mock_pm_timeout_then_paid",
          "mock_pm_timeout_then_failed", "mock_pm_refund_fail")
SIG_HEADER = "tosspayments-webhook-signature"
TIME_HEADER = "tosspayments-webhook-transmission-time"
WEBHOOK_MAX_SKEW_SEC = 300
_SECRET = os.environ.get("MOCK_PG_SECRET") or secrets.token_hex(32)     # 없으면 시작할 때 무작위(설계 5-3)


def _letters(n: int) -> str:
    import string
    return "".join(secrets.choice(string.ascii_letters) for _ in range(n))     # 숫자만 길게 이어지지 않게(카드번호처럼 보이지 않게)


class MockPG:
    name = "mock"
    is_test = True
    capabilities = Capabilities(stored_method=True, partial_refund=True, webhooks=True)

    def __init__(self, db_path):
        self.db_path = str(db_path)
        self.webhook_secret = _SECRET

    # ------------------------------------------------------------------ 장부 연결
    @contextmanager
    def _ledger(self):
        conn = sqlite3.connect(self.db_path, timeout=10, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _call(self, c, op, pg_order_id=None, payment_key=None):
        c.execute("INSERT INTO mock_pg_calls(op, pg_order_id, payment_key, at) VALUES (?,?,?,?)",
                  (op, pg_order_id, payment_key, clock.now_iso()))

    def _idem_get(self, c, key, op):
        r = c.execute("SELECT op, result_json FROM mock_pg_idempotency WHERE idem_key = ?", (key,)).fetchone()
        if not r:
            return None
        if r["op"] != op:
            raise ProviderError("invalid_request", "IDEMPOTENCY_KEY_REUSED")
        return json.loads(r["result_json"])

    def _idem_put(self, c, key, op, result):
        c.execute("INSERT OR REPLACE INTO mock_pg_idempotency(idem_key, op, result_json, created_at) VALUES (?,?,?,?)",
                  (key, op, json.dumps(result), clock.now_iso()))

    def _view(self, c, key) -> ProviderPayment:
        p = c.execute("SELECT * FROM mock_pg_payments WHERE payment_key = ?", (key,)).fetchone()
        if not p:
            raise ProviderError("not_found", "NOT_FOUND_PAYMENT")
        rf = tuple(ProviderRefund(r["transaction_key"], r["amount"], r["status"])
                   for r in c.execute("SELECT * FROM mock_pg_refunds WHERE payment_key = ? ORDER BY created_at", (key,)))
        return ProviderPayment(p["payment_key"], p["pg_order_id"], p["status"], p["amount"], p["balance"], p["method_label"],
                               p["approved_at"], rf)

    # ------------------------------------------------------------------ 결제창(guardian_present)
    def request_payment(self, req: PaymentRequest) -> CheckoutSession:
        with self._ledger() as c:
            self._call(c, "request_payment", req.pg_order_id)
            c.execute("INSERT OR REPLACE INTO mock_pg_sessions(pg_order_id, amount, order_name, success_url, fail_url, created_at, expires_at)"
                      " VALUES (?,?,?,?,?,?,?)", (req.pg_order_id, req.amount, req.order_name, req.success_url, req.fail_url,
                                                  clock.now_iso(), req.expires_at))
        return CheckoutSession("redirect", {"url": "/mockpg/checkout?orderId=" + req.pg_order_id, "amount": req.amount,
                                            "order_name": req.order_name}, req.expires_at)

    def session(self, pg_order_id: str):
        with self._ledger() as c:
            r = c.execute("SELECT * FROM mock_pg_sessions WHERE pg_order_id = ?", (pg_order_id,)).fetchone()
            return dict(r) if r else None

    def authorize(self, pg_order_id: str, token: str = "mock_pm_ok") -> dict:
        """모의 결제창의 [테스트 결제 승인]. 장부에 IN_PROGRESS 결제를 만들고 돌아갈 주소를 준다(토스와 같은 모양)."""
        if token not in TOKENS:
            token = "mock_pm_ok"
        with self._ledger() as c:
            s = c.execute("SELECT * FROM mock_pg_sessions WHERE pg_order_id = ?", (pg_order_id,)).fetchone()
            if not s or s["expires_at"] <= clock.now_iso():
                raise ProviderError("expired", "NOT_FOUND_PAYMENT_SESSION")
            self._call(c, "authorize", pg_order_id)
            old = c.execute("SELECT payment_key FROM mock_pg_payments WHERE pg_order_id = ?", (pg_order_id,)).fetchone()
            key = old["payment_key"] if old else "mockpay_" + _letters(20)
            if not old:
                now = clock.now_iso()
                c.execute("INSERT INTO mock_pg_payments(payment_key, pg_order_id, amount, balance, status, token, created_at, updated_at)"
                          " VALUES (?,?,?,?, 'IN_PROGRESS', ?, ?, ?)", (key, pg_order_id, s["amount"], s["amount"], token, now, now))
            sep = "&" if "?" in s["success_url"] else "?"
            return {"payment_key": key, "amount": s["amount"],
                    "redirect": f"{s['success_url']}{sep}paymentKey={key}&orderId={pg_order_id}&amount={s['amount']}"}

    def fail_redirect(self, pg_order_id: str, code: str = "PAY_PROCESS_CANCELED") -> str | None:
        s = self.session(pg_order_id)
        if not s:
            return None
        sep = "&" if "?" in s["fail_url"] else "?"
        return f"{s['fail_url']}{sep}code={code}&orderId={pg_order_id}"

    # ------------------------------------------------------------------ 승인
    def _apply_token_on_confirm(self, c, key, token):
        now = clock.now_iso()
        if token in ("mock_pm_declined", "mock_pm_insufficient"):
            c.execute("UPDATE mock_pg_payments SET status='ABORTED', updated_at=? WHERE payment_key=?", (now, key))
            return ProviderError("declined", "REJECT_CARD_PAYMENT" if token == "mock_pm_declined" else "EXCEED_MAX_AMOUNT")
        if token == "mock_pm_timeout_then_failed":
            c.execute("UPDATE mock_pg_payments SET status='ABORTED', updated_at=? WHERE payment_key=?", (now, key))
            return ProviderError("unknown", "TIMEOUT", retry_same_key=True)
        c.execute("UPDATE mock_pg_payments SET status='DONE', approved_at=?, method_label='테스트 결제수단', updated_at=? WHERE payment_key=?",
                  (now, now, key))
        if token == "mock_pm_timeout_then_paid":
            return ProviderError("unknown", "TIMEOUT", retry_same_key=True)
        return None

    def confirm(self, *, provider_payment_key: str, pg_order_id: str, amount: int, idempotency_key: str) -> ProviderPayment:
        err = None
        with self._ledger() as c:
            self._call(c, "confirm", pg_order_id, provider_payment_key)
            saved = self._idem_get(c, idempotency_key, "confirm")
            if saved is None:
                p = c.execute("SELECT * FROM mock_pg_payments WHERE payment_key = ?", (provider_payment_key,)).fetchone()
                if not p:
                    raise ProviderError("not_found", "NOT_FOUND_PAYMENT_SESSION")
                if p["pg_order_id"] != pg_order_id or p["amount"] != amount:
                    raise ProviderError("invalid_request", "INVALID_REQUEST")
                if p["status"] != "IN_PROGRESS":
                    raise ProviderError("already_processed", "ALREADY_PROCESSED_PAYMENT")
                err = self._apply_token_on_confirm(c, provider_payment_key, p["token"])
                self._idem_put(c, idempotency_key, "confirm", {"error": [err.kind, err.provider_code] if err else None})
            elif saved.get("error"):
                k, code = saved["error"]
                if k != "unknown":            # 시간 초과였던 요청을 같은 키로 다시 보내면 장부 결과를 돌려준다
                    err = ProviderError(k, code)
            view = self._view(c, provider_payment_key)
        if err:
            raise err
        return view

    def charge_stored(self, *, pg_order_id: str, amount: int, token: str, idempotency_key: str) -> ProviderPayment:
        """무인 결제(stored_method): 등록된 테스트 결제수단으로 바로 결제."""
        if token not in TOKENS:
            raise ProviderError("invalid_request", "INVALID_BILLING_KEY")
        err = None
        with self._ledger() as c:
            self._call(c, "charge_stored", pg_order_id)
            saved = self._idem_get(c, idempotency_key, "charge")
            old = c.execute("SELECT payment_key FROM mock_pg_payments WHERE pg_order_id = ?", (pg_order_id,)).fetchone()
            if saved is None:
                if old:
                    raise ProviderError("already_processed", "DUPLICATED_ORDER_ID")
                key = "mockpay_" + _letters(20)
                now = clock.now_iso()
                c.execute("INSERT INTO mock_pg_payments(payment_key, pg_order_id, amount, balance, status, token, created_at, updated_at)"
                          " VALUES (?,?,?,?, 'IN_PROGRESS', ?, ?, ?)", (key, pg_order_id, amount, amount, token, now, now))
                err = self._apply_token_on_confirm(c, key, token)
                self._idem_put(c, idempotency_key, "charge", {"key": key, "error": [err.kind, err.provider_code] if err else None})
            else:
                key = saved["key"]
                if saved.get("error") and saved["error"][0] != "unknown":
                    err = ProviderError(*saved["error"])
            view = self._view(c, key)
        if err:
            raise err
        return view

    # ------------------------------------------------------------------ 조회
    def get_payment(self, provider_payment_key: str) -> ProviderPayment:
        with self._ledger() as c:
            self._call(c, "get_payment", None, provider_payment_key)
            return self._view(c, provider_payment_key)

    def get_payment_by_order(self, pg_order_id: str) -> ProviderPayment:
        with self._ledger() as c:
            self._call(c, "get_payment_by_order", pg_order_id)
            r = c.execute("SELECT payment_key FROM mock_pg_payments WHERE pg_order_id = ?", (pg_order_id,)).fetchone()
            if not r:
                raise ProviderError("not_found", "NOT_FOUND_PAYMENT")
            return self._view(c, r["payment_key"])

    # ------------------------------------------------------------------ 취소·환불
    def _refund(self, c, key, amount, idem, op):
        saved = self._idem_get(c, idem, op)
        if saved is not None:
            if saved.get("error"):
                raise ProviderError(*saved["error"])
            return
        p = c.execute("SELECT * FROM mock_pg_payments WHERE payment_key = ?", (key,)).fetchone()
        if not p:
            raise ProviderError("not_found", "NOT_FOUND_PAYMENT")
        if p["status"] not in ("DONE", "PARTIAL_CANCELED"):
            raise ProviderError("already_processed", "ALREADY_CANCELED_PAYMENT" if p["status"] == "CANCELED" else "NOT_CANCELABLE_PAYMENT")
        if amount <= 0 or amount > p["balance"]:
            raise ProviderError("invalid_request", "NOT_CANCELABLE_AMOUNT")
        now = clock.now_iso()
        tkey = "mocktx_" + _letters(16)
        if p["token"] == "mock_pm_refund_fail":
            c.execute("INSERT INTO mock_pg_refunds(transaction_key, payment_key, amount, status, idem_key, created_at) VALUES (?,?,?,?,?,?)",
                      (tkey, key, amount, "failed", idem, now))
            self._idem_put(c, idem, op, {"error": ["declined", "REFUND_FAILED"]})
            raise ProviderError("declined", "REFUND_FAILED")
        bal = p["balance"] - amount
        c.execute("UPDATE mock_pg_payments SET balance = ?, status = ?, updated_at = ? WHERE payment_key = ?",
                  (bal, "CANCELED" if bal == 0 else "PARTIAL_CANCELED", now, key))
        c.execute("INSERT INTO mock_pg_refunds(transaction_key, payment_key, amount, status, idem_key, created_at) VALUES (?,?,?,?,?,?)",
                  (tkey, key, amount, "done", idem, now))
        self._idem_put(c, idem, op, {"tx": tkey})

    def cancel(self, *, provider_payment_key: str, reason: str, idempotency_key: str) -> ProviderPayment:
        with self._ledger() as c:
            self._call(c, "cancel", None, provider_payment_key)
            p = c.execute("SELECT balance FROM mock_pg_payments WHERE payment_key = ?", (provider_payment_key,)).fetchone()
            if not p:
                raise ProviderError("not_found", "NOT_FOUND_PAYMENT")
            if self._idem_get(c, idempotency_key, "refund") is None and p["balance"] == 0:
                raise ProviderError("already_processed", "ALREADY_CANCELED_PAYMENT")
            self._refund(c, provider_payment_key, p["balance"] or 1, idempotency_key, "refund")
            return self._view(c, provider_payment_key)

    def refund(self, *, provider_payment_key: str, amount: int, refundable_amount: int, reason: str,
               idempotency_key: str) -> ProviderPayment:
        with self._ledger() as c:
            self._call(c, "refund", None, provider_payment_key)
            p = c.execute("SELECT balance FROM mock_pg_payments WHERE payment_key = ?", (provider_payment_key,)).fetchone()
            if not p:
                raise ProviderError("not_found", "NOT_FOUND_PAYMENT")
            if self._idem_get(c, idempotency_key, "refund") is None and p["balance"] != refundable_amount:
                raise ProviderError("invalid_request", "REFUNDABLE_AMOUNT_MISMATCH")
            self._refund(c, provider_payment_key, amount, idempotency_key, "refund")
            return self._view(c, provider_payment_key)

    # ------------------------------------------------------------------ 웹훅
    def sign(self, raw_body: bytes, transmission_time: str) -> str:
        mac = hmac.new(self.webhook_secret.encode(), raw_body + b":" + transmission_time.encode(), hashlib.sha256).digest()
        return "v1:" + base64.b64encode(mac).decode()

    def make_webhook(self, *, payment_key: str, pg_order_id: str, status: str, event_id: str | None = None,
                     sent_at=None, retried: int = 0) -> tuple[dict, bytes]:
        """테스트·모의 PG 가 우리 웹훅 주소로 보낼 (헤더, 본문)을 만든다."""
        body = {"eventType": "PAYMENT_STATUS_CHANGED", "createdAt": clock.now_iso(),
                "data": {"paymentKey": payment_key, "orderId": pg_order_id, "status": status}}
        if event_id:
            body["eventId"] = event_id
        raw = json.dumps(body, separators=(",", ":")).encode()
        t = str(int((sent_at or clock.now()).timestamp()))
        return {SIG_HEADER: self.sign(raw, t), TIME_HEADER: t, "tosspayments-webhook-transmission-retried-count": str(retried),
                "content-type": "application/json"}, raw

    def verify_webhook(self, headers, raw_body: bytes) -> WebhookEvent:
        h = {k.lower(): v for k, v in headers.items()}
        t, sig = h.get(TIME_HEADER), h.get(SIG_HEADER) or ""
        if not t or not sig:
            raise WebhookRejected("서명 없음")
        try:
            sent = int(t)
        except ValueError:
            raise WebhookRejected("전송 시각 형식")
        if abs(clock.now().timestamp() - sent) > WEBHOOK_MAX_SKEW_SEC:
            raise WebhookRejected("전송 시각이 5분을 넘음")
        want = self.sign(raw_body, t)
        if not any(hmac.compare_digest(want, s.strip()) for s in sig.split(",")):
            raise WebhookRejected("서명 불일치")
        return parse_webhook_body(raw_body, t, h.get("tosspayments-webhook-transmission-retried-count"))


def parse_webhook_body(raw_body: bytes, t: str | None, retried: str | None) -> WebhookEvent:
    try:
        body = json.loads(raw_body)
    except ValueError:
        raise WebhookRejected("본문 형식")
    data = body.get("data") or {}
    dedup = body.get("eventId") or hashlib.sha256(raw_body).hexdigest()
    return WebhookEvent(dedup_key=str(dedup)[:128], event_type=str(body.get("eventType") or "unknown")[:64],
                        provider_payment_key=data.get("paymentKey"), pg_order_id=data.get("orderId"),
                        transmission_time=t, retried_count=int(retried) if (retried or "").isdigit() else None)


def default_expiry(minutes: int) -> str:
    return clock.after(timedelta(minutes=minutes))
