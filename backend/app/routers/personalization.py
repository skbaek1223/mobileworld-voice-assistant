"""개인화 항목(프로필) API — 계약 16절 /api/profile. 소유: personalization-engineer."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from ..core import access, deps, errors
from ..core.db import tx
from ..core.deps import Actor
from ..services import personalization as P

router = APIRouter(prefix="/api", tags=["profile"])
people = deps.require_roles("general", "senior", "guardian", "child")


def no_child(actor: Actor = Depends(people)) -> Actor:
    if actor.role == "child":             # 아동은 이 절의 API 를 쓸 수 없다(보호자가 관리)
        raise errors.forbidden("child_cannot_change", "보호자가 관리하는 정보예요")
    return actor


class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    kind: str
    key: str = ""
    value: Any = None


class ItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any = None


@router.get("/profile")
def get_profile(for_user_id: int | None = None, kind: str | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        uid = access.resolve_subject(conn, actor, for_user_id, "health", action="view", resource="profile")
        return P.get_profile(conn, actor, uid, kind=kind)


@router.post("/profile/items", status_code=201)
def create_item(body: ItemIn, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        uid = access.resolve_subject(conn, actor, body.for_user_id, "health", action="update", resource="profile")
        return {"item": P.create_item(conn, actor, uid, body.kind, body.key, body.value)}


@router.patch("/profile/items/{item_id}")
def patch_item(item_id: int, body: ItemPatch, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        return {"item": P.update_item(conn, actor, item_id, body.value)}


@router.delete("/profile/items/{item_id}")
def delete_item(item_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        P.delete_item(conn, actor, item_id)
    return {"ok": True}


@router.post("/profile/items/{item_id}/confirm")
def confirm_item(item_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        return {"item": P.confirm_item(conn, actor, item_id)}


@router.post("/profile/items/{item_id}/retract")
def retract_item(item_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        return {"item": P.retract_item(conn, actor, item_id)}
