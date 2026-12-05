"""장바구니(계약 11.1)와 주문 전 검사(FR-033). 소유: backend-engineer (T022).

- 장바구니는 담는 사람(user_id) × 받는 사람(for_user_id) 마다 1개, 한 번에 한 음식점.
- 금액은 화면이 보내지 않는다. 메뉴 id·수량·옵션 id 만 받고 금액은 여기서(domain.money) 계산한다.
- `evaluate()` 가 장바구니 하나를 검사해 줄·금액·문제 목록을 만든다. 주문 만들기(services.orders)와
  아동 요청(services.child_requests)도 같은 함수로 다시 검사한다(서버가 최종 판단).
- 한도·승인·결제는 payment-engineer 의 접점 함수(계약 3.1)를 `payment_modules()` 로 부른다.
"""
from __future__ import annotations

import inspect
import json
import logging
from dataclasses import dataclass, field

from ..core import access, clock, errors
from ..core.db import tx
from ..domain import money, safety
from ..domain import order_state as S

log = logging.getLogger("bapmajung.cart")

ORDERABLE_STATUSES = ("partner", "demo")
RESTAURANT_STATUS_LABELS = {"candidate": "입점 준비 중", "contacted": "입점 준비 중", "onboarding": "입점 준비 중",
                            "partner": "제휴 가게", "demo": "데모 가게"}
EXCLUDED_PROFILE_STATUSES = ("retracted", "superseded")
MAX_QTY = 20
MAX_NOTE = 200

# 문제 코드 → 화면에 그대로 보여도 되는 문구
MESSAGES = {
    "cart_empty": "담긴 음식이 없어요",
    "restaurant_not_orderable": "지금은 이 가게에서 주문할 수 없어요(입점 준비 중이거나 잠시 쉬는 중이에요)",
    "restaurant_closed": "가게 영업 시간이 아니에요",
    "menu_unavailable": "지금 팔지 않는 메뉴예요",
    "sold_out": "오늘은 다 팔린 메뉴예요",
    "price_unknown": "가격을 확인하지 못한 메뉴라 주문할 수 없어요",
    "option_invalid": "고른 선택 사항을 다시 확인해 주세요",
    "below_minimum": "최소 주문 금액보다 적어요",
    "address_required": "받을 주소를 골라 주세요",
    "out_of_service_area": "서비스 준비 지역이에요. 아직 배달이 안 돼요",
    "delivery_unavailable": "이 가게는 배달을 하지 않아요",
    "pickup_unavailable": "이 가게는 포장 주문을 받지 않아요",
    "allergy_blocked": "알레르기 재료가 들어 있어 주문할 수 없어요",
    "allergy_unknown": "알레르기 정보가 확인되지 않은 메뉴예요",
    "health_blocked": "건강 조건에 맞지 않는 메뉴예요(의학적 기준은 아니에요)",
    "order_in_progress": "진행 중인 주문이 있어요. 끝난 뒤에 다시 주문해 주세요",
    "coupon_not_applicable": "이 쿠폰은 지금 장바구니에 쓸 수 없어요",
    "amount_invalid": "결제할 금액이 0원이라 주문할 수 없어요",
    # 한도·규칙(계약 3.1)
    "no_payer": "결제할 보호자 연결이 아직 안 됐어요",
    "payment_paused": "보호자가 결제를 잠시 멈춰 두었어요",
    "payment_revoked": "보호자의 결제 권한이 해제되어 있어요",
    "outside_allowed_hours": "지금은 주문할 수 있는 시간이 아니에요",
    "restaurant_not_allowed": "보호자가 허용한 가게가 아니에요",
    "menu_not_allowed": "보호자가 허용한 메뉴가 아니에요",
    "child_menu_not_set": "보호자가 아직 음식을 골라 주지 않았어요",
    "limit_per_order_exceeded": "한 번에 주문할 수 있는 금액을 넘었어요",
    "limit_daily_exceeded": "오늘 주문할 수 있는 금액을 넘었어요",
    "limit_weekly_exceeded": "이번 주 주문할 수 있는 금액을 넘었어요",
    "limit_monthly_exceeded": "이번 달 주문할 수 있는 금액을 넘었어요",
    "re_request_too_soon": "조금 뒤에 다시 요청해 주세요",
}


def problem(code: str, item_id: int | None = None, **extra) -> dict:
    p = {"code": code, "message": MESSAGES.get(code, "주문할 수 없는 상태예요")}
    if item_id is not None:
        p["item_id"] = item_id
    p.update(extra)
    return p


def raise_problem(p: dict, status: int = 409):
    extra = {k: v for k, v in p.items() if k not in ("code", "message")}
    raise errors.ApiError(status, p["code"], p["message"], extra=extra or None)


# ---------------------------------------------------------------- 결제 쪽 접점(계약 3.1)
def payment_modules():
    """(limits, approvals, payments) 모듈. payment-engineer 가 아직 만들지 않았으면 None.
    테스트는 이 함수를 바꿔 끼워 결제 쪽 상태를 흉내 낸다."""
    try:
        from . import approvals, limits, payments  # noqa: F401
    except ImportError:
        return None
    return limits, approvals, payments


def require_payment_modules():
    mods = payment_modules()
    if mods is None:
        raise errors.ApiError(503, "payment_unavailable", "지금은 주문을 받을 수 없어요. 잠시 뒤에 다시 해 주세요")
    return mods


