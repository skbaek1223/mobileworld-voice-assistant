"""음식점 관리자(계약 12절): 입점 신청, 가게 정보·영업시간·일시 중지, 메뉴·옵션·품절, 주문 접수·조리·완료,
판매·정산 집계(테스트 결제 기준), 고객 문의·리뷰 답글, 미접수 자동 취소(D22). 소유: merchant-system-engineer.

규칙
- 음식점 계정은 자기 가게(restaurant_staff)만 다룬다. 다른 가게의 가게·메뉴·주문·문의·리뷰는 404.
- 주문 상태는 app.services.order_status.transition(actor_type="merchant") 으로만 바꾼다.
- 결제 뒤 거절·취소는 커밋한 다음 payments.request_full_refund 에 맡긴다(아직 없으면 refund_pending=1 만 남고 결제 쪽 정리 작업이 이어받는다).
- 가게에 보이는 주문은 결제가 끝난(paid 를 지난) 것만이다. 고객 이름·연락처·결제수단·가족·건강 정보는 주지 않는다.
- 수수료·실제 정산은 계약 전이다(C07) → fee_amount 는 null, 집계는 테스트 결제 기준.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta

from ..core import audit, clock, errors, events, jobs, runtime_settings
from ..core.db import tx
from ..domain import order_state as S
from . import auth as auth_svc
from . import order_status

log = logging.getLogger("bapmajung.merchant")

TIME_RE = re.compile(r"^([01]\d|2[0-4]):([0-5]\d)$")
PHONE_RE = re.compile(r"^[0-9][0-9\-]{6,18}$")
SERVICE_CATEGORIES = ("죽", "한식·백반", "국밥·탕", "생선구이", "도시락", "국수·면", "분식", "기타")
REJECT_REASONS = ("sold_out", "closing", "too_busy", "etc")
CANCEL_REASONS = ("sold_out", "closing", "too_busy", "customer_request", "etc")
ACTIVE_APP_STATUSES = ("submitted", "reviewing", "approved")
NEW_STATES = ("paid",)
IN_PROGRESS_STATES = ("accepted", "cooking", "ready", "delivering")
DONE_STATES = ("delivered", "picked_up", "canceled", "store_rejected")
MAX_PRICE = 1_000_000
STATUS_LABEL = {"candidate": "입점 준비 중", "contacted": "입점 준비 중", "onboarding": "입점 심사 중", "partner": "입점 가게", "demo": "데모 가게"}
SETTLEMENT_NOTE = ("테스트 결제 기준 집계예요. 실제 돈이 오가지 않았고, 수수료 정책과 정산 계약이 아직 없어 수수료(fee_amount)는 비워 두었어요. "
                   "환불 금액은 결제 뒤 취소·거절된 주문의 전액 환불 기준(환불 진행 중 포함)이에요.")
# 가게에 보이는 주문: 결제가 끝난 적이 있는 주문(결제 설계 7-2)
VISIBLE_SQL = ("(o.status IN ('paid','accepted','cooking','ready','delivering','delivered','picked_up') OR "
               "EXISTS (SELECT 1 FROM order_status_history h WHERE h.order_id = o.id AND h.to_status = 'paid'))")


# ============================================================ 공통
def _json(v, default):
    if v is None:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def my_restaurant_ids(conn, user_id: int) -> list[int]:
    return [r[0] for r in conn.execute("SELECT restaurant_id FROM restaurant_staff WHERE user_id = ? ORDER BY restaurant_id", (user_id,))]


def require_restaurant(conn, actor, rid: int):
    """자기 가게면 그 줄, 아니면 404(다른 가게가 있는지 알려 주지 않는다)."""
    r = conn.execute(
        """SELECT r.* FROM restaurants r JOIN restaurant_staff s ON s.restaurant_id = r.id
           WHERE r.id = ? AND s.user_id = ?""", (rid, actor.user_id)).fetchone()
    if not r:
        raise errors.not_found("가게를 찾을 수 없어요")
    return r


def require_menu(conn, actor, menu_id: int):
    m = conn.execute(
        """SELECT m.* FROM menus m JOIN restaurant_staff s ON s.restaurant_id = m.restaurant_id
           WHERE m.id = ? AND s.user_id = ? AND m.deleted_at IS NULL""", (menu_id, actor.user_id)).fetchone()
    if not m:
        raise errors.not_found("메뉴를 찾을 수 없어요")
    return m


def require_order(conn, actor, public_id: str):
    """자기 가게의, 결제가 끝난 주문만. 아니면 404."""
    o = conn.execute(
        f"""SELECT o.* FROM orders o JOIN restaurant_staff s ON s.restaurant_id = o.restaurant_id
            WHERE o.public_id = ? AND s.user_id = ? AND {VISIBLE_SQL}""", (public_id, actor.user_id)).fetchone()
    if not o:
        raise errors.not_found("주문을 찾을 수 없어요")
    return o


def _menu_changed(conn, rid: int, menu_id: int | None) -> None:
    events.emit(conn, "menu.changed", restaurant_id=rid, payload={"restaurant_id": rid, "menu_id": menu_id})


# ============================================================ 영업시간·주문 가능 여부
def _minutes(t: str | None) -> int | None:
    if not t:
        return None
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def open_now(hours_rows, at: datetime | None = None) -> bool | None:
    """한국 시간 기준 지금 영업 중인지. 영업시간 줄이 없으면 None(모름 — 영업 중으로 보지 않는다)."""
    if not hours_rows:
        return None
    k = clock.kst(at)
    by_day = {h["weekday"]: h for h in hours_rows}
    cur = k.hour * 60 + k.minute
    wd = k.weekday()

    def in_day(h, minute: int, spill: bool) -> bool:
        if h is None or h["closed"]:
            return False
        o, c = _minutes(h["open_time"]), _minutes(h["close_time"])
        if o is None or c is None:
            return False
        overnight = c <= o and not (o == 0 and c == 0)
        if spill:                                       # 어제 영업이 오늘 새벽까지 이어지는 경우
            return overnight and minute < c
        if overnight:
            ok = minute >= o
        else:
            ok = o <= minute < c
        bs, be = _minutes(h["break_start"]), _minutes(h["break_end"])
        if ok and bs is not None and be is not None and bs <= minute < be:
            return False
        return ok

    return in_day(by_day.get(wd), cur, False) or in_day(by_day.get((wd - 1) % 7), cur, True)


def restaurant_orderability(r, hours_rows) -> tuple[bool, str | None, bool | None]:
    on = open_now(hours_rows)
    if r["status"] not in ("partner", "demo"):
        return False, "not_partner", on
    if not r["admin_approved"]:
        return False, "not_approved", on
    if r["open_state"] != "auto":
        return False, "paused", on
    if on is None:
        return False, "hours_unknown", on
    if not on:
        return False, "closed", on
    return True, None, on


def _hours(conn, rid: int):
    return conn.execute("SELECT * FROM restaurant_hours WHERE restaurant_id = ? ORDER BY weekday", (rid,)).fetchall()


def _rating(conn, rid: int):
    r = conn.execute("SELECT count(*) AS n, avg(rating) AS a, min(is_demo) AS d FROM reviews WHERE restaurant_id = ? AND status = 'visible'",
                     (rid,)).fetchone()
    if not r["n"]:
        return None
    return {"average": round(r["a"], 1), "count": r["n"], "is_demo": bool(r["d"])}


def _bool(v):
    return None if v is None else bool(v)


def restaurant_view(conn, r) -> dict:
    """계약 2절 Restaurant 모양 + 가게 관리에 필요한 칸(open_state, admin_approved, phone)."""
    hrs = _hours(conn, r["id"])
    orderable, reason, on = restaurant_orderability(r, hrs)
    src = None
    if r["source_url"]:
        src = {"url": r["source_url"], "type": r["source_type"], "second_url": r["second_source_url"], "verified_date": r["verified_date"],
               "verify_status": r["verify_status"], "notes": r["source_notes"]}
    return {
        "id": r["id"], "name": r["name"], "status": r["status"], "status_label": STATUS_LABEL.get(r["status"], r["status"]),
        "is_demo": r["status"] == "demo", "category": r["category"], "service_category": r["service_category"],
        "description": r["description"], "road_address": r["road_address"], "phone": r["phone"],
        "orderable": orderable, "not_orderable_reason": reason, "open_now": on, "open_state": r["open_state"],
        "admin_approved": bool(r["admin_approved"]), "hours_text": r["hours_text"],
        "hours": [{"weekday": h["weekday"], "open_time": h["open_time"], "close_time": h["close_time"], "break_start": h["break_start"],
                   "break_end": h["break_end"], "closed": bool(h["closed"])} for h in hrs],
        "delivery_available": _bool(r["delivery_available"]), "takeout_available": _bool(r["takeout_available"]),
        "min_order_amount": r["min_order_amount"], "delivery_fee": r["delivery_fee"], "prep_minutes_default": r["prep_minutes_default"],
        "demo_auto_progress": bool(r["demo_auto_progress"]), "image_url": r["image_path"], "image_is_example": bool(r["image_is_example"]),
        "rating": _rating(conn, r["id"]), "is_favorite": False, "source": src,
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }


# ============================================================ 메뉴 모양
def _option_groups(conn, menu_id: int) -> list[dict]:
    out = []
    for g in conn.execute("SELECT * FROM menu_option_groups WHERE menu_id = ? ORDER BY sort_order, id", (menu_id,)):
        opts = conn.execute("SELECT * FROM menu_options WHERE group_id = ? ORDER BY sort_order, id", (g["id"],)).fetchall()
        out.append({"id": g["id"], "name": g["name"], "min_select": g["min_select"], "max_select": g["max_select"],
                    "options": [{"id": o["id"], "name": o["name"], "price_delta": o["price_delta"], "is_available": bool(o["is_available"])}
                                for o in opts]})
    return out


def _nutrition(conn, menu_id: int):
    n = conn.execute("SELECT * FROM menu_nutrition WHERE menu_id = ?", (menu_id,)).fetchone()
    if not n:
        return None
    return {"kcal": n["kcal"], "sodium_mg": n["sodium_mg"], "sugars_g": n["sugars_g"], "protein_g": n["protein_g"],
            "potassium_mg": n["potassium_mg"], "confidence": n["confidence"], "is_estimate": n["confidence"] != "verified",
            "basis": n["basis"], "sources": _json(n["sources_json"], []),
            "disclaimer": "의사·영양사 상담을 대신하지 않아요" + ("" if n["confidence"] == "verified" else " (추정치)")}


def menu_view(conn, m, r=None, r_orderable: bool | None = None) -> dict:
    """계약 2절 Menu 모양(가게 관리용). allergy_check·health_check 는 먹을 사람 기준이라 여기서는 null."""
    if r is None:
        r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
    if r_orderable is None:
        r_orderable = restaurant_orderability(r, _hours(conn, r["id"]))[0]
    reason = None
    if not r_orderable:
        reason = "restaurant_not_orderable"
    elif not m["is_available"]:
        reason = "unavailable"
    elif m["sold_out"]:
        reason = "sold_out"
    elif m["price"] is None:
        reason = "price_unknown"
    cat = None
    if m["category_id"]:
        c = conn.execute("SELECT id, name FROM menu_categories WHERE id = ?", (m["category_id"],)).fetchone()
        cat = {"id": c["id"], "name": c["name"]} if c else None
    src = None
    if m["source_url"]:
        src = {"url": m["source_url"], "type": m["source_type"], "verified_date": m["verified_date"], "verify_status": m["verify_status"],
               "price_note": m["price_note"]}
    return {
        "id": m["id"], "restaurant_id": m["restaurant_id"], "restaurant_name": r["name"], "code": m["code"], "name": m["name"],
        "description": m["description"], "price": m["price"], "category": cat, "food_category": m["food_category"],
        "tags": _json(m["tags_json"], []), "allergens": _json(m["allergens_json"], None), "allergen_status": m["allergen_status"],
        "ingredients_text": m["ingredients_text"], "is_available": bool(m["is_available"]), "sold_out": bool(m["sold_out"]),
        "orderable": reason is None, "not_orderable_reason": reason, "allergy_check": None, "health_check": None,
        "option_groups": _option_groups(conn, m["id"]), "nutrition": _nutrition(conn, m["id"]),
        "image_url": m["image_path"], "image_is_example": bool(m["image_is_example"]), "source": src, "updated_at": m["updated_at"],
    }


# ============================================================ 입점 신청
APP_TEXT = {
    "owner_name": "대표자 이름을 넣어 주세요",
    "business_name": "가게 이름을 넣어 주세요(50자 이내)",
    "road_address": "가게 주소(도로명)를 넣어 주세요",
    "phone": "전화번호는 숫자와 '-'로 넣어 주세요",
    "agree": "약관과 개인정보 처리에 동의해야 신청할 수 있어요",
    "restaurant_id": "입점 신청할 수 없는 가게예요. 목록에서 다시 골라 주세요",
}


def _text(v, maxlen: int) -> str | None:
    s = str(v or "").strip()
    return s[:maxlen] if s else None


def apply(conn, st, body: dict, *, ip_key: str) -> tuple[int, dict]:
    """음식점 계정을 만들고 신청서를 낸다. (user_id, application) 를 돌려준다.
    신청만으로는 가게가 연결되지 않는다 — 운영자가 승인하면(19절) 가게가 onboarding 으로 가고 이 계정이 가게에 연결된다."""
    login_id = auth_svc.norm_login_id(body.get("login_id"))
    password = body.get("password") or ""
    owner = _text(body.get("owner_name"), 31)
    biz = _text(body.get("business_name"), 51)
    addr = _text(body.get("road_address"), 201)
    phone = _text(body.get("phone"), 30)
    fields = {}
    if not auth_svc.LOGIN_ID_RE.fullmatch(login_id):
        fields["login_id"] = auth_svc.TEXT["id_format"]
    pw = auth_svc.check_password_rules(password, login_id, st)
    if pw:
        fields["password"] = pw
    if not owner or len(owner) > 30:
        fields["owner_name"] = APP_TEXT["owner_name"]
    if not biz or len(biz) > 50:
        fields["business_name"] = APP_TEXT["business_name"]
    if not addr or len(addr) > 200:
        fields["road_address"] = APP_TEXT["road_address"]
    if phone and not PHONE_RE.fullmatch(phone):
        fields["phone"] = APP_TEXT["phone"]
    if not (body.get("agree_terms") is True and body.get("agree_privacy") is True):
        fields["agree"] = APP_TEXT["agree"]
    rid = body.get("restaurant_id")
    if fields:
        raise errors.bad_request("invalid_application", "신청 내용을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        if conn.execute("SELECT 1 FROM users WHERE login_id = ?", (login_id,)).fetchone():
            raise errors.bad_request("invalid_application", "신청 내용을 다시 확인해 주세요", fields={"login_id": auth_svc.TEXT["id_taken"]})
        if rid is not None:
            r = conn.execute("SELECT status FROM restaurants WHERE id = ?", (rid,)).fetchone()
            if not r or r["status"] not in ("candidate", "contacted"):
                raise errors.bad_request("invalid_application", "신청 내용을 다시 확인해 주세요", fields={"restaurant_id": APP_TEXT["restaurant_id"]})
            dup = conn.execute(f"SELECT 1 FROM merchant_applications WHERE restaurant_id = ? AND status IN ({','.join('?' * 3)})",
                               (rid, *ACTIVE_APP_STATUSES)).fetchone()
        else:
            dup = conn.execute(
                f"""SELECT 1 FROM merchant_applications WHERE business_name = ? AND road_address = ? AND status IN ({','.join('?' * 3)})""",
                (biz, addr, *ACTIVE_APP_STATUSES)).fetchone()
        if dup:
            raise errors.conflict("already_applied", "이 가게는 이미 입점 신청이 들어와 있어요. 고객 문의로 알려 주세요")
        uid = auth_svc.create_user(conn, st, role="merchant", display_name=owner, login_id=login_id, password=password)
        now = clock.now_iso()
        for kind, ver in (("terms", st.terms_version), ("privacy", st.privacy_version)):
            conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?,?,?,1,?,?)",
                         (uid, kind, ver, uid, now))
        aid = conn.execute(
            """INSERT INTO merchant_applications(applicant_user_id, restaurant_id, business_name, owner_name, phone, road_address, category,
                                                  message, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?, 'submitted', ?, ?)""",
            (uid, rid, biz, owner, phone, addr, _text(body.get("category"), 40), _text(body.get("message"), 1000), now, now)).lastrowid
        events.emit(conn, "merchant.application_updated", to_admins=True, payload={"application_id": aid, "status": "submitted"},
                    notify=True, title="새 입점 신청", body="음식점 입점 신청이 들어왔어요")
        audit.audit(conn, "merchant.applied", actor_user_id=uid, target_type="merchant_application", target_id=aid,
                    detail={"restaurant_id": rid}, ip_key=ip_key)
    return uid, application_view(conn.execute("SELECT * FROM merchant_applications WHERE id = ?", (aid,)).fetchone())


def application_view(a) -> dict:
    return {"id": a["id"], "business_name": a["business_name"], "status": a["status"], "review_note": a["review_note"],
            "restaurant_id": a["restaurant_id"], "created_at": a["created_at"]}


def my_applications(conn, actor) -> list[dict]:
    rows = conn.execute("SELECT * FROM merchant_applications WHERE applicant_user_id = ? ORDER BY id DESC", (actor.user_id,)).fetchall()
    return [application_view(a) for a in rows]


# ============================================================ 가게 정보·영업시간·상태
def my_restaurants(conn, actor) -> list[dict]:
    rows = conn.execute(
        "SELECT r.* FROM restaurants r JOIN restaurant_staff s ON s.restaurant_id = r.id WHERE s.user_id = ? ORDER BY r.id",
        (actor.user_id,)).fetchall()
    return [restaurant_view(conn, r) for r in rows]


def get_restaurant(conn, actor, rid: int) -> dict:
    return restaurant_view(conn, require_restaurant(conn, actor, rid))


def update_restaurant(conn, actor, rid: int, data: dict) -> dict:
    fields, sets = {}, {}
    for k, v in data.items():
        if k in ("name", "description", "category", "road_address", "phone"):
            lim = {"name": 50, "description": 500, "category": 40, "road_address": 200, "phone": 20}[k]
            s = None if v is None else str(v).strip()
            if k in ("name", "road_address") and not s:
                fields[k] = "비워 둘 수 없어요"
            elif s and len(s) > lim:
                fields[k] = f"{lim}자 이내로 넣어 주세요"
            elif k == "phone" and s and not PHONE_RE.fullmatch(s):
                fields[k] = APP_TEXT["phone"]
            else:
                sets[k] = s or None
        elif k in ("delivery_available", "takeout_available"):
            sets[k] = None if v is None else int(bool(v))
        elif k in ("min_order_amount", "delivery_fee"):
            if v is not None and not (0 <= v <= 100_000):
                fields[k] = "0원에서 100,000원 사이로 넣어 주세요"
            else:
                sets[k] = v
        elif k == "prep_minutes_default":
            if v is not None and not (1 <= v <= 180):
                fields[k] = "1분에서 180분 사이로 넣어 주세요"
            else:
                sets[k] = v
    if fields:
        raise errors.bad_request("invalid_restaurant", "가게 정보를 다시 확인해 주세요", fields=fields)
    with tx(conn):
        require_restaurant(conn, actor, rid)
        if sets:
            sets["updated_at"] = clock.now_iso()
            conn.execute(f"UPDATE restaurants SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", [*sets.values(), rid])
            audit.audit(conn, "merchant.restaurant_updated", actor_user_id=actor.user_id, target_type="restaurant", target_id=rid,
                        detail={"fields": sorted(k for k in sets if k != "updated_at")})
        return restaurant_view(conn, require_restaurant(conn, actor, rid))


def set_hours(conn, actor, rid: int, hours: list[dict]) -> dict:
    fields = {}
    seen = set()
    rows = []
    for i, h in enumerate(hours):
        wd = h.get("weekday")
        if not isinstance(wd, int) or isinstance(wd, bool) or not 0 <= wd <= 6 or wd in seen:
            fields[f"hours.{i}.weekday"] = "요일(0=월 … 6=일)을 한 번씩만 넣어 주세요"
            continue
        seen.add(wd)
        closed = bool(h.get("closed"))
        ot, ct, bs, be = (h.get(k) or None for k in ("open_time", "close_time", "break_start", "break_end"))
        bad = [k for k, t in (("open_time", ot), ("close_time", ct), ("break_start", bs), ("break_end", be)) if t is not None and not TIME_RE.fullmatch(str(t))]
        if bad or any(t is not None and t > "24:00" for t in (ot, ct, bs, be)):
            fields[f"hours.{i}"] = "시각은 'HH:MM'(00:00~24:00)으로 넣어 주세요"
            continue
        if not closed and (ot is None or ct is None or ot == ct):
            fields[f"hours.{i}"] = "여는 시각과 닫는 시각을 넣어 주세요(쉬는 날은 closed)"
            continue
        if (bs is None) != (be is None) or (bs is not None and bs >= be):
            fields[f"hours.{i}"] = "쉬는 시간은 시작과 끝을 함께 넣어 주세요"
            continue
        rows.append((wd, None if closed else ot, None if closed else ct, None if closed else bs, None if closed else be, int(closed)))
    if fields:
        raise errors.bad_request("invalid_hours", "영업시간을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        require_restaurant(conn, actor, rid)
        conn.execute("DELETE FROM restaurant_hours WHERE restaurant_id = ?", (rid,))
        for row in rows:
            conn.execute("""INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time, break_start, break_end, closed)
                            VALUES (?,?,?,?,?,?,?)""", (rid, *row))
        conn.execute("UPDATE restaurants SET updated_at = ? WHERE id = ?", (clock.now_iso(), rid))
        audit.audit(conn, "merchant.hours_updated", actor_user_id=actor.user_id, target_type="restaurant", target_id=rid,
                    detail={"days": len(rows)})
        return restaurant_view(conn, require_restaurant(conn, actor, rid))


def set_open_state(conn, actor, rid: int, state: str) -> dict:
    if state not in ("auto", "paused", "closed_today"):
        raise errors.bad_request("invalid_request", "영업 상태 값을 다시 확인해 주세요", fields={"open_state": "auto / paused / closed_today"})
    with tx(conn):
        require_restaurant(conn, actor, rid)
        conn.execute("UPDATE restaurants SET open_state = ?, updated_at = ? WHERE id = ?", (state, clock.now_iso(), rid))
        audit.audit(conn, "merchant.open_state", actor_user_id=actor.user_id, target_type="restaurant", target_id=rid, detail={"open_state": state})
        return restaurant_view(conn, require_restaurant(conn, actor, rid))


def set_demo_auto(conn, actor, rid: int, enabled: bool) -> dict:
    with tx(conn):
        r = require_restaurant(conn, actor, rid)
        if r["status"] != "demo":
            raise errors.conflict("not_demo_restaurant", "데모 자동 진행은 데모 가게에서만 켤 수 있어요")
        conn.execute("UPDATE restaurants SET demo_auto_progress = ?, updated_at = ? WHERE id = ?", (int(bool(enabled)), clock.now_iso(), rid))
        audit.audit(conn, "merchant.demo_auto_progress", actor_user_id=actor.user_id, target_type="restaurant", target_id=rid,
                    detail={"enabled": bool(enabled)})
        return restaurant_view(conn, require_restaurant(conn, actor, rid))


# ============================================================ 메뉴
def list_menus(conn, actor, rid: int) -> dict:
    r = require_restaurant(conn, actor, rid)
    r_ok = restaurant_orderability(r, _hours(conn, rid))[0]
    cats = conn.execute("SELECT id, name FROM menu_categories WHERE restaurant_id = ? ORDER BY sort_order, id", (rid,)).fetchall()
    menus = conn.execute("SELECT * FROM menus WHERE restaurant_id = ? AND deleted_at IS NULL ORDER BY sort_order, id", (rid,)).fetchall()
    return {"menu_categories": [{"id": c["id"], "name": c["name"]} for c in cats], "menus": [menu_view(conn, m, r, r_ok) for m in menus]}


def _validate_option_groups(groups) -> tuple[list[dict], dict]:
    fields, out = {}, []
    if not isinstance(groups, list) or len(groups) > 10:
        return [], {"option_groups": "옵션 묶음은 10개까지예요"}
    for i, g in enumerate(groups):
        name = _text(g.get("name"), 31)
        opts = g.get("options") or []
        mn, mx = g.get("min_select", 0), g.get("max_select", 1)
        if not name or len(name) > 30:
            fields[f"option_groups.{i}.name"] = "옵션 묶음 이름을 넣어 주세요(30자 이내)"
            continue
        if not isinstance(opts, list) or not 1 <= len(opts) <= 20:
            fields[f"option_groups.{i}.options"] = "옵션을 1개 이상 20개 이하로 넣어 주세요"
            continue
        if not (isinstance(mn, int) and isinstance(mx, int)) or mn < 0 or mx < 1 or mn > mx or mn > len(opts):
            fields[f"option_groups.{i}"] = "고르는 개수(최소·최대)를 다시 확인해 주세요"
            continue
        clean = []
        for j, o in enumerate(opts):
            on = _text(o.get("name"), 31)
            d = o.get("price_delta", 0)
            if not on or len(on) > 30 or not isinstance(d, int) or isinstance(d, bool) or not 0 <= d <= 100_000:
                fields[f"option_groups.{i}.options.{j}"] = "옵션 이름과 추가 금액(0~100,000원)을 확인해 주세요"
                continue
            clean.append({"name": on, "price_delta": d, "is_available": o.get("is_available", True) is not False})
        out.append({"name": name, "min_select": mn, "max_select": min(mx, len(opts)), "options": clean})
    return out, fields


def _write_option_groups(conn, menu_id: int, groups: list[dict]) -> None:
    conn.execute("DELETE FROM menu_option_groups WHERE menu_id = ?", (menu_id,))
    for i, g in enumerate(groups):
        gid = conn.execute("INSERT INTO menu_option_groups(menu_id, name, min_select, max_select, sort_order) VALUES (?,?,?,?,?)",
                           (menu_id, g["name"], g["min_select"], g["max_select"], i)).lastrowid
        for j, o in enumerate(g["options"]):
            conn.execute("INSERT INTO menu_options(group_id, name, price_delta, is_available, sort_order) VALUES (?,?,?,?,?)",
                         (gid, o["name"], o["price_delta"], int(o["is_available"]), j))


def _menu_fields(data: dict, *, creating: bool) -> tuple[dict, dict]:
    """요청 칸 → DB 칸. allergens 는 칸이 있을 때만 바꾼다(null = 정보 없음, [] = 가게가 '표시할 재료 없음'이라고 알림)."""
    fields, sets = {}, {}
    if creating or "name" in data:
        n = _text(data.get("name"), 51)
        if not n or len(n) > 50:
            fields["name"] = "메뉴 이름을 넣어 주세요(50자 이내)"
        else:
            sets["name"] = n
    if creating or "price" in data:
        p = data.get("price")
        if not isinstance(p, int) or isinstance(p, bool) or not 0 <= p <= MAX_PRICE:
            fields["price"] = "가격을 0원에서 1,000,000원 사이의 숫자로 넣어 주세요"
        else:
            sets["price"] = p
    for k, lim in (("description", 500), ("food_category", 30), ("ingredients_text", 1000)):
        if k in data:
            v = data[k]
            s = None if v is None else str(v).strip()
            if s and len(s) > lim:
                fields[k] = f"{lim}자 이내로 넣어 주세요"
            else:
                sets[k] = s or None
    if "tags" in data:
        t = data["tags"] or []
        if not isinstance(t, list) or len(t) > 20 or any(not isinstance(x, str) or not x.strip() or len(x) > 20 for x in t):
            fields["tags"] = "표시는 20자 이내 글자로 20개까지예요"
        else:
            sets["tags_json"] = json.dumps(list(dict.fromkeys(x.strip() for x in t)), ensure_ascii=False)
    if creating or "allergens" in data:
        a = data.get("allergens")
        if a is None:
            sets["allergens_json"], sets["allergen_status"] = None, "unknown"
        elif not isinstance(a, list) or len(a) > 30 or any(not isinstance(x, str) or not x.strip() or len(x) > 20 for x in a):
            fields["allergens"] = "알레르기 재료는 20자 이내 글자 목록으로 넣어 주세요(모르면 비워 두세요)"
        else:
            sets["allergens_json"] = json.dumps(list(dict.fromkeys(x.strip() for x in a)), ensure_ascii=False)
            sets["allergen_status"] = "declared"
    if "is_available" in data and data["is_available"] is not None:
        sets["is_available"] = int(bool(data["is_available"]))
    return sets, fields


def _category_id(conn, rid: int, name) -> int | None:
    name = _text(name, 31)
    if not name:
        return None
    r = conn.execute("SELECT id FROM menu_categories WHERE restaurant_id = ? AND name = ?", (rid, name)).fetchone()
    if r:
        return r["id"]
    n = conn.execute("SELECT count(*) FROM menu_categories WHERE restaurant_id = ?", (rid,)).fetchone()[0]
    return conn.execute("INSERT INTO menu_categories(restaurant_id, name, sort_order) VALUES (?,?,?)", (rid, name, n)).lastrowid


def create_menu(conn, actor, rid: int, data: dict) -> dict:
    sets, fields = _menu_fields(data, creating=True)
    groups = None
    if data.get("option_groups") is not None:
        groups, f2 = _validate_option_groups(data["option_groups"])
        fields.update(f2)
    if fields:
        raise errors.bad_request("invalid_menu", "메뉴 내용을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        r = require_restaurant(conn, actor, rid)
        now = clock.now_iso()
        sets["category_id"] = _category_id(conn, rid, data.get("category_name"))
        sets["sort_order"] = conn.execute("SELECT coalesce(max(sort_order), -1) + 1 FROM menus WHERE restaurant_id = ?", (rid,)).fetchone()[0]
        sets.update(restaurant_id=rid, created_at=now, updated_at=now)
        mid = conn.execute(f"INSERT INTO menus({', '.join(sets)}) VALUES ({', '.join('?' * len(sets))})", list(sets.values())).lastrowid
        if groups:
            _write_option_groups(conn, mid, groups)
        _menu_changed(conn, rid, mid)
        audit.audit(conn, "merchant.menu_created", actor_user_id=actor.user_id, target_type="menu", target_id=mid, detail={"restaurant_id": rid})
        return menu_view(conn, conn.execute("SELECT * FROM menus WHERE id = ?", (mid,)).fetchone(), r)


def update_menu(conn, actor, menu_id: int, data: dict) -> dict:
    sets, fields = _menu_fields(data, creating=False)
    groups = None
    if data.get("option_groups") is not None:
        groups, f2 = _validate_option_groups(data["option_groups"])
        fields.update(f2)
    if fields:
        raise errors.bad_request("invalid_menu", "메뉴 내용을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        m = require_menu(conn, actor, menu_id)
        if "category_name" in data:
            sets["category_id"] = _category_id(conn, m["restaurant_id"], data.get("category_name"))
        sets["updated_at"] = clock.now_iso()
        conn.execute(f"UPDATE menus SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", [*sets.values(), menu_id])
        if groups is not None:
            _write_option_groups(conn, menu_id, groups)
        _menu_changed(conn, m["restaurant_id"], menu_id)
        audit.audit(conn, "merchant.menu_updated", actor_user_id=actor.user_id, target_type="menu", target_id=menu_id,
                    detail={"fields": sorted(k for k in sets if k != "updated_at")})
        return menu_view(conn, conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone())


def delete_menu(conn, actor, menu_id: int) -> None:
    """지운 메뉴는 목록·주문에서 빠진다. 주문 기록(order_items)은 이름·가격을 따로 남겨 두어 그대로다."""
    with tx(conn):
        m = require_menu(conn, actor, menu_id)
        now = clock.now_iso()
        conn.execute("UPDATE menus SET deleted_at = ?, is_available = 0, updated_at = ? WHERE id = ?", (now, now, menu_id))
        _menu_changed(conn, m["restaurant_id"], menu_id)
        audit.audit(conn, "merchant.menu_deleted", actor_user_id=actor.user_id, target_type="menu", target_id=menu_id, detail={})


def set_sold_out(conn, actor, menu_id: int, sold_out: bool) -> dict:
    with tx(conn):
        m = require_menu(conn, actor, menu_id)
        conn.execute("UPDATE menus SET sold_out = ?, updated_at = ? WHERE id = ?", (int(bool(sold_out)), clock.now_iso(), menu_id))
        _menu_changed(conn, m["restaurant_id"], menu_id)
        return menu_view(conn, conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone())


def replace_option_groups(conn, actor, menu_id: int, groups) -> dict:
    clean, fields = _validate_option_groups(groups)
    if fields:
        raise errors.bad_request("invalid_menu", "옵션을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        m = require_menu(conn, actor, menu_id)
        _write_option_groups(conn, menu_id, clean)
        conn.execute("UPDATE menus SET updated_at = ? WHERE id = ?", (clock.now_iso(), menu_id))
        _menu_changed(conn, m["restaurant_id"], menu_id)
        return menu_view(conn, conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone())


# ============================================================ 주문
def customer_label(conn, o) -> str:
    """가게가 보는 고객 표시. 이름·연락처 없이 유형만(계약 23절 6번 — 개인정보 담당과 최종 확정 필요)."""
    u = conn.execute("SELECT role FROM users WHERE id = ?", (o["user_id"],)).fetchone()
    base = {"senior": "어르신 고객", "child": "아이 고객"}.get(u["role"] if u else "", "일반 고객")
    return base + (" (보호자 대리 주문)" if o["ordered_by"] == "guardian" else "")


def accept_deadline(conn, o) -> str | None:
    if o["status"] != "paid":
        return None
    mins = runtime_settings.get(conn, "merchant_accept_timeout_min")
    return clock.iso(clock.parse(o["status_changed_at"]) + timedelta(minutes=mins))


def next_actions(o) -> list[str]:
    st, ful = o["status"], o["fulfillment"]
    if st == "paid":
        return ["accept", "reject"]
    acts = []
    if st == "accepted":
        acts.append("start_cooking")
    elif st == "cooking":
        acts.append("ready")
    elif st == "ready":
        acts.append("dispatch" if ful == "delivery" else "complete")
    elif st == "delivering":
        acts.append("complete")
    if st in ("accepted", "cooking", "ready"):
        acts.append("cancel")
    if o["cancel_request_status"] == "pending" and st in ("accepted", "cooking", "ready"):
        acts += ["approve_cancel_request", "reject_cancel_request"]
    return acts


def merchant_order_view(conn, o, *, full: bool = True) -> dict:
    items = conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall()
    item_list = [{"menu_id": i["menu_id"], "name": i["menu_name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                  "options": _json(i["options_json"], []), "options_amount": i["options_amount"], "line_amount": i["line_amount"]}
                 for i in items]
    cr = None
    if o["cancel_request_status"]:
        cr = {"status": o["cancel_request_status"], "requested_at": o["cancel_requested_at"], "reason": o["cancel_request_reason"],
              "resolved_at": o["cancel_request_resolved_at"]}
    out = {
        "id": o["public_id"], "status": o["status"], "status_label": S.STATUS_LABELS[o["status"]], "status_desc": S.STATUS_DESC[o["status"]],
        "fulfillment": o["fulfillment"], "items": item_list,
        "amounts": {"items_amount": o["items_amount"], "delivery_fee": o["delivery_fee"], "discount_amount": o["discount_amount"],
                    "total_amount": o["total_amount"]},
        "request_note": o["request_note"], "customer_label": customer_label(conn, o),
        "address_text": o["address_snapshot"] if o["fulfillment"] == "delivery" else None,
        "est_prep_minutes": o["est_prep_minutes"], "est_ready_at": o["est_ready_at"], "accept_deadline_at": accept_deadline(conn, o),
        "cancel_request": cr, "cancel": ({"reason_code": o["cancel_reason_code"], "at": o["canceled_at"]} if o["canceled_at"] else None),
        "refund_pending": bool(o["refund_pending"]), "next_actions": next_actions(o), "via": o["via"],
        "created_at": o["created_at"], "updated_at": o["updated_at"], "is_test": True,
    }
    if full:
        out["history"] = order_status.history(conn, o["id"])
    return out


def _date_range_utc(d_from: str | None, d_to: str | None) -> tuple[str | None, str | None]:
    """한국 날짜(YYYY-MM-DD) 범위 → UTC 글자 범위 [시작, 끝)."""
    def start(s):
        try:
            d = date.fromisoformat(s)
        except (TypeError, ValueError):
            raise errors.bad_request("invalid_request", "날짜는 YYYY-MM-DD 로 넣어 주세요", fields={"date": "YYYY-MM-DD"})
        return clock.iso(datetime(d.year, d.month, d.day, tzinfo=clock.KST))
    lo = start(d_from) if d_from else None
    hi = None
    if d_to:
        hi = clock.iso(clock.parse(start(d_to)) + timedelta(days=1))
    return lo, hi


def list_orders(conn, actor, rid: int, *, status: str = "new", day: str | None = None, limit: int = 30, before: str | None = None) -> dict:
    require_restaurant(conn, actor, rid)
    groups = {"new": NEW_STATES, "in_progress": IN_PROGRESS_STATES, "done": DONE_STATES, "all": None}
    if status not in groups:
        raise errors.bad_request("invalid_request", "status 는 new / in_progress / done / all 이에요", fields={"status": "new|in_progress|done|all"})
    where, params = [f"o.restaurant_id = ?", VISIBLE_SQL], [rid]
    if groups[status]:
        where.append(f"o.status IN ({','.join('?' * len(groups[status]))})")
        params += groups[status]
    if day:
        lo, hi = _date_range_utc(day, day)
        where.append("o.created_at >= ? AND o.created_at < ?")
        params += [lo, hi]
    if before:
        b = conn.execute("SELECT id FROM orders WHERE public_id = ? AND restaurant_id = ?", (before, rid)).fetchone()
        if b:
            where.append("o.id < ?")
            params.append(b["id"])
    limit = max(1, min(int(limit or 30), 100))
    # 새 주문은 먼저 들어온 것이 위(접수 마감이 가까운 순), 나머지는 최신이 위
    order_by = "o.id ASC" if status == "new" else "o.id DESC"
    rows = conn.execute(f"SELECT o.* FROM orders o WHERE {' AND '.join(where)} ORDER BY {order_by} LIMIT ?", params + [limit + 1]).fetchall()
    counts = {}
    for k, sts in (("new", NEW_STATES), ("in_progress", IN_PROGRESS_STATES)):
        counts[k] = conn.execute(f"SELECT count(*) FROM orders o WHERE o.restaurant_id = ? AND o.status IN ({','.join('?' * len(sts))})",
                                 [rid, *sts]).fetchone()[0]
    return {"orders": [merchant_order_view(conn, o, full=False) for o in rows[:limit]], "counts": counts, "has_more": len(rows) > limit}


def get_order(conn, actor, public_id: str) -> dict:
    return merchant_order_view(conn, require_order(conn, actor, public_id))


def request_refund(order_id: int, *, reason: str, by_user_id: int | None, conn=None) -> dict | None:
    """결제 뒤 거절·취소를 커밋한 다음 부른다. 결제 모듈(payment-engineer)이 아직 없거나 실패하면
    주문에 refund_pending=1 이 남아 있으므로 결제 쪽 정리 작업이 이어받는다(여기서 던지지 않는다)."""
    try:
        from . import payments  # noqa: WPS433 — 다른 담당이 동시에 만드는 모듈이라 늦게 가져온다
    except Exception:
        return None
    fn = getattr(payments, "request_full_refund", None)
    if fn is None:
        return None
    try:
        return fn(order_id, reason=reason, requested_by_user_id=by_user_id, conn=conn)
    except Exception as exc:          # 환불 요청 실패가 가게의 처리를 되돌리면 안 된다
        log.warning("환불 요청 실패 order=%s: %s", order_id, type(exc).__name__)
        return None


def _act(conn, actor, public_id: str, to: str, *, expect_from, reason_code=None, note=None, prep=None) -> tuple[dict, bool]:
    with tx(conn):
        o = require_order(conn, actor, public_id)
        res = order_status.transition(conn, o["id"], to, actor_type="merchant", actor_user_id=actor.user_id, reason_code=reason_code,
                                      note=note, est_prep_minutes=prep, expect_from=expect_from)
        audit.audit(conn, "merchant.order_" + to, actor_user_id=actor.user_id, target_type="order", target_id=o["id"],
                    detail={"from": res["from"], "reason_code": reason_code})
    refund_needed = S.needs_refund(res["from"], to)
    return res, refund_needed


def _after(conn, actor, public_id: str, res: dict, refund_needed: bool, reason: str) -> dict:
    if refund_needed:
        request_refund(res["order_id"], reason=reason, by_user_id=actor.user_id, conn=conn)
    return merchant_order_view(conn, require_order(conn, actor, public_id))


def accept(conn, actor, public_id: str, prep_minutes: int | None) -> dict:
    if prep_minutes is None:
        o = require_order(conn, actor, public_id)
        prep_minutes = conn.execute("SELECT prep_minutes_default FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()[0]
        if prep_minutes is None:
            raise errors.bad_request("invalid_prep_minutes", "예상 조리 시간을 넣어 주세요", fields={"prep_minutes": "1~180분"})
    if isinstance(prep_minutes, bool) or not isinstance(prep_minutes, int) or not 1 <= prep_minutes <= 180:
        raise errors.bad_request("invalid_prep_minutes", "예상 조리 시간은 1분에서 180분 사이로 넣어 주세요", fields={"prep_minutes": "1~180분"})
    res, _ = _act(conn, actor, public_id, "accepted", expect_from="paid", prep=prep_minutes)
    return _after(conn, actor, public_id, res, False, "")


def reject(conn, actor, public_id: str, reason_code: str, note: str | None) -> dict:
    if reason_code not in REJECT_REASONS:
        raise errors.bad_request("invalid_request", "거절 이유를 골라 주세요", fields={"reason_code": "|".join(REJECT_REASONS)})
    res, refund = _act(conn, actor, public_id, "store_rejected", expect_from="paid", reason_code=reason_code, note=_text(note, 200))
    return _after(conn, actor, public_id, res, refund, "store_rejected")


def start_cooking(conn, actor, public_id: str) -> dict:
    res, _ = _act(conn, actor, public_id, "cooking", expect_from="accepted")
    return _after(conn, actor, public_id, res, False, "")


def mark_ready(conn, actor, public_id: str) -> dict:
    res, _ = _act(conn, actor, public_id, "ready", expect_from="cooking")
    return _after(conn, actor, public_id, res, False, "")


def dispatch(conn, actor, public_id: str) -> dict:
    res, _ = _act(conn, actor, public_id, "delivering", expect_from="ready")
    return _after(conn, actor, public_id, res, False, "")


def complete(conn, actor, public_id: str) -> dict:
    """포장: ready → picked_up / 가게 직접 배달: delivering → delivered. 순서를 건너뛰면 409."""
    o = require_order(conn, actor, public_id)
    if o["fulfillment"] == "pickup":
        res, _ = _act(conn, actor, public_id, "picked_up", expect_from="ready")
    else:
        res, _ = _act(conn, actor, public_id, "delivered", expect_from="delivering")
    return _after(conn, actor, public_id, res, False, "")


def cancel(conn, actor, public_id: str, reason_code: str, note: str | None) -> dict:
    """접수 뒤(accepted·cooking·ready) 가게가 취소한다 → 전액 환불(D16). 접수 전 주문은 거절(reject)을 쓴다."""
    if reason_code not in CANCEL_REASONS:
        raise errors.bad_request("invalid_request", "취소 이유를 골라 주세요", fields={"reason_code": "|".join(CANCEL_REASONS)})
    with tx(conn):
        o = require_order(conn, actor, public_id)
        res = order_status.transition(conn, o["id"], "canceled", actor_type="merchant", actor_user_id=actor.user_id, reason_code=reason_code,
                                      note=_text(note, 200), expect_from=("accepted", "cooking", "ready"))
        if o["cancel_request_status"] == "pending":       # 고객의 취소 요청이 걸려 있었으면 같이 정리한다
            _resolve_cancel_request(conn, actor, o, "approved")
        audit.audit(conn, "merchant.order_canceled", actor_user_id=actor.user_id, target_type="order", target_id=o["id"],
                    detail={"from": res["from"], "reason_code": reason_code})
    return _after(conn, actor, public_id, res, S.needs_refund(res["from"], "canceled"), "merchant_canceled")


def _resolve_cancel_request(conn, actor, o, result: str) -> None:
    now = clock.now_iso()
    conn.execute("""UPDATE orders SET cancel_request_status = ?, cancel_request_resolved_at = ?, cancel_request_resolved_by_user_id = ?,
                    updated_at = ? WHERE id = ? AND cancel_request_status = 'pending'""", (result, now, actor.user_id, now, o["id"]))
    aud = events.order_audience(conn, o["id"])
    events.emit(conn, "order.cancel_request_resolved", user_ids=aud["user_ids"], order_id=o["id"],
                payload={"order_id": o["public_id"], "status": result, "is_test": True}, notify=True,
                title="취소 요청이 받아들여졌어요" if result == "approved" else "가게에서 취소 요청을 받지 않았어요",
                body="주문을 취소하고 전액 환불해요" if result == "approved" else "주문은 그대로 진행돼요. 궁금하면 문의를 남겨 주세요")


def resolve_cancel_request(conn, actor, public_id: str, approve: bool, note: str | None) -> dict:
    with tx(conn):
        o = require_order(conn, actor, public_id)
        if o["cancel_request_status"] != "pending":
            raise errors.conflict("no_cancel_request", "처리할 취소 요청이 없어요")
        res = None
        if approve:
            res = order_status.transition(conn, o["id"], "canceled", actor_type="merchant", actor_user_id=actor.user_id,
                                          reason_code="customer_request", note=_text(note, 200) or o["cancel_request_reason"],
                                          expect_from=("accepted", "cooking", "ready"))
        _resolve_cancel_request(conn, actor, o, "approved" if approve else "rejected")
        audit.audit(conn, "merchant.cancel_request_" + ("approved" if approve else "rejected"), actor_user_id=actor.user_id,
                    target_type="order", target_id=o["id"], detail={})
    if res and S.needs_refund(res["from"], "canceled"):
        request_refund(res["order_id"], reason="cancel_request_approved", by_user_id=actor.user_id, conn=conn)
    return merchant_order_view(conn, require_order(conn, actor, public_id))


# ============================================================ 미접수 자동 취소(D22)
def auto_cancel_unaccepted(conn) -> int:
    """결제가 끝난 주문을 음식점이 merchant_accept_timeout_min 안에 접수하지 않으면 취소하고 전액 환불을 맡긴다.
    정리 작업(jobs)이 15초마다 부른다. 취소한 주문 수를 돌려준다."""
    mins = runtime_settings.get(conn, "merchant_accept_timeout_min")
    cutoff = clock.iso(clock.now() - timedelta(minutes=mins))
    ids = [r[0] for r in conn.execute("SELECT id FROM orders WHERE status = 'paid' AND status_changed_at <= ? ORDER BY id", (cutoff,))]
    done = []
    for oid in ids:
        try:
            with tx(conn):
                order_status.transition(conn, oid, "canceled", actor_type="system", reason_code="merchant_no_response",
                                        note="가게가 제한 시간 안에 접수하지 않아 자동 취소", expect_from="paid")
                audit.audit(conn, "merchant.auto_cancel", actor_type="system", target_type="order", target_id=oid, detail={"timeout_min": mins})
            done.append(oid)
        except errors.ApiError:           # 그 사이 가게가 접수했거나 다른 요청이 먼저 바꿨다
            continue
    for oid in done:
        request_refund(oid, reason="merchant_no_response", by_user_id=None, conn=conn)
    return len(done)


jobs.register("merchant.accept_timeout", 15, auto_cancel_unaccepted)


# ============================================================ 판매·정산(테스트 결제 기준)
def _paid_orders(conn, rid: int, lo: str | None, hi: str | None):
    where, params = ["o.restaurant_id = ?", VISIBLE_SQL], [rid]
    if lo:
        where.append("o.created_at >= ?")
        params.append(lo)
    if hi:
        where.append("o.created_at < ?")
        params.append(hi)
    return conn.execute(f"SELECT o.* FROM orders o WHERE {' AND '.join(where)} ORDER BY o.id", params).fetchall()


def _is_refunded(o) -> bool:
    return o["status"] in ("canceled", "store_rejected")


def _sum(rows) -> dict:
    gross = sum(o["total_amount"] for o in rows)
    refund = sum(o["total_amount"] for o in rows if _is_refunded(o))
    return {"order_count": len(rows), "gross_amount": gross, "refund_amount": refund, "net_amount": gross - refund}


def sales(conn, actor, rid: int, *, d_from: str | None, d_to: str | None, group: str = "day") -> dict:
    require_restaurant(conn, actor, rid)
    if group not in ("day", "menu"):
        raise errors.bad_request("invalid_request", "group 은 day / menu 예요", fields={"group": "day|menu"})
    lo, hi = _date_range_utc(d_from, d_to)
    rows = _paid_orders(conn, rid, lo, hi)
    out_rows = []
    if group == "day":
        by: dict[str, list] = {}
        for o in rows:
            by.setdefault(clock.kst(clock.parse(o["created_at"])).date().isoformat(), []).append(o)
        out_rows = [{"date": d, **_sum(v)} for d, v in sorted(by.items())]
    else:
        ok_ids = [o["id"] for o in rows if not _is_refunded(o)]
        agg: dict = {}
        if ok_ids:
            for i in conn.execute(f"SELECT * FROM order_items WHERE order_id IN ({','.join('?' * len(ok_ids))})", ok_ids):
                k = (i["menu_id"], i["menu_name"])
                a = agg.setdefault(k, {"menu_id": i["menu_id"], "name": i["menu_name"], "quantity": 0, "amount": 0})
                a["quantity"] += i["quantity"]
                a["amount"] += i["line_amount"]
        out_rows = sorted(agg.values(), key=lambda a: (-a["amount"], a["name"]))
    return {"summary": _sum(rows), "rows": out_rows, "group": group, "from": d_from, "to": d_to, "is_test": True,
            "note": "테스트 결제 기준이에요. 실제 매출이 아니에요." + (" 메뉴별 금액은 취소·거절된 주문을 뺀 값이고 배달비는 들어 있지 않아요." if group == "menu" else "")}


def settlements(conn, actor, rid: int, month: str | None) -> dict:
    """한 달을 주(월~일) 단위로 나눈 집계. 수수료·실제 정산은 계약 전이라 fee_amount 는 null."""
    require_restaurant(conn, actor, rid)
    if month:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
            raise errors.bad_request("invalid_request", "month 는 YYYY-MM 으로 넣어 주세요", fields={"month": "YYYY-MM"})
        y, m = int(month[:4]), int(month[5:])
    else:
        k = clock.kst()
        y, m = k.year, k.month
    first = date(y, m, 1)
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    out = []
    start = first
    while start <= last:
        end = min(start + timedelta(days=6 - start.weekday()), last)
        lo, hi = _date_range_utc(start.isoformat(), end.isoformat())
        s = _sum(_paid_orders(conn, rid, lo, hi))
        out.append({"period_start": start.isoformat(), "period_end": end.isoformat(), "order_count": s["order_count"],
                    "gross_amount": s["gross_amount"], "refund_amount": s["refund_amount"], "fee_amount": None,
                    "net_amount": s["net_amount"], "is_test": True})
        start = end + timedelta(days=1)
    return {"month": f"{y:04d}-{m:02d}", "settlements": out, "note": SETTLEMENT_NOTE, "is_test": True}


# ============================================================ 고객 문의·리뷰 답글
def _inquiry_view(conn, actor, q, *, with_messages: bool = True) -> dict:
    out = {"id": q["id"], "target": q["target"], "restaurant_id": q["restaurant_id"], "category": q["category"], "title": q["title"],
           "status": q["status"], "created_at": q["created_at"], "updated_at": q["updated_at"], "order_id": None}
    if q["order_id"]:
        r = conn.execute("SELECT public_id FROM orders WHERE id = ?", (q["order_id"],)).fetchone()
        out["order_id"] = r["public_id"] if r else None
    if with_messages:
        msgs = conn.execute("SELECT * FROM inquiry_messages WHERE inquiry_id = ? ORDER BY id", (q["id"],)).fetchall()
        out["messages"] = [{"author_role": x["author_role"], "body": x["body"], "created_at": x["created_at"],
                            "mine": x["author_user_id"] == actor.user_id} for x in msgs]
    return out


def list_inquiries(conn, actor, rid: int, *, status: str | None = None) -> list[dict]:
    require_restaurant(conn, actor, rid)
    sql, params = "SELECT * FROM inquiries WHERE target = 'restaurant' AND restaurant_id = ?", [rid]
    if status:
        sql += " AND status = ?"
        params.append(status)
    rows = conn.execute(sql + " ORDER BY (status = 'open') DESC, id DESC LIMIT 200", params).fetchall()
    return [_inquiry_view(conn, actor, q) for q in rows]


def reply_inquiry(conn, actor, inquiry_id: int, body: str) -> dict:
    text = (body or "").strip()
    if not text or len(text) > 2000:
        raise errors.bad_request("invalid_request", "답변 내용을 넣어 주세요(2000자 이내)", fields={"body": "1~2000자"})
    with tx(conn):
        q = conn.execute(
            """SELECT q.* FROM inquiries q JOIN restaurant_staff s ON s.restaurant_id = q.restaurant_id
               WHERE q.id = ? AND q.target = 'restaurant' AND s.user_id = ?""", (inquiry_id, actor.user_id)).fetchone()
        if not q:
            raise errors.not_found("문의를 찾을 수 없어요")
        if q["status"] == "closed":
            raise errors.conflict("inquiry_closed", "끝난 문의에는 답할 수 없어요")
        now = clock.now_iso()
        conn.execute("INSERT INTO inquiry_messages(inquiry_id, author_user_id, author_role, body, created_at) VALUES (?,?, 'merchant', ?, ?)",
                     (inquiry_id, actor.user_id, text, now))
        conn.execute("UPDATE inquiries SET status = 'answered', updated_at = ? WHERE id = ?", (now, inquiry_id))
        events.emit(conn, "inquiry.message", user_ids=[q["user_id"]], payload={"inquiry_id": inquiry_id}, notify=True,
                    title="가게에서 답변이 왔어요", body="문의에 가게가 답했어요")
        return _inquiry_view(conn, actor, conn.execute("SELECT * FROM inquiries WHERE id = ?", (inquiry_id,)).fetchone())


def _mask_name(name: str | None) -> str:
    n = (name or "").strip()
    return (n[0] + "*" * max(1, len(n) - 1)) if n else "고객"


def reply_review(conn, actor, review_id: int, body: str) -> dict:
    text = (body or "").strip()
    if not text or len(text) > 1000:
        raise errors.bad_request("invalid_request", "답글 내용을 넣어 주세요(1000자 이내)", fields={"body": "1~1000자"})
    with tx(conn):
        rv = conn.execute(
            """SELECT v.*, u.display_name FROM reviews v JOIN restaurant_staff s ON s.restaurant_id = v.restaurant_id
               JOIN users u ON u.id = v.user_id WHERE v.id = ? AND s.user_id = ? AND v.status = 'visible'""",
            (review_id, actor.user_id)).fetchone()
        if not rv:
            raise errors.not_found("리뷰를 찾을 수 없어요")
        now = clock.now_iso()
        conn.execute("UPDATE reviews SET merchant_reply = ?, merchant_replied_at = ?, updated_at = ? WHERE id = ?", (text, now, now, review_id))
        audit.audit(conn, "merchant.review_reply", actor_user_id=actor.user_id, target_type="review", target_id=review_id, detail={})
        o = conn.execute("SELECT public_id FROM orders WHERE id = ?", (rv["order_id"],)).fetchone()
        return {"id": rv["id"], "order_id": o["public_id"] if o else None, "restaurant_id": rv["restaurant_id"],
                "author_name": _mask_name(rv["display_name"]), "rating": rv["rating"], "body": rv["body"], "is_demo": bool(rv["is_demo"]),
                "merchant_reply": text, "merchant_replied_at": now, "created_at": rv["created_at"], "mine": False}
