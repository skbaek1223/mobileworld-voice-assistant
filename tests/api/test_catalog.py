"""음식점·메뉴·검색·건강 조건(계약 10절, D26, D28). T021."""
import dataclasses
import json

from conftest import err

from app.core import clock as app_clock
from app.core.db import tx


def profile(db, user_id, kind, key, status="confirmed"):
    now = app_clock.now_iso()
    sens = 1 if kind in ("allergy", "health_condition", "dietary_restriction") else 0
    with tx(db):
        db.execute("""INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, created_at, updated_at)
                      VALUES (?,?,?,'true','guardian_entered',?,?,?,?)""", (user_id, kind, key, status, sens, now, now))


def nutrition(db, menu_id, **vals):
    with tx(db):
        db.execute("INSERT INTO menu_nutrition(menu_id, sodium_mg, sugars_g, confidence, updated_at) VALUES (?,?,?,?,?)",
                   (menu_id, vals.get("sodium_mg"), vals.get("sugars_g"), vals.get("confidence", "low"), app_clock.now_iso()))


def candidate(api, name="조사 식당", **kw):
    fields = dict(source_url="https://example.org/place/1", source_type="지도", verified_date="2026-12-01", verify_status="부분확인",
                  source_notes="조사 메모", delivery_fee=None, min_order_amount=None, service_category="죽")
    fields.update(kw)
    return api.restaurant(status="candidate", name=name, open_all_day=False, **fields)


# ---------------------------------------------------------------- 목록·역할(D28)
def test_list_orderable_first_candidate_last_and_nulls_kept(api, client):
    demo = api.restaurant(name="가 데모 식당", service_category="한식·백반")
    cand = candidate(api, name="가나 조사 식당")
    rs = client.get("/api/restaurants").json()["restaurants"]
    ids = [r["id"] for r in rs]
    assert ids.index(demo) < ids.index(cand)
    c = next(r for r in rs if r["id"] == cand)
    assert c["status_label"] == "입점 준비 중" and c["orderable"] is False and c["not_orderable_reason"] == "not_partner"
    assert c["delivery_fee"] is None and c["min_order_amount"] is None          # 모름은 0 이 아니다
    assert c["rating"] is None and c["source"]["verified_date"] == "2026-12-01" and "notes" not in c["source"] and "hours" not in c
    d = next(r for r in rs if r["id"] == demo)
    assert d["orderable"] is True and d["is_demo"] is True and d["status_label"] == "데모 가게" and d["source"] is None


def test_senior_and_child_cannot_browse(api):
    fam = api.family(seniors=1, children=["lower_elementary"])
    rid = api.restaurant()
    for c in (fam.seniors[0], fam.children[0]):
        for url in ("/api/restaurants", "/api/categories", f"/api/restaurants/{rid}", "/api/search?q=죽", f"/api/restaurants/{rid}/reviews"):
            r = c.get(url)
            assert r.status_code == 403 and err(r) == "forbidden_role", url
    for c in (fam.guardian, api.general(), api.admin()):
        assert c.get("/api/restaurants").status_code == 200


def test_categories_counts(api, client):
    api.restaurant(service_category="죽")
    candidate(api, service_category="죽")
    api.restaurant(service_category=None)
    cats = {c["name"]: c["count"] for c in client.get("/api/categories").json()["categories"]}
    assert cats["죽"] == 2 and cats["기타"] == 1


def test_candidate_public_off_hides_candidates(api, client):
    cand = candidate(api)
    mid = api.menu(cand, "전복죽", 12000, price_note="매장별로 다를 수 있음")
    api.setting("candidate_public", False)
    assert cand not in [r["id"] for r in client.get("/api/restaurants").json()["restaurants"]]
    assert client.get(f"/api/restaurants/{cand}").status_code == 404
    assert client.get(f"/api/menus/{mid}").status_code == 404
    assert client.get("/api/categories").json()["categories"] == []
    a = api.admin()
    assert cand in [r["id"] for r in a.ok("GET", "/api/restaurants")["restaurants"]]
    a.ok("GET", f"/api/restaurants/{cand}")


