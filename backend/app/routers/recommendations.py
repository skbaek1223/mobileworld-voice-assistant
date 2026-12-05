"""추천 API — 계약 16절(GET /api/recommendations, feedback, 운영자 기록). 소유: personalization-engineer."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import recommendations as reco

router = APIRouter(tags=["recommendations"])
users = deps.require_roles("general", "senior", "guardian", "child")    # 아동은 서비스가 403 forbidden_role 로 막는다


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    log_id: int | None = None
    menu_id: int
    action: str
    for_user_id: int | None = None


@router.get("/api/recommendations")
def get_recommendations(for_user_id: int | None = None, include_more: bool = True, restaurant_id: int | None = None,
                        conn=Depends(deps.get_db), actor: Actor = Depends(users)):
    with tx(conn):
        return reco.recommend(conn, actor, for_user_id, restaurant_id=restaurant_id, include_more=include_more)


@router.post("/api/recommendations/feedback")
def feedback(body: FeedbackIn, conn=Depends(deps.get_db), actor: Actor = Depends(users)):
    with tx(conn):
        reco.record_feedback(conn, actor, body.menu_id, body.action, log_id=body.log_id, for_user_id=body.for_user_id)
    return {"ok": True}


@router.get("/api/admin/recommendations/logs")
def admin_logs(user_id: int | None = None, limit: int = Query(30, ge=1, le=100), conn=Depends(deps.get_db),
               actor: Actor = Depends(deps.require_roles("admin"))):
    return {"logs": reco.admin_logs(conn, user_id=user_id, limit=limit)}
