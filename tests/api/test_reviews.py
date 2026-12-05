"""리뷰(계약 10절, FR-060): 배달·포장이 끝난 실제 주문 1건에 1개, 데모 리뷰 표시, 평점 없으면 null. T021."""
from conftest import err


def setup_order(api, status="delivered", demo=True):
    u = api.general(display_name="박리뷰")
    rid = api.restaurant(status="demo" if demo else "partner")
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o = api.order(u.user_id, rid, [(mid, 1)], status=status)
    return u, rid, o


def test_no_reviews_means_null_rating(api, client):
    rid = api.restaurant()
    r = client.get(f"/api/restaurants/{rid}/reviews").json()
    assert r == {"reviews": [], "rating": None, "has_more": False}
    assert client.get(f"/api/restaurants/{rid}").json()["restaurant"]["rating"] is None


def test_write_review_after_delivery(api, client):
    u, rid, o = setup_order(api)
    shop = api.merchant(rid)
    rv = u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 4, "body": " 부드러웠어요 "})["review"]
    assert rv["rating"] == 4 and rv["body"] == "부드러웠어요" and rv["is_demo"] is True and rv["mine"] is True
    assert rv["order_id"] == o["public_id"] and rv["author_name"] == "박**"
    pub = client.get(f"/api/restaurants/{rid}/reviews").json()
    assert pub["rating"] == {"average": 4.0, "count": 1, "is_demo": True}
    assert pub["reviews"][0]["mine"] is False and pub["reviews"][0]["order_id"] is None      # 남에게 주문 번호를 보이지 않는다
    assert client.get("/api/restaurants").json()["restaurants"][0]["rating"]["count"] == 1
    assert api.events(shop, types=("review.created",))                                       # 가게에 알림
    r = u.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5})
    assert r.status_code == 409 and err(r) == "review_exists"


def test_review_requires_completed_order_and_owner(api):
    u, rid, o = setup_order(api, status="cooking")
    r = u.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5})
    assert r.status_code == 409 and err(r) == "order_not_completed"
    u2, rid2, o2 = setup_order(api, status="picked_up", demo=False)
    other = api.general()
    assert other.post(f"/api/orders/{o2['public_id']}/review", json={"rating": 5}).status_code == 404
    assert u2.post("/api/orders/ord_nope/review", json={"rating": 5}).status_code == 404
    for bad in ({"rating": -1}, {"rating": 6}, {"rating": 3, "body": "가" * 501}, {"rating": 3, "photo": "x"}):     # 0 은 허용(D32)
        assert u2.post(f"/api/orders/{o2['public_id']}/review", json=bad).status_code == 400, bad
    rv = u2.ok("POST", f"/api/orders/{o2['public_id']}/review", 201, json={"rating": 5})["review"]
    assert rv["is_demo"] is False and rv["body"] is None


def test_member_reviews_order_placed_by_guardian(api):
    """D32(T037): 보호자가 대신 주문한 구성원 주문은 구성원(어르신)이 평가한다. 보호자는 그 주문을 평가하지 않는다."""
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o = api.order(s.user_id, rid, [(mid, 1)], status="delivered", placed_by=g.user_id)
    assert g.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5}).status_code == 404
    s.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 5})


def test_edit_delete_and_rewrite(api, client):
    u, rid, o = setup_order(api)
    rv = u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 2, "body": "짰어요"})["review"]
    other = api.general()
    assert other.patch(f"/api/reviews/{rv['id']}", json={"rating": 5}).status_code == 404
    assert other.delete(f"/api/reviews/{rv['id']}").status_code == 404
    up = u.ok("PATCH", f"/api/reviews/{rv['id']}", json={"rating": 3})["review"]
    assert up["rating"] == 3 and up["body"] == "짰어요"
    assert u.ok("PATCH", f"/api/reviews/{rv['id']}", json={"body": ""})["review"]["body"] is None
    assert u.patch(f"/api/reviews/{rv['id']}", json={"rating": 9}).status_code == 400
    assert u.ok("DELETE", f"/api/reviews/{rv['id']}") == {"ok": True}
    assert client.get(f"/api/restaurants/{rid}/reviews").json()["rating"] is None
    assert u.patch(f"/api/reviews/{rv['id']}", json={"rating": 4}).status_code == 404
    again = u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 5})["review"]
    assert again["id"] == rv["id"] and again["rating"] == 5


def test_review_list_paging(api, client):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    for n in (1, 2, 3):
        o = api.order(u.user_id, rid, [(mid, 1)], status="delivered")
        u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": n})
    p1 = client.get(f"/api/restaurants/{rid}/reviews?limit=2").json()
    assert [r["rating"] for r in p1["reviews"]] == [3, 2] and p1["has_more"] is True and p1["rating"]["average"] == 2.0
    p2 = client.get(f"/api/restaurants/{rid}/reviews?limit=2&before={p1['reviews'][-1]['id']}").json()
    assert [r["rating"] for r in p2["reviews"]] == [1] and p2["has_more"] is False
    assert client.get("/api/restaurants/99999/reviews").status_code == 404