# ---------------------------------------------------------------- 상세·candidate 메뉴(D26)
def test_candidate_detail_menus_have_source(api, client):
    cand = candidate(api)
    m1 = api.menu(cand, "전복죽", 12000, source_url="https://example.org/menu", verified_date="2026-12-01", verify_status="확인됨",
                  price_note="매장별로 다를 수 있음")
    m2 = api.menu(cand, "가격 모름 죽", None)
    d = client.get(f"/api/restaurants/{cand}").json()
    assert d["restaurant"]["source"]["notes"] == "조사 메모" and d["restaurant"]["open_now"] is None and d["restaurant"]["hours"] == []
    menus = {m["id"]: m for m in d["menus"]}
    assert menus[m1]["source"]["price_note"] == "매장별로 다를 수 있음" and menus[m1]["price"] == 12000
    assert menus[m1]["orderable"] is False and menus[m1]["not_orderable_reason"] == "restaurant_not_orderable"
    assert menus[m2]["source"] == {"url": None, "type": None, "verified_date": None, "verify_status": "미확인", "price_note": None}
    assert menus[m1]["allergy_check"] is None and menus[m1]["allergen_status"] == "unknown" and menus[m1]["allergens"] is None


def test_demo_detail_options_categories_nutrition(api, client, db):
    rid = api.restaurant()
    with tx(db):
        cid = db.execute("INSERT INTO menu_categories(restaurant_id, name) VALUES (?, '국·찌개')", (rid,)).lastrowid
    mid = api.menu(rid, "된장찌개 정식", 8000, allergens=["대두"], tags=["저염"], category_id=cid, options=[("밥 양", [("보통", 0), ("많이", 1000)])])
    nutrition(db, mid, sodium_mg=500, confidence="verified")
    d = client.get(f"/api/restaurants/{rid}").json()
    assert d["menu_categories"] == [{"id": cid, "name": "국·찌개"}]
    m = d["menus"][0]
    assert m["category"] == {"id": cid, "name": "국·찌개"} and m["tags"] == ["저염"] and m["allergens"] == ["대두"]
    assert m["option_groups"][0]["options"][1] == {"id": m["option_groups"][0]["options"][1]["id"], "name": "많이", "price_delta": 1000, "is_available": True}
    assert m["nutrition"]["sodium_mg"] == 500 and m["nutrition"]["is_estimate"] is False and m["nutrition"]["disclaimer"]
    assert m["source"] is None and m["orderable"] is True
    assert len(d["restaurant"]["hours"]) == 7


def test_unknown_restaurant_and_menu(client):
    assert client.get("/api/restaurants/99999").status_code == 404
    assert client.get("/api/menus/99999").status_code == 404


# ---------------------------------------------------------------- 영업시간·주문 가능
def _hours(db, rid, rows):
    with tx(db):
        for wd, o, c, bs, be, closed in rows:
            db.execute("""INSERT INTO restaurant_hours(restaurant_id, weekday, open_time, close_time, break_start, break_end, closed)
                          VALUES (?,?,?,?,?,?,?)""", (rid, wd, o, c, bs, be, closed))


