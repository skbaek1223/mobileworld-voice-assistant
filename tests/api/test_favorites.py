"""즐겨찾기(계약 10절). T021."""
from conftest import err


def test_favorite_add_list_remove(api):
    u = api.general()
    a, b = api.restaurant(name="가 식당"), api.restaurant(name="나 식당")
    assert u.ok("PUT", f"/api/favorites/restaurants/{a}") == {"ok": True, "is_favorite": True}
    assert u.ok("PUT", f"/api/favorites/restaurants/{a}") == {"ok": True, "is_favorite": True}        # 두 번 눌러도 같다
    u.ok("PUT", f"/api/favorites/restaurants/{b}")
    favs = u.ok("GET", "/api/favorites")["restaurants"]
    assert {r["id"] for r in favs} == {a, b} and all(r["is_favorite"] for r in favs)
    assert [r["id"] for r in u.ok("GET", "/api/restaurants?favorites=true")["restaurants"]] == [a, b]
    assert u.ok("GET", f"/api/restaurants/{a}")["restaurant"]["is_favorite"] is True
    assert u.ok("DELETE", f"/api/favorites/restaurants/{a}") == {"ok": True, "is_favorite": False}
    assert [r["id"] for r in u.ok("GET", "/api/favorites")["restaurants"]] == [b]
    # 다른 사람 목록에는 영향이 없다
    assert api.guardian().ok("GET", "/api/favorites")["restaurants"] == []


def test_favorite_errors_and_roles(api, client):
    u = api.general()
    assert u.put("/api/favorites/restaurants/99999").status_code == 404
    assert u.delete("/api/favorites/restaurants/99999").status_code == 404
    rid = api.restaurant()
    assert client.put(f"/api/favorites/restaurants/{rid}").status_code == 401
    fam = api.family(seniors=1, children=["preschool"])
    for c in (fam.seniors[0], fam.children[0], api.merchant()):
        r = c.put(f"/api/favorites/restaurants/{rid}")
        assert r.status_code == 403 and err(r) == "forbidden_role"
        assert c.get("/api/favorites").status_code == 403


def test_hidden_candidate_drops_from_favorites(api):
    u = api.guardian()
    cand = api.restaurant(status="candidate")
    u.ok("PUT", f"/api/favorites/restaurants/{cand}")
    api.setting("candidate_public", False)
    assert u.ok("GET", "/api/favorites")["restaurants"] == []
    assert u.put(f"/api/favorites/restaurants/{cand}").status_code == 404
