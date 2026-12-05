"""음식점·메뉴·검색·건강 조건 API(계약 10절). 소유: backend-engineer (T021).

D28: 음식점 목록·검색은 일반·보호자(와 음식점·운영자·로그인 전) 화면만. 어르신·아이 세션은 403 forbidden_role.
어르신은 추천(16절), 아이는 허용 음식(11.3)으로 메뉴를 받고, 메뉴 한 개 보기(`GET /api/menus/{id}`)만 쓸 수 있다.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import catalog

router = APIRouter(prefix="/api", tags=["catalog"])

Status = Literal["candidate", "contacted", "onboarding", "partner", "demo"]
Sort = Literal["default", "delivery_fee", "min_order", "name"]


@router.get("/categories")
def categories(conn=Depends(deps.get_db), actor: Actor | None = Depends(deps.optional_actor)):
    return catalog.categories(conn, actor)


@router.get("/restaurants")
def restaurants(q: str | None = Query(None, max_length=50), category: str | None = None, orderable: bool | None = None,
                status: Status | None = None, delivery: bool | None = None, pickup: bool | None = None,
                max_delivery_fee: int | None = Query(None, ge=0), max_min_order: int | None = Query(None, ge=0),
                favorites: bool | None = None, sort: Sort = "default", limit: int | None = None, before: int | None = None,
                conn=Depends(deps.get_db), actor: Actor | None = Depends(deps.optional_actor)):
    return catalog.list_restaurants(conn, actor, q=q, category=category, orderable=orderable, status=status, delivery=delivery,
                                    pickup=pickup, max_delivery_fee=max_delivery_fee, max_min_order=max_min_order,
                                    favorites=favorites, sort=sort, limit=limit, before=before)


@router.get("/restaurants/{restaurant_id}")
def restaurant(restaurant_id: int, for_user_id: int | None = None, conn=Depends(deps.get_db),
               actor: Actor | None = Depends(deps.optional_actor)):
    if for_user_id is None:
        return catalog.restaurant_detail(conn, actor, restaurant_id)
    with tx(conn):          # 보호자가 구성원 기준으로 보면 접근 기록이 남는다
        return catalog.restaurant_detail(conn, actor, restaurant_id, for_user_id)


@router.get("/menus/{menu_id}")
def menu(menu_id: int, for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor | None = Depends(deps.optional_actor)):
    if for_user_id is None:
        return catalog.menu_detail(conn, actor, menu_id)
    with tx(conn):
        return catalog.menu_detail(conn, actor, menu_id, for_user_id)


@router.get("/search")
def search(q: str | None = None, price_min: int | None = Query(None, ge=0), price_max: int | None = Query(None, ge=0),
           category: str | None = None, orderable: bool | None = None, limit: int | None = None,
           conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return catalog.search(conn, actor, q=q, price_min=price_min, price_max=price_max, category=category, orderable=orderable, limit=limit)


@router.get("/health-conditions")
def health_conditions(conn=Depends(deps.get_db)):
    return catalog.health_conditions(conn)
