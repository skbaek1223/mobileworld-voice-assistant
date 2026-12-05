"""토스페이먼츠 **테스트 환경** 어댑터(toss_test). 결제 설계 5-2.

- 켜지는 조건: PAYMENT_PROVIDER=toss_test 이고 TOSS_CLIENT_KEY·TOSS_SECRET_KEY 가 둘 다 `test_` 로 시작(D12). live_ 키는 registry 가 거부.
- 이 저장소에서는 키가 없어 **실제 호출을 한 번도 하지 않았다(미검증)**. 표시: 미구현(코드만 있음, 검증 불가) — 결제 설계 12절.
- 시크릿 키는 로그·응답에 넣지 않는다. 무인 결제(stored_method)는 지원하지 않는다(빌링 계약 필요).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request

from ...core import clock
from .base import Capabilities, CheckoutSession, PaymentRequest, ProviderError, ProviderPayment, ProviderRefund, WebhookEvent, WebhookRejected
from .mock import SIG_HEADER, TIME_HEADER, WEBHOOK_MAX_SKEW_SEC, parse_webhook_body

API = "https://api.tosspayments.com"
DECLINED = ("REJECT_CARD_PAYMENT", "REJECT_CARD_COMPANY", "INVALID_STOPPED_CARD")
ALREADY = ("ALREADY_PROCESSED_PAYMENT", "ALREADY_CANCELED_PAYMENT", "DUPLICATED_REQUEST")
CONFIG = ("UNAUTHORIZED_KEY", "INVALID_API_KEY", "API_KEY_ACCESS_DENIED")


def classify(code: str | None) -> str:
    if not code:
        return "unknown"
    if code in DECLINED or code.startswith("EXCEED_MAX"):
        return "declined"
    if code == "NOT_FOUND_PAYMENT_SESSION":
        return "expired"
    if code in ALREADY:
        return "already_processed"
    if code in CONFIG:
        return "config"
    if code == "NOT_FOUND_PAYMENT":
        return "not_found"
    return "unknown"


class TossTest:
    name = "toss_test"
    is_test = True
    capabilities = Capabilities(stored_method=False, partial_refund=True, webhooks=bool(os.environ.get("TOSS_SECURITY_KEY")))

    def __init__(self, client_key: str, secret_key: str, security_key: str | None = None):
        if not (client_key.startswith("test_") and secret_key.startswith("test_")):
            raise RuntimeError("toss_test 에는 test_ 키만 쓸 수 있습니다")
        self._client_key, self._secret, self._security = client_key, secret_key, security_key

    def _req(self, method: str, path: str, body: dict | None = None, idem: str | None = None) -> dict:
        auth = base64.b64encode((self._secret + ":").encode()).decode()
        headers = {"Authorization": "Basic " + auth, "Content-Type": "application/json"}
        if idem:
            headers["Idempotency-Key"] = idem
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:        # 응답 30초 제한(설계 5-2)
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                code = json.loads(e.read()).get("code")
            except Exception:
                code = None
            if e.code >= 500:
                raise ProviderError("unknown", code, retry_same_key=True)
            raise ProviderError(classify(code), code)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ProviderError("unavailable", "NETWORK", retry_same_key=True)

    @staticmethod
    def _to_payment(d: dict) -> ProviderPayment:
        refunds = tuple(ProviderRefund(c.get("transactionKey", ""), int(c.get("cancelAmount", 0)),
                                       "done" if c.get("cancelStatus") == "DONE" else "processing") for c in (d.get("cancels") or []))
        return ProviderPayment(d.get("paymentKey", ""), d.get("orderId", ""), d.get("status", ""), int(d.get("totalAmount", 0)),
                               int(d.get("balanceAmount", 0)), d.get("method"), d.get("approvedAt"), refunds)

    def request_payment(self, req: PaymentRequest) -> CheckoutSession:
        return CheckoutSession("sdk", {"clientKey": self._client_key, "orderId": req.pg_order_id, "amount": req.amount,
                                       "orderName": req.order_name, "customerKey": req.customer_key,
                                       "successUrl": req.success_url, "failUrl": req.fail_url}, req.expires_at)

    def confirm(self, *, provider_payment_key, pg_order_id, amount, idempotency_key) -> ProviderPayment:
        d = self._req("POST", "/v1/payments/confirm", {"paymentKey": provider_payment_key, "orderId": pg_order_id, "amount": amount},
                      idempotency_key)
        return self._to_payment(d)

    def charge_stored(self, **kw):
        raise ProviderError("config", "STORED_METHOD_UNSUPPORTED")

    def get_payment(self, provider_payment_key) -> ProviderPayment:
        return self._to_payment(self._req("GET", "/v1/payments/" + provider_payment_key))

    def get_payment_by_order(self, pg_order_id) -> ProviderPayment:
        return self._to_payment(self._req("GET", "/v1/payments/orders/" + pg_order_id))

    def cancel(self, *, provider_payment_key, reason, idempotency_key) -> ProviderPayment:
        return self._to_payment(self._req("POST", f"/v1/payments/{provider_payment_key}/cancel", {"cancelReason": reason[:200]},
                                          idempotency_key))

    def refund(self, *, provider_payment_key, amount, refundable_amount, reason, idempotency_key) -> ProviderPayment:
        return self._to_payment(self._req("POST", f"/v1/payments/{provider_payment_key}/cancel",
                                          {"cancelReason": reason[:200], "cancelAmount": amount, "refundableAmount": refundable_amount},
                                          idempotency_key))

    def verify_webhook(self, headers, raw_body: bytes) -> WebhookEvent:
        if not self._security:
            raise WebhookRejected("보안 키가 없어 웹훅을 받지 않음")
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
        mac = base64.b64encode(hmac.new(self._security.encode(), raw_body + b":" + t.encode(), hashlib.sha256).digest()).decode()
        if not any(hmac.compare_digest("v1:" + mac, s.strip()) for s in sig.split(",")):
            raise WebhookRejected("서명 불일치")
        return parse_webhook_body(raw_body, t, h.get("tosspayments-webhook-transmission-retried-count"))