def test_orderable_reasons(api, client, db, clock):
    clock.set_kst(2026, 12, 4, 15, 30)                          # 금요일(weekday 4) 15:30
    week = lambda o, c, bs=None, be=None: [(wd, o, c, bs, be, 0) for wd in range(7)]
    open_ = api.restaurant(open_all_day=False); _hours(db, open_, week("11:00", "20:00"))
    brk = api.restaurant(open_all_day=False); _hours(db, brk, week("11:00", "20:00", "15:00", "16:00"))
    late = api.restaurant(open_all_day=False); _hours(db, late, week("18:00", "02:00"))
    nohours = api.restaurant(open_all_day=False)
    paused = api.restaurant(open_state="paused")
    unapproved = api.restaurant(status="partner", approved=False)
    st = {r["id"]: r for r in client.get("/api/restaurants").json()["restaurants"]}
    assert st[open_]["orderable"] is True and st[open_]["open_now"] is True
    assert st[brk]["not_orderable_reason"] == "closed" and st[brk]["open_now"] is False
    assert st[late]["not_orderable_reason"] == "closed"
    assert st[nohours]["not_orderable_reason"] == "hours_unknown" and st[nohours]["open_now"] is None
    assert st[paused]["not_orderable_reason"] == "paused"
    assert st[unapproved]["not_orderable_reason"] == "not_approved"
    clock.set_kst(2026, 12, 5, 1, 0)                            # 토요일 새벽 1시: 금요일 18:00~02:00 영업이 이어진다
    st = {r["id"]: r for r in client.get("/api/restaurants").json()["restaurants"]}
    assert st[late]["orderable"] is True and st[open_]["not_orderable_reason"] == "closed"
    assert [r["id"] for r in client.get("/api/restaurants?orderable=true").json()["restaurants"]] == [late]


# ---------------------------------------------------------------- 필터·정렬·페이지
def test_filters_sort_and_paging(api, client):
    a = api.restaurant(name="가 국밥", delivery_fee=3000, min_order_amount=10000, service_category="국밥·탕")
    b = api.restaurant(name="나 죽집", delivery_fee=1000, min_order_amount=15000, service_category="죽", takeout_available=0)
    c = candidate(api, name="다 조사 죽집")
    get = lambda qs: [r["id"] for r in client.get("/api/restaurants?" + qs).json()["restaurants"]]
    assert get("q=죽") == [b, c]
    assert get("category=죽") == [b, c]
    assert get("max_delivery_fee=2000") == [b]                  # 배달비를 모르는 candidate 는 빠진다
    assert get("max_min_order=12000") == [a]
    assert get("pickup=true") == [a, c] or set(get("pickup=true")) == {a, c}
    assert get("sort=delivery_fee") == [b, a, c]               # 모름(null)은 맨 뒤
    assert get("sort=name") == [a, b, c]
    assert get("status=candidate") == [c]
    first = client.get("/api/restaurants?sort=name&limit=2").json()
    assert [r["id"] for r in first["restaurants"]] == [a, b] and first["has_more"] is True
    nxt = client.get(f"/api/restaurants?sort=name&limit=2&before={b}").json()
    assert [r["id"] for r in nxt["restaurants"]] == [c] and nxt["has_more"] is False
    assert client.get("/api/restaurants?sort=price").status_code == 400
    assert client.get("/api/restaurants?limit=0").status_code == 400
    assert client.get("/api/restaurants?favorites=true").status_code == 401


