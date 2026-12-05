"""이벤트 폴링(D05): 자기에게 온 것만, 빠짐없이 이어 받기, 알림함, 도움 요청."""
from conftest import err

from app.core import events
from app.core.db import tx


def _emit(api, type_, **kw):
    with tx(api.conn):
        return events.emit(api.conn, type_, **kw)


def test_cursor_starts_at_now_and_returns_only_new_events(api):
    g = api.guardian()
    _emit(api, "test.old", user_ids=[g.user_id])
    start = g.ok("GET", "/api/events")                       # after 없이 부르면 출발점만 준다
    assert start["events"] == [] and start["last_id"] >= 1 and start["poll_interval_ms"] > 0
    assert g.ok("GET", f"/api/events?after={start['last_id']}")["events"] == []
    _emit(api, "test.new", user_ids=[g.user_id], payload={"n": 1})
    got = g.ok("GET", f"/api/events?after={start['last_id']}")
    assert [(e["type"], e["payload"]) for e in got["events"]] == [("test.new", {"n": 1})]
    assert g.ok("GET", f"/api/events?after={got['last_id']}")["events"] == []


def test_each_role_gets_only_its_own_events(api):
    fam = api.family(seniors=1)
    other = api.guardian()
    m1, m2 = api.merchant(), api.merchant()
    admin = api.admin()
    base = max(c.ok("GET", "/api/events")["last_id"] for c in (fam.guardian, other, m1, admin))
    _emit(api, "t.user", user_ids=[fam.guardian.user_id, fam.guardian.user_id])      # 같은 사람을 두 번 적어도 한 번만
    _emit(api, "t.senior", user_ids=[fam.seniors[0].user_id])
    _emit(api, "t.shop", restaurant_id=m1.restaurant_id)
    _emit(api, "t.admin", to_admins=True)
    types = lambda c: [e["type"] for e in api.events(c, after=base)]
    assert types(fam.guardian) == ["t.user"]
    assert types(fam.seniors[0]) == ["t.senior"]
    assert types(other) == []
    assert types(m1) == ["t.shop"] and types(m2) == []
    assert types(admin) == ["t.admin"]


def test_paging_never_skips(api):
    g = api.guardian()
    start = g.ok("GET", "/api/events")["last_id"]
    for i in range(7):
        _emit(api, "t.seq", user_ids=[g.user_id], payload={"i": i})
        _emit(api, "t.noise", user_ids=[api.user("general")])           # 남의 이벤트가 사이에 낀다
    seen, cursor, rounds = [], start, 0
    while True:
        page = g.ok("GET", f"/api/events?after={cursor}&limit=3")
        seen += [e["payload"]["i"] for e in page["events"]]
        cursor, rounds = page["last_id"], rounds + 1
        if not page["has_more"]:
            break
    assert seen == list(range(7)) and rounds == 3
    assert g.get("/api/events?after=-1").status_code == 400 and g.get("/api/events?limit=1000").status_code == 400


def test_notifications_and_read_state(api):
    g, stranger = api.guardian(), api.guardian()
    _emit(api, "t.quiet", user_ids=[g.user_id])                                            # 알림함에 안 보이는 이벤트
    ids = _emit(api, "t.note", user_ids=[g.user_id], notify=True, title="제목", body="내용")
    _emit(api, "t.note", user_ids=[g.user_id], notify=True, title="둘째", body="내용")
    n = g.ok("GET", "/api/notifications")
    assert [x["title"] for x in n["notifications"]] == ["둘째", "제목"] and n["unread_count"] == 2      # 최신이 앞
    assert stranger.post(f"/api/notifications/{ids[0]}/read").status_code == 404           # 남의 알림은 못 건드린다
    assert g.post(f"/api/notifications/{ids[0]}/read").json() == {"ok": True}
    n = g.ok("GET", "/api/notifications?unread=true")
    assert [x["title"] for x in n["notifications"]] == ["둘째"] and n["unread_count"] == 1
    assert g.post("/api/notifications/read-all").json()["updated"] == 1
    assert g.ok("GET", "/api/notifications")["unread_count"] == 0
    assert stranger.ok("GET", "/api/notifications") == {"notifications": [], "unread_count": 0}


def test_help_request_reaches_guardian_only(api):
    fam = api.family(seniors=1, children=["lower_elementary"])
    g, s, k = fam.guardian, fam.seniors[0], fam.children[0]
    other = api.family(seniors=1).guardian
    h = s.ok("POST", "/api/help-requests", 201, json={"screen": "order_confirm"})["help_request"]
    assert h["status"] == "sent"
    ev = api.events(g, types=("help.requested",))
    assert len(ev) == 1 and ev[0]["notify"] and ev[0]["payload"]["screen"] == "order_confirm" and "도움" in ev[0]["title"]
    assert api.events(other, types=("help.requested",)) == []
    lst = g.ok("GET", "/api/help-requests")["help_requests"]
    assert [(x["id"], x["status"], x["member_id"]) for x in lst] == [(h["id"], "sent", s.member_id)]
    assert other.ok("GET", "/api/help-requests")["help_requests"] == []
    assert other.post(f"/api/help-requests/{h['id']}/seen").status_code == 404
    assert g.post(f"/api/help-requests/{h['id']}/seen").json()["help_request"]["status"] == "seen"
    assert len(api.events(s, types=("help.seen",))) == 1
    # 아동 화면에는 보호자를 재촉하는 길을 두지 않는다(아동 UX F7). 보호자·일반 사용자도 이 API 를 쓰지 않는다.
    assert k.post("/api/help-requests", json={}).status_code == 403
    assert g.post("/api/help-requests", json={}).status_code == 403


def test_help_request_needs_active_link(api):
    fam = api.family(seniors=1, accept=False)
    r = fam.seniors[0].post("/api/help-requests", json={})
    assert (r.status_code, err(r)) == (409, "no_guardian")


def test_order_audience_is_the_linked_family(api):
    """주문 이벤트는 먹을 사람·넣은 사람·결제 책임자와 연결된(active) 가족의 보호자에게만 간다."""
    linked = api.family(seniors=1)
    pending = api.family(seniors=1, accept=False)              # 어르신이 아직 연결을 받아들이지 않음
    rid = api.restaurant()
    mid = api.menu(rid, "들깨미역국 정식", 8500)
    stranger = api.general()
    o1 = api.order(linked.seniors[0].user_id, rid, [(mid, 1)], payer=linked.seniors[0].user_id)
    o2 = api.order(pending.seniors[0].user_id, rid, [(mid, 1)], payer=pending.seniors[0].user_id)
    assert set(events.order_audience(api.conn, o1["id"])["user_ids"]) == {linked.seniors[0].user_id, linked.guardian.user_id}
    assert events.order_audience(api.conn, o2["id"])["user_ids"] == [pending.seniors[0].user_id]
    assert [e["payload"]["order_id"] for e in api.events(linked.guardian, types=("order.created",))] == [o1["public_id"]]
    assert api.events(pending.guardian, types=("order.created",)) == []
    assert api.events(stranger, types=("order.created",)) == []
