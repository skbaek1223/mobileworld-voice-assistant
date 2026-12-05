"""가족·구성원 관리(보호자)와 구성원에게 보이는 정보."""
from conftest import err


def test_one_guardian_registers_many_members(api):
    """기존(v5)은 보호자 1 : 어르신 1 이었다. v6 는 한 보호자가 여러 구성원을 등록한다(원문 7.1)."""
    g = api.guardian()
    made = []
    for body in ({"member_role": "senior", "display_name": "김순자", "relation_label": "어머니", "guardian_title": "따님"},
                 {"member_role": "senior", "display_name": "이영수", "relation_label": "아버지"},
                 {"member_role": "child", "display_name": "하늘", "child_age_band": "lower_elementary", "guardian_consent": True},
                 {"member_role": "child", "display_name": "별", "child_age_band": "preschool", "guardian_consent": True}):
        made.append(g.ok("POST", "/api/family/members", 201, json=body)["member"])
    fam = g.ok("GET", "/api/family")
    assert [m["display_name"] for m in fam["members"]] == ["김순자", "이영수", "하늘", "별"]
    assert [m["status"] for m in fam["members"]] == ["invited"] * 4
    assert made[0]["guardian_title"] == "따님" and made[1]["guardian_title"] == "자녀분" and made[2]["guardian_title"] == "보호자"
    assert made[3]["child_age_band"] == "preschool" and made[0]["child_age_band"] is None


def test_member_validation(api):
    g = api.guardian()
    r = g.post("/api/family/members", json={"member_role": "guardian", "display_name": ""})
    assert (r.status_code, err(r)) == (400, "invalid_member") and set(r.json()["error"]["fields"]) == {"member_role", "display_name"}
    r = g.post("/api/family/members", json={"member_role": "child", "display_name": "하늘", "guardian_consent": True})
    assert "child_age_band" in r.json()["error"]["fields"]
    r = g.post("/api/family/members", json={"member_role": "child", "display_name": "하늘", "child_age_band": "preschool"})
    assert (r.status_code, err(r)) == (400, "guardian_consent_required")     # 아동 프로필은 보호자 동의 표시가 있어야 한다(PR-16)
    r = g.post("/api/family/members", json={"member_role": "senior", "display_name": "x", "child_age_band": "preschool"})
    assert "child_age_band" in r.json()["error"]["fields"]
    r = g.post("/api/family/members", json={"member_role": "child", "display_name": "하늘", "child_age_band": "preschool",
                                            "guardian_consent": True, "birth_date": "2020-01-01"})
    assert r.status_code == 400              # 아동의 생년월일·연락처·주소 칸은 없다(PR-01)


def test_child_consent_is_recorded(api, db):
    g = api.guardian()
    m = g.ok("POST", "/api/family/members", 201, json={"member_role": "child", "display_name": "하늘",
                                                       "child_age_band": "preschool", "guardian_consent": True})["member"]
    c = db.execute("SELECT * FROM consents WHERE kind = 'child_guardian'").fetchone()
    assert (c["user_id"], c["given_by_user_id"], c["related_id"], c["granted"]) == (m["user_id"], g.user_id, m["id"], 1)
    u = db.execute("SELECT * FROM users WHERE id = ?", (m["user_id"],)).fetchone()
    assert (u["managed"], u["login_id"], u["password_hash"]) == (1, None, None)


def test_member_limit(api, settings):
    g = api.guardian()
    for i in range(settings.family_max_members):
        g.ok("POST", "/api/family/members", 201, json={"member_role": "senior", "display_name": f"어르신{i}"})
    r = g.post("/api/family/members", json={"member_role": "senior", "display_name": "한 명 더"})
    assert (r.status_code, err(r)) == (409, "too_many_members")


