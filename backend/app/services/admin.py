"""운영자(서비스 관리자) 기능 — 계약 19절. 소유: backend-engineer (T023).

이 파일: 공통 도우미, 입점 신청, 음식점·메뉴 검증, 사용자·가족 관리, 운영 설정, 서비스 지역, 고객 문의, 기록 조회, 개인정보 요청.
주문·결제·장애·지표는 admin_orders.py, 데모 초기화는 admin_demo.py.

규칙
- 라우터가 `require_roles("admin")` 으로 막는다. 여기 함수는 운영자 Actor 를 받는다고 믿는다.
- 다른 사람의 정보를 한 사람 단위로 열면(사용자·가족·주문·문의 상세) access_log 에 한 줄(audit.log_access).
- 운영자가 바꾼 것은 audit_log 에 한 줄. 다른 도메인의 표는 계약에 적힌 범위 안에서만 바꾼다.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from ..core import audit, clock, errors, events, runtime_settings
from ..core.config import HOME_PATHS
from ..core.db import tx
from ..core.deps import Actor

RESTAURANT_STATUSES = ("candidate", "contacted", "onboarding", "partner", "demo")
STATUS_LABELS = {"candidate": "입점 준비 중", "contacted": "입점 준비 중", "onboarding": "입점 준비 중",
                 "partner": "입점 가게", "demo": "데모 가게"}
VERIFY_STATUSES = ("확인됨", "부분확인", "미확인")
APP_OPEN = ("submitted", "reviewing")
PRIVACY_OPEN = ("received", "in_progress")
MAX_LIMIT = 100


# ---------------------------------------------------------------- 공통 도우미
def clamp_limit(limit: int | None, default: int = 30) -> int:
    if limit is None:
        return default
    return max(1, min(MAX_LIMIT, int(limit)))


def _parse_when(v: str, *, end: bool) -> str:
    v = v.strip()
    try:
        if len(v) == 10:                                   # YYYY-MM-DD = 한국 날짜. to 는 그날 끝까지
            d = datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=clock.KST)
            return clock.iso(d + timedelta(days=1) if end else d)
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=clock.UTC)
        return clock.iso(dt)
    except ValueError:
        raise errors.bad_request("invalid_request", "날짜를 YYYY-MM-DD 로 넣어 주세요",
                                 fields={"to" if end else "from": "날짜를 YYYY-MM-DD 로 넣어 주세요"})


def time_range(frm: str | None, to: str | None) -> tuple[str | None, str | None]:
    """(이상, 미만) UTC 글자. 날짜만 주면 한국 날짜 기준이고 to 는 그날을 포함한다."""
    lo = _parse_when(frm, end=False) if frm else None
    hi = _parse_when(to, end=True) if to else None
    return lo, hi


def add_range(where: list, params: list, col: str, lo: str | None, hi: str | None) -> None:
    if lo:
        where.append(f"{col} >= ?")
        params.append(lo)
    if hi:
        where.append(f"{col} < ?")
        params.append(hi)


def page(rows: list, limit: int, fn) -> tuple[list, bool]:
    """limit+1 개를 읽어 has_more 를 정한다."""
    return [fn(r) for r in rows[:limit]], len(rows) > limit


def _user_brief(conn, user_id: int | None) -> dict | None:
    if user_id is None:
        return None
    u = conn.execute("SELECT id, display_name, role FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"id": u["id"], "display_name": u["display_name"], "role": u["role"]} if u else {"id": user_id, "display_name": None, "role": None}


def _jload(s, default=None):
    if s is None:
        return default
    try:
        return json.loads(s)
    except ValueError:
        return default


def _req_text(v, field: str, message: str, max_len: int = 1000) -> str:
    v = (v or "").strip() if isinstance(v, str) else ""
    if not v:
        raise errors.bad_request("invalid_request", message, fields={field: message})
    if len(v) > max_len:
        raise errors.bad_request("invalid_request", f"{max_len}자 이하로 넣어 주세요", fields={field: f"{max_len}자 이하로 넣어 주세요"})
    return v


def _opt_text(v, field: str, max_len: int = 1000) -> str | None:
    if v is None:
        return None
    v = str(v).strip()
    if len(v) > max_len:
        raise errors.bad_request("invalid_request", f"{max_len}자 이하로 넣어 주세요", fields={field: f"{max_len}자 이하로 넣어 주세요"})
    return v or None


# ---------------------------------------------------------------- 음식점 모양
def _open_now(conn, r) -> bool | None:
    """영업 중인지(한국 시간). 영업시간 줄이 없으면 None(모름)."""
    hours = conn.execute("SELECT * FROM restaurant_hours WHERE restaurant_id = ?", (r["id"],)).fetchall()
    if not hours:
        return None
    now = clock.kst()
    hm = now.strftime("%H:%M")
    by_wd = {h["weekday"]: h for h in hours}

    def in_window(h, t: str, prev_day: bool) -> bool:
        if not h or h["closed"] or not h["open_time"] or not h["close_time"]:
            return False
        o, c = h["open_time"], h["close_time"]
        if c > o:                                          # 같은 날 안
            ok = (not prev_day) and o <= t < c
        else:                                              # 다음 날 새벽까지
            ok = (t < c) if prev_day else (t >= o)
        if ok and not prev_day and h["break_start"] and h["break_end"] and h["break_start"] <= t < h["break_end"]:
            return False
        return ok

    wd = now.weekday()
    return in_window(by_wd.get(wd), hm, False) or in_window(by_wd.get((wd - 1) % 7), hm, True)


def restaurant_view(conn, r, *, full: bool = False) -> dict:
    """계약 2절 Restaurant + 운영자 칸(admin_approved, source 전체, 메뉴 검증 집계)."""
    open_now = _open_now(conn, r)
    reason = None
    if r["status"] not in ("partner", "demo"):
        reason = "not_partner"
    elif not r["admin_approved"]:
        reason = "not_approved"
    elif r["open_state"] != "auto":
        reason = "paused"
    elif open_now is None:
        reason = "hours_unknown"
    elif not open_now:
        reason = "closed"
    mc = conn.execute(
        """SELECT count(*) AS n, sum(CASE WHEN coalesce(verify_status, '미확인') = '미확인' THEN 1 ELSE 0 END) AS unverified,
                  sum(CASE WHEN allergen_status = 'unknown' THEN 1 ELSE 0 END) AS allergen_unknown,
                  sum(CASE WHEN price IS NULL THEN 1 ELSE 0 END) AS price_unknown
           FROM menus WHERE restaurant_id = ? AND deleted_at IS NULL""", (r["id"],)).fetchone()
    owners = conn.execute(
        "SELECT u.id, u.display_name, u.login_id FROM restaurant_staff s JOIN users u ON u.id = s.user_id WHERE s.restaurant_id = ? ORDER BY s.created_at",
        (r["id"],)).fetchall()
    out = {
        "id": r["id"], "name": r["name"], "status": r["status"], "status_label": STATUS_LABELS[r["status"]], "is_demo": r["status"] == "demo",
        "category": r["category"], "service_category": r["service_category"], "description": r["description"],
        "road_address": r["road_address"], "phone": r["phone"], "orderable": reason is None, "not_orderable_reason": reason,
        "open_now": open_now, "open_state": r["open_state"], "hours_text": r["hours_text"],
        "delivery_available": None if r["delivery_available"] is None else bool(r["delivery_available"]),
        "takeout_available": None if r["takeout_available"] is None else bool(r["takeout_available"]),
        "min_order_amount": r["min_order_amount"], "delivery_fee": r["delivery_fee"], "prep_minutes_default": r["prep_minutes_default"],
        "demo_auto_progress": bool(r["demo_auto_progress"]), "image_is_example": bool(r["image_is_example"]),
        "admin_approved": bool(r["admin_approved"]), "approved_at": r["approved_at"], "approved_by": _user_brief(conn, r["approved_by_user_id"]),
        "service_area_id": r["service_area_id"], "area_flag": r["area_flag"], "external_ref": r["external_ref"],
        "source": None if not (r["source_url"] or r["verify_status"] or r["source_notes"]) else {
            "url": r["source_url"], "type": r["source_type"], "second_url": r["second_source_url"],
            "verified_date": r["verified_date"], "verify_status": r["verify_status"] or "미확인", "notes": r["source_notes"]},
        "verify_status": r["verify_status"] or ("미확인" if r["status"] != "demo" else None),
        "menu_counts": {"total": mc["n"] or 0, "unverified": mc["unverified"] or 0, "allergen_unknown": mc["allergen_unknown"] or 0,
                        "price_unknown": mc["price_unknown"] or 0},
        "staff": [{"user_id": o["id"], "display_name": o["display_name"], "login_id": o["login_id"]} for o in owners],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }
    if full:
        out["hours"] = [{"weekday": h["weekday"], "open_time": h["open_time"], "close_time": h["close_time"], "break_start": h["break_start"],
                         "break_end": h["break_end"], "closed": bool(h["closed"])}
                        for h in conn.execute("SELECT * FROM restaurant_hours WHERE restaurant_id = ? ORDER BY weekday", (r["id"],))]
        out["status_history"] = [
            {"from_status": h["from_status"], "to_status": h["to_status"], "from_approved": h["from_approved"], "to_approved": h["to_approved"],
             "evidence_note": h["evidence_note"], "application_id": h["application_id"], "by": _user_brief(conn, h["changed_by_user_id"]),
             "created_at": h["created_at"]}
            for h in conn.execute("SELECT * FROM restaurant_status_changes WHERE restaurant_id = ? ORDER BY id", (r["id"],))]
    return out


def _restaurant_or_404(conn, rid: int):
    r = conn.execute("SELECT * FROM restaurants WHERE id = ?", (rid,)).fetchone()
    if not r:
        raise errors.not_found("음식점을 찾을 수 없어요")
    return r


def list_restaurants(conn, *, status=None, q=None, verify_status=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        if status not in RESTAURANT_STATUSES:
            raise errors.bad_request(fields={"status": "없는 상태예요"})
        where.append("status = ?")
        p.append(status)
    if q:
        where.append("(name LIKE ? OR coalesce(road_address, '') LIKE ?)")
        p += [f"%{q.strip()}%"] * 2
    if verify_status:
        if verify_status not in VERIFY_STATUSES:
            raise errors.bad_request(fields={"verify_status": "확인됨·부분확인·미확인 가운데 하나예요"})
        where.append("coalesce(verify_status, '미확인') = ?")
        p.append(verify_status)
    if before:
        where.append("id < ?")
        p.append(int(before))
    rows = conn.execute(f"SELECT * FROM restaurants WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda r: restaurant_view(conn, r))
    return {"restaurants": items, "has_more": more}


def get_restaurant(conn, rid: int) -> dict:
    return {"restaurant": restaurant_view(conn, _restaurant_or_404(conn, rid), full=True)}


def _record_status_change(conn, r, *, to_status, to_approved, evidence, by, application_id=None) -> None:
    conn.execute(
        """INSERT INTO restaurant_status_changes(restaurant_id, from_status, to_status, from_approved, to_approved, evidence_note,
                                                 application_id, changed_by_user_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (r["id"], r["status"], to_status, r["admin_approved"], to_approved, evidence, application_id, by, clock.now_iso()))


