"""화면 설정(글자·버튼 크기, 음성 안내 속도 — D09)."""
from conftest import err


def test_defaults_by_role(api):
    fam = api.family(seniors=1, children=["preschool", "lower_elementary"])
    g = fam.guardian.ok("GET", "/api/ui-settings")["ui_settings"]
    assert (g["font_scale"], g["button_scale"], g["voice_rate"], g["voice_enabled"], g["voice_autoplay"]) == (1.0, 1.0, 1.0, True, False)
    assert fam.seniors[0].ok("GET", "/api/ui-settings")["ui_settings"]["voice_rate"] == 0.8      # 고령자 기본은 느리게
    assert fam.children[0].ok("GET", "/api/ui-settings")["ui_settings"]["voice_autoplay"] is True  # 미취학은 자동으로 읽어 주기
    assert fam.children[1].ok("GET", "/api/ui-settings")["ui_settings"]["voice_autoplay"] is False
    assert fam.seniors[0].ok("GET", "/api/me")["ui_settings"]["voice_rate"] == 0.8


def test_options_list_the_three_steps(client):
    o = client.get("/api/ui-settings/options").json()["options"]
    assert [x["value"] for x in o["font_scale"]] == [1.0, 1.25, 1.5]
    assert [x["min_height_px"] for x in o["button_scale"]] == [60, 72, 88]
    assert [x["value"] for x in o["voice_rate"]] == [0.8, 1.0, 1.2]


def test_senior_changes_own_settings(api):
    s = api.family(seniors=1).seniors[0]
    out = s.ok("PUT", "/api/ui-settings", json={"font_scale": 1.5, "voice_rate": 1.2})["ui_settings"]
    assert (out["font_scale"], out["voice_rate"], out["button_scale"]) == (1.5, 1.2, 1.0)      # 보내지 않은 칸은 그대로
    assert s.ok("GET", "/api/ui-settings")["ui_settings"]["font_scale"] == 1.5
    r = s.put("/api/ui-settings", json={"font_scale": 1.3})
    assert (r.status_code, err(r)) == (400, "invalid_ui_settings") and "font_scale" in r.json()["error"]["fields"]
    assert s.put("/api/ui-settings", json={"theme": "dark"}).status_code == 400


def test_guardian_edits_for_member_and_member_is_told(api, db):
    fam = api.family(seniors=1, children=["preschool"])
    g, s, k = fam.guardian, fam.seniors[0], fam.children[0]
    out = g.ok("PUT", f"/api/family/members/{s.member_id}/ui-settings", json={"button_scale": 1.47, "voice_enabled": False})["ui_settings"]
    assert (out["button_scale"], out["voice_enabled"]) == (1.47, False)
    assert s.ok("GET", "/api/ui-settings")["ui_settings"]["button_scale"] == 1.47
    assert g.ok("GET", f"/api/family/members/{s.member_id}/ui-settings")["ui_settings"]["voice_enabled"] is False
    assert [e["type"] for e in api.events(s, types=("ui_settings.changed",))] == ["ui_settings.changed"]
    assert db.execute("SELECT updated_by_user_id FROM ui_settings WHERE user_id = ?", (s.user_id,)).fetchone()[0] == g.user_id
    g.ok("PUT", f"/api/family/members/{k.member_id}/ui-settings", json={"voice_autoplay": False})
    assert k.ok("GET", "/api/ui-settings")["ui_settings"]["voice_autoplay"] is False


def test_child_cannot_change_settings(api):
    k = api.family(seniors=0, children=["lower_elementary"]).children[0]
    r = k.put("/api/ui-settings", json={"font_scale": 1.5})
    assert (r.status_code, err(r)) == (403, "child_cannot_change")
    r = k.patch("/api/me", json={"display_name": "다른이름"})
    assert (r.status_code, err(r)) == (403, "child_cannot_change")


def test_guardian_cannot_edit_senior_before_consent_or_other_family(api):
    fam = api.family(seniors=1, accept=False)
    r = fam.guardian.put(f"/api/family/members/{fam.seniors[0].member_id}/ui-settings", json={"font_scale": 1.5})
    assert (r.status_code, err(r)) == (409, "link_not_active")
    other = api.guardian()
    assert other.put(f"/api/family/members/{fam.seniors[0].member_id}/ui-settings", json={"font_scale": 1.5}).status_code == 404
