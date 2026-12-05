"""고객 문의 API(계약 11.5). 소유: backend-engineer (T022)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import inquiries

router = APIRouter(prefix="/api/inquiries", tags=["inquiries"])
ROLES = deps.require_roles("general", "senior", "guardian")


class InquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str
    restaurant_id: int | None = None
    order_id: str | None = None
    category: str = "etc"
    title: str
    body: str


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str


@router.post("", status_code=201)
def create(body: InquiryIn, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    out = inquiries.create(conn, actor, target=body.target, restaurant_id=body.restaurant_id, order_id=body.order_id,
                           category=body.category, title=body.title, body=body.body)
    return JSONResponse(out, status_code=201)


@router.get("")
def list_inquiries(limit: int = Query(20, ge=1, le=100), before: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    return inquiries.list_(conn, actor, limit=limit, before=before)


@router.get("/{inquiry_id}")
def get_inquiry(inquiry_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    return inquiries.get(conn, actor, inquiry_id)


@router.post("/{inquiry_id}/messages", status_code=201)
def add_message(inquiry_id: int, body: MessageIn, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    return JSONResponse(inquiries.add_message(conn, actor, inquiry_id, body.body), status_code=201)
