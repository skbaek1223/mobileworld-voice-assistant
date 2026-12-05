"""PaymentProvider 공통 자료형과 오류 분류(결제 설계 5절). 두 구현(mock, toss_test) 모두 is_test=True 다.

- 카드번호·유효기간·보안코드는 어떤 자료형에도 없다. method_label 은 "카드" 같은 글자뿐이다.
- confirm·cancel·refund 는 멱등키가 필수 인자다(재시도는 DB 에 저장한 같은 키로).
- 오류는 kind 로 나눈다. unavailable·unknown 은 "결과 모름" → 조회로 확정(결제 설계 9절).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

# PG 상태(토스 이름) → 우리 결제 상태
PG_STATUS = {
    "READY": "pending", "IN_PROGRESS": "pending", "WAITING_FOR_DEPOSIT": "pending",
    "DONE": "paid", "CANCELED": "refunded", "PARTIAL_CANCELED": "partial_refunded",
    "ABORTED": "failed", "EXPIRED": "expired",
}


@dataclass(frozen=True)
class Capabilities:
    stored_method: bool
    partial_refund: bool
    webhooks: bool


@dataclass(frozen=True)
class PaymentRequest:
    pg_order_id: str
    amount: int
    order_name: str            # "김치찌개 외 1건" — 개인정보 넣지 않음
    customer_key: str          # 결제 책임자별 무작위 값(이름·전화번호 금지)
    success_url: str
    fail_url: str
    expires_at: str


@dataclass(frozen=True)
class CheckoutSession:
    kind: str                  # sdk | redirect | none
    params: Mapping
    expires_at: str


@dataclass(frozen=True)
class ProviderRefund:
    transaction_key: str
    amount: int
    status: str                # done | processing | failed


@dataclass(frozen=True)
class ProviderPayment:
    provider_payment_key: str
    pg_order_id: str
    status: str                # PG 상태(토스 이름)
    total_amount: int
    balance_amount: int
    method_label: str | None
    approved_at: str | None
    refunds: tuple = field(default_factory=tuple)

    @property
    def our_status(self) -> str:
        return PG_STATUS.get(self.status, "unknown")


@dataclass(frozen=True)
class WebhookEvent:
    dedup_key: str
    event_type: str
    provider_payment_key: str | None
    pg_order_id: str | None
    transmission_time: str | None = None
    retried_count: int | None = None


KINDS = ("declined", "expired", "already_processed", "not_found", "invalid_request", "config", "unavailable", "unknown")


class ProviderError(Exception):
    def __init__(self, kind: str, provider_code: str | None = None, *, retry_same_key: bool = False):
        if kind not in KINDS:
            kind = "unknown"
        super().__init__(f"{kind}:{provider_code}")
        self.kind, self.provider_code, self.retry_same_key = kind, provider_code, retry_same_key

    @property
    def outcome_unknown(self) -> bool:
        return self.kind in ("unavailable", "unknown", "already_processed")


class WebhookRejected(Exception):
    """서명이 틀렸거나 전송 시각이 5분을 넘었다(401)."""
