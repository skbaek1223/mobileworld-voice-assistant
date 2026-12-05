"""운영자: 데모 초기화(`POST /api/admin/demo/reset`, FR-086, 옛 B9·K4). 소유: backend-engineer (T023).

데모 계정(users.is_demo=1)이 만든 주문·결제·승인·알림·장바구니·문의·도움 요청·개인화 항목 등을 지우고 시드를 다시 돌린다.
데모가 아닌 사용자의 데이터와 감사·접근 기록(access_log, audit_log)은 건드리지 않는다.
다른 담당이 마이그레이션으로 더한 표도 외래 키(orders·payments·profile_items 등을 가리키는 칸)를 따라 같이 지운다.
"""
from __future__ import annotations

from ..core import audit, clock, errors
from ..core.config import Settings
from ..core.db import tx
from ..core.deps import Actor

# 외래 키 없이 order_id 칸만 있는 표: 지우지 않고 칸만 비우는 곳
_ORDER_REF_NULLIFY = {"user_coupons", "inquiries", "help_requests"}
_SKIP_TABLES = {"access_log", "audit_log", "schema_migrations"}


def _tables(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]


def _cols(conn, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _in(ids) -> str:
    return ",".join("?" * len(ids))


def _delete_cascade(conn, table: str, ids: list[int], counts: dict, seen: set) -> None:
    """table 의 id 들을 지운다. 먼저 이 표를 외래 키로 가리키는 줄(다른 표)을 따라가 지운다."""
    ids = [i for i in ids if (table, i) not in seen]
    if not ids:
        return
    seen.update((table, i) for i in ids)
    for t in _tables(conn):
        if t in _SKIP_TABLES:
            continue
        for fk in conn.execute(f'PRAGMA foreign_key_list("{t}")').fetchall():
            if fk[2] != table or (fk[4] not in (None, "id")):
                continue
            col = fk[3]
            if t == table:                                   # 자기 자신을 가리키는 칸(재주문 등)은 비운다
                conn.execute(f'UPDATE "{t}" SET "{col}" = NULL WHERE "{col}" IN ({_in(ids)})', ids)
                continue
            if t in ("users", "restaurants", "menus", "families"):   # 기준 자료는 지우지 않고 칸만 비운다
                conn.execute(f'UPDATE "{t}" SET "{col}" = NULL WHERE "{col}" IN ({_in(ids)})', ids)
                continue
            if "id" in _cols(conn, t):
                child = [r[0] for r in conn.execute(f'SELECT id FROM "{t}" WHERE "{col}" IN ({_in(ids)})', ids)]
                _delete_cascade(conn, t, child, counts, seen)
            else:
                n = conn.execute(f'DELETE FROM "{t}" WHERE "{col}" IN ({_in(ids)})', ids).rowcount
                if n:
                    counts[t] = counts.get(t, 0) + n
    n = conn.execute(f'DELETE FROM "{table}" WHERE id IN ({_in(ids)})', ids).rowcount
    if n:
        counts[table] = counts.get(table, 0) + n


def _delete_where(conn, table: str, where: str, params, counts: dict, seen: set) -> None:
    if table not in _tables(conn):
        return
    ids = [r[0] for r in conn.execute(f'SELECT id FROM "{table}" WHERE {where}', params)]
    _delete_cascade(conn, table, ids, counts, seen)


def reset(conn, st: Settings, actor: Actor, confirm) -> dict:
    if not st.demo_seed:
        raise errors.not_found("데모 모드가 아니에요")
    if confirm is not True:
        raise errors.bad_request("confirm_required", "정말 초기화할지 confirm: true 로 확인해 주세요")
    from .. import seed
    counts: dict = {}
    seen: set = set()
    with tx(conn):
        demo = [r[0] for r in conn.execute("SELECT id FROM users WHERE is_demo = 1")]
        if demo:
            q = _in(demo)
            # 1) 데모 계정의 주문(먹을 사람·넣은 사람·결제 책임자)과 거기 달린 결제·환불·승인·예약·배달 등
            order_ids = [r[0] for r in conn.execute(
                f"SELECT id FROM orders WHERE user_id IN ({q}) OR placed_by_user_id IN ({q}) OR payer_user_id IN ({q})", demo * 3)]
            if order_ids:
                oq = _in(order_ids)
                for t in _tables(conn):                                  # 외래 키 없는 order_id 칸
                    if t in _SKIP_TABLES or t == "orders" or "order_id" not in _cols(conn, t):
                        continue
                    if any(fk[3] == "order_id" for fk in conn.execute(f'PRAGMA foreign_key_list("{t}")')):
                        continue
                    if t in _ORDER_REF_NULLIFY:
                        conn.execute(f'UPDATE "{t}" SET order_id = NULL WHERE order_id IN ({oq})', order_ids)
                    else:
                        n = conn.execute(f'DELETE FROM "{t}" WHERE order_id IN ({oq})', order_ids).rowcount
                        if n:
                            counts[t] = counts.get(t, 0) + n
                _delete_cascade(conn, "orders", order_ids, counts, seen)
            # 2) 데모 계정의 활동 기록
            for table, col in (("events", "recipient_user_id"), ("carts", "user_id"), ("carts", "for_user_id"), ("help_requests", "user_id"),
                               ("inquiries", "user_id"), ("reviews", "user_id"), ("order_failures", "user_id"),
                               ("order_failures", "placed_by_user_id"), ("recommendation_logs", "user_id"),
                               ("recommendation_feedback", "user_id"), ("action_confirmations", "user_id"), ("privacy_requests", "user_id"),
                               ("profile_items", "user_id"), ("approval_requests", "requester_user_id")):
                _delete_where(conn, table, f'"{col}" IN ({q})', demo, counts, seen)
            for table, col in (("favorites", "user_id"), ("ui_settings", "user_id"), ("api_idempotency", "user_id"),
                               ("profile_item_history", "user_id"), ("limit_allowed_restaurants", "member_user_id"),
                               ("limit_allowed_menus", "member_user_id"), ("spending_limits", "member_user_id")):
                n = conn.execute(f'DELETE FROM "{table}" WHERE "{col}" IN ({q})', demo).rowcount
                if n:
                    counts[table] = counts.get(table, 0) + n
            from . import ui_settings                                    # 화면 설정은 기본값 줄로 다시 둔다(줄이 없으면 바꾸기가 안 된다)
            for u in conn.execute(f"SELECT id, role, child_age_band FROM users WHERE id IN ({q})", demo).fetchall():
                ui_settings.ensure_row(conn, u["id"], u["role"], u["child_age_band"])
            conn.execute(f"UPDATE user_coupons SET status = 'available', used_at = NULL, order_id = NULL WHERE user_id IN ({q})", demo)
            # 3) 계정·가족 연결을 처음 상태로(정지 풀기, 데모 구성원 연결 되살리기)
            conn.execute(f"UPDATE users SET status = 'active' WHERE id IN ({q}) AND status = 'suspended'", demo)
            conn.execute(f"UPDATE user_suspensions SET restored_at = ?, restore_reason = '데모 초기화' WHERE restored_at IS NULL AND user_id IN ({q})",
                         [clock.now_iso()] + demo)
            for m in conn.execute(f"SELECT id, user_id FROM family_members WHERE user_id IN ({q}) AND status <> 'active'", demo).fetchall():
                other = conn.execute("SELECT 1 FROM family_members WHERE user_id = ? AND id <> ? AND status <> 'unlinked'", (m["user_id"], m["id"])).fetchone()
                if not other:
                    conn.execute("UPDATE family_members SET status = 'active', unlinked_at = NULL, unlinked_by_user_id = NULL WHERE id = ?", (m["id"],))
        # 4) 데모 가게: 영업 상태·품절을 처음대로. 데모 가게로 온 알림 중 지워진 주문 것은 위에서 지워졌다
        conn.execute("UPDATE restaurants SET open_state = 'auto' WHERE status = 'demo'")
        conn.execute("UPDATE menus SET sold_out = 0 WHERE restaurant_id IN (SELECT id FROM restaurants WHERE status = 'demo')")
        # 5) 시드를 다시(없어진 것만 다시 만든다 — 시드 함수는 여러 번 돌려도 같다)
        out = seed.seed_demo(conn, st)
        audit.audit(conn, "admin.demo.reset", actor_user_id=actor.user_id, target_type="demo", target_id="all",
                    detail={"deleted": counts})
    return {"ok": True, "deleted": counts, "demo_users": len(out["demo"]) if out.get("demo") else 0}
