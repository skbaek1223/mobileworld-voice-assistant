"""고객 문의(계약 11.5) — T022."""
from __future__ import annotations

from app.core.db import tx
from conftest import err


def test_platform_inquiry_and_messages(api, db):
    u = api.general()
    admin = api.admin()
    q = u.ok("POST", "/api/inquiries", 201, json={"target": "platform", "category": "account", "title": " 로그인 ", "body": "로그인이 안 돼요"})["inquiry"]
    assert q["status"] == "open" and q["title"] == "로그인" and q["order_id"] is None
    assert q["messages"] == [{"author_role": "general", "body": "로그인이 안 돼요", "created_at": q["created_at"], "mine": True}]
    assert api.events(admin, types=("inquiry.created",))
    lst = u.ok("GET", "/api/inquiries")
    assert [x["id"] for x in lst["inquiries"]] == [q["id"]] and "messages" not in lst["inquiries"][0] and lst["has_more"] is False
    q2 = u.ok("POST", f"/api/inquiries/{q['id']}/messages", 201, json={"body": "다시 해 봐도 안 돼요"})["inquiry"]
    assert len(q2["messages"]) == 2
    # 쓴 사람만
    other = api.general()
    assert other.get(f"/api/inquiries/{q['id']}").status_code == 404
    assert other.post(f"/api/inquiries/{q['id']}/messages", json={"body": "x"}).status_code == 404
    # 끝난 문의
    with tx(db):
        db.execute("UPDATE inquiries SET status = 'closed' WHERE id = ?", (q["id"],))
    r = u.post(f"/api/inquiries/{q['id']}/messages", json={"body": "또"})
    assert r.status_code == 409 and err(r) == "inquiry_closed"


def test_validation(api):
    u = api.general()
    assert u.post("/api/inquiries", json={"target": "moon", "title": "a", "body": "b"}).status_code == 400
    assert u.post("/api/inquiries", json={"target": "platform", "category": "weird", "title": "a", "body": "b"}).status_code == 400
    assert u.post("/api/inquiries", json={"target": "platform", "title": "  ", "body": "b"}).status_code == 400
    assert u.post("/api/inquiries", json={"target": "platform", "title": "a" * 101, "body": "b"}).status_code == 400
    assert u.post("/api/inquiries", json={"target": "restaurant", "title": "a", "body": "b"}).status_code == 400
    assert u.post("/api/inquiries", json={"target": "restaurant", "restaurant_id": 99999, "title": "a", "body": "b"}).status_code == 404


def test_restaurant_inquiry_with_order(api):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    m = api.merchant()
    mid = api.menu(m.restaurant_id, "국밥", 9000)
    o = api.order(s.user_id, m.restaurant_id, [(mid, 1)], status="delivered")
    q = s.ok("POST", "/api/inquiries", 201, json={"target": "restaurant", "order_id": o["public_id"], "category": "order",
                                                    "title": "국이 식었어요", "body": "국이 식어서 왔어요"})["inquiry"]
    assert q["restaurant_id"] == m.restaurant_id and q["order_id"] == o["public_id"]
    assert q["messages"][0]["author_role"] == "senior"
    assert api.events(m, types=("inquiry.created",))
    # 연결된 보호자도 그 주문으로 문의할 수 있고, 남의 주문으로는 404
    fam.guardian.ok("POST", "/api/inquiries", 201, json={"target": "platform", "order_id": o["public_id"], "category": "refund",
                                                         "title": "환불", "body": "환불 문의"})
    assert api.general().post("/api/inquiries", json={"target": "platform", "order_id": o["public_id"], "title": "a", "body": "b"}).status_code == 404
    # 다른 가게 id 와 주문이 맞지 않으면 400
    other_rid = api.restaurant()
    r = s.post("/api/inquiries", json={"target": "restaurant", "order_id": o["public_id"], "restaurant_id": other_rid, "title": "a", "body": "b"})
    assert r.status_code == 400


def test_roles(api):
    fam = api.family(seniors=0, children=["preschool"])
    assert err(fam.children[0].get("/api/inquiries")) == "forbidden_role"
    assert api.merchant().get("/api/inquiries").status_code == 403
    assert api.anon().get("/api/inquiries").status_code == 401


def test_paging(api):
    u = api.general()
    ids = [u.ok("POST", "/api/inquiries", 201, json={"target": "platform", "title": f"문의{i}", "body": "내용"})["inquiry"]["id"] for i in range(3)]
    p = u.ok("GET", "/api/inquiries?limit=2")
    assert [x["id"] for x in p["inquiries"]] == [ids[2], ids[1]] and p["has_more"] is True
    assert [x["id"] for x in u.ok("GET", f"/api/inquiries?limit=2&before={ids[1]}")["inquiries"]] == [ids[0]]
