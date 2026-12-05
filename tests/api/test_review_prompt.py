"""D32(T037): 식사 후 별점 요청(review.prompt) · 0~5점 리뷰 · 별점을 반영한 추천."""
from __future__ import annotations

import json

import pytest

from app.core import clock as app_clock
from app.core import jobs
from app.core.db import tx
from app.services import recommendations as R
from app.services import reviews as RV

from conftest import err


@pytest.fixture(autouse=True)
def no_limits(monkeypatch):
    monkeypatch.setattr(R, "_limits_module", lambda: None)


def run_job(api):
    jobs.run_once("reviews.prompt", api.conn)


def prompts(api, c):
    return api.events(c, types=("review.prompt",))


def set_setting(api, key, value):
    with tx(api.conn):
        api.conn.execute("INSERT OR REPLACE INTO app_settings(key, value_json, updated_at) VALUES (?,?,?)",
                         (key, json.dumps(value), app_clock.now_iso()))


def test_prompt_after_delay_once_demo_1min_real_30min(api, clock):
    u = api.general()
    demo = api.restaurant(status="demo", name="데모 죽집")
    real = api.restaurant(status="partner", name="제휴 식당")
    m1 = api.menu(demo, "전복죽", 9000, allergens=[])
    m2 = api.menu(real, "된장찌개", 8000, allergens=[])
    o_demo = api.order(u.user_id, demo, [(m1, 1)], status="delivered")
    o_real = api.order(u.user_id, real, [(m2, 1)], status="picked_up", fulfillment="pickup")
    o_cancel = api.order(u.user_id, demo, [(m1, 1)], status="canceled")
    o_done = api.order(u.user_id, demo, [(m1, 1)], status="delivered")
    u.ok("POST", f"/api/orders/{o_done['public_id']}/review", 201, json={"rating": 4})      # 이미 평가함 → 안 보냄

    run_job(api)
    assert prompts(api, u) == []                                         # 아직 1분이 안 지남
    clock.advance(seconds=61)
    run_job(api)
    ev = prompts(api, u)
    assert len(ev) == 1 and ev[0]["payload"]["order_id"] == o_demo["public_id"]
    p = ev[0]["payload"]
    assert p["menu_names"] == ["전복죽"] and p["restaurant"] == {"id": demo, "name": "데모 죽집", "is_demo": True}
    assert "별 0개에서 5개" in p["question"] and ev[0]["notify"] is True and p["can_write_body"] is True
    run_job(api)
    assert len(prompts(api, u)) == 1                                     # 한 주문에 한 번
    clock.advance(minutes=30)
    run_job(api)
    ev = prompts(api, u)
    assert [e["payload"]["order_id"] for e in ev] == [o_demo["public_id"], o_real["public_id"]]
    run_job(api)
    assert len(prompts(api, u)) == 2
    assert api.count("review_prompts", "order_id = ?", (o_cancel["id"],)) == 0             # 취소된 주문은 안 보냄
    assert api.count("review_prompts", "order_id = ?", (o_done["id"],)) == 0


def test_delay_setting_and_prompt_goes_to_member_not_guardian(api, clock):
    set_setting(api, "review_prompt_demo_delay_min", 5)
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o = api.order(s.user_id, rid, [(mid, 1)], status="delivered", placed_by=g.user_id)
    clock.advance(minutes=2)
    run_job(api)
    assert prompts(api, s) == []
    clock.advance(minutes=4)
    run_job(api)
    assert [e["payload"]["order_id"] for e in prompts(api, s)] == [o["public_id"]]
    assert prompts(api, g) == []                                         # 대신 주문한 보호자가 아니라 먹은 구성원에게


def test_zero_stars_allowed_and_pending_list(api):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o1 = api.order(s.user_id, rid, [(mid, 1)], status="delivered")
    o2 = api.order(s.user_id, rid, [(mid, 2)], status="delivered")
    api.order(s.user_id, rid, [(mid, 1)], status="cooking")
    pend = s.ok("GET", "/api/reviews/pending")["orders"]
    assert [p["order_id"] for p in pend] == [o2["public_id"], o1["public_id"]]
    assert pend[0]["menu_names"] == ["흰죽"] and pend[0]["rating_range"] == [0, 5] and pend[0]["can_write_body"] is True
    rv = s.ok("POST", f"/api/orders/{o1['public_id']}/review", 201, json={"rating": 0})["review"]
    assert rv["rating"] == 0
    assert [p["order_id"] for p in s.ok("GET", "/api/reviews/pending")["orders"]] == [o2["public_id"]]
    r = s.post(f"/api/orders/{o2['public_id']}/review", json={"rating": 6})
    assert r.status_code == 400 and err(r) == "invalid_review"
    assert api.merchant().get("/api/reviews/pending").status_code == 403


