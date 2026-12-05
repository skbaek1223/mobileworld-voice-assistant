"""리뷰(계약 10절, FR-060). 소유: backend-engineer (T021, T037 — 결정 D32).

- 배달·포장이 끝난(delivered·picked_up) 실제 주문 1건에 리뷰 1개. 주문이 없는 가게에는 리뷰도 평점도 없다(rating: null).
- 데모 가게 주문의 리뷰는 is_demo=1 로 표시한다(가짜 리뷰를 실제처럼 보이지 않는다 — 헌장 2-3).
- 쓴 사람 이름은 가려서 보인다(첫 글자만). 다른 사람의 리뷰에는 주문 번호를 보이지 않는다.
- D32: 별점은 0~5개(0 허용). 평가하는 사람 = 그 주문을 먹은 사람(orders.user_id — 보호자가 대신 주문한 구성원 주문은 구성원이).
  어르신·아동도 쓴다. 아동은 별점만(글 없음).
- D32: 배달·포장이 끝나고 정해진 시간(기본 30분, 데모 가게 1분) 뒤 먹은 사람에게 `review.prompt` 이벤트를 한 번 보낸다(jobs).
- D32: 메뉴별 별점(menu_popularity) — 다른 사용자 리뷰만, 표본이 적으면 전체 평균으로 끌어당긴다. 추천(recommendations)이 쓴다.
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..core import audit, clock, errors, events, jobs
from ..core.db import tx
from ..domain.order_state import DONE_OK
from . import catalog

WRITE_ROLES = ("general", "guardian", "senior", "child")
LIST_ROLES = ("general", "guardian", "merchant", "admin")
BODY_MAX = 500
RATING_MIN, RATING_MAX = 0, 5

# 운영 설정(app_settings 표의 줄을 먼저 보고, 없으면 기본값). core/runtime_settings 에 아직 이름이 없어
# 운영자 화면에서 바꾸는 길은 변경 요청으로 남겼다(change_requests.md, T037).
SETTING_DEFAULTS = {
    "review_prompt_delay_min": 30,          # D32: 배달·포장 완료 뒤 이만큼 지나면 별점 주기 알림
    "review_prompt_demo_delay_min": 1,      # D32: 데모 가게 주문은 1분
    "review_prompt_max_age_hours": 72,      # 이보다 오래전에 끝난 주문은 알림을 보내지 않는다(옛 데이터에 알림이 한꺼번에 가지 않게)
    "review_popularity_weight": 1.0,        # 추천 점수: (보정 평균 − 전체 평균) × 이 값
    "review_popularity_prior": 5,           # 보정 평균의 C(표본이 적을 때 전체 평균 쪽으로 끌어당기는 세기)
    "review_reason_min_count": 3,           # 추천 이유에 "다른 분들이 좋아했어요"를 쓰는 최소 리뷰 수
}
PENDING_DAYS = 30                           # GET /api/reviews/pending 이 보여 주는 기간


def _mask(name: str | None) -> str:
    name = (name or "").strip()
    if not name:
        return "고객"
    return name[0] + "*" * max(1, len(name) - 1)


def to_api(r, viewer_user_id: int | None, order_public_id: str | None = None) -> dict:
    mine = viewer_user_id is not None and r["user_id"] == viewer_user_id
    return {"id": r["id"], "order_id": order_public_id if mine else None, "restaurant_id": r["restaurant_id"],
            "author_name": _mask(r["author_name"]), "rating": r["rating"], "body": r["body"], "is_demo": bool(r["is_demo"]),
            "merchant_reply": r["merchant_reply"], "merchant_replied_at": r["merchant_replied_at"], "created_at": r["created_at"],
            "mine": mine}


_SELECT = """SELECT rv.*, u.display_name AS author_name, o.public_id AS order_public_id
             FROM reviews rv JOIN users u ON u.id = rv.user_id LEFT JOIN orders o ON o.id = rv.order_id"""


def _get(conn, review_id: int):
    return conn.execute(_SELECT + " WHERE rv.id = ?", (review_id,)).fetchone()


def _clean_body(body):
    if body is None:
        return None
    if not isinstance(body, str):
        raise errors.bad_request("invalid_review", "리뷰 내용을 다시 확인해 주세요", fields={"body": "글자로 넣어 주세요"})
    body = body.strip()
    if len(body) > BODY_MAX:
        raise errors.bad_request("invalid_review", "리뷰 내용을 다시 확인해 주세요", fields={"body": f"{BODY_MAX}자 안으로 써 주세요"})
    return body or None


def setting(conn, key: str):
    r = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
    if r:
        try:
            v = json.loads(r[0])
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                return v
        except ValueError:
            pass
    return SETTING_DEFAULTS[key]


def _check_rating(rating):
    if not isinstance(rating, int) or isinstance(rating, bool) or not RATING_MIN <= rating <= RATING_MAX:
        raise errors.bad_request("invalid_review", "별점을 다시 확인해 주세요", fields={"rating": "0~5 사이로 골라 주세요"})
    return rating


def _check_child_body(actor, body):
    if actor.role == "child" and body:
        raise errors.bad_request("invalid_review", "아이 계정은 별점만 남길 수 있어요", fields={"body": "글은 쓸 수 없어요"})


def list_for_restaurant(conn, actor, restaurant_id: int, *, limit: int | None = None, before: int | None = None) -> dict:
    if actor is not None and actor.role not in LIST_ROLES:
        raise errors.forbidden("forbidden_role", "이 화면에서는 리뷰를 볼 수 없어요")
    catalog.visible_restaurant(conn, restaurant_id, actor)
    limit = catalog.page(limit)
    sql, params = _SELECT + " WHERE rv.restaurant_id = ? AND rv.status = 'visible'", [restaurant_id]
    if before is not None:
        sql += " AND rv.id < ?"
        params.append(before)
    rows = conn.execute(sql + " ORDER BY rv.id DESC LIMIT ?", params + [limit + 1]).fetchall()
    viewer = actor.user_id if actor else None
    return {"reviews": [to_api(r, viewer, r["order_public_id"]) for r in rows[:limit]],
            "rating": catalog.ratings(conn, [restaurant_id]).get(restaurant_id), "has_more": len(rows) > limit}


def create(conn, actor, order_public_id: str, rating, body=None) -> dict:
    """쓰기 트랜잭션 안에서. 그 주문을 먹은 사람(orders.user_id)만 — 보호자가 대신 넣은 구성원 주문은 구성원이 평가한다(D32)."""
    if actor.role not in WRITE_ROLES:
        raise errors.forbidden("forbidden_role", "이 계정으로는 리뷰를 쓸 수 없어요")
    rating, body = _check_rating(rating), _clean_body(body)
    _check_child_body(actor, body)
    o = conn.execute("SELECT * FROM orders WHERE public_id = ?", (order_public_id,)).fetchone()
    if not o or actor.user_id != o["user_id"]:
        raise errors.not_found("주문을 찾을 수 없어요")
    if o["status"] not in DONE_OK:
        raise errors.conflict("order_not_completed", "배달이나 포장이 끝난 주문에만 리뷰를 쓸 수 있어요")
    ex = conn.execute("SELECT * FROM reviews WHERE order_id = ?", (o["id"],)).fetchone()
    if ex and ex["status"] != "deleted":
        raise errors.conflict("review_exists", "이 주문에는 이미 리뷰를 썼어요")
    r = conn.execute("SELECT status FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
    is_demo = 1 if r and r["status"] == "demo" else 0
    now = clock.now_iso()
    if ex:      # 지웠던 리뷰를 다시 쓰는 경우(주문 1건에 1줄 — 같은 줄을 되살린다)
        rid = ex["id"]
        conn.execute("""UPDATE reviews SET user_id = ?, rating = ?, body = ?, is_demo = ?, status = 'visible', merchant_reply = NULL,
                               merchant_replied_at = NULL, created_at = ?, updated_at = ? WHERE id = ?""",
                     (actor.user_id, rating, body, is_demo, now, now, rid))
    else:
        rid = conn.execute(
            """INSERT INTO reviews(order_id, restaurant_id, user_id, rating, body, is_demo, status, created_at, updated_at)
               VALUES (?,?,?,?,?,?,'visible',?,?)""", (o["id"], o["restaurant_id"], actor.user_id, rating, body, is_demo, now, now)).lastrowid
    events.emit(conn, "review.created", restaurant_id=o["restaurant_id"], payload={"review_id": rid, "rating": rating})
    audit.audit(conn, "review.create", actor_user_id=actor.user_id, target_type="review", target_id=rid, detail={"order_id": o["public_id"]})
    return {"review": to_api(_get(conn, rid), actor.user_id, o["public_id"])}


def _mine(conn, actor, review_id: int):
    r = _get(conn, review_id)
    if not r or r["status"] == "deleted" or r["user_id"] != actor.user_id:
        raise errors.not_found("리뷰를 찾을 수 없어요")
    return r


def update(conn, actor, review_id: int, patch: dict) -> dict:
    r = _mine(conn, actor, review_id)
    rating = _check_rating(patch["rating"]) if "rating" in patch else r["rating"]
    body = _clean_body(patch["body"]) if "body" in patch else r["body"]
    _check_child_body(actor, body)
    conn.execute("UPDATE reviews SET rating = ?, body = ?, updated_at = ? WHERE id = ?", (rating, body, clock.now_iso(), review_id))
    audit.audit(conn, "review.update", actor_user_id=actor.user_id, target_type="review", target_id=review_id)
    return {"review": to_api(_get(conn, review_id), actor.user_id, r["order_public_id"])}


def delete(conn, actor, review_id: int) -> dict:
    _mine(conn, actor, review_id)
    conn.execute("UPDATE reviews SET status = 'deleted', updated_at = ? WHERE id = ?", (clock.now_iso(), review_id))
    audit.audit(conn, "review.delete", actor_user_id=actor.user_id, target_type="review", target_id=review_id)
    return {"ok": True}


# ---------------------------------------------------------------- D32: 아직 평가 안 한 주문
def _menu_names(conn, order_ids) -> dict:
    ids = list(order_ids)
    out: dict = {i: [] for i in ids}
    if not ids:
        return out
    for r in conn.execute(f"SELECT order_id, menu_name FROM order_items WHERE order_id IN ({','.join('?' * len(ids))}) ORDER BY id", ids):
        if r["menu_name"] not in out[r["order_id"]]:
            out[r["order_id"]].append(r["menu_name"])
    return out


def _pending_view(o, names: list, role: str) -> dict:
    return {"order_id": o["public_id"], "restaurant": {"id": o["restaurant_id"], "name": o["r_name"], "is_demo": o["r_status"] == "demo"},
            "menu_names": names, "completed_at": o["status_changed_at"], "can_write_body": role != "child",
            "rating_range": [RATING_MIN, RATING_MAX]}


def pending(conn, actor) -> dict:
    """내가 먹은(orders.user_id) 배달·포장 완료 주문 가운데 아직 리뷰가 없는 것(최근 PENDING_DAYS 일, 최신이 앞)."""
    if actor.role not in WRITE_ROLES:
        raise errors.forbidden("forbidden_role", "이 계정으로는 리뷰를 쓸 수 없어요")
    since = clock.iso(clock.now() - timedelta(days=PENDING_DAYS))
    rows = conn.execute(
        f"""SELECT o.*, r.name AS r_name, r.status AS r_status FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = ? AND o.status IN ({','.join('?' * len(DONE_OK))}) AND o.status_changed_at >= ?
              AND NOT EXISTS (SELECT 1 FROM reviews rv WHERE rv.order_id = o.id AND rv.status <> 'deleted')
            ORDER BY o.status_changed_at DESC, o.id DESC LIMIT 20""", (actor.user_id, *DONE_OK, since)).fetchall()
    names = _menu_names(conn, [o["id"] for o in rows])
    return {"orders": [_pending_view(o, names[o["id"]], actor.role) for o in rows]}


# ---------------------------------------------------------------- D32: 별점 주기 알림(review.prompt)
def prompt_text(restaurant_name: str | None, names: list) -> str:
    what = ", ".join(names[:2]) + (" 등" if len(names) > 2 else "") if names else "음식"
    return f"방금 드신 {what} 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?"


def send_due_prompts(conn) -> int:
    """배달·포장 완료 뒤 정해진 시간이 지난 주문의 먹은 사람에게 `review.prompt` 를 한 번 보낸다. 보낸 수를 돌려준다.
    이미 리뷰가 있거나(지운 것 제외) 이미 보냈거나 취소된(완료가 아닌) 주문은 보내지 않는다. 자기 트랜잭션을 연다."""
    now = clock.now()
    delay = timedelta(minutes=float(setting(conn, "review_prompt_delay_min")))
    demo_delay = timedelta(minutes=float(setting(conn, "review_prompt_demo_delay_min")))
    oldest = clock.iso(now - timedelta(hours=float(setting(conn, "review_prompt_max_age_hours"))))
    sent = 0
    with tx(conn):
        rows = conn.execute(
            f"""SELECT o.*, r.name AS r_name, r.status AS r_status FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
                WHERE o.status IN ({','.join('?' * len(DONE_OK))}) AND o.status_changed_at >= ? AND o.status_changed_at <= ?
                  AND NOT EXISTS (SELECT 1 FROM review_prompts p WHERE p.order_id = o.id)
                  AND NOT EXISTS (SELECT 1 FROM reviews rv WHERE rv.order_id = o.id AND rv.status <> 'deleted')
                ORDER BY o.id LIMIT 200""", (*DONE_OK, oldest, clock.iso(now - min(delay, demo_delay)))).fetchall()
        names = _menu_names(conn, [o["id"] for o in rows])
        for o in rows:
            wait = demo_delay if o["r_status"] == "demo" else delay
            if clock.parse(o["status_changed_at"]) > now - wait:
                continue
            u = conn.execute("SELECT role, status FROM users WHERE id = ?", (o["user_id"],)).fetchone()
            if not u or u["role"] not in WRITE_ROLES or u["status"] != "active":
                conn.execute("INSERT INTO review_prompts(order_id, user_id, event_id, sent_at) VALUES (?,?,NULL,?)",
                             (o["id"], o["user_id"], clock.iso(now)))       # 받을 수 없는 계정 — 다시 보지 않게 표시만
                continue
            nm = names[o["id"]]
            payload = {"order_id": o["public_id"], "menu_names": nm,
                       "restaurant": {"id": o["restaurant_id"], "name": o["r_name"], "is_demo": o["r_status"] == "demo"},
                       "question": prompt_text(o["r_name"], nm), "can_write_body": u["role"] != "child",
                       "rating_range": [RATING_MIN, RATING_MAX]}
            ids = events.emit(conn, "review.prompt", user_ids=[o["user_id"]], order_id=o["id"], payload=payload, notify=True,
                              title="별점을 남겨 주세요", body=payload["question"])
            conn.execute("INSERT INTO review_prompts(order_id, user_id, event_id, sent_at) VALUES (?,?,?,?)",
                         (o["id"], o["user_id"], ids[0] if ids else None, clock.iso(now)))
            sent += 1
    return sent


jobs.register("reviews.prompt", 20, send_due_prompts)


# ---------------------------------------------------------------- D32: 메뉴별 별점(추천에 반영)
def menu_popularity(conn, menu_ids, *, exclude_user_id: int | None = None) -> dict:
    """{menu_id: {"avg", "n", "adjusted", "global_mean", "is_demo"}} — 리뷰가 있는 메뉴만.
    주문 1건의 별점은 그 주문에 담긴 메뉴마다 1표. exclude_user_id(추천받는 사람) 본인 리뷰는 뺀다.
    adjusted = (C·m + Σr) / (C + n), C = review_popularity_prior, m = 같은 조건(본인 제외)의 전체 평균."""
    ids = [i for i in dict.fromkeys(menu_ids) if i is not None]
    if not ids:
        return {}
    excl = "AND rv.user_id <> ?" if exclude_user_id is not None else ""
    xp = [exclude_user_id] if exclude_user_id is not None else []
    base = f"""FROM reviews rv JOIN (SELECT DISTINCT order_id, menu_id FROM order_items WHERE menu_id IS NOT NULL) oi ON oi.order_id = rv.order_id
               WHERE rv.status = 'visible' {excl}"""
    g = conn.execute(f"SELECT avg(rv.rating) AS m, count(*) AS n {base}", xp).fetchone()
    if not g or not g["n"]:
        return {}
    m, c = float(g["m"]), float(setting(conn, "review_popularity_prior"))
    rows = conn.execute(f"""SELECT oi.menu_id, sum(rv.rating) AS s, count(*) AS n, max(rv.is_demo) AS d {base}
                            AND oi.menu_id IN ({','.join('?' * len(ids))}) GROUP BY oi.menu_id""", xp + ids).fetchall()
    return {r["menu_id"]: {"avg": round(r["s"] / r["n"], 1), "n": r["n"], "adjusted": round((c * m + r["s"]) / (c + r["n"]), 3),
                           "global_mean": round(m, 3), "is_demo": bool(r["d"])} for r in rows}


def popularity_reason(p: dict | None, conn=None) -> str | None:
    """추천 카드 이유. 표본이 review_reason_min_count 개 이상이고 평균보다 높을 때만."""
    if not p:
        return None
    need = setting(conn, "review_reason_min_count") if conn is not None else SETTING_DEFAULTS["review_reason_min_count"]
    if p["n"] < need or p["adjusted"] <= p["global_mean"]:
        return None
    return f"다른 분들이 좋아했어요(★{p['avg']}, {p['n']}명)" + ("(데모 리뷰)" if p.get("is_demo") else "")
