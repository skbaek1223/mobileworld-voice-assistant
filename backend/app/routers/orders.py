"""주문 API(계약 11.2). 소유: backend-engineer (T022). 처리는 services/orders.py.
결제(`/api/orders/{id}/payments`)는 payment-engineer, 리뷰(`/api/orders/{id}/review`)는 리뷰 라우터가 맡는다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import orders

router = APIRouter(prefix="/api/orders", tags=["orders"])
ROLES = ("general", "senior", "guardian")
CHILD_OK = ROLES + ("child",)      # D30: 아이는 만들기·자기 주문 보기·접수 전 취소·확인만(다시 주문은 없음)


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    confirm: bool = False
    acknowledge_unknown_allergy: bool = False


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason_code: str | None = None
    reason_text: str | None = None


class ReorderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    replace: bool = False


@router.post("", status_code=201)
def create(body: OrderIn | None = None, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
           conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    body = body or OrderIn()
    status, out = orders.create(conn, actor, idem_key=idempotency_key, for_user_id=body.for_user_id, confirm=body.confirm,
                                acknowledge_unknown_allergy=body.acknowledge_unknown_allergy)
    return JSONResponse(out, status_code=status)


@router.get("")
def list_orders(for_user_id: int | None = None, active: bool | None = None, status: str | None = None,
                date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
                limit: int = Query(20, ge=1, le=100), before: str | None = None,
                conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    return orders.list_orders(conn, actor, for_user_id=for_user_id, active=active, status=status, date_from=date_from, date_to=date_to,
                              limit=limit, before=before)


@router.get("/active")
def list_active(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    return orders.list_active(conn, actor, for_user_id=for_user_id)


@router.get("/{order_id}")
def get_order(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    return {"order": orders.get(conn, actor, order_id)}


@router.post("/{order_id}/cancel")
def cancel(order_id: str, body: CancelIn | None = None, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
           conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    body = body or CancelIn()
    return orders.cancel(conn, actor, order_id, idem_key=idempotency_key, reason_code=body.reason_code, reason_text=body.reason_text)


@router.post("/{order_id}/ack")
def ack(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*CHILD_OK))):
    return orders.acknowledge(conn, actor, order_id)


@router.post("/{order_id}/reorder")
def reorder(order_id: str, body: ReorderIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*ROLES))):
    return orders.reorder(conn, actor, order_id, replace=(body or ReorderIn()).replace)
