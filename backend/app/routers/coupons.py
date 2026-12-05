"""쿠폰 API(계약 11.4). 소유: backend-engineer (T022). 일반 사용자·보호자만."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import coupons

router = APIRouter(prefix="/api/coupons", tags=["coupons"])
ROLES = deps.require_roles("general", "guardian")


class RedeemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str


@router.get("")
def list_coupons(status: str | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    return coupons.list_(conn, actor, status=status)


@router.post("/redeem", status_code=201)
def redeem(body: RedeemIn, conn=Depends(deps.get_db), actor: Actor = Depends(ROLES)):
    return JSONResponse(coupons.redeem(conn, actor, body.code), status_code=201)
