"""주문 상태 기계(순수 함수). 상태 이름은 결제 설계안(docs/04_payment_design.md 7-2)과 한 벌이다.

상태를 바꾸는 코드는 app.services.order_status.transition 하나뿐이고, 그 함수가 이 표를 본다.
시간이 지났다고 저절로 넘어가지 않는다. 예외는 demo 음식점의 "데모 자동 진행"(demo_auto)뿐이다.
"""
from __future__ import annotations

STATUSES = ("awaiting_approval", "awaiting_payment", "paid", "accepted", "cooking", "ready",
            "delivering", "delivered", "picked_up",
            "approval_rejected", "approval_expired", "payment_failed", "canceled", "store_rejected")

ACTOR_TYPES = ("customer", "guardian", "merchant", "admin", "payment", "delivery_adapter", "demo_auto", "system")

# 결제 전 / 결제 후 진행 중 / 끝
PRE_PAYMENT = ("awaiting_approval", "awaiting_payment")
PAID_STATES = ("paid", "accepted", "cooking", "ready", "delivering", "delivered", "picked_up")   # 결제 paid, 한도 예약 captured
IN_PROGRESS = ("awaiting_approval", "awaiting_payment", "paid", "accepted", "cooking", "ready", "delivering")
DONE_OK = ("delivered", "picked_up")
DONE_FAIL = ("approval_rejected", "approval_expired", "payment_failed", "canceled", "store_rejected")
TERMINAL = DONE_OK + DONE_FAIL

# (지금 상태, 다음 상태) → 바꿀 수 있는 주체
TRANSITIONS: dict[tuple[str, str], frozenset] = {k: frozenset(v) for k, v in {
    ("awaiting_approval", "awaiting_payment"): ("guardian", "payment"),            # 보호자 승인
    ("awaiting_approval", "approval_rejected"): ("guardian", "payment"),           # 보호자 거절
    ("awaiting_approval", "approval_expired"): ("system", "payment"),              # 승인 유효기간 지남
    ("awaiting_approval", "canceled"): ("customer", "guardian", "admin", "system"),
    ("awaiting_payment", "paid"): ("payment",),                                    # 결제 확정(테스트 결제)
    ("awaiting_payment", "payment_failed"): ("payment", "system"),                 # 결제 실패 확정·결제 대기 시간 지남
    ("awaiting_payment", "awaiting_approval"): ("payment",),                       # 주문 내용이 바뀌어 다시 승인받기
    ("awaiting_payment", "canceled"): ("customer", "guardian", "admin", "system"),
    ("paid", "accepted"): ("merchant", "demo_auto", "admin"),                      # 음식점 접수(예상 조리 시간)
    ("paid", "store_rejected"): ("merchant", "admin"),                             # 음식점 거절 → 전액 환불
    ("paid", "canceled"): ("customer", "guardian", "admin", "system"),             # 접수 전 취소 → 전액 환불. system = 음식점이 5분 안에 접수하지 않음(D22)
    ("accepted", "cooking"): ("merchant", "demo_auto", "admin"),
    ("accepted", "canceled"): ("merchant", "admin"),                               # 접수 뒤에는 주문한 쪽이 '취소 요청'만 → 음식점·운영자가 승인(D16)
    ("cooking", "ready"): ("merchant", "demo_auto", "admin"),                      # 조리 완료
    ("cooking", "canceled"): ("merchant", "admin"),                                # 조리 시작 뒤에는 음식점·운영자만
    ("ready", "delivering"): ("delivery_adapter", "merchant", "demo_auto", "admin"),   # 배달 주문만
    ("ready", "picked_up"): ("merchant", "demo_auto", "admin"),                    # 포장 주문만
    ("ready", "canceled"): ("merchant", "admin", "system"),
    ("delivering", "delivered"): ("delivery_adapter", "merchant", "demo_auto", "admin"),
    ("delivering", "canceled"): ("admin", "system"),                               # 배달 사고 처리
}.items()}