def _accepts_menu_qty(fn) -> bool:
    """계약 3.1 의 preview 는 menu_qty 를 모를 수 있다(테스트 대역 등). 받는 경우에만 넘긴다."""
    try:
        return "menu_qty" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def limit_preview(conn, *, user_id: int, placed_by_user_id: int, restaurant_id: int, menu_ids, total_amount: int,
                  menu_qty: dict | None = None) -> dict | None:
    """limits.preview 를 부르고 화면용 LimitPreview 모양으로 바꾼다. 결제 쪽이 없거나 실패하면 None(주문 때 다시 검사한다).
    menu_qty = {menu_id: 수량}(D34 같은 메뉴 개수). 없으면 메뉴마다 1개로 본다."""
    mods = payment_modules()
    if mods is None:
        return None
    try:
        kw = {"menu_qty": menu_qty} if (menu_qty and _accepts_menu_qty(mods[0].preview)) else {}
        p = mods[0].preview(conn, user_id=user_id, placed_by_user_id=placed_by_user_id, restaurant_id=restaurant_id,
                            menu_ids=list(menu_ids), total_amount=total_amount, **kw)
    except Exception:            # preview 는 던지지 않는 약속(계약 3.1). 어겨도 장바구니 화면은 보여 준다
        log.exception("limits.preview 실패")
        return None
    if p is None:
        return None
    return {"allowed": bool(p.allowed), "block_code": p.block_code, "requires_approval": bool(p.requires_approval),
            "approval_reasons": list(p.approval_reasons or ()), "payment_mode": p.payment_mode, "remaining": p.remaining}


def allowed_menu_ids(conn, user_id: int, restaurant_id: int | None = None):
    """limits.allowed_menu_ids. 결제 쪽이 없으면 'unavailable'(호출한 쪽이 판단)."""
    mods = payment_modules()
    if mods is None:
        return "unavailable"
    try:
        return mods[0].allowed_menu_ids(conn, user_id, restaurant_id)
    except Exception:
        log.exception("limits.allowed_menu_ids 실패")
        return "unavailable"


def member_allowed_menu_ids(conn, user_id: int, role: str, restaurant_id: int | None = None):
    """받는 사람이 고를 수 있는 메뉴 id 집합(D30·D31·D35). 제한 없음은 None, 결제 쪽이 없으면 'unavailable'.
    아이는 limits.allowed_menu_ids 가 모드와 상관없이 (고른 메뉴 − 빼는 메뉴)를 준다(고른 것이 없으면 빈 집합).
    결제 쪽이 없을 때도 아이는 같은 표를 직접 읽어 좁힌다(아이에게 '제한 없음'이 되지 않게)."""
    allowed = allowed_menu_ids(conn, user_id, restaurant_id)
    if role != "child" or allowed not in (None, "unavailable"):
        return allowed
    sql = "SELECT a.menu_id FROM limit_allowed_menus a JOIN menus m ON m.id = a.menu_id WHERE a.member_user_id = ?"
    params: list = [user_id]
    if restaurant_id is not None:
        sql += " AND m.restaurant_id = ?"
        params.append(restaurant_id)
    excluded = {r[0] for r in conn.execute("SELECT menu_id FROM limit_excluded_menus WHERE member_user_id = ?", (user_id,))}
    return {r[0] for r in conn.execute(sql, params)} - excluded


def child_menu_block(conn, user_id: int, menu_ids) -> str | None:
    """D35 아이 메뉴 검사: 고른 메뉴가 하나도 없으면 child_menu_not_set, 고른 메뉴 밖이면 menu_not_allowed, 괜찮으면 None."""
    allowed = member_allowed_menu_ids(conn, user_id, "child")
    if not allowed:
        return "child_menu_not_set"
    return None if set(menu_ids) <= allowed else "menu_not_allowed"


def _menus_mode(conn, user_id: int) -> str:
    r = conn.execute("SELECT menus_mode FROM spending_limits WHERE member_user_id = ?", (user_id,)).fetchone()
    return r[0] if r else "all"


# ---------------------------------------------------------------- 받는 사람(subject)
@dataclass
class Subject:
    user_id: int
    role: str
    display_name: str
    child_age_band: str | None
    allergies: list = field(default_factory=list)
    conditions: list = field(default_factory=list)

    @property
    def strict_allergy(self) -> bool:
        """알레르기 정보 없는 메뉴를 막아야 하는 사람(계약 11.2: 알레르기가 등록된 어르신·아동, 아동은 항상)."""
        return self.role == "child" or (self.role == "senior" and bool(self.allergies))


def _profile_keys(conn, user_id: int, kind: str) -> list[str]:
    now = clock.now_iso()
    rows = conn.execute(
        f"""SELECT key, value_json FROM profile_items WHERE user_id = ? AND kind = ? AND deleted_at IS NULL
            AND confirm_status NOT IN ({','.join('?' * len(EXCLUDED_PROFILE_STATUSES))})
            AND (expires_at IS NULL OR expires_at > ?) ORDER BY id""",
        (user_id, kind, *EXCLUDED_PROFILE_STATUSES, now)).fetchall()
    out = []
    for r in rows:
        if r["value_json"] == "false" or not r["key"]:
            continue
        if r["key"] not in out:
            out.append(r["key"])
    return out


