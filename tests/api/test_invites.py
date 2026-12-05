"""초대 번호: 발급·사용·만료·1회용·시도 제한, 어르신 본인 동의, 공유 범위, 연결 해제."""
import pytest
from conftest import err

from app.core import access


def _senior_profile(api):
    g = api.guardian()
    s = api.add_member(g, "senior", link=False)
    return g, s


def _issue(g, member_id):
    return g.ok("POST", f"/api/family/members/{member_id}/invite", 201)["invite"]


def test_issue_and_redeem(api, db, settings):
    g, s = _senior_profile(api)
    inv = _issue(g, s.member_id)
    assert len(inv["code"]) == settings.invite_digits == 8 and inv["code"].isdigit()
    assert inv["code_display"] == inv["code"][:4] + " " + inv["code"][4:] and inv["single_use"] is True and inv["ttl_sec"] == 900
    stored = " ".join(str(v) for r in db.execute("SELECT * FROM invites") for v in tuple(r))
    assert inv["code"] not in stored                         # 번호 원문은 DB 에 없다
    assert g.ok("GET", "/api/family")["members"][0]["invite"] == {"expires_at": inv["expires_at"]}

    r = s.post("/api/auth/invite/redeem", json={"code": inv["code_display"]})     # 띄어 쓴 모양으로 넣어도 된다
    assert r.status_code == 200, r.text
    b = r.json()
    assert (b["user"]["id"], b["user"]["role"], b["session"]["kind"]) == (s.user_id, "senior", "device")
    assert b["family_link"]["needs_consent"] is True and b["family_link"]["status"] == "pending_consent"
    assert s.get("/api/me").json()["user"]["home_path"] == "/senior/"
    m = g.ok("GET", "/api/family")["members"][0]
    assert (m["status"], m["invite"], m["device_count"]) == ("pending_consent", None, 1)
    ev = api.events(g, types=("family.device_linked",))
    assert len(ev) == 1 and ev[0]["notify"] is True


def test_code_is_single_use(api):
    g, s = _senior_profile(api)
    code = _issue(g, s.member_id)["code"]
    assert s.post("/api/auth/invite/redeem", json={"code": code}).status_code == 200
    r = api.anon(ip="10.3.0.1").post("/api/auth/invite/redeem", json={"code": code})
    assert (r.status_code, err(r)) == (401, "invite_code_invalid")


def test_code_expires(api, clock, settings):
    g, s = _senior_profile(api)
    code = _issue(g, s.member_id)["code"]
    clock.advance(minutes=settings.invite_ttl_min, seconds=1)
    r = s.post("/api/auth/invite/redeem", json={"code": code})
    assert (r.status_code, err(r)) == (401, "invite_code_invalid")
    assert g.ok("GET", "/api/family")["members"][0]["invite"] is None


def test_reissue_and_revoke_invalidate_old_code(api):
    g, s = _senior_profile(api)
    old = _issue(g, s.member_id)["code"]
    new = _issue(g, s.member_id)["code"]
    assert api.anon(ip="10.3.1.1").post("/api/auth/invite/redeem", json={"code": old}).status_code == 401
    assert g.delete(f"/api/family/members/{s.member_id}/invite").json()["revoked"] == 1
    assert api.anon(ip="10.3.1.2").post("/api/auth/invite/redeem", json={"code": new}).status_code == 401


def test_wrong_format_and_same_message_for_every_failure(api):
    c = api.anon(ip="10.3.2.1")
    r = c.post("/api/auth/invite/redeem", json={"code": "123"})
    assert (r.status_code, err(r)) == (400, "invite_code_format")
    r = c.post("/api/auth/invite/redeem", json={"code": "00000000"})
    assert (r.status_code, err(r)) == (401, "invite_code_invalid")


