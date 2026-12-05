"""대화 메모리 — 계약 16절 /api/memory, memory-curator 규칙(T027)."""
from __future__ import annotations

import pytest

from app.core import clock as app_clock
from app.core.db import tx
from app.services import memory, personalization as P

from conftest import err


def consent(api, uid):
    with tx(api.conn):
        api.conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?, 'health_info', 't', 1, ?, ?)",
                         (uid, uid, app_clock.now_iso()))


def add_note(db, uid, text):
    with tx(db):
        return memory.llm_add_note(db, uid, text, evidence={"session": "voice"})


def test_notes_listed_with_access_rules(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    n1 = add_note(db, s.user_id, "가자미조림이 맛있었다고 하심")
    assert n1["kind"] == "note" and n1["key"] == app_clock.kst().strftime("%Y-%m-%d") and n1["source"] == "llm_inferred"
    with tx(db):
        P.llm_propose(db, s.user_id, "food_like", "가자미조림")         # 대화에서 온 일반 항목도 메모리 화면에 보인다
    mine = s.ok("GET", "/api/memory")
    assert [n["kind"] for n in mine["notes"]] == ["food_like", "note"] and mine["has_more"] is False
    before = api.count("access_log", "actor_user_id = ? AND scope = 'memory'", (g.user_id,))
    assert len(g.ok("GET", f"/api/memory?for_user_id={s.user_id}")["notes"]) == 2
    assert api.count("access_log", "actor_user_id = ? AND scope = 'memory'", (g.user_id,)) == before + 1   # 접근 기록
    assert api.guardian().get(f"/api/memory?for_user_id={s.user_id}").status_code == 404
    fam2 = api.family(seniors=1, accept=False)
    r = fam2.guardian.get(f"/api/memory?for_user_id={fam2.seniors[0].user_id}")
    assert r.status_code == 403 and err(r) == "link_not_active"
    kid = api.family(children=["lower_elementary"], seniors=0).children[0]
    assert kid.get("/api/memory").status_code == 403


def test_health_talk_is_not_saved_as_note(api, db):
    s = api.general()
    with tx(db), pytest.raises(Exception) as e:
        memory.llm_add_note(db, s.user_id, "당뇨 약을 드신다고 하심")
    assert e.value.code == "use_profile_item"
    assert s.ok("GET", "/api/memory")["notes"] == []


def test_edit_and_delete_one(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    n = add_note(db, s.user_id, "손주가 다음 주에 온다고 하심")
    p = s.ok("PATCH", f"/api/memory/{n['id']}", json={"value": "손주가 다음 달에 온다고 하심"})["item"]
    assert p["value"] == "손주가 다음 달에 온다고 하심" and p["confirm_status"] == "self_corrected"
    g.ok("DELETE", f"/api/memory/{n['id']}")
    assert s.ok("GET", "/api/memory")["notes"] == [] and memory.prompt_notes(db, s.user_id) == []
    # 메모리가 아닌 항목(화면에서 넣은 선호)은 /api/memory 로 고칠 수 없다
    it = s.ok("POST", "/api/profile/items", 201, json={"kind": "category_pref", "key": "죽"})["item"]
    assert s.patch(f"/api/memory/{it['id']}", json={"value": False}).status_code == 404
    assert s.delete(f"/api/memory/{it['id']}").status_code == 404


def test_delete_all_needs_confirm_and_keeps_pending_allergy(api, db):
    s = api.general()
    consent(api, s.user_id)
    for t in ("첫째 메모", "둘째 메모", "셋째 메모"):
        add_note(db, s.user_id, t)
    with tx(db):
        allergy = P.llm_propose(db, s.user_id, "allergy", "땅콩")["item"]
    r = s.delete("/api/memory")
    assert r.status_code == 400 and err(r) == "confirm_required"
    page = s.ok("GET", "/api/memory?limit=2")
    assert len(page["notes"]) == 2 and page["has_more"] is True
    rest = s.ok("GET", f"/api/memory?limit=2&before={page['notes'][-1]['id']}")
    assert len(rest["notes"]) == 2 and rest["has_more"] is False
    out = s.ok("DELETE", "/api/memory?confirm=true")
    assert out == {"ok": True, "deleted": 3}
    left = s.ok("GET", "/api/memory")["notes"]
    assert [n["id"] for n in left] == [allergy["id"]]             # 막는 정보는 한 번에 풀지 않는다(화면에서 철회)
    assert "땅콩" in P.constraints(db, s.user_id)["allergies"]
    assert db.execute("SELECT count(*) FROM profile_items WHERE user_id = ? AND kind = 'note' AND value_json <> 'null'",
                      (s.user_id,)).fetchone()[0] == 0               # 내용도 지워졌다


def test_prompt_views_skip_deleted(api, db):
    s = api.general()
    a = add_note(db, s.user_id, "아침에 산책하심")
    add_note(db, s.user_id, "죽을 좋아하심")
    s.ok("DELETE", f"/api/memory/{a['id']}")
    assert [n["text"] for n in memory.prompt_notes(db, s.user_id)] == ["죽을 좋아하심"]
    assert all(p["kind"] == "note" for p in P.prompt_profile(db, s.user_id))
