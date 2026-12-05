"""결제·환불 API + 모의 결제창(계약 14절). 소유: payment-engineer. 모두 테스트 결제 — 실결제 경로 없음.

/mockpg/* 는 provider 가 mock 일 때만 열린다(toss_test 면 404). 카드 입력 칸은 어디에도 없다.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps, errors
from ..core.deps import Actor
from ..services import payments
from ..services.pg import ProviderError

router = APIRouter(tags=["payments"])


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = ""


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: int
    reason: str


@router.get("/api/payments/config")
def config():
    return payments.config_view()


@router.get("/api/payments/return/success")
def return_success(paymentKey: str | None = Query(None), orderId: str | None = Query(None), amount: str | None = Query(None),
                   conn=Depends(deps.get_db)):
    return RedirectResponse(payments.handle_return_success(conn, paymentKey, orderId, amount), status_code=302)


@router.get("/api/payments/return/fail")
def return_fail(request: Request, code: str | None = Query(None), orderId: str | None = Query(None), conn=Depends(deps.get_db)):
    # 결제창에서 돌아올 때는 X-BM-Slot 헤더가 없으므로 이 브라우저의 모든 밥마중 세션 쿠키를 본다(S-05)
    viewers = []
    for name, token in request.cookies.items():
        if name == deps.COOKIE_BASE or name.startswith(deps.COOKIE_BASE + "_"):
            a = deps.load_actor(conn, request.app.state.settings, token)
            if a:
                viewers.append((a.user_id, a.role))
    return RedirectResponse(payments.handle_return_fail(conn, code, orderId, viewers), status_code=302)


@router.post("/api/orders/{order_id}/payments")
def create_payment(order_id: str, idem: str | None = Header(None, alias="Idempotency-Key"), conn=Depends(deps.get_db),
                   actor: Actor = Depends(deps.require_roles("guardian", "general"))):
    st, body = payments.create_for_api(conn, actor, order_id, idem)
    return JSONResponse(body, status_code=st)


@router.get("/api/payments/{payment_id}")
def get_payment(payment_id: str, conn=Depends(deps.get_db),
                actor: Actor = Depends(deps.require_roles("guardian", "general", "senior", "merchant", "admin"))):
    return {"payment": payments.view(conn, payments.get_for_actor(conn, actor, payment_id), viewer=actor)}


@router.post("/api/payments/{payment_id}/cancel")
def cancel_payment(payment_id: str, body: CancelIn | None = None, idem: str | None = Header(None, alias="Idempotency-Key"),
                   conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian", "general", "admin"))):
    return payments.cancel_for_api(conn, actor, payment_id, (body.reason if body else "")[:200], idem)


@router.post("/api/payments/{payment_id}/refunds")
def refund_payment(payment_id: str, body: RefundIn, idem: str | None = Header(None, alias="Idempotency-Key"), conn=Depends(deps.get_db),
                   actor: Actor = Depends(deps.require_roles("merchant", "admin"))):
    reason = body.reason.strip()
    if not 1 <= len(reason) <= 200:
        raise errors.bad_request("invalid_request", "환불 이유를 적어 주세요", fields={"reason": "1~200자"})
    st, out = payments.refund_for_api(conn, actor, payment_id, body.amount, reason, idem)
    return JSONResponse(out, status_code=st)


# ---------------------------------------------------------------------------- 모의 결제창(mock 일 때만)
@router.get("/mockpg/checkout", include_in_schema=False)
def mock_checkout(orderId: str = Query(""), conn=Depends(deps.get_db)):
    page = payments.mock_checkout_page(conn, orderId)
    if page is None:
        raise errors.not_found("결제창을 찾을 수 없어요")
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@router.post("/mockpg/authorize", include_in_schema=False)
def mock_authorize(orderId: str = Form(""), action: str = Form("approve"), scenario: str = Form("mock_pm_ok"), conn=Depends(deps.get_db)):
    prov = payments.provider(conn)
    if prov.name != "mock":
        raise errors.not_found("결제창을 찾을 수 없어요")
    if action != "approve":
        url = prov.fail_redirect(orderId)
        if not url:
            raise errors.not_found("결제창을 찾을 수 없어요")
        return RedirectResponse(url, status_code=303)
    try:
        r = prov.authorize(orderId, scenario)
    except ProviderError:
        url = prov.fail_redirect(orderId, "NOT_FOUND_PAYMENT_SESSION")
        if not url:
            raise errors.not_found("결제창을 찾을 수 없어요")
        return RedirectResponse(url, status_code=303)
    return RedirectResponse(r["redirect"], status_code=303)
