"""화면 설정 API(글자·버튼 크기, 음성 속도 — D09). 소유: backend-engineer."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from ..core import access, audit, deps, errors, events
from ..core.db import tx
from ..core.deps import Actor
from ..services import ui_settings

router = APIRouter(prefix="/api", tags=["ui-settings"])


class UiIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    font_scale: float | None = None
    button_scale: float | None = None
    voice_rate: float | None = None
    voice_enabled: bool | None = None
    voice_autoplay: bool | None = None


@router.get("/ui-settings/options")
def options():
    return {"options": ui_settings.options()}


@router.get("/ui-settings")
def get_mine(conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return {"ui_settings": ui_settings.get(conn, actor.user_id)}


@router.put("/ui-settings")
def put_mine(body: UiIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    if actor.role == "child":           # 아동 화면에서는 설정을 바꿀 수 없다(보호자가 바꾼다 — PR-16)
        raise errors.forbidden("child_cannot_change", "보호자가 관리하는 설정이에요")
    with tx(conn):
        return {"ui_settings": ui_settings.update(conn, actor.user_id, body.model_dump(exclude_unset=True), actor.user_id)}


@router.get("/family/members/{member_id}/ui-settings")
def get_member_settings(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian"))):
    from ..services import family
    m = family.get_member(conn, actor, member_id)
    return {"ui_settings": ui_settings.get(conn, m["user_id"])}


@router.put("/family/members/{member_id}/ui-settings")
def put_member_settings(member_id: int, body: UiIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian"))):
    from ..services import family
    with tx(conn):
        m = family.get_member(conn, actor, member_id)
        if m["member_role"] != "child" and m["status"] != "active":
            raise errors.conflict("link_not_active", "아직 가족 연결이 끝나지 않았어요")
        out = ui_settings.update(conn, m["user_id"], body.model_dump(exclude_unset=True), actor.user_id)
        audit.audit(conn, "ui_settings.update_by_guardian", actor_user_id=actor.user_id, target_type="user", target_id=m["user_id"])
        events.emit(conn, "ui_settings.changed", user_ids=[m["user_id"]], payload={"by": "guardian"})
    return {"ui_settings": out}
