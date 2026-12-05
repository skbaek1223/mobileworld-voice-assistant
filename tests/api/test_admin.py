"""운영자 기능(계약 19절, T023): 권한 분리, 입점 승인, 음식점·메뉴 검증, 계정 정지, 주문·결제 현황, 취소, 기록, 지표, 설정, 데모 초기화."""
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import clock as app_clock, db as app_db
from app.core.db import tx
from app.main import create_app
from conftest import PASSWORD, ROOT, Client, err

NOW = app_clock.now_iso


def _insert(db, table, **cols):
    with tx(db):
        return db.execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())).lastrowid


# ---------------------------------------------------------------- 권한 분리 (FR-085)
ADMIN_GETS = ["/api/admin/merchant-applications", "/api/admin/restaurants", "/api/admin/users", "/api/admin/families", "/api/admin/orders",
              "/api/admin/payments", "/api/admin/failures", "/api/admin/inquiries", "/api/admin/access-log", "/api/admin/audit-log",
              "/api/admin/privacy-requests", "/api/admin/metrics", "/api/admin/stats/restaurants", "/api/admin/settings",
              "/api/admin/service-areas"]


def test_only_admin_can_use_admin_api(api, client):
    fam = api.family(seniors=1, children=["preschool"])
    others = [fam.guardian, fam.seniors[0], fam.children[0], api.general(), api.merchant()]
    for url in ADMIN_GETS:
        assert client.get(url).status_code == 401
        for c in others:
            r = c.get(url)
            assert r.status_code == 403 and err(r) == "forbidden_role", (url, r.text)
    a = api.admin()
    for url in ADMIN_GETS:
        a.ok("GET", url)
    # 쓰기도 막힌다(FR-086 데모 초기화 포함)
    r = fam.guardian.post("/api/admin/demo/reset", json={"confirm": True})
    assert r.status_code == 403 and err(r) == "forbidden_role"
    r = api.merchant().put("/api/admin/settings", json={"candidate_public": False})
    assert r.status_code == 403


# ---------------------------------------------------------------- 입점 신청 (FR-077)
def _application(api, db, *, restaurant_id=None, name="안암 새 식당"):
    uid = api.user("merchant")
    aid = _insert(db, "merchant_applications", applicant_user_id=uid, restaurant_id=restaurant_id, business_name=name, owner_name="사장님",
                  road_address="서울 성북구 안암동 (테스트 주소)", category="한식", status="submitted", created_at=NOW(), updated_at=NOW())
    return uid, aid


def test_approve_application_creates_onboarding_restaurant(api, db):
    a = api.admin()
    uid, aid = _application(api, db)
    lst = a.ok("GET", "/api/admin/merchant-applications?status=submitted")["applications"]
    assert [x["id"] for x in lst] == [aid]
    out = a.ok("POST", f"/api/admin/merchant-applications/{aid}/approve", json={"note": "서류 확인"})
    assert out["application"]["status"] == "approved" and out["application"]["reviewed_by"]["id"] == a.user_id
    rest = out["restaurant"]
    assert rest["status"] == "onboarding" and rest["orderable"] is False and rest["not_orderable_reason"] == "not_partner"
    assert rest["staff"][0]["user_id"] == uid and rest["service_area_id"] is not None
    assert api.count("restaurant_staff", "restaurant_id = ? AND user_id = ?", (rest["id"], uid)) == 1
    assert api.count("restaurant_status_changes", "restaurant_id = ? AND application_id = ?", (rest["id"], aid)) == 1
    assert api.count("audit_log", "action = 'admin.application.approve'") == 1
    ev = api.events(api.as_user(uid), types=("merchant.application_updated",))
    assert ev and ev[0]["payload"]["status"] == "approved"
    r = a.post(f"/api/admin/merchant-applications/{aid}/approve", json={})
    assert r.status_code == 409 and err(r) == "application_not_pending"


