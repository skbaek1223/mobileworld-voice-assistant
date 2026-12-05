"""주소·서비스 지역(계약 9절, D24). 소유: backend-engineer (T021).

- 주소는 "구·동 고르기 + 상세 주소 직접 입력"이다. 좌표 계산(지오코딩)·GPS 는 쓰지 않는다(PR-04, FR-014).
- 서비스 지역 = 운영자가 정한 허용 행정동 목록(service_areas, active=1). 목록 밖의 동도 저장은 되고 `in_service_area: false`.
- 어르신·아동은 주소를 만들거나 고치지 못한다(T-9, FR-015). 보호자가 연결된 구성원의 주소를 대신 만든다.

다른 도메인(주문 T022)이 쓰는 함수: `get_row`, `in_service_area`, `address_text`, `to_api`.
"""
from __future__ import annotations

from ..core import access, audit, clock, errors

NOTICE = "배달은 아래 동에서만 돼요. 다른 동은 '서비스 준비 지역'으로 저장만 되고 아직 배달이 안 돼요."
OUT_OF_AREA_MESSAGE = "서비스 준비 지역이에요. 아직 배달이 안 돼요"
LIMITS = {"label": 20, "sigungu": 20, "dong": 20, "detail": 200, "entrance_note": 200}
WRITE_ROLES = ("general", "guardian")


# ---------------------------------------------------------------- 서비스 지역
def list_service_areas(conn) -> dict:
    rows = conn.execute("SELECT id, sigungu, dong FROM service_areas WHERE active = 1 ORDER BY id").fetchall()
    return {"areas": [{"id": r["id"], "sigungu": r["sigungu"], "dong": r["dong"]} for r in rows], "notice": NOTICE}


def area_id_for(conn, sigungu: str | None, dong: str | None) -> int | None:
    """고른 구·동이 (지금) 허용 목록에 있으면 그 id, 아니면 None."""
    if not sigungu or not dong:
        return None
    r = conn.execute("SELECT id FROM service_areas WHERE active = 1 AND sigungu = ? AND dong = ?",
                     (sigungu.strip(), dong.strip())).fetchone()
    return r["id"] if r else None


def in_service_area(conn, row) -> bool:
    """주소 한 줄이 지금 서비스 지역 안인가. 운영자가 동을 끄면 바로 반영되도록 저장값이 아니라 지금 목록으로 판정한다."""
    if row["sigungu"] and row["dong"]:
        return area_id_for(conn, row["sigungu"], row["dong"]) is not None
    if row["service_area_id"] is None:
        return False
    r = conn.execute("SELECT active FROM service_areas WHERE id = ?", (row["service_area_id"],)).fetchone()
    return bool(r and r["active"])


# ---------------------------------------------------------------- 모양
def address_text(row) -> str:
    """주문 기록에 남길 주소 글자(주소를 고쳐도 주문 기록은 그대로)."""
    parts = [row["sigungu"], row["dong"], row["detail"]]
    return " ".join(p for p in parts if p)


def to_api(conn, row) -> dict:
    return {"id": row["id"], "user_id": row["user_id"], "label": row["label"], "sigungu": row["sigungu"], "dong": row["dong"],
            "detail": row["detail"], "entrance_note": row["entrance_note"], "in_service_area": in_service_area(conn, row),
            "is_default": bool(row["is_default"]), "is_demo": bool(row["is_demo"]), "created_at": row["created_at"]}


def get_row(conn, address_id: int):
    return conn.execute("SELECT * FROM addresses WHERE id = ? AND deleted_at IS NULL", (address_id,)).fetchone()


# ---------------------------------------------------------------- 입력 검사
def _clean(body: dict, *, partial: bool) -> dict:
    out, fields = {}, {}
    for k in ("label", "sigungu", "dong", "detail", "entrance_note"):
        if k not in body:
            continue
        v = body[k]
        if v is None:
            if k == "label":
                continue                      # 이름을 비우면 기본값('집')
            if k in ("sigungu", "dong", "detail"):
                fields[k] = "꼭 넣어 주세요"
                continue
            out[k] = None
            continue
        if not isinstance(v, str):
            fields[k] = "글자로 넣어 주세요"
            continue
        v = " ".join(v.split())
        if not v:
            if k in ("sigungu", "dong", "detail"):
                fields[k] = {"sigungu": "구를 골라 주세요", "dong": "동을 골라 주세요", "detail": "상세 주소를 넣어 주세요"}[k]
                continue
            v = None
        elif len(v) > LIMITS[k]:
            fields[k] = f"{LIMITS[k]}자 안으로 넣어 주세요"
            continue
        out[k] = v
    if not partial:
        for k, msg in (("sigungu", "구를 골라 주세요"), ("dong", "동을 골라 주세요"), ("detail", "상세 주소를 넣어 주세요")):
            if k not in out and k not in fields:
                fields[k] = msg
    if fields:
        raise errors.bad_request("invalid_address", "주소를 다시 확인해 주세요", fields=fields)
    return out


def _subject_for_write(conn, actor, for_user_id: int | None) -> int:
    """주소를 만들 사람(받는 사람). 일반 사용자는 자기 것만, 보호자는 자기 것 또는 연결된 구성원 것."""
    if actor.role not in WRITE_ROLES:
        raise errors.forbidden("forbidden_role", "주소는 보호자가 대신 넣어 드려요")
    if for_user_id is None or for_user_id == actor.user_id:
        return actor.user_id
    if actor.role != "guardian":
        raise errors.not_found()
    access.require_view(conn, actor, for_user_id, "orders", action="update", resource="addresses.create")
    return for_user_id


