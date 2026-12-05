"""배달 API (API 계약 15절, 소유: delivery-integration-engineer). 처리는 services/delivery.py.

실제 배달대행사와 연결되지 않는다 — 응답마다 is_test·notice("테스트 배달이에요…")가 있다.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import delivery

router = APIRouter(tags=["delivery"])


class AdvanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # 계약의 assigned|picked_up|delivered|failed 에 더해, 조리 완료 뒤 "배달 요청"(또는 실패 뒤 다시 요청) = requested
    to: Literal["requested", "assigned", "picked_up", "delivered", "failed"]


@router.get("/api/orders/{order_id}/delivery")
def order_delivery(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return delivery.get_for_actor(conn, actor, order_id)


@router.get("/api/delivery/adapters")
def adapters(actor: Actor = Depends(deps.require_roles("merchant", "admin"))):
    return delivery.list_adapters()


@router.post("/api/delivery/test/orders/{order_id}/advance")
def advance(order_id: str, body: AdvanceIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("merchant", "admin"))):
    return delivery.advance(conn, actor, order_id, body.to)


@router.get("/api/admin/delivery/calls")
def calls(ok: bool | None = None, limit: int = Query(50, ge=1, le=100), before: int | None = None,
          conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("admin"))):
    return delivery.list_calls(conn, ok=ok, limit=limit, before=before)