def update_restaurant(conn, actor: Actor, rid: int, body: dict) -> dict:
    """상태·운영자 승인·검증 상태·출처 메모. partner 는 제휴 근거 메모가 있어야 하고, demo 는 시드로만 만든다."""
    with tx(conn):
        r = _restaurant_or_404(conn, rid)
        sets, params, detail = [], [], {}
        new_status = body.get("status")
        evidence = _opt_text(body.get("evidence_note"), "evidence_note")
        if "source_notes" in body:
            notes = _opt_text(body.get("source_notes"), "source_notes", 2000)
            sets.append("source_notes = ?")
            params.append(notes)
            detail["source_notes_changed"] = True
        if new_status is not None and new_status != r["status"]:
            if new_status not in RESTAURANT_STATUSES:
                raise errors.bad_request(fields={"status": "없는 상태예요"})
            if new_status == "demo":
                raise errors.bad_request("invalid_request", "데모 가게는 시드로만 만들어요", fields={"status": "데모 가게는 시드로만 만들어요"})
            if r["status"] == "demo":
                raise errors.conflict("demo_restaurant", "데모 가게의 상태는 바꿀 수 없어요")
            if new_status == "partner" and not (evidence or (body.get("source_notes") or "").strip()):
                raise errors.conflict("partner_requires_evidence", "입점 가게로 바꾸려면 제휴 근거 메모가 필요해요(계약·동의를 확인한 내용)")
            sets.append("status = ?")
            params.append(new_status)
            detail["status"] = [r["status"], new_status]
        approved = r["admin_approved"]
        if "admin_approved" in body and body["admin_approved"] is not None and int(bool(body["admin_approved"])) != r["admin_approved"]:
            approved = int(bool(body["admin_approved"]))
            sets.append("admin_approved = ?")
            params.append(approved)
            if approved:
                sets += ["approved_at = ?", "approved_by_user_id = ?"]
                params += [clock.now_iso(), actor.user_id]
            detail["admin_approved"] = [bool(r["admin_approved"]), bool(approved)]
        if body.get("verify_status") is not None:
            if body["verify_status"] not in VERIFY_STATUSES:
                raise errors.bad_request(fields={"verify_status": "확인됨·부분확인·미확인 가운데 하나예요"})
            sets += ["verify_status = ?"]
            params.append(body["verify_status"])
            if body["verify_status"] != "미확인":
                sets.append("verified_date = ?")
                params.append(clock.kst().strftime("%Y-%m-%d"))
            detail["verify_status"] = [r["verify_status"], body["verify_status"]]
        if not sets:
            return {"restaurant": restaurant_view(conn, r, full=True)}
        if "status" in detail or "admin_approved" in detail:
            _record_status_change(conn, r, to_status=new_status if "status" in detail else r["status"], to_approved=approved,
                                  evidence=evidence, by=actor.user_id)
        sets.append("updated_at = ?")
        params.append(clock.now_iso())
        conn.execute(f"UPDATE restaurants SET {', '.join(sets)} WHERE id = ?", params + [rid])
        if evidence:
            detail["evidence_given"] = True
        audit.audit(conn, "admin.restaurant.update", actor_user_id=actor.user_id, target_type="restaurant", target_id=rid, detail=detail)
        return {"restaurant": restaurant_view(conn, _restaurant_or_404(conn, rid), full=True)}