def test_approve_application_links_candidate(api, db):
    a = api.admin()
    rid = api.restaurant(status="candidate")
    uid, aid = _application(api, db, restaurant_id=rid)
    out = a.ok("POST", f"/api/admin/merchant-applications/{aid}/approve")
    assert out["restaurant"]["id"] == rid and out["restaurant"]["status"] == "onboarding"
    # 같은 가게에 다른 신청자가 오면 막힌다
    _, aid2 = _application(api, db, restaurant_id=rid)
    r = a.post(f"/api/admin/merchant-applications/{aid2}/approve", json={})
    assert r.status_code == 409 and err(r) == "restaurant_has_owner"


def test_reject_application_requires_reason(api, db):
    a = api.admin()
    uid, aid = _application(api, db)
    r = a.post(f"/api/admin/merchant-applications/{aid}/reject", json={})
    assert r.status_code == 400
    out = a.ok("POST", f"/api/admin/merchant-applications/{aid}/reject", json={"note": "주소가 서비스 지역 밖이에요"})
    assert out["application"]["status"] == "rejected" and out["application"]["review_note"] == "주소가 서비스 지역 밖이에요"
    assert api.count("restaurant_staff", "user_id = ?", (uid,)) == 0


# ---------------------------------------------------------------- 음식점·메뉴 검증 (FR-078)
def test_restaurant_status_rules(api):
    a = api.admin()
    rid = api.restaurant(status="onboarding", approved=False)
    r = a.patch(f"/api/admin/restaurants/{rid}", json={"status": "partner"})
    assert r.status_code == 409 and err(r) == "partner_requires_evidence"
    r = a.patch(f"/api/admin/restaurants/{rid}", json={"status": "demo"})
    assert r.status_code == 400
    out = a.ok("PATCH", f"/api/admin/restaurants/{rid}", json={"status": "partner", "admin_approved": True,
                                                              "evidence_note": "2026-12-05 입점 계약서 확인(테스트)"})["restaurant"]
    assert out["status"] == "partner" and out["admin_approved"] is True and out["orderable"] is True
    assert out["status_history"][-1]["evidence_note"].startswith("2026-12-05") and out["status_history"][-1]["by"]["id"] == a.user_id
    demo = api.restaurant(status="demo")
    r = a.patch(f"/api/admin/restaurants/{demo}", json={"status": "candidate"})
    assert r.status_code == 409 and err(r) == "demo_restaurant"
    r = a.patch(f"/api/admin/restaurants/{rid}", json={"verify_status": "좋음"})
    assert r.status_code == 400
    out = a.ok("PATCH", f"/api/admin/restaurants/{rid}", json={"verify_status": "확인됨"})["restaurant"]
    assert out["verify_status"] == "확인됨" and out["source"]["verified_date"] == app_clock.kst().strftime("%Y-%m-%d")
    r = a.patch(f"/api/admin/restaurants/{rid}", json={"name": "바꿈"})
    assert r.status_code == 400 and err(r) == "invalid_request"            # 모르는 칸
    assert a.get("/api/admin/restaurants/999999").status_code == 404


def test_restaurant_list_filters(api):
    a = api.admin()
    c1 = api.restaurant(status="candidate", name="죽집 후보", verify_status="부분확인", source_url="https://example.com/a")
    api.restaurant(status="demo", name="데모집")
    out = a.ok("GET", "/api/admin/restaurants?status=candidate")["restaurants"]
    assert [x["id"] for x in out] == [c1] and out[0]["source"]["verify_status"] == "부분확인"
    assert [x["id"] for x in a.ok("GET", "/api/admin/restaurants?q=죽집")["restaurants"]] == [c1]
    assert [x["id"] for x in a.ok("GET", "/api/admin/restaurants?verify_status=부분확인")["restaurants"]] == [c1]


