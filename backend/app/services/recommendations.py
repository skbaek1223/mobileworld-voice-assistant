"""개인화 추천 — 계약 16절, 원문 10.3 의 8단계. 소유: personalization-engineer.

① 배달 가능 지역·영업 상태 ② 품절 ③ 알레르기·필수 제한(절대 완화하지 않는다, 정보·수치를 모르면 제외)
④ 보호자 한도·주문 조건(limits.preview / allowed_menu_ids, 가격 미확인, 최소 주문 금액) ⑤ 음식 선호·최근 주문
⑥ 시간대·가격 선호 ⑦ 순위(점수 ↓, 가격 ↑, id ↑ — 옛 규칙과 같다) ⑧ 쉬운 추천 이유.

단계마다 남은 후보 수와 제외 이유를 recommendation_logs.stages_json 에, 후보별 점수 요소를 candidates_json 에 남긴다.
점수 요소·가중치는 사용자 응답에 넣지 않는다(운영자·비교 평가용). 결과가 0개면 zero_result_reason 을 주고 조건을 풀어 채우지 않는다.
옛(v5) 규칙(domain/rules.py)과의 비교는 compare_with_v5().
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..core import access, clock, errors
from ..domain import rules, safety
from . import personalization as P

ALGORITHM_VERSION = "v6-rules-1"
MAX_CARDS = rules.MAX_CARDS          # 3
MAX_MORE = rules.MAX_MORE            # 6

# 점수 요소별 가중치(원문 10.3 "요소와 가중치를 기록"). 옛 규칙의 값(+3, +1, −5, −1)은 그대로 두고 새 요소를 더했다.
WEIGHTS = {
    "category_pref": 3, "tag_pref": 1,                       # 옛 score_menu
    "recent_same_menu": -5, "recent_same_category": -1,       # 옛 score_menu(최근 3일)
    "food_like": 2, "food_dislike": -4,                      # 장기 선호
    "recent_like": 3, "recent_dislike": -6,                  # 최근·일시 선호(장기 선호보다 우선)
    "restaurant_pref": 1,
    "time_pattern": 1, "price_over_max": -2, "price_under_min": -1,
    "guardian_order": 1,                                     # D30: 아이 허용 목록에서 보호자가 정한 순서(0~1)
}
# 확인 상태별 반영 비율: 확정 1.0, 행동·대화 추정(미확정) 0.5, 확인 대기 0(효력 없음)
STATUS_FACTOR = {"confirmed": 1.0, "self_corrected": 1.0, "unconfirmed": 0.5}

# 넓은 말("생선이 싫어")을 메뉴 이름에 맞추는 작은 사전. 메뉴의 음식 종류(food_category)도 같이 본다.
FOOD_GROUPS = {
    "생선": ("생선", "고등어", "갈치", "조기", "가자미", "삼치", "꽁치", "연어", "명태", "동태", "코다리", "임연수"),
    "고기": ("고기", "불고기", "돼지", "소고기", "닭", "제육", "갈비", "수육", "보쌈"),
    "국물": ("국", "탕", "찌개", "전골"),
    "면": ("국수", "면", "냉면", "칼국수", "우동", "라면"),
    "죽": ("죽",),
    "해산물": ("새우", "오징어", "조개", "전복", "굴", "홍합", "낙지", "꽃게"),
}
NOT_DELIVERED = ("canceled", "approval_rejected", "approval_expired", "payment_failed", "store_rejected")
STAGE_NAMES = {1: "area_open", 2: "sold_out", 3: "allergy_restrictions", 4: "limits_order_conditions",
               5: "preference_history", 6: "time_price", 7: "rank", 8: "reason"}
DISCLAIMER = (rules.HEALTH_DISCLAIMER + ". 건강 기준은 밥마중이 정한 참고값이고 의학적 기준이 아니에요. "
              "알레르기는 가게가 알린 재료 기준이라 안전을 보장하지 않아요.")


# ---------------------------------------------------------------- 도우미
def _j(s, default=None):
    try:
        return json.loads(s) if s is not None else default
    except (TypeError, ValueError):
        return default


def _hm(s: str | None) -> int | None:
    if not s:
        return None
    try:
        h, m = s.split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def open_now(hours_rows: list, now_kst) -> tuple[bool, str | None]:
    """restaurant_hours 로 지금 영업 중인지. (영업 여부, 아니면 이유 closed|hours_unknown). 요일 0=월(한국 시간)."""
    if not hours_rows:
        return False, "hours_unknown"
    by_wd = {r["weekday"]: r for r in hours_rows}
    t = now_kst.hour * 60 + now_kst.minute
    wd = now_kst.weekday()
    today, yday = by_wd.get(wd), by_wd.get((wd - 1) % 7)
    # 어제 밤부터 이어지는 영업(닫는 시각 < 여는 시각)
    if yday and not yday["closed"]:
        o, c = _hm(yday["open_time"]), _hm(yday["close_time"])
        if o is not None and c is not None and c < o and t < c:
            return True, None
    if not today:
        return False, "hours_unknown"
    if today["closed"]:
        return False, "closed"
    o, c = _hm(today["open_time"]), _hm(today["close_time"])
    if o is None or c is None:
        return False, "hours_unknown"
    inside = (o <= t < c) if c > o else (t >= o)
    if not inside:
        return False, "closed"
    bs, be = _hm(today["break_start"]), _hm(today["break_end"])
    if bs is not None and be is not None and bs <= t < be:
        return False, "closed"
    return True, None


def _matches(key: str, m: dict) -> bool:
    key = (key or "").strip()
    if not key:
        return False
    name, cat, tags = m["name"] or "", m["food_category"] or "", m["tags"]
    if key in name or key == cat or key in tags:
        return True
    words = FOOD_GROUPS.get(key)
    return bool(words) and any(w in name or w in cat for w in words)


def _limits_module():
    """한도 서비스(payment-engineer, 계약 3.1). 아직 없으면 None — 4단계에서 '건너뜀'으로 기록한다."""
    try:
        from . import limits  # type: ignore
    except ImportError:
        return None
    if not (hasattr(limits, "preview") and hasattr(limits, "allowed_menu_ids")):
        return None
    return limits


def _user_area(conn, user_id: int):
    r = conn.execute("""SELECT service_area_id FROM addresses WHERE user_id = ? AND deleted_at IS NULL
                        ORDER BY is_default DESC, id DESC LIMIT 1""", (user_id,)).fetchone()
    return (True, r["service_area_id"]) if r else (False, None)


def _conditions(conn, wanted: list[dict]) -> list[dict]:
    """사용자 건강 조건 → 옛 규칙 형식 [{id, limits, requireTags}]. 개인별 제한이 있으면 기본값과 비교해 더 엄격한 쪽을 쓴다."""
    out = []
    for w in wanted:
        r = conn.execute("SELECT * FROM health_conditions WHERE id = ?", (w["id"],)).fetchone()
        lim = dict(_j(r["limits_json"], {})) if r else {}
        req = list(_j(r["require_tags_json"], [])) if r else []
        for n, rng in (w.get("limits") or {}).items():
            cur = dict(lim.get(n) or {})
            if "max" in rng:
                cur["max"] = min(rng["max"], cur["max"]) if "max" in cur else rng["max"]
            if "min" in rng:
                cur["min"] = max(rng["min"], cur["min"]) if "min" in cur else rng["min"]
            lim[n] = cur
        out.append({"id": w["id"], "label": r["label"] if r else w["id"], "note": r["note"] if r else "",
                    "limits": lim, "requireTags": req})
    return out


def _health_check_contract(hc: dict) -> dict:
    conv = {"missingTag": "missing_tag"}
    return {"ok": hc["ok"], "items": [{"condition_id": i["conditionId"], "key": i["key"], "value": i["value"], "limit": i["limit"],
                                       "result": conv.get(i["result"], i["result"])} for i in hc["items"]],
            "disclaimer": rules.HEALTH_DISCLAIMER + " · 의학적 기준이 아니에요"}


def _load_menus(conn, restaurant_id: int | None) -> list[dict]:
    sql = """SELECT m.*, r.name AS r_name, r.status AS r_status, r.admin_approved AS r_approved, r.open_state AS r_open_state,
                    r.service_area_id AS r_area, r.delivery_fee AS r_fee, r.min_order_amount AS r_min,
                    r.delivery_available AS r_delivery,
                    n.kcal, n.sodium_mg, n.sugars_g, n.protein_g, n.potassium_mg, n.confidence AS n_conf, n.basis AS n_basis,
                    n.sources_json AS n_sources, n.menu_id AS n_menu
             FROM menus m JOIN restaurants r ON r.id = m.restaurant_id LEFT JOIN menu_nutrition n ON n.menu_id = m.id
             WHERE m.deleted_at IS NULL"""
    params: list = []
    if restaurant_id is not None:
        sql += " AND m.restaurant_id = ?"
        params.append(restaurant_id)
    out = []
    for r in conn.execute(sql + " ORDER BY m.id", params):
        d = dict(r)
        d["tags"] = _j(r["tags_json"], []) or []
        d["allergens"] = _j(r["allergens_json"], None) if r["allergens_json"] is not None else None
        out.append(d)
    return out


def _hours(conn, rids) -> dict:
    out: dict = {}
    if not rids:
        return out
    q = ",".join("?" * len(rids))
    for r in conn.execute(f"SELECT * FROM restaurant_hours WHERE restaurant_id IN ({q})", list(rids)):
        out.setdefault(r["restaurant_id"], []).append(r)
    return out


def _recent_orders(conn, user_id: int, days: int) -> list:
    since = clock.after(timedelta(days=-days))
    q = ",".join("?" * len(NOT_DELIVERED))
    return conn.execute(
        f"""SELECT o.created_at, oi.menu_id, oi.food_category FROM orders o JOIN order_items oi ON oi.order_id = o.id
            WHERE o.user_id = ? AND o.created_at >= ? AND o.status NOT IN ({q})""", (user_id, since, *NOT_DELIVERED)).fetchall()


def _prefs(conn, user_id: int) -> dict:
    """효력 있는 선호 항목(종류별 [(key, value, 반영 비율, item_id)])."""
    out: dict = {}
    now = clock.now_iso()
    for r in P.items_of(conn, user_id):
        if not P.is_effective(r, now) or r["is_sensitive"]:
            continue
        f = 1.0 if r["kind"] == "recent_preference" else STATUS_FACTOR.get(r["confirm_status"], 0.0)
        if f <= 0:
            continue
        out.setdefault(r["kind"], []).append((r["key"], P._value(r), f, r["id"]))
    return out


# ---------------------------------------------------------------- 8단계
def run_pipeline(conn, subject_user_id: int, *, placed_by_user_id: int, restaurant_id: int | None = None) -> dict:
    """읽기만 한다(행동 항목 갱신·기록은 recommend 가 한다). 단계별 기록과 순위를 돌려준다."""
    now = clock.now()
    now_kst = clock.kst(now)
    stages: list[dict] = []
    excluded: dict = {}

    def stage(step: int, before: int, after: list, reasons: dict, **extra):
        rec = {"step": step, "name": STAGE_NAMES[step], "before": before, "after": len(after), "excluded": reasons}
        rec.update(extra)
        stages.append(rec)

    def drop(m, reason, reasons, step, record=True):
        reasons[reason] = reasons.get(reason, 0) + 1
        if record and step >= 2:
            excluded[m["id"]] = reason

    menus = _load_menus(conn, restaurant_id)
    total = len(menus)

    # ① 지역·영업
    has_addr, area = _user_area(conn, subject_user_id)
    hours = _hours(conn, {m["restaurant_id"] for m in menus})
    open_cache: dict = {}
    s1, reasons = [], {}
    for m in menus:
        rid = m["restaurant_id"]
        if has_addr and area is None:
            drop(m, "address_out_of_service_area", reasons, 1)
            continue
        if m["r_status"] not in ("partner", "demo"):
            drop(m, "not_partner", reasons, 1)
            continue
        if not m["r_approved"]:
            drop(m, "not_approved", reasons, 1)
            continue
        if m["r_open_state"] != "auto":
            drop(m, "paused", reasons, 1)
            continue
        if m["r_area"] is None or (area is not None and m["r_area"] != area):
            drop(m, "out_of_area", reasons, 1)
            continue
        if m["r_delivery"] != 1:
            drop(m, "delivery_unavailable" if m["r_delivery"] == 0 else "delivery_unknown", reasons, 1)
            continue
        if rid not in open_cache:
            open_cache[rid] = open_now(hours.get(rid, []), now_kst)
        ok, why = open_cache[rid]
        if not ok:
            drop(m, why, reasons, 1)
            continue
        s1.append(m)
    stage(1, total, s1, reasons, has_address=has_addr)

    # ② 품절·판매 중지
    s2, reasons = [], {}
    for m in s1:
        if not m["is_available"]:
            drop(m, "unavailable", reasons, 2)
        elif m["sold_out"]:
            drop(m, "sold_out", reasons, 2)
        else:
            s2.append(m)
    stage(2, len(s1), s2, reasons)

    # ③ 알레르기·필수 제한·건강 조건 — 절대 완화하지 않는다
    cons = P.constraints(conn, subject_user_id)
    strict_allergy = _role(conn, subject_user_id) == "child"
    conds = _conditions(conn, cons["health_conditions"])
    legacy_rules = {"conditions": conds}
    s3, reasons = [], {}
    for m in s2:
        ac = safety.allergy_check(m["allergens"], cons["allergies"])
        m["_allergy"] = ac
        if (cons["allergies"] or strict_allergy) and ac["result"] != "not_listed":     # 아이는 알레르기 정보 없는 메뉴도 뺀다(장바구니와 같다)
            drop(m, "allergy_blocked" if ac["result"] == "blocked" else "allergy_unknown", reasons, 3)
            continue
        if not all(t in m["tags"] for t in cons["required_tags"]):
            drop(m, "required_tag_missing", reasons, 3)
            continue
        bad = None
        for d in cons["dietary_restrictions"]:
            hay = [m["name"] or "", m["ingredients_text"] or ""] + list(m["tags"]) + list(m["allergens"] or [])
            if any(d in h for h in hay):
                bad = "dietary_blocked"
                break
            if m["allergens"] is None and not m["ingredients_text"]:
                bad = "dietary_unknown"
                break
        if bad:
            drop(m, bad, reasons, 3)
            continue
        if conds:
            nut = {"menus": {m["id"]: {k: m[k] for k in P.NUTRIENTS} if m["n_menu"] else {}}}
            hc = rules.health_check({"id": m["id"], "nutritionTags": m["tags"]}, [c["id"] for c in conds], legacy_rules, nut)
            m["_health"] = _health_check_contract(hc)
            if not hc["ok"]:
                res = {i["result"] for i in hc["items"] if i["result"] != "ok"}
                drop(m, "health_over" if "over" in res else ("health_missing_tag" if "missingTag" in res else "health_unknown"),
                     reasons, 3)
                continue
        s3.append(m)
    stage(3, len(s2), s3, reasons, allergies=len(cons["allergies"]), required_tags=len(cons["required_tags"]),
          dietary_restrictions=len(cons["dietary_restrictions"]), health_conditions=[c["id"] for c in conds])

    # ④ 보호자 한도·주문 조건
    s4, reasons = [], {}
    lim = _limits_module()
    allowed = _allowed_for(conn, subject_user_id, restaurant_id, lim)
    for m in s3:
        if m["price"] is None:
            drop(m, "price_unknown", reasons, 4)
            continue
        if m["r_min"] is not None and m["price"] < m["r_min"]:
            drop(m, "below_min_order", reasons, 4)
            continue
        if allowed is not None and m["id"] not in allowed:
            drop(m, "not_allowed", reasons, 4)
            continue
        m["_requires_approval"] = False
        if lim is not None:
            pv = lim.preview(conn, user_id=subject_user_id, placed_by_user_id=placed_by_user_id, restaurant_id=m["restaurant_id"],
                             menu_ids=[m["id"]], total_amount=m["price"] + (m["r_fee"] or 0))
            if not pv.allowed:
                drop(m, pv.block_code or "limit_blocked", reasons, 4)
                continue
            m["_requires_approval"] = bool(pv.requires_approval)
        s4.append(m)
    stage(4, len(s3), s4, reasons, limits_checked=lim is not None,
          **({} if lim is not None else {"skipped": "limits_service_unavailable"}))

    # ⑤ 선호·최근 주문
    prefs = _prefs(conn, subject_user_id)
    days = int(P.setting(conn, "recent_order_days"))
    recent = _recent_orders(conn, subject_user_id, days)
    recent_menu = {r["menu_id"] for r in recent if r["menu_id"]}
    recent_cat = {r["food_category"] for r in recent if r["food_category"]}
    required = set(cons["required_tags"])
    for m in s4:
        f = []
        for key, _v, k, iid in prefs.get("category_pref", []):
            if key == m["food_category"]:
                f.append(("category_pref", WEIGHTS["category_pref"] * k, key, iid))
        for key, _v, k, iid in prefs.get("tag_pref", []):
            if key in m["tags"] and key not in required:
                f.append(("tag_pref", WEIGHTS["tag_pref"] * k, key, iid))
        for kind in ("food_like", "food_dislike"):
            for key, _v, k, iid in prefs.get(kind, []):
                if _matches(key, m):
                    f.append((kind, WEIGHTS[kind] * k, key, iid))
        for key, v, k, iid in prefs.get("recent_preference", []):
            if _matches(key, m):
                pol = (v or {}).get("polarity") if isinstance(v, dict) else None
                if pol in ("like", "dislike"):
                    f.append((f"recent_{pol}", WEIGHTS[f"recent_{pol}"] * k, key, iid))
        for key, _v, k, iid in prefs.get("restaurant_pref", []):
            if key in (str(m["restaurant_id"]), m["r_name"]):
                f.append(("restaurant_pref", WEIGHTS["restaurant_pref"] * k, key, iid))
        if m["id"] in recent_menu:
            f.append(("recent_same_menu", WEIGHTS["recent_same_menu"], m["id"], None))
        if m["food_category"] in recent_cat:
            f.append(("recent_same_category", WEIGHTS["recent_same_category"], m["food_category"], None))
        m["_factors"] = f
    stage(5, len(s4), s4, {}, recent_orders=len(recent), preference_items=sum(len(v) for v in prefs.values()))
    _add_child_order(conn, s4, subject_user_id)         # D30(T036): 아이는 보호자가 정한 순서도 점수에 — 작은 함수로 분리

    # ⑥ 시간대·가격
    slot = P.time_slot(now_kst.hour)
    for m in s4:
        for key, _v, k, iid in prefs.get("time_pattern", []):
            s, _, cat = key.partition(":")
            if s == slot and cat == m["food_category"]:
                m["_factors"].append(("time_pattern", WEIGHTS["time_pattern"] * k, key, iid))
        for key, v, k, iid in prefs.get("price_pref", []):
            if key == "max" and isinstance(v, int) and m["price"] > v:
                m["_factors"].append(("price_over_max", WEIGHTS["price_over_max"] * k, v, iid))
            if key == "min" and isinstance(v, int) and m["price"] < v:
                m["_factors"].append(("price_under_min", WEIGHTS["price_under_min"] * k, v, iid))
    stage(6, len(s4), s4, {}, time_slot=slot)
    _add_popularity(conn, s4, subject_user_id)          # D32(T037): 다른 사용자 별점 — 작은 함수로 분리

    # ⑦ 순위
    for m in s4:
        m["_score"] = round(sum(x[1] for x in m["_factors"]), 3)
    ranked = sorted(s4, key=lambda m: (-m["_score"], m["price"], m["id"]))
    stage(7, len(s4), ranked, {})

    # ⑧ 이유
    for m in ranked:
        m["_reason"] = reason_text(m, conds)
    stage(8, len(ranked), ranked, {})

    zero = None
    if not ranked:
        zero = _zero_reason(stages, total)
    return {"ranked": ranked, "stages": stages, "excluded": excluded, "conditions": conds, "constraints": cons, "zero": zero}


def _add_popularity(conn, menus: list, subject_user_id: int) -> None:
    """D32(T037, backend-engineer): 메뉴별 별점(본인 리뷰 제외, 표본 보정 평균)을 점수 요소 'popularity' 로 더한다.
    값 = (보정 평균 − 전체 평균) × 가중치(설정 review_popularity_weight). 리뷰가 없는 메뉴는 요소가 없다(0).
    요소 값(dict)에 평균·표본 수·가중치·카드 이유를 남긴다(recommendation_logs.candidates_json)."""
    from . import reviews
    pop = reviews.menu_popularity(conn, [m["id"] for m in menus], exclude_user_id=subject_user_id)
    if not pop:
        return
    w = float(reviews.setting(conn, "review_popularity_weight"))
    for m in menus:
        p = pop.get(m["id"])
        if not p or not w:
            continue
        val = round((p["adjusted"] - p["global_mean"]) * w, 3)
        if val:
            m["_factors"].append(("popularity", val, {**p, "weight": w, "reason": reviews.popularity_reason(p, conn)}, None))


# ---------------------------------------------------------------- 역할별(D30·D31, T036)
def _role(conn, user_id: int) -> str | None:
    r = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    return r["role"] if r else None


def _allowed_for(conn, subject_user_id: int, restaurant_id: int | None, lim):
    """④단계 허용 메뉴. 어르신·일반은 limits.allowed_menu_ids(허용 목록 또는 빼는 메뉴), 아이는 보호자가 고른 메뉴만
    (D35: menus_mode 와 상관없이, 고른 게 없으면 빈 집합)."""
    if _role(conn, subject_user_id) == "child":
        from . import cart
        a = cart.member_allowed_menu_ids(conn, subject_user_id, "child", restaurant_id)
        return set() if a == "unavailable" else a
    return lim.allowed_menu_ids(conn, subject_user_id, restaurant_id) if lim is not None else None


def _add_child_order(conn, menus: list, subject_user_id: int) -> None:
    """아이: 보호자가 허용 목록에 넣은 순서를 작은 점수(guardian_order, 0~1)로 더한다. 아이 선호(category_pref·tag_pref 는 ⑤에서 이미 반영)가
    같으면 보호자가 앞에 둔 메뉴가 먼저 나온다. 행동 기반 항목은 만들지 않는다(recommend 가 아이에게는 refresh 를 건너뛴다)."""
    if not menus or _role(conn, subject_user_id) != "child":
        return
    order = {r["menu_id"]: r["sort_order"] for r in conn.execute(
        "SELECT menu_id, sort_order FROM limit_allowed_menus WHERE member_user_id = ?", (subject_user_id,))}
    n = max(len(order), 1)
    for m in menus:
        if m["id"] in order:
            m["_factors"].append(("guardian_order", round(WEIGHTS["guardian_order"] * (n - order[m["id"]]) / n, 3), order[m["id"]], None))


def child_reason(m: dict) -> str:
    """아이 카드의 쉬운 이유(반말·짧게). 별점 이유(T037)가 있으면 그것을 쓴다."""
    pos = sorted([x for x in m.get("_factors", []) if x[1] > 0 and x[0] != "guardian_order"], key=lambda x: -x[1])
    for name, _, key, _ in pos:
        if name == "popularity" and (key or {}).get("reason"):
            return key["reason"]
        if name in ("category_pref", "tag_pref", "food_like"):
            return f"좋아하는 '{key}' 음식이야"
    return "엄마 아빠가 골라 준 음식이야"


def reason_text(m: dict, conds: list) -> str:
    """쉬운 추천 이유 한 줄. '안전해요'라고 쓰지 않는다."""
    pos = sorted([x for x in m.get("_factors", []) if x[1] > 0], key=lambda x: -x[1])
    pos = [x for x in pos if x[0] != "popularity" or (x[2] or {}).get("reason")]      # 표본이 적은 별점은 이유로 쓰지 않는다
    if pos:
        name, _, key, _ = pos[0]
        if name == "recent_like":
            return "요즘 드시고 싶다고 하신 음식이에요"
        if name == "category_pref":
            return f"좋아하시는 {key} 종류예요"
        if name == "food_like":
            return f"좋아하시는 '{key}' 메뉴예요"
        if name == "tag_pref":
            return f"'{key}' 표시가 있는 메뉴예요(가게 표시 기준)"
        if name == "time_pattern":
            return "이 시간에 자주 드시던 종류예요"
        if name == "restaurant_pref":
            return "자주 찾으시던 가게예요"
        if name == "popularity":
            return key["reason"]
    if conds:
        return "건강 조건 참고값에 맞춰 골랐어요(의학적 기준은 아니에요)"
    return "지금 주문할 수 있는 메뉴예요"


def _zero_reason(stages: list, total: int) -> str:
    if total == 0:
        return "no_orderable_menus"
    for s in stages:
        if s["before"] > 0 and s["after"] == 0:
            ex = s["excluded"]
            if s["step"] == 1:
                return "address_out_of_service_area" if ex.get("address_out_of_service_area") else "no_open_restaurants"
            if s["step"] == 2:
                return "all_sold_out"
            if s["step"] == 3:
                health = sum(v for k, v in ex.items() if k.startswith("health_"))
                if health and health >= max(ex.values()):
                    return "health_conditions_too_strict"
                if ex.get("allergy_unknown", 0) >= max(ex.values()):
                    return "allergy_info_missing"
                return "restrictions_too_strict"
            if s["step"] == 4:
                return "limits_or_order_conditions"
    return "no_orderable_menus"


# ---------------------------------------------------------------- 응답 모양
def reco_menu(m: dict) -> dict:
    """RecoMenu = Menu(짧게) + reason, restaurant, total_preview, allergy_check."""
    fee = m["r_fee"]
    nut = None
    if m["n_menu"]:
        nut = {k: m[k] for k in P.NUTRIENTS}
        nut.update(confidence=m["n_conf"], is_estimate=m["n_conf"] != "verified", basis=m["n_basis"],
                   sources=_j(m["n_sources"], []), disclaimer="추정치예요. 정확한 값이 아니에요" if m["n_conf"] != "verified" else "")
    img = m["image_path"] if m["image_path"] and (m["image_path"].startswith("/") or m["image_path"].startswith("http")) else None
    return {
        "id": m["id"], "restaurant_id": m["restaurant_id"], "restaurant_name": m["r_name"], "code": m["code"], "name": m["name"],
        "description": m["description"], "price": m["price"], "food_category": m["food_category"], "tags": m["tags"],
        "allergens": m["allergens"], "allergen_status": m["allergen_status"], "is_available": bool(m["is_available"]),
        "sold_out": bool(m["sold_out"]), "orderable": True, "not_orderable_reason": None,
        "allergy_check": m.get("_allergy"), "nutrition": nut, "health_check": m.get("_health"),
        "image_url": img, "image_is_example": bool(m["image_is_example"]),
        "requires_approval": bool(m.get("_requires_approval")),
        "reason": m["_reason"],
        "restaurant": {"id": m["restaurant_id"], "name": m["r_name"], "is_demo": m["r_status"] == "demo"},
        "total_preview": {"items_amount": m["price"], "delivery_fee": fee,
                          "total_amount": None if fee is None else m["price"] + fee},
    }


def health_note(conds: list) -> str | None:
    if not conds:
        return None
    if len(conds) == 1:
        return conds[0]["note"] or "건강을 생각해서 골랐어요"
    return "건강을 생각해서 골랐어요"


# ---------------------------------------------------------------- API 진입점
def resolve_subject(conn, actor, for_user_id: int | None) -> int:
    """D30(T036): 아이도 본인 추천을 받는다(보호자가 허용한 메뉴 안에서만, 행동 기반 항목 없음). 아이는 다른 사람 것을 볼 수 없다.
    보호자는 연결된 구성원(active, 아이 포함 — 아이 화면 미리 보기)만."""
    if actor.role == "child":
        if for_user_id not in (None, actor.user_id):
            raise errors.not_found()
        return actor.user_id
    return access.resolve_subject(conn, actor, for_user_id, "health", action="view", resource="recommendations")


def recommend(conn, actor, for_user_id: int | None = None, *, restaurant_id: int | None = None, include_more: bool = True,
              via: str = "app") -> dict:
    """GET /api/recommendations 와 음성 get_recommendations. 쓰기 트랜잭션 안에서 부른다(행동 항목 갱신·기록)."""
    uid = resolve_subject(conn, actor, for_user_id)
    is_child = _role(conn, uid) == "child"
    if not is_child:                       # 아이에게는 행동 기반 개인화 항목을 만들지 않는다
        P.refresh_behavior_items(conn, uid)
    res = run_pipeline(conn, uid, placed_by_user_id=actor.user_id, restaurant_id=restaurant_id)
    ranked = res["ranked"]
    if is_child:
        for m in ranked:
            m["_reason"] = child_reason(m)
    cards, more = ranked[:MAX_CARDS], (ranked[MAX_CARDS:MAX_CARDS + MAX_MORE] if include_more else [])
    log_id = write_log(conn, uid, actor.user_id, res, [m["id"] for m in cards + more], via=via)
    zero = res["zero"]
    if is_child and not cards:
        from . import cart
        if not cart.member_allowed_menu_ids(conn, uid, "child"):
            zero = "child_menu_not_set"            # D35: 보호자가 아직 음식을 고르지 않음(아이 화면 문구는 프론트)
    return {"for_user_id": uid, "cards": [reco_menu(m) for m in cards], "more": [reco_menu(m) for m in more],
            "health_note": health_note(res["conditions"]), "disclaimer": DISCLAIMER, "zero_result_reason": zero,
            "log_id": log_id, "algorithm_version": ALGORITHM_VERSION}


def write_log(conn, user_id: int, requested_by: int | None, res: dict, result_ids: list, *, via: str = "app") -> int:
    cands = {"scored": [{"menu_id": m["id"], "rank": i + 1, "score": m["_score"],
                         "factors": [{"factor": f[0], "weight": f[1], "value": f[2], "item_id": f[3]} for f in m["_factors"]]}
                        for i, m in enumerate(res["ranked"])],
             "excluded": {str(k): v for k, v in res["excluded"].items()}}
    return conn.execute(
        """INSERT INTO recommendation_logs(user_id, requested_by_user_id, algorithm_version, weights_json, stages_json, candidates_json,
                                           result_menu_ids_json, via, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (user_id, requested_by, ALGORITHM_VERSION, json.dumps({"weights": WEIGHTS, "status_factor": STATUS_FACTOR}),
         json.dumps(res["stages"], ensure_ascii=False), json.dumps(cands, ensure_ascii=False), json.dumps(result_ids),
         "voice" if via == "voice" else "app", clock.now_iso())).lastrowid