# ---------------------------------------------------------------- 메뉴 검증
def menu_view(conn, m) -> dict:
    return {
        "id": m["id"], "restaurant_id": m["restaurant_id"], "code": m["code"], "name": m["name"], "description": m["description"],
        "price": m["price"], "food_category": m["food_category"], "tags": _jload(m["tags_json"], []),
        "allergens": _jload(m["allergens_json"]), "allergen_status": m["allergen_status"], "ingredients_text": m["ingredients_text"],
        "is_available": bool(m["is_available"]), "sold_out": bool(m["sold_out"]), "deleted": m["deleted_at"] is not None,
        "image_is_example": bool(m["image_is_example"]),
        "source": None if not (m["source_url"] or m["verify_status"]) else {
            "url": m["source_url"], "type": m["source_type"], "verified_date": m["verified_date"],
            "verify_status": m["verify_status"] or "미확인", "price_note": m["price_note"], "notes": m["source_notes"]},
        "verify_status": m["verify_status"] or "미확인", "updated_at": m["updated_at"],
    }


def list_menus(conn, rid: int) -> dict:
    _restaurant_or_404(conn, rid)
    rows = conn.execute("SELECT * FROM menus WHERE restaurant_id = ? ORDER BY deleted_at IS NOT NULL, sort_order, id", (rid,)).fetchall()
    return {"menus": [menu_view(conn, m) for m in rows]}


def _clean_allergens(v) -> list[str]:
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v) or len(v) > 30:
        raise errors.bad_request(fields={"allergens": "재료 이름 목록으로 넣어 주세요(정보 없음은 null)"})
    out = []
    for x in v:
        x = x.strip()
        if not x or len(x) > 30:
            raise errors.bad_request(fields={"allergens": "재료 이름을 다시 확인해 주세요"})
        if x not in out:
            out.append(x)
    return out


def update_menu(conn, actor: Actor, menu_id: int, body: dict) -> dict:
    with tx(conn):
        m = conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone()
        if not m:
            raise errors.not_found("메뉴를 찾을 수 없어요")
        sets, params, detail = [], [], {}
        if body.get("verify_status") is not None:
            if body["verify_status"] not in VERIFY_STATUSES:
                raise errors.bad_request(fields={"verify_status": "확인됨·부분확인·미확인 가운데 하나예요"})
            sets.append("verify_status = ?")
            params.append(body["verify_status"])
            if body["verify_status"] != "미확인":
                sets.append("verified_date = ?")
                params.append(clock.kst().strftime("%Y-%m-%d"))
            detail["verify_status"] = [m["verify_status"], body["verify_status"]]
        if "allergens" in body:
            if body["allergens"] is None:
                sets += ["allergens_json = NULL", "allergen_status = 'unknown'"]
            else:
                sets += ["allergens_json = ?", "allergen_status = 'declared'"]
                params.append(json.dumps(_clean_allergens(body["allergens"]), ensure_ascii=False))
            detail["allergen_list_changed"] = True               # 목록 원문은 감사 기록에 넣지 않는다
        if body.get("is_available") is not None:
            sets.append("is_available = ?")
            params.append(int(bool(body["is_available"])))
            detail["is_available"] = bool(body["is_available"])
        if not sets:
            return {"menu": menu_view(conn, m)}
        sets.append("updated_at = ?")
        params.append(clock.now_iso())
        conn.execute(f"UPDATE menus SET {', '.join(sets)} WHERE id = ?", params + [menu_id])
        audit.audit(conn, "admin.menu.update", actor_user_id=actor.user_id, target_type="menu", target_id=menu_id, detail=detail)
        events.emit(conn, "menu.changed", restaurant_id=m["restaurant_id"], payload={"restaurant_id": m["restaurant_id"], "menu_id": menu_id})
        return {"menu": menu_view(conn, conn.execute("SELECT * FROM menus WHERE id = ?", (menu_id,)).fetchone())}