# ---------------------------------------------------------------- 보는 사람 기준 검사(알레르기·건강·허용 목록)
def test_allergy_checks_for_member_via_guardian(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    profile(db, s.user_id, "allergy", "대두", status="pending_confirmation")      # 확인 대기도 막는 데 쓴다
    rid = api.restaurant()
    soy = api.menu(rid, "된장찌개", 8000, allergens=["대두", "밀"])
    none_ = api.menu(rid, "흰죽", 6000, allergens=[])
    unknown = api.menu(rid, "모르는 메뉴", 7000)
    d = g.ok("GET", f"/api/restaurants/{rid}?for_user_id={s.user_id}")
    m = {x["id"]: x for x in d["menus"]}
    assert m[soy]["allergy_check"] == {"result": "blocked", "matched": ["대두"], "info": "declared"}
    assert m[soy]["not_orderable_reason"] == "allergy_blocked"
    assert m[none_]["allergy_check"]["result"] == "not_listed" and m[none_]["orderable"] is True
    assert m[unknown]["allergy_check"]["result"] == "unknown" and m[unknown]["not_orderable_reason"] == "allergy_unknown"
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ? AND scope = 'health'", (g.user_id, s.user_id)) == 1
    # 보호자 본인 기준(알레르기 없음): 정보 없는 메뉴도 주문 가능, 겹침 없음
    mine = {x["id"]: x for x in g.ok("GET", f"/api/restaurants/{rid}")["menus"]}
    assert mine[soy]["orderable"] is True and mine[unknown]["allergy_check"]["result"] == "unknown"
    # 다른 가족 구성원 기준은 404, 연결 전이면 403
    assert api.guardian().get(f"/api/restaurants/{rid}?for_user_id={s.user_id}").status_code == 404
    pend = api.family(seniors=1, accept=False)
    r = pend.guardian.get(f"/api/restaurants/{rid}?for_user_id={pend.seniors[0].user_id}")
    assert r.status_code == 403 and err(r) == "link_not_active"


def test_retracted_allergy_does_not_block(api, db):
    u = api.general()
    profile(db, u.user_id, "allergy", "대두", status="retracted")
    rid = api.restaurant()
    soy = api.menu(rid, "된장찌개", 8000, allergens=["대두"])
    assert u.ok("GET", f"/api/menus/{soy}")["menu"]["allergy_check"]["result"] == "not_listed"


def test_health_check_and_sold_out_and_price(api, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    profile(db, s.user_id, "health_condition", "hypertension")
    rid = api.restaurant()
    salty = api.menu(rid, "짠 국", 8000, allergens=[]); nutrition(db, salty, sodium_mg=1500)
    mild = api.menu(rid, "싱거운 국", 8000, allergens=[]); nutrition(db, mild, sodium_mg=300)
    nodata = api.menu(rid, "모름 국", 8000, allergens=[])
    soldout = api.menu(rid, "품절 국", 8000, allergens=[], sold_out=1)
    noprice = api.menu(rid, "가격 모름", None, allergens=[])
    get = lambda mid: s.ok("GET", f"/api/menus/{mid}")["menu"]
    m = get(salty)
    assert m["not_orderable_reason"] == "health_blocked" and m["health_check"]["items"][0]["result"] == "over"
    assert m["health_check"]["disclaimer"] and m["nutrition"]["is_estimate"] is True
    assert get(mild)["orderable"] is True and get(mild)["health_check"]["ok"] is True
    n = get(nodata)
    assert n["health_check"]["items"][0]["result"] == "unknown" and n["health_check"]["ok"] is False and n["nutrition"] is None
    assert get(soldout)["not_orderable_reason"] == "sold_out"
    assert get(noprice)["not_orderable_reason"] == "price_unknown"


def test_menu_detail_roles_child_allowlist_and_not_allowed(api, db):
    fam = api.family(seniors=1, children=["lower_elementary"])
    g, s, k = fam.guardian, fam.seniors[0], fam.children[0]
    rid = api.restaurant()
    ok_menu = api.menu(rid, "흰죽", 6000, allergens=[])
    other = api.menu(rid, "떡볶이", 5000, allergens=[])
    unknown = api.menu(rid, "모르는 메뉴", 5000)
    now = app_clock.now_iso()
    with tx(db):
        for uid in (k.user_id, s.user_id):
            db.execute("""INSERT INTO spending_limits(member_user_id, family_id, menus_mode, set_by_user_id, created_at, updated_at)
                          VALUES (?,?, 'allowlist', ?, ?, ?)""", (uid, fam.family_id, g.user_id, now, now))
            for mid in (ok_menu, unknown):
                db.execute("INSERT INTO limit_allowed_menus(member_user_id, menu_id) VALUES (?,?)", (uid, mid))
    # 아이: 허용 음식만 보이고, 알레르기 정보가 없으면 주문 불가
    body = k.ok("GET", f"/api/menus/{ok_menu}")
    assert body["menu"]["orderable"] is True and body["restaurant"] == {"id": rid, "name": body["menu"]["restaurant_name"], "is_demo": True,
                                                                        "status_label": "데모 가게"}
    assert k.get(f"/api/menus/{other}").status_code == 404
    assert k.ok("GET", f"/api/menus/{unknown}")["menu"]["not_orderable_reason"] == "allergy_unknown"
    # 어르신: 메뉴 하나 보기는 되고, 허용 목록 밖이면 not_allowed
    assert s.ok("GET", f"/api/menus/{other}")["menu"]["not_orderable_reason"] == "not_allowed"
    assert s.ok("GET", f"/api/menus/{ok_menu}")["menu"]["orderable"] is True
    # 보호자가 구성원 기준으로 보기
    assert g.ok("GET", f"/api/menus/{other}?for_user_id={s.user_id}")["menu"]["not_orderable_reason"] == "not_allowed"
    assert g.ok("GET", f"/api/menus/{other}")["menu"]["orderable"] is True


# ---------------------------------------------------------------- 검색
def test_search(api, client):
    g = api.guardian()
    rid = api.restaurant(name="안암 죽집", service_category="죽")
    api.menu(rid, "전복죽", 12000, allergens=[])
    api.menu(rid, "야채죽", 8000, allergens=[])
    api.menu(rid, "김밥", 4000, allergens=[])
    cand = candidate(api, name="조사 국수")
    api.menu(cand, "잔치국수 죽 세트", 7000)
    r = g.ok("GET", "/api/search?q=죽")
    assert [x["id"] for x in r["restaurants"]][0] == rid and cand in [x["id"] for x in r["restaurants"]]   # 분류 '죽'
    names = [m["name"] for m in r["menus"]]
    assert names[:2] == ["야채죽", "전복죽"] and names[-1] == "잔치국수 죽 세트"         # 주문 가능한 것이 앞
    assert [m["name"] for m in g.ok("GET", "/api/search?q=죽&price_max=10000&orderable=true")["menus"]] == ["야채죽"]
    assert [m["name"] for m in g.ok("GET", "/api/search?q=죽&price_min=10000")["menus"]] == ["전복죽"]
    r = g.get("/api/search?q=%20")
    assert r.status_code == 400 and err(r) == "query_too_short"
    assert client.get("/api/search?q=죽").status_code == 401
    assert api.admin().get("/api/search?q=죽").status_code == 403


def test_search_escapes_like_wildcards(api):
    g = api.general()
    rid = api.restaurant(name="평범한 가게")
    api.menu(rid, "100% 국산 콩국수", 9000)
    api.menu(rid, "칼국수", 8000)
    assert [m["name"] for m in g.ok("GET", "/api/search?q=%25")["menus"]] == ["100% 국산 콩국수"]


def test_health_conditions_public(client):
    r = client.get("/api/health-conditions").json()
    assert r["is_medical_standard"] is False and r["disclaimer"]
    ids = [c["id"] for c in r["conditions"]]
    assert "hypertension" in ids
    hy = next(c for c in r["conditions"] if c["id"] == "hypertension")
    assert hy["limits"] == {"sodium_mg": {"max": 667}} and isinstance(hy["sources"], list)


def test_seeded_candidates_are_not_orderable(tmp_path, settings):
    """실제 조사 데이터(candidate 29곳)를 넣어도 주문 가능한 가게는 0곳이고, 메뉴마다 출처 칸이 있다."""
    from fastapi.testclient import TestClient
    from app.core import config
    from app.main import create_app
    st = dataclasses.replace(settings, db_path=tmp_path / "seed.db", demo_seed=True)
    with TestClient(create_app(st)) as c:
        from app import seed
        from app.core import db as app_db
        conn = app_db.connect(st.db_path)
        try:
            seed.seed_demo(conn, st)
        finally:
            conn.close()
        rs = c.get("/api/restaurants?limit=100").json()["restaurants"]
        cands = [r for r in rs if r["status"] == "candidate"]
        assert cands and all(not r["orderable"] and r["not_orderable_reason"] == "not_partner" for r in cands)
        d = c.get(f"/api/restaurants/{cands[0]['id']}").json()
        assert d["menus"] and all(m["source"] is not None and not m["orderable"] for m in d["menus"])
        demo = [r for r in rs if r["status"] == "demo"]
        assert len(demo) == 1 and demo[0]["orderable"] is True and rs[0]["id"] == demo[0]["id"]