def test_child_stars_only_no_text(api):
    fam = api.family(seniors=0, children=("lower_elementary",))
    c = fam.children[0]
    rid = api.restaurant()
    mid = api.menu(rid, "우유", 2000, allergens=[])
    o = api.order(c.user_id, rid, [(mid, 1)], status="delivered", placed_by=fam.guardian.user_id, payer=fam.guardian.user_id)
    assert c.ok("GET", "/api/reviews/pending")["orders"][0]["can_write_body"] is False
    r = c.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5, "body": "맛있어요"})
    assert r.status_code == 400 and err(r) == "invalid_review"
    rv = c.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 5})["review"]
    assert rv["body"] is None and rv["rating"] == 5
    assert c.patch(f"/api/reviews/{rv['id']}", json={"body": "글"}).status_code == 400
    assert c.ok("PATCH", f"/api/reviews/{rv['id']}", json={"rating": 3})["review"]["rating"] == 3


def test_cannot_review_someone_elses_order(api):
    fam = api.family(seniors=2)
    s1, s2 = fam.seniors
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o = api.order(s1.user_id, rid, [(mid, 1)], status="delivered")
    r = s2.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5})
    assert r.status_code == 404 and err(r) == "not_found"
    assert api.general().post(f"/api/orders/{o['public_id']}/review", json={"rating": 5}).status_code == 404
    assert fam.guardian.post(f"/api/orders/{o['public_id']}/review", json={"rating": 5}).status_code == 404


def _rate(api, rid, menu_id, rating, n):
    for _ in range(n):
        u = api.general()
        o = api.order(u.user_id, rid, [(menu_id, 1)], status="delivered")
        u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": rating})


def _popularity(api, log_id, menu_id):
    row = api.row("SELECT candidates_json FROM recommendation_logs WHERE id = ?", (log_id,))
    for c in json.loads(row["candidates_json"])["scored"]:
        if c["menu_id"] == menu_id:
            return [f for f in c["factors"] if f["factor"] == "popularity"]
    return None


def test_high_rated_menu_moves_up_for_other_users(api):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = api.restaurant(name="데모 한식당")
    a = api.menu(rid, "가 메뉴", 7000, allergens=[])          # 더 싸고 id 도 작다 → 별점이 없으면 앞
    b = api.menu(rid, "나 메뉴", 8000, allergens=[])
    before = s.ok("GET", "/api/recommendations")
    assert [c["id"] for c in before["cards"]][:2] == [a, b]
    _rate(api, rid, b, 5, 4)
    _rate(api, rid, a, 1, 2)
    after = s.ok("GET", "/api/recommendations")
    assert [c["id"] for c in after["cards"]][:2] == [b, a]
    card_b = after["cards"][0]
    assert card_b["reason"] == "다른 분들이 좋아했어요(★5.0, 4명)(데모 리뷰)"
    assert after["cards"][1]["reason"] != card_b["reason"]       # 표본 2개 → 이유로 쓰지 않음
    f = _popularity(api, after["log_id"], b)
    assert f and f[0]["weight"] > 0 and f[0]["value"]["n"] == 4 and f[0]["value"]["avg"] == 5.0
    # 보정 평균: m = (5·4 + 1·2)/6, (5·m + 20)/(5+4)
    m = 22 / 6
    assert abs(f[0]["value"]["adjusted"] - round((5 * m + 20) / 9, 3)) < 1e-6
    assert "score" not in card_b and "weights" not in json.dumps(after)


def test_own_reviews_are_excluded(api):
    fam = api.family(seniors=2)
    s1, s2 = fam.seniors
    rid = api.restaurant()
    a = api.menu(rid, "가 메뉴", 7000, allergens=[])
    b = api.menu(rid, "나 메뉴", 8000, allergens=[])
    for _ in range(4):                                         # s1 본인이 나 메뉴에 별 5개를 4번
        o = api.order(s1.user_id, rid, [(b, 1)], status="delivered")
        s1.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": 5})
    _rate(api, rid, a, 3, 1)                                   # 전체 평균이 생기게 다른 사람 리뷰 1개
    pop_self = RV.menu_popularity(api.conn, [a, b], exclude_user_id=s1.user_id)
    assert b not in pop_self                                   # 본인 리뷰만 있는 메뉴는 본인 추천에 별점이 없다
    pop_other = RV.menu_popularity(api.conn, [a, b], exclude_user_id=s2.user_id)
    assert pop_other[b]["n"] == 4 and pop_other[b]["adjusted"] > pop_other[b]["global_mean"]
    r2 = s2.ok("GET", "/api/recommendations")
    assert [c["id"] for c in r2["cards"]][:2] == [b, a]          # 다른 사용자에게는 앞으로
    r1 = s1.ok("GET", "/api/recommendations")
    assert not _popularity(api, r1["log_id"], b)


def test_restaurant_rating_includes_zero(api, client):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    for n in (0, 4):
        o = api.order(u.user_id, rid, [(mid, 1)], status="delivered")
        u.ok("POST", f"/api/orders/{o['public_id']}/review", 201, json={"rating": n})
    assert client.get(f"/api/restaurants/{rid}/reviews").json()["rating"] == {"average": 2.0, "count": 2, "is_demo": True}
