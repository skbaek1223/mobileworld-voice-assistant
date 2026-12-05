"""개인화 항목(프로필) — 계약 16절, 원문 10.1·10.2·10.4 (T027)."""
from __future__ import annotations

import sqlite3

import pytest

from app.core import clock as app_clock
from app.core.db import tx
from app.services import personalization as P

from conftest import err


def consent(api, uid):
    with tx(api.conn):
        api.conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?, 'health_info', 't', 1, ?, ?)",
                         (uid, uid, app_clock.now_iso()))


def test_item_has_source_times_status_and_consent_rule(api):
    u = api.general()
    r = u.post("/api/profile/items", json={"kind": "allergy", "key": "새우"})
    assert r.status_code == 403 and err(r) == "health_consent_required"        # PR-10
    consent(api, u.user_id)
    it = u.ok("POST", "/api/profile/items", 201, json={"kind": "allergy", "key": "새우"})["item"]
    assert it["source"] == "self_stated" and it["confirm_status"] == "confirmed" and it["is_sensitive"] and it["effective"]
    assert it["created_at"] and it["updated_at"]
    # 일반 선호는 동의 없이도
    it2 = u.ok("POST", "/api/profile/items", 201, json={"kind": "category_pref", "key": "죽"})["item"]
    assert it2["is_sensitive"] is False
    prof = u.ok("GET", "/api/profile")
    assert {i["key"] for i in prof["items"]} == {"새우", "죽"} and prof["consent"]["health_info"] is True
    assert u.ok("GET", "/api/profile?kind=allergy")["items"][0]["key"] == "새우"
    assert u.get("/api/profile?kind=nope").status_code == 400


def test_invalid_items(api):
    u = api.general()
    consent(api, u.user_id)
    for body in ({"kind": "nope", "key": "x"}, {"kind": "health_condition", "key": "모르는병"}, {"kind": "food_like", "key": ""},
                 {"kind": "price_pref", "key": "max", "value": "비싼거"}, {"kind": "time_pattern", "key": "noon"},
                 {"kind": "allergy", "key": "새우", "value": False}, {"kind": "food_like", "key": "x", "extra": 1}):
        r = u.post("/api/profile/items", json=body)
        assert r.status_code == 400, body
    # 표에 없는 건강 상태는 보호자·전문가가 제한 값을 같이 넣으면 된다
    it = u.ok("POST", "/api/profile/items", 201, json={"kind": "health_condition", "key": "custom_low_k",
                                                         "value": {"limits": {"potassium_mg": {"max": 300}}}})["item"]
    assert it["value"]["limits"]["potassium_mg"]["max"] == 300
    rp = u.ok("POST", "/api/profile/items", 201, json={"kind": "recent_preference", "key": "생선", "value": "dislike"})["item"]
    assert rp["expires_at"] and rp["value"] == {"polarity": "dislike"}


def test_guardian_access_rules(api, db):
    fam = api.family(seniors=1, children=["lower_elementary"])
    g, s, kid = fam.guardian, fam.seniors[0], fam.children[0]
    consent(api, s.user_id)
    it = g.ok("POST", "/api/profile/items", 201, json={"for_user_id": s.user_id, "kind": "allergy", "key": "땅콩"})["item"]
    assert it["source"] == "guardian_entered" and it["user_id"] == s.user_id
    assert s.ok("GET", "/api/profile")["items"][0]["key"] == "땅콩"
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ? AND scope = 'health'", (g.user_id, s.user_id)) >= 1
    # 아동은 이 절을 쓸 수 없다
    r = kid.get("/api/profile")
    assert r.status_code == 403
    # 보호자는 아이 것을 관리할 수 있다(아이 알레르기)
    consent(api, kid.user_id)
    g.ok("POST", "/api/profile/items", 201, json={"for_user_id": kid.user_id, "kind": "allergy", "key": "우유"})
    # 다른 가족 → 404, 연결 전 → 403 link_not_active
    other = api.guardian()
    assert other.get(f"/api/profile?for_user_id={s.user_id}").status_code == 404
    assert other.patch(f"/api/profile/items/{it['id']}", json={"value": True}).status_code == 404
    fam2 = api.family(seniors=1, accept=False)
    r = fam2.guardian.get(f"/api/profile?for_user_id={fam2.seniors[0].user_id}")
    assert r.status_code == 403 and err(r) == "link_not_active"


def test_conflict_supersedes_not_deletes(api, db):
    u = api.general()
    like = u.ok("POST", "/api/profile/items", 201, json={"kind": "food_like", "key": "고등어구이"})["item"]
    dis = u.ok("POST", "/api/profile/items", 201, json={"kind": "food_dislike", "key": "고등어구이"})["item"]
    items = {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}
    assert items[like["id"]]["confirm_status"] == "superseded" and items[like["id"]]["superseded_by_id"] == dis["id"]
    assert items[like["id"]]["effective"] is False and items[dis["id"]]["effective"] is True
    acts = [r[0] for r in db.execute("SELECT action FROM profile_item_history WHERE item_id = ? ORDER BY id", (like["id"],))]
    assert acts == ["create", "supersede"]