def record_feedback(conn, actor, menu_id: int, action: str, *, log_id: int | None = None, for_user_id: int | None = None) -> None:
    """POST /api/recommendations/feedback (selected|rejected). 한 번의 거절로 선호를 바꾸지 않는다 — 반복 기준은 설정값."""
    if action not in ("selected", "rejected"):
        raise errors.bad_request("invalid_request", "보낸 내용을 다시 확인해 주세요", fields={"action": "selected 또는 rejected"})
    if log_id is not None:
        lg = conn.execute("SELECT user_id FROM recommendation_logs WHERE id = ?", (log_id,)).fetchone()
        if not lg:
            raise errors.not_found("추천 기록을 찾을 수 없어요")
        if for_user_id is not None and for_user_id != lg["user_id"]:
            raise errors.bad_request("invalid_request", "추천 기록과 대상이 달라요")
        for_user_id = lg["user_id"]
    uid = resolve_subject(conn, actor, for_user_id)
    if not conn.execute("SELECT 1 FROM menus WHERE id = ?", (menu_id,)).fetchone():
        raise errors.not_found("메뉴를 찾을 수 없어요")
    conn.execute("INSERT INTO recommendation_feedback(user_id, menu_id, log_id, action, created_at) VALUES (?,?,?,?,?)",
                 (uid, menu_id, log_id, action, clock.now_iso()))


