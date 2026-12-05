"""장바구니 API(계약 11.1). 소유: backend-engineer (T022). 처리는 services/cart.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..core import deps
from ..core.deps import Actor
from ..services import cart

router = APIRouter(prefix="/api/cart", tags=["cart"])
ROLES = ("general", "senior", "guardian")
QUICK_ROLES = ROLES + ("child",)       # D30: 아이는 보기·한 번 누르기만(담기·바꾸기는 없음)


class QuickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    menu_id: int
    quantity: int = 1


class CartPutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    fulfillment: str | None = None
    address_id: int | None = None
    user_coupon_id: int | None = None
    request_note: str | None = None


class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    menu_id: int
    quantity: int = 1
    option_ids: list[int] = Field(default_factory=list)
    replace: bool = False


class ItemPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    quantity: int | None = None
    option_ids: list[int] | None = None


@router.get("")
def get_cart(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*QUICK_ROLES))):
    return {"cart": cart.view(conn, actor, for_user_id)}


@router.post("/quick")
def quick(body: QuickIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*QUICK_ROLES))):
    return {"cart": cart.quick(conn, actor, for_user_id=body.for_user_id, menu_id=body.menu_id, quantity=body.quantity)}


@router.put("")
def put_cart(body: CartPutIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*ROLES))):
    fields = body.model_dump(exclude_unset=True)
    fields.pop("for_user_id", None)
    return {"cart": cart.update(conn, actor, for_user_id=body.for_user_id, fields=fields)}


@router.delete("")
def clear_cart(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*ROLES))):
    return {"cart": cart.clear(conn, actor, for_user_id=for_user_id)}


@router.post("/items", status_code=201)
def add_item(body: ItemIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*ROLES))):
    c = cart.add_item(conn, actor, for_user_id=body.for_user_id, menu_id=body.menu_id, quantity=body.quantity,
                      option_ids=body.option_ids, replace=body.replace)
    return JSONResponse({"cart": c}, status_code=201)


@router.patch("/items/{item_id}")
def patch_item(item_id: int, body: ItemPatchIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles(*ROLES))):
    fields = body.model_dump(exclude_unset=True)
    fields.pop("for_user_id", None)
    return {"cart": cart.patch_item(conn, actor, item_id, for_user_id=body.for_user_id, fields=fields)}


@router.delete("/items/{item_id}")
def delete_item(item_id: int, for_user_id: int | None = None, conn=Depends(deps.get_db),
                actor: Actor = Depends(deps.require_roles(*ROLES))):
    return {"cart": cart.delete_item(conn, actor, item_id, for_user_id=for_user_id)}
