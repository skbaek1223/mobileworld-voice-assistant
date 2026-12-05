"""즐겨찾기 API(계약 10절). 소유: backend-engineer (T021)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import favorites

router = APIRouter(prefix="/api/favorites", tags=["favorites"])


@router.get("")
def list_favorites(conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return favorites.list_for(conn, actor)


@router.put("/restaurants/{restaurant_id}")
def add_favorite(restaurant_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return favorites.add(conn, actor, restaurant_id)


@router.delete("/restaurants/{restaurant_id}")
def remove_favorite(restaurant_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return favorites.remove(conn, actor, restaurant_id)
