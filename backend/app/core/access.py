"""가족 사이의 접근 권한(PR-12, 14, 15). "보호자가 구성원의 정보를 볼 수 있는가"를 한 곳에서 정한다.

- 연결이 active 가 아니면(초대만 함, 본인 동의 전, 해제됨) 보호자는 구성원의 정보를 볼 수 없다.
- 연결이 active 면 보호자는 그 구성원의 주문 내역 등을 본다. 항목별로 끄고 켜는 공유 범위 설정은 없다(D27, CEO 결정).
  어르신은 연결 자체를 받아들이지 않거나 언제든 끊을 수 있다(그 순간 접근이 막힌다).
- 다른 가족의 사용자는 "없는 것"처럼 404 로 답한다(있는지조차 알려 주지 않는다).
- 다른 사람의 정보를 보면 access_log 에 한 줄 남는다(구성원이 볼 수 있다 — PR-35). scope 는 그 기록의 분류다.
"""
from __future__ import annotations

from . import audit, errors

SCOPES = ("orders", "health", "memory", "spending")


def family_of_guardian(conn, guardian_user_id: int):
    return conn.execute("SELECT * FROM families WHERE owner_user_id = ?", (guardian_user_id,)).fetchone()


def member_link(conn, guardian_user_id: int, member_user_id: int):
    """보호자와 구성원이 같은 가족이면 구성원의 family_members 줄(해제된 것 제외), 아니면 None."""
    return conn.execute(
        """SELECT m.* FROM family_members m
           JOIN family_members g ON g.family_id = m.family_id AND g.user_id = ? AND g.member_role = 'guardian' AND g.status = 'active'
           WHERE m.user_id = ? AND m.status <> 'unlinked' AND m.member_role <> 'guardian'""",
        (guardian_user_id, member_user_id)).fetchone()


def can_view(conn, actor, subject_user_id: int, scope: str = "orders") -> bool:
    if actor.user_id == subject_user_id:
        return True
    if actor.role != "guardian":
        return False
    m = member_link(conn, actor.user_id, subject_user_id)
    return bool(m and m["status"] == "active")


def require_guardian_of(conn, actor, member_user_id: int, *, allow_not_active: bool = False):
    """보호자가 자기 가족 구성원을 '관리'할 때(프로필 수정, 초대 번호, 한도 설정 등). 공유 범위와는 상관없다.
    구성원 줄을 돌려준다. 다른 가족이면 404, 연결이 active 가 아니면 409(allow_not_active 면 통과)."""
    if actor.role != "guardian":
        raise errors.forbidden("forbidden_role", "보호자만 할 수 있는 일이에요")
    m = member_link(conn, actor.user_id, member_user_id)
    if not m:
        raise errors.not_found("가족 구성원을 찾을 수 없어요")
    if m["status"] != "active" and not allow_not_active:
        raise errors.conflict("link_not_active", "아직 가족 연결이 끝나지 않았어요")
    return m


def require_view(conn, actor, subject_user_id: int, scope: str, *, action: str = "view", resource: str = "",
                 via: str = "app", log: bool = True) -> None:
    """actor 가 subject 의 scope 정보를 볼(바꿀) 수 있는지 검사하고 접근 기록을 남긴다.
    본인이면 통과. 보호자는 연결이 active 일 때만. 그 밖에는 404(다른 가족) 또는 403(연결 전)."""
    if actor.user_id == subject_user_id:
        return
    if actor.role == "admin":
        if log:
            audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=subject_user_id,
                             scope=scope, action=action, resource=resource, via=via)
        return
    if actor.role != "guardian":
        raise errors.not_found()
    m = member_link(conn, actor.user_id, subject_user_id)
    if not m:
        raise errors.not_found()
    if m["status"] != "active":
        raise errors.forbidden("link_not_active", "아직 가족 연결이 끝나지 않아서 볼 수 없어요")
    if log:
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role=actor.role, subject_user_id=subject_user_id,
                         scope=scope, action=action, resource=resource, via=via)


def resolve_subject(conn, actor, for_user_id: int | None, scope: str, *, action: str = "view", resource: str = "") -> int:
    """`?for_user_id=` 를 쓰는 API 용. 없으면 본인. 있으면 require_view 를 거친 뒤 그 사용자 id."""
    if for_user_id is None or for_user_id == actor.user_id:
        return actor.user_id
    require_view(conn, actor, for_user_id, scope, action=action, resource=resource)
    return for_user_id


def guardians_of(conn, member_user_id: int) -> list[int]:
    """구성원의 (연결이 active 인) 보호자 user_id 목록. 알림을 보낼 때 쓴다."""
    m = conn.execute("SELECT id, family_id FROM family_members WHERE user_id = ? AND status = 'active' AND member_role <> 'guardian'",
                     (member_user_id,)).fetchone()
    if not m:
        return []
    return [r[0] for r in conn.execute(
        "SELECT user_id FROM family_members WHERE family_id = ? AND member_role = 'guardian' AND status = 'active'", (m["family_id"],))]
