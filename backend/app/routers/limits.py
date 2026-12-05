"""한도·지출·무인 결제 동의 API (계약 13절). 소유: payment-engineer. 처리는 app.services.limits / payments."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, ConfigDict

from ..core import access, audit, deps, errors, events
from ..core.db import tx
from ..core.deps import Actor
from ..services import limits, payments

router = APIRouter(prefix="/api", tags=["limits"])
guardian = deps.require_roles("guardian")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MenusIn(_Body):
    menus_mode: str
    menu_ids: list[int] = []
    excluded_menu_ids: list[int] | None = None      # D31 빼는 메뉴(어르신·아이 모두). 안 보내면 그대로 둔다


class RestaurantsIn(_Body):
    restaurants_mode: str
    restaurant_ids: list[int] = []


class StoredIn(_Body):
    agree: bool
    test_token: str = "mock_pm_ok"          # 모의 PG 테스트 결제수단(카드 정보 아님). 시연·테스트용


def _member(conn, actor: Actor, member_id: int, *, active: bool):
    """보호자 가족의 구성원(어르신·아이) 줄. 다른 가족이면 404, active 가 필요한데 아니면 409 link_not_active."""
    m = conn.execute("SELECT * FROM family_members WHERE id = ? AND member_role IN ('senior','child') AND status <> 'unlinked'",
                     (member_id,)).fetchone()
    if not m:
        raise errors.not_found("가족 구성원을 찾을 수 없어요")
    access.require_guardian_of(conn, actor, m["user_id"], allow_not_active=not active)
    return m


def _both(conn, m) -> dict:
    return {"limits": limits.settings_view(conn, m), "status": limits.status_view(conn, m["user_id"])}


def _save(conn, actor, m, body: dict, action: str) -> None:
    with tx(conn):
        changed = limits.apply_changes(conn, actor, m, body)
        audit.audit(conn, "limits." + action, actor_user_id=actor.user_id, target_type="user", target_id=m["user_id"],
                    detail={"changed": changed})
        events.emit(conn, "limits.changed", user_ids=[m["user_id"]], payload={"member_id": m["id"]})


@router.get("/family/members/{member_id}/limits")
def get_limits(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    return _both(conn, _member(conn, actor, member_id, active=False))


@router.put("/family/members/{member_id}/limits")
def put_limits(member_id: int, body: dict = Body(...), conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=True)
    _save(conn, actor, m, body, "update")
    return _both(conn, m)


@router.put("/family/members/{member_id}/limits/allowed-menus")
def put_menus(member_id: int, body: MenusIn, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    change = {"menus_mode": body.menus_mode, "allowed_menu_ids": body.menu_ids}
    if body.excluded_menu_ids is not None:
        change["excluded_menu_ids"] = body.excluded_menu_ids
    _save(conn, actor, m, change, "allowed_menus")
    return {"limits": limits.settings_view(conn, m)}


@router.get("/family/members/{member_id}/limits/menu-candidates")
def menu_candidates(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    """D35: 보호자가 구성원(특히 아이) 메뉴를 고를 때 보는 후보. 확인된 정보만, nutrition 은 null."""
    return limits.menu_candidates(conn, _member(conn, actor, member_id, active=False))


@router.put("/family/members/{member_id}/limits/allowed-restaurants")
def put_restaurants(member_id: int, body: RestaurantsIn, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    _save(conn, actor, m, {"restaurants_mode": body.restaurants_mode, "allowed_restaurant_ids": body.restaurant_ids}, "allowed_restaurants")
    return {"limits": limits.settings_view(conn, m)}


@router.post("/family/members/{member_id}/limits/pause")
def pause(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    _save(conn, actor, m, {"paused": True}, "pause")
    return {"limits": limits.settings_view(conn, m)}


@router.post("/family/members/{member_id}/limits/resume")
def resume(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    _save(conn, actor, m, {"paused": False}, "resume")
    return {"limits": limits.settings_view(conn, m)}


@router.post("/family/members/{member_id}/limits/revoke-payment")
def revoke_payment(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    from ..core import clock
    m = _member(conn, actor, member_id, active=False)
    with tx(conn):
        limits.apply_changes(conn, actor, m, {})
        conn.execute("UPDATE spending_limits SET payment_revoked_at = ?, updated_at = ? WHERE member_user_id = ?",
                     (clock.now_iso(), clock.now_iso(), m["user_id"]))
        payments.stored_method_delete(conn, actor, m["user_id"])
        audit.audit(conn, "limits.revoke_payment", actor_user_id=actor.user_id, target_type="user", target_id=m["user_id"])
        events.emit(conn, "limits.changed", user_ids=[m["user_id"]], payload={"member_id": m["id"]})
    return {"limits": limits.settings_view(conn, m)}


@router.get("/limits/me")
def limits_me(conn=Depends(deps.get_db), actor: Actor = Depends(deps.require_roles("senior", "general"))):
    if actor.role == "general":
        return {"status": None, "message": "일반 회원은 본인이 직접 결제해요. 가족 한도가 없어요"}
    st = limits.status_view(conn, actor.user_id)
    if not st["orderable_now"]:
        msg = limits.BLOCK_MESSAGES.get(st["block_code"], "지금은 주문할 수 없어요")
    elif st["daily"]:
        msg = f"오늘 {st['daily']['remaining']:,}원 더 주문할 수 있어요"
    else:
        msg = "보호자가 정한 범위 안에서 주문할 수 있어요"
    return {"status": st, "message": msg}


@router.get("/family/members/{member_id}/spending")
def member_spending(member_id: int, period: str = Query("month"), date: str | None = Query(None), conn=Depends(deps.get_db),
                    actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    access.require_view(conn, actor, m["user_id"], "spending", resource="spending")
    return limits.spending(conn, m["user_id"], period, date, member=True)


@router.get("/spending/me")
def my_spending(period: str = Query("month"), date: str | None = Query(None), conn=Depends(deps.get_db),
                actor: Actor = Depends(deps.require_roles("general", "senior", "guardian"))):
    return limits.spending(conn, actor.user_id, period, date, member=actor.role == "senior")


@router.get("/family/members/{member_id}/stored-method")
def get_stored(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    return payments.stored_method_view(conn, actor.user_id, m["user_id"])


@router.put("/family/members/{member_id}/stored-method")
def put_stored(member_id: int, body: StoredIn, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    if body.agree is not True:
        raise errors.bad_request("invalid_request", "동의해야 등록할 수 있어요", fields={"agree": "동의가 필요해요"})
    m = _member(conn, actor, member_id, active=True)
    with tx(conn):
        out = payments.stored_method_put(conn, actor, m["user_id"], body.test_token)
    return out


@router.delete("/family/members/{member_id}/stored-method")
def delete_stored(member_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(guardian)):
    m = _member(conn, actor, member_id, active=False)
    with tx(conn):
        payments.stored_method_delete(conn, actor, m["user_id"])
    return {"ok": True}
