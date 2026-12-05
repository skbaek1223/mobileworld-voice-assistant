"""도메인 사이 접점의 자료형과 함수 모양(구현 없음). 소유: backend-engineer. 설명은 docs/03_api_contract.md 3절.

주문(backend-engineer)과 한도·승인·결제(payment-engineer, D13)가 서로를 부를 때 이 파일의 모양만 믿는다.
여기에는 **구현을 두지 않는다**(가짜 구현도 두지 않는다). 구현 위치:
    app/services/limits.py     check_and_reserve, preview, allowed_menu_ids          — payment-engineer
    app/services/approvals.py  create_for_order, cancel_for_order                    — payment-engineer
    app/services/payments.py   after_order_created, on_order_canceled, request_full_refund — payment-engineer
    app/services/order_status.py  transition, record_created (이미 구현됨)           — backend-engineer
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from .errors import ApiError

# 한도·규칙 때문에 주문을 만들 수 없을 때의 오류 코드(HTTP 409). 화면·음성이 이 코드로 안내 문구를 고른다.
LIMIT_BLOCK_CODES = (
    "no_payer",                  # 결제 책임자가 없다(가족 연결 전의 어르신·아이)
    "payment_paused",            # 보호자가 결제를 일시 중지함
    "payment_revoked",           # 보호자가 결제 권한을 해제함
    "outside_allowed_hours",     # 주문 가능한 시간이 아님
    "restaurant_not_allowed",    # 보호자가 허용한 음식점이 아님
    "menu_not_allowed",          # 보호자가 허용한 메뉴가 아님(아동 허용 음식 목록 포함)
    "limit_per_order_exceeded",  # 건당 한도 초과
    "limit_daily_exceeded", "limit_weekly_exceeded", "limit_monthly_exceeded",
    "re_request_too_soon",       # 같은 요청을 다시 보내기까지 기다리는 시간(아동)
)
APPROVAL_REASONS = ("child_always", "threshold", "over_limit", "payment_request")
#   child_always     미취학 아동(항상), 또는 자동 승인을 켜지 않은 저학년
#   threshold        보호자가 정한 금액 이상
#   over_limit       한도 초과인데 보호자 설정이 '승인 요청'
#   payment_request  무인 결제(stored_method)를 쓸 수 없어 보호자가 직접 결제해야 함


class LimitBlocked(ApiError):
    """limits.check_and_reserve 가 주문을 막을 때 던진다. 예약은 만들어지지 않았다."""

    def __init__(self, code: str, message: str, *, extra: dict | None = None):
        if code not in LIMIT_BLOCK_CODES:
            raise ValueError("모르는 차단 코드: " + code)
        super().__init__(409, code, message, extra=extra)


@dataclass(frozen=True)
class OrderDraft:
    """주문 만들기 트랜잭션 안에서, orders·order_items 를 넣은 직후의 주문."""
    order_id: int
    public_id: str
    user_id: int                      # 먹을 사람(한도는 이 사람 기준)
    placed_by_user_id: int            # 주문을 넣은 사람(본인 또는 보호자 대리)
    ordered_by: str                   # 'self' | 'guardian'
    family_id: int | None
    restaurant_id: int
    menu_ids: tuple[int, ...]
    total_amount: int                 # 서버가 계산한 결제 금액(원)
    snapshot_hash: str                # 주문 내용 해시(app.domain.money.snapshot_hash)
    via: str = "app"                  # 'app' | 'voice'


@dataclass(frozen=True)
class LimitDecision:
    """한도 검사를 통과해 예약(held)이 잡힌 결과."""
    reservation_id: int
    payer_user_id: int                # 결제 책임자(본인 또는 보호자. 아동은 될 수 없다)
    payment_mode: str                 # 'stored_method'(무인) | 'guardian_present'(결제 책임자가 결제창에서 직접)
    requires_approval: bool
    approval_reasons: tuple[str, ...] = ()
    remaining: dict | None = None     # 이번 주문을 뺀 남은 한도 {"per_order", "daily", "weekly", "monthly"} (없는 한도는 None)
    expires_at: str = ""              # 예약이 풀리는 시각


@dataclass(frozen=True)
class LimitPreview:
    """예약 없이 미리 보기(장바구니·주문 확인 화면·추천 4단계·음성 prepare_order)."""
    allowed: bool
    block_code: str | None            # allowed=False 일 때 LIMIT_BLOCK_CODES 중 하나
    requires_approval: bool
    approval_reasons: tuple[str, ...]
    payer_user_id: int | None
    payment_mode: str | None
    remaining: dict | None


@dataclass(frozen=True)
class PaymentNext:
    """주문을 만든 뒤 화면이 다음에 할 일."""
    next_action: str                  # 'none'(결제 끝) | 'wait_approval'(보호자 승인 대기) | 'wait_guardian_payment'(보호자 결제 대기)
    #                                   | 'open_checkout'(주문한 사람이 결제 책임자 — 결제창 열기)
    payment_id: str | None = None     # 결제가 만들어졌으면 그 공개 id
    approval_id: str | None = None


class LimitsService(Protocol):
    def check_and_reserve(self, conn, draft: OrderDraft) -> LimitDecision:
        """주문 만들기 트랜잭션(BEGIN IMMEDIATE) 안에서 부른다. conn 은 부른 쪽의 연결이고, 여기서 커밋·롤백하지 않는다.
        통과: limit_reservations 에 held 한 줄을 만들고 LimitDecision 을 돌려준다.
        차단: LimitBlocked 를 던진다(예약 없음). 부른 쪽이 트랜잭션을 되돌리고 order_failures 에 기록한다."""

    def preview(self, conn, *, user_id: int, placed_by_user_id: int, restaurant_id: int,
                menu_ids: Sequence[int], total_amount: int) -> LimitPreview:
        """읽기만 한다. 예외를 던지지 않는다."""

    def allowed_menu_ids(self, conn, user_id: int, restaurant_id: int | None = None) -> set | None:
        """보호자가 허용한 메뉴 id 들. 제한이 없으면 None. 아동 화면 목록·추천이 쓴다."""


class ApprovalsService(Protocol):
    def create_for_order(self, conn, draft: OrderDraft, decision: LimitDecision) -> str:
        """같은 트랜잭션 안. approval_requests 에 pending 한 줄 + 보호자 알림. 승인 요청의 공개 id 를 돌려준다."""

    def cancel_for_order(self, conn, order_id: int, *, reason: str) -> None:
        """주문이 취소될 때 같은 트랜잭션 안에서: 대기 중 승인 요청을 canceled 로."""


class PaymentsService(Protocol):
    def after_order_created(self, order_id: int, *, conn=None) -> PaymentNext:
        """주문 트랜잭션을 **커밋한 뒤** 부른다(PG 호출은 트랜잭션 밖 — 결제 설계 I6). 부르는 쪽은 conn= 으로 자기 연결(=DB 위치)을 넘긴다(T033).
        승인이 필요 없고 무인 결제가 되면 여기서 결제까지 끝내 주문을 paid 로 만든다."""

    def on_order_canceled(self, conn, order_id: int, *, by_user_id: int | None, reason: str) -> None:
        """주문을 취소하는 트랜잭션 안에서: 결제 전이면 진행 중 결제를 canceled, 한도 예약을 released 로."""

    def request_full_refund(self, order_id: int, *, reason: str, requested_by_user_id: int | None, conn=None) -> dict:
        """결제가 끝난 주문이 취소·거절된 뒤(refund_pending=1), 커밋한 다음에 부른다. 전액 환불을 시작한다.
        돌려주는 값: {"refund_id", "status"}. 실패해도 예외로 주문 취소를 되돌리지 않는다(정리 작업이 이어받는다)."""
