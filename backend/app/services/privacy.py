"""개인정보: 동의 기록·철회, 접근 기록 열람, 내 데이터 내려받기, 열람·정정·삭제·처리정지 요청, 계정 삭제(파기). 소유: privacy-security-engineer.

계약: docs/03_api_contract.md 17절. 요구사항: docs/07_privacy_requirements.md PR-10·11·20~24·35.
- 공유 범위를 항목별로 끄고 켜는 기능은 없다(D27). 대신 연결 동의·해제(6절)·접근 기록 열람(여기)을 둔다.
- 철회·삭제는 "복구·재생할 수 없게" 지운다: 행을 DELETE 하고 SQLite secure_delete 를 켠다(빈 쪽을 0 으로 덮음).
  WAL 파일에는 체크포인트 전까지 옛 쪽이 남을 수 있다 — 운영 메모는 docs/09_security_test_results.md.
- 다른 도메인이 쓰는 함수: `consent_status`, `require_consent`(건강 정보·음성 LLM 사용 전에 부른다).
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..core import access, audit, clock, errors, events, jobs, security
from ..core.config import Settings
from ..core.db import tx
from ..core.deps import Actor
from ..domain import order_state

REQUIRED_KINDS = ("terms", "privacy")
OPTIONAL_KINDS = ("health_info", "voice_llm", "stored_method")
REQUEST_KINDS = ("access", "correction", "deletion", "suspension", "account_deletion")
REFUND_POLICY_VERSION = "draft-2026-12-05"
DELETED_NAME = "탈퇴한 사용자"
LEGAL_NOTE = "법률 전문가 검토가 필요한 초안"

TEXT = {
    "invalid_consent": "동의 내용을 다시 확인해 주세요",
    "required": "서비스 이용에 꼭 필요한 동의라서 철회할 수 없어요. 계정 삭제로 해 주세요",
    "family_link": "가족 연결은 '연결 끊기'로 해 주세요",
    "withdrawn": "동의를 철회한 정보라서 볼 수 없어요",
    "health_required": "건강 정보를 쓰려면 먼저 건강 정보 동의가 필요해요",
    "voice_required": "음성 비서를 쓰려면 먼저 동의가 필요해요",
    "child": "보호자가 관리하는 설정이에요",
    "confirm": "정말 지울지 한 번 더 확인해 주세요",
    "active_orders": "진행 중인 주문이 끝난 뒤에 지울 수 있어요",
    "members_remain": "가족 구성원을 먼저 정리한 뒤에 계정을 지울 수 있어요",
    "not_self_delete": "이 계정은 여기서 지울 수 없어요",
    "wrong_password": "비밀번호가 맞지 않아요",
}


def _now():
    return clock.now_iso()


def _table_exists(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


# ------------------------------------------------------------------ 누구의 정보인가(본인 / 보호자가 아동 것)
def resolve_subject(conn, actor: Actor, for_user_id: int | None, *, write: bool, action: str, resource: str) -> int:
    """17절의 `for_user_id` 규칙: 없으면 본인. 있으면 보호자가 자기 가족 **아동**의 것을 다룰 때만.
    다른 가족·없는 사용자는 404, 어르신 것은 403(어르신 본인이 한다), 아동 세션이 쓰려 하면 403."""
    if for_user_id is None or for_user_id == actor.user_id:
        if write and actor.role == "child":
            raise errors.forbidden("child_cannot_change", TEXT["child"])
        return actor.user_id
    if actor.role != "guardian":
        raise errors.not_found()
    m = access.member_link(conn, actor.user_id, for_user_id)
    if not m:
        raise errors.not_found()
    if m["member_role"] != "child":
        raise errors.forbidden("forbidden_role", "어르신의 개인정보 설정은 어르신 본인이 해요")
    audit.log_access(conn, actor_user_id=actor.user_id, actor_role=actor.role, subject_user_id=for_user_id,
                     scope="privacy", action="update" if write else "view", resource=resource)
    return for_user_id


# ------------------------------------------------------------------ 동의
def _latest(conn, user_id: int, kind: str):
    return conn.execute("SELECT * FROM consents WHERE user_id = ? AND kind = ? ORDER BY id DESC LIMIT 1", (user_id, kind)).fetchone()


def consent_status(conn, user_id: int, kind: str) -> str:
    """'granted' | 'withdrawn' | 'none'. 마지막 기록 기준."""
    r = _latest(conn, user_id, kind)
    if not r:
        return "none"
    if r["withdrawn_at"] or not r["granted"]:
        return "withdrawn"
    return "granted"


def require_consent(conn, user_id: int, kind: str) -> None:
    """건강 정보(`health_info`)·음성 LLM(`voice_llm`)을 쓰기 전에 부른다(다른 도메인용 접점).
    동의 없음 → 403 health_consent_required / consent_required, 철회함 → 403 consent_withdrawn(FR-139)."""
    st = consent_status(conn, user_id, kind)
    if st == "granted":
        return
    if st == "withdrawn":
        raise errors.forbidden("consent_withdrawn", TEXT["withdrawn"])
    if kind == "health_info":
        raise errors.forbidden("health_consent_required", TEXT["health_required"])
    raise errors.forbidden("consent_required", TEXT["voice_required"])


def consent_view(r) -> dict:
    return {"id": r["id"], "kind": r["kind"], "version": r["version"], "granted": bool(r["granted"]),
            "given_by": "self" if r["given_by_user_id"] == r["user_id"] else "guardian",
            "created_at": r["created_at"], "withdrawn_at": r["withdrawn_at"]}


def list_consents(conn, actor: Actor, for_user_id: int | None) -> dict:
    with tx(conn):     # 보호자가 아동 것을 보면 접근 기록을 쓴다
        uid = resolve_subject(conn, actor, for_user_id, write=False, action="view", resource="consents")
    rows = conn.execute("SELECT * FROM consents WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    state = {k: consent_status(conn, uid, k) for k in OPTIONAL_KINDS}
    return {"for_user_id": uid, "consents": [consent_view(r) for r in rows], "required": list(REQUIRED_KINDS),
            "optional": list(OPTIONAL_KINDS), "state": state}


def grant_consent(conn, st: Settings, actor: Actor, for_user_id: int | None, kind: str, granted) -> dict:
    if kind not in OPTIONAL_KINDS or granted is not True:
        raise errors.bad_request("invalid_consent", TEXT["invalid_consent"],
                                 fields={"kind": "health_info, voice_llm, stored_method 중 하나예요"} if kind not in OPTIONAL_KINDS
                                 else {"granted": "동의하려면 true 를 보내 주세요"})
    with tx(conn):
        uid = resolve_subject(conn, actor, for_user_id, write=True, action="update", resource=f"consent:{kind}")
        if kind == "stored_method" and uid != actor.user_id:
            raise errors.bad_request("invalid_consent", "무인 결제 동의는 보호자 본인 것만 할 수 있어요")
        cur = _latest(conn, uid, kind)
        if cur and consent_status(conn, uid, kind) == "granted":
            return consent_view(cur)            # 이미 동의함(같은 요청을 두 번 보내도 한 줄)
        now = _now()
        cid = conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?,?,?,1,?,?)",
                           (uid, kind, st.privacy_version, actor.user_id, now)).lastrowid
        audit.audit(conn, "privacy.consent.grant", actor_user_id=actor.user_id, target_type="user", target_id=uid,
                    detail={"kind": kind, "version": st.privacy_version})
        return consent_view(conn.execute("SELECT * FROM consents WHERE id = ?", (cid,)).fetchone())


def _secure(conn) -> None:
    # 지운 내용이 DB 파일의 빈 쪽에 남지 않게(시행령 제16조 "복원이 불가능한 방법"). 연결마다 켜야 한다.
    conn.execute("PRAGMA secure_delete = ON")


def _delete_profile_items(conn, user_id: int, where: str, params=()) -> int:
    ids = [r[0] for r in conn.execute(f"SELECT id FROM profile_items WHERE user_id = ? AND ({where})", (user_id, *params))]
    if not ids:
        return 0
    q = ",".join("?" * len(ids))
    conn.execute(f"UPDATE profile_items SET superseded_by_id = NULL WHERE superseded_by_id IN ({q})", ids)
    conn.execute(f"DELETE FROM profile_item_history WHERE item_id IN ({q})", ids)     # 이력에도 값이 들어 있다
    return conn.execute(f"DELETE FROM profile_items WHERE id IN ({q})", ids).rowcount


def withdraw_consent(conn, actor: Actor, for_user_id: int | None, kind: str) -> dict:
    """철회: 그 정보 사용을 멈추고 지체 없이 파기(PR-11). 철회 사실은 consents.withdrawn_at·감사 기록으로 남긴다."""
    if kind in REQUIRED_KINDS or kind == "child_guardian":
        raise errors.conflict("consent_required_for_service", TEXT["required"])
    if kind == "family_link":
        raise errors.bad_request("invalid_consent", TEXT["family_link"])
    if kind not in OPTIONAL_KINDS:
        raise errors.bad_request("invalid_consent", TEXT["invalid_consent"])
    effects = []
    with tx(conn):
        uid = resolve_subject(conn, actor, for_user_id, write=True, action="delete", resource=f"consent:{kind}")
        now = _now()
        n = conn.execute("UPDATE consents SET withdrawn_at = ? WHERE user_id = ? AND kind = ? AND withdrawn_at IS NULL",
                         (now, uid, kind)).rowcount
        _secure(conn)
        if kind == "health_info":
            d = _delete_profile_items(conn, uid, "is_sensitive = 1")
            effects.append({"what": "health_profile_items", "label": "알레르기·건강 상태·식이 제한 정보", "deleted": d})
        elif kind == "voice_llm":
            d = _delete_profile_items(conn, uid, "source = 'llm_inferred'")
            effects.append({"what": "voice_memory_items", "label": "음성 대화에서 정리된 메모리", "deleted": d})
            c = conn.execute("DELETE FROM action_confirmations WHERE user_id = ? AND via = 'voice'", (uid,)).rowcount
            effects.append({"what": "voice_confirmations", "label": "음성 확인 대기 기록", "deleted": c})
        elif kind == "stored_method":
            r = conn.execute("UPDATE stored_method_consents SET revoked_at = ? WHERE guardian_user_id = ? AND revoked_at IS NULL",
                             (now, uid)).rowcount
            effects.append({"what": "stored_methods", "label": "등록한 테스트 결제수단(무인 결제)", "revoked": r})
        audit.audit(conn, "privacy.consent.withdraw", actor_user_id=actor.user_id, target_type="user", target_id=uid,
                    detail={"kind": kind, "consent_rows": n, "effects": [{k: v for k, v in e.items() if k != "label"} for e in effects]})
    return {"ok": True, "kind": kind, "withdrawn_at": now if n else None, "effects": effects}


# ------------------------------------------------------------------ 접근 기록(PR-35)
def access_log(conn, actor: Actor, for_user_id: int | None, *, limit: int = 30, before: int | None = None) -> dict:
    if actor.role == "child" and for_user_id in (None, actor.user_id):
        raise errors.forbidden("forbidden_role", "보호자가 확인하는 화면이에요")
    with tx(conn):
        uid = resolve_subject(conn, actor, for_user_id, write=False, action="view", resource="access_log")
    limit = max(1, min(int(limit or 30), 100))
    sql = """SELECT a.*, u.display_name AS actor_name, u.status AS actor_status FROM access_log a
             LEFT JOIN users u ON u.id = a.actor_user_id WHERE a.subject_user_id = ?"""
    p: list = [uid]
    if before:
        sql += " AND a.id < ?"
        p.append(before)
    rows = conn.execute(sql + " ORDER BY a.id DESC LIMIT ?", p + [limit + 1]).fetchall()
    entries = [{"id": r["id"], "actor_name": DELETED_NAME if r["actor_status"] == "deleted" else r["actor_name"],
                "actor_role": r["actor_role"], "scope": r["scope"], "action": r["action"], "resource": r["resource"],
                "via": r["via"], "created_at": r["created_at"]} for r in rows[:limit]]
    return {"for_user_id": uid, "entries": entries, "has_more": len(rows) > limit}


# ------------------------------------------------------------------ 내 데이터 내려받기(PR-21)
def _orders_for_export(conn, uid: int) -> list[dict]:
    rows = conn.execute(
        """SELECT o.*, r.name AS restaurant_name, r.status AS restaurant_status FROM orders o
           JOIN restaurants r ON r.id = o.restaurant_id WHERE o.user_id = ? ORDER BY o.id DESC""", (uid,)).fetchall()
    out = []
    for o in rows:
        items = conn.execute("SELECT menu_name, quantity, unit_price, options_amount, line_amount FROM order_items WHERE order_id = ? ORDER BY id",
                             (o["id"],)).fetchall()
        out.append({"id": o["public_id"], "status": o["status"], "status_label": order_state.STATUS_LABELS.get(o["status"]),
                    "restaurant": {"id": o["restaurant_id"], "name": o["restaurant_name"], "is_demo": o["restaurant_status"] == "demo"},
                    "ordered_by": o["ordered_by"], "via": o["via"], "fulfillment": o["fulfillment"],
                    "items": [{"name": i["menu_name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                               "options_amount": i["options_amount"], "line_amount": i["line_amount"]} for i in items],
                    "amounts": {"items_amount": o["items_amount"], "delivery_fee": o["delivery_fee"],
                                "discount_amount": o["discount_amount"], "total_amount": o["total_amount"]},
                    "address_text": o["address_snapshot"], "request_note": o["request_note"], "is_test": True,
                    "created_at": o["created_at"]})
    return out


def export(conn, actor: Actor) -> dict:
    """본인 데이터만(PR-21). 다른 사람(보호자·구성원)의 이름 말고는 남의 정보를 넣지 않는다."""
    from . import auth, family
    uid = actor.user_id
    u = auth.get_user(conn, uid)
    m = conn.execute("SELECT * FROM family_members WHERE user_id = ? AND status <> 'unlinked'", (uid,)).fetchone()
    link = None
    if m and m["member_role"] != "guardian":
        link = family.link_view(conn, m)
    elif m:
        f = conn.execute("SELECT id, name FROM families WHERE id = ?", (m["family_id"],)).fetchone()
        n = conn.execute("SELECT count(*) FROM family_members WHERE family_id = ? AND member_role <> 'guardian' AND status <> 'unlinked'",
                         (f["id"],)).fetchone()[0]
        link = {"role": "guardian", "family": {"id": f["id"], "name": f["name"]}, "member_count": n}
    addresses = [{"id": a["id"], "label": a["label"], "sigungu": a["sigungu"], "dong": a["dong"], "detail": a["detail"],
                  "entrance_note": a["entrance_note"], "is_default": bool(a["is_default"]), "created_at": a["created_at"]}
                 for a in conn.execute("SELECT * FROM addresses WHERE user_id = ? AND deleted_at IS NULL ORDER BY id", (uid,))]
    items = [{"id": p["id"], "kind": p["kind"], "key": p["key"], "value": json.loads(p["value_json"]), "source": p["source"],
              "confirm_status": p["confirm_status"], "is_sensitive": bool(p["is_sensitive"]), "expires_at": p["expires_at"],
              "created_at": p["created_at"], "updated_at": p["updated_at"]}
             for p in conn.execute("SELECT * FROM profile_items WHERE user_id = ? AND deleted_at IS NULL ORDER BY id", (uid,))]
    consents = [consent_view(r) for r in conn.execute("SELECT * FROM consents WHERE user_id = ? ORDER BY id", (uid,))]
    log_rows = access_log(conn, actor, None, limit=100)["entries"] if actor.role != "child" else []
    requests = list_requests(conn, actor, None)["requests"] if actor.role != "child" else []
    with tx(conn):
        audit.audit(conn, "privacy.export", actor_user_id=uid, target_type="user", target_id=uid,
                    detail={"orders": len(_orders_for_export(conn, uid)), "profile_items": len(items)})
    return {"format": "bapmajung-export-v1", "user": auth.public_user(u), "family_link": link, "addresses": addresses,
            "orders": _orders_for_export(conn, uid), "profile_items": items, "consents": consents, "access_log": log_rows,
            "privacy_requests": requests, "exported_at": _now(),
            "notice": "본인 정보만 들어 있어요. 테스트 서비스라 주문·결제는 실제가 아니에요."}


# ------------------------------------------------------------------ 열람·정정·삭제·처리정지 요청(PR-22)
def request_view(r) -> dict:
    return {"id": r["id"], "kind": r["kind"], "detail": r["detail"], "status": r["status"], "received_at": r["received_at"],
            "due_at": r["due_at"], "completed_at": r["completed_at"], "result_note": r["result_note"],
            "overdue": r["status"] in ("received", "in_progress") and _now() > r["due_at"]}


def create_request(conn, st: Settings, actor: Actor, for_user_id: int | None, kind: str, detail: str | None) -> dict:
    if kind not in REQUEST_KINDS:
        raise errors.bad_request("invalid_privacy_request", "요청 종류를 다시 골라 주세요", fields={"kind": "열람·정정·삭제·처리정지·계정 삭제 중 하나예요"})
    if detail is not None and len(detail) > 1000:
        raise errors.bad_request("invalid_privacy_request", "내용은 1000자 안으로 써 주세요", fields={"detail": "1000자 안으로 써 주세요"})
    if actor.role == "child":
        raise errors.forbidden("child_cannot_change", TEXT["child"])
    with tx(conn):
        uid = resolve_subject(conn, actor, for_user_id, write=True, action="update", resource=f"privacy_request:{kind}")
        now = clock.now()
        due = clock.iso(now + timedelta(days=st.privacy_request_due_days))
        rid = conn.execute("INSERT INTO privacy_requests(user_id, kind, detail, status, received_at, due_at) VALUES (?,?,?, 'received', ?, ?)",
                           (uid, kind, (detail or "").strip() or None, clock.iso(now), due)).lastrowid
        audit.audit(conn, "privacy.request.create", actor_user_id=actor.user_id, target_type="privacy_request", target_id=rid,
                    detail={"kind": kind, "for_user_id": uid})
        events.emit(conn, "privacy.request_received", to_admins=True, payload={"request_id": rid, "kind": kind, "due_at": due},
                    notify=True, title="개인정보 요청이 들어왔어요", body=f"처리 기한: {due[:10]}")
        return request_view(conn.execute("SELECT * FROM privacy_requests WHERE id = ?", (rid,)).fetchone())


def list_requests(conn, actor: Actor, for_user_id: int | None) -> dict:
    with tx(conn):
        uid = resolve_subject(conn, actor, for_user_id, write=False, action="view", resource="privacy_requests")
    rows = conn.execute("SELECT * FROM privacy_requests WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
    return {"for_user_id": uid, "requests": [request_view(r) for r in rows]}


# 운영자 화면용(19절 `GET /api/admin/privacy-requests` · `/complete` · `/reject` — 라우터는 backend-engineer 가 연결)
def admin_list_requests(conn, *, status: str | None = None, overdue_only: bool = False) -> list[dict]:
    sql, p = "SELECT * FROM privacy_requests", []
    if status:
        sql += " WHERE status = ?"
        p.append(status)
    rows = [request_view(r) | {"user_id": r["user_id"]} for r in conn.execute(sql + " ORDER BY due_at, id", p)]
    return [r for r in rows if r["overdue"]] if overdue_only else rows


def admin_resolve_request(conn, actor: Actor, request_id: int, *, status: str, result_note: str) -> dict:
    if actor.role != "admin":
        raise errors.forbidden("forbidden_role", "운영자만 할 수 있어요")
    if status not in ("completed", "rejected", "in_progress"):
        raise errors.bad_request()
    if status == "rejected" and not (result_note or "").strip():
        raise errors.bad_request("result_note_required", "거절 사유와 이의제기 방법을 적어 주세요")
    with tx(conn):
        r = conn.execute("SELECT * FROM privacy_requests WHERE id = ?", (request_id,)).fetchone()
        if not r:
            raise errors.not_found()
        if r["status"] in ("completed", "rejected"):
            raise errors.conflict("request_closed", "이미 처리한 요청이에요")
        now = _now()
        conn.execute("UPDATE privacy_requests SET status = ?, completed_at = ?, result_note = ?, handled_by_user_id = ? WHERE id = ?",
                     (status, now if status != "in_progress" else None, (result_note or "").strip() or None, actor.user_id, request_id))
        events.emit(conn, "privacy.request_updated", user_ids=[r["user_id"]], payload={"request_id": request_id, "status": status},
                    notify=True, title="개인정보 요청 처리 결과", body="요청하신 일의 처리 결과가 나왔어요")
        audit.audit(conn, "privacy.request." + status, actor_user_id=actor.user_id, target_type="privacy_request", target_id=request_id)
        return request_view(conn.execute("SELECT * FROM privacy_requests WHERE id = ?", (request_id,)).fetchone())


# ------------------------------------------------------------------ 계정 삭제(PR-23)
# 사용자와 함께 사라지는 줄(표, 칸). 다른 담당이 만든 표 가운데 users 를 ON DELETE CASCADE 로 가리키는 것도 함께 지운다.
_PURGE = (
    ("recommendation_feedback", "user_id"), ("recommendation_logs", "user_id"), ("action_confirmations", "user_id"),
    ("ui_settings", "user_id"), ("favorites", "user_id"), ("carts", "user_id"), ("carts", "for_user_id"),
    ("help_requests", "user_id"), ("events", "recipient_user_id"), ("access_log", "subject_user_id"),
    ("limit_allowed_restaurants", "member_user_id"), ("limit_allowed_menus", "member_user_id"),
    ("spending_limits", "member_user_id"), ("stored_method_consents", "member_user_id"),
    ("stored_method_consents", "guardian_user_id"), ("inquiries", "user_id"), ("consents", "user_id"),
)
# 지우지 않고 남기는 표(법령상 보존·처리 기록, 다른 사람의 기록). 이름 등은 users 껍데기에서 지워진다.
_KEEP = {"users", "orders", "order_items", "order_status_history", "order_failures", "payments", "refunds", "limit_reservations",
         "approval_requests", "family_members", "families", "invites", "audit_log", "privacy_requests", "account_deletions",
         "retained_order_records", "restaurant_staff", "reviews", "payment_webhook_events", "deliveries", "delivery_adapter_calls"}


def _cascade_user_tables(conn) -> list[tuple[str, str]]:
    out = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t in _KEEP:
            continue
        for fk in conn.execute(f"PRAGMA foreign_key_list('{t}')").fetchall():
            if fk["table"] == "users" and (fk["on_delete"] or "").upper() == "CASCADE":
                out.append((t, fk["from"]))
    return out


def _try(conn, effects: list, what: str, sql: str, params=()) -> None:
    """한 표의 삭제가 다른 표의 참조 때문에 실패해도 나머지는 계속한다(실패는 effects 에 'kept' 로 남긴다)."""
    conn.execute("SAVEPOINT purge_one")
    try:
        n = conn.execute(sql, params).rowcount
        conn.execute("RELEASE purge_one")
        if n:
            effects.append({"what": what, "deleted": n})
    except Exception as exc:          # sqlite3.IntegrityError 등
        conn.execute("ROLLBACK TO purge_one")
        conn.execute("RELEASE purge_one")
        effects.append({"what": what, "kept": True, "reason": type(exc).__name__})


def has_active_orders(conn, user_id: int) -> bool:
    q = ",".join("?" * len(order_state.IN_PROGRESS))
    return conn.execute(f"SELECT 1 FROM orders WHERE (user_id = ? OR placed_by_user_id = ? OR payer_user_id = ?) AND status IN ({q}) LIMIT 1",
                        (user_id, user_id, user_id, *order_state.IN_PROGRESS)).fetchone() is not None


def _retain_orders(conn, user_id: int) -> int:
    """법령상 보존할 주문 기록을 이름·주소 없이 분리 보관하고, 주문 줄의 자유 글자(주소·요청)를 지운다."""
    now = _now()
    n = 0
    for o in conn.execute("SELECT * FROM orders WHERE user_id = ?", (user_id,)).fetchall():
        paid = refunded = 0
        if _table_exists(conn, "payments"):
            pr = conn.execute("SELECT coalesce(sum(CASE WHEN status IN ('paid','partial_refunded','refunded') THEN amount END), 0),"
                              " coalesce(sum(refunded_amount), 0) FROM payments WHERE order_id = ?", (o["id"],)).fetchone()
            paid, refunded = pr[0], pr[1]
        conn.execute(
            """INSERT OR IGNORE INTO retained_order_records(order_public_id, order_created_at, final_status, restaurant_id, items_amount,
                 delivery_fee, discount_amount, total_amount, paid_amount, refunded_amount, is_test, retained_reason, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,1,'account_deletion',?)""",
            (o["public_id"], o["created_at"], o["status"], o["restaurant_id"], o["items_amount"], o["delivery_fee"],
             o["discount_amount"], o["total_amount"], paid, refunded, now))
        n += 1
    conn.execute("""UPDATE orders SET address_snapshot = NULL, request_note = NULL, cancel_reason_text = NULL,
                    cancel_request_reason = NULL, address_id = NULL, updated_at = ? WHERE user_id = ?""", (now, user_id))
    return n


def purge_user(conn, user_id: int) -> list[dict]:
    """한 사용자의 개인정보를 파기한다(부른 쪽 트랜잭션 안). users 줄은 다른 기록(주문·감사)이 가리키므로
    이름·아이디·비밀번호를 지운 '탈퇴한 사용자' 껍데기로 남긴다. 돌려주는 값: 무엇을 몇 줄 지웠는지."""
    _secure(conn)
    effects: list[dict] = []
    u = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    effects.append({"what": "retained_orders", "retained": _retain_orders(conn, user_id)})
    n = _delete_profile_items(conn, user_id, "1=1")
    if n:
        effects.append({"what": "profile_items", "deleted": n})
    _try(conn, effects, "profile_item_history", "DELETE FROM profile_item_history WHERE user_id = ?", (user_id,))
    conn.execute("UPDATE carts SET address_id = NULL WHERE address_id IN (SELECT id FROM addresses WHERE user_id = ?)", (user_id,))
    _try(conn, effects, "addresses", "DELETE FROM addresses WHERE user_id = ?", (user_id,))
    if _table_exists(conn, "user_coupons"):
        _try(conn, effects, "user_coupons", "DELETE FROM user_coupons WHERE user_id = ? AND id NOT IN "
             "(SELECT user_coupon_id FROM orders WHERE user_coupon_id IS NOT NULL)", (user_id,))
    done = set()
    for t, col in _PURGE + tuple(_cascade_user_tables(conn)):
        if (t, col) in done or not _table_exists(conn, t):
            continue
        done.add((t, col))
        _try(conn, effects, t, f"DELETE FROM {t} WHERE {col} = ?", (user_id,))
    _try(conn, effects, "reviews", "UPDATE reviews SET body = NULL, status = 'deleted' WHERE user_id = ? AND status <> 'deleted'", (user_id,))
    conn.execute("UPDATE privacy_requests SET detail = NULL WHERE user_id = ?", (user_id,))
    if u and u["login_id"]:
        _try(conn, effects, "auth_attempts", "DELETE FROM auth_attempts WHERE kind = 'login' AND subject = ?", (u["login_id"],))
    _try(conn, effects, "sessions", "DELETE FROM sessions WHERE user_id = ?", (user_id,))
    now = _now()
    conn.execute("""UPDATE users SET login_id = NULL, password_hash = NULL, password_changed_at = NULL, display_name = ?,
                    status = 'deleted', deleted_at = coalesce(deleted_at, ?), updated_at = ? WHERE id = ?""",
                 (DELETED_NAME, now, now, user_id))
    effects.append({"what": "user", "anonymized": 1})
    return effects


def _end_member_link(conn, user_id: int, by_user_id: int) -> None:
    m = conn.execute("SELECT * FROM family_members WHERE user_id = ? AND status <> 'unlinked' AND member_role <> 'guardian'", (user_id,)).fetchone()
    if not m:
        return
    now = _now()
    conn.execute("UPDATE family_members SET status = 'unlinked', unlinked_at = ?, unlinked_by_user_id = ?, updated_at = ? WHERE id = ?",
                 (now, by_user_id, now, m["id"]))
    conn.execute("UPDATE invites SET revoked_at = ? WHERE member_id = ? AND used_at IS NULL AND revoked_at IS NULL", (now, m["id"]))
    gids = [r[0] for r in conn.execute("SELECT user_id FROM family_members WHERE family_id = ? AND member_role = 'guardian' AND status = 'active'",
                                       (m["family_id"],))]
    events.emit(conn, "family.link_ended", user_ids=gids, payload={"member_id": m["id"]}, notify=True,
                title="가족 연결이 끊겼어요", body="구성원이 계정을 지워서 가족 연결이 끝났어요")


def delete_account(conn, st: Settings, actor: Actor, *, password: str | None, confirm) -> dict:
    """DELETE /api/me. 본인만(아동·보호자가 만든 계정은 보호자가 구성원 삭제로, 음식점·운영자는 문의로)."""
    if confirm is not True:
        raise errors.bad_request("confirm_required", TEXT["confirm"], fields={"confirm": TEXT["confirm"]})
    u = conn.execute("SELECT * FROM users WHERE id = ?", (actor.user_id,)).fetchone()
    if actor.role in ("child", "merchant", "admin") or u["managed"]:
        raise errors.forbidden("forbidden_role", TEXT["not_self_delete"])
    if u["password_hash"] and not security.verify_password(password or "", u["password_hash"]):
        raise errors.bad_request("wrong_password", TEXT["wrong_password"], fields={"password": TEXT["wrong_password"]})
    with tx(conn):
        if has_active_orders(conn, actor.user_id):
            raise errors.conflict("has_active_orders", TEXT["active_orders"])
        if actor.role == "guardian":
            f = access.family_of_guardian(conn, actor.user_id)
            if f and conn.execute("SELECT 1 FROM family_members WHERE family_id = ? AND member_role <> 'guardian' AND status <> 'unlinked'",
                                  (f["id"],)).fetchone():
                raise errors.conflict("family_members_remain", TEXT["members_remain"])
            if f:
                conn.execute("UPDATE family_members SET status = 'unlinked', unlinked_at = ?, unlinked_by_user_id = ?, updated_at = ? "
                             "WHERE family_id = ? AND user_id = ? AND status <> 'unlinked'", (_now(), actor.user_id, _now(), f["id"], actor.user_id))
        _end_member_link(conn, actor.user_id, actor.user_id)
        now = _now()
        rid = conn.execute("INSERT INTO privacy_requests(user_id, kind, status, received_at, due_at, completed_at, result_note) "
                           "VALUES (?, 'account_deletion', 'completed', ?, ?, ?, ?)",
                           (actor.user_id, now, clock.iso(clock.now() + timedelta(days=st.privacy_request_due_days)), now,
                            "본인 요청으로 바로 파기함")).lastrowid
        effects = purge_user(conn, actor.user_id)
        conn.execute("INSERT INTO account_deletions(user_id, mode, requested_by_user_id, requested_at, purged_at, effects_json) VALUES (?,?,?,?,?,?)",
                     (actor.user_id, "self", actor.user_id, now, now, json.dumps(effects, ensure_ascii=False)))
        audit.audit(conn, "privacy.account.delete", actor_user_id=actor.user_id, target_type="user", target_id=actor.user_id,
                    detail={"request_id": rid, "effects": effects})
    return {"ok": True, "effects": effects}


def purge_removed_members(conn) -> int:
    """보호자가 구성원을 가족에서 빼면(6절 DELETE members) 그 계정은 status='deleted' 가 된다. 이 작업이 남은 개인정보를 파기한다.
    진행 중인 주문이 있으면 다음 차례로 미룬다. 파기한 사람 수를 돌려준다."""
    rows = conn.execute(
        """SELECT u.id FROM users u LEFT JOIN account_deletions d ON d.user_id = u.id
           WHERE u.status = 'deleted' AND u.managed = 1 AND (d.id IS NULL OR d.purged_at IS NULL)""").fetchall()
    done = 0
    for (uid,) in rows:
        with tx(conn):
            if has_active_orders(conn, uid):
                continue
            now = _now()
            effects = purge_user(conn, uid)
            conn.execute("""INSERT INTO account_deletions(user_id, mode, requested_at, purged_at, effects_json) VALUES (?, 'guardian_removed', ?, ?, ?)
                            ON CONFLICT(user_id) DO UPDATE SET purged_at = excluded.purged_at, effects_json = excluded.effects_json""",
                         (uid, now, now, json.dumps(effects, ensure_ascii=False)))
            audit.audit(conn, "privacy.account.purge", actor_type="system", target_type="user", target_id=uid, detail={"effects": effects})
            done += 1
    return done


jobs.register("privacy.purge_removed_members", 300, purge_removed_members)


# ------------------------------------------------------------------ 처리방침·약관·환불 정책(PR-24)
def legal_documents(st: Settings) -> list[dict]:
    return [
        {"kind": "privacy", "title": "개인정보 처리방침", "version": st.privacy_version, "url": "/shared/legal/privacy.html", "is_draft": True, "note": LEGAL_NOTE},
        {"kind": "terms", "title": "이용약관", "version": st.terms_version, "url": "/shared/legal/terms.html", "is_draft": True, "note": LEGAL_NOTE},
        {"kind": "refund", "title": "취소·환불 정책", "version": REFUND_POLICY_VERSION, "url": "/shared/legal/refund.html", "is_draft": True, "note": LEGAL_NOTE},
    ]