def load_subject(conn, user_id: int) -> Subject:
    u = conn.execute("SELECT id, role, display_name, child_age_band, status FROM users WHERE id = ?", (user_id,)).fetchone()
    if not u or u["status"] != "active":
        raise errors.not_found()
    # 막는 쪽은 바로(확인 대기 중인 알레르기도 막는 데 쓴다 — 계약 16절)
    return Subject(u["id"], u["role"], u["display_name"], u["child_age_band"],
                   _profile_keys(conn, user_id, "allergy"), _profile_keys(conn, user_id, "health_condition"))


def resolve_for(conn, actor, for_user_id: int | None, *, log_access: bool = False, action: str = "update") -> int:
    """장바구니·주문의 받는 사람. 없으면 본인. 다른 사람이면 연결이 active 인 보호자만(아니면 404/403).
    action 은 접근 기록 분류(view|update|delete|export)."""
    if for_user_id is None or for_user_id == actor.user_id:
        return actor.user_id
    if actor.role != "guardian":
        raise errors.not_found()
    access.require_view(conn, actor, for_user_id, "orders", action=action, resource="cart", log=log_access)
    return for_user_id


# ---------------------------------------------------------------- 음식점·메뉴 판정
def _mins(t: str | None) -> int | None:
    if not t:
        return None
    try:
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def is_open_now(conn, restaurant_id: int, kst_dt=None) -> bool | None:
    """요일별 영업시간(한국 시간)으로 지금 영업 중인지. 영업시간 줄이 하나도 없으면 None(확인 못 함)."""
    rows = conn.execute("SELECT * FROM restaurant_hours WHERE restaurant_id = ?", (restaurant_id,)).fetchall()
    if not rows:
        return None
    by_wd = {r["weekday"]: r for r in rows}
    k = kst_dt or clock.kst()
    wd, cur = k.weekday(), k.hour * 60 + k.minute

    def inside_break(r) -> bool:
        bs, be = _mins(r["break_start"]), _mins(r["break_end"])
        return bs is not None and be is not None and bs <= cur < be

    r = by_wd.get(wd)
    if r is not None and not r["closed"]:
        o, c = _mins(r["open_time"]), _mins(r["close_time"])
        if o is not None and c is not None:
            inside = (o <= cur < c) if c > o else (cur >= o)
            if inside and not inside_break(r):
                return True
    p = by_wd.get((wd - 1) % 7)            # 어제 문을 열어 오늘 새벽까지 하는 경우
    if p is not None and not p["closed"]:
        o, c = _mins(p["open_time"]), _mins(p["close_time"])
        if o is not None and c is not None and c <= o and cur < c:
            return True
    return False


def restaurant_state(conn, r) -> tuple[bool, str | None, bool | None]:
    """(주문 가능, 못 하는 이유, 영업 중). 이유: not_partner / not_approved / paused / closed / hours_unknown."""
    open_now = is_open_now(conn, r["id"])
    if r["status"] not in ORDERABLE_STATUSES:
        return False, "not_partner", open_now
    if not r["admin_approved"]:
        return False, "not_approved", open_now
    if r["open_state"] == "paused":
        return False, "paused", open_now
    if r["open_state"] == "closed_today":
        return False, "closed", False
    if open_now is None:
        return False, "hours_unknown", None
    if not open_now:
        return False, "closed", False
    return True, None, True


def restaurant_problem_code(reason: str | None) -> str | None:
    if reason is None:
        return None
    return "restaurant_closed" if reason in ("closed", "hours_unknown") else "restaurant_not_orderable"


def restaurant_brief(conn, r, viewer_user_id: int | None = None) -> dict:
    """Restaurant(목록용 짧은 모양, 계약 2절). 평점은 리뷰 담당 API 에서 본다(여기서는 넣지 않는다)."""
    orderable, reason, open_now = restaurant_state(conn, r)
    fav = False
    if viewer_user_id:
        fav = conn.execute("SELECT 1 FROM favorites WHERE user_id = ? AND restaurant_id = ?", (viewer_user_id, r["id"])).fetchone() is not None

    def b(v):
        return None if v is None else bool(v)
    return {"id": r["id"], "name": r["name"], "status": r["status"], "status_label": RESTAURANT_STATUS_LABELS.get(r["status"], r["status"]),
            "is_demo": r["status"] == "demo", "category": r["category"], "service_category": r["service_category"],
            "road_address": r["road_address"], "orderable": orderable, "not_orderable_reason": reason, "open_now": open_now,
            "hours_text": r["hours_text"], "delivery_available": b(r["delivery_available"]), "takeout_available": b(r["takeout_available"]),
            "min_order_amount": r["min_order_amount"], "delivery_fee": r["delivery_fee"], "prep_minutes_default": r["prep_minutes_default"],
            "demo_auto_progress": bool(r["demo_auto_progress"]), "image_url": r["image_path"], "image_is_example": bool(r["image_is_example"]),
            "is_favorite": fav}


