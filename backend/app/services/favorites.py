"""즐겨찾기(계약 10절). 소유: backend-engineer (T021). 일반 사용자·보호자만."""
from __future__ import annotations

from ..core import clock, errors, runtime_settings
from . import catalog

ROLES = ("general", "guardian")


def _check_role(actor) -> None:
    if actor.role not in ROLES:
        raise errors.forbidden("forbidden_role", "이 계정으로는 즐겨찾기를 쓸 수 없어요")


def list_for(conn, actor) -> dict:
    _check_role(actor)
    rows = conn.execute(
        "SELECT r.* FROM favorites f JOIN restaurants r ON r.id = f.restaurant_id WHERE f.user_id = ? ORDER BY f.created_at DESC, r.id DESC",
        (actor.user_id,)).fetchall()
    cp = bool(runtime_settings.get(conn, "candidate_public"))
    rows = [r for r in rows if catalog.is_visible(conn, r, actor, candidate_public=cp)]   # 공개를 끈 candidate 는 빠진다
    return {"restaurants": catalog.restaurant_views(conn, rows, viewer_user_id=actor.user_id)}


def add(conn, actor, restaurant_id: int) -> dict:
    """쓰기 트랜잭션 안에서. 이미 있으면 그대로(여러 번 눌러도 같다)."""
    _check_role(actor)
    catalog.visible_restaurant(conn, restaurant_id, actor)
    conn.execute("INSERT OR IGNORE INTO favorites(user_id, restaurant_id, created_at) VALUES (?,?,?)",
                 (actor.user_id, restaurant_id, clock.now_iso()))
    return {"ok": True, "is_favorite": True}


def remove(conn, actor, restaurant_id: int) -> dict:
    _check_role(actor)
    if not catalog.get_restaurant_row(conn, restaurant_id):
        raise errors.not_found("음식점을 찾을 수 없어요")
    conn.execute("DELETE FROM favorites WHERE user_id = ? AND restaurant_id = ?", (actor.user_id, restaurant_id))
    return {"ok": True, "is_favorite": False}