def record_order_feedback(conn, user_id: int, menu_ids, action: str, *, log_id: int | None = None) -> None:
    """주문(ordered)·취소(canceled)를 주문 도메인이 스스로 기록할 때 부르는 접점(같은 트랜잭션 안)."""
    if action not in ("ordered", "canceled"):
        raise ValueError(action)
    now = clock.now_iso()
    for mid in menu_ids:
        if mid is not None:
            conn.execute("INSERT INTO recommendation_feedback(user_id, menu_id, log_id, action, created_at) VALUES (?,?,?,?,?)",
                         (user_id, mid, log_id, action, now))


def admin_logs(conn, *, user_id: int | None = None, limit: int = 30) -> list[dict]:
    limit = max(1, min(int(limit or 30), 100))
    sql, params = "SELECT * FROM recommendation_logs", []
    if user_id is not None:
        sql += " WHERE user_id = ?"
        params.append(user_id)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit)).fetchall()
    return [{"id": r["id"], "user_id": r["user_id"], "algorithm_version": r["algorithm_version"], "weights": _j(r["weights_json"]),
             "stages": _j(r["stages_json"]), "candidates": _j(r["candidates_json"]), "result_menu_ids": _j(r["result_menu_ids_json"]),
             "via": r["via"], "created_at": r["created_at"]} for r in rows]


