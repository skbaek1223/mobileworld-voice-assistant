"""고객 문의(계약 11.5). 소유: backend-engineer (T022).

- 쓴 사람만 본다(다른 사람의 문의는 404). 답변은 음식점 관리자(12절)·운영자(19절) 화면이 한다.
- 새 문의·추가 메시지는 받는 쪽(운영자 또는 그 가게)에 이벤트로 알린다. 이벤트에는 id 만 넣는다.
"""
from __future__ import annotations

from ..core import clock, errors, events
from ..core.db import tx
from . import orders as orders_svc

CATEGORIES = ("order", "payment", "refund", "account", "etc")
MAX_TITLE, MAX_BODY = 100, 2000


def _clean(text: str | None, field: str, maxlen: int) -> str:
    t = (text or "").strip()
    if not t:
        raise errors.bad_request(fields={field: "내용을 넣어 주세요"})
    if len(t) > maxlen:
        raise errors.bad_request(fields={field: f"{maxlen}자까지 쓸 수 있어요"})
    return t


def serialize(conn, q, actor, *, with_messages: bool = True) -> dict:
    o = conn.execute("SELECT public_id FROM orders WHERE id = ?", (q["order_id"],)).fetchone() if q["order_id"] else None
    out = {"id": q["id"], "target": q["target"], "restaurant_id": q["restaurant_id"], "order_id": o["public_id"] if o else None,
           "category": q["category"], "title": q["title"], "status": q["status"], "created_at": q["created_at"], "updated_at": q["updated_at"]}
    if with_messages:
        out["messages"] = [{"author_role": m["author_role"], "body": m["body"], "created_at": m["created_at"],
                            "mine": m["author_user_id"] == actor.user_id}
                           for m in conn.execute("SELECT * FROM inquiry_messages WHERE inquiry_id = ? ORDER BY id", (q["id"],))]
    return out


def _notify(conn, q, type_: str) -> None:
    payload = {"inquiry_id": q["id"], "target": q["target"]}
    if q["target"] == "restaurant" and q["restaurant_id"]:
        events.emit(conn, type_, restaurant_id=q["restaurant_id"], payload=payload, notify=True,
                    title="새 문의가 있어요", body="고객 문의를 확인해 주세요")
    events.emit(conn, type_, to_admins=True, payload=payload)


def create(conn, actor, *, target: str, restaurant_id: int | None, order_id: str | None, category: str, title: str, body: str) -> dict:
    if target not in ("platform", "restaurant"):
        raise errors.bad_request(fields={"target": "platform 또는 restaurant 예요"})
    if category not in CATEGORIES:
        raise errors.bad_request(fields={"category": "고를 수 있는 분류가 아니에요"})
    title, body = _clean(title, "title", MAX_TITLE), _clean(body, "body", MAX_BODY)
    with tx(conn):
        oid = None
        if order_id is not None:
            o = orders_svc.load_visible(conn, actor, order_id, action="view")
            oid = o["id"]
            if target == "restaurant" and restaurant_id is None:
                restaurant_id = o["restaurant_id"]
            if restaurant_id is not None and restaurant_id != o["restaurant_id"]:
                raise errors.bad_request(fields={"restaurant_id": "주문한 가게와 달라요"})
        if target == "restaurant":
            if restaurant_id is None:
                raise errors.bad_request(fields={"restaurant_id": "가게를 골라 주세요"})
            if not conn.execute("SELECT 1 FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone():
                raise errors.not_found("가게를 찾을 수 없어요")
        elif restaurant_id is not None and not conn.execute("SELECT 1 FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone():
            raise errors.not_found("가게를 찾을 수 없어요")
        now = clock.now_iso()
        qid = conn.execute("""INSERT INTO inquiries(user_id, target, restaurant_id, order_id, category, title, status, created_at, updated_at)
                              VALUES (?,?,?,?,?,?, 'open', ?, ?)""", (actor.user_id, target, restaurant_id, oid, category, title, now, now)).lastrowid
        conn.execute("INSERT INTO inquiry_messages(inquiry_id, author_user_id, author_role, body, created_at) VALUES (?,?,?,?,?)",
                     (qid, actor.user_id, actor.role, body, now))
        q = conn.execute("SELECT * FROM inquiries WHERE id = ?", (qid,)).fetchone()
        _notify(conn, q, "inquiry.created")
        return {"inquiry": serialize(conn, q, actor)}


def list_(conn, actor, *, limit: int, before: int | None) -> dict:
    sql, params = "SELECT * FROM inquiries WHERE user_id = ?", [actor.user_id]
    if before:
        sql += " AND id < ?"
        params.append(before)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", params + [limit + 1]).fetchall()
    return {"inquiries": [serialize(conn, q, actor, with_messages=False) for q in rows[:limit]], "has_more": len(rows) > limit}


def _own(conn, actor, inquiry_id: int):
    q = conn.execute("SELECT * FROM inquiries WHERE id = ? AND user_id = ?", (inquiry_id, actor.user_id)).fetchone()
    if q is None:
        raise errors.not_found("문의를 찾을 수 없어요")
    return q


def get(conn, actor, inquiry_id: int) -> dict:
    return {"inquiry": serialize(conn, _own(conn, actor, inquiry_id), actor)}


def add_message(conn, actor, inquiry_id: int, body: str) -> dict:
    body = _clean(body, "body", MAX_BODY)
    with tx(conn):
        q = _own(conn, actor, inquiry_id)
        if q["status"] == "closed":
            raise errors.conflict("inquiry_closed", "끝난 문의예요. 새 문의를 남겨 주세요")
        now = clock.now_iso()
        conn.execute("INSERT INTO inquiry_messages(inquiry_id, author_user_id, author_role, body, created_at) VALUES (?,?,?,?,?)",
                     (q["id"], actor.user_id, actor.role, body, now))
        conn.execute("UPDATE inquiries SET status = 'open', updated_at = ? WHERE id = ?", (now, q["id"]))
        q = conn.execute("SELECT * FROM inquiries WHERE id = ?", (q["id"],)).fetchone()
        _notify(conn, q, "inquiry.message")
        return {"inquiry": serialize(conn, q, actor)}

