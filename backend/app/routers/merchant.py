"""음식점 관리자 API(계약 12절). 소유: merchant-system-engineer. 처리는 app.services.merchant 에 있다."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import auth as auth_svc
from ..services import merchant as svc

router = APIRouter(prefix="/api/merchant", tags=["merchant"])
M = deps.require_roles("merchant")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApplicationIn(_Body):
    login_id: str = ""
    password: str = ""
    owner_name: str = ""
    business_name: str = ""
    road_address: str = ""
    phone: str | None = None
    category: str | None = None
    message: str | None = None
    restaurant_id: int | None = None
    agree_terms: bool = False
    agree_privacy: bool = False


class RestaurantPatch(_Body):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    phone: str | None = None
    road_address: str | None = None
    delivery_available: bool | None = None
    takeout_available: bool | None = None
    min_order_amount: int | None = None
    delivery_fee: int | None = None
    prep_minutes_default: int | None = None


class HourIn(_Body):
    weekday: int
    open_time: str | None = None
    close_time: str | None = None
    break_start: str | None = None
    break_end: str | None = None
    closed: bool = False


class HoursIn(_Body):
    hours: list[HourIn]


class OpenStateIn(_Body):
    open_state: str


class EnabledIn(_Body):
    enabled: bool


class OptionIn(_Body):
    name: str
    price_delta: int = 0
    is_available: bool = True


class OptionGroupIn(_Body):
    name: str
    min_select: int = 0
    max_select: int = 1
    options: list[OptionIn]


class MenuIn(_Body):
    name: str
    price: int
    description: str | None = None
    category_name: str | None = None
    food_category: str | None = None
    tags: list[str] | None = None
    allergens: list[str] | None = None          # null(또는 안 보냄) = 정보 없음, [] = 표시할 재료 없음이라고 가게가 알림
    ingredients_text: str | None = None
    option_groups: list[OptionGroupIn] | None = None


class MenuPatch(_Body):
    name: str | None = None
    price: int | None = None
    description: str | None = None
    category_name: str | None = None
    food_category: str | None = None
    tags: list[str] | None = None
    allergens: list[str] | None = None
    ingredients_text: str | None = None
    option_groups: list[OptionGroupIn] | None = None
    is_available: bool | None = None


class SoldOutIn(_Body):
    sold_out: bool


class OptionGroupsIn(_Body):
    option_groups: list[OptionGroupIn]


class AcceptIn(_Body):
    prep_minutes: int | None = None


class ReasonIn(_Body):
    reason_code: str
    note: str | None = None


class NoteIn(_Body):
    note: str | None = None


class BodyIn(_Body):
    body: str


def _dump(model: BaseModel) -> dict[str, Any]:
    """보낸 칸만(안 보낸 칸과 null 을 구분한다 — allergens: null 은 '정보 없음'으로 바꾸기)."""
    return model.model_dump(exclude_unset=True)


# ---------------------------------------------------------------- 입점 신청
@router.post("/applications", status_code=201)
def apply(body: ApplicationIn, request: Request, response: Response, conn=Depends(deps.get_db)):
    st = request.app.state.settings
    uid, application = svc.apply(conn, st, body.model_dump(), ip_key=deps.client_ip_key(request))
    with tx(conn):
        token, _sid, max_age = auth_svc.create_session(conn, st, uid, "password", user_agent=request.headers.get("user-agent"))
    response.set_cookie(deps.cookie_name(deps.slot_of(request)), token, max_age=max_age, httponly=True, samesite="lax",
                        secure=st.cookie_secure, path="/")
    me = auth_svc.me(conn, st, deps.load_actor(conn, st, token))
    return {**me, "application": application}


@router.get("/applications/mine")
def my_applications(conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"applications": svc.my_applications(conn, actor)}


# ---------------------------------------------------------------- 가게
@router.get("/restaurants")
def my_restaurants(conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurants": svc.my_restaurants(conn, actor)}


@router.get("/restaurants/{rid}")
def get_restaurant(rid: int, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurant": svc.get_restaurant(conn, actor, rid)}


@router.patch("/restaurants/{rid}")
def patch_restaurant(rid: int, body: RestaurantPatch, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurant": svc.update_restaurant(conn, actor, rid, _dump(body))}


@router.put("/restaurants/{rid}/hours")
def put_hours(rid: int, body: HoursIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurant": svc.set_hours(conn, actor, rid, [h.model_dump() for h in body.hours])}


@router.put("/restaurants/{rid}/open-state")
def put_open_state(rid: int, body: OpenStateIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurant": svc.set_open_state(conn, actor, rid, body.open_state)}


@router.put("/restaurants/{rid}/demo-auto-progress")
def put_demo_auto(rid: int, body: EnabledIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"restaurant": svc.set_demo_auto(conn, actor, rid, body.enabled)}


# ---------------------------------------------------------------- 메뉴
@router.get("/restaurants/{rid}/menus")
def list_menus(rid: int, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return svc.list_menus(conn, actor, rid)


@router.post("/restaurants/{rid}/menus", status_code=201)
def create_menu(rid: int, body: MenuIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    data = body.model_dump(exclude_unset=True)
    if data.get("option_groups") is not None:
        data["option_groups"] = [g.model_dump() for g in body.option_groups]
    return {"menu": svc.create_menu(conn, actor, rid, data)}


@router.patch("/menus/{menu_id}")
def patch_menu(menu_id: int, body: MenuPatch, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    data = _dump(body)
    if data.get("option_groups") is not None:
        data["option_groups"] = [g.model_dump() for g in body.option_groups]
    return {"menu": svc.update_menu(conn, actor, menu_id, data)}


@router.delete("/menus/{menu_id}")
def delete_menu(menu_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    svc.delete_menu(conn, actor, menu_id)
    return {"ok": True}


@router.put("/menus/{menu_id}/sold-out")
def put_sold_out(menu_id: int, body: SoldOutIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"menu": svc.set_sold_out(conn, actor, menu_id, body.sold_out)}


@router.put("/menus/{menu_id}/option-groups")
def put_option_groups(menu_id: int, body: OptionGroupsIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"menu": svc.replace_option_groups(conn, actor, menu_id, [g.model_dump() for g in body.option_groups])}


# ---------------------------------------------------------------- 주문
@router.get("/restaurants/{rid}/orders")
def list_orders(rid: int, status: str = "new", date: str | None = None, limit: int = Query(30, ge=1, le=100), before: str | None = None,
                conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return svc.list_orders(conn, actor, rid, status=status, day=date, limit=limit, before=before)


@router.get("/orders/{order_id}")
def get_order(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.get_order(conn, actor, order_id)}


@router.post("/orders/{order_id}/accept")
def accept(order_id: str, body: AcceptIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.accept(conn, actor, order_id, body.prep_minutes)}


@router.post("/orders/{order_id}/reject")
def reject(order_id: str, body: ReasonIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.reject(conn, actor, order_id, body.reason_code, body.note)}


@router.post("/orders/{order_id}/start-cooking")
def start_cooking(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.start_cooking(conn, actor, order_id)}


@router.post("/orders/{order_id}/ready")
def ready(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.mark_ready(conn, actor, order_id)}


@router.post("/orders/{order_id}/dispatch")
def dispatch(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.dispatch(conn, actor, order_id)}


@router.post("/orders/{order_id}/complete")
def complete(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.complete(conn, actor, order_id)}


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, body: ReasonIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.cancel(conn, actor, order_id, body.reason_code, body.note)}


@router.post("/orders/{order_id}/cancel-request/approve")
def approve_cancel_request(order_id: str, body: NoteIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.resolve_cancel_request(conn, actor, order_id, True, body.note if body else None)}


@router.post("/orders/{order_id}/cancel-request/reject")
def reject_cancel_request(order_id: str, body: NoteIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"order": svc.resolve_cancel_request(conn, actor, order_id, False, body.note if body else None)}


# ---------------------------------------------------------------- 판매·정산
@router.get("/restaurants/{rid}/sales")
def sales(rid: int, request: Request, group: str = "day", conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    q = request.query_params        # from 은 파이썬 예약어라 직접 읽는다
    return svc.sales(conn, actor, rid, d_from=q.get("from"), d_to=q.get("to"), group=group)


@router.get("/restaurants/{rid}/settlements")
def settlements(rid: int, month: str | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return svc.settlements(conn, actor, rid, month)


# ---------------------------------------------------------------- 문의·리뷰
@router.get("/restaurants/{rid}/inquiries")
def inquiries(rid: int, status: str | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"inquiries": svc.list_inquiries(conn, actor, rid, status=status)}


@router.post("/inquiries/{inquiry_id}/reply")
def reply_inquiry(inquiry_id: int, body: BodyIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"inquiry": svc.reply_inquiry(conn, actor, inquiry_id, body.body)}


@router.post("/reviews/{review_id}/reply")
def reply_review(review_id: int, body: BodyIn, conn=Depends(deps.get_db), actor: Actor = Depends(M)):
    return {"review": svc.reply_review(conn, actor, review_id, body.body)}