def test_menu_verification(api):
    a = api.admin()
    rid = api.restaurant(status="candidate")
    mid = api.menu(rid, "된장찌개", 8000)
    menus = a.ok("GET", f"/api/admin/restaurants/{rid}/menus")["menus"]
    assert menus[0]["allergen_status"] == "unknown" and menus[0]["allergens"] is None and menus[0]["verify_status"] == "미확인"
    m = a.ok("PATCH", f"/api/admin/menus/{mid}", json={"allergens": ["대두", "밀"], "verify_status": "확인됨", "is_available": False})["menu"]
    assert m["allergens"] == ["대두", "밀"] and m["allergen_status"] == "declared" and m["is_available"] is False
    m = a.ok("PATCH", f"/api/admin/menus/{mid}", json={"allergens": None})["menu"]
    assert m["allergens"] is None and m["allergen_status"] == "unknown"                 # 정보 없음으로 되돌림
    detail = json.loads(api.row("SELECT detail_json FROM audit_log WHERE action = 'admin.menu.update' ORDER BY id LIMIT 1")[0])
    assert "대두" not in json.dumps(detail, ensure_ascii=False)                          # 알레르기 원문은 감사 기록에 없다
    assert a.patch("/api/admin/menus/999999", json={"is_available": True}).status_code == 404


# ---------------------------------------------------------------- 사용자·가족 (FR-079)
def test_suspend_and_restore_user(api):
    a = api.admin()
    g = api.guardian()
    assert g.get("/api/me").status_code == 200
    r = a.post(f"/api/admin/users/{g.user_id}/suspend", json={})
    assert r.status_code == 400
    out = a.ok("POST", f"/api/admin/users/{g.user_id}/suspend", json={"reason": "도용 신고 확인 중"})
    assert out["user"]["status"] == "suspended" and out["revoked_sessions"] >= 1
    assert g.get("/api/me").status_code == 401                                         # 세션이 끝났다
    r = api.anon().post("/api/auth/login", json={"login_id": g.login_id, "password": PASSWORD})
    assert r.status_code in (401, 403)                                                  # 정지된 계정은 로그인할 수 없다
    r = a.post(f"/api/admin/users/{g.user_id}/suspend", json={"reason": "again"})
    assert r.status_code == 409 and err(r) == "already_suspended"
    r = a.post(f"/api/admin/users/{a.user_id}/suspend", json={"reason": "나"})
    assert r.status_code == 409 and err(r) == "cannot_suspend_self"
    out = a.ok("POST", f"/api/admin/users/{g.user_id}/restore", json={"reason": "확인 끝"})
    assert out["user"]["status"] == "active" and out["user"]["suspensions"][0]["restored_at"]
    api.login(g.login_id)                                                               # 다시 로그인된다
    r = a.post(f"/api/admin/users/{g.user_id}/restore", json={"reason": "x"})
    assert r.status_code == 409 and err(r) == "not_suspended"


def test_user_and_family_views_log_access(api):
    a = api.admin()
    fam = api.family(seniors=1, children=["lower_elementary"])
    users = a.ok("GET", "/api/admin/users?role=senior")["users"]
    s = [u for u in users if u["id"] == fam.seniors[0].user_id][0]
    assert s["family"]["link_status"] == "active" and "password_hash" not in s and "allergies" not in s
    before = api.count("access_log", "actor_user_id = ?", (a.user_id,))
    u = a.ok("GET", f"/api/admin/users/{fam.seniors[0].user_id}")["user"]
    assert u["status"] == "active" and "profile_items" not in u
    assert api.count("access_log", "actor_user_id = ? AND subject_user_id = ? AND actor_role = 'admin'", (a.user_id, fam.seniors[0].user_id)) == 1
    fams = a.ok("GET", "/api/admin/families")["families"]
    f = [x for x in fams if x["id"] == fam.family_id][0]
    assert f["member_count"] == 2 and f["guardian"]["user_id"] == fam.guardian.user_id
    d = a.ok("GET", f"/api/admin/families/{fam.family_id}")["family"]
    assert {m["user_id"] for m in d["members"]} >= {fam.seniors[0].user_id, fam.children[0].user_id}
    assert api.count("access_log", "actor_user_id = ?", (a.user_id,)) > before + 1
    # 접근 기록 조회에 방금 열람이 보인다 (FR-083)
    log = a.ok("GET", f"/api/admin/access-log?subject_user_id={fam.seniors[0].user_id}")["entries"]
    assert log and log[0]["actor"]["id"] == a.user_id and log[0]["actor_role"] == "admin"
    assert a.get("/api/admin/users/999999").status_code == 404