def health_check(conn, menu, condition_ids: list) -> dict:
    """건강 조건(health_conditions 표) 기준 판정. 의학적 기준이 아니다. result: ok|over|unknown|missing_tag."""
    items = []
    if not condition_ids:
        return {"ok": True, "items": items}
    nut = conn.execute("SELECT * FROM menu_nutrition WHERE menu_id = ?", (menu["id"],)).fetchone()
    tags = json.loads(menu["tags_json"] or "[]")
    for cid in condition_ids:
        c = conn.execute("SELECT * FROM health_conditions WHERE id = ?", (cid,)).fetchone()
        if not c:
            continue
        for key, lim in json.loads(c["limits_json"] or "{}").items():
            v = nut[key] if nut is not None and key in nut.keys() else None
            res = "unknown" if v is None else "ok"
            if v is not None and ((lim.get("max") is not None and v > lim["max"]) or (lim.get("min") is not None and v < lim["min"])):
                res = "over"
            items.append({"condition_id": cid, "key": key, "value": v, "limit": lim, "result": res})
        for t in json.loads(c["require_tags_json"] or "[]"):
            items.append({"condition_id": cid, "key": t, "value": t if t in tags else None, "limit": t,
                          "result": "ok" if t in tags else "missing_tag"})
    return {"ok": all(i["result"] == "ok" for i in items), "items": items}


def menu_check(conn, menu, restaurant, subj: Subject) -> dict:
    """메뉴 하나를 받는 사람 기준으로 판정. {code(막는 문제 또는 None), warning(None|'allergy_unknown'), allergy_check, health}.
    판정 순서: 가게 → 판매 → 품절 → 가격 → 알레르기 → 건강."""
    orderable, reason, _ = restaurant_state(conn, restaurant)
    allergens = None if menu["allergens_json"] is None else json.loads(menu["allergens_json"])
    ac = safety.allergy_check(allergens, subj.allergies)
    hc = health_check(conn, menu, subj.conditions)
    out = {"code": None, "warning": None, "allergy_check": ac, "health": hc}
    if not orderable:
        out["code"] = restaurant_problem_code(reason)
    elif menu["deleted_at"] or not menu["is_available"]:
        out["code"] = "menu_unavailable"
    elif menu["sold_out"]:
        out["code"] = "sold_out"
    elif menu["price"] is None:
        out["code"] = "price_unknown"
    elif ac["result"] == "blocked":
        out["code"] = "allergy_blocked"
    elif ac["result"] == "unknown" and (subj.allergies or subj.role == "child"):
        if subj.strict_allergy:
            out["code"] = "allergy_unknown"
        else:
            out["warning"] = "allergy_unknown"     # 일반·보호자 본인: 경고를 보고 acknowledge 하면 주문 가능
    elif any(i["result"] == "over" for i in hc["items"]):
        # 수치가 기준을 넘는 것만 막는다(수치 모름·태그 없음은 추천 단계에서 거른다 — 전달 요약 참고)
        out["code"] = "health_blocked"
    return out


# ---------------------------------------------------------------- 옵션
def option_groups(conn, menu_id: int) -> list[dict]:
    groups = conn.execute("SELECT * FROM menu_option_groups WHERE menu_id = ? ORDER BY sort_order, id", (menu_id,)).fetchall()
    out = []
    for g in groups:
        opts = conn.execute("SELECT * FROM menu_options WHERE group_id = ? ORDER BY sort_order, id", (g["id"],)).fetchall()
        out.append({"id": g["id"], "name": g["name"], "min_select": g["min_select"], "max_select": g["max_select"],
                    "options": [{"id": o["id"], "name": o["name"], "price_delta": o["price_delta"], "is_available": bool(o["is_available"])}
                                for o in opts]})
    return out


def default_option_ids(conn, menu_id: int) -> list[int]:
    """옵션 기본값: 꼭 골라야 하는 묶음마다 앞에서부터 판매 중인 옵션을 min_select 개."""
    ids = []
    for g in option_groups(conn, menu_id):
        avail = [o["id"] for o in g["options"] if o["is_available"]]
        ids += avail[: g["min_select"]]
    return sorted(ids)


def resolve_options(conn, menu_id: int, option_ids) -> tuple[list[dict] | None, int]:
    """고른 옵션이 맞는지 검사. 맞으면 ([{group, name, price_delta}], 1개당 옵션 금액), 틀리면 (None, 0)."""
    groups = option_groups(conn, menu_id)
    by_id = {o["id"]: (g, o) for g in groups for o in g["options"]}
    chosen = list(option_ids or [])
    if len(set(chosen)) != len(chosen):
        return None, 0
    picked, amount = [], 0
    for oid in chosen:
        if oid not in by_id or not by_id[oid][1]["is_available"]:
            return None, 0
    for g in groups:
        n = sum(1 for oid in chosen if by_id[oid][0]["id"] == g["id"])
        if n < g["min_select"] or n > g["max_select"]:
            return None, 0
    for oid in chosen:
        g, o = by_id[oid]
        picked.append({"group": g["name"], "name": o["name"], "price_delta": o["price_delta"]})
        amount += o["price_delta"]
    return picked, amount


# ---------------------------------------------------------------- 검사(장바구니·주문 공통)
@dataclass
class Spec:
    """검사할 주문 내용. 장바구니 표에서 읽거나(아동 요청은) 바로 만든다."""
    user_id: int                     # 담는 사람(=주문 넣는 사람)
    for_user_id: int                 # 받는 사람
    restaurant_id: int | None
    fulfillment: str = "delivery"
    address_id: int | None = None
    user_coupon_id: int | None = None
    request_note: str | None = None
    items: list = field(default_factory=list)      # [{"id"?, "menu_id", "quantity", "option_ids"}]
    cart_id: int | None = None