def test_guessing_is_rate_limited_per_address(api, settings, clock):
    g, s = _senior_profile(api)
    code = _issue(g, s.member_id)["code"]
    attacker = api.anon(ip="10.4.0.1")
    wrong = "%08d" % ((int(code) + 1) % 10 ** 8)
    for _ in range(settings.invite_max_fail_per_ip):
        assert attacker.post("/api/auth/invite/redeem", json={"code": wrong}).status_code == 401
    r = attacker.post("/api/auth/invite/redeem", json={"code": code})          # 막힌 뒤에는 맞는 번호도 안 된다
    assert (r.status_code, err(r)) == (429, "rate_limited") and int(r.headers["retry-after"]) > 0
    assert s.post("/api/auth/invite/redeem", json={"code": code}).status_code == 200    # 다른 기기(진짜 어르신)는 된다


def test_guessing_from_many_addresses_does_not_block_real_family(api, settings):
    """S-02: 주소를 바꿔 가며 대입해도 서비스 전체를 막지 않는다(막으면 모든 가족이 연결 못 함). 막기는 접속(주소)별로만."""
    g, s = _senior_profile(api)
    code = _issue(g, s.member_id)["code"]
    wrong = "%08d" % ((int(code) + 7) % 10 ** 8)
    for i in range(settings.invite_max_fail_global + 5):
        assert api.anon(ip=f"10.5.{i // 200}.{i % 200 + 1}").post("/api/auth/invite/redeem", json={"code": wrong}).status_code == 401
    assert api.anon(ip="10.6.0.1").post("/api/auth/invite/redeem", json={"code": code}).status_code == 200


@pytest.mark.parametrize("role,wrong_slot", [("senior", "child"), ("child", "senior"), ("senior", "guardian")])
def test_redeem_in_wrong_slot_is_409_and_keeps_code(api, role, wrong_slot):
    """번호가 가리키는 구성원 역할과 다른 화면(X-BM-Slot)에서 넣으면 번호를 쓰지 않고 409. 맞는 화면에서 같은 번호가 된다."""
    g = api.guardian()
    m = api.add_member(g, role, link=False)
    code = _issue(g, m.member_id)["code"]
    r = api.anon(slot=wrong_slot).post("/api/auth/invite/redeem", json={"code": code})
    assert (r.status_code, err(r)) == (409, "invite_wrong_slot") and r.json()["error"]["member_role"] == role
    assert "bm_sid" not in "".join(r.headers.get_list("set-cookie"))
    ok = api.anon(slot=role).post("/api/auth/invite/redeem", json={"code": code})
    assert ok.status_code == 200 and f"bm_sid_{role}=" in ok.headers["set-cookie"]
    assert ok.json()["user"]["role"] == role


def test_senior_must_accept_before_guardian_sees_anything(api, db):
    """PR-12: 가족 연결은 어르신 본인이 받아들인 뒤에만 켜진다."""
    fam = api.family(seniors=1, accept=False)
    g, s = fam.guardian, fam.seniors[0]
    actor = _actor(api, g)
    assert access.can_view(api.conn, actor, s.user_id) is False
    with pytest.raises(Exception) as e:
        access.require_view(api.conn, actor, s.user_id, "orders")
    assert e.value.code == "link_not_active" and e.value.status == 403
    link = s.ok("GET", "/api/me/family-links")["links"][0]
    assert link["needs_consent"] is True and link["monitoring_notice"] is False

    link = s.ok("POST", f"/api/me/family-links/{s.member_id}/accept")["link"]
    assert link["status"] == "active" and link["monitoring_notice"] is True     # "보호자가 볼 수 있어요" 표시용
    assert access.can_view(api.conn, actor, s.user_id) is True
    c = db.execute("SELECT * FROM consents WHERE kind = 'family_link'").fetchone()
    assert (c["user_id"], c["given_by_user_id"], c["granted"], c["withdrawn_at"]) == (s.user_id, s.user_id, 1, None)
    assert len(api.events(g, types=("family.link_accepted",))) == 1
    assert s.post(f"/api/me/family-links/{s.member_id}/accept").status_code == 409       # 두 번 받아들일 수는 없다