# ---------------------------------------------------------------- 입점 신청
def application_view(conn, a) -> dict:
    return {"id": a["id"], "applicant": _user_brief(conn, a["applicant_user_id"]), "restaurant_id": a["restaurant_id"],
            "business_name": a["business_name"], "owner_name": a["owner_name"], "phone": a["phone"], "road_address": a["road_address"],
            "category": a["category"], "message": a["message"], "status": a["status"], "review_note": a["review_note"],
            "reviewed_by": _user_brief(conn, a["reviewed_by_user_id"]), "created_at": a["created_at"], "updated_at": a["updated_at"]}


def list_applications(conn, *, status=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        where.append("status = ?")
        p.append(status)
    if before:
        where.append("id < ?")
        p.append(int(before))
    rows = conn.execute(f"SELECT * FROM merchant_applications WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda a: application_view(conn, a))
    return {"applications": items, "has_more": more}


def _application_or_404(conn, app_id: int):
    a = conn.execute("SELECT * FROM merchant_applications WHERE id = ?", (app_id,)).fetchone()
    if not a:
        raise errors.not_found("입점 신청을 찾을 수 없어요")
    return a


def approve_application(conn, actor: Actor, app_id: int, note: str | None) -> dict:
    """승인: 목록의 candidate 가게면 그 가게를, 아니면 새 가게를 onboarding 으로 두고 신청자를 가게 계정(owner)으로 연결한다.
    주문을 받으려면 운영자가 따로 partner(제휴 근거 필요) + admin_approved 로 바꿔야 한다(계약 12절)."""
    from .. import seed                    # 주소 글자 → 서비스 지역(같은 규칙을 쓴다)
    note = _opt_text(note, "note")
    with tx(conn):
        a = _application_or_404(conn, app_id)
        if a["status"] not in APP_OPEN:
            raise errors.conflict("application_not_pending", "이미 처리한 신청이에요")
        u = conn.execute("SELECT * FROM users WHERE id = ?", (a["applicant_user_id"],)).fetchone()
        if not u or u["role"] != "merchant" or u["status"] != "active":
            raise errors.conflict("applicant_not_merchant", "신청한 계정이 음식점 계정이 아니거나 쓸 수 없는 상태예요")
        now = clock.now_iso()
        if a["restaurant_id"]:
            r = _restaurant_or_404(conn, a["restaurant_id"])
            if r["status"] == "demo":
                raise errors.conflict("demo_restaurant", "데모 가게에는 입점 신청을 연결할 수 없어요")
            other = conn.execute("SELECT 1 FROM restaurant_staff WHERE restaurant_id = ? AND user_id <> ? AND staff_role = 'owner'",
                                 (r["id"], u["id"])).fetchone()
            if other:
                raise errors.conflict("restaurant_has_owner", "이 가게에는 이미 연결된 사장님 계정이 있어요")
            rid = r["id"]
            if r["status"] in ("candidate", "contacted"):
                _record_status_change(conn, r, to_status="onboarding", to_approved=r["admin_approved"], evidence=None, by=actor.user_id,
                                      application_id=app_id)
                conn.execute("UPDATE restaurants SET status = 'onboarding', updated_at = ? WHERE id = ?", (now, rid))
        else:
            rid = conn.execute(
                """INSERT INTO restaurants(name, status, admin_approved, category, phone, road_address, service_area_id, created_at, updated_at)
                   VALUES (?, 'onboarding', 0, ?, ?, ?, ?, ?, ?)""",
                (a["business_name"], a["category"], a["phone"], a["road_address"], seed.service_area_in_text(conn, a["road_address"]),
                 now, now)).lastrowid
            conn.execute(
                """INSERT INTO restaurant_status_changes(restaurant_id, from_status, to_status, from_approved, to_approved, application_id,
                                                         changed_by_user_id, created_at) VALUES (?, NULL, 'onboarding', NULL, 0, ?, ?, ?)""",
                (rid, app_id, actor.user_id, now))
        conn.execute("INSERT OR IGNORE INTO restaurant_staff(restaurant_id, user_id, staff_role, created_at) VALUES (?,?, 'owner', ?)",
                     (rid, u["id"], now))
        conn.execute("UPDATE merchant_applications SET status = 'approved', restaurant_id = ?, reviewed_by_user_id = ?, review_note = ?, updated_at = ? WHERE id = ?",
                     (rid, actor.user_id, note, now, app_id))
        audit.audit(conn, "admin.application.approve", actor_user_id=actor.user_id, target_type="merchant_application", target_id=app_id,
                    detail={"restaurant_id": rid})
        events.emit(conn, "merchant.application_updated", user_ids=[u["id"]], payload={"application_id": app_id, "status": "approved"},
                    notify=True, title="입점 신청이 승인됐어요", body="가게 정보와 메뉴를 등록해 주세요. 운영자 확인 뒤 주문을 받을 수 있어요")
        return {"application": application_view(conn, _application_or_404(conn, app_id)),
                "restaurant": restaurant_view(conn, _restaurant_or_404(conn, rid))}


def reject_application(conn, actor: Actor, app_id: int, note: str | None) -> dict:
    note = _req_text(note, "note", "거절 사유를 적어 주세요(신청자에게 보여요)")
    with tx(conn):
        a = _application_or_404(conn, app_id)
        if a["status"] not in APP_OPEN:
            raise errors.conflict("application_not_pending", "이미 처리한 신청이에요")
        conn.execute("UPDATE merchant_applications SET status = 'rejected', reviewed_by_user_id = ?, review_note = ?, updated_at = ? WHERE id = ?",
                     (actor.user_id, note, clock.now_iso(), app_id))
        audit.audit(conn, "admin.application.reject", actor_user_id=actor.user_id, target_type="merchant_application", target_id=app_id)
        events.emit(conn, "merchant.application_updated", user_ids=[a["applicant_user_id"]], payload={"application_id": app_id, "status": "rejected"},
                    notify=True, title="입점 신청이 거절됐어요", body="신청 화면에서 사유를 확인해 주세요")
        return {"application": application_view(conn, _application_or_404(conn, app_id))}


# ---------------------------------------------------------------- 사용자·가족
def _family_of(conn, user_id: int) -> dict | None:
    m = conn.execute(
        """SELECT m.id, m.family_id, m.member_role, m.status, f.name FROM family_members m JOIN families f ON f.id = m.family_id
           WHERE m.user_id = ? AND m.status <> 'unlinked'""", (user_id,)).fetchone()
    return {"id": m["family_id"], "name": m["name"], "member_id": m["id"], "member_role": m["member_role"], "link_status": m["status"]} if m else None


def user_view(conn, u, *, full: bool = False) -> dict:
    out = {"id": u["id"], "role": u["role"], "login_id": u["login_id"], "display_name": u["display_name"],
           "child_age_band": u["child_age_band"], "managed": bool(u["managed"]), "is_demo": bool(u["is_demo"]),
           "home_path": HOME_PATHS[u["role"]], "created_at": u["created_at"], "status": u["status"], "family": _family_of(conn, u["id"])}
    if full:
        now = clock.now_iso()
        out["active_sessions"] = conn.execute(
            "SELECT count(*) FROM sessions WHERE user_id = ? AND revoked_at IS NULL AND expires_at > ? AND idle_expires_at > ?",
            (u["id"], now, now)).fetchone()[0]
        out["order_count"] = conn.execute("SELECT count(*) FROM orders WHERE user_id = ? OR placed_by_user_id = ?", (u["id"], u["id"])).fetchone()[0]
        out["restaurants"] = [{"id": r["id"], "name": r["name"]} for r in conn.execute(
            "SELECT r.id, r.name FROM restaurant_staff s JOIN restaurants r ON r.id = s.restaurant_id WHERE s.user_id = ?", (u["id"],))]
        out["suspensions"] = [
            {"reason": s["reason"], "suspended_by": _user_brief(conn, s["suspended_by_user_id"]), "suspended_at": s["suspended_at"],
             "restore_reason": s["restore_reason"], "restored_by": _user_brief(conn, s["restored_by_user_id"]), "restored_at": s["restored_at"]}
            for s in conn.execute("SELECT * FROM user_suspensions WHERE user_id = ? ORDER BY id DESC", (u["id"],))]
    return out


def _user_or_404(conn, user_id: int):
    u = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not u:
        raise errors.not_found("사용자를 찾을 수 없어요")
    return u


def list_users(conn, *, role=None, q=None, status=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if role:
        if role not in HOME_PATHS:
            raise errors.bad_request(fields={"role": "없는 역할이에요"})
        where.append("role = ?")
        p.append(role)
    if status:
        if status not in ("active", "suspended", "deleted"):
            raise errors.bad_request(fields={"status": "active·suspended·deleted 가운데 하나예요"})
        where.append("status = ?")
        p.append(status)
    if q:
        where.append("(display_name LIKE ? OR coalesce(login_id, '') LIKE ?)")
        p += [f"%{q.strip()}%"] * 2
    if before:
        where.append("id < ?")
        p.append(int(before))
    rows = conn.execute(f"SELECT * FROM users WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda u: user_view(conn, u))
    return {"users": items, "has_more": more}


def get_user(conn, actor: Actor, user_id: int) -> dict:
    u = _user_or_404(conn, user_id)
    with tx(conn):
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=user_id, scope="account",
                         action="view", resource=f"admin.user:{user_id}")
    return {"user": user_view(conn, u, full=True)}


def suspend_user(conn, actor: Actor, user_id: int, reason: str | None) -> dict:
    from . import auth
    reason = _req_text(reason, "reason", "정지 사유를 적어 주세요", 500)
    with tx(conn):
        u = _user_or_404(conn, user_id)
        if u["id"] == actor.user_id:
            raise errors.conflict("cannot_suspend_self", "자기 계정은 정지할 수 없어요")
        if u["status"] == "deleted":
            raise errors.conflict("user_deleted", "삭제된 계정이에요")
        if u["status"] == "suspended":
            raise errors.conflict("already_suspended", "이미 정지된 계정이에요")
        now = clock.now_iso()
        conn.execute("UPDATE users SET status = 'suspended', updated_at = ? WHERE id = ?", (now, user_id))
        n = auth.revoke_sessions(conn, user_id, "admin")
        conn.execute("INSERT INTO user_suspensions(user_id, reason, suspended_by_user_id, suspended_at) VALUES (?,?,?,?)",
                     (user_id, reason, actor.user_id, now))
        audit.audit(conn, "admin.user.suspend", actor_user_id=actor.user_id, target_type="user", target_id=user_id,
                    detail={"revoked_sessions": n, "role": u["role"]})
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=user_id, scope="account",
                         action="update", resource=f"admin.user.suspend:{user_id}")
        return {"user": user_view(conn, _user_or_404(conn, user_id), full=True), "revoked_sessions": n}


def restore_user(conn, actor: Actor, user_id: int, reason: str | None) -> dict:
    reason = _req_text(reason, "reason", "복구 사유를 적어 주세요", 500)
    with tx(conn):
        u = _user_or_404(conn, user_id)
        if u["status"] != "suspended":
            raise errors.conflict("not_suspended", "정지된 계정이 아니에요")
        now = clock.now_iso()
        conn.execute("UPDATE users SET status = 'active', updated_at = ? WHERE id = ?", (now, user_id))
        conn.execute("UPDATE user_suspensions SET restore_reason = ?, restored_by_user_id = ?, restored_at = ? WHERE user_id = ? AND restored_at IS NULL",
                     (reason, actor.user_id, now, user_id))
        audit.audit(conn, "admin.user.restore", actor_user_id=actor.user_id, target_type="user", target_id=user_id)
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=user_id, scope="account",
                         action="update", resource=f"admin.user.restore:{user_id}")
        return {"user": user_view(conn, _user_or_404(conn, user_id), full=True)}


def list_families(conn, *, q=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if q:
        where.append("(f.name LIKE ? OR u.display_name LIKE ?)")
        p += [f"%{q.strip()}%"] * 2
    if before:
        where.append("f.id < ?")
        p.append(int(before))
    rows = conn.execute(
        f"""SELECT f.*, u.display_name AS g_name, u.status AS g_status,
                   (SELECT count(*) FROM family_members m WHERE m.family_id = f.id AND m.member_role <> 'guardian' AND m.status <> 'unlinked') AS member_count
            FROM families f JOIN users u ON u.id = f.owner_user_id WHERE {' AND '.join(where)} ORDER BY f.id DESC LIMIT ?""", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda f: {"id": f["id"], "name": f["name"], "member_count": f["member_count"], "created_at": f["created_at"],
                                               "guardian": {"user_id": f["owner_user_id"], "display_name": f["g_name"], "status": f["g_status"]}})
    return {"families": items, "has_more": more}


def get_family(conn, actor: Actor, family_id: int) -> dict:
    f = conn.execute("SELECT * FROM families WHERE id = ?", (family_id,)).fetchone()
    if not f:
        raise errors.not_found("가족을 찾을 수 없어요")
    rows = conn.execute(
        """SELECT m.*, u.display_name, u.role, u.status AS user_status, u.child_age_band, u.is_demo FROM family_members m
           JOIN users u ON u.id = m.user_id WHERE m.family_id = ? ORDER BY m.id""", (family_id,)).fetchall()
    with tx(conn):
        for m in rows:
            audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=m["user_id"], scope="account",
                             action="view", resource=f"admin.family:{family_id}")
    g = _user_brief(conn, f["owner_user_id"])
    return {"family": {
        "id": f["id"], "name": f["name"], "created_at": f["created_at"], "guardian": {"user_id": g["id"], "display_name": g["display_name"]},
        "members": [{"member_id": m["id"], "user_id": m["user_id"], "member_role": m["member_role"], "display_name": m["display_name"],
                     "relation_label": m["relation_label"], "child_age_band": m["child_age_band"], "link_status": m["status"],
                     "user_status": m["user_status"], "is_demo": bool(m["is_demo"]), "created_at": m["created_at"],
                     "consented_at": m["consented_at"], "unlinked_at": m["unlinked_at"]} for m in rows]}}


# ---------------------------------------------------------------- 운영 설정·서비스 지역
def get_settings(conn) -> dict:
    return {"settings": runtime_settings.all_(conn), "defaults": dict(runtime_settings.DEFAULTS)}


def put_settings(conn, actor: Actor, body: dict) -> dict:
    with tx(conn):
        before = runtime_settings.all_(conn)
        changed = {}
        for k, v in body.items():
            if v is None:
                continue
            runtime_settings.set_(conn, k, v, actor.user_id)
            if before.get(k) != v:
                changed[k] = [before.get(k), v]
        if changed:
            audit.audit(conn, "admin.settings.update", actor_user_id=actor.user_id, target_type="app_settings", target_id="runtime",
                        detail={"changed": changed})
        return {"settings": runtime_settings.all_(conn), "changed": sorted(changed)}


def _area_view(r) -> dict:
    return {"id": r["id"], "sigungu": r["sigungu"], "dong": r["dong"], "note": r["note"], "active": bool(r["active"])}


def list_areas(conn) -> dict:
    return {"areas": [_area_view(r) for r in conn.execute("SELECT * FROM service_areas ORDER BY active DESC, sigungu, dong")]}


def create_area(conn, actor: Actor, body: dict) -> dict:
    sigungu = _req_text(body.get("sigungu"), "sigungu", "구 이름을 넣어 주세요", 20)
    dong = _req_text(body.get("dong"), "dong", "동 이름을 넣어 주세요", 20)
    with tx(conn):
        if conn.execute("SELECT 1 FROM service_areas WHERE sigungu = ? AND dong = ?", (sigungu, dong)).fetchone():
            raise errors.conflict("service_area_exists", "이미 있는 동이에요")
        aid = conn.execute("INSERT INTO service_areas(sigungu, dong, note, active) VALUES (?,?,?,?)",
                           (sigungu, dong, _opt_text(body.get("note"), "note", 200),
                            1 if body.get("active") is None else int(bool(body["active"])))).lastrowid
        audit.audit(conn, "admin.service_area.create", actor_user_id=actor.user_id, target_type="service_area", target_id=aid,
                    detail={"sigungu": sigungu, "dong": dong})
        out = list_areas(conn)
        out["area"] = _area_view(conn.execute("SELECT * FROM service_areas WHERE id = ?", (aid,)).fetchone())
        return out


def update_area(conn, actor: Actor, area_id: int, body: dict) -> dict:
    with tx(conn):
        a = conn.execute("SELECT * FROM service_areas WHERE id = ?", (area_id,)).fetchone()
        if not a:
            raise errors.not_found("서비스 지역을 찾을 수 없어요")
        sigungu = _req_text(body["sigungu"], "sigungu", "구 이름을 넣어 주세요", 20) if body.get("sigungu") is not None else a["sigungu"]
        dong = _req_text(body["dong"], "dong", "동 이름을 넣어 주세요", 20) if body.get("dong") is not None else a["dong"]
        active = a["active"] if body.get("active") is None else int(bool(body["active"]))
        note = _opt_text(body["note"], "note", 200) if "note" in body else a["note"]
        if conn.execute("SELECT 1 FROM service_areas WHERE sigungu = ? AND dong = ? AND id <> ?", (sigungu, dong, area_id)).fetchone():
            raise errors.conflict("service_area_exists", "이미 있는 동이에요")
        conn.execute("UPDATE service_areas SET sigungu = ?, dong = ?, active = ?, note = ? WHERE id = ?", (sigungu, dong, active, note, area_id))
        audit.audit(conn, "admin.service_area.update", actor_user_id=actor.user_id, target_type="service_area", target_id=area_id,
                    detail={"sigungu": sigungu, "dong": dong, "active": bool(active)})
        out = list_areas(conn)
        out["area"] = _area_view(conn.execute("SELECT * FROM service_areas WHERE id = ?", (area_id,)).fetchone())
        return out


# ---------------------------------------------------------------- 고객 문의
def _inquiry_view(conn, i, *, messages: bool) -> dict:
    out = {"id": i["id"], "user": _user_brief(conn, i["user_id"]), "target": i["target"], "restaurant_id": i["restaurant_id"],
           "order_id": None, "category": i["category"], "title": i["title"], "status": i["status"],
           "created_at": i["created_at"], "updated_at": i["updated_at"]}
    if i["order_id"]:
        o = conn.execute("SELECT public_id FROM orders WHERE id = ?", (i["order_id"],)).fetchone()
        out["order_id"] = o["public_id"] if o else None
    cnt = conn.execute("SELECT count(*), max(created_at) FROM inquiry_messages WHERE inquiry_id = ?", (i["id"],)).fetchone()
    out["message_count"], out["last_message_at"] = cnt[0], cnt[1]
    if messages:
        out["messages"] = [{"author_role": m["author_role"], "author": _user_brief(conn, m["author_user_id"]), "body": m["body"],
                            "created_at": m["created_at"]}
                           for m in conn.execute("SELECT * FROM inquiry_messages WHERE inquiry_id = ? ORDER BY id", (i["id"],))]
    return out


def list_inquiries(conn, *, status=None, target=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        where.append("status = ?")
        p.append(status)
    if target:
        where.append("target = ?")
        p.append(target)
    if before:
        where.append("id < ?")
        p.append(int(before))
    rows = conn.execute(f"SELECT * FROM inquiries WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda i: _inquiry_view(conn, i, messages=False))
    counts = {r[0]: r[1] for r in conn.execute("SELECT status, count(*) FROM inquiries GROUP BY status")}
    return {"inquiries": items, "has_more": more, "counts": {k: counts.get(k, 0) for k in ("open", "answered", "closed")}}


def _inquiry_or_404(conn, inquiry_id: int):
    i = conn.execute("SELECT * FROM inquiries WHERE id = ?", (inquiry_id,)).fetchone()
    if not i:
        raise errors.not_found("문의를 찾을 수 없어요")
    return i


def get_inquiry(conn, actor: Actor, inquiry_id: int) -> dict:
    i = _inquiry_or_404(conn, inquiry_id)
    with tx(conn):
        audit.log_access(conn, actor_user_id=actor.user_id, actor_role="admin", subject_user_id=i["user_id"], scope="account",
                         action="view", resource=f"admin.inquiry:{inquiry_id}")
    return {"inquiry": _inquiry_view(conn, i, messages=True)}


def reply_inquiry(conn, actor: Actor, inquiry_id: int, body: str | None) -> dict:
    text = _req_text(body, "body", "답변 내용을 넣어 주세요", 2000)
    with tx(conn):
        i = _inquiry_or_404(conn, inquiry_id)
        if i["status"] == "closed":
            raise errors.conflict("inquiry_closed", "닫힌 문의예요")
        now = clock.now_iso()
        conn.execute("INSERT INTO inquiry_messages(inquiry_id, author_user_id, author_role, body, created_at) VALUES (?,?, 'admin', ?, ?)",
                     (inquiry_id, actor.user_id, text, now))
        conn.execute("UPDATE inquiries SET status = 'answered', updated_at = ? WHERE id = ?", (now, inquiry_id))
        audit.audit(conn, "admin.inquiry.reply", actor_user_id=actor.user_id, target_type="inquiry", target_id=inquiry_id)
        events.emit(conn, "inquiry.message", user_ids=[i["user_id"]], payload={"inquiry_id": inquiry_id}, notify=True,
                    title="문의에 답변이 왔어요", body=i["title"][:40])
        if i["target"] == "restaurant" and i["restaurant_id"]:
            events.emit(conn, "inquiry.message", restaurant_id=i["restaurant_id"], payload={"inquiry_id": inquiry_id})
        return {"inquiry": _inquiry_view(conn, _inquiry_or_404(conn, inquiry_id), messages=True)}


def close_inquiry(conn, actor: Actor, inquiry_id: int) -> dict:
    with tx(conn):
        i = _inquiry_or_404(conn, inquiry_id)
        if i["status"] == "closed":
            raise errors.conflict("inquiry_closed", "이미 닫힌 문의예요")
        conn.execute("UPDATE inquiries SET status = 'closed', updated_at = ? WHERE id = ?", (clock.now_iso(), inquiry_id))
        audit.audit(conn, "admin.inquiry.close", actor_user_id=actor.user_id, target_type="inquiry", target_id=inquiry_id)
        events.emit(conn, "inquiry.message", user_ids=[i["user_id"]], payload={"inquiry_id": inquiry_id, "status": "closed"})
        return {"inquiry": _inquiry_view(conn, _inquiry_or_404(conn, inquiry_id), messages=True)}


# ---------------------------------------------------------------- 접근 기록·감사 기록
def _log_filters(subject_user_id, actor_user_id, action, frm, to, before, *, subject_col: str | None):
    where, p = ["1=1"], []
    if subject_user_id is not None and subject_col:
        where.append(f"{subject_col} = ?")
        p.append(int(subject_user_id))
    if actor_user_id is not None:
        where.append("actor_user_id = ?")
        p.append(int(actor_user_id))
    if action:
        where.append("action = ?" if subject_col else "action LIKE ?")
        p.append(action if subject_col else action.rstrip("*") + "%")
    lo, hi = time_range(frm, to)
    add_range(where, p, "created_at", lo, hi)
    if before:
        where.append("id < ?")
        p.append(int(before))
    return where, p


def access_log(conn, *, subject_user_id=None, actor_user_id=None, action=None, frm=None, to=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = _log_filters(subject_user_id, actor_user_id, action, frm, to, before, subject_col="subject_user_id")
    rows = conn.execute(f"SELECT * FROM access_log WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda r: {
        "id": r["id"], "actor": _user_brief(conn, r["actor_user_id"]), "actor_role": r["actor_role"], "subject": _user_brief(conn, r["subject_user_id"]),
        "scope": r["scope"], "action": r["action"], "resource": r["resource"], "via": r["via"], "created_at": r["created_at"]})
    return {"entries": items, "has_more": more}


def audit_log(conn, *, subject_user_id=None, actor_user_id=None, action=None, frm=None, to=None, limit=None, before=None) -> dict:
    """감사 기록. action 은 앞부분 일치('admin.' → 운영자가 한 일 전부). subject_user_id 는 대상이 사용자인 줄."""
    limit = clamp_limit(limit, 50)
    where, p = _log_filters(None, actor_user_id, action, frm, to, before, subject_col=None)
    if subject_user_id is not None:
        where.append("target_type = 'user' AND target_id = ?")
        p.append(str(int(subject_user_id)))
    rows = conn.execute(f"SELECT * FROM audit_log WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda r: {
        "id": r["id"], "actor": _user_brief(conn, r["actor_user_id"]), "actor_type": r["actor_type"], "action": r["action"],
        "target_type": r["target_type"], "target_id": r["target_id"], "detail": _jload(r["detail_json"], {}), "created_at": r["created_at"]})
    return {"entries": items, "has_more": more}


# ---------------------------------------------------------------- 개인정보 요청(열람·정정·삭제 등)
def _privacy_view(conn, r) -> dict:
    open_ = r["status"] in PRIVACY_OPEN
    return {"id": r["id"], "user": _user_brief(conn, r["user_id"]), "kind": r["kind"], "detail": r["detail"], "status": r["status"],
            "received_at": r["received_at"], "due_at": r["due_at"], "completed_at": r["completed_at"], "result_note": r["result_note"],
            "handled_by": _user_brief(conn, r["handled_by_user_id"]), "overdue": open_ and clock.now_iso() > r["due_at"]}


def list_privacy_requests(conn, *, status=None, overdue=None, limit=None, before=None) -> dict:
    limit = clamp_limit(limit, 50)
    where, p = ["1=1"], []
    if status:
        where.append("status = ?")
        p.append(status)
    if overdue:
        where.append("status IN ('received','in_progress') AND due_at < ?")
        p.append(clock.now_iso())
    if before:
        where.append("id < ?")
        p.append(int(before))
    rows = conn.execute(f"SELECT * FROM privacy_requests WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", p + [limit + 1]).fetchall()
    items, more = page(rows, limit, lambda r: _privacy_view(conn, r))
    n_over = conn.execute("SELECT count(*) FROM privacy_requests WHERE status IN ('received','in_progress') AND due_at < ?",
                          (clock.now_iso(),)).fetchone()[0]
    return {"requests": items, "has_more": more, "overdue_count": n_over}


def resolve_privacy_request(conn, actor: Actor, req_id: int, result: str, note: str | None) -> dict:
    note = _req_text(note, "result_note", "처리 결과를 적어 주세요(요청한 분에게 보여요)", 2000)
    with tx(conn):
        r = conn.execute("SELECT * FROM privacy_requests WHERE id = ?", (req_id,)).fetchone()
        if not r:
            raise errors.not_found("요청을 찾을 수 없어요")
        if r["status"] not in PRIVACY_OPEN:
            raise errors.conflict("privacy_request_closed", "이미 처리한 요청이에요")
        now = clock.now_iso()
        conn.execute("UPDATE privacy_requests SET status = ?, completed_at = ?, result_note = ?, handled_by_user_id = ? WHERE id = ?",
                     (result, now, note, actor.user_id, req_id))
        audit.audit(conn, f"admin.privacy_request.{'complete' if result == 'completed' else 'reject'}", actor_user_id=actor.user_id,
                    target_type="privacy_request", target_id=req_id, detail={"kind": r["kind"], "overdue": now > r["due_at"]})
        events.emit(conn, "privacy.request_updated", user_ids=[r["user_id"]], payload={"request_id": req_id, "status": result}, notify=True,
                    title="개인정보 요청을 처리했어요" if result == "completed" else "개인정보 요청을 처리하지 못했어요",
                    body="요청 화면에서 결과를 확인해 주세요")
        return {"request": _privacy_view(conn, conn.execute("SELECT * FROM privacy_requests WHERE id = ?", (req_id,)).fetchone())}