def test_llm_sensitive_pending_blocks_now_and_needs_human(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    with tx(db), pytest.raises(Exception) as e:
        P.llm_propose(db, s.user_id, "allergy", "땅콩")
    assert getattr(e.value, "code", "") == "health_consent_required"
    consent(api, s.user_id)
    with tx(db):
        out = P.llm_propose(db, s.user_id, "allergy", "땅콩", evidence={"utterance_summary": "땅콩 먹으면 탈 나"})
    it = out["item"]
    assert out["needs_confirmation"] and it["confirm_status"] == "pending_confirmation" and it["source"] == "llm_inferred"
    assert it["effective"] is True                                    # 막는 쪽은 확인 전에도 바로
    assert "땅콩" in P.constraints(db, s.user_id)["allergies"]
    for c in (s, g):
        assert api.events(c, types=("profile.confirmation_needed",)), "본인·보호자에게 확인 요청"
    # LLM 은 확정·삭제 못 함
    for fn in (P.llm_confirm, P.llm_delete):
        with pytest.raises(Exception) as e:
            fn(db, s.user_id, it["id"])
        assert e.value.code == "confirmation_required" and e.value.status == 403
    # 스키마도 막는다
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE profile_items SET confirm_status = 'confirmed' WHERE id = ?", (it["id"],))
    prof = s.ok("GET", "/api/profile")
    assert [p["id"] for p in prof["pending_confirmations"]] == [it["id"]]
    done = g.ok("POST", f"/api/profile/items/{it['id']}/confirm")["item"]
    assert done["confirm_status"] == "confirmed" and done["source"] == "guardian_entered"
    r = g.post(f"/api/profile/items/{it['id']}/confirm")
    assert r.status_code == 409 and err(r) == "not_pending"


def test_llm_relaxation_only_after_confirmation(api, db):
    u = api.general()
    consent(api, u.user_id)
    base = u.ok("POST", "/api/profile/items", 201, json={"kind": "allergy", "key": "새우"})["item"]
    with tx(db):
        p1 = P.llm_propose(db, u.user_id, "allergy", "새우", False)["item"]       # "이제 새우 괜찮아"
    assert p1["effective"] is False and "새우" in P.constraints(db, u.user_id)["allergies"]
    u.ok("POST", f"/api/profile/items/{p1['id']}/retract")
    assert "새우" in P.constraints(db, u.user_id)["allergies"]
    with tx(db):
        p2 = P.llm_propose(db, u.user_id, "allergy", "새우", False)["item"]
    u.ok("POST", f"/api/profile/items/{p2['id']}/confirm")
    assert "새우" not in P.constraints(db, u.user_id)["allergies"]
    old = {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}[base["id"]]
    assert old["confirm_status"] == "superseded"


def test_recent_wins_and_long_term_waits_for_question(api, db, clock):
    u = api.general()
    like = u.ok("POST", "/api/profile/items", 201, json={"kind": "food_like", "key": "고등어구이"})["item"]
    with tx(db):
        out = P.llm_propose(db, u.user_id, "food_dislike", "고등어구이", evidence={"utterance_summary": "생선이 싫어졌어"})
    assert out["needs_confirmation"] and out["recent"]["kind"] == "recent_preference" and out["recent"]["effective"]
    assert out["item"]["confirm_status"] == "pending_confirmation" and out["item"]["effective"] is False
    items = {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}
    assert items[like["id"]]["confirm_status"] == "confirmed"          # 장기 선호는 확인 전까지 그대로
    clock.advance(hours=25)
    assert {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}[out["recent"]["id"]]["effective"] is False
    u.ok("POST", f"/api/profile/items/{out['item']['id']}/confirm")
    items = {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}
    assert items[like["id"]]["confirm_status"] == "superseded"


def test_temporary_mood_does_not_touch_long_term(api, db):
    u = api.general()
    like = u.ok("POST", "/api/profile/items", 201, json={"kind": "category_pref", "key": "생선"})["item"]
    with tx(db):
        out = P.llm_propose(db, u.user_id, "food_dislike", "생선", temporary=True)
    assert out["item"]["kind"] == "recent_preference" and out["item"]["expires_at"]
    items = {i["id"]: i for i in u.ok("GET", "/api/profile")["items"]}
    assert items[like["id"]]["confirm_status"] == "confirmed" and items[like["id"]]["effective"]
    assert not [i for i in items.values() if i["kind"] == "food_dislike"]


def test_behavior_needs_repeats(api, db):
    u = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "전복죽", 9000, food_category="죽", allergens=[])
    for i in range(2):
        api.order(u.user_id, rid, [(mid, 1)], status="delivered")
    with tx(db):
        P.refresh_behavior_items(db, u.user_id)
    assert api.count("profile_items", "user_id = ? AND source = 'behavior'", (u.user_id,)) == 0     # 한두 번으로 확정 안 함
    api.order(u.user_id, rid, [(mid, 1)], status="delivered")
    with tx(db):
        made = P.refresh_behavior_items(db, u.user_id)
    assert made["category_pref"] == ["죽"]
    it = [i for i in u.ok("GET", "/api/profile?kind=category_pref")["items"]][0]
    assert it["source"] == "behavior" and it["confirm_status"] == "unconfirmed"
    # 사람이 지우면 다시 만들지 않는다
    u.ok("DELETE", f"/api/profile/items/{it['id']}")
    with tx(db):
        P.refresh_behavior_items(db, u.user_id)
    assert u.ok("GET", "/api/profile?kind=category_pref")["items"] == []
    # 취소된 주문은 세지 않는다
    v = api.general()
    for i in range(3):
        api.order(v.user_id, rid, [(mid, 1)], status="canceled")
    with tx(db):
        assert P.refresh_behavior_items(db, v.user_id)["category_pref"] == []


