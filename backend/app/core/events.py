"""이벤트(실시간 알림, D05): 표에 쌓고 화면이 `GET /api/events?after=<id>` 로 가져간다.

- 받는 사람마다 한 줄. 사용자·음식점·운영자 가운데 하나가 받는다.
- payload 에는 "무엇이 바뀌었는지"와 id 만 넣는다. 자세한 내용은 화면이 해당 API 를 다시 읽는다.
  (받는 사람이 볼 권한이 없는 값이 이벤트로 새지 않게)
- 같은 트랜잭션 안에서 부른다(상태 변경과 이벤트가 같이 커밋되게).
"""
from __future__ import annotations

import json

from . import clock


def emit(conn, type: str, *, user_ids=(), restaurant_id: int | None = None, to_admins: bool = False,
         payload: dict | None = None, order_id: int | None = None,
         notify: bool = False, title: str | None = None, body: str | None = None) -> list[int]:
    """이벤트를 쓴다. notify=True 면 알림함에도 보인다(title·body 는 쉬운 한국어)."""
    now = clock.now_iso()
    pj = json.dumps(payload or {}, ensure_ascii=False)
    ids = []
    seen = set()
    for uid in user_ids:
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        cur = conn.execute(
            "INSERT INTO events(recipient_user_id, type, payload_json, order_id, notify, title, body, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (uid, type, pj, order_id, 1 if notify else 0, title, body, now))
        ids.append(cur.lastrowid)
    if restaurant_id is not None:
        cur = conn.execute(
            "INSERT INTO events(recipient_restaurant_id, type, payload_json, order_id, notify, title, body, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (restaurant_id, type, pj, order_id, 1 if notify else 0, title, body, now))
        ids.append(cur.lastrowid)
    if to_admins:
        cur = conn.execute(
            "INSERT INTO events(recipient_role, type, payload_json, order_id, notify, title, body, created_at) VALUES ('admin',?,?,?,?,?,?,?)",
            (type, pj, order_id, 1 if notify else 0, title, body, now))
        ids.append(cur.lastrowid)
    return ids


def _recipient_where(conn, actor) -> tuple[str, list]:
    """이 사용자가 받을 수 있는 이벤트 조건. 자기 것, 자기 가게 것(음식점), 운영자 것(운영자)만."""
    where, params = ["recipient_user_id = ?"], [actor.user_id]
    if actor.role == "merchant":
        rids = [r[0] for r in conn.execute("SELECT restaurant_id FROM restaurant_staff WHERE user_id = ?", (actor.user_id,))]
        if rids:
            where.append("recipient_restaurant_id IN (%s)" % ",".join("?" * len(rids)))
            params += rids
    if actor.role == "admin":
        where.append("recipient_role = 'admin'")
    return "(" + " OR ".join(where) + ")", params


def _row(r) -> dict:
    return {"id": r["id"], "type": r["type"], "payload": json.loads(r["payload_json"]), "created_at": r["created_at"],
            "notify": bool(r["notify"]), "title": r["title"], "body": r["body"], "read": r["read_at"] is not None}


def max_id(conn) -> int:
    return conn.execute("SELECT coalesce(max(id), 0) FROM events").fetchone()[0]


def poll(conn, actor, after: int, limit: int = 50, upto: int | None = None) -> list[dict]:
    """after < id <= upto 인 내 이벤트. upto 는 조회 전에 읽어 둔 max_id — 그 뒤에 생긴 이벤트는 다음 조회에서 받는다."""
    w, p = _recipient_where(conn, actor)
    sql = f"SELECT * FROM events WHERE {w} AND id > ?"
    p.append(after)
    if upto is not None:
        sql += " AND id <= ?"
        p.append(upto)
    rows = conn.execute(sql + " ORDER BY id LIMIT ?", p + [limit]).fetchall()
    return [_row(r) for r in rows]


def notifications(conn, actor, *, unread_only: bool = False, before: int | None = None, limit: int = 30) -> list[dict]:
    w, p = _recipient_where(conn, actor)
    sql = f"SELECT * FROM events WHERE {w} AND notify = 1"
    if unread_only:
        sql += " AND read_at IS NULL"
    if before:
        sql += " AND id < ?"
        p.append(before)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", p + [limit]).fetchall()
    return [_row(r) for r in rows]


def unread_count(conn, actor) -> int:
    w, p = _recipient_where(conn, actor)
    return conn.execute(f"SELECT count(*) FROM events WHERE {w} AND notify = 1 AND read_at IS NULL", p).fetchone()[0]


def mark_read(conn, actor, event_id: int | None = None) -> int:
    """event_id 가 None 이면 전부 읽음. 바뀐 줄 수를 돌려준다(남의 알림은 건드리지 못한다)."""
    w, p = _recipient_where(conn, actor)
    sql = f"UPDATE events SET read_at = ? WHERE {w} AND notify = 1 AND read_at IS NULL"
    params = [clock.now_iso()] + p
    if event_id is not None:
        sql += " AND id = ?"
        params.append(event_id)
    return conn.execute(sql, params).rowcount


def order_audience(conn, order_id: int) -> dict:
    """주문 이벤트를 받을 사람: 먹을 사람, 주문을 넣은 사람, 결제 책임자, 연결된(active) 가족의 보호자 + 그 가게."""
    o = conn.execute("SELECT user_id, placed_by_user_id, payer_user_id, restaurant_id, family_id FROM orders WHERE id = ?",
                     (order_id,)).fetchone()
    if not o:
        return {"user_ids": [], "restaurant_id": None}
    ids = [o["user_id"], o["placed_by_user_id"], o["payer_user_id"]]
    rows = conn.execute(
        """SELECT g.user_id FROM family_members m
           JOIN family_members g ON g.family_id = m.family_id AND g.member_role = 'guardian' AND g.status = 'active'
           WHERE m.user_id = ? AND m.status = 'active'""", (o["user_id"],)).fetchall()
    ids += [r[0] for r in rows]
    out = []
    for i in ids:
        if i is not None and i not in out:
            out.append(i)
    return {"user_ids": out, "restaurant_id": o["restaurant_id"]}
