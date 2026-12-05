"""운영자 API — 계약 19절. 모두 admin 만(다른 역할은 403 forbidden_role, 로그인 전은 401). 소유: backend-engineer (T023)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.deps import Actor
from ..services import admin, admin_demo, admin_orders

router = APIRouter(prefix="/api/admin", tags=["admin"])
ADMIN = deps.require_roles("admin")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoteIn(_Body):
    note: str | None = None


class ReasonIn(_Body):
    reason: str | None = None


class BodyIn(_Body):
    body: str | None = None


class ResultIn(_Body):
    result_note: str | None = None


class RestaurantPatch(_Body):
    status: str | None = None
    admin_approved: bool | None = None
    verify_status: str | None = None
    source_notes: str | None = None
    evidence_note: str | None = None          # 제휴·연락 근거 메모(partner 로 바꿀 때 이것 또는 source_notes 필수)


class MenuPatch(_Body):
    verify_status: str | None = None
    allergens: list[str] | None = None        # null = 정보 없음으로 되돌림, [] = 가게가 '표시할 재료 없음'이라고 알림
    is_available: bool | None = None


class CancelIn(_Body):
    reason_code: str | None = None
    note: str | None = None


class SettingsIn(_Body):
    candidate_public: Any = None
    merchant_accept_timeout_min: Any = None
    approval_ttl_min: Any = None
    payment_ttl_min: Any = None
    week_start: Any = None
    cancel_after_accept: Any = None
    refund_restores_order_day: Any = None


class AreaIn(_Body):
    sigungu: str | None = None
    dong: str | None = None
    active: bool | None = None
    note: str | None = None


class DemoResetIn(_Body):
    confirm: bool | None = None


# ---------------------------------------------------------------- 입점 신청
@router.get("/merchant-applications")
def applications(status: str | None = None, limit: int | None = None, before: int | None = None,
                 conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_applications(conn, status=status, limit=limit, before=before)


@router.post("/merchant-applications/{app_id}/approve")
def approve_application(app_id: int, body: NoteIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.approve_application(conn, actor, app_id, body.note if body else None)


@router.post("/merchant-applications/{app_id}/reject")
def reject_application(app_id: int, body: NoteIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.reject_application(conn, actor, app_id, body.note)


# ---------------------------------------------------------------- 음식점·메뉴 검증
@router.get("/restaurants")
def restaurants(status: str | None = None, q: str | None = None, verify_status: str | None = None, limit: int | None = None,
                before: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_restaurants(conn, status=status, q=q, verify_status=verify_status, limit=limit, before=before)


@router.get("/restaurants/{rid}")
def restaurant(rid: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.get_restaurant(conn, rid)


@router.patch("/restaurants/{rid}")
def patch_restaurant(rid: int, body: RestaurantPatch, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.update_restaurant(conn, actor, rid, body.model_dump(exclude_unset=True))


@router.get("/restaurants/{rid}/menus")
def restaurant_menus(rid: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_menus(conn, rid)


@router.patch("/menus/{menu_id}")
def patch_menu(menu_id: int, body: MenuPatch, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.update_menu(conn, actor, menu_id, body.model_dump(exclude_unset=True))


# ---------------------------------------------------------------- 사용자·가족
@router.get("/users")
def users(role: str | None = None, q: str | None = None, status: str | None = None, limit: int | None = None, before: int | None = None,
          conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_users(conn, role=role, q=q, status=status, limit=limit, before=before)


@router.get("/users/{user_id}")
def user(user_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.get_user(conn, actor, user_id)


@router.post("/users/{user_id}/suspend")
def suspend(user_id: int, body: ReasonIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.suspend_user(conn, actor, user_id, body.reason)


@router.post("/users/{user_id}/restore")
def restore(user_id: int, body: ReasonIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.restore_user(conn, actor, user_id, body.reason)


@router.get("/families")
def families(q: str | None = None, limit: int | None = None, before: int | None = None, conn=Depends(deps.get_db),
             actor: Actor = Depends(ADMIN)):
    return admin.list_families(conn, q=q, limit=limit, before=before)


@router.get("/families/{family_id}")
def family(family_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.get_family(conn, actor, family_id)


# ---------------------------------------------------------------- 주문·결제
@router.get("/orders")
def orders(request: Request, status: str | None = None, restaurant_id: int | None = None, user_id: int | None = None, refund_pending: bool | None = None,
           limit: int | None = None, before: str | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin_orders.list_orders(conn, status=status, restaurant_id=restaurant_id, user_id=user_id, refund_pending=refund_pending,
                                    frm=qp.get("from"), to=qp.get("to"), limit=limit, before=before)


@router.get("/orders/{order_id}")
def order(order_id: str, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin_orders.get_order(conn, actor, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, body: CancelIn, idempotency_key: str | None = Header(default=None), conn=Depends(deps.get_db),
                 actor: Actor = Depends(ADMIN)):
    status, out = admin_orders.cancel_order(conn, actor, order_id, idempotency_key, body.model_dump())
    return JSONResponse(out, status_code=status)


@router.post("/orders/{order_id}/cancel-request/approve")
def approve_cancel_request(order_id: str, body: NoteIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin_orders.resolve_cancel_request(conn, actor, order_id, True, body.note if body else None)


@router.post("/orders/{order_id}/cancel-request/reject")
def reject_cancel_request(order_id: str, body: NoteIn | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin_orders.resolve_cancel_request(conn, actor, order_id, False, body.note if body else None)


@router.get("/payments")
def payments(request: Request, status: str | None = None, limit: int | None = None, before: str | None = None,
             conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin_orders.list_payments(conn, status=status, frm=qp.get("from"), to=qp.get("to"), limit=limit, before=before)


@router.get("/failures")
def failures(request: Request, kind: str | None = None, limit: int | None = None, conn=Depends(deps.get_db),
             actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin_orders.failures(conn, kind=kind, frm=qp.get("from"), to=qp.get("to"), limit=limit)


# ---------------------------------------------------------------- 고객 문의
@router.get("/inquiries")
def inquiries(status: str | None = None, target: str | None = None, limit: int | None = None, before: int | None = None,
              conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_inquiries(conn, status=status, target=target, limit=limit, before=before)


@router.get("/inquiries/{inquiry_id}")
def inquiry(inquiry_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.get_inquiry(conn, actor, inquiry_id)


@router.post("/inquiries/{inquiry_id}/reply")
def reply_inquiry(inquiry_id: int, body: BodyIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.reply_inquiry(conn, actor, inquiry_id, body.body)


@router.post("/inquiries/{inquiry_id}/close")
def close_inquiry(inquiry_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.close_inquiry(conn, actor, inquiry_id)


# ---------------------------------------------------------------- 기록 조회
@router.get("/access-log")
def access_log(request: Request, subject_user_id: int | None = None, actor_user_id: int | None = None, action: str | None = None, limit: int | None = None,
               before: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin.access_log(conn, subject_user_id=subject_user_id, actor_user_id=actor_user_id, action=action, frm=qp.get("from"),
                            to=qp.get("to"), limit=limit, before=before)


@router.get("/audit-log")
def audit_log(request: Request, subject_user_id: int | None = None, actor_user_id: int | None = None, action: str | None = None, limit: int | None = None,
              before: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin.audit_log(conn, subject_user_id=subject_user_id, actor_user_id=actor_user_id, action=action, frm=qp.get("from"),
                           to=qp.get("to"), limit=limit, before=before)


# ---------------------------------------------------------------- 개인정보 요청
@router.get("/privacy-requests")
def privacy_requests(status: str | None = None, overdue: bool | None = None, limit: int | None = None, before: int | None = None,
                     conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_privacy_requests(conn, status=status, overdue=overdue, limit=limit, before=before)


@router.post("/privacy-requests/{req_id}/complete")
def complete_privacy_request(req_id: int, body: ResultIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.resolve_privacy_request(conn, actor, req_id, "completed", body.result_note)


@router.post("/privacy-requests/{req_id}/reject")
def reject_privacy_request(req_id: int, body: ResultIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.resolve_privacy_request(conn, actor, req_id, "rejected", body.result_note)


# ---------------------------------------------------------------- 지표·통계
@router.get("/metrics")
def metrics(request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin_orders.metrics(conn, frm=qp.get("from"), to=qp.get("to"))


@router.get("/stats/restaurants")
def restaurant_stats(request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    qp = request.query_params
    return admin_orders.restaurant_stats(conn, frm=qp.get("from"), to=qp.get("to"))


# ---------------------------------------------------------------- 운영 설정·서비스 지역·데모
@router.get("/settings")
def get_settings(conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.get_settings(conn)


@router.put("/settings")
def put_settings(body: SettingsIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.put_settings(conn, actor, body.model_dump(exclude_unset=True))


@router.get("/service-areas")
def service_areas(conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.list_areas(conn)


@router.post("/service-areas", status_code=201)
def create_service_area(body: AreaIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.create_area(conn, actor, body.model_dump(exclude_unset=True))


@router.patch("/service-areas/{area_id}")
def patch_service_area(area_id: int, body: AreaIn, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin.update_area(conn, actor, area_id, body.model_dump(exclude_unset=True))


@router.post("/demo/reset")
def demo_reset(body: DemoResetIn, request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(ADMIN)):
    return admin_demo.reset(conn, request.app.state.settings, actor, body.confirm)
