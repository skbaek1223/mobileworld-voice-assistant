"""기존 밥마중(v5) 규칙 — legacy/agent-company/product/server/rules.py 를 그대로 옮긴 것(T016).

함수 본문은 고치지 않았다(머리말과 기본 데이터 폴더만 바꿈). 옛 앱 mock_api.js 와 결과가 같은지는
tests/api/test_legacy_ported.py 가 node 로 대조한다.

v6 에서 쓰는 곳과 주의할 점
- 추천의 3단계(알레르기·필수 제한)·5단계(선호·최근 주문)의 출발점: passes_filter, health_check, score_menu, rank_menus.
  v6 추천(personalization-engineer)은 원문 10.3 의 8단계로 넓히되, "필터는 절대 완화하지 않는다"는 규칙을 그대로 지킨다.
- 한글 조사·호칭 도우미(obj_particle, subj_particle, parent_honorific)는 알림 문구에 그대로 쓴다.
- get_status / can_cancel / notice_list 는 "주문 시각으로 상태를 계산"하던 옛 방식이다. v6 는 상태를 저장하므로
  (app.domain.order_state) 이 함수들은 demo 음식점의 "데모 자동 진행" 시간표와 옛 결과 대조에만 쓴다.
- passes_filter 는 메뉴의 알레르기 정보가 없을 때를 따로 보지 않는다(옛 동작). v6 에서는 정보가 없으면
  'unknown' 으로 판정해야 하므로 app.domain.safety.allergy_check 를 같이 쓴다.
- 건강 기준(나트륨 667mg 등)은 의학적 기준이 아니다(헌장 2-5).
DB·네트워크를 쓰지 않는다.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
# 옛 앱의 data/*.json 이 있는 폴더(읽기 전용 사본)
DEFAULT_APP_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "..", "legacy", "running_app_1116"))

# mock_api.js 와 같은 값 (tests 가 대조한다)
STATUS_TIMES_SEC = [0, 10, 20, 30]
STATUS_KEYS = ["received", "cooking", "delivering", "arrived"]
STATUS_LABELS = {"received": "접수", "cooking": "조리중", "delivering": "배달중", "arrived": "도착", "cancelled": "취소됨"}
STATUS_DESC = {
    "received": "가게에서 주문을 받았어요",
    "cooking": "가게에서 음식을 만들고 있어요",
    "delivering": "배달하는 분이 음식을 가지고 가고 있어요",
    "arrived": "음식이 문 앞에 도착했어요",
    "cancelled": "주문을 취소했어요. 돈은 나가지 않아요",
}
MAX_CARDS = 3
MAX_MORE = 6
MAX_CANDIDATES = 9
RECENT_MS = 3 * 24 * 3600 * 1000
PAYMENTS = ["가상 카드 A", "가상 카드 B"]
GUARDIAN_TITLES = ["자녀분", "따님", "아드님", "보호자"]
DEFAULT_GUARDIAN_TITLE = "자녀분"
ORDERED_BY = ["parent", "guardian"]
HEALTH_DISCLAIMER = "의사·영양사 상담을 대신하지 않아요"

TEXT = {
    "errAddress": "받는 주소를 써 주세요. 지어낸 주소여도 괜찮아요",
    "errPayment": "결제할 카드를 하나 골라 주세요",
    "guardianBlocked": "지금 음식이 오고 있어요. 도착하면 다시 대신 주문할 수 있어요",
}
SIGNUP_TEXT = {
    "name": "이름을 넣어 주세요",
    "idFormat": "아이디는 영어 소문자와 숫자로 4~12자예요",
    "idTaken": "이미 있는 아이디예요. 다른 아이디를 넣어 주세요",
    "password": "비밀번호는 4자 이상이에요",
}
LOGIN_TEXT = {
    "empty": "아이디와 비밀번호를 넣어 주세요",
    "mismatch": "아이디나 비밀번호가 맞지 않아요. 다시 확인해 주세요",
    "codeShort": "번호 6자리를 모두 눌러 주세요",
    "codeMismatch": "번호가 맞지 않아요. 자녀분께 번호를 다시 물어봐 주세요",
}


# ---------------------------------------------------------------- 데이터
def load_data(app_dir=None):
    """product/app/data/*.json 을 읽는다 (앱과 같은 파일)."""
    d = os.path.join(app_dir or DEFAULT_APP_DIR, "data")

    def rd(name):
        with open(os.path.join(d, name), encoding="utf-8") as f:
            return json.load(f)

    return {
        "menus": rd("menus.json"),
        "nutrition": rd("nutrition.json"),
        "health_rules": rd("health_rules.json"),
        "platforms": rd("platforms.json")["platforms"],
        "demo_accounts": rd("demo_accounts.json"),
        "sample_settings": rd("sample_settings.json"),
    }


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------------------------------------------------------- 추천
def tags_of(menu):
    return menu.get("nutritionTags") or menu.get("nutrition_tags") or []


def pref_categories(s):
    return (s and (s.get("preferredCategories") or s.get("categories"))) or []


def is_cancelled(order):
    return bool(order and (order.get("cancelled") or order.get("cancelledAt")))


def health_conditions_of(settings):
    c = settings.get("healthConditions") if settings else None
    return c if isinstance(c, list) else []


def condition_by_id(cid, rules):
    for c in rules.get("conditions", []):
        if c.get("id") == cid:
            return c
    return None


def health_check(menu, condition_ids, rules, nutrition):
    entry = nutrition.get("menus", {}).get(menu["id"], {}) or {}
    tags = tags_of(menu)
    items = []
    for cid in condition_ids or []:
        c = condition_by_id(cid, rules)
        if not c:
            continue
        for key, lim in (c.get("limits") or {}).items():
            v = entry.get(key)
            result = "ok"
            if not _is_num(v):
                result = "unknown"
            elif (_is_num(lim.get("max")) and v > lim["max"]) or (_is_num(lim.get("min")) and v < lim["min"]):
                result = "over"
            items.append({"conditionId": cid, "key": key, "value": v if _is_num(v) else None, "limit": lim, "result": result})
        for t in c.get("requireTags") or []:
            has = t in tags
            items.append({"conditionId": cid, "key": t, "value": t if has else None, "limit": t,
                          "result": "ok" if has else "missingTag"})
    return {"ok": all(it["result"] == "ok" for it in items), "items": items}


def meets_health(menu, condition_ids, rules, nutrition):
    if not condition_ids:
        return True
    return health_check(menu, condition_ids, rules, nutrition)["ok"]


def health_note_text(settings, rules):
    ids = [i for i in health_conditions_of(settings) if condition_by_id(i, rules)]
    if not ids:
        return ""
    if len(ids) == 1:
        return condition_by_id(ids[0], rules)["note"]
    return "건강을 생각해서 골랐어요"


def passes_filter(menu, settings, rules, nutrition):
    if menu.get("available") is False:
        return False
    allergies = (settings or {}).get("allergies") or []
    if any(a in allergies for a in menu.get("allergens") or []):
        return False
    tags = tags_of(menu)
    if not all(t in tags for t in (settings or {}).get("requiredTags") or []):
        return False
    return meets_health(menu, health_conditions_of(settings), rules, nutrition)


def order_category(order, menus):
    if order.get("category"):
        return order["category"]
    for m in menus:
        if m["id"] == order.get("menuId"):
            return m["category"]
    return None


def recent_orders(orders, now):
    return [o for o in orders or [] if not is_cancelled(o) and now - o["createdAt"] <= RECENT_MS]


def score_menu(menu, settings, orders, now, menus):
    score = 0
    if menu["category"] in pref_categories(settings):
        score += 3
    required = (settings or {}).get("requiredTags") or []
    preferred = (settings or {}).get("preferredTags") or []
    for t in tags_of(menu):
        if t in preferred and t not in required:
            score += 1
    recent = recent_orders(orders, now)
    if any(o.get("menuId") == menu["id"] for o in recent):
        score -= 5
    if any(order_category(o, menus) == menu["category"] for o in recent):
        score -= 1
    return score


def rank_menus(menus, settings, orders, now, rules, nutrition):
    scored = [(m, score_menu(m, settings, orders, now, menus)) for m in menus if passes_filter(m, settings, rules, nutrition)]
    # 점수 내림차순 → 가격 오름차순 → id 오름차순
    scored.sort(key=lambda x: (-x[1], x[0]["price"], x[0]["id"]))
    return [m for m, _ in scored]


def recommend(menus, settings, orders, now, rules, nutrition):
    if not settings:
        return []
    return rank_menus(menus, settings, orders, now, rules, nutrition)[:MAX_CARDS]


def more_menus(menus, settings, orders, now, rules, nutrition):
    if not settings:
        return []
    ranked = rank_menus(menus, settings, orders, now, rules, nutrition)
    shown = {m["id"] for m in ranked[:MAX_CARDS]}
    return [m for m in ranked if m["id"] not in shown][:MAX_MORE]


def candidate_list(menus, settings, orders, now, rules, nutrition):
    """B안 후보 (추천 3개 다음 '다른 메뉴', 최대 9개)."""
    return (recommend(menus, settings, orders, now, rules, nutrition)
            + more_menus(menus, settings, orders, now, rules, nutrition))[:MAX_CANDIDATES]


# ---------------------------------------------------------------- 상태·취소
def get_status(order, now, times=None):
    if not order:
        return None
    if is_cancelled(order):
        return "cancelled"
    t = times or STATUS_TIMES_SEC
    e = (now - order["createdAt"]) / 1000
    status = STATUS_KEYS[0]
    for i, key in enumerate(STATUS_KEYS):
        if e >= t[i]:
            status = key
    return status


def can_cancel(order, now):
    return get_status(order, now) == "received"


def is_active(order):
    return bool(order) and not is_cancelled(order) and not order.get("acknowledgedAt")


def ordered_by_of(order):
    return "guardian" if order and order.get("orderedBy") == "guardian" else "parent"


def can_guardian_order(orders, now):
    last = orders[-1] if orders else None
    if not last or is_cancelled(last) or last.get("acknowledgedAt"):
        return True
    return get_status(last, now) == "arrived"


# ---------------------------------------------------------------- 문구 (조사·호칭)
def _last_hangul(word):
    s = str(word or "").strip()
    if not s:
        return -1
    c = ord(s[-1])
    return c - 0xAC00 if 0xAC00 <= c <= 0xD7A3 else -1


def _has_batchim(word):
    h = _last_hangul(word)
    return None if h < 0 else (h % 28) != 0


def obj_particle(word):
    b = _has_batchim(word)
    return "을(를)" if b is None else ("을" if b else "를")


def subj_particle(word):
    b = _has_batchim(word)
    return "이(가)" if b is None else ("이" if b else "가")


def parent_honorific(settings):
    if not settings:
        return "부모님"
    name = str(settings.get("parentName") or "").strip()
    mp = {"어머니": "어머님", "아버지": "아버님", "할머니": "할머님", "할아버지": "할아버님"}
    if not name:
        return "부모님"
    if name in mp:
        return mp[name]
    return name if name.endswith("님") else name + "님"


def notice_list(orders, now, settings, times=None):
    """보호자 알림함 (mock_api.js noticeList 와 같다). 최신이 앞."""
    t = times or STATUS_TIMES_SEC
    out = []
    honor = parent_honorific(settings)
    for o in orders or []:
        name = o["menuName"]
        if ordered_by_of(o) == "guardian":
            first = "내가 " + name + obj_particle(name) + " 대신 주문했어요"
        else:
            first = honor + subj_particle(honor) + " " + name + obj_particle(name) + " 주문하셨어요"
        if o["createdAt"] <= now:
            out.append({"orderId": o["id"], "status": "received", "at": o["createdAt"], "text": first})
        if is_cancelled(o):
            at = o.get("cancelledAt") or o["createdAt"]
            if at <= now:
                out.append({"orderId": o["id"], "status": "cancelled", "at": at, "text": name + obj_particle(name) + " 취소했어요"})
            continue
        texts = {"cooking": name + obj_particle(name) + " 만들고 있어요", "delivering": "배달 기사님이 가고 있어요",
                 "arrived": honor + " 댁에 도착했어요"}
        for i in range(1, len(STATUS_KEYS)):
            at = o["createdAt"] + t[i] * 1000
            if at <= now:
                out.append({"orderId": o["id"], "status": STATUS_KEYS[i], "at": at, "text": texts[STATUS_KEYS[i]]})
    # JS sort 는 안정 정렬이다: at 내림차순, 같으면 원래 순서
    out.sort(key=lambda x: -x["at"])
    return out


# ---------------------------------------------------------------- 설정·가입 검증
def validate_settings(s):
    errors = {}
    if not s or not str(s.get("address") or "").strip():
        errors["address"] = TEXT["errAddress"]
    if not s or s.get("payment") not in PAYMENTS:
        errors["payment"] = TEXT["errPayment"]
    return errors


def normalize_settings(s, now, rules, platforms, family_code):
    """mock_api.js saveSettings 와 같은 모양으로 정리한다 (검증은 validate_settings)."""
    pids = [p["id"] for p in platforms]
    return {
        "parentName": str(s.get("parentName") or "").strip() or "어머니",
        "guardianTitle": s.get("guardianTitle") if s.get("guardianTitle") in GUARDIAN_TITLES else DEFAULT_GUARDIAN_TITLE,
        "address": str(s.get("address")).strip(),
        "payment": s.get("payment"),
        "preferredCategories": list(s.get("preferredCategories") or []),
        "allergies": list(s.get("allergies") or []),
        "requiredTags": list(s.get("requiredTags") or []),
        "preferredTags": list(s.get("preferredTags") or []),
        "healthConditions": [i for i in (s.get("healthConditions") or []) if condition_by_id(i, rules)],
        "platform": s.get("platform") if s.get("platform") in pids else pids[0],
        "familyCode": str(family_code),
        "updatedAt": now,
    }


def norm_id(i):
    return str(i or "").strip().lower()


def validate_signup(f, taken_ids):
    import re
    errors = {}
    i = norm_id(f.get("id"))
    if not str(f.get("name") or "").strip():
        errors["name"] = SIGNUP_TEXT["name"]
    if not re.fullmatch(r"[a-z0-9]{4,12}", i):
        errors["id"] = SIGNUP_TEXT["idFormat"]
    elif i in taken_ids:
        errors["id"] = SIGNUP_TEXT["idTaken"]
    if len(str(f.get("password") or "")) < 4:
        errors["password"] = SIGNUP_TEXT["password"]
    return {"ok": not errors, "errors": errors}
