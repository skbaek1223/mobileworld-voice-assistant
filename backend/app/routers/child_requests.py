"""아동 "먹고 싶어요" 요청 API(계약 11.3). 소유: backend-engineer (T022). 아동 세션만 부른다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import child_requests

router = APIRouter(prefix="/api/child", tags=["child"])
CHILD = deps.require_roles("child")


class RequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    menu_id: int


@router.get("/menus")
def menus(conn=Depends(deps.get_db), actor: Actor = Depends(CHILD)):
    return child_requests.menus(conn, actor)


@router.post("/requests", status_code=201)
def create(body: RequestIn, idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
           conn=Depends(deps.get_db), actor: Actor = Depends(CHILD)):
    status, out = child_requests.create(conn, actor, idem_key=idempotency_key, menu_id=body.menu_id)
    return JSONResponse(out, status_code=status)


@router.get("/requests")
def list_requests(limit: int = Query(20, ge=1, le=100), conn=Depends(deps.get_db), actor: Actor = Depends(CHILD)):
    return child_requests.list_(conn, actor, limit=limit)


@router.get("/requests/{request_id}")
def get_request(request_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(CHILD)):
    return child_requests.get(conn, actor, request_id)


@router.post("/requests/{request_id}/cancel")
def cancel(request_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(CHILD)):
    return child_requests.cancel(conn, actor, request_id)
