"""주소·서비스 지역(계약 9절, D24, FR-013~015). T021."""
from conftest import err


def body(**kw):
    b = {"label": "집", "sigungu": "성북구", "dong": "안암동", "detail": "(테스트) 101동 101호"}
    b.update(kw)
    return b


def test_service_areas_default_list(client):
    r = client.get("/api/service-areas").json()
    assert [(a["sigungu"], a["dong"]) for a in r["areas"]] == [("성북구", "안암동"), ("성북구", "종암동"), ("동대문구", "제기동")]
    assert r["notice"]


def test_general_creates_in_area_and_out_of_area(api):
    u = api.general()
    a = u.ok("POST", "/api/addresses", 201, json=body())
    assert a["address"]["in_service_area"] is True and a["address"]["is_default"] is True and "message" not in a
    b = u.ok("POST", "/api/addresses", 201, json=body(sigungu="해운대구", dong="우동", label="회사"))
    assert b["address"]["in_service_area"] is False and b["address"]["is_default"] is False
    assert b["message"] == "서비스 준비 지역이에요. 아직 배달이 안 돼요"
    lst = u.ok("GET", "/api/addresses")["addresses"]
    assert [x["id"] for x in lst] == [a["address"]["id"], b["address"]["id"]]          # 기본 주소가 앞


def test_invalid_address_and_unknown_field(api):
    u = api.general()
    r = u.post("/api/addresses", json={"sigungu": "성북구", "dong": " ", "detail": ""})
    assert r.status_code == 400 and err(r) == "invalid_address"
    assert set(r.json()["error"]["fields"]) == {"dong", "detail"}
    r = u.post("/api/addresses", json=body(lat=37.5))
    assert r.status_code == 400 and err(r) == "invalid_request"
    r = u.post("/api/addresses", json=body(detail="가" * 201))
    assert r.status_code == 400 and "detail" in r.json()["error"]["fields"]


def test_senior_and_child_cannot_create(api):
    fam = api.family(seniors=1, children=["lower_elementary"])
    for c in (fam.seniors[0], fam.children[0]):
        r = c.post("/api/addresses", json=body())
        assert r.status_code == 403 and err(r) == "forbidden_role"
    m = api.merchant()
    assert m.get("/api/addresses").status_code == 403


def test_guardian_creates_for_member_and_access_is_logged(api, db):
    fam = api.family(seniors=1, children=["preschool"])
    g, s, k = fam.guardian, fam.seniors[0], fam.children[0]
    a = g.ok("POST", "/api/addresses", 201, json=body(for_user_id=s.user_id, entrance_note="문 앞에 두세요"))["address"]
    assert a["user_id"] == s.user_id
    assert s.ok("GET", "/api/addresses")["addresses"][0]["entrance_note"] == "문 앞에 두세요"
    assert g.ok("GET", f"/api/addresses?for_user_id={s.user_id}")["addresses"][0]["id"] == a["id"]
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ?", (g.user_id, s.user_id)) >= 2
    # 아이 주소: 아이는 {id, label} 만 본다
    g.ok("POST", "/api/addresses", 201, json=body(for_user_id=k.user_id))
    mine = k.ok("GET", "/api/addresses")["addresses"]
    assert len(mine) == 1 and set(mine[0]) == {"id", "label"}
    # 다른 사람 주소 조회는 404
    assert k.get(f"/api/addresses?for_user_id={s.user_id}").status_code == 404
    assert s.get(f"/api/addresses?for_user_id={k.user_id}").status_code == 404


def test_guardian_needs_active_link_and_same_family(api):
    fam = api.family(seniors=1, accept=False)
    g, s = fam.guardian, fam.seniors[0]
    r = g.post("/api/addresses", json=body(for_user_id=s.user_id))
    assert r.status_code == 403 and err(r) == "link_not_active"
    other = api.guardian()
    assert other.post("/api/addresses", json=body(for_user_id=s.user_id)).status_code == 404
    assert other.get(f"/api/addresses?for_user_id={s.user_id}").status_code == 404
    gen = api.general()
    assert gen.post("/api/addresses", json=body(for_user_id=s.user_id)).status_code == 404


def test_patch_default_delete(api):
    u = api.general()
    a = u.ok("POST", "/api/addresses", 201, json=body())["address"]
    b = u.ok("POST", "/api/addresses", 201, json=body(dong="종암동", label="회사"))["address"]
    out = u.ok("PATCH", f"/api/addresses/{a['id']}", json={"dong": "우동", "sigungu": "해운대구"})
    assert out["address"]["in_service_area"] is False and out["message"]
    assert u.ok("POST", f"/api/addresses/{b['id']}/default")["address"]["is_default"] is True
    lst = {x["id"]: x for x in u.ok("GET", "/api/addresses")["addresses"]}
    assert lst[a["id"]]["is_default"] is False and lst[b["id"]]["is_default"] is True
    assert u.ok("DELETE", f"/api/addresses/{b['id']}") == {"ok": True}
    lst = u.ok("GET", "/api/addresses")["addresses"]
    assert [x["id"] for x in lst] == [a["id"]] and lst[0]["is_default"] is True       # 남은 주소가 기본이 된다
    other = api.general()
    assert other.patch(f"/api/addresses/{a['id']}", json={"label": "남의 집"}).status_code == 404
    assert other.delete(f"/api/addresses/{a['id']}").status_code == 404
    assert u.patch(f"/api/addresses/{b['id']}", json={"label": "x"}).status_code == 404     # 지운 주소


def test_senior_cannot_patch_own_address_but_guardian_can(api):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    a = g.ok("POST", "/api/addresses", 201, json=body(for_user_id=s.user_id))["address"]
    r = s.patch(f"/api/addresses/{a['id']}", json={"label": "우리집"})
    assert r.status_code == 403 and err(r) == "forbidden_role"
    assert g.ok("PATCH", f"/api/addresses/{a['id']}", json={"label": "어머니 댁"})["address"]["label"] == "어머니 댁"


def test_area_deactivation_reflects_immediately(api, db):
    u = api.general()
    a = u.ok("POST", "/api/addresses", 201, json=body(dong="제기동", sigungu="동대문구"))["address"]
    assert a["in_service_area"] is True
    with db:
        db.execute("UPDATE service_areas SET active = 0 WHERE dong = '제기동'")
    assert u.ok("GET", "/api/addresses")["addresses"][0]["in_service_area"] is False
    assert "제기동" not in [x["dong"] for x in u.ok("GET", "/api/service-areas")["areas"]]