# ---------------------------------------------------------------- 주문·결제 (FR-080)
def _shop_order(api, status="paid"):
    fam = api.family(seniors=1)
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "김치찌개", 8000, allergens=["대두"])
    o = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 2)], status=status)
    return fam, shop, o


def test_order_list_and_detail(api):
    a = api.admin()
    fam, shop, o = _shop_order(api)
    lst = a.ok("GET", f"/api/admin/orders?restaurant_id={shop.restaurant_id}")
    assert [x["id"] for x in lst["orders"]] == [o["public_id"]] and lst["orders"][0]["is_test"] is True
    assert lst["orders"][0]["amounts"]["total_amount"] == o["total_amount"]
    assert a.ok("GET", "/api/admin/orders?status=delivered")["orders"] == []
    assert a.get("/api/admin/orders?status=bogus").status_code == 400
    d = a.ok("GET", f"/api/admin/orders/{o['public_id']}")["order"]
    assert d["items"][0]["name"] == "김치찌개" and d["history"][0]["status"] == "paid" and d["payment"] is None
    assert api.count("access_log", "actor_user_id = ? AND resource = ?", (a.user_id, f"order:{o['public_id']}")) >= 1
    assert a.get("/api/admin/orders/ord_nothing").status_code == 404


def test_admin_cancel_order_any_stage(api):
    a = api.admin()
    fam, shop, o = _shop_order(api, status="cooking")
    url = f"/api/admin/orders/{o['public_id']}/cancel"
    r = a.post(url, json={"reason_code": "store_issue", "note": "가게 정전"})
    assert r.status_code == 400 and err(r) == "idempotency_key_required"
    r = a.post(url, json={"reason_code": "nope", "note": "x"}, headers={"Idempotency-Key": "k1"})
    assert r.status_code == 400
    out = a.ok("POST", url, json={"reason_code": "store_issue", "note": "가게 정전"}, headers={"Idempotency-Key": "k2"})["order"]
    assert out["status"] == "canceled" and out["refund_pending"] is True and out["history"][-1]["actor_type"] == "admin"
    again = a.ok("POST", url, json={"reason_code": "store_issue", "note": "가게 정전"}, headers={"Idempotency-Key": "k2"})["order"]
    assert again["status"] == "canceled"                                                       # 같은 키 → 같은 응답
    r = a.post(url, json={"reason_code": "etc", "note": "다른 내용"}, headers={"Idempotency-Key": "k2"})
    assert r.status_code == 422
    r = a.post(url, json={"reason_code": "etc", "note": "두 번째"}, headers={"Idempotency-Key": "k3"})
    assert r.status_code == 409 and err(r) == "invalid_transition"
    assert api.events(fam.guardian, types=("order.status_changed",))
    assert a.ok("GET", "/api/admin/orders?refund_pending=true")["orders"][0]["id"] == o["public_id"]