def default_address(conn, user_id: int):
    return conn.execute("SELECT * FROM addresses WHERE user_id = ? AND deleted_at IS NULL ORDER BY is_default DESC, id DESC LIMIT 1",
                        (user_id,)).fetchone()


def address_dict(a) -> dict | None:
    if a is None:
        return None
    return {"id": a["id"], "user_id": a["user_id"], "label": a["label"], "sigungu": a["sigungu"], "dong": a["dong"], "detail": a["detail"],
            "entrance_note": a["entrance_note"], "in_service_area": a["service_area_id"] is not None, "is_default": bool(a["is_default"]),
            "is_demo": bool(a["is_demo"]), "created_at": a["created_at"]}


def address_text(a) -> str | None:
    if a is None:
        return None
    return " ".join(x for x in (a["sigungu"], a["dong"], a["detail"]) if x)


def coupon_row(conn, user_coupon_id: int | None, holder_user_id: int):
    if user_coupon_id is None:
        return None
    return conn.execute(
        """SELECT uc.id AS uc_id, uc.status AS uc_status, uc.user_id, c.* FROM user_coupons uc JOIN coupons c ON c.id = uc.coupon_id
           WHERE uc.id = ? AND uc.user_id = ?""", (user_coupon_id, holder_user_id)).fetchone()


def coupon_usable(c, restaurant_id: int | None, items_amount: int) -> bool:
    if c is None or c["uc_status"] != "available" or not c["active"]:
        return False
    now = clock.now_iso()
    if (c["starts_at"] and c["starts_at"] > now) or (c["ends_at"] and c["ends_at"] <= now):
        return False
    if c["restaurant_id"] is not None and c["restaurant_id"] != restaurant_id:
        return False
    return items_amount >= int(c["min_order_amount"] or 0)


def coupon_dict(c) -> dict | None:
    if c is None:
        return None
    status = c["uc_status"]
    if status == "available" and (not c["active"] or (c["ends_at"] and c["ends_at"] <= clock.now_iso())):
        status = "expired"
    return {"id": c["uc_id"], "name": c["name"], "kind": c["kind"], "value": c["value"], "max_discount": c["max_discount"],
            "min_order_amount": c["min_order_amount"], "restaurant_id": c["restaurant_id"], "ends_at": c["ends_at"],
            "status": status, "is_demo": bool(c["is_demo"])}


def has_active_order(conn, user_id: int) -> bool:
    return conn.execute(f"SELECT 1 FROM orders WHERE user_id = ? AND status IN ({','.join('?' * len(S.IN_PROGRESS))}) LIMIT 1",
                        (user_id, *S.IN_PROGRESS)).fetchone() is not None


@dataclass
class Evaluation:
    spec: Spec
    subject: Subject
    restaurant: object = None
    address: object = None
    coupon: object = None
    lines: list = field(default_factory=list)       # 금액 계산·주문 줄에 쓰는 값(가격을 아는 줄만)
    items: list = field(default_factory=list)       # CartItem(화면용)
    amounts: dict = field(default_factory=lambda: {"items_amount": 0, "delivery_fee": 0, "discount_amount": 0, "total_amount": 0})
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    limit: dict | None = None

    @property
    def can_order(self) -> bool:
        return not self.problems

    @property
    def menu_ids(self) -> tuple:
        return tuple(l["menu_id"] for l in self.lines)

    @property
    def menu_qty(self) -> dict:
        """{menu_id: 수량 합}(옵션이 달라 줄이 나뉘어도 같은 메뉴면 더한다, D34)."""
        out: dict = {}
        for l in self.lines:
            out[l["menu_id"]] = out.get(l["menu_id"], 0) + int(l["quantity"])
        return out


