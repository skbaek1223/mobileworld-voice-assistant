"""대화 메모리 API — 계약 16절 /api/memory. 소유: personalization-engineer(memory-curator 역할)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from ..core import access, deps, errors
from ..core.db import tx
from ..core.deps import Actor
from ..services import memory
from ..services import personalization as P
from .personalization import no_child

router = APIRouter(prefix="/api", tags=["memory"])


class NotePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any


@router.get("/memory")
def list_memory(for_user_id: int | None = None, limit: int = Query(30, ge=1, le=100), before: int | None = None,
                conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        uid = access.resolve_subject(conn, actor, for_user_id, "memory", action="view", resource="memory")
        return memory.list_notes(conn, uid, limit=limit, before=before)


@router.patch("/memory/{item_id}")
def patch_memory(item_id: int, body: NotePatch, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        return {"item": P.update_item(conn, actor, item_id, body.value, memory_only=True)}


@router.delete("/memory/{item_id}")
def delete_memory(item_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    with tx(conn):
        P.delete_item(conn, actor, item_id, memory_only=True)
    return {"ok": True}


@router.delete("/memory")
def delete_all(confirm: bool = False, conn=Depends(deps.get_db), actor: Actor = Depends(no_child)):
    if not confirm:
        raise errors.bad_request("confirm_required", "정말 지울지 한 번 더 확인해 주세요")
    with tx(conn):
        n = memory.delete_all(conn, actor, actor.user_id)
    return {"ok": True, "deleted": n}