def test_cancel_request_approve_and_reject(api, db):
    a = api.admin()
    fam, shop, o1 = _shop_order(api, status="accepted")
    mid = db.execute("SELECT menu_id FROM order_items WHERE order_id = ?", (o1["id"],)).fetchone()[0]
    o2 = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="accepted")
    r = a.post(f"/api/admin/orders/{o1['public_id']}/cancel-request/approve", json={})
    assert r.status_code == 409 and err(r) == "no_cancel_request"
    with tx(db):
        db.execute("UPDATE orders SET cancel_request_status = 'pending', cancel_requested_at = ?, cancel_request_reason = '너무 늦어요' WHERE id IN (?, ?)",
                   (NOW(), o1["id"], o2["id"]))
    out = a.ok("POST", f"/api/admin/orders/{o1['public_id']}/cancel-request/approve", json={"note": "확인"})["order"]
    assert out["status"] == "canceled" and out["cancel_request"]["status"] == "approved" and out["refund_pending"] is True
    out = a.ok("POST", f"/api/admin/orders/{o2['public_id']}/cancel-request/reject", json={})["order"]
    assert out["status"] == "accepted" and out["cancel_request"]["status"] == "rejected"
    ev = api.events(fam.seniors[0], types=("order.cancel_request_resolved",))
    assert sorted(e["payload"]["status"] for e in ev) == ["approved", "rejected"]


def test_payments_and_consistency(api, db):
    a = api.admin()
    fam, shop, o = _shop_order(api, status="paid")
    out = a.ok("GET", "/api/admin/payments")
    # 결제 줄이 없는 결제 완료 주문 → 일관성 위반 1건(테스트 공장은 결제 줄을 만들지 않는다)
    assert [v["order_id"] for v in out["consistency_violations"]] == [o["public_id"]]
    pid = _insert(db, "payments", public_id="pay_t1", order_id=o["id"], attempt_no=1, provider="mock", mode="stored_method",
                  payer_user_id=fam.guardian.user_id, pg_order_id="pg_t1", amount=o["total_amount"], status="paid",
                  order_snapshot_hash="h", confirm_idem_key="c1", expires_at=NOW(), created_at=NOW(), updated_at=NOW(), paid_at=NOW())
    _insert(db, "payments", public_id="pay_t0", order_id=o["id"], attempt_no=0, provider="mock", mode="stored_method",
            payer_user_id=fam.guardian.user_id, pg_order_id="pg_t0", amount=o["total_amount"], status="failed", failure_kind="declined",
            failure_code="MOCK_DECLINED", order_snapshot_hash="h", confirm_idem_key="c0", expires_at=NOW(), created_at=NOW(), updated_at=NOW())
    out = a.ok("GET", "/api/admin/payments")
    assert out["consistency_violations"] == [] and out["counts"] == {"paid": 1, "failed": 1}
    assert {p["id"]: p["failure_code"] for p in out["payments"]} == {"pay_t1": None, "pay_t0": "MOCK_DECLINED"}
    assert [p["id"] for p in a.ok("GET", "/api/admin/payments?status=failed")["payments"]] == ["pay_t0"]
    f = a.ok("GET", "/api/admin/failures?kind=payment")
    assert [x["id"] for x in f["payment_failures"]] == ["pay_t0"] and f["order_failures"] == []
    assert pid


def test_failures_lists(api, db, client):
    a = api.admin()
    _insert(db, "order_failures", user_id=a.user_id, reason_code="limit_daily_exceeded", amount=9000, detail_json='{"menu_ids": [1]}',
            created_at=NOW())
    _insert(db, "delivery_adapter_calls", adapter="test", op="request", ok=0, error="timeout", created_at=NOW())
    _insert(db, "error_log", request_id="rid1", method="GET", path="/api/x", status=500, error_type="RuntimeError", message="m", created_at=NOW())
    f = a.ok("GET", "/api/admin/failures")
    assert f["order_failures"][0]["reason_code"] == "limit_daily_exceeded"
    assert f["adapter_errors"][0]["error"] == "timeout"
    assert f["server_errors"][0] == {"request_id": "rid1", "method": "GET", "path": "/api/x", "status": 500, "error_type": "RuntimeError",
                                     "created_at": f["server_errors"][0]["created_at"]}
    assert "message" not in f["server_errors"][0]
    assert a.ok("GET", "/api/admin/failures?kind=server")["order_failures"] == []
    assert a.get("/api/admin/failures?kind=bogus").status_code == 400
    tomorrow = app_clock.kst().strftime("%Y-%m-%d")
    assert a.ok("GET", f"/api/admin/failures?from={tomorrow}&to={tomorrow}")["order_failures"]
    assert a.get("/api/admin/failures?from=2026-13-40").status_code == 400