def evaluate(conn, spec: Spec, *, with_preview: bool = True) -> Evaluation:
    subj = load_subject(conn, spec.for_user_id)
    ev = Evaluation(spec=spec, subject=subj)
    if spec.restaurant_id is not None:
        ev.restaurant = conn.execute("SELECT * FROM restaurants WHERE id = ?", (spec.restaurant_id,)).fetchone()
    if not spec.items or ev.restaurant is None:
        ev.problems.append(problem("cart_empty"))
    else:
        orderable, reason, _ = restaurant_state(conn, ev.restaurant)
        if not orderable:
            ev.problems.append(problem(restaurant_problem_code(reason)))
    for it in spec.items:
        m = conn.execute("SELECT * FROM menus WHERE id = ?", (it["menu_id"],)).fetchone()
        if m is None:
            continue
        chk = menu_check(conn, m, ev.restaurant, subj) if ev.restaurant is not None else {"code": "menu_unavailable", "warning": None,
                                                                                          "allergy_check": None}
        picked, opt_amount = resolve_options(conn, m["id"], it.get("option_ids") or [])
        code_item = chk["code"]
        if picked is None and code_item is None:
            code_item = "option_invalid"
        line_amount = None
        if m["price"] is not None and picked is not None:
            line_amount = money.line_amount(m["price"], opt_amount, it["quantity"])
            ev.lines.append({"menu_id": m["id"], "menu_name": m["name"], "food_category": m["food_category"], "unit_price": m["price"],
                             "options_amount": opt_amount, "quantity": it["quantity"], "options": picked, "line_amount": line_amount})
        ev.items.append({"id": it.get("id"), "menu_id": m["id"], "name": m["name"], "quantity": it["quantity"], "unit_price": m["price"],
                         "options": picked or [], "options_amount": opt_amount, "line_amount": line_amount,
                         "orderable": code_item is None, "not_orderable_reason": code_item, "allergy_check": chk["allergy_check"],
                         "image_url": m["image_path"], "image_is_example": bool(m["image_is_example"])})
        if code_item and code_item not in ("restaurant_not_orderable", "restaurant_closed"):
            ev.problems.append(problem(code_item, it.get("id")))
        if chk["warning"]:
            ev.warnings.append(problem(chk["warning"], it.get("id")))
    if ev.restaurant is None:
        return ev
    r = ev.restaurant
    # 받는 방법·주소
    if spec.fulfillment == "delivery":
        if r["delivery_available"] != 1:
            ev.problems.append(problem("delivery_unavailable"))
        a = None
        if spec.address_id is not None:
            a = conn.execute("SELECT * FROM addresses WHERE id = ? AND user_id = ? AND deleted_at IS NULL",
                             (spec.address_id, spec.for_user_id)).fetchone()
        if a is None:
            a = default_address(conn, spec.for_user_id)
        ev.address = a
        if a is None:
            ev.problems.append(problem("address_required"))
        elif a["service_area_id"] is None:
            ev.problems.append(problem("out_of_service_area"))
    elif r["takeout_available"] != 1:
        ev.problems.append(problem("pickup_unavailable"))
    # 금액
    ev.coupon = coupon_row(conn, spec.user_coupon_id, spec.user_id)
    items_amt = money.items_amount(ev.lines) if ev.lines else 0
    coupon_ok = coupon_usable(ev.coupon, r["id"], items_amt)
    if ev.coupon is not None and not coupon_ok:
        ev.problems.append(problem("coupon_not_applicable"))
    if ev.lines:
        cdict = ({"kind": ev.coupon["kind"], "value": ev.coupon["value"], "max_discount": ev.coupon["max_discount"],
                  "min_order_amount": ev.coupon["min_order_amount"]} if coupon_ok else None)
        ev.amounts = money.totals(ev.lines, fulfillment=spec.fulfillment, restaurant_fee=r["delivery_fee"], coupon=cdict)
        if not money.meets_minimum(ev.amounts["items_amount"], r["min_order_amount"]):
            ev.problems.append(problem("below_minimum", shortfall=int(r["min_order_amount"] or 0) - ev.amounts["items_amount"]))
        if ev.amounts["total_amount"] <= 0:
            ev.problems.append(problem("amount_invalid"))
    # 아이는 보호자가 고른 메뉴만(D30·D35, menus_mode 와 상관없이). 결제 쪽 한도 검사와 별개로 여기서도 막는다
    if subj.role == "child" and spec.items:
        code = child_menu_block(conn, subj.user_id, [it["menu_id"] for it in spec.items])
        if code:
            ev.problems.append(problem(code))
    # 어르신·아동은 진행 중 주문이 있으면 새 주문 불가(기존 규칙 D5)
    if subj.role in ("senior", "child") and has_active_order(conn, subj.user_id):
        ev.problems.append(problem("order_in_progress"))
    if with_preview and ev.lines and ev.amounts["total_amount"] > 0:
        ev.limit = limit_preview(conn, user_id=subj.user_id, placed_by_user_id=spec.user_id, restaurant_id=r["id"],
                                 menu_ids=ev.menu_ids, total_amount=ev.amounts["total_amount"], menu_qty=ev.menu_qty)
        if ev.limit and not ev.limit["allowed"] and ev.limit.get("block_code"):
            ev.problems.append(problem(ev.limit["block_code"]))
    return ev


# ---------------------------------------------------------------- 장바구니 표
def _cart_row(conn, user_id: int, for_user_id: int, create: bool = False):
    c = conn.execute("SELECT * FROM carts WHERE user_id = ? AND for_user_id = ?", (user_id, for_user_id)).fetchone()
    if c is None and create:
        conn.execute("INSERT INTO carts(user_id, for_user_id, updated_at) VALUES (?,?,?)", (user_id, for_user_id, clock.now_iso()))
        c = conn.execute("SELECT * FROM carts WHERE user_id = ? AND for_user_id = ?", (user_id, for_user_id)).fetchone()
    return c


def spec_of(conn, user_id: int, for_user_id: int) -> Spec:
    c = _cart_row(conn, user_id, for_user_id)
    if c is None:
        return Spec(user_id=user_id, for_user_id=for_user_id, restaurant_id=None)
    items = [{"id": r["id"], "menu_id": r["menu_id"], "quantity": r["quantity"], "option_ids": json.loads(r["options_json"])}
             for r in conn.execute("SELECT * FROM cart_items WHERE cart_id = ? ORDER BY id", (c["id"],))]
    return Spec(user_id=user_id, for_user_id=for_user_id, restaurant_id=c["restaurant_id"] if items else None,
                fulfillment=c["fulfillment"], address_id=c["address_id"], user_coupon_id=c["user_coupon_id"],
                request_note=c["request_note"], items=items, cart_id=c["id"])


