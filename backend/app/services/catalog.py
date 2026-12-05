"""음식점·메뉴·검색·건강 조건(계약 10절). 소유: backend-engineer (T021).

정직 규칙(헌장 2절)
- candidate(제휴 전) 음식점은 "입점 준비 중"으로 보이고 주문할 수 없다(D26). 메뉴마다 조사 출처·확인 날짜·price_note 를 붙인다.
  운영 설정 `candidate_public` 을 끄면 운영자 밖의 화면에서 빠진다(404).
- 값이 없으면 null 이다. 배달비·최소 주문 금액이 null 이면 "확인하지 못함"이지 0원이 아니다.
- 알레르기 정보가 없는 메뉴를 "안전하다"고 하지 않는다(allergy_check.result = unknown).
- 영업시간 줄이 없으면 영업 중으로 보지 않는다(open_now = null, not_orderable_reason = hours_unknown).

다른 도메인(장바구니·주문 T022, 추천 T027, 음성)이 쓰는 함수
  restaurant_orderable(conn, restaurant_row)          -> (orderable: bool, reason: str | None)
  subject_context(conn, user_id)                      -> SubjectContext  (알레르기·건강 조건·허용 메뉴)
  menu_view(conn, menu_row, *, ctx, restaurant_row=None) -> Menu(dict)   (orderable·not_orderable_reason·allergy_check 포함)
  get_menu_row / get_restaurant_row, restaurant_view(...), is_visible(...)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from ..core import access, clock, errors, runtime_settings
from ..domain import safety

STATUS_LABELS = {"candidate": "입점 준비 중", "contacted": "입점 준비 중", "onboarding": "입점 준비 중",
                 "partner": "밥마중 제휴 가게", "demo": "데모 가게"}
PRE_PARTNER = ("candidate", "contacted", "onboarding")
ORDERABLE_STATUSES = ("partner", "demo")
SERVICE_CATEGORIES = ("죽", "한식·백반", "국밥·탕", "생선구이", "도시락", "국수·면", "분식", "기타")
BROWSE_ROLES = ("general", "guardian", "merchant", "admin")          # D28: 어르신·아이는 목록·검색을 쓰지 않는다
MENU_ROLES = BROWSE_ROLES + ("senior", "child")
# 막는 쪽은 바로(확인 대기·미확인도 막는 데 쓴다), 푸는 쪽은 확인 뒤(철회·대체된 것만 뺀다) — 계약 16절
BLOCKING_CONFIRM = ("confirmed", "unconfirmed", "pending_confirmation", "self_corrected")
NUTRITION_DISCLAIMER = "영양 정보는 참고용이에요. '확인됨'이 아니면 추정치예요. 의사·영양사 상담을 대신하지 않아요."
HEALTH_DISCLAIMER = "밥마중이 정한 참고 기준이에요. 의학적 기준이 아니고 의사·영양사 상담을 대신하지 않아요."
SORTS = ("default", "delivery_fee", "min_order", "name")


# ---------------------------------------------------------------- 공용 작은 도구
def _j(text, default=None):
    if text is None:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _b(v):
    return None if v is None else bool(v)


def _mins(t: str | None) -> int | None:
    if not t:
        return None
    try:
        h, m = t.split(":")
        v = int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None
    return v if 0 <= v <= 24 * 60 else None


def page(limit: int | None, default: int = 20) -> int:
    if limit is None:
        return default
    if not 1 <= limit <= 100:
        raise errors.bad_request(fields={"limit": "1~100 사이로 넣어 주세요"})
    return limit


# ---------------------------------------------------------------- 영업시간·주문 가능
def hours_rows(conn, restaurant_id: int) -> list:
    return conn.execute("SELECT * FROM restaurant_hours WHERE restaurant_id = ? ORDER BY weekday", (restaurant_id,)).fetchall()


def open_now(rows, now_kst=None) -> bool | None:
    """한국 시간 기준 지금 영업 중인가. 요일 줄이 하나도 없거나 오늘 줄이 없으면 None(모름)."""
    if not rows:
        return None
    now_kst = now_kst or clock.kst()
    by = {r["weekday"]: r for r in rows}
    wd, m = now_kst.weekday(), now_kst.hour * 60 + now_kst.minute
    # 어제 밤부터 이어지는 영업(닫는 시각이 여는 시각보다 이른 경우)
    y = by.get((wd - 1) % 7)
    if y is not None and not y["closed"]:
        o, c = _mins(y["open_time"]), _mins(y["close_time"])
        if o is not None and c is not None and c <= o and m < c:
            return True
    t = by.get(wd)
    if t is None:
        return None
    if t["closed"]:
        return False
    o, c = _mins(t["open_time"]), _mins(t["close_time"])
    if o is None or c is None:
        return None
    inside = (m >= o) if c <= o else (o <= m < c)
    if inside:
        bs, be = _mins(t["break_start"]), _mins(t["break_end"])
        if bs is not None and be is not None and bs <= m < be:
            return False
    return inside


def restaurant_orderable(conn, r, *, hours=None, now_kst=None) -> tuple[bool, str | None]:
    """주문 가능 = (partner 또는 demo) + 운영자 승인 + 영업 중 + 일시 중지 아님(계약 2절 Restaurant)."""
    if r["status"] not in ORDERABLE_STATUSES:
        return False, "not_partner"
    if not r["admin_approved"]:
        return False, "not_approved"
    if r["open_state"] == "paused":
        return False, "paused"
    if r["open_state"] == "closed_today":
        return False, "closed"
    o = open_now(hours if hours is not None else hours_rows(conn, r["id"]), now_kst)
    if o is None:
        return False, "hours_unknown"
    if not o:
        return False, "closed"
    return True, None


# ---------------------------------------------------------------- 보이는가(candidate_public)
def _is_staff(conn, user_id: int | None, restaurant_id: int) -> bool:
    if not user_id:
        return False
    return conn.execute("SELECT 1 FROM restaurant_staff WHERE restaurant_id = ? AND user_id = ?", (restaurant_id, user_id)).fetchone() is not None


def is_visible(conn, r, actor=None, *, candidate_public: bool | None = None) -> bool:
    if r["status"] not in PRE_PARTNER:
        return True
    if actor is not None and actor.role == "admin":
        return True
    if candidate_public is None:
        candidate_public = bool(runtime_settings.get(conn, "candidate_public"))
    if candidate_public:
        return True
    return actor is not None and actor.role == "merchant" and _is_staff(conn, actor.user_id, r["id"])


def get_restaurant_row(conn, restaurant_id: int):
    return conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()


def get_menu_row(conn, menu_id: int):
    return conn.execute("SELECT * FROM menus WHERE id = ? AND deleted_at IS NULL", (menu_id,)).fetchone()


def visible_restaurant(conn, restaurant_id: int, actor=None):
    r = get_restaurant_row(conn, restaurant_id)
    if not r or not is_visible(conn, r, actor):
        raise errors.not_found("음식점을 찾을 수 없어요")
    return r


# ---------------------------------------------------------------- 평점·즐겨찾기
def ratings(conn, restaurant_ids) -> dict:
    ids = list(restaurant_ids)
    if not ids:
        return {}
    rows = conn.execute(
        f"""SELECT restaurant_id, avg(rating) AS a, count(*) AS n, max(is_demo) AS d FROM reviews
            WHERE status = 'visible' AND restaurant_id IN ({','.join('?' * len(ids))}) GROUP BY restaurant_id""", ids).fetchall()
    return {r["restaurant_id"]: {"average": round(r["a"], 1), "count": r["n"], "is_demo": bool(r["d"])} for r in rows if r["n"]}


def favorite_ids(conn, user_id: int | None) -> set:
    if not user_id:
        return set()
    return {r[0] for r in conn.execute("SELECT restaurant_id FROM favorites WHERE user_id = ?", (user_id,))}


# ---------------------------------------------------------------- Restaurant 모양
def restaurant_view(conn, r, *, full: bool = False, rating=None, is_favorite: bool = False, hours=None, now_kst=None) -> dict:
    hours = hours if hours is not None else hours_rows(conn, r["id"])
    ok, reason = restaurant_orderable(conn, r, hours=hours, now_kst=now_kst)
    has_source = any(r[k] for k in ("source_url", "source_type", "verified_date", "verify_status"))
    source = None
    if has_source:
        source = {"url": r["source_url"], "type": r["source_type"], "second_url": r["second_source_url"],
                  "verified_date": r["verified_date"], "verify_status": r["verify_status"]}
        if full:
            source["notes"] = r["source_notes"]
    out = {
        "id": r["id"], "name": r["name"], "status": r["status"], "status_label": STATUS_LABELS.get(r["status"], r["status"]),
        "is_demo": r["status"] == "demo", "category": r["category"], "service_category": r["service_category"],
        "description": r["description"], "road_address": r["road_address"], "orderable": ok, "not_orderable_reason": reason,
        "open_now": open_now(hours, now_kst), "hours_text": r["hours_text"],
        "delivery_available": _b(r["delivery_available"]), "takeout_available": _b(r["takeout_available"]),
        "min_order_amount": r["min_order_amount"], "delivery_fee": r["delivery_fee"], "prep_minutes_default": r["prep_minutes_default"],
        "demo_auto_progress": bool(r["demo_auto_progress"]), "image_url": r["image_path"], "image_is_example": bool(r["image_is_example"]),
        "rating": rating, "is_favorite": bool(is_favorite), "source": source,
    }
    if full:
        out["hours"] = [{"weekday": h["weekday"], "open_time": h["open_time"], "close_time": h["close_time"],
                         "break_start": h["break_start"], "break_end": h["break_end"], "closed": bool(h["closed"])} for h in hours]
    return out


def restaurant_views(conn, rows, *, viewer_user_id: int | None = None, full: bool = False) -> list[dict]:
    rt = ratings(conn, [r["id"] for r in rows])
    fav = favorite_ids(conn, viewer_user_id)
    now_kst = clock.kst()
    return [restaurant_view(conn, r, full=full, rating=rt.get(r["id"]), is_favorite=r["id"] in fav, now_kst=now_kst) for r in rows]


# ---------------------------------------------------------------- 보는 사람(또는 for_user_id)의 조건
@dataclass
class SubjectContext:
    user_id: int | None = None
    role: str | None = None
    is_child: bool = False
    allergies: list = field(default_factory=list)
    condition_ids: list = field(default_factory=list)
    conditions: dict = field(default_factory=dict)       # id -> {limits, require_tags}
    allowed_menu_ids: set | None = None                  # None = 보호자 허용 목록 제한 없음
    child_menu_ids: set = field(default_factory=set)     # 아동 화면의 "허용 음식"

    @property
    def anonymous(self) -> bool:
        return self.user_id is None


def _profile_keys(conn, user_id: int, kind: str) -> list:
    now = clock.now_iso()
    rows = conn.execute(
        f"""SELECT key FROM profile_items WHERE user_id = ? AND kind = ? AND deleted_at IS NULL
            AND confirm_status IN ({','.join('?' * len(BLOCKING_CONFIRM))}) AND (expires_at IS NULL OR expires_at > ?) ORDER BY id""",
        (user_id, kind, *BLOCKING_CONFIRM, now)).fetchall()
    return list(dict.fromkeys(r["key"] for r in rows if r["key"]))


def _allowed_menu_ids(conn, user_id: int) -> set | None:
    """보호자가 정한 허용 메뉴(계약 3.1 limits.allowed_menu_ids — payment-engineer). 그 함수가 아직 없으면 같은 표를 읽어 판단한다."""
    try:
        from . import limits  # type: ignore
        fn = getattr(limits, "allowed_menu_ids")
    except (ImportError, AttributeError):
        fn = None
    if fn is not None:
        got = fn(conn, user_id)
        return None if got is None else set(got)
    s = conn.execute("SELECT menus_mode FROM spending_limits WHERE member_user_id = ?", (user_id,)).fetchone()
    if not s or s["menus_mode"] != "allowlist":
        return None
    return {r[0] for r in conn.execute("SELECT menu_id FROM limit_allowed_menus WHERE member_user_id = ?", (user_id,))}


def subject_context(conn, user_id: int | None) -> SubjectContext:
    if not user_id:
        return SubjectContext()
    u = conn.execute("SELECT id, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not u:
        return SubjectContext()
    ctx = SubjectContext(user_id=u["id"], role=u["role"], is_child=u["role"] == "child")
    ctx.allergies = _profile_keys(conn, user_id, "allergy")
    ids = _profile_keys(conn, user_id, "health_condition")
    for c in conn.execute(f"SELECT * FROM health_conditions WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall() if ids else []:
        ctx.conditions[c["id"]] = {"limits": _j(c["limits_json"], {}), "require_tags": _j(c["require_tags_json"], [])}
    ctx.condition_ids = [i for i in ids if i in ctx.conditions]
    if u["role"] in ("senior", "child"):
        ctx.allowed_menu_ids = _allowed_menu_ids(conn, user_id)
    if ctx.is_child:
        ctx.child_menu_ids = {r[0] for r in conn.execute("SELECT menu_id FROM limit_allowed_menus WHERE member_user_id = ?", (user_id,))}
    return ctx


# ---------------------------------------------------------------- Menu 모양
def _nutrition(conn, menu_id: int):
    n = conn.execute("SELECT * FROM menu_nutrition WHERE menu_id = ?", (menu_id,)).fetchone()
    if not n:
        return None
    return {"kcal": n["kcal"], "sodium_mg": n["sodium_mg"], "sugars_g": n["sugars_g"], "protein_g": n["protein_g"],
            "potassium_mg": n["potassium_mg"], "confidence": n["confidence"], "is_estimate": n["confidence"] != "verified",
            "basis": n["basis"], "sources": _j(n["sources_json"], []), "disclaimer": NUTRITION_DISCLAIMER}


def health_check(ctx: SubjectContext, nutrition: dict | None, tags: list) -> dict | None:
    """건강 조건이 등록된 사람에게만. 수치가 없으면 unknown(통과로 보지 않는다)."""
    if not ctx.condition_ids:
        return None
    items = []
    for cid in ctx.condition_ids:
        c = ctx.conditions[cid]
        for key, lim in (c["limits"] or {}).items():
            v = (nutrition or {}).get(key)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                res, v = "unknown", None
            elif (isinstance(lim.get("max"), (int, float)) and v > lim["max"]) or (isinstance(lim.get("min"), (int, float)) and v < lim["min"]):
                res = "over"
            else:
                res = "ok"
            items.append({"condition_id": cid, "key": key, "value": v, "limit": lim, "result": res})
        for t in c["require_tags"] or []:
            has = t in tags
            items.append({"condition_id": cid, "key": t, "value": t if has else None, "limit": t, "result": "ok" if has else "missing_tag"})
    return {"ok": all(i["result"] == "ok" for i in items), "items": items, "disclaimer": HEALTH_DISCLAIMER}


def _option_groups(conn, menu_id: int) -> list:
    groups = conn.execute("SELECT * FROM menu_option_groups WHERE menu_id = ? ORDER BY sort_order, id", (menu_id,)).fetchall()
    out = []
    for g in groups:
        opts = conn.execute("SELECT * FROM menu_options WHERE group_id = ? ORDER BY sort_order, id", (g["id"],)).fetchall()
        out.append({"id": g["id"], "name": g["name"], "min_select": g["min_select"], "max_select": g["max_select"],
                    "options": [{"id": o["id"], "name": o["name"], "price_delta": o["price_delta"], "is_available": bool(o["is_available"])}
                                for o in opts]})
    return out


def menu_view(conn, m, *, ctx: SubjectContext | None = None, restaurant_row=None, restaurant_state: tuple | None = None,
              category_names: dict | None = None) -> dict:
    """메뉴 하나를 계약 2절 Menu 모양으로. ctx 가 있으면 그 사람 기준으로 allergy_check·health_check·orderable 을 계산한다.
    not_orderable_reason 순서: 가게 → 판매 중 아님 → 품절 → 가격 미확인 → 알레르기 겹침 → 알레르기 정보 없음 → 건강 기준 초과 → 허용 목록 밖."""
    ctx = ctx or SubjectContext()
    r = restaurant_row or get_restaurant_row(conn, m["restaurant_id"])
    r_ok, _ = restaurant_state if restaurant_state is not None else restaurant_orderable(conn, r)
    tags = _j(m["tags_json"], []) or []
    allergens = None if m["allergen_status"] == "unknown" else (_j(m["allergens_json"], []) or [])
    nutrition = _nutrition(conn, m["id"])
    allergy = None if ctx.anonymous else safety.allergy_check(allergens, ctx.allergies)
    health = None if ctx.anonymous else health_check(ctx, nutrition, tags)

    reason = None
    if not r_ok:
        reason = "restaurant_not_orderable"
    elif not m["is_available"]:
        reason = "unavailable"
    elif m["sold_out"]:
        reason = "sold_out"
    elif m["price"] is None:
        reason = "price_unknown"
    elif allergy and allergy["result"] == "blocked":
        reason = "allergy_blocked"
    elif allergy and not safety.orderable_for(allergy["result"], has_allergies=bool(ctx.allergies), is_child=ctx.is_child):
        reason = "allergy_unknown"
    elif health and any(i["result"] == "over" for i in health["items"]):
        reason = "health_blocked"
    elif ctx.allowed_menu_ids is not None and m["id"] not in ctx.allowed_menu_ids:
        reason = "not_allowed"

    cat = None
    if m["category_id"] is not None:
        name = (category_names or {}).get(m["category_id"])
        if name is None:
            row = conn.execute("SELECT name FROM menu_categories WHERE id = ?", (m["category_id"],)).fetchone()
            name = row["name"] if row else None
        if name is not None:
            cat = {"id": m["category_id"], "name": name}

    source = None
    if any(m[k] for k in ("source_url", "source_type", "verified_date", "verify_status", "price_note")) or r["status"] in PRE_PARTNER:
        # D26: 제휴 전 가게의 메뉴에는 출처 칸이 꼭 있다. 메뉴에 출처가 없으면 비워 두고 '미확인'으로 알린다(지어내지 않는다).
        source = {"url": m["source_url"], "type": m["source_type"], "verified_date": m["verified_date"],
                  "verify_status": m["verify_status"] or "미확인", "price_note": m["price_note"]}
    return {
        "id": m["id"], "restaurant_id": m["restaurant_id"], "restaurant_name": r["name"], "code": m["code"], "name": m["name"],
        "description": m["description"], "price": m["price"], "category": cat, "food_category": m["food_category"], "tags": tags,
        "allergens": allergens, "allergen_status": m["allergen_status"], "is_available": bool(m["is_available"]), "sold_out": bool(m["sold_out"]),
        "orderable": reason is None, "not_orderable_reason": reason, "allergy_check": allergy, "option_groups": _option_groups(conn, m["id"]),
        "nutrition": nutrition, "health_check": health, "image_url": m["image_path"], "image_is_example": bool(m["image_is_example"]),
        "source": source,
    }


# ---------------------------------------------------------------- 역할·대상
def require_browse(actor) -> None:
    """D28: 음식점 목록·검색은 일반·보호자(와 음식점·운영자·로그인 전) 화면만."""
    if actor is not None and actor.role not in BROWSE_ROLES:
        raise errors.forbidden("forbidden_role", "이 화면에서는 음식점 목록을 볼 수 없어요")


def resolve_ctx(conn, actor, for_user_id: int | None) -> SubjectContext:
    """로그인했으면 그 사람(또는 보호자가 연결된 구성원 대신 볼 때 for_user_id) 기준. 로그인 전이면 빈 기준."""
    if actor is None:
        if for_user_id is not None:
            raise errors.not_authenticated()
        return SubjectContext()
    uid = access.resolve_subject(conn, actor, for_user_id, "health", action="view", resource="menu_checks")
    return subject_context(conn, uid)


# ---------------------------------------------------------------- 기능
def categories(conn, actor) -> dict:
    require_browse(actor)
    cp = bool(runtime_settings.get(conn, "candidate_public"))
    counts: dict = {}
    for r in conn.execute("SELECT id, status, service_category FROM restaurants").fetchall():
        if not is_visible(conn, r, actor, candidate_public=cp):
            continue
        name = r["service_category"] or "기타"
        counts[name] = counts.get(name, 0) + 1
    order = {n: i for i, n in enumerate(SERVICE_CATEGORIES)}
    names = sorted(counts, key=lambda n: (order.get(n, len(order)), n))
    return {"categories": [{"name": n, "count": counts[n]} for n in names]}


def _sort_key(sort: str):
    big = 10 ** 12
    if sort == "delivery_fee":
        return lambda v: (v["delivery_fee"] is None, v["delivery_fee"] if v["delivery_fee"] is not None else big, v["name"], v["id"])
    if sort == "min_order":
        return lambda v: (v["min_order_amount"] is None, v["min_order_amount"] if v["min_order_amount"] is not None else big, v["name"], v["id"])
    if sort == "name":
        return lambda v: (v["name"], v["id"])
    # 기본: 주문 가능한 가게 → 제휴·데모지만 지금은 주문 불가 → 입점 준비 중(candidate 등) 순
    return lambda v: (0 if v["orderable"] else (2 if v["status"] in PRE_PARTNER else 1), v["name"], v["id"])


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_restaurants(conn, actor, *, q=None, category=None, orderable=None, status=None, delivery=None, pickup=None,
                     max_delivery_fee=None, max_min_order=None, favorites=None, sort="default", limit=None, before=None) -> dict:
    require_browse(actor)
    limit = page(limit)
    where, params = ["1=1"], []
    if q is not None and q.strip():
        like = _like(q.strip())
        where.append("(name LIKE ? ESCAPE '\\' OR coalesce(category,'') LIKE ? ESCAPE '\\' OR coalesce(service_category,'') LIKE ? ESCAPE '\\'"
                     " OR coalesce(description,'') LIKE ? ESCAPE '\\')")
        params += [like] * 4
    if category:
        if category == "기타":
            where.append("(service_category = ? OR service_category IS NULL)")
        else:
            where.append("service_category = ?")
        params.append(category)
    if status:
        where.append("status = ?")
        params.append(status)
    if delivery is True:
        where.append("delivery_available = 1")
    if pickup is True:
        where.append("takeout_available = 1")
    if max_delivery_fee is not None:
        where.append("delivery_fee IS NOT NULL AND delivery_fee <= ?")       # 모르는 배달비는 조건을 만족한다고 보지 않는다
        params.append(max_delivery_fee)
    if max_min_order is not None:
        where.append("min_order_amount IS NOT NULL AND min_order_amount <= ?")
        params.append(max_min_order)
    if favorites is True:
        if actor is None:
            raise errors.not_authenticated()
        where.append("id IN (SELECT restaurant_id FROM favorites WHERE user_id = ?)")
        params.append(actor.user_id)
    rows = conn.execute(f"SELECT * FROM restaurants WHERE {' AND '.join(where)}", params).fetchall()
    cp = bool(runtime_settings.get(conn, "candidate_public"))
    rows = [r for r in rows if is_visible(conn, r, actor, candidate_public=cp)]
    views = restaurant_views(conn, rows, viewer_user_id=actor.user_id if actor else None)
    if orderable is True:
        views = [v for v in views if v["orderable"]]
    elif orderable is False:
        views = [v for v in views if not v["orderable"]]
    views.sort(key=_sort_key(sort))
    if before is not None:
        idx = next((i for i, v in enumerate(views) if v["id"] == before), None)
        views = views[idx + 1:] if idx is not None else []
    return {"restaurants": views[:limit], "has_more": len(views) > limit}


def restaurant_detail(conn, actor, restaurant_id: int, for_user_id: int | None = None) -> dict:
    require_browse(actor)
    r = visible_restaurant(conn, restaurant_id, actor)
    ctx = resolve_ctx(conn, actor, for_user_id)
    fav = favorite_ids(conn, actor.user_id if actor else None)
    hours = hours_rows(conn, r["id"])
    view = restaurant_view(conn, r, full=True, rating=ratings(conn, [r["id"]]).get(r["id"]), is_favorite=r["id"] in fav, hours=hours)
    cats = conn.execute("SELECT id, name FROM menu_categories WHERE restaurant_id = ? ORDER BY sort_order, id", (r["id"],)).fetchall()
    names = {c["id"]: c["name"] for c in cats}
    state = (view["orderable"], view["not_orderable_reason"])
    menus = conn.execute(
        """SELECT m.* FROM menus m LEFT JOIN menu_categories c ON c.id = m.category_id
           WHERE m.restaurant_id = ? AND m.deleted_at IS NULL ORDER BY coalesce(c.sort_order, 1e9), m.sort_order, m.id""", (r["id"],)).fetchall()
    return {"restaurant": view, "menu_categories": [{"id": c["id"], "name": c["name"]} for c in cats],
            "menus": [menu_view(conn, m, ctx=ctx, restaurant_row=r, restaurant_state=state, category_names=names) for m in menus]}


def menu_detail(conn, actor, menu_id: int, for_user_id: int | None = None) -> dict:
    if actor is not None and actor.role not in MENU_ROLES:
        raise errors.forbidden("forbidden_role", "이 계정으로는 메뉴를 볼 수 없어요")
    m = get_menu_row(conn, menu_id)
    if not m:
        raise errors.not_found("메뉴를 찾을 수 없어요")
    r = get_restaurant_row(conn, m["restaurant_id"])
    if not r or not is_visible(conn, r, actor):
        raise errors.not_found("메뉴를 찾을 수 없어요")
    if actor is not None and actor.role == "child":
        if for_user_id not in (None, actor.user_id):
            raise errors.not_found("메뉴를 찾을 수 없어요")
        ctx = subject_context(conn, actor.user_id)
        if m["id"] not in ctx.child_menu_ids:          # 아이는 보호자가 허용한 음식만 본다(아동 UX)
            raise errors.not_found("메뉴를 찾을 수 없어요")
    else:
        ctx = resolve_ctx(conn, actor, for_user_id)
    return {"menu": menu_view(conn, m, ctx=ctx, restaurant_row=r),
            "restaurant": {"id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo",
                           "status_label": STATUS_LABELS.get(r["status"], r["status"])}}


def search(conn, actor, *, q=None, price_min=None, price_max=None, category=None, orderable=None, limit=None) -> dict:
    if actor.role not in ("general", "guardian"):
        raise errors.forbidden("forbidden_role", "이 화면에서는 검색을 쓸 수 없어요")
    q = (q or "").strip()
    if len(q) < 1:
        raise errors.bad_request("query_too_short", "찾을 말을 한 글자 이상 넣어 주세요", fields={"q": "한 글자 이상 넣어 주세요"})
    if len(q) > 50:
        raise errors.bad_request(fields={"q": "50자 안으로 넣어 주세요"})
    if price_min is not None and price_max is not None and price_min > price_max:
        raise errors.bad_request(fields={"price_min": "최저 가격이 최고 가격보다 커요"})
    limit = page(limit)
    like = _like(q)
    cp = bool(runtime_settings.get(conn, "candidate_public"))
    rest_rows = {r["id"]: r for r in conn.execute("SELECT * FROM restaurants").fetchall() if is_visible(conn, r, actor, candidate_public=cp)}
    if category:
        rest_rows = {k: r for k, r in rest_rows.items() if (r["service_category"] or "기타") == category}
    now_kst = clock.kst()
    state = {rid: restaurant_orderable(conn, r, now_kst=now_kst) for rid, r in rest_rows.items()}

    # 음식점: 이름·업종·분류가 맞는 곳
    hits = [r for r in rest_rows.values()
            if any(q.lower() in (r[k] or "").lower() for k in ("name", "category", "service_category", "description"))]
    rviews = restaurant_views(conn, hits, viewer_user_id=actor.user_id)
    if orderable is True:
        rviews = [v for v in rviews if v["orderable"]]
    rviews.sort(key=_sort_key("default"))

    # 메뉴: 이름·설명·음식 종류·메뉴 분류가 맞는 것
    where, params = ["m.deleted_at IS NULL",
                     "(m.name LIKE ? ESCAPE '\\' OR coalesce(m.description,'') LIKE ? ESCAPE '\\' OR coalesce(m.food_category,'') LIKE ? ESCAPE '\\'"
                     " OR coalesce(c.name,'') LIKE ? ESCAPE '\\')"], [like] * 4
    if price_min is not None:
        where.append("m.price IS NOT NULL AND m.price >= ?")
        params.append(price_min)
    if price_max is not None:
        where.append("m.price IS NOT NULL AND m.price <= ?")
        params.append(price_max)
    mrows = [m for m in conn.execute(
        f"SELECT m.* FROM menus m LEFT JOIN menu_categories c ON c.id = m.category_id WHERE {' AND '.join(where)} ORDER BY m.restaurant_id, m.sort_order, m.id",
        params).fetchall() if m["restaurant_id"] in rest_rows]
    ctx = subject_context(conn, actor.user_id)
    mviews = [menu_view(conn, m, ctx=ctx, restaurant_row=rest_rows[m["restaurant_id"]], restaurant_state=state[m["restaurant_id"]])
              for m in mrows]
    if orderable is True:
        mviews = [v for v in mviews if v["orderable"]]
    rank = {rid: (0 if s[0] else (2 if rest_rows[rid]["status"] in PRE_PARTNER else 1)) for rid, s in state.items()}
    mviews.sort(key=lambda v: (0 if v["orderable"] else 1, rank[v["restaurant_id"]], v["name"], v["id"]))
    return {"restaurants": rviews[:limit], "menus": mviews[:limit]}


def health_conditions(conn) -> dict:
    rows = conn.execute("SELECT * FROM health_conditions ORDER BY sort_order, id").fetchall()
    return {"conditions": [{"id": r["id"], "label": r["label"], "note": r["note"], "limits": _j(r["limits_json"], {}),
                            "require_tags": _j(r["require_tags_json"], []), "basis": r["basis"], "sources": _j(r["sources_json"], [])}
                           for r in rows],
            "disclaimer": HEALTH_DISCLAIMER, "is_medical_standard": False}