# ---------------------------------------------------------------- 지표·통계 (FR-084)
def test_metrics_and_restaurant_stats_match_db(api, db):
    a = api.admin()
    fam, shop, o1 = _shop_order(api, status="delivered")
    mid = db.execute("SELECT menu_id FROM order_items WHERE order_id = ?", (o1["id"],)).fetchone()[0]
    api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="awaiting_approval")
    o3 = api.order(fam.seniors[0].user_id, shop.restaurant_id, [(mid, 1)], status="paid")
    a.ok("POST", f"/api/admin/orders/{o3['public_id']}/cancel", json={"reason_code": "etc", "note": "테스트"}, headers={"Idempotency-Key": "m1"})
    m = a.ok("GET", "/api/admin/metrics")
    assert m["is_test"] is True and m["orders"]["count"] == api.count("orders")
    assert m["orders"]["completed"] == 1 and m["orders"]["canceled"] == 1
    assert m["users_by_role"]["senior"] == api.count("users", "role = 'senior' AND status <> 'deleted'")
    assert m["users_by_role"]["admin"] >= 1 and m["active_users"] >= 1
    st = a.ok("GET", "/api/admin/stats/restaurants")
    row = [r for r in st["rows"] if r["restaurant_id"] == shop.restaurant_id][0]
    # 결제까지 간 주문만: 도착 1건 + 결제 후 취소 1건 (승인 대기 주문은 빠짐)
    assert row["order_count"] == 2 and row["gross_amount"] == o1["total_amount"] + o3["total_amount"] and row["refund_amount"] == 0
    past = a.ok("GET", "/api/admin/metrics?from=2026-01-01&to=2026-01-31")
    assert past["orders"]["count"] == 0


# ---------------------------------------------------------------- 고객 문의 (FR-082)
def test_inquiry_reply_and_close(api, db):
    a = api.admin()
    g = api.guardian()
    iid = _insert(db, "inquiries", user_id=g.user_id, target="platform", category="refund", title="환불이 언제 되나요", created_at=NOW(), updated_at=NOW())
    _insert(db, "inquiry_messages", inquiry_id=iid, author_user_id=g.user_id, author_role="guardian", body="어제 취소했어요", created_at=NOW())
    lst = a.ok("GET", "/api/admin/inquiries?status=open")
    assert lst["inquiries"][0]["id"] == iid and lst["counts"]["open"] == 1
    d = a.ok("GET", f"/api/admin/inquiries/{iid}")["inquiry"]
    assert d["messages"][0]["body"] == "어제 취소했어요"
    assert a.post(f"/api/admin/inquiries/{iid}/reply", json={"body": " "}).status_code == 400
    d = a.ok("POST", f"/api/admin/inquiries/{iid}/reply", json={"body": "테스트 환불은 바로 처리돼요"})["inquiry"]
    assert d["status"] == "answered" and d["messages"][-1]["author_role"] == "admin"
    assert api.events(g, types=("inquiry.message",))
    d = a.ok("POST", f"/api/admin/inquiries/{iid}/close")["inquiry"]
    assert d["status"] == "closed"
    r = a.post(f"/api/admin/inquiries/{iid}/reply", json={"body": "또"})
    assert r.status_code == 409 and err(r) == "inquiry_closed"


