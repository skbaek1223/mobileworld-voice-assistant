"""개인화 추천 — 계약 16절, 원문 10.3(8단계)·10.4 (T027).

한도 서비스(payment-engineer)는 동시에 만들어지고 있어서, 기본은 '없음'으로 고정하고(no_limits),
4단계는 가짜 한도 모듈로 따로 확인한다.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.core import clock as app_clock
from app.core.db import tx
from app.services import personalization as P
from app.services import recommendations as R

from conftest import err


@pytest.fixture(autouse=True)
def no_limits(monkeypatch):
    monkeypatch.setattr(R, "_limits_module", lambda: None)


def consent(api, uid):
    with tx(api.conn):
        api.conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?, 'health_info', 't', 1, ?, ?)",
                         (uid, uid, app_clock.now_iso()))


def nutrition(db, mid, **v):
    with tx(db):
        db.execute("INSERT INTO menu_nutrition(menu_id, kcal, sodium_mg, sugars_g, protein_g, potassium_mg, confidence, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (mid, v.get("kcal"), v.get("sodium_mg"), v.get("sugars_g"), v.get("protein_g"), v.get("potassium_mg"),
                    v.get("confidence", "low"), app_clock.now_iso()))


def ids(body, part="cards"):
    return [c["id"] for c in body[part]]


def all_ids(body):
    return ids(body) + ids(body, "more")


def test_cards_have_restaurant_name_and_log(api, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = api.restaurant(name="데모 한식당")
    m = [api.menu(rid, f"메뉴{i}", 7000 + i * 100, allergens=[]) for i in range(5)]
    body = s.ok("GET", "/api/recommendations")
    assert body["for_user_id"] == s.user_id and len(body["cards"]) == 3 and len(body["more"]) == 2
    c = body["cards"][0]
    assert c["restaurant"] == {"id": rid, "name": "데모 한식당", "is_demo": True} and c["restaurant_name"] == "데모 한식당"
    assert c["total_preview"] == {"items_amount": 7000, "delivery_fee": 2000, "total_amount": 9000}
    assert c["reason"] and c["allergy_check"]["result"] == "not_listed" and c["orderable"] is True
    assert ids(body) == m[:3]                                         # 점수가 같으면 가격 ↑, id ↑ (옛 규칙)
    assert body["zero_result_reason"] is None and body["algorithm_version"] == R.ALGORITHM_VERSION
    assert "weights" not in json.dumps(body) and "score" not in c         # 점수 요소는 응답에 넣지 않는다
    log = db.execute("SELECT * FROM recommendation_logs WHERE id = ?", (body["log_id"],)).fetchone()
    stages = json.loads(log["stages_json"])
    assert [st["step"] for st in stages] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert stages[3]["skipped"] == "limits_service_unavailable"
    assert json.loads(log["result_menu_ids_json"]) == all_ids(body)
    assert json.loads(log["weights_json"])["weights"]["category_pref"] == 3
    assert s.ok("GET", "/api/recommendations?include_more=false")["more"] == []


def test_stage1_2_only_orderable_open_in_stock(api, db, clock):
    u = api.general()
    api.address(u.user_id)
    ok_r = api.restaurant()
    cand = api.restaurant(status="candidate")
    paused = api.restaurant(open_state="paused")
    unapproved = api.restaurant(status="partner", approved=False)
    nohours = api.restaurant(open_all_day=False)
    lunch = api.restaurant(open_all_day=False)
    with tx(db):
        for wd in range(7):
            db.execute("INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time, break_start, break_end) VALUES (?,?,'11:00','21:00','15:00','17:00')",
                       (lunch, wd))
    good = api.menu(ok_r, "된장찌개", 8000, allergens=[])
    sold = api.menu(ok_r, "김치찌개", 8000, allergens=[], sold_out=1)
    off = api.menu(ok_r, "비빔밥", 8000, allergens=[], is_available=0)
    noprice = api.menu(ok_r, "시가 생선", None, allergens=[])
    lunch_m = api.menu(lunch, "점심 백반", 8000, allergens=[])
    for r_ in (cand, paused, unapproved, nohours):
        api.menu(r_, "다른 메뉴", 8000, allergens=[])
    body = u.ok("GET", "/api/recommendations")
    assert set(all_ids(body)) == {good, lunch_m}                     # 12:00 KST 영업 중
    clock.set_kst(2026, 12, 4, 15, 30)                               # 쉬는 시간
    assert set(all_ids(u.ok("GET", "/api/recommendations"))) == {good}
    log = db.execute("SELECT stages_json, candidates_json FROM recommendation_logs ORDER BY id DESC LIMIT 1").fetchone()
    st = {s["step"]: s for s in json.loads(log["stages_json"])}
    assert st[1]["excluded"] == {"not_partner": 1, "paused": 1, "not_approved": 1, "hours_unknown": 1, "closed": 1}
    assert st[2]["excluded"] == {"sold_out": 1, "unavailable": 1} and st[4]["excluded"] == {"price_unknown": 1}
    assert json.loads(log["candidates_json"])["excluded"][str(sold)] == "sold_out"
    assert u.ok("GET", f"/api/recommendations?restaurant_id={cand}")["zero_result_reason"] == "no_open_restaurants"


def test_out_of_service_area_address(api):
    u = api.general()
    api.address(u.user_id, in_area=False)
    api.menu(api.restaurant(), "된장찌개", 8000, allergens=[])
    body = u.ok("GET", "/api/recommendations")
    assert body["cards"] == [] and body["zero_result_reason"] == "address_out_of_service_area"


def test_allergy_never_relaxed_and_unknown_not_called_safe(api, db):
    u = api.general()
    rid = api.restaurant()
    shrimp = api.menu(rid, "새우볶음밥", 8000, allergens=["새우", "달걀"])
    unknown = api.menu(rid, "오늘의 국", 7000)                     # 알레르기 정보 없음
    plain = api.menu(rid, "들깨미역국", 8500, allergens=[])
    # 알레르기가 없는 사람: 정보 없는 메뉴도 나오지만 '확인 안 됨'으로 표시
    b = u.ok("GET", "/api/recommendations")
    card = {c["id"]: c for c in b["cards"] + b["more"]}
    assert card[unknown]["allergy_check"]["result"] == "unknown" and card[plain]["allergy_check"]["result"] == "not_listed"
    assert "안전" not in json.dumps(b, ensure_ascii=False).replace("안전을 보장하지 않아요", "")
    consent(api, u.user_id)
    u.ok("POST", "/api/profile/items", 201, json={"kind": "allergy", "key": "새우"})
    b = u.ok("GET", "/api/recommendations")
    assert all_ids(b) == [plain]                                     # 겹침(blocked)·정보 없음(unknown) 모두 제외
    st = json.loads(db.execute("SELECT stages_json FROM recommendation_logs WHERE id = ?", (b["log_id"],)).fetchone()[0])
    assert st[2]["excluded"] == {"allergy_blocked": 1, "allergy_unknown": 1}
    # LLM 이 낸 확인 대기 알레르기도 바로 막는다
    with tx(db):
        P.llm_propose(db, u.user_id, "allergy", "들깨")
    db.execute("UPDATE menus SET allergens_json = '[\"들깨\"]' WHERE id = ?", (plain,))
    b = u.ok("GET", "/api/recommendations")
    assert b["cards"] == [] and b["zero_result_reason"] in ("restrictions_too_strict", "allergy_info_missing")


def test_health_conditions_unknown_values_excluded_and_zero_reason(api, db):
    u = api.general()
    consent(api, u.user_id)
    rid = api.restaurant()
    low = api.menu(rid, "저염 미역국", 8000, allergens=[], tags=["저염"])
    high = api.menu(rid, "짠 찌개", 8000, allergens=[])
    nodata = api.menu(rid, "모름 백반", 8000, allergens=[])
    nutrition(db, low, sodium_mg=500)
    nutrition(db, high, sodium_mg=1500)
    u.ok("POST", "/api/profile/items", 201, json={"kind": "health_condition", "key": "hypertension"})
    b = u.ok("GET", "/api/recommendations")
    assert all_ids(b) == [low] and b["health_note"] and "의학적 기준" in b["disclaimer"]
    assert b["cards"][0]["health_check"]["items"][0]["result"] == "ok" and b["cards"][0]["nutrition"]["is_estimate"] is True
    st = json.loads(db.execute("SELECT stages_json FROM recommendation_logs WHERE id = ?", (b["log_id"],)).fetchone()[0])
    assert st[2]["excluded"] == {"health_over": 1, "health_unknown": 1}
    # 개인별 제한(더 엄격한 값)도 적용 → 남는 것이 없으면 0개 + 이유. 조건을 풀어 채우지 않는다.
    u.ok("POST", "/api/profile/items", 201, json={"kind": "health_condition", "key": "hypertension",
                                                    "value": {"limits": {"sodium_mg": {"max": 400}}}})
    b = u.ok("GET", "/api/recommendations")
    assert b["cards"] == [] and b["more"] == [] and b["zero_result_reason"] == "health_conditions_too_strict"
    assert nodata not in all_ids(b)


def test_required_tag_and_dietary_restriction(api):
    u = api.general()
    consent(api, u.user_id)
    rid = api.restaurant()
    a = api.menu(rid, "닭가슴살 채소찜", 9200, allergens=[], tags=["저염"])
    b_ = api.menu(rid, "제육볶음", 8000, allergens=["돼지고기"], tags=["저염"])
    api.menu(rid, "정보없는 저염식", 8000, tags=["저염"])
    api.menu(rid, "짠 국밥", 8000, allergens=[])
    u.ok("POST", "/api/profile/items", 201, json={"kind": "required_tag", "key": "저염"})
    assert set(all_ids(u.ok("GET", "/api/recommendations"))) >= {a, b_}
    u.ok("POST", "/api/profile/items", 201, json={"kind": "dietary_restriction", "key": "돼지고기"})
    assert all_ids(u.ok("GET", "/api/recommendations")) == [a]


def test_preferences_recent_orders_and_reasons(api, db):
    u = api.general()
    rid = api.restaurant()
    fish = api.menu(rid, "고등어구이 정식", 9500, allergens=[], food_category="생선")
    soup = api.menu(rid, "된장찌개 정식", 8000, allergens=[], food_category="국·찌개")
    porridge = api.menu(rid, "전복죽", 10000, allergens=[], food_category="죽", tags=["부드러운음식"])
    u.ok("POST", "/api/profile/items", 201, json={"kind": "category_pref", "key": "생선"})
    u.ok("POST", "/api/profile/items", 201, json={"kind": "tag_pref", "key": "부드러운음식"})
    b = u.ok("GET", "/api/recommendations")
    assert ids(b) == [fish, porridge, soup] and b["cards"][0]["reason"] == "좋아하시는 생선 종류예요"
    # "오늘은 생선 말고"(대화, 일시) → 최근 선호가 장기 선호보다 우선
    with tx(db):
        P.llm_propose(db, u.user_id, "food_dislike", "생선", temporary=True)
    assert ids(u.ok("GET", "/api/recommendations"))[-1] == fish
    # 최근 3일 안에 먹은 메뉴는 내려간다(옛 규칙 −5)
    v = api.general()
    api.order(v.user_id, rid, [(soup, 1)], status="delivered")
    assert ids(v.ok("GET", "/api/recommendations"))[-1] == soup


def test_one_reject_does_not_decide_but_repeats_do(api, db):
    u = api.general()
    rid = api.restaurant()
    a = api.menu(rid, "가자미조림", 8000, allergens=[])
    b = api.menu(rid, "소불고기", 9000, allergens=[])
    first = u.ok("GET", "/api/recommendations")
    assert ids(first) == [a, b]
    u.ok("POST", "/api/recommendations/feedback", json={"log_id": first["log_id"], "menu_id": a, "action": "rejected"})
    assert ids(u.ok("GET", "/api/recommendations")) == [a, b]            # 한 번으로는 바꾸지 않는다
    for _ in range(2):
        u.ok("POST", "/api/recommendations/feedback", json={"menu_id": a, "action": "rejected"})
    assert ids(u.ok("GET", "/api/recommendations")) == [b, a]            # 반복 기준(3) 이상
    it = u.ok("GET", "/api/profile?kind=food_dislike")["items"][0]
    assert it["source"] == "behavior" and it["confirm_status"] == "unconfirmed"
    assert u.post("/api/recommendations/feedback", json={"menu_id": a, "action": "ordered"}).status_code == 400
    assert u.post("/api/recommendations/feedback", json={"menu_id": 999999, "action": "rejected"}).status_code == 404
    other = api.general()
    assert other.post("/api/recommendations/feedback", json={"log_id": first["log_id"], "menu_id": a, "action": "selected"}).status_code == 404


def test_roles_child_guardian(api, db):
    fam = api.family(seniors=1, children=["lower_elementary"])
    g, s, kid = fam.guardian, fam.seniors[0], fam.children[0]
    api.menu(api.restaurant(), "된장찌개", 8000, allergens=[])
    # D30(T036): 아이도 본인 추천을 받는다(보호자가 고른 메뉴만 — 고른 게 없으면 빈 카드), 보호자는 아이 화면을 미리 본다
    assert kid.ok("GET", "/api/recommendations")["cards"] == []
    assert g.ok("GET", f"/api/recommendations?for_user_id={kid.user_id}")["cards"] == []
    assert kid.get(f"/api/recommendations?for_user_id={s.user_id}").status_code == 404
    body = g.ok("GET", f"/api/recommendations?for_user_id={s.user_id}")
    assert body["for_user_id"] == s.user_id and len(body["cards"]) == 1
    assert db.execute("SELECT requested_by_user_id FROM recommendation_logs WHERE id = ?", (body["log_id"],)).fetchone()[0] == g.user_id
    assert api.guardian().get(f"/api/recommendations?for_user_id={s.user_id}").status_code == 404
    fam2 = api.family(seniors=1, accept=False)
    r = fam2.guardian.get(f"/api/recommendations?for_user_id={fam2.seniors[0].user_id}")
    assert r.status_code == 403 and err(r) == "link_not_active"
    m = api.merchant()
    assert m.get("/api/recommendations").status_code == 403


def test_admin_logs(api):
    u = api.general()
    api.menu(api.restaurant(), "된장찌개", 8000, allergens=[])
    u.ok("GET", "/api/recommendations")
    a = api.admin()
    logs = a.ok("GET", f"/api/admin/recommendations/logs?user_id={u.user_id}")["logs"]
    assert len(logs) == 1 and len(logs[0]["stages"]) == 8 and logs[0]["candidates"]["scored"][0]["factors"] == []
    assert u.get("/api/admin/recommendations/logs").status_code == 403


def test_stage4_uses_limits_service(api, monkeypatch):
    u = api.general()
    rid = api.restaurant()
    cheap = api.menu(rid, "잔치국수", 7000, allergens=[])
    pricey = api.menu(rid, "소불고기", 11000, allergens=[])
    hidden = api.menu(rid, "비허용", 7000, allergens=[])
    api.menu(api.restaurant(min_order_amount=10000), "최소주문 미달", 8000, allergens=[])

    def preview(conn, *, user_id, placed_by_user_id, restaurant_id, menu_ids, total_amount):
        over = total_amount > 10000
        return SimpleNamespace(allowed=not over, block_code="limit_per_order_exceeded" if over else None,
                               requires_approval=total_amount > 8000)
    fake = SimpleNamespace(preview=preview, allowed_menu_ids=lambda conn, user_id, restaurant_id=None: {cheap, pricey})
    monkeypatch.setattr(R, "_limits_module", lambda: fake)
    b = u.ok("GET", "/api/recommendations")
    assert all_ids(b) == [cheap]
    assert b["cards"][0]["requires_approval"] is True                     # 7000 + 배달비 2000 > 8000
    lg = api.admin().ok("GET", f"/api/admin/recommendations/logs?user_id={u.user_id}")["logs"][0]
    assert lg["stages"][3]["excluded"] == {"below_min_order": 1, "not_allowed": 1, "limit_per_order_exceeded": 1}
    assert lg["stages"][3]["limits_checked"] is True
    assert hidden not in all_ids(b)


def test_compare_with_v5_on_legacy_demo_menus(api, db, settings):
    """옛 데모 메뉴 12개 + 옛 sample_settings 값: 같은 입력이면 v6 도 옛 규칙과 같은 3개를 고른다.
    알레르기 정보가 없는 메뉴를 넣으면 옛 규칙은 추천하지만 v6 는 뺀다(allergy_unknown)."""
    from app import seed
    with tx(db):
        rid = seed.import_demo_restaurant(db, settings)
    u = api.general()
    for kind, keys in (("category_pref", ["생선", "국·찌개"]), ("required_tag", ["저염"]), ("tag_pref", ["부드러운음식"])):
        for k in keys:
            u.ok("POST", "/api/profile/items", 201, json={"kind": kind, "key": k})
    consent(api, u.user_id)
    u.ok("POST", "/api/profile/items", 201, json={"kind": "allergy", "key": "새우"})
    cmp = R.compare_with_v5(db, u.user_id, restaurant_id=rid)
    assert cmp["v5"]["cards"] == cmp["v6"]["cards"] and len(cmp["v6"]["cards"]) == 3 and cmp["only_v5"] == []
    mystery = api.menu(rid, "오늘의 생선국", 7000, food_category="생선", tags=["저염", "부드러운음식"])   # 알레르기 정보 없음
    cmp = R.compare_with_v5(db, u.user_id, restaurant_id=rid)
    assert mystery in cmp["v5"]["cards"] and mystery not in cmp["v6"]["cards"] + cmp["v6"]["more"]
    assert {"menu_id": mystery, "v6_excluded": "allergy_unknown"} in cmp["only_v5"]
    assert api.count("recommendation_logs") == 0                          # 비교는 읽기만
