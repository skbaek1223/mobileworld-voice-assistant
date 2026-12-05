"""주소·서비스 지역 API(계약 9절). 소유: backend-engineer (T021)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import addresses

router = APIRouter(prefix="/api", tags=["addresses"])


class AddressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    for_user_id: int | None = None
    label: str | None = None
    sigungu: str | None = None
    dong: str | None = None
    detail: str | None = None
    entrance_note: str | None = None
    is_default: bool | None = None


@router.get("/service-areas")
def service_areas(conn=Depends(deps.get_db)):
    return addresses.list_service_areas(conn)


@router.get("/addresses")
def list_addresses(for_user_id: int | None = None, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):        # 보호자가 구성원 주소를 보면 접근 기록을 쓴다
        return addresses.list_for(conn, actor, for_user_id)


@router.post("/addresses", status_code=201)
def create_address(body: AddressIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return addresses.create(conn, actor, body.model_dump())


@router.patch("/addresses/{address_id}")
def update_address(address_id: int, body: AddressIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return addresses.update(conn, actor, address_id, body.model_dump(exclude_unset=True))


@router.delete("/addresses/{address_id}")
def delete_address(address_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return addresses.delete(conn, actor, address_id)


@router.post("/addresses/{address_id}/default")
def default_address(address_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return addresses.make_default(conn, actor, address_id)
