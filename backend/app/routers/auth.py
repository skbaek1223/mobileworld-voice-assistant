"""인증 API: 가입·로그인·로그아웃·세션·비밀번호·초대 번호 사용·데모 로그인·내 정보. 소유: backend-engineer."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from ..core import audit, deps, errors
from ..core.db import tx
from ..core.deps import Actor
from ..services import auth, family

router = APIRouter(prefix="/api", tags=["auth"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignupIn(_Body):
    role: str = "guardian"
    login_id: str = ""
    password: str = ""
    display_name: str = ""
    agree_terms: bool = False
    agree_privacy: bool = False


class LoginIn(_Body):
    login_id: str = ""
    password: str = ""


class RedeemIn(_Body):
    code: str = ""


class PasswordIn(_Body):
    current_password: str = ""
    new_password: str = ""


class DemoLoginIn(_Body):
    user_id: int


class MePatch(_Body):
    display_name: str | None = None


def set_session_cookie(request: Request, response: Response, token: str, max_age: int) -> None:
    st = request.app.state.settings
    response.set_cookie(deps.cookie_name(deps.slot_of(request)), token, max_age=max_age, httponly=True,
                        samesite="lax", secure=st.cookie_secure, path="/")


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(deps.cookie_name(deps.slot_of(request)), path="/")


def _start_session(request, response, conn, user_id: int, kind: str, invite_id=None) -> dict:
    st = request.app.state.settings
    with tx(conn):
        token, sid, max_age = auth.create_session(conn, st, user_id, kind, user_agent=request.headers.get("user-agent"), invite_id=invite_id)
    set_session_cookie(request, response, token, max_age)
    actor = deps.load_actor(conn, st, token)
    return auth.me(conn, st, actor)


@router.post("/auth/signup", status_code=201)
def signup(body: SignupIn, request: Request, response: Response, conn=Depends(deps.get_db)):
    uid = auth.signup(conn, request.app.state.settings, body.model_dump(), ip_key=deps.client_ip_key(request))
    return _start_session(request, response, conn, uid, "password")


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, conn=Depends(deps.get_db)):
    uid = auth.login(conn, request.app.state.settings, body.login_id, body.password, ip_key=deps.client_ip_key(request))
    return _start_session(request, response, conn, uid, "password")


@router.post("/auth/logout")
def logout(request: Request, response: Response, conn=Depends(deps.get_db), actor: Actor | None = Depends(deps.optional_actor)):
    if actor:
        with tx(conn):
            auth.logout(conn, actor.session_id)
            audit.audit(conn, "auth.logout", actor_user_id=actor.user_id)
    clear_session_cookie(request, response)
    return {"ok": True}


@router.post("/auth/logout-all")
def logout_all(request: Request, response: Response, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        n = auth.revoke_sessions(conn, actor.user_id, "logout_all")
        audit.audit(conn, "auth.logout_all", actor_user_id=actor.user_id, detail={"count": n})
    clear_session_cookie(request, response)
    return {"ok": True, "revoked": n}


@router.get("/auth/sessions")
def sessions(conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return {"sessions": auth.list_sessions(conn, actor.user_id, actor.session_id)}


@router.delete("/auth/sessions/{session_id}")
def revoke_session(session_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        s = conn.execute("SELECT id FROM sessions WHERE id = ? AND user_id = ? AND revoked_at IS NULL", (session_id, actor.user_id)).fetchone()
        if not s:
            raise errors.not_found()
        auth.logout(conn, session_id)
    return {"ok": True}


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    n = auth.change_password(conn, request.app.state.settings, actor, body.current_password, body.new_password)
    return {"ok": True, "revoked_other_sessions": n}


@router.post("/auth/invite/redeem")
def redeem_invite(body: RedeemIn, request: Request, response: Response, conn=Depends(deps.get_db)):
    st = request.app.state.settings
    token, max_age, uid, m = family.redeem_invite(conn, st, body.code, ip_key=deps.client_ip_key(request),
                                                  user_agent=request.headers.get("user-agent"), slot=deps.slot_of(request))
    set_session_cookie(request, response, token, max_age)
    out = auth.me(conn, st, deps.load_actor(conn, st, token))
    out["family_link"] = family.link_view(conn, m)
    return out


@router.get("/auth/demo-accounts")
def demo_accounts(request: Request, conn=Depends(deps.get_db)):
    if not request.app.state.settings.demo_login:
        raise errors.not_found()
    return {"accounts": auth.demo_personas(conn), "notice": "데모 계정이에요. 실제 정보를 넣지 마세요."}


@router.post("/auth/demo-login")
def demo_login(body: DemoLoginIn, request: Request, response: Response, conn=Depends(deps.get_db)):
    uid = auth.demo_login(conn, request.app.state.settings, body.user_id)
    with tx(conn):
        audit.audit(conn, "auth.demo_login", actor_user_id=uid, ip_key=deps.client_ip_key(request))
    return _start_session(request, response, conn, uid, "demo")


@router.get("/me")
def me(request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return auth.me(conn, request.app.state.settings, actor)


@router.patch("/me")
def patch_me(body: MePatch, request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    if actor.role == "child":
        raise errors.forbidden("child_cannot_change", "보호자가 관리하는 설정이에요")
    if body.display_name is not None:
        name = body.display_name.strip()
        if not name or len(name) > 30:
            raise errors.bad_request("invalid_request", "이름을 넣어 주세요", fields={"display_name": auth.TEXT["name"]})
        with tx(conn):
            from ..core import clock
            conn.execute("UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?", (name, clock.now_iso(), actor.user_id))
    return auth.me(conn, request.app.state.settings, deps.load_actor(conn, request.app.state.settings,
                                                                    request.cookies.get(deps.cookie_name(deps.slot_of(request)))))