def test_other_family_members_are_invisible(api):
    a, b = api.family(seniors=1), api.family(seniors=1)
    mid = a.seniors[0].member_id
    for method, path in (("GET", f"/api/family/members/{mid}"), ("PATCH", f"/api/family/members/{mid}"),
                         ("DELETE", f"/api/family/members/{mid}"), ("POST", f"/api/family/members/{mid}/invite"),
                         ("DELETE", f"/api/family/members/{mid}/invite"), ("GET", f"/api/family/members/{mid}/sessions"),
                         ("DELETE", f"/api/family/members/{mid}/sessions"), ("GET", f"/api/family/members/{mid}/ui-settings")):
        r = b.guardian.request(method, path, json={} if method == "PATCH" else None)
        assert r.status_code == 404, (method, path, r.text)
    assert a.guardian.get(f"/api/family/members/{mid}").status_code == 200
    # 구성원(어르신·아동)은 보호자용 API 를 쓸 수 없다
    assert a.seniors[0].get(f"/api/family/members/{mid}").status_code == 403


def test_update_member(api):
    fam = api.family(seniors=1, children=["preschool"])
    s, k = fam.seniors[0], fam.children[0]
    m = fam.guardian.ok("PATCH", f"/api/family/members/{s.member_id}", json={"display_name": "김순자", "guardian_title": "아드님"})["member"]
    assert (m["display_name"], m["guardian_title"]) == ("김순자", "아드님")
    assert s.get("/api/me").json()["user"]["display_name"] == "김순자"
    m = fam.guardian.ok("PATCH", f"/api/family/members/{k.member_id}", json={"child_age_band": "lower_elementary"})["member"]
    assert m["child_age_band"] == "lower_elementary"
    r = fam.guardian.patch(f"/api/family/members/{s.member_id}", json={"child_age_band": "preschool"})
    assert r.status_code == 400
    r = fam.guardian.patch(f"/api/family/members/{s.member_id}", json={"member_role": "child"})
    assert r.status_code == 400                    # 유형은 바꿀 수 없다(모르는 칸)


def test_remove_member_logs_out_their_devices(api, db):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    assert s.get("/api/me").status_code == 200
    assert fam.guardian.delete(f"/api/family/members/{s.member_id}").json() == {"ok": True}
    assert s.get("/api/me").status_code == 401
    assert fam.guardian.ok("GET", "/api/family")["members"] == []
    u = db.execute("SELECT status FROM users WHERE id = ?", (s.user_id,)).fetchone()
    assert u["status"] == "deleted"
    assert fam.guardian.get(f"/api/family/members/{s.member_id}").status_code == 404


def test_guardian_can_log_out_member_devices(api):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    sessions = fam.guardian.ok("GET", f"/api/family/members/{s.member_id}/sessions")["sessions"]
    assert len(sessions) == 1 and sessions[0]["kind"] == "device"
    assert fam.guardian.ok("GET", "/api/family")["members"][0]["device_count"] == 1
    assert fam.guardian.delete(f"/api/family/members/{s.member_id}/sessions").json()["revoked"] == 1
    assert s.get("/api/me").status_code == 401


def test_what_members_see(api):
    fam = api.family(seniors=1, children=["preschool"])
    senior = fam.seniors[0].ok("GET", "/api/family")
    assert senior["members"] == [] and senior["my_link"]["status"] == "active"
    assert senior["my_link"]["guardians"] == [{"display_name": fam.guardian.ok("GET", "/api/me")["user"]["display_name"]}]
    child = fam.children[0].ok("GET", "/api/family")
    link = child["my_link"]
    assert link["can_unlink"] is False and link["monitoring_notice"] is True            # "보호자가 볼 수 있어요" 표시용(아동 UX T-14)
    me = fam.children[0].ok("GET", "/api/me")
    keys = _all_keys(child) | _all_keys(me)
    bad = [k for k in keys if any(w in k for w in ("payment", "card", "allerg", "phone", "address", "limit", "password"))]
    assert bad == []                                # 아동 응답에 결제·건강·연락처·주소 칸이 없다(T-10)
    assert fam.guardian.login_id not in str(child) + str(me)


def _all_keys(obj) -> set:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _all_keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _all_keys(v)}
    return set()


def test_general_user_has_no_family(api):
    u = api.general()
    assert u.ok("GET", "/api/family") == {"family": None, "members": [], "my_link": None}
    assert u.ok("GET", "/api/me")["family"] is None
    assert u.ok("GET", "/api/me/family-links") == {"links": []}