def cart_dict(conn, ev: Evaluation, viewer) -> dict:
    out = {"id": ev.spec.cart_id, "for_user_id": ev.spec.for_user_id,
           "restaurant": restaurant_brief(conn, ev.restaurant, viewer.user_id) if ev.restaurant is not None and ev.spec.items else None,
           "fulfillment": ev.spec.fulfillment, "address": address_dict(ev.address), "request_note": ev.spec.request_note,
           "items": ev.items, "amounts": ev.amounts, "coupon": coupon_dict(ev.coupon),
           "checks": {"can_order": ev.can_order, "problems": ev.problems, "warnings": ev.warnings},
           "limit": None, "is_test": True}
    if ev.limit is not None:
        lim = dict(ev.limit)
        if viewer.role == "child":            # 아이에게는 남은 한도·결제수단을 보이지 않는다(T-10)
            lim.pop("remaining", None)
            lim.pop("payment_mode", None)
        out["limit"] = lim
    if viewer.role == "child":
        out["coupon"] = None
    return out


def view(conn, actor, for_user_id: int | None) -> dict:
    subj = resolve_for(conn, actor, for_user_id)
    return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj)), actor)


def _touch(conn, cart_id: int, **sets) -> None:
    cols = ["updated_at = ?"] + [f"{k} = ?" for k in sets]
    conn.execute(f"UPDATE carts SET {', '.join(cols)} WHERE id = ?", [clock.now_iso(), *sets.values(), cart_id])


def _clear_items(conn, cart_id: int) -> None:
    conn.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart_id,))
    _touch(conn, cart_id, restaurant_id=None, user_coupon_id=None)


def _strict_menu(conn, menu_id: int, subj: Subject, *, check_allowlist: bool) -> tuple:
    """담기 전에 메뉴를 검사한다. 막히면 409(계약 11.1 의 코드). (menu, restaurant) 를 돌려준다."""
    m = conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone()
    if m is None or m["deleted_at"]:
        raise errors.not_found("메뉴를 찾을 수 없어요")
    r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
    chk = menu_check(conn, m, r, subj)
    code = chk["code"]
    if code == "restaurant_closed":
        code = "restaurant_not_orderable"      # 담기 API 의 코드 목록(11.1)에 맞춘다. 장바구니 checks 에는 restaurant_closed 로 보인다
    if code:
        raise_problem(problem(code))
    if subj.role == "child":                   # D35: 아이는 담기·간편 주문 모두 고른 메뉴만(check_allowlist 와 상관없이)
        code = child_menu_block(conn, subj.user_id, [m["id"]])
        if code:
            raise_problem(problem(code))
    elif check_allowlist:
        allowed = member_allowed_menu_ids(conn, subj.user_id, subj.role, m["restaurant_id"])
        if allowed not in (None, "unavailable") and m["id"] not in allowed:
            raise_problem(problem("menu_not_allowed"))
    return m, r