# ---------------------------------------------------------------- 개인정보 요청·감사 기록
def test_privacy_requests_overdue_and_resolve(api, db):
    a = api.admin()
    g = api.guardian()
    due = app_clock.after(timedelta(days=10))
    rid = _insert(db, "privacy_requests", user_id=g.user_id, kind="access", status="received", received_at=NOW(), due_at=due)
    assert a.ok("GET", "/api/admin/privacy-requests")["requests"][0]["overdue"] is False
    with tx(db):                                     # 접수 11일 뒤인 것처럼(운영자 세션은 12시간이라 시계를 돌리지 않는다)
        db.execute("UPDATE privacy_requests SET received_at = ?, due_at = ? WHERE id = ?",
                   (app_clock.after(timedelta(days=-11)), app_clock.after(timedelta(days=-1)), rid))
    out = a.ok("GET", "/api/admin/privacy-requests?overdue=true")
    assert out["overdue_count"] == 1 and out["requests"][0]["id"] == rid and out["requests"][0]["overdue"] is True
    assert a.post(f"/api/admin/privacy-requests/{rid}/complete", json={}).status_code == 400
    r = a.ok("POST", f"/api/admin/privacy-requests/{rid}/complete", json={"result_note": "열람본을 드렸어요"})["request"]
    assert r["status"] == "completed" and r["overdue"] is False and r["handled_by"]["id"] == a.user_id
    r = a.post(f"/api/admin/privacy-requests/{rid}/reject", json={"result_note": "x"})
    assert r.status_code == 409 and err(r) == "privacy_request_closed"
    assert api.events(g, types=("privacy.request_updated",))
    logs = a.ok("GET", "/api/admin/audit-log?action=admin.privacy_request")["entries"]
    assert logs and logs[0]["action"] == "admin.privacy_request.complete"


# ---------------------------------------------------------------- 운영 설정·서비스 지역
def test_settings_update_and_audit(api):
    a = api.admin()
    s = a.ok("GET", "/api/admin/settings")["settings"]
    assert s["candidate_public"] is True and s["merchant_accept_timeout_min"] == 5
    out = a.ok("PUT", "/api/admin/settings", json={"candidate_public": False, "merchant_accept_timeout_min": 7})
    assert out["settings"]["candidate_public"] is False and out["changed"] == ["candidate_public", "merchant_accept_timeout_min"]
    r = a.put("/api/admin/settings", json={"merchant_accept_timeout_min": 0})
    assert r.status_code == 400 and err(r) == "invalid_setting"
    r = a.put("/api/admin/settings", json={"unknown_key": 1})
    assert r.status_code == 400
    assert a.ok("GET", "/api/admin/settings")["settings"]["merchant_accept_timeout_min"] == 7
    assert api.count("audit_log", "action = 'admin.settings.update'") == 1


def test_service_areas(api):
    a = api.admin()
    areas = a.ok("GET", "/api/admin/service-areas")["areas"]
    assert any(x["dong"] == "안암동" for x in areas)
    out = a.ok("POST", "/api/admin/service-areas", 201, json={"sigungu": "성북구", "dong": "보문동"})
    assert out["area"]["active"] is True and any(x["dong"] == "보문동" for x in out["areas"])
    r = a.post("/api/admin/service-areas", json={"sigungu": "성북구", "dong": "보문동"})
    assert r.status_code == 409 and err(r) == "service_area_exists"
    out = a.ok("PATCH", f"/api/admin/service-areas/{out['area']['id']}", json={"active": False})
    assert out["area"]["active"] is False
    assert a.patch("/api/admin/service-areas/99999", json={"active": True}).status_code == 404


# ---------------------------------------------------------------- 데모 초기화 (FR-086)
def test_demo_reset_off_when_not_demo(api):
    r = api.admin().post("/api/admin/demo/reset", json={"confirm": True})
    assert r.status_code == 404


LEGACY = ROOT / "legacy" / "running_app_1116" / "data"