# ---------------------------------------------------------------- 옛 규칙과 비교(원문 10.3 "기존 추천 방식과 비교 평가")
def compare_with_v5(conn, user_id: int, *, restaurant_id: int | None = None) -> dict:
    """같은 후보(①②를 통과한 메뉴)와 같은 사용자 정보로 옛 규칙(rules.recommend/more_menus)과 v6 결과를 나란히 낸다.
    옛 규칙은 알레르기 정보가 없는 메뉴를 따로 보지 않는다 → v6 가 왜 뺐는지(only_v5[].v6_excluded)를 같이 돌려준다.
    읽기만 한다(기록·행동 항목 갱신 없음). 효과(만족도 등)를 말하는 값이 아니다 — 평가는 experiment-designer 프로토콜로."""
    res = run_pipeline(conn, user_id, placed_by_user_id=user_id, restaurant_id=restaurant_id)
    # 후보 = ①·②를 통과한 메뉴(③·④에서 빠진 것도 넣는다 — 옛 규칙이 스스로 거르게). excluded 에는 ②단계부터의 제외만 있다.
    pool = {m["id"] for m in res["ranked"]} | {i for i, why in res["excluded"].items() if why not in ("unavailable", "sold_out")}
    menus = [m for m in _load_menus(conn, restaurant_id) if m["id"] in pool]
    cons = res["constraints"]
    prefs = _prefs(conn, user_id)
    settings = {"allergies": cons["allergies"], "requiredTags": cons["required_tags"],
                "preferredCategories": [k for k, *_ in prefs.get("category_pref", [])],
                "preferredTags": [k for k, *_ in prefs.get("tag_pref", [])],
                "healthConditions": [c["id"] for c in res["conditions"]]}
    legacy_menus = [{"id": m["id"], "category": m["food_category"], "price": m["price"] or 0, "nutritionTags": m["tags"],
                     "allergens": m["allergens"] or [], "available": True} for m in menus]
    nutrition = {"menus": {m["id"]: {k: m[k] for k in P.NUTRIENTS} for m in menus if m["n_menu"]}}
    now_ms = int(clock.now().timestamp() * 1000)
    orders = [{"menuId": r["menu_id"], "category": r["food_category"], "createdAt": int(clock.parse(r["created_at"]).timestamp() * 1000)}
              for r in _recent_orders(conn, user_id, int(P.setting(conn, "recent_order_days")))]
    legacy_rules = {"conditions": res["conditions"]}
    v5_cards = [m["id"] for m in rules.recommend(legacy_menus, settings, orders, now_ms, legacy_rules, nutrition)]
    v5_more = [m["id"] for m in rules.more_menus(legacy_menus, settings, orders, now_ms, legacy_rules, nutrition)]
    v6_cards = [m["id"] for m in res["ranked"][:MAX_CARDS]]
    v6_more = [m["id"] for m in res["ranked"][MAX_CARDS:MAX_CARDS + MAX_MORE]]
    v5_all, v6_all = v5_cards + v5_more, v6_cards + v6_more
    return {"v5": {"cards": v5_cards, "more": v5_more}, "v6": {"cards": v6_cards, "more": v6_more},
            "cards_overlap": len(set(v5_cards) & set(v6_cards)),
            "only_v5": [{"menu_id": i, "v6_excluded": res["excluded"].get(i)} for i in v5_all if i not in v6_all],
            "only_v6": [i for i in v6_all if i not in v5_all],
            "algorithm_version": ALGORITHM_VERSION}
