"""개인정보 API(계약 17절): 동의·철회, 접근 기록, 내 데이터 내려받기, 개인정보 요청, 계정 삭제, 법률 문서 목록.
소유: privacy-security-engineer. 처리는 app.services.privacy 에 있다(음성·운영자 화면이 같은 함수를 부를 수 있게)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import privacy

router = APIRouter(prefix="/api", tags=["privacy"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")      # 모르는 칸은 400


class ConsentIn(_Body):
    for_user_id: int | None = None
    kind: str
    granted: bool | None = None


class WithdrawIn(_Body):
    for_user_id: int | None = None


class RequestIn(_Body):
    for_user_id: int | None = None
    kind: str
    detail: str | None = None


class DeleteMeIn(_Body):
    password: str | None = None
    confirm: bool | None = None


@router.get("/consents")
def get_consents(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return privacy.list_consents(conn, actor, for_user_id)


@router.post("/consents", status_code=201)
def post_consent(body: ConsentIn, request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    c = privacy.grant_consent(conn, request.app.state.settings, actor, body.for_user_id, body.kind, body.granted)
    return {"consent": c}


@router.post("/consents/{kind}/withdraw")
def withdraw(kind: str, body: WithdrawIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return privacy.withdraw_consent(conn, actor, body.for_user_id if body else None, kind)


@router.get("/privacy/access-log")
def access_log(for_user_id: int | None = None, limit: int = Query(30, ge=1, le=100), before: int | None = None,
               conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return privacy.access_log(conn, actor, for_user_id, limit=limit, before=before)


@router.get("/privacy/export")
def export(response: Response, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    if actor.role == "child":
        from ..core import errors
        raise errors.forbidden("forbidden_role", "보호자가 대신 요청해 주세요")
    response.headers["Content-Disposition"] = 'inline; filename="bapmajung-my-data.json"'
    return privacy.export(conn, actor)


@router.post("/privacy/requests", status_code=201)
def create_request(body: RequestIn, request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return {"request": privacy.create_request(conn, request.app.state.settings, actor, body.for_user_id, body.kind, body.detail)}


@router.get("/privacy/requests")
def list_requests(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return privacy.list_requests(conn, actor, for_user_id)


@router.delete("/me")
def delete_me(request: Request, response: Response, body: DeleteMeIn | None = None, conn=Depends(deps.get_db),
              actor: Actor = Depends(deps.current_actor)):
    body = body or DeleteMeIn()
    out = privacy.delete_account(conn, request.app.state.settings, actor, password=body.password, confirm=body.confirm)
    response.delete_cookie(deps.cookie_name(deps.slot_of(request)), path="/")
    return out


@router.get("/legal/documents")
def legal_documents(request: Request):
    return {"documents": privacy.legal_documents(request.app.state.settings)}