@pytest.mark.skipif(not (LEGACY / "menus.json").exists(), reason="legacy 데이터 폴더가 없음")
def test_demo_reset_restores_seed_state(settings):
    st = settings.with_(demo_seed=True, demo_login=True, demo_admin=True)
    app = create_app(st)
    with TestClient(app):
        conn = app_db.connect(st.db_path)
        try:
            def snapshot():
                return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                        for t in ("users", "family_members", "restaurants", "menus", "orders", "events", "profile_items", "addresses", "ui_settings")}
            seed_state = snapshot()
            admin = Client(app, raise_server_exceptions=False)
            admin_id = conn.execute("SELECT id FROM users WHERE login_id = 'demoadmin'").fetchone()[0]
            admin.ok("POST", "/api/auth/login", json={"login_id": "demoadmin", "password": "demo1234"})
            g = conn.execute("SELECT id FROM users WHERE login_id = 'demo'").fetchone()[0]
            senior = conn.execute("SELECT user_id FROM family_members WHERE member_role = 'senior' AND status = 'active'").fetchone()[0]
            rid = conn.execute("SELECT id FROM restaurants WHERE status = 'demo'").fetchone()[0]
            mid = conn.execute("SELECT id FROM menus WHERE restaurant_id = ? ORDER BY id LIMIT 1", (rid,)).fetchone()[0]
            # 데모 중에 생긴 일: 주문 2건(하나는 결제 줄까지), 품절, 정지, 개인화 항목 삭제
            from conftest import Api
            api = Api(app, st, conn)
            o = api.order(senior, rid, [(mid, 1)], status="cooking")
            api.order(senior, rid, [(mid, 2)], status="awaiting_approval")
            with tx(conn):
                conn.execute("""INSERT INTO payments(public_id, order_id, attempt_no, provider, mode, payer_user_id, pg_order_id, amount, status,
                                order_snapshot_hash, confirm_idem_key, expires_at, created_at, updated_at) VALUES
                                ('pay_demo', ?, 1, 'mock', 'stored_method', ?, 'pg_demo', ?, 'paid', 'h', 'c', ?, ?, ?)""",
                             (o["id"], g, o["total_amount"], NOW(), NOW(), NOW()))
                conn.execute("INSERT INTO refunds(public_id, payment_id, amount, reason, status, idem_key, created_at) "
                             "SELECT 'rfd_demo', id, 1000, 't', 'processing', 'ik', ? FROM payments WHERE public_id = 'pay_demo'", (NOW(),))
                conn.execute("UPDATE menus SET sold_out = 1 WHERE id = ?", (mid,))
                conn.execute("UPDATE restaurants SET open_state = 'paused' WHERE id = ?", (rid,))
                conn.execute("DELETE FROM profile_items WHERE user_id = ?", (senior,))
            admin.ok("POST", f"/api/admin/users/{g}/suspend", json={"reason": "데모"})
            assert snapshot()["orders"] == 2
            r = admin.post("/api/admin/demo/reset", json={})
            assert r.status_code == 400 and err(r) == "confirm_required"
            out = admin.ok("POST", "/api/admin/demo/reset", json={"confirm": True})
            assert out["ok"] is True and out["deleted"]["orders"] == 2 and out["deleted"]["payments"] == 1 and out["deleted"]["refunds"] == 1
            after = snapshot()
            assert after["orders"] == 0 and after["profile_items"] == seed_state["profile_items"]
            assert {k: after[k] for k in ("users", "family_members", "restaurants", "menus", "addresses", "ui_settings")} == \
                   {k: seed_state[k] for k in ("users", "family_members", "restaurants", "menus", "addresses", "ui_settings")}
            assert conn.execute("SELECT status FROM users WHERE id = ?", (g,)).fetchone()[0] == "active"
            assert conn.execute("SELECT sold_out FROM menus WHERE id = ?", (mid,)).fetchone()[0] == 0
            assert conn.execute("SELECT open_state FROM restaurants WHERE id = ?", (rid,)).fetchone()[0] == "auto"
            assert conn.execute("SELECT count(*) FROM events WHERE recipient_user_id = ?", (g,)).fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM audit_log WHERE action = 'admin.demo.reset' AND actor_user_id = ?", (admin_id,)).fetchone()[0] == 1
            # 두 번 해도 같다
            admin.ok("POST", "/api/admin/demo/reset", json={"confirm": True})
            assert snapshot() == after
        finally:
            conn.close()
