"""보호자 승인 API (계약 13절). 소유: payment-engineer. 아동 세션은 403, 어르신은 자기가 요청한 것만 볼 수 있다."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Header, Query
from fastapi.responses import JSONResponse

from ..core import deps, errors
from ..core.deps import Actor
from ..services import approvals

router = APIRouter(prefix="/api/approvals", tags=["approvals"])
guardian = deps.require_roles("guardian")


@router.get("")
def list_approvals(status: str = Query("pending"), limit: int = Query(30), before: str | None = Query(None),
                   conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    return approvals.list_for_guardian(conn, actor, status, limit, before)


@router.get("/{approval_id}")
def get_approval(approval_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian", "senior"))):
    approvals.expire_due(conn)
    return {"approval": approvals.view(conn, approvals.get_for_actor(conn, actor, approval_id))}


@router.post("/{approval_id}/approve")
def approve(approval_id: str, idem: str | None = Header(None, alias="Idempotency-Key"), conn=Depends(deps.get_db),
            actor: Actor = Depends(guardian)):
    st, body = approvals.respond(conn, actor, approval_id, approve=True, reason_code=None, idem_key=idem)
    return JSONResponse(body, status_code=st)


@router.post("/{approval_id}/reject")
def reject(approval_id: str, body: dict | None = Body(None), idem: str | None = Header(None, alias="Idempotency-Key"),
           conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    body = body or {}
    if set(body) - {"reason_code"}:
        raise errors.bad_request("invalid_request", "모르는 칸이 있어요")
    st, out = approvals.respond(conn, actor, approval_id, approve=False, reason_code=body.get("reason_code"), idem_key=idem)
    return JSONResponse(out, status_code=st)
