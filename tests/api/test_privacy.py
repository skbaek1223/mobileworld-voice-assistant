"""개인정보 기능(계약 17절) 테스트. 소유: privacy-security-engineer (T028).

PR-10 동의 기록 · PR-11 철회 후 파기 · PR-21 내보내기 · PR-22 요청 기한 10일 · PR-23 계정 삭제 · PR-24 처리방침 · PR-35 접근 기록 열람.
개인화 항목(profile_items)은 담당(16절)이 아직 만드는 중이라 DB 에 바로 넣는다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import access, clock as app_clock, jobs
from app.core.db import tx
from app.core.errors import ApiError
from app.main import create_app
from app.services import privacy

from conftest import PASSWORD, err

ROOT = Path(__file__).resolve().parents[2]


def add_item(db, user_id: int, kind: str, key: str, value="x", *, source="self_stated", status="confirmed") -> int:
    now = app_clock.now_iso()
    sens = 1 if kind in ("allergy", "health_condition", "dietary_restriction") else 0
    with tx(db):
        iid = db.execute(
            """INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""", (user_id, kind, key, json.dumps(value, ensure_ascii=False), source, status, sens, now, now)).lastrowid
        db.execute("INSERT INTO profile_item_history(item_id, user_id, action, after_json, actor_type, created_at) VALUES (?,?,'create',?,'self',?)",
                   (iid, user_id, json.dumps(value, ensure_ascii=False), now))
    return iid


# ------------------------------------------------------------------ 동의(PR-10·11)
def test_signup_consents_are_recorded_with_version(api):
    g = api.general()
    body = g.ok("GET", "/api/consents")
    kinds = {c["kind"]: c for c in body["consents"]}
    assert {"terms", "privacy"} <= set(kinds)
    assert kinds["privacy"]["version"] and kinds["privacy"]["created_at"] and kinds["privacy"]["given_by"] == "self"
    assert body["required"] == ["terms", "privacy"] and "health_info" in body["optional"]
    assert body["state"]["health_info"] == "none"


def test_grant_health_consent_is_idempotent_and_validated(api):
    g = api.general()
    c1 = g.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})["consent"]
    c2 = g.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})["consent"]
    assert c1["id"] == c2["id"] and c1["granted"] is True
    assert api.count("consents", "user_id = ? AND kind = 'health_info'", (g.user_id,)) == 1
    for bad in ({"kind": "marketing", "granted": True}, {"kind": "health_info", "granted": False}, {"kind": "health_info"}):
        r = g.post("/api/consents", json=bad)
        assert (r.status_code, err(r)) == (400, "invalid_consent"), bad
    r = g.post("/api/consents", json={"kind": "health_info", "granted": True, "scope": "all"})
    assert (r.status_code, err(r)) == (400, "invalid_request")


def test_withdraw_health_destroys_sensitive_items_and_blocks_reads(api, db):
    g = api.general()
    g.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})
    a = add_item(db, g.user_id, "allergy", "새우")
    add_item(db, g.user_id, "health_condition", "hypertension")
    like = add_item(db, g.user_id, "food_like", "죽")
    privacy.require_consent(db, g.user_id, "health_info")          # 동의 중: 통과
    out = g.ok("POST", "/api/consents/health_info/withdraw")
    eff = {e["what"]: e for e in out["effects"]}
    assert eff["health_profile_items"]["deleted"] == 2 and out["withdrawn_at"]
    assert api.count("profile_items", "user_id = ? AND is_sensitive = 1", (g.user_id,)) == 0
    assert api.count("profile_item_history", "item_id = ?", (a,)) == 0          # 이력 속 값도 파기
    assert api.row("SELECT id FROM profile_items WHERE id = ?", (like,))         # 건강 정보가 아닌 것은 그대로
    with pytest.raises(ApiError) as e:
        privacy.require_consent(db, g.user_id, "health_info")
    assert (e.value.status, e.value.code) == (403, "consent_withdrawn")
    assert g.ok("GET", "/api/consents")["state"]["health_info"] == "withdrawn"
    assert api.row("SELECT 1 FROM audit_log WHERE action = 'privacy.consent.withdraw' AND target_id = ?", (str(g.user_id),))
    # 다시 동의하면 쓸 수 있다
    g.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})
    privacy.require_consent(db, g.user_id, "health_info")


def test_require_consent_codes_when_never_given(api, db):
    g = api.general()
    with pytest.raises(ApiError) as e:
        privacy.require_consent(db, g.user_id, "health_info")
    assert e.value.code == "health_consent_required"
    with pytest.raises(ApiError) as e:
        privacy.require_consent(db, g.user_id, "voice_llm")
    assert e.value.code == "consent_required"


def test_withdraw_voice_llm_deletes_llm_inferred_memory_only(api, db):
    g = api.general()
    g.ok("POST", "/api/consents", 201, json={"kind": "voice_llm", "granted": True})
    add_item(db, g.user_id, "note", "대화 요약", "점심은 죽이 좋다고 함", source="llm_inferred", status="unconfirmed")
    keep = add_item(db, g.user_id, "food_like", "죽")
    out = g.ok("POST", "/api/consents/voice_llm/withdraw")
    assert {e["what"]: e for e in out["effects"]}["voice_memory_items"]["deleted"] == 1
    assert api.count("profile_items", "user_id = ? AND source = 'llm_inferred'", (g.user_id,)) == 0
    assert api.row("SELECT 1 FROM profile_items WHERE id = ?", (keep,))


def test_required_consents_cannot_be_withdrawn(api):
    g = api.general()
    for kind in ("terms", "privacy"):
        r = g.post(f"/api/consents/{kind}/withdraw")
        assert (r.status_code, err(r)) == (409, "consent_required_for_service")
    r = g.post("/api/consents/family_link/withdraw")
    assert (r.status_code, err(r)) == (400, "invalid_consent")


def test_guardian_manages_child_consents_but_not_senior_or_other_family(api):
    fam = api.family(seniors=1, children=["preschool"])
    g, child, senior = fam.guardian, fam.children[0], fam.seniors[0]
    c = g.ok("POST", "/api/consents", 201, json={"for_user_id": child.user_id, "kind": "health_info", "granted": True})["consent"]
    assert c["given_by"] == "guardian"
    body = g.ok("GET", f"/api/consents?for_user_id={child.user_id}")
    assert body["for_user_id"] == child.user_id and body["state"]["health_info"] == "granted"
    assert "child_guardian" in {x["kind"] for x in body["consents"]}
    # 아동 세션은 동의를 바꿀 수 없다
    r = child.post("/api/consents", json={"kind": "voice_llm", "granted": True})
    assert (r.status_code, err(r)) == (403, "child_cannot_change")
    r = child.post("/api/consents/health_info/withdraw")
    assert (r.status_code, err(r)) == (403, "child_cannot_change")
    # 어르신 것은 어르신 본인이(보호자 대리 동의 없음)
    r = g.post("/api/consents", json={"for_user_id": senior.user_id, "kind": "health_info", "granted": True})
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    # 다른 가족의 보호자는 있는지조차 모른다
    other = api.guardian()
    for r in (other.get(f"/api/consents?for_user_id={child.user_id}"),
              other.post("/api/consents", json={"for_user_id": child.user_id, "kind": "health_info", "granted": True}),
              other.get(f"/api/privacy/access-log?for_user_id={child.user_id}")):
        assert (r.status_code, err(r)) == (404, "not_found")
    # 보호자가 아동 것을 다룬 일도 접근 기록에 남는다
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ? AND scope = 'privacy'", (g.user_id, child.user_id)) >= 2


# ------------------------------------------------------------------ 접근 기록 열람(PR-35)
def test_senior_sees_who_viewed_their_data_with_paging(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    actor = access.member_link(db, g.user_id, s.user_id)
    assert actor["status"] == "active"
    from app.core.deps import Actor
    ga = Actor(user_id=g.user_id, role="guardian", display_name="보호자", child_age_band=None, managed=False, is_demo=False,
               session_id=0, session_kind="password", session_expires_at="", session_idle_expires_at="")
    with tx(db):
        for i in range(5):
            access.require_view(db, ga, s.user_id, "orders", resource=f"orders.list#{i}")
        access.require_view(db, ga, s.user_id, "health", resource="profile.allergy")
    body = s.ok("GET", "/api/privacy/access-log?limit=4")
    assert len(body["entries"]) == 4 and body["has_more"] is True
    e0 = body["entries"][0]
    assert e0["scope"] == "health" and e0["actor_role"] == "guardian" and e0["actor_name"] and e0["action"] == "view"
    more = s.ok("GET", f"/api/privacy/access-log?limit=4&before={body['entries'][-1]['id']}")
    assert len(more["entries"]) == 2 and more["has_more"] is False
    # 보호자는 어르신의 접근 기록을 볼 수 없다(본인 것만)
    r = g.get(f"/api/privacy/access-log?for_user_id={s.user_id}")
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    # 아동은 스스로 보지 않는다(보호자가 대신 본다)
    fam2 = api.family(seniors=0, children=["lower_elementary"])
    r = fam2.children[0].get("/api/privacy/access-log")
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    ent = fam2.guardian.ok("GET", f"/api/privacy/access-log?for_user_id={fam2.children[0].user_id}")["entries"]
    assert [(e["scope"], e["resource"]) for e in ent] == [("privacy", "access_log")]     # 보호자가 본 일 자체도 남는다


# ------------------------------------------------------------------ 내 데이터 내려받기(PR-21)
def test_export_contains_only_my_data(api, db):
    fam = api.family(seniors=2)
    s1, s2 = fam.seniors
    rid = api.restaurant()
    mid = api.menu(rid, "전복죽", 12000, allergens=[])
    o1 = api.order(s1.user_id, rid, [(mid, 1)], status="delivered")
    api.order(s2.user_id, rid, [(mid, 2)], status="delivered")
    api.address(s1.user_id, created_by=fam.guardian.user_id)
    api.address(s2.user_id, created_by=fam.guardian.user_id)
    add_item(db, s1.user_id, "food_like", "죽")
    add_item(db, s2.user_id, "food_like", "국수")
    out = s1.ok("GET", "/api/privacy/export")
    assert out["user"]["id"] == s1.user_id and out["exported_at"] and out["format"] == "bapmajung-export-v1"
    assert [o["id"] for o in out["orders"]] == [o1["public_id"]] and out["orders"][0]["is_test"] is True
    assert len(out["addresses"]) == 1 and [p["key"] for p in out["profile_items"]] == ["죽"]
    assert out["family_link"]["status"] == "active"
    text = json.dumps(out, ensure_ascii=False)
    assert "국수" not in text and str(s2.user_id) not in [str(o["id"]) for o in out["orders"]]
    assert "password" not in text and "token" not in text
    # 보호자 내보내기에는 구성원의 주문·주소가 없다
    gout = fam.guardian.ok("GET", "/api/privacy/export")
    assert gout["orders"] == [] and gout["addresses"] == [] and gout["family_link"]["member_count"] == 2
    r = api.family(seniors=0, children=["preschool"]).children[0].get("/api/privacy/export")
    assert r.status_code == 403


# ------------------------------------------------------------------ 열람·정정·삭제·처리정지 요청(PR-22)
def test_privacy_request_due_in_10_days_and_admin_flow(api, db, clock):
    g = api.general()
    req = g.ok("POST", "/api/privacy/requests", 201, json={"kind": "correction", "detail": "이름을 고쳐 주세요"})["request"]
    assert req["status"] == "received"
    due = app_clock.parse(req["due_at"]) - app_clock.parse(req["received_at"])
    assert due.days == 10
    r = g.post("/api/privacy/requests", json={"kind": "marketing_stop"})
    assert (r.status_code, err(r)) == (400, "invalid_privacy_request")
    assert [x["id"] for x in g.ok("GET", "/api/privacy/requests")["requests"]] == [req["id"]]
    a = api.admin()
    assert any(e["type"] == "privacy.request_received" for e in api.events(a))
    # 기한이 지나면 운영자 목록에서 '기한 넘음'
    clock.advance(days=11)
    over = privacy.admin_list_requests(db, overdue_only=True)
    assert [x["id"] for x in over] == [req["id"]]
    from app.core.deps import Actor
    aa = Actor(user_id=a.user_id, role="admin", display_name="운영자", child_age_band=None, managed=False, is_demo=False,
               session_id=0, session_kind="password", session_expires_at="", session_idle_expires_at="")
    with pytest.raises(ApiError) as e:
        privacy.admin_resolve_request(db, aa, req["id"], status="rejected", result_note="")
    assert e.value.code == "result_note_required"
    done = privacy.admin_resolve_request(db, aa, req["id"], status="completed", result_note="고쳤어요")
    assert done["status"] == "completed" and done["completed_at"] and done["overdue"] is False
    assert privacy.admin_list_requests(db, overdue_only=True) == []
    assert any(e["type"] == "privacy.request_updated" for e in api.events(g))


def test_guardian_files_request_for_child_only(api):
    fam = api.family(seniors=1, children=["preschool"])
    g = fam.guardian
    r = g.ok("POST", "/api/privacy/requests", 201, json={"for_user_id": fam.children[0].user_id, "kind": "deletion"})
    assert r["request"]["kind"] == "deletion"
    assert g.ok("GET", f"/api/privacy/requests?for_user_id={fam.children[0].user_id}")["requests"][0]["id"] == r["request"]["id"]
    assert fam.children[0].post("/api/privacy/requests", json={"kind": "access"}).status_code == 403


# ------------------------------------------------------------------ 계정 삭제(PR-23)
def test_delete_account_purges_and_retains_minimal_order_records(api, db):
    u = api.general(display_name="홍길동테스트")
    with tx(db):
        db.execute("UPDATE users SET display_name = '홍길동테스트' WHERE id = ?", (u.user_id,))
    u.ok("POST", "/api/consents", 201, json={"kind": "health_info", "granted": True})
    add_item(db, u.user_id, "allergy", "땅콩")
    add_item(db, u.user_id, "note", "메모", "손녀 생일은 3월")
    aid = api.address(u.user_id)
    rid = api.restaurant()
    mid = api.menu(rid, "비빔밥", 9000, allergens=[])
    o = api.order(u.user_id, rid, [(mid, 1)], status="delivered")
    with tx(db):
        db.execute("UPDATE orders SET address_snapshot = '(테스트) 안암로 1 101호', request_note = '문 앞에', address_id = ? WHERE id = ?", (aid, o["id"]))
    # 확인 없음 / 비밀번호 틀림
    r = u.request("DELETE", "/api/me")
    assert (r.status_code, err(r)) == (400, "confirm_required")
    r = u.request("DELETE", "/api/me", json={"confirm": True, "password": "wrong-password"})
    assert (r.status_code, err(r)) == (400, "wrong_password")
    # 진행 중 주문이 있으면 409
    live = api.order(u.user_id, rid, [(mid, 1)], status="cooking")
    r = u.request("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})
    assert (r.status_code, err(r)) == (409, "has_active_orders")
    with tx(db):
        db.execute("UPDATE orders SET status = 'delivered' WHERE id = ?", (live["id"],))
    out = u.ok("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})
    assert out["ok"] is True
    # 세션 끝: 같은 쿠키로 401
    assert u.get("/api/me").status_code == 401
    # 파기 확인(PR-23 검증 조건)
    row = api.row("SELECT * FROM users WHERE id = ?", (u.user_id,))
    assert row["status"] == "deleted" and row["login_id"] is None and row["password_hash"] is None and row["display_name"] == "탈퇴한 사용자"
    for t, col in (("profile_items", "user_id"), ("profile_item_history", "user_id"), ("addresses", "user_id"), ("consents", "user_id"),
                   ("sessions", "user_id"), ("ui_settings", "user_id"), ("events", "recipient_user_id")):
        assert api.count(t, f"{col} = ?", (u.user_id,)) == 0, t
    o_row = api.row("SELECT * FROM orders WHERE id = ?", (o["id"],))
    assert o_row["address_snapshot"] is None and o_row["request_note"] is None and o_row["address_id"] is None
    kept = api.row("SELECT * FROM retained_order_records WHERE order_public_id = ?", (o["public_id"],))
    assert kept and kept["total_amount"] == o["total_amount"] and kept["retained_reason"] == "account_deletion"
    assert api.row("SELECT 1 FROM account_deletions WHERE user_id = ? AND purged_at IS NOT NULL", (u.user_id,))
    assert api.row("SELECT 1 FROM privacy_requests WHERE user_id = ? AND kind = 'account_deletion' AND status = 'completed'", (u.user_id,))
    # 이름·주소·건강 정보 글자가 DB 어디에도 남지 않는다(감사 기록 포함)
    dump = "\n".join(db.iterdump())
    for secret in ("홍길동테스트", "땅콩", "손녀 생일", "안암로 1 101호", u.login_id):
        assert secret not in dump, secret
    # 같은 아이디로 다시 로그인할 수 없다
    r = api.anon().post("/api/auth/login", json={"login_id": u.login_id, "password": PASSWORD})
    assert r.status_code == 401


def test_delete_account_role_rules(api):
    fam = api.family(seniors=1, children=["preschool"])
    r = fam.children[0].request("DELETE", "/api/me", json={"confirm": True})
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    r = fam.seniors[0].request("DELETE", "/api/me", json={"confirm": True})      # 보호자가 만든 계정
    assert (r.status_code, err(r)) == (403, "forbidden_role")
    r = fam.guardian.request("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})
    assert (r.status_code, err(r)) == (409, "family_members_remain")
    r = api.merchant().request("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})
    assert r.status_code == 403


def test_self_signup_senior_delete_ends_family_link(api, db):
    s = api.signup("senior")
    out = s.ok("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})
    assert out["ok"]
    g = api.guardian()
    g.ok("DELETE", "/api/me", json={"confirm": True, "password": PASSWORD})      # 구성원이 없는 보호자는 지울 수 있다
    assert api.row("SELECT status FROM users WHERE id = ?", (g.user_id,))["status"] == "deleted"


def test_guardian_removed_member_is_purged_by_job(api, db):
    fam = api.family(seniors=1)
    g, s = fam.guardian, fam.seniors[0]
    add_item(db, s.user_id, "food_like", "미역국")
    api.address(s.user_id, created_by=g.user_id)
    g.ok("DELETE", f"/api/family/members/{s.member_id}")
    assert api.row("SELECT status FROM users WHERE id = ?", (s.user_id,))["status"] == "deleted"
    assert "privacy.purge_removed_members" in jobs.names()
    n = privacy.purge_removed_members(db)
    assert n == 1
    assert api.count("profile_items", "user_id = ?", (s.user_id,)) == 0 and api.count("addresses", "user_id = ?", (s.user_id,)) == 0
    assert api.row("SELECT mode FROM account_deletions WHERE user_id = ?", (s.user_id,))["mode"] == "guardian_removed"
    assert privacy.purge_removed_members(db) == 0          # 두 번 하지 않는다


# ------------------------------------------------------------------ 처리방침·약관·환불 정책(PR-24)
LEGAL_FILES = ("privacy", "terms", "refund")
PRIVACY_HEADINGS = ("처리 목적", "처리하는 개인정보 항목", "보유 기간", "제3자 제공", "처리 위탁", "파기 절차", "정보주체", "법정대리인",
                    "개인정보 보호책임자", "자동 수집", "안전성 확보 조치", "가족 연결", "건강 정보", "처리방침 변경")


def test_legal_documents_api(client):
    docs = client.get("/api/legal/documents").json()["documents"]
    assert {d["kind"] for d in docs} == set(LEGAL_FILES)
    for d in docs:
        assert d["is_draft"] is True and d["note"] == "법률 전문가 검토가 필요한 초안" and d["url"].startswith("/shared/legal/")


def test_legal_pages_are_served_and_have_required_sections(settings, tmp_path):
    st = settings.with_(web_dir=ROOT / "web", db_path=tmp_path / "legal.db")
    with TestClient(create_app(st)) as c:
        for name in LEGAL_FILES:
            r = c.get(f"/shared/legal/{name}.html")
            assert r.status_code == 200, name
            assert "법률 전문가 검토가 필요한" in r.text and "초안" in r.text, name
        text = c.get("/shared/legal/privacy.html").text
        for h in PRIVACY_HEADINGS:
            assert h in text, h
        assert "navigator.geolocation" not in text
        assert c.get("/shared/legal/").status_code == 200