def _owned_row(conn, actor, address_id: int):
    """고칠 수 있는 주소(본인 것, 또는 보호자가 연결된 구성원 것). 그 밖에는 404."""
    if actor.role not in WRITE_ROLES:
        raise errors.forbidden("forbidden_role", "주소는 보호자가 대신 고쳐 드려요")
    row = get_row(conn, address_id)
    if not row:
        raise errors.not_found("주소를 찾을 수 없어요")
    if row["user_id"] != actor.user_id:
        if actor.role != "guardian":
            raise errors.not_found("주소를 찾을 수 없어요")
        access.require_view(conn, actor, row["user_id"], "orders", action="update", resource=f"address:{address_id}")
    return row


def _set_default(conn, user_id: int, address_id: int) -> None:
    now = clock.now_iso()
    conn.execute("UPDATE addresses SET is_default = 0, updated_at = ? WHERE user_id = ? AND id <> ? AND is_default = 1 AND deleted_at IS NULL",
                 (now, user_id, address_id))
    conn.execute("UPDATE addresses SET is_default = 1, updated_at = ? WHERE id = ?", (now, address_id))


# ---------------------------------------------------------------- 기능
def list_for(conn, actor, for_user_id: int | None) -> dict:
    if actor.role == "child":
        if for_user_id not in (None, actor.user_id):
            raise errors.not_found()
        rows = conn.execute("SELECT id, label FROM addresses WHERE user_id = ? AND deleted_at IS NULL ORDER BY is_default DESC, id DESC",
                            (actor.user_id,)).fetchall()
        return {"addresses": [{"id": r["id"], "label": r["label"]} for r in rows]}
    if actor.role not in ("general", "senior", "guardian"):
        raise errors.forbidden("forbidden_role", "이 계정으로는 주소를 볼 수 없어요")
    uid = access.resolve_subject(conn, actor, for_user_id, "orders", action="view", resource="addresses")
    rows = conn.execute("SELECT * FROM addresses WHERE user_id = ? AND deleted_at IS NULL ORDER BY is_default DESC, id DESC", (uid,)).fetchall()
    return {"addresses": [to_api(conn, r) for r in rows]}


def create(conn, actor, body: dict) -> dict:
    """쓰기 트랜잭션 안에서 부른다."""
    uid = _subject_for_write(conn, actor, body.get("for_user_id"))
    v = _clean(body, partial=False)
    now = clock.now_iso()
    has_any = conn.execute("SELECT 1 FROM addresses WHERE user_id = ? AND deleted_at IS NULL", (uid,)).fetchone()
    aid = conn.execute(
        """INSERT INTO addresses(user_id, label, sigungu, dong, detail, entrance_note, service_area_id, is_default, is_demo,
                                 created_by_user_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,0,0,?,?,?)""",
        (uid, v.get("label") or "집", v["sigungu"], v["dong"], v["detail"], v.get("entrance_note"),
         area_id_for(conn, v["sigungu"], v["dong"]), actor.user_id, now, now)).lastrowid
    if body.get("is_default") or not has_any:
        _set_default(conn, uid, aid)
    audit.audit(conn, "address.create", actor_user_id=actor.user_id, target_type="address", target_id=aid, detail={"for_user_id": uid})
    out = {"address": to_api(conn, get_row(conn, aid))}
    if not out["address"]["in_service_area"]:
        out["message"] = OUT_OF_AREA_MESSAGE
    return out


def update(conn, actor, address_id: int, body: dict) -> dict:
    row = _owned_row(conn, actor, address_id)
    if body.get("for_user_id") not in (None, row["user_id"]):
        raise errors.not_found("주소를 찾을 수 없어요")
    v = _clean(body, partial=True)
    if v:
        merged = {k: v.get(k, row[k]) for k in ("label", "sigungu", "dong", "detail", "entrance_note")}
        conn.execute(
            """UPDATE addresses SET label = ?, sigungu = ?, dong = ?, detail = ?, entrance_note = ?, service_area_id = ?, updated_at = ?
               WHERE id = ?""",
            (merged["label"] or "집", merged["sigungu"], merged["dong"], merged["detail"], merged["entrance_note"],
             area_id_for(conn, merged["sigungu"], merged["dong"]), clock.now_iso(), address_id))
    if body.get("is_default"):
        _set_default(conn, row["user_id"], address_id)
    audit.audit(conn, "address.update", actor_user_id=actor.user_id, target_type="address", target_id=address_id)
    out = {"address": to_api(conn, get_row(conn, address_id))}
    if not out["address"]["in_service_area"]:
        out["message"] = OUT_OF_AREA_MESSAGE
    return out


def make_default(conn, actor, address_id: int) -> dict:
    row = _owned_row(conn, actor, address_id)
    _set_default(conn, row["user_id"], address_id)
    return {"address": to_api(conn, get_row(conn, address_id))}


def delete(conn, actor, address_id: int) -> dict:
    """지운 주소는 목록에서 빠진다(지난 주문 기록에는 주문 때의 주소 글자가 남아 있다)."""
    row = _owned_row(conn, actor, address_id)
    now = clock.now_iso()
    conn.execute("UPDATE addresses SET deleted_at = ?, is_default = 0, updated_at = ? WHERE id = ?", (now, now, address_id))
    if row["is_default"]:
        nxt = conn.execute("SELECT id FROM addresses WHERE user_id = ? AND deleted_at IS NULL ORDER BY id DESC LIMIT 1",
                           (row["user_id"],)).fetchone()
        if nxt:
            _set_default(conn, row["user_id"], nxt["id"])
    audit.audit(conn, "address.delete", actor_user_id=actor.user_id, target_type="address", target_id=address_id)
    return {"ok": True}