# 화면 문구(쉬운 말). 기존 4단계 문구(접수·조리중·배달중·도착)를 이어 쓴다.
STATUS_LABELS = {
    "awaiting_approval": "승인 기다리는 중", "awaiting_payment": "결제 기다리는 중",
    "paid": "가게 확인 중", "accepted": "접수", "cooking": "조리중", "ready": "조리 완료",
    "delivering": "배달중", "delivered": "도착", "picked_up": "받아 감",
    "approval_rejected": "승인 안 됨", "approval_expired": "승인 시간 지남", "payment_failed": "결제 안 됨",
    "canceled": "취소됨", "store_rejected": "가게에서 거절",
}
STATUS_DESC = {
    "awaiting_approval": "보호자가 주문을 확인하고 있어요",
    "awaiting_payment": "결제를 기다리고 있어요",
    "paid": "가게에 주문을 보냈어요. 가게에서 확인하고 있어요",
    "accepted": "가게에서 주문을 받았어요",
    "cooking": "가게에서 음식을 만들고 있어요",
    "ready": "음식이 다 됐어요",
    "delivering": "배달하는 분이 음식을 가지고 가고 있어요",
    "delivered": "음식이 문 앞에 도착했어요",
    "picked_up": "음식을 받아 가셨어요",
    "approval_rejected": "보호자가 이번 주문은 하지 않기로 했어요",
    "approval_expired": "시간이 지나서 승인 요청이 끝났어요",
    "payment_failed": "결제가 되지 않아 주문이 끝났어요",
    "canceled": "주문을 취소했어요",
    "store_rejected": "가게에서 주문을 받지 못했어요",
}
# 기존 화면의 4단계 타임라인(접수 → 조리중 → 배달중 → 도착)에서의 위치. None = 타임라인 밖(대기·종료).
TIMELINE_STEP = {"paid": 0, "accepted": 0, "cooking": 1, "ready": 1, "delivering": 2, "delivered": 3, "picked_up": 3}

# demo 음식점의 "데모 자동 진행": 결제 뒤 몇 초에 어느 상태로 가는지(기존 시연 0·10·20·30초를 이어 씀)
DEMO_AUTO_PLAN = {
    "delivery": (("accepted", 0), ("cooking", 10), ("ready", 18), ("delivering", 20), ("delivered", 30)),
    "pickup": (("accepted", 0), ("cooking", 10), ("ready", 20), ("picked_up", 30)),
}


def can_transition(frm: str, to: str, actor_type: str, fulfillment: str | None = None) -> bool:
    allowed = TRANSITIONS.get((frm, to))
    if not allowed or actor_type not in allowed:
        return False
    if fulfillment is not None:
        if to in ("delivering", "delivered") and fulfillment != "delivery":
            return False
        if to == "picked_up" and fulfillment != "pickup":
            return False
    return True


def next_statuses(frm: str, actor_type: str, fulfillment: str | None = None) -> list[str]:
    return [to for (f, to) in TRANSITIONS if f == frm and can_transition(frm, to, actor_type, fulfillment)]


def customer_can_cancel(status: str) -> bool:
    """주문한 사람(또는 보호자)이 직접 취소할 수 있는 단계: 결제 전, 그리고 결제 후 음식점이 접수하기 전."""
    return status in ("awaiting_approval", "awaiting_payment", "paid")


def cancel_mode(status: str) -> str:
    """주문한 사람(또는 보호자)이 '취소'를 눌렀을 때 일어나는 일(D16).
    direct = 바로 취소(결제했으면 전액 환불) / request = 취소 요청(음식점·운영자가 승인해야 취소) / none = 직접은 못 함."""
    if customer_can_cancel(status):
        return "direct"
    return "request" if status == "accepted" else "none"


def needs_refund(frm: str, to: str) -> bool:
    """결제가 끝난 주문이 취소·거절로 끝나면 전액 환불이 필요하다(주문에 refund_pending=1)."""
    return frm in PAID_STATES and to in ("canceled", "store_rejected")


def is_active(status: str) -> bool:
    return status in IN_PROGRESS


def child_request_status(status: str) -> str:
    """아동 화면용 요청 상태(아동 UX F2): requested → approved | rejected | expired → ordered."""
    return {"awaiting_approval": "requested", "awaiting_payment": "approved", "approval_rejected": "rejected",
            "approval_expired": "expired", "payment_failed": "rejected", "canceled": "canceled",
            "store_rejected": "canceled"}.get(status, "ordered")
