"""한도 설정·검사·예약 (payment-engineer, D13·D17·D18·D21). 계약 3.1·13절, 결제 설계 8-1.

접점 함수(계약 3.1):
    check_and_reserve(conn, draft) -> LimitDecision     주문 만들기 트랜잭션 안. 차단이면 LimitBlocked(예약 없음)
    preview(conn, *, user_id, placed_by_user_id, restaurant_id, menu_ids, total_amount) -> LimitPreview   읽기만
    allowed_menu_ids(conn, user_id, restaurant_id=None) -> set | None

규칙
- 한도·승인은 가족 구성원(어르신·아이)에게만. 일반 사용자·보호자 본인 주문은 본인 결제, 한도 없음(D21).
- 보호자가 구성원 대신 넣은 주문(ordered_by='guardian')은 결제 책임자가 그 자리에 있으므로 승인·금액 한도 차단 없이 본인 결제.
  사용액에는 들어간다(다음 주문의 남은 한도가 준다).
- 차단(승인 요청 없음, D17): 결제 권한 해제 → 일시 중지 → 주문 가능 시간 밖 → 허용 안 된 가게 → 허용 안 된 메뉴 → 다시 요청 대기.
  금액 한도(건당·하루·주·월) 초과는 over_limit_action 이 block 이면 차단, 기본(request_approval)이면 승인 요청.
- 승인 이유(D30 — 12/5 부터 미취학 '항상 승인'을 대체): child_always(아이에게 보호자가 '주문마다 내 허락 받기'를 켰을 때)
  / threshold(기준 금액 이상, 어르신의 '주문마다 허락 받기' 포함)
  / over_limit / payment_request(무인 결제를 쓸 수 없어 보호자가 직접 결제)
  / same_item_qty(D34: 같은 메뉴 개수 = 이번 주문 수량 + 최근 60분 안 그 구성원 주문 수량 ≥ same_item_qty_threshold).
- **열린 결정 1(이 담당이 확정)**: 한도를 한 번도 정하지 않은 어르신은 금액 한도 없음으로 본다(주문을 막지 않는다).
  다만 무인 결제 동의가 없으면 payment_request 승인이 필요하므로 보호자 확인 없이 결제되지는 않는다.
- 사용액 = 기간(한국 시간, 주문 요청 시각 기준) 안 예약 중 held·captured 의 (금액 − 환불액). 환불은 주문한 날의 한도를 되살린다(D18).
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta

from ..core import access, clock, errors, runtime_settings
from ..core.contracts import LimitBlocked, LimitDecision, LimitPreview, OrderDraft

MEMBER_ROLES = ("senior", "child")
BLOCK_MESSAGES = {
    "no_payer": "결제해 줄 보호자가 아직 연결되지 않았어요",
    "payment_paused": "보호자가 결제를 잠시 멈춰 두었어요",
    "payment_revoked": "보호자가 결제를 꺼 두었어요",
    "outside_allowed_hours": "지금은 주문할 수 있는 시간이 아니에요",
    "restaurant_not_allowed": "보호자가 고른 가게가 아니에요",
    "menu_not_allowed": "보호자가 고른 음식이 아니에요",
    "child_menu_not_set": "보호자가 아직 음식을 골라 주지 않았어요",
    "limit_per_order_exceeded": "한 번에 쓸 수 있는 금액을 넘었어요",
    "limit_daily_exceeded": "오늘 쓸 수 있는 금액을 넘었어요",
    "limit_weekly_exceeded": "이번 주에 쓸 수 있는 금액을 넘었어요",
    "limit_monthly_exceeded": "이번 달에 쓸 수 있는 금액을 넘었어요",
    "re_request_too_soon": "조금 뒤에 다시 부탁해 주세요",
}
PERIODS = ("daily", "weekly", "monthly")
SAME_ITEM_DEFAULT = 3                 # D34 기본 기준(마이그레이션 120 의 DEFAULT 와 같다)
SAME_ITEM_MIN, SAME_ITEM_MAX = 2, 20
SAME_ITEM_WINDOW_MIN = 60
# 같은 메뉴 개수에서 빼는 주문 상태(취소·결제 실패·가게 거절·승인 거절·승인 만료)
SAME_ITEM_EXCLUDED_STATUSES = ("canceled", "payment_failed", "store_rejected", "approval_rejected", "approval_expired")


# ---------------------------------------------------------------------------- 설정 읽기
def settings_row(conn, member_user_id: int) -> dict:
    """구성원의 한도 설정(줄이 없으면 기본값). always_require_approval = '주문마다 내 허락 받기'(D30, 기본 꺼짐, 미취학도 끌 수 있다)."""
    u = conn.execute("SELECT role, child_age_band FROM users WHERE id = ?", (member_user_id,)).fetchone()
    r = conn.execute("SELECT * FROM spending_limits WHERE member_user_id = ?", (member_user_id,)).fetchone()
    if r:
        d = dict(r)
    else:
        d = {"member_user_id": member_user_id, "per_order_max": None, "daily_max": None, "weekly_max": None, "monthly_max": None,
             "approval_threshold": None, "always_require_approval": 0, "auto_approve_within_limits": 0,
             "over_limit_action": "request_approval", "allowed_hours_json": None, "restaurants_mode": "all", "menus_mode": "all",
             "paused": 0, "payment_revoked_at": None, "approval_ttl_min": runtime_settings.get(conn, "approval_ttl_min"),
             "re_request_wait_min": 0, "week_start": runtime_settings.get(conn, "week_start"), "updated_at": None,
             "same_item_qty_threshold": SAME_ITEM_DEFAULT}
    d["exists"] = r is not None
    d["preschool"] = bool(u and u["role"] == "child" and u["child_age_band"] == "preschool")
    d["is_child"] = bool(u and u["role"] == "child")
    d["allowed_hours"] = json.loads(d["allowed_hours_json"]) if d.get("allowed_hours_json") else None
    return d


def allowed_restaurant_set(conn, member_user_id: int) -> set:
    return {r[0] for r in conn.execute("SELECT restaurant_id FROM limit_allowed_restaurants WHERE member_user_id = ?", (member_user_id,))}


def allowed_menu_list(conn, member_user_id: int) -> list[int]:
    return [r[0] for r in conn.execute("SELECT menu_id FROM limit_allowed_menus WHERE member_user_id = ? ORDER BY sort_order, menu_id",
                                       (member_user_id,))]


def excluded_menu_set(conn, member_user_id: int) -> set:
    """보호자가 뺀 메뉴(D31). 허용 목록 모드와 상관없이 항상 막힌다."""
    return {r[0] for r in conn.execute("SELECT menu_id FROM limit_excluded_menus WHERE member_user_id = ?", (member_user_id,))}


def is_child(conn, user_id: int) -> bool:
    u = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(u and u["role"] == "child")


def child_menu_set(conn, user_id: int) -> set:
    """D35: 아이가 고를 수 있는 메뉴 = 보호자가 고른 limit_allowed_menus 줄 − 빼는 메뉴(menus_mode 와 상관없이)."""
    return set(allowed_menu_list(conn, user_id)) - excluded_menu_set(conn, user_id)


def allowed_menu_ids(conn, user_id: int, restaurant_id: int | None = None) -> set | None:
    """보호자가 허용한 메뉴 id 집합. 제한이 없으면 None(계약 3.1).
    아이(D35)는 모드와 상관없이 항상 (고른 메뉴 − 빼는 메뉴) — 고른 것이 없으면 빈 집합(None 이 아니다).
    어르신: 허용 목록 모드면 (허용 목록 − 빼는 메뉴), 모드가 'all' 인데 빼는 메뉴가 있으면 (전체 메뉴 − 빼는 메뉴)."""
    r = conn.execute("SELECT menus_mode FROM spending_limits WHERE member_user_id = ?", (user_id,)).fetchone()
    excluded = excluded_menu_set(conn, user_id)
    child = is_child(conn, user_id)
    if not child and (not r or r[0] != "allowlist"):
        if not excluded:
            return None
        sql, params = "SELECT id FROM menus WHERE deleted_at IS NULL", []
        if restaurant_id is not None:
            sql += " AND restaurant_id = ?"
            params.append(restaurant_id)
        return {x[0] for x in conn.execute(sql, params)} - excluded
    sql = "SELECT a.menu_id FROM limit_allowed_menus a"
    params = [user_id]
    if restaurant_id is not None:
        sql += " JOIN menus m ON m.id = a.menu_id WHERE a.member_user_id = ? AND m.restaurant_id = ?"
        params.append(restaurant_id)
    else:
        sql += " WHERE a.member_user_id = ?"
    return {x[0] for x in conn.execute(sql, params)} - excluded


# ---------------------------------------------------------------------------- 기간·시간
def period_start(kind: str, at: datetime, week_start: int = 0) -> datetime:
    """한국 시간 기준 기간 시작(UTC datetime). kind: daily | weekly | monthly."""
    k = clock.kst(at)
    day0 = k.replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "daily":
        s = day0
    elif kind == "weekly":
        s = day0 - timedelta(days=(day0.weekday() - week_start) % 7)
    else:
        s = day0.replace(day=1)
    return s.astimezone(clock.UTC)


def period_end(kind: str, start: datetime) -> datetime:
    k = clock.kst(start)
    if kind == "daily":
        e = k + timedelta(days=1)
    elif kind == "weekly":
        e = k + timedelta(days=7)
    else:
        e = (k.replace(day=28) + timedelta(days=4)).replace(day=1)
    return e.astimezone(clock.UTC)


def used_amount(conn, member_user_id: int, start: datetime, end: datetime | None = None, exclude_order_id: int | None = None) -> int:
    sql = ("SELECT coalesce(sum(amount - refunded_amount), 0) FROM limit_reservations WHERE member_user_id = ?"
           " AND status IN ('held','captured') AND counted_at >= ?")
    params: list = [member_user_id, clock.iso(start)]
    if end is not None:
        sql += " AND counted_at < ?"
        params.append(clock.iso(end))
    if exclude_order_id is not None:
        sql += " AND order_id <> ?"
        params.append(exclude_order_id)
    return int(conn.execute(sql, params).fetchone()[0])


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def in_allowed_hours(windows, at: datetime | None = None) -> bool:
    if not windows:
        return True
    k = clock.kst(at)
    wd, t = k.weekday(), k.hour * 60 + k.minute
    for w in windows:
        s, e = _hm(w["start"]), _hm(w["end"])
        days = w.get("days") or list(range(7))
        if s < e:
            if wd in days and s <= t < e:
                return True
        else:                                   # 밤을 넘기는 창(예: 22:00~02:00)
            if (wd in days and t >= s) or (((wd - 1) % 7) in days and t < e):
                return True
    return False


def next_allowed_at(windows, at: datetime | None = None) -> str | None:
    if not windows:
        return None
    base = clock.kst(at)
    best = None
    for d in range(0, 8):
        day = (base + timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
        for w in windows:
            if day.weekday() in (w.get("days") or list(range(7))):
                cand = day + timedelta(minutes=_hm(w["start"]))
                if cand > base and (best is None or cand < best):
                    best = cand
    return clock.iso(best) if best else None


# ---------------------------------------------------------------------------- 판단
def _payer_for_member(conn, member_user_id: int):
    """(결제 책임자 user_id, family_id). 가족 연결이 active 가 아니면 (None, None). 아동은 결제 책임자가 될 수 없다."""
    m = conn.execute("SELECT family_id FROM family_members WHERE user_id = ? AND status = 'active' AND member_role IN ('senior','child')",
                     (member_user_id,)).fetchone()
    if not m:
        return None, None
    owner = conn.execute(
        """SELECT f.owner_user_id FROM families f JOIN family_members g ON g.family_id = f.id AND g.user_id = f.owner_user_id
           AND g.member_role = 'guardian' AND g.status = 'active' WHERE f.id = ?""", (m["family_id"],)).fetchone()
    if owner:
        return owner[0], m["family_id"]
    g = access.guardians_of(conn, member_user_id)
    return (g[0] if g else None), m["family_id"]


def stored_method_token(conn, guardian_user_id: int, member_user_id: int) -> str | None:
    """보호자가 이 구성원을 위해 동의한 무인 결제 테스트 수단(mock 에서만). 없으면 None."""
    from . import pg
    r = conn.execute("""SELECT method_token, provider FROM stored_method_consents WHERE guardian_user_id = ? AND member_user_id = ?
                        AND revoked_at IS NULL ORDER BY id DESC LIMIT 1""", (guardian_user_id, member_user_id)).fetchone()
    if not r or r["provider"] != "mock" or pg.choose() != "mock":
        return None
    return r["method_token"]


def _qty_map(menu_ids, menu_qty) -> dict:
    """{menu_id: 수량}. menu_qty 가 없으면 menu_ids 에 나온 횟수(예전 호출부는 메뉴마다 1개로 본다)."""
    if menu_qty:
        out: dict = {}
        for k, v in dict(menu_qty).items():
            out[int(k)] = out.get(int(k), 0) + int(v)
        return out
    return dict(Counter(int(m) for m in (menu_ids or ()) if m is not None))


def order_menu_qty(conn, order_id: int) -> dict:
    """주문 줄(order_items)의 메뉴별 수량 합."""
    return {r[0]: int(r[1]) for r in conn.execute(
        "SELECT menu_id, sum(quantity) FROM order_items WHERE order_id = ? AND menu_id IS NOT NULL GROUP BY menu_id", (order_id,))}


def recent_menu_qty(conn, member_user_id: int, menu_ids, *, now: datetime | None = None,
                    exclude_order_id: int | None = None) -> dict:
    """최근 60분 안(주문 만든 시각 기준) 그 구성원 주문의 메뉴별 수량. 취소·실패·거절·만료 주문은 뺀다(D34).
    보호자가 대신 넣은 주문도 그 구성원이 받는 음식이므로 센다."""
    ids = [int(m) for m in dict.fromkeys(menu_ids or ()) if m is not None]
    if not ids:
        return {}
    since = clock.iso((now or clock.now()) - timedelta(minutes=SAME_ITEM_WINDOW_MIN))
    sql = (f"""SELECT oi.menu_id, sum(oi.quantity) FROM order_items oi JOIN orders o ON o.id = oi.order_id
              WHERE o.user_id = ? AND o.created_at >= ? AND o.status NOT IN ({','.join('?' * len(SAME_ITEM_EXCLUDED_STATUSES))})
              AND oi.menu_id IN ({','.join('?' * len(ids))})""")
    params: list = [member_user_id, since, *SAME_ITEM_EXCLUDED_STATUSES, *ids]
    if exclude_order_id is not None:
        sql += " AND o.id <> ?"
        params.append(exclude_order_id)
    sql += " GROUP BY oi.menu_id"
    return {r[0]: int(r[1]) for r in conn.execute(sql, params)}


def same_item_over(conn, member_user_id: int, threshold, qty: dict, *, now: datetime | None = None,
                   exclude_order_id: int | None = None) -> list[int]:
    """기준 이상이 된 메뉴 id 목록(D34). threshold 가 None 이면 끔 → []."""
    if threshold is None or not qty:
        return []
    recent = recent_menu_qty(conn, member_user_id, list(qty), now=now, exclude_order_id=exclude_order_id)
    return sorted(m for m, q in qty.items() if q + recent.get(m, 0) >= int(threshold))


def _evaluate(conn, *, user_id: int, placed_by_user_id: int, restaurant_id: int, menu_ids, total_amount: int,
              exclude_order_id: int | None = None, menu_qty: dict | None = None) -> dict:
    """판단만 한다(쓰지 않는다). {'block': code|None, 'payer', 'family_id', 'mode', 'reasons', 'remaining', 'member', 'over_limit'}"""
    now = clock.now()
    u = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    out = {"block": None, "payer": user_id, "family_id": None, "mode": "guardian_present", "reasons": [], "remaining": None,
           "member": False, "over_limit": False, "ttl": runtime_settings.get(conn, "approval_ttl_min")}
    if not u or u["role"] not in MEMBER_ROLES:
        return out                                         # 일반 사용자·보호자 본인: 본인 결제, 한도 없음(D21)
    out["member"] = True
    payer, fam = _payer_for_member(conn, user_id)
    out["family_id"] = fam
    if payer is None:
        out["block"], out["payer"] = "no_payer", None
        return out
    out["payer"] = payer
    s = settings_row(conn, user_id)
    out["ttl"] = int(s["approval_ttl_min"])
    by_guardian = placed_by_user_id != user_id and placed_by_user_id == payer
    # 남은 한도(이번 주문을 빼고)
    remaining = {"per_order": s["per_order_max"]}
    over = []
    if s["per_order_max"] is not None and total_amount > s["per_order_max"]:
        over.append("limit_per_order_exceeded")
    for p in PERIODS:
        mx = s[p + "_max"]
        if mx is None:
            remaining[p] = None
            continue
        used = used_amount(conn, user_id, period_start(p, now, int(s["week_start"])), exclude_order_id=exclude_order_id)
        remaining[p] = max(0, mx - used)
        if used + total_amount > mx:
            over.append(f"limit_{p}_exceeded")
    out["remaining"] = remaining
    if by_guardian:
        out["over_limit"] = bool(over)
        return out                                         # 보호자가 직접: 차단·승인 없음, guardian_present
    # 차단(D17 순서)
    if s["payment_revoked_at"]:
        out["block"] = "payment_revoked"
    elif s["paused"]:
        out["block"] = "payment_paused"
    elif not in_allowed_hours(s["allowed_hours"], now):
        out["block"] = "outside_allowed_hours"
    elif s["restaurants_mode"] == "allowlist" and restaurant_id not in allowed_restaurant_set(conn, user_id):
        out["block"] = "restaurant_not_allowed"
    elif s["is_child"] and not child_menu_set(conn, user_id):
        out["block"] = "child_menu_not_set"              # D35: 보호자가 아직 하나도 고르지 않음
    elif s["is_child"] and not set(menu_ids or ()) <= child_menu_set(conn, user_id):
        out["block"] = "menu_not_allowed"                # D35: 아이는 모드('all' 포함)와 상관없이 고른 메뉴만
    elif s["menus_mode"] == "allowlist" and not set(menu_ids or ()) <= set(allowed_menu_list(conn, user_id)):
        out["block"] = "menu_not_allowed"
    elif set(menu_ids or ()) & excluded_menu_set(conn, user_id):
        out["block"] = "menu_not_allowed"
    elif s["re_request_wait_min"] and s["is_child"]:
        last = conn.execute("""SELECT max(responded_at) FROM approval_requests WHERE requester_user_id = ? AND status = 'rejected'""",
                            (user_id,)).fetchone()[0]
        if last and clock.parse(last) + timedelta(minutes=int(s["re_request_wait_min"])) > now:
            out["block"] = "re_request_too_soon"
    if out["block"]:
        return out
    if over:
        if s["over_limit_action"] == "block":
            out["block"] = over[0]
            return out
        out["over_limit"] = True
        out["reasons"].append("over_limit")
    # D30: 아이도 한도 안이면 바로 주문. 보호자가 '주문마다 내 허락 받기'를 켠 구성원만 매번 승인(아이 child_always, 어르신 threshold)
    if s["is_child"] and s["always_require_approval"]:
        out["reasons"].insert(0, "child_always")
    elif not s["is_child"] and s["always_require_approval"]:
        out["reasons"].append("threshold")
    if s["approval_threshold"] is not None and total_amount >= s["approval_threshold"] and "threshold" not in out["reasons"]:
        out["reasons"].append("threshold")
    # D34: 같은 메뉴 여러 개(이번 주문 + 최근 60분)
    if same_item_over(conn, user_id, s.get("same_item_qty_threshold"), _qty_map(menu_ids, menu_qty), now=now,
                      exclude_order_id=exclude_order_id):
        out["reasons"].append("same_item_qty")
    if stored_method_token(conn, payer, user_id):
        out["mode"] = "stored_method"
    else:
        out["reasons"].append("payment_request")
    return out


def preview(conn, *, user_id: int, placed_by_user_id: int, restaurant_id: int, menu_ids, total_amount: int,
            menu_qty: dict | None = None) -> LimitPreview:
    """읽기만. 던지지 않는다(문제가 생기면 allowed=False 가 아니라 판단 불가로 requires_approval=True).
    menu_qty({menu_id: 수량}, D34)를 주지 않으면 menu_ids 에 나온 횟수를 수량으로 본다."""
    try:
        e = _evaluate(conn, user_id=user_id, placed_by_user_id=placed_by_user_id, restaurant_id=restaurant_id,
                      menu_ids=menu_ids, total_amount=int(total_amount), menu_qty=menu_qty)
    except Exception:
        return LimitPreview(False, None, True, (), None, None, None)
    return LimitPreview(allowed=e["block"] is None, block_code=e["block"], requires_approval=bool(e["reasons"]),
                        approval_reasons=tuple(e["reasons"]), payer_user_id=e["payer"],
                        payment_mode=e["mode"] if e["block"] is None else None, remaining=e["remaining"])


def preview_dict(p: LimitPreview, *, for_child: bool = False) -> dict:
    """LimitPreview 를 계약 2절 모양으로. 아동 응답에는 remaining 이 없다."""
    d = {"allowed": p.allowed, "block_code": p.block_code, "requires_approval": p.requires_approval,
         "approval_reasons": list(p.approval_reasons), "payment_mode": p.payment_mode}
    if not for_child:
        d["remaining"] = p.remaining
    return d


def check_and_reserve(conn, draft: OrderDraft) -> LimitDecision:
    """주문 만들기 트랜잭션(BEGIN IMMEDIATE) 안에서. 통과면 limit_reservations 에 held 1줄. 차단이면 LimitBlocked(예약 없음).
    커밋·롤백은 부른 쪽이 한다. 같은 가족의 동시 주문은 BEGIN IMMEDIATE 쓰기 잠금으로 줄 선다."""
    if not conn.in_transaction:
        raise RuntimeError("check_and_reserve 는 주문 만들기 트랜잭션 안에서 불러야 합니다")
    from . import payments as _payments
    _payments.remember_db(conn)
    e = _evaluate(conn, user_id=draft.user_id, placed_by_user_id=draft.placed_by_user_id, restaurant_id=draft.restaurant_id,
                  menu_ids=draft.menu_ids, total_amount=int(draft.total_amount), exclude_order_id=draft.order_id,
                  menu_qty=order_menu_qty(conn, draft.order_id) or None)     # D34: 수량은 방금 넣은 주문 줄에서
    if e["block"] == "child_menu_not_set":
        # core/contracts.LIMIT_BLOCK_CODES 에 아직 없는 코드(D35) — 같은 409 모양으로 던진다(change_requests 에 추가 요청)
        raise errors.ApiError(409, "child_menu_not_set", BLOCK_MESSAGES["child_menu_not_set"],
                              extra={"message_key": child_message_key("child_menu_not_set")})
    if e["block"]:
        raise LimitBlocked(e["block"], BLOCK_MESSAGES[e["block"]], extra={"message_key": child_message_key(e["block"])})
    if e["payer"] is None or draft.total_amount <= 0:
        raise LimitBlocked("no_payer", BLOCK_MESSAGES["no_payer"])
    now = clock.now()
    pay_ttl = int(runtime_settings.get(conn, "payment_ttl_min"))
    ttl = pay_ttl + (int(e["ttl"]) if e["reasons"] else 0)
    expires = clock.iso(now + timedelta(minutes=ttl))
    now_s = clock.iso(now)
    rid = conn.execute(
        """INSERT INTO limit_reservations(order_id, member_user_id, amount, refunded_amount, status, over_limit_approved, counted_at,
                                          expires_at, created_at, updated_at, payer_user_id, payment_mode, approval_reasons_json)
           VALUES (?,?,?,0,'held',?,?,?,?,?,?,?,?)""",
        (draft.order_id, draft.user_id, int(draft.total_amount), 1 if (e["over_limit"] and not e["reasons"]) else 0, now_s, expires,
         now_s, now_s, e["payer"], e["mode"], json.dumps(e["reasons"]))).lastrowid
    rem = None
    if e["remaining"] is not None:
        rem = {k: (None if v is None else (v if k == "per_order" else max(0, v - int(draft.total_amount)))) for k, v in e["remaining"].items()}
    return LimitDecision(reservation_id=rid, payer_user_id=e["payer"], payment_mode=e["mode"], requires_approval=bool(e["reasons"]),
                         approval_reasons=tuple(e["reasons"]), remaining=rem, expires_at=expires)


def child_message_key(code: str | None) -> str | None:
    return {"payment_paused": "closed_time", "payment_revoked": "closed_time", "outside_allowed_hours": "closed_time",
            "re_request_too_soon": "sent", "child_menu_not_set": "menu_not_set"}.get(code or "", "limit" if (code or "").startswith("limit_") else None)


# ---------------------------------------------------------------------------- 예약 바꾸기(결제·승인 쪽이 부른다)
def capture(conn, order_id: int) -> None:
    conn.execute("UPDATE limit_reservations SET status = 'captured', updated_at = ? WHERE order_id = ? AND status = 'held'",
                 (clock.now_iso(), order_id))


def release(conn, order_id: int) -> None:
    conn.execute("UPDATE limit_reservations SET status = 'released', updated_at = ? WHERE order_id = ? AND status = 'held'",
                 (clock.now_iso(), order_id))


def add_refund(conn, order_id: int, amount: int) -> None:
    """환불한 만큼 한도를 되살린다(주문한 날 기준 — counted_at 은 그대로)."""
    conn.execute("UPDATE limit_reservations SET refunded_amount = min(amount, refunded_amount + ?), updated_at = ? WHERE order_id = ?",
                 (int(amount), clock.now_iso(), order_id))


def extend(conn, order_id: int, minutes: int) -> None:
    conn.execute("UPDATE limit_reservations SET expires_at = ?, updated_at = ? WHERE order_id = ? AND status = 'held'",
                 (clock.after(timedelta(minutes=minutes)), clock.now_iso(), order_id))


def reservation(conn, order_id: int):
    return conn.execute("SELECT * FROM limit_reservations WHERE order_id = ?", (order_id,)).fetchone()


# ---------------------------------------------------------------------------- 화면용 모양
def status_view(conn, member_user_id: int) -> dict:
    """LimitStatus (계약 2절)."""
    s = settings_row(conn, member_user_id)
    now = clock.now()
    out = {"per_order_max": s["per_order_max"], "approval_threshold": s["approval_threshold"], "paused": bool(s["paused"])}
    for p in PERIODS:
        mx = s[p + "_max"]
        if mx is None:
            out[p] = None
            continue
        used = used_amount(conn, member_user_id, period_start(p, now, int(s["week_start"])))
        out[p] = {"max": mx, "used": used, "remaining": max(0, mx - used)}
    block = None
    payer, _ = _payer_for_member(conn, member_user_id)
    if payer is None:
        block = "no_payer"
    elif s["payment_revoked_at"]:
        block = "payment_revoked"
    elif s["paused"]:
        block = "payment_paused"
    elif not in_allowed_hours(s["allowed_hours"], now):
        block = "outside_allowed_hours"
    out["orderable_now"] = block is None
    out["block_code"] = block
    out["next_allowed_at"] = next_allowed_at(s["allowed_hours"], now) if block == "outside_allowed_hours" else None
    return out


def settings_view(conn, member) -> dict:
    """LimitSettings (계약 2절). member = family_members 줄."""
    s = settings_row(conn, member["user_id"])
    return {"member_id": member["id"], "member_user_id": member["user_id"],
            "per_order_max": s["per_order_max"], "daily_max": s["daily_max"], "weekly_max": s["weekly_max"], "monthly_max": s["monthly_max"],
            "approval_threshold": s["approval_threshold"], "always_require_approval": bool(s["always_require_approval"]),
            "require_approval_each_order": bool(s["always_require_approval"]),
            "always_require_approval_locked": False, "auto_approve_within_limits": bool(s["auto_approve_within_limits"]),
            "over_limit_action": s["over_limit_action"], "allowed_hours": s["allowed_hours"],
            "restaurants_mode": s["restaurants_mode"], "allowed_restaurant_ids": sorted(allowed_restaurant_set(conn, member["user_id"])),
            "menus_mode": s["menus_mode"], "allowed_menu_ids": allowed_menu_list(conn, member["user_id"]),
            "excluded_menu_ids": sorted(excluded_menu_set(conn, member["user_id"])),
            "allowed_menus": allowed_menus_detail(conn, member["user_id"]),
            "child_menu_set": (bool(child_menu_set(conn, member["user_id"])) if s["is_child"] else None),
            "paused": bool(s["paused"]), "payment_revoked_at": s["payment_revoked_at"], "approval_ttl_min": int(s["approval_ttl_min"]),
            "re_request_wait_min": int(s["re_request_wait_min"]), "week_start": int(s["week_start"]),
            "same_item_qty_threshold": s.get("same_item_qty_threshold"), "updated_at": s["updated_at"]}


NUTRITION_NOTE = "당류·지방 등 영양 수치는 출처 있는 자료가 없어 보여 드리지 않아요(영양 정보 없음)"
CHOICE_RESTAURANT_STATUSES = ("partner", "demo")      # 제휴 전(candidate 등)은 주문 불가라 후보에서 뺀다(D26)


def _menu_choice(conn, m, r, *, allergies: list, child: bool) -> dict:
    """보호자가 메뉴를 고를 때 보는 메뉴 하나(D35). 확인된 정보만: 설명·알레르기 표시와 그 출처.
    nutrition 은 항상 null — 당류·지방 수치는 출처 있는 자료가 없어 지어내지 않는다."""
    from ..domain import safety
    allergens = None if m["allergen_status"] == "unknown" else (json.loads(m["allergens_json"] or "[]") or [])
    chk = safety.allergy_check(allergens, allergies)
    reason = None
    if chk["result"] == "blocked":
        reason = "allergy_blocked"
    elif not safety.orderable_for(chk["result"], has_allergies=bool(allergies), is_child=child):
        reason = "allergy_unknown"
    src = None
    if allergens is not None:
        src = {"kind": "demo_data" if r["status"] == "demo" else "store_declared",
               "label": "데모 가게의 예시 표시(실제 가게 아님)" if r["status"] == "demo" else "가게가 입력한 알레르기 표시",
               "url": m["source_url"], "verified_date": m["verified_date"]}
    return {"id": m["id"], "name": m["name"], "restaurant_id": r["id"], "restaurant_name": r["name"], "is_demo": r["status"] == "demo",
            "price": m["price"], "description": m["description"], "allergens": allergens, "allergen_status": m["allergen_status"],
            "allergen_source": src, "allergy_check": chk, "selectable": reason is None, "not_selectable_reason": reason,
            "image_url": m["image_path"], "image_is_example": bool(m["image_is_example"]),
            "nutrition": None, "nutrition_note": NUTRITION_NOTE}


def _member_allergies(conn, user_id: int) -> list:
    from . import catalog
    return catalog.subject_context(conn, user_id).allergies


def allowed_menus_detail(conn, member_user_id: int) -> list[dict]:
    """settings_view 의 allowed_menus: 고른 메뉴(정한 순서)의 확인된 정보."""
    ids = allowed_menu_list(conn, member_user_id)
    if not ids:
        return []
    allergies, child = _member_allergies(conn, member_user_id), is_child(conn, member_user_id)
    rows = {m["id"]: m for m in conn.execute(f"SELECT * FROM menus WHERE id IN ({','.join('?' * len(ids))})", ids)}
    rests: dict = {}
    out = []
    for mid in ids:
        m = rows.get(mid)
        if m is None:
            continue
        r = rests.get(m["restaurant_id"]) or conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
        rests[m["restaurant_id"]] = r
        out.append(_menu_choice(conn, m, r, allergies=allergies, child=child))
    return out


def menu_candidates(conn, member) -> dict:
    """GET /api/family/members/{member_id}/limits/menu-candidates (D35). 주문 가능한 가게(제휴·데모)의 판매 중 메뉴."""
    uid = member["user_id"]
    allergies, child = _member_allergies(conn, uid), is_child(conn, uid)
    picked = set(allowed_menu_list(conn, uid))
    excluded = excluded_menu_set(conn, uid)
    rows = conn.execute(
        f"""SELECT m.*, r.id AS r_id FROM menus m JOIN restaurants r ON r.id = m.restaurant_id
            WHERE m.deleted_at IS NULL AND m.is_available = 1 AND m.price IS NOT NULL
              AND r.status IN ({','.join('?' * len(CHOICE_RESTAURANT_STATUSES))})
            ORDER BY r.status = 'demo', r.name, r.id, m.sort_order, m.id""", CHOICE_RESTAURANT_STATUSES).fetchall()
    rests: dict = {}
    menus = []
    for m in rows:
        r = rests.get(m["restaurant_id"]) or conn.execute("SELECT * FROM restaurants WHERE id = ?", (m["restaurant_id"],)).fetchone()
        rests[m["restaurant_id"]] = r
        d = _menu_choice(conn, m, r, allergies=allergies, child=child)
        d["picked"] = m["id"] in picked
        d["excluded"] = m["id"] in excluded
        menus.append(d)
    return {"member_id": member["id"], "member_user_id": uid, "is_child": child, "menus": menus, "nutrition_note": NUTRITION_NOTE,
            "is_test": True}


# ---------------------------------------------------------------------------- 설정 바꾸기(보호자)
MONEY_FIELDS = ("per_order_max", "daily_max", "weekly_max", "monthly_max", "approval_threshold")
MAX_MONEY = 10_000_000
EDITABLE = MONEY_FIELDS + ("always_require_approval", "auto_approve_within_limits", "over_limit_action", "allowed_hours",
                           "restaurants_mode", "menus_mode", "allowed_restaurant_ids", "allowed_menu_ids", "excluded_menu_ids", "paused",
                           "require_approval_each_order",
                           "payment_revoked_at", "approval_ttl_min", "re_request_wait_min", "week_start", "same_item_qty_threshold")


def _bad(field: str, msg: str = "값을 다시 확인해 주세요"):
    return errors.bad_request("invalid_limits", "한도 설정 값을 다시 확인해 주세요", fields={field: msg})


def _valid_hours(v):
    if v is None:
        return None
    if not isinstance(v, list) or len(v) > 14:
        raise _bad("allowed_hours")
    out = []
    for w in v:
        if not isinstance(w, dict) or set(w) - {"days", "start", "end"}:
            raise _bad("allowed_hours")
        days = w.get("days", list(range(7)))
        if not isinstance(days, list) or not days or any((not isinstance(d, int) or isinstance(d, bool) or not 0 <= d <= 6) for d in days):
            raise _bad("allowed_hours", "요일은 0(월)~6(일)이에요")
        for k in ("start", "end"):
            t = w.get(k)
            if not isinstance(t, str) or len(t) != 5 or t[2] != ":" or not (t[:2] + t[3:]).isdigit():
                raise _bad("allowed_hours", "시각은 HH:MM 으로 넣어 주세요")
            if not (0 <= int(t[:2]) <= 24 and 0 <= int(t[3:]) < 60) or (int(t[:2]) == 24 and t != "24:00"):
                raise _bad("allowed_hours", "시각은 HH:MM 으로 넣어 주세요")
        if w["start"] == w["end"]:
            raise _bad("allowed_hours", "시작과 끝이 같아요")
        out.append({"days": sorted(set(days)), "start": w["start"], "end": w["end"]})
    return out


def _ids(conn, field: str, v, table: str) -> list[int]:
    if not isinstance(v, list) or len(v) > 500 or any(not isinstance(x, int) or isinstance(x, bool) for x in v):
        raise _bad(field)
    v = list(dict.fromkeys(v))
    if v:
        found = {r[0] for r in conn.execute(f"SELECT id FROM {table} WHERE id IN ({','.join('?' * len(v))})", v)}
        if found != set(v):
            raise _bad(field, "없는 항목이 있어요")
    return v


def apply_changes(conn, actor, member, body: dict) -> list[str]:
    """쓰기 트랜잭션 안에서. 바꾼 칸 이름 목록을 돌려준다. 검사 실패는 400/409."""
    unknown = set(body) - set(EDITABLE)
    if unknown:
        raise errors.bad_request("invalid_request", "모르는 칸이 있어요", fields={k: "모르는 칸이에요" for k in unknown})
    uid = member["user_id"]
    cur = settings_row(conn, uid)
    sets: dict = {}
    if "require_approval_each_order" in body:          # D30 화면 이름 = always_require_approval
        if "always_require_approval" in body and body["always_require_approval"] != body["require_approval_each_order"]:
            raise _bad("require_approval_each_order", "always_require_approval 과 값이 달라요")
        body = dict(body)
        body["always_require_approval"] = body.pop("require_approval_each_order")
    for k in MONEY_FIELDS:
        if k in body:
            v = body[k]
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= MAX_MONEY):
                raise _bad(k, "0원에서 1,000만 원 사이로 넣어 주세요")
            sets[k] = v
    for k in ("always_require_approval", "auto_approve_within_limits", "paused"):
        if k in body:
            if not isinstance(body[k], bool):
                raise _bad(k)
            sets[k] = int(body[k])
    if "over_limit_action" in body:
        if body["over_limit_action"] not in ("block", "request_approval"):
            raise _bad("over_limit_action")
        sets["over_limit_action"] = body["over_limit_action"]
    for k in ("restaurants_mode", "menus_mode"):
        if k in body:
            if body[k] not in ("all", "allowlist"):
                raise _bad(k)
            sets[k] = body[k]
    if "allowed_hours" in body:
        sets["allowed_hours_json"] = None if body["allowed_hours"] is None else json.dumps(_valid_hours(body["allowed_hours"]))
    for k, lo, hi in (("approval_ttl_min", 1, 24 * 60), ("re_request_wait_min", 0, 24 * 60), ("week_start", 0, 6)):
        if k in body:
            v = body[k]
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise _bad(k, f"{lo}~{hi} 사이로 넣어 주세요")
            sets[k] = v
    if "same_item_qty_threshold" in body:              # D34: 정수 2~20 또는 null(끄기). 범위 밖은 422(T039 지시)
        v = body["same_item_qty_threshold"]
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not SAME_ITEM_MIN <= v <= SAME_ITEM_MAX):
            raise errors.ApiError(422, "invalid_limits", "한도 설정 값을 다시 확인해 주세요",
                                  fields={"same_item_qty_threshold": f"{SAME_ITEM_MIN}~{SAME_ITEM_MAX}개 사이로 넣거나 비워 주세요"})
        sets["same_item_qty_threshold"] = v
    if "payment_revoked_at" in body:
        if body["payment_revoked_at"] is not None:
            raise _bad("payment_revoked_at", "결제 권한 해제는 revoke-payment 로 해 주세요. 다시 켜려면 null 을 보내요")
        sets["payment_revoked_at"] = None
    menu_ids = _ids(conn, "allowed_menu_ids", body["allowed_menu_ids"], "menus") if "allowed_menu_ids" in body else None
    excl_ids = _ids(conn, "excluded_menu_ids", body["excluded_menu_ids"], "menus") if "excluded_menu_ids" in body else None
    rest_ids = _ids(conn, "allowed_restaurant_ids", body["allowed_restaurant_ids"], "restaurants") if "allowed_restaurant_ids" in body else None
    now = clock.now_iso()
    if not cur["exists"]:
        conn.execute("""INSERT INTO spending_limits(member_user_id, family_id, always_require_approval, approval_ttl_min, week_start,
                        set_by_user_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)""",
                     (uid, member["family_id"], 0, int(cur["approval_ttl_min"]), int(cur["week_start"]),
                      actor.user_id, now, now))
    if sets:
        cols = ", ".join(f"{k} = ?" for k in sets)
        conn.execute(f"UPDATE spending_limits SET {cols}, set_by_user_id = ?, updated_at = ? WHERE member_user_id = ?",
                     list(sets.values()) + [actor.user_id, now, uid])
    else:
        conn.execute("UPDATE spending_limits SET set_by_user_id = ?, updated_at = ? WHERE member_user_id = ?", (actor.user_id, now, uid))
    changed = [k for k in body]
    if menu_ids is not None:
        conn.execute("DELETE FROM limit_allowed_menus WHERE member_user_id = ?", (uid,))
        conn.executemany("INSERT INTO limit_allowed_menus(member_user_id, menu_id, sort_order) VALUES (?,?,?)",
                         [(uid, m, i) for i, m in enumerate(menu_ids)])
    if excl_ids is not None:
        conn.execute("DELETE FROM limit_excluded_menus WHERE member_user_id = ?", (uid,))
        conn.executemany("INSERT INTO limit_excluded_menus(member_user_id, menu_id, created_at) VALUES (?,?,?)", [(uid, m, now) for m in excl_ids])
    if rest_ids is not None:
        conn.execute("DELETE FROM limit_allowed_restaurants WHERE member_user_id = ?", (uid,))
        conn.executemany("INSERT INTO limit_allowed_restaurants(member_user_id, restaurant_id) VALUES (?,?)", [(uid, r) for r in rest_ids])
    return changed


# ---------------------------------------------------------------------------- 지출(사용 내역)
def spending(conn, user_id: int, period: str, date_s: str | None, *, member: bool) -> dict:
    if period not in ("day", "week", "month"):
        raise errors.bad_request("invalid_request", "기간은 day, week, month 중 하나예요", fields={"period": "값을 다시 확인해 주세요"})
    if date_s:
        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").replace(hour=12, tzinfo=clock.KST)
        except ValueError:
            raise errors.bad_request("invalid_request", "날짜는 YYYY-MM-DD 로 넣어 주세요", fields={"date": "날짜 형식이 아니에요"})
    else:
        d = clock.now()
    kind = {"day": "daily", "week": "weekly", "month": "monthly"}[period]
    s = settings_row(conn, user_id) if member else None
    ws = int(s["week_start"]) if s else int(runtime_settings.get(conn, "week_start"))
    start = period_start(kind, d, ws)
    end = period_end(kind, start)
    rows = conn.execute(
        """SELECT r.amount, r.refunded_amount, r.counted_at, o.restaurant_id, rs.name FROM limit_reservations r
           JOIN orders o ON o.id = r.order_id JOIN restaurants rs ON rs.id = o.restaurant_id
           WHERE r.member_user_id = ? AND r.status = 'captured' AND r.counted_at >= ? AND r.counted_at < ? ORDER BY r.counted_at""",
        (user_id, clock.iso(start), clock.iso(end))).fetchall()
    by_day: dict = {}
    by_rest: dict = {}
    total = refunded = 0
    for r in rows:
        total += r["amount"]
        refunded += r["refunded_amount"]
        day = clock.kst(clock.parse(r["counted_at"])).strftime("%Y-%m-%d")
        bd = by_day.setdefault(day, {"date": day, "amount": 0, "refunded_amount": 0, "order_count": 0})
        bd["amount"] += r["amount"]
        bd["refunded_amount"] += r["refunded_amount"]
        bd["order_count"] += 1
        br = by_rest.setdefault(r["restaurant_id"], {"restaurant_id": r["restaurant_id"], "name": r["name"], "amount": 0, "order_count": 0})
        br["amount"] += r["amount"] - r["refunded_amount"]
        br["order_count"] += 1
    out = {"period": period, "start": clock.iso(start), "end": clock.iso(end), "total_amount": total, "refunded_amount": refunded,
           "order_count": len(rows), "by_day": list(by_day.values()),
           "by_restaurant": sorted(by_rest.values(), key=lambda x: -x["amount"]), "is_test": True}
    if member:
        mx = s[kind + "_max"]
        if mx is not None:
            used = used_amount(conn, user_id, start, end)
            out["limit"] = {"max": mx, "used": used, "remaining": max(0, mx - used)}
        else:
            out["limit"] = None
    return out