def add_item(conn, actor, *, for_user_id: int | None, menu_id: int, quantity: int, option_ids, replace: bool) -> dict:
    if not (1 <= quantity <= MAX_QTY):
        raise errors.bad_request(fields={"quantity": "1개에서 20개 사이로 골라 주세요"})
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        subj = load_subject(conn, subj_id)
        m, r = _strict_menu(conn, menu_id, subj, check_allowlist=False)
        picked, _ = resolve_options(conn, m["id"], option_ids)
        if picked is None:
            raise errors.bad_request("option_invalid", MESSAGES["option_invalid"])
        c = _cart_row(conn, actor.user_id, subj_id, create=True)
        has_items = conn.execute("SELECT 1 FROM cart_items WHERE cart_id = ? LIMIT 1", (c["id"],)).fetchone() is not None
        if has_items and c["restaurant_id"] != r["id"]:
            if not replace:
                raise errors.conflict("cart_restaurant_mismatch", "다른 가게의 메뉴가 담겨 있어요. 비우고 새로 담을까요?")
            _clear_items(conn, c["id"])
        if not has_items or c["restaurant_id"] != r["id"]:
            _touch(conn, c["id"], restaurant_id=r["id"])
            if c["fulfillment"] == "delivery" and r["delivery_available"] != 1 and r["takeout_available"] == 1:
                _touch(conn, c["id"], fulfillment="pickup")
        opts = json.dumps(sorted(option_ids or []))
        same = conn.execute("SELECT * FROM cart_items WHERE cart_id = ? AND menu_id = ? AND options_json = ?", (c["id"], m["id"], opts)).fetchone()
        if same:
            q = same["quantity"] + quantity
            if q > MAX_QTY:
                raise errors.bad_request(fields={"quantity": "한 메뉴는 20개까지 담을 수 있어요"})
            conn.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (q, same["id"]))
        else:
            conn.execute("INSERT INTO cart_items(cart_id, menu_id, quantity, options_json, created_at) VALUES (?,?,?,?,?)",
                         (c["id"], m["id"], quantity, opts, clock.now_iso()))
        _touch(conn, c["id"])
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def quick(conn, actor, *, for_user_id: int | None, menu_id: int, quantity: int = 1) -> dict:
    """어르신·아이의 '추천 메뉴 한 번 누르기'(D30): 장바구니를 비우고 그 메뉴 하나(옵션 기본값)를 담는다.
    아이는 보호자가 고른 메뉴만, 수량 1개(아이 화면에는 수량 고르기가 없다)."""
    if actor.role == "child" and quantity != 1:
        raise errors.bad_request(fields={"quantity": "한 개씩 고를 수 있어요"})
    if not (1 <= quantity <= MAX_QTY):
        raise errors.bad_request(fields={"quantity": "1개에서 20개 사이로 골라 주세요"})
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        subj = load_subject(conn, subj_id)
        m, r = _strict_menu(conn, menu_id, subj, check_allowlist=True)
        c = _cart_row(conn, actor.user_id, subj_id, create=True)
        _clear_items(conn, c["id"])
        fulfillment = "delivery" if r["delivery_available"] == 1 else ("pickup" if r["takeout_available"] == 1 else "delivery")
        _touch(conn, c["id"], restaurant_id=r["id"], fulfillment=fulfillment)
        conn.execute("INSERT INTO cart_items(cart_id, menu_id, quantity, options_json, created_at) VALUES (?,?,?,?,?)",
                     (c["id"], m["id"], quantity, json.dumps(default_option_ids(conn, m["id"])), clock.now_iso()))
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def update(conn, actor, *, for_user_id: int | None, fields: dict) -> dict:
    """PUT /api/cart. fields 에는 보낸 칸만 들어 있다(user_coupon_id: None = 쿠폰 빼기)."""
    if actor.role == "senior" and ({"address_id", "request_note", "user_coupon_id"} & set(fields)):
        raise errors.forbidden("forbidden_role", "이 내용은 보호자님이 바꿀 수 있어요")
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        c = _cart_row(conn, actor.user_id, subj_id, create=True)
        sets = {}
        if "fulfillment" in fields:
            if fields["fulfillment"] not in ("delivery", "pickup"):
                raise errors.bad_request(fields={"fulfillment": "delivery 또는 pickup 이에요"})
            sets["fulfillment"] = fields["fulfillment"]
        if "address_id" in fields:
            aid = fields["address_id"]
            if aid is not None and not conn.execute("SELECT 1 FROM addresses WHERE id = ? AND user_id = ? AND deleted_at IS NULL",
                                                    (aid, subj_id)).fetchone():
                raise errors.not_found("주소를 찾을 수 없어요")
            sets["address_id"] = aid
        if "request_note" in fields:
            note = (fields["request_note"] or "").strip() or None
            if note and len(note) > MAX_NOTE:
                raise errors.bad_request(fields={"request_note": "요청사항은 200자까지 쓸 수 있어요"})
            sets["request_note"] = note
        if "user_coupon_id" in fields:
            ucid = fields["user_coupon_id"]
            if ucid is not None:
                cp = coupon_row(conn, ucid, actor.user_id)
                if cp is None:
                    raise errors.not_found("쿠폰을 찾을 수 없어요")
                sp = spec_of(conn, actor.user_id, subj_id)
                ev = evaluate(conn, sp, with_preview=False)
                items_amt = money.items_amount(ev.lines) if ev.lines else 0
                if not coupon_usable(cp, sp.restaurant_id, items_amt):
                    raise errors.conflict("coupon_not_applicable", MESSAGES["coupon_not_applicable"])
            sets["user_coupon_id"] = ucid
        if sets:
            _touch(conn, c["id"], **sets)
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def _item_of(conn, actor, subj_id: int, item_id: int):
    c = _cart_row(conn, actor.user_id, subj_id)
    it = conn.execute("SELECT * FROM cart_items WHERE id = ? AND cart_id = ?", (item_id, c["id"] if c else -1)).fetchone()
    if it is None:
        raise errors.not_found("장바구니에 없는 항목이에요")
    return c, it


def patch_item(conn, actor, item_id: int, *, for_user_id: int | None, fields: dict) -> dict:
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        c, it = _item_of(conn, actor, subj_id, item_id)
        if "quantity" in fields:
            q = fields["quantity"]
            if q is None or not (1 <= q <= MAX_QTY):
                raise errors.bad_request(fields={"quantity": "1개에서 20개 사이로 골라 주세요"})
            conn.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (q, it["id"]))
        if "option_ids" in fields:
            picked, _ = resolve_options(conn, it["menu_id"], fields["option_ids"] or [])
            if picked is None:
                raise errors.bad_request("option_invalid", MESSAGES["option_invalid"])
            conn.execute("UPDATE cart_items SET options_json = ? WHERE id = ?", (json.dumps(sorted(fields["option_ids"] or [])), it["id"]))
        _touch(conn, c["id"])
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def delete_item(conn, actor, item_id: int, *, for_user_id: int | None) -> dict:
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        c, it = _item_of(conn, actor, subj_id, item_id)
        conn.execute("DELETE FROM cart_items WHERE id = ?", (it["id"],))
        if not conn.execute("SELECT 1 FROM cart_items WHERE cart_id = ? LIMIT 1", (c["id"],)).fetchone():
            _clear_items(conn, c["id"])
        else:
            _touch(conn, c["id"])
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def clear(conn, actor, *, for_user_id: int | None) -> dict:
    with tx(conn):
        subj_id = resolve_for(conn, actor, for_user_id)
        c = _cart_row(conn, actor.user_id, subj_id)
        if c is not None:
            _clear_items(conn, c["id"])
        return cart_dict(conn, evaluate(conn, spec_of(conn, actor.user_id, subj_id)), actor)


def empty_after_order(conn, cart_id: int | None) -> None:
    """주문을 만든 트랜잭션 안에서: 장바구니 비우기(요청사항·쿠폰도 비운다)."""
    if cart_id is None:
        return
    _clear_items(conn, cart_id)
    _touch(conn, cart_id, request_note=None)