def test_guardian_views_linked_member_and_it_is_logged(api, db):
    """D27(CEO 결정): 항목별 공유 끄기는 없다. 연결되면 보호자가 보고, 본 일은 접근 기록에 남는다(PR-35)."""
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    actor = _actor(api, g)
    access.require_view(api.conn, actor, s.user_id, "orders", resource="orders.list")
    access.require_view(api.conn, actor, actor.user_id, "orders")                     # 자기 것을 볼 때는 남기지 않는다
    row = db.execute("SELECT * FROM access_log").fetchone()
    assert (row["actor_user_id"], row["subject_user_id"], row["scope"], row["action"], row["resource"]) == (g.user_id, s.user_id, "orders", "view", "orders.list")
    assert db.execute("SELECT count(*) FROM access_log").fetchone()[0] == 1
    assert access.resolve_subject(api.conn, actor, None, "orders") == g.user_id
    assert access.resolve_subject(api.conn, actor, s.user_id, "orders") == s.user_id
    # 공유 범위 API 는 없다
    assert s.get(f"/api/me/family-links/{s.member_id}/sharing").status_code == 404
    assert s.put(f"/api/me/family-links/{s.member_id}/sharing", json={"orders": False}).status_code == 404
    assert "sharing" not in g.ok("GET", "/api/family")["members"][0]
    assert db.execute("SELECT count(*) FROM sqlite_master WHERE name = 'sharing_scopes'").fetchone()[0] == 0


def test_senior_can_unlink_anytime_and_access_stops_at_once(api, db):
    """PR-14."""
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    actor = _actor(api, g)
    assert access.can_view(api.conn, actor, s.user_id)
    assert s.post(f"/api/me/family-links/{s.member_id}/unlink").json() == {"ok": True}
    assert access.can_view(api.conn, actor, s.user_id) is False
    with pytest.raises(Exception) as e:
        access.require_view(api.conn, actor, s.user_id, "orders")
    assert e.value.status == 404
    assert g.ok("GET", "/api/family")["members"] == []
    assert g.post(f"/api/family/members/{s.member_id}/invite").status_code == 404
    assert s.get("/api/me").status_code == 200 and s.ok("GET", "/api/me")["family"] is None     # 본인 계정은 그대로
    assert db.execute("SELECT withdrawn_at FROM consents WHERE kind = 'family_link'").fetchone()[0] is not None
    assert len(api.events(g, types=("family.link_ended",))) == 1


def test_senior_can_decline(api):
    fam = api.family(seniors=1, accept=False)
    s = fam.seniors[0]
    assert s.post(f"/api/me/family-links/{s.member_id}/decline").status_code == 200
    assert fam.guardian.ok("GET", "/api/family")["members"] == []
    assert s.post(f"/api/me/family-links/{s.member_id}/accept").status_code == 404


def test_child_is_linked_at_once_and_cannot_change_it(api):
    fam = api.family(seniors=0, children=["preschool"])
    g, k = fam.guardian, fam.children[0]
    me = k.ok("GET", "/api/me")
    assert (me["user"]["role"], me["user"]["child_age_band"], me["family"]["link_status"]) == ("child", "preschool", "active")
    assert access.can_view(api.conn, _actor(api, g), k.user_id) is True
    for path in (f"/api/me/family-links/{k.member_id}/unlink", f"/api/me/family-links/{k.member_id}/decline",
                 f"/api/me/family-links/{k.member_id}/accept"):
        r = k.post(path)
        assert (r.status_code, err(r)) == (403, "child_cannot_change"), path
    assert k.ok("GET", "/api/me/family-links")["links"][0]["can_unlink"] is False


def test_second_device_needs_a_new_code(api):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    code = _issue(g, s.member_id)["code"]
    second = api.anon()
    b = second.ok("POST", "/api/auth/invite/redeem", json={"code": code})
    assert b["user"]["id"] == s.user_id and b["family_link"]["status"] == "active"       # 이미 동의한 연결은 그대로
    assert g.ok("GET", "/api/family")["members"][0]["device_count"] == 2


def test_other_users_cannot_touch_my_link(api):
    a, b = api.family(seniors=1), api.family(seniors=1)
    r = b.seniors[0].post(f"/api/me/family-links/{a.seniors[0].member_id}/unlink")
    assert r.status_code == 404
    assert a.guardian.ok("GET", "/api/family")["members"][0]["status"] == "active"


def _actor(api, client):
    from app.core import deps
    return deps.load_actor(api.conn, api.settings, client.cookies.get("bm_sid"))
