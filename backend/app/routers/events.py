"""이벤트 폴링(D05)·알림함·도움 요청. 소유: backend-engineer."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from ..core import clock, deps, errors, events
from ..core.db import tx
from ..core.deps import Actor
from ..services import family

router = APIRouter(prefix="/api", tags=["events"])


class HelpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screen: str | None = None
    order_id: str | None = None


@router.get("/events")
def poll(request: Request, after: int | None = Query(None, ge=0), limit: int = Query(50, ge=1, le=200),
         conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    """나에게 온 이벤트만. after 를 빼면 지금 시점의 last_id 만 준다(그 뒤부터 이어 받는 출발점)."""
    st = request.app.state.settings
    if after is None:
        return {"events": [], "last_id": events.max_id(conn), "has_more": False, "server_time": clock.now_iso(),
                "poll_interval_ms": st.poll_interval_ms}
    top = events.max_id(conn)                 # 먼저 읽는다: 이 뒤에 생긴 이벤트는 다음 조회에서 받는다(빠뜨리지 않게)
    rows = events.poll(conn, actor, after, limit + 1, upto=top)
    more = len(rows) > limit
    rows = rows[:limit]
    # 내 이벤트가 없어도 커서는 top 까지 당겨 준다(다음 조회가 가벼워지게). 더 남았으면 마지막으로 준 id 까지만.
    last = rows[-1]["id"] if more else max(after, top)
    return {"events": rows, "last_id": last, "has_more": more, "server_time": clock.now_iso(), "poll_interval_ms": st.poll_interval_ms}


@router.get("/notifications")
def notifications(unread: bool = False, before: int | None = Query(None, ge=1), limit: int = Query(30, ge=1, le=100),
                  conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return {"notifications": events.notifications(conn, actor, unread_only=unread, before=before, limit=limit),
            "unread_count": events.unread_count(conn, actor)}


@router.post("/notifications/read-all")
def read_all(conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        n = events.mark_read(conn, actor)
    return {"ok": True, "updated": n}


@router.post("/notifications/{event_id}/read")
def read_one(event_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        n = events.mark_read(conn, actor, event_id)
        if not n and not conn.execute("SELECT 1 FROM events WHERE id = ? AND notify = 1 AND recipient_user_id = ?",
                                      (event_id, actor.user_id)).fetchone():
            raise errors.not_found()
    return {"ok": True}


@router.post("/help-requests", status_code=201)
def help_request(body: HelpIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("senior"))):
    """어르신의 "보호자에게 도움 요청"(접근성 A15). 아동 화면에는 보호자를 재촉하는 버튼을 두지 않는다(아동 UX F7)."""
    return {"help_request": family.create_help_request(conn, actor, body.screen, body.order_id)}


@router.get("/help-requests")
def help_requests(conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian"))):
    return {"help_requests": family.list_help_requests(conn, actor)}


@router.post("/help-requests/{help_id}/seen")
def help_seen(help_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("guardian"))):
    return {"help_request": family.mark_help_seen(conn, actor, help_id)}