def test_patch_and_delete_scrub(api, db):
    u = api.general()
    it = u.ok("POST", "/api/profile/items", 201, json={"kind": "basic", "key": "호칭", "value": "순자 님"})["item"]
    p = u.ok("PATCH", f"/api/profile/items/{it['id']}", json={"value": "어머님"})["item"]
    assert p["value"] == "어머님" and p["updated_at"] >= it["updated_at"]
    u.ok("DELETE", f"/api/profile/items/{it['id']}")
    assert u.ok("GET", "/api/profile")["items"] == []
    row = db.execute("SELECT value_json, deleted_at FROM profile_items WHERE id = ?", (it["id"],)).fetchone()
    assert row["deleted_at"] and row["value_json"] == "null"
    leaked = db.execute("SELECT count(*) FROM profile_item_history WHERE item_id = ? AND (before_json LIKE '%어머님%' OR after_json LIKE '%어머님%')",
                        (it["id"],)).fetchone()[0]
    assert leaked == 0
    assert u.delete(f"/api/profile/items/{it['id']}").status_code == 404


# ---------------------------------------------------------------- T033 통합 수정: 중복 저장·true 값·건강 조건 key
def test_same_kind_key_updates_instead_of_duplicating(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    consent(api, s.user_id)
    a = g.ok("POST", "/api/profile/items", 201, json={"for_user_id": s.user_id, "kind": "allergy", "key": "땅콩"})["item"]
    assert a["value"] is None                                     # 값을 안 주면 true 가 아니라 비움(화면에 'true' 가 안 보이게)
    b = g.ok("POST", "/api/profile/items", 201, json={"for_user_id": s.user_id, "kind": "allergy", "key": "땅콩", "value": "심함"})["item"]
    assert b["id"] == a["id"] and b["value"] == "심함" and b["confirm_status"] == "confirmed"
    c = g.ok("POST", "/api/profile/items", 201, json={"for_user_id": s.user_id, "kind": "allergy", "key": "땅콩", "value": True})["item"]
    assert c["id"] == a["id"] and c["value"] is None
    items = [i for i in g.ok("GET", f"/api/profile?for_user_id={s.user_id}&kind=allergy")["items"] if i["key"] == "땅콩"]
    assert len(items) == 1 and api.count("profile_items", "user_id = ? AND kind = 'allergy' AND key = '땅콩'", (s.user_id,)) == 1
    assert api.count("profile_item_history", "item_id = ? AND action = 'update'", (a["id"],)) == 2       # 이력은 남는다
    assert P.constraints(db, s.user_id)["allergies"] == ["땅콩"]
    # LLM 이 같은 알레르기를 다시 말해도 확인 대기 줄을 또 만들지 않는다
    with tx(db):
        out = P.llm_propose(db, s.user_id, "allergy", "땅콩")
    assert out["item"]["id"] == a["id"] and out["needs_confirmation"] is False


def test_health_condition_key_is_condition_id(api):
    u = api.general()
    consent(api, u.user_id)
    by_label = u.ok("POST", "/api/profile/items", 201, json={"kind": "health_condition", "key": "혈압이 높아요"})["item"]
    assert by_label["key"] == "hypertension"                      # 이름으로 보내도 id 로 저장
    by_id = u.ok("POST", "/api/profile/items", 201, json={"kind": "health_condition", "key": "Hypertension"})["item"]
    assert by_id["id"] == by_label["id"]
    r = u.post("/api/profile/items", json={"kind": "health_condition", "key": "모르는 병"})
    assert r.status_code == 400 and err(r) == "invalid_item"
