"""배달 상태·테스트 배달 어댑터 처리 (소유: delivery-integration-engineer, T026 / API 계약 15절).

흐름(배달 주문만): 조리 완료(주문 ready) → 배달 요청(requested) → 배차(assigned) → 픽업(picked_up, 주문 delivering) → 도착(delivered, 주문 delivered)
- 가게·운영자가 버튼으로 넘기거나(`advance`), demo 가게에서 "데모 자동 진행" 스위치가 켜져 있으면 주기 작업이 넘긴다(`run_demo_auto`).
- 주문 상태는 `order_status.transition` 으로만 바꾼다(손으로 넘기면 actor_type="delivery_adapter", 자동 진행은 "demo_auto").
- 배달 요청 실패(연결 오류·배달 불가 지역)·배달 실패: 주문은 ready 에 머물고 운영자(admin.alert)·가게에 알린다. 운영자가 취소하면 환불(주문 쪽 일).
- 실제 배달대행사와 연결되지 않는다. 응답마다 is_test·notice 를 붙여 "테스트 배달"이라고 밝힌다.
- 테스트 어댑터는 같은 프로세스 안의 코드라 트랜잭션 안에서 부른다. 실제 외부 어댑터를 붙일 때는 호출을 트랜잭션 밖으로 빼야 한다.

다른 도메인이 부를 수 있는 함수
  delivery_for_order(conn, order_id) -> Delivery | None      주문 응답의 `delivery` 칸
  request_delivery(conn, order_id, *, actor_type, actor_user_id=None)   조리 완료 뒤 테스트 배달 요청(가게 화면이 ready 로 바꾼 직후 불러도 된다)
  on_order_canceled(conn, order_id)                           주문이 취소된 트랜잭션 안에서(진행 중 테스트 배달 취소). 안 불러도 주기 작업이 정리한다
"""
from __future__ import annotations

import json

from ..core import access, audit, clock, errors, events, jobs
from ..core.db import tx
from ..domain import order_state as S
from . import order_status
from .delivery_adapters import NOTICE, AdapterError, get as get_adapter

ACTIVE = ("requested", "assigned", "picked_up")
STATUS_LABELS = {
    "requested": "배달 요청함(테스트)", "assigned": "배달원 배정됨(테스트)", "picked_up": "음식을 가지고 출발(테스트)",
    "delivered": "도착(테스트)", "failed": "배달 요청이 안 됐어요", "canceled": "배달 취소됨",
}
FAIL_LABELS = {
    "connection_error": "배달 어댑터에 연결하지 못했어요",
    "out_of_service_area": "배달할 수 없는 지역이에요(서비스 준비 지역)",
    "courier_failed": "배달하지 못했다고 표시됐어요",
}
ADAPTER_LABELS = {"test": "테스트 배달 어댑터", "restaurant_self": "가게 직접 배달"}
MANUAL_TARGETS = ("requested", "assigned", "picked_up", "delivered", "failed")


# ------------------------------------------------------------------ 읽기·모양
def _row(conn, order_id: int):
    return conn.execute("SELECT * FROM deliveries WHERE order_id = ?", (order_id,)).fetchone()


def view(d) -> dict | None:
    if d is None:
        return None
    return {"adapter": d["adapter"], "adapter_label": ADAPTER_LABELS.get(d["adapter"], d["adapter"]), "is_test": bool(d["is_test"]),
            "status": d["status"], "status_label": STATUS_LABELS[d["status"]], "eta_at": d["eta_at"],
            "fail_reason": d["fail_reason"], "fail_reason_label": FAIL_LABELS.get(d["fail_reason"]) if d["fail_reason"] else None,
            "external_ref": d["external_ref"], "attempts": d["attempts"], "created_at": d["created_at"], "updated_at": d["updated_at"],
            "notice": NOTICE if d["is_test"] else None}


def delivery_for_order(conn, order_id: int) -> dict | None:
    """주문 응답(Order.delivery)용. 배달 줄이 없으면 None."""
    return view(_row(conn, order_id))


def order_brief(conn, o) -> dict:
    """advance 응답의 order: 주문 모양(Order)의 상태 관련 칸만. 전체 주문 모양은 주문 API 가 준다."""
    o = order_status.get_order(conn, o["id"])
    r = conn.execute("SELECT id, name, status FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
    return {"id": o["public_id"], "status": o["status"], "status_label": S.STATUS_LABELS[o["status"]], "status_desc": S.STATUS_DESC[o["status"]],
            "timeline_step": S.TIMELINE_STEP.get(o["status"]), "is_active": S.is_active(o["status"]), "is_test": True,
            "fulfillment": o["fulfillment"], "restaurant": {"id": r["id"], "name": r["name"], "is_demo": r["status"] == "demo"},
            "delivery": delivery_for_order(conn, o["id"]), "history": order_status.history(conn, o["id"]), "updated_at": o["updated_at"]}


# ------------------------------------------------------------------ 기록·알림
def _log_call(conn, adapter: str, op: str, order_id: int | None, request: dict, response: dict | None, error: str | None) -> None:
    conn.execute("INSERT INTO delivery_adapter_calls(adapter, op, order_id, request_json, response_json, ok, error, created_at) VALUES (?,?,?,?,?,?,?,?)",
                 (adapter, op, order_id, json.dumps(request, ensure_ascii=False),
                  None if response is None else json.dumps(response, ensure_ascii=False), 0 if error else 1, error, clock.now_iso()))


def _call(conn, adapter_id: str, op: str, o, fn, request: dict) -> dict:
    """어댑터 호출 한 번 = delivery_adapter_calls 한 줄. 연결 오류면 ok=0 + admin.alert 후 AdapterError 를 다시 던진다."""
    try:
        res = fn()
    except AdapterError as e:
        _log_call(conn, adapter_id, op, o["id"], request, None, f"{e.kind}: {e.message}")
        if e.kind == "connection_error":
            _alert(conn, o, "adapter_error", e.kind)
        raise
    _log_call(conn, adapter_id, op, o["id"], request, res, None)
    return res


def _alert(conn, o, kind: str, reason: str) -> None:
    """운영자(admin.alert)와 가게에 알린다. 개인정보(주소 등)는 넣지 않는다."""
    body = f"주문 {o['public_id']}: {FAIL_LABELS.get(reason, reason)}. 주문은 '조리 완료'에 머물러 있어요(테스트 배달)."
    events.emit(conn, "admin.alert", to_admins=True, order_id=o["id"], notify=True,
                payload={"kind": kind, "ref": o["public_id"], "reason": reason, "is_test": True},
                title="배달 문제(테스트 배달)", body=body)
    events.emit(conn, "delivery.updated", restaurant_id=o["restaurant_id"], order_id=o["id"], notify=True,
                payload={"order_id": o["public_id"], "status": "failed", "reason": reason, "is_test": True},
                title="배달 요청이 안 됐어요(테스트)", body=body)


def _emit_update(conn, o, status: str) -> None:
    aud = events.order_audience(conn, o["id"])
    events.emit(conn, "delivery.updated", user_ids=aud["user_ids"], restaurant_id=aud["restaurant_id"], order_id=o["id"],
                payload={"order_id": o["public_id"], "status": status, "is_test": True})


def _set_status(conn, d, status: str, *, fail_reason: str | None = None) -> None:
    conn.execute("UPDATE deliveries SET status = ?, fail_reason = ?, updated_at = ? WHERE id = ?",
                 (status, fail_reason, clock.now_iso(), d["id"]))


# ------------------------------------------------------------------ 단계 처리(트랜잭션 안에서 부른다)
def _require_delivery_order(o) -> None:
    if o["fulfillment"] != "delivery":
        raise errors.conflict("not_delivery_order", "포장 주문이라 배달이 없어요")


def request_delivery(conn, order_id: int, *, actor_type: str, actor_user_id: int | None = None) -> dict:
    """조리 완료(ready)된 배달 주문에 테스트 배달을 요청한다. 주문 상태는 바꾸지 않는다.
    실패(연결 오류·배달 불가 지역)해도 실패 기록·알림은 남기고 AdapterError 를 던진다. 스스로 트랜잭션을 열었으면
    실패 기록을 커밋한 뒤 던지고, 부른 쪽 트랜잭션 안이면 커밋은 부른 쪽이 한다."""
    failure: AdapterError | None = None
    with tx(conn):
        try:
            result = _request(conn, order_id, actor_type=actor_type, actor_user_id=actor_user_id)
        except AdapterError as e:
            failure = e
    if failure is not None:
        raise failure
    return result


def _request(conn, order_id: int, *, actor_type: str, actor_user_id: int | None) -> dict:
    o = order_status.get_order(conn, order_id)
    if not o:
        raise errors.not_found("주문을 찾을 수 없어요")
    _require_delivery_order(o)
    if o["status"] != "ready":
        raise errors.conflict("invalid_transition", "조리가 끝난 뒤에 배달을 요청할 수 있어요")
    d = _row(conn, order_id)
    if d is not None and (d["adapter"] != "test" or d["status"] != "failed"):
        raise errors.conflict("invalid_transition", "이미 배달을 요청했어요")
    ad = get_adapter("test")
    addr = conn.execute("SELECT service_area_id FROM addresses WHERE id = ?", (o["address_id"],)).fetchone() if o["address_id"] else None
    # 주소가 연결되지 않은 주문(옛 자료·테스트)은 지역을 판단할 수 없어 막지 않는다. 주소가 있으면 서비스 지역 안이어야 한다.
    in_area = True if o["address_id"] is None else bool(addr and addr["service_area_id"])
    now = clock.now_iso()
    try:
        res = _call(conn, "test", "request", o, lambda: ad.request({"order_id": o["public_id"], "in_service_area": in_area}),
                    {"order_id": o["public_id"], "actor_type": actor_type})
    except AdapterError as e:
        if d is None:
            conn.execute("INSERT INTO deliveries(order_id, adapter, is_test, status, fail_reason, created_at, updated_at) VALUES (?, 'test', 1, 'failed', ?, ?, ?)",
                         (order_id, e.kind, now, now))
        else:
            conn.execute("UPDATE deliveries SET fail_reason = ?, attempts = attempts + 1, updated_at = ? WHERE id = ?", (e.kind, now, d["id"]))
        if e.kind != "connection_error":          # 연결 오류는 _call 이 이미 알렸다
            _alert(conn, o, "delivery_failed", e.kind)
        _emit_update(conn, o, "failed")
        raise
    if d is None:
        conn.execute("INSERT INTO deliveries(order_id, adapter, is_test, external_ref, status, created_at, updated_at) VALUES (?, 'test', 1, ?, 'requested', ?, ?)",
                     (order_id, res["external_ref"], now, now))
    else:
        conn.execute("UPDATE deliveries SET status = 'requested', external_ref = ?, fail_reason = NULL, attempts = attempts + 1, updated_at = ? WHERE id = ?",
                     (res["external_ref"], now, d["id"]))
    _emit_update(conn, o, "requested")
    return view(_row(conn, order_id))


def _advance_adapter(conn, o, d, to: str, actor_type: str) -> None:
    ad = get_adapter("test")
    _call(conn, "test", "advance", o, lambda: ad.advance(dict(d), to),
          {"order_id": o["public_id"], "from": d["status"], "to": to, "actor_type": actor_type})


def _step(conn, o, to: str, *, actor_type: str, actor_user_id: int | None) -> None:
    """테스트 배달을 한 단계 넘긴다(필요하면 주문 상태도). 트랜잭션 안에서 부른다."""
    _require_delivery_order(o)
    d = _row(conn, o["id"])
    if d is not None and d["adapter"] != "test":
        raise errors.conflict("invalid_transition", "가게 직접 배달 주문이에요. 테스트 배달 어댑터로 넘길 수 없어요")
    cur = d["status"] if d else None

    if to in ("requested", "assigned") and cur in (None, "failed"):
        request_delivery(conn, o["id"], actor_type=actor_type, actor_user_id=actor_user_id)
        if to == "requested":
            return
        d, cur = _row(conn, o["id"]), "requested"
    elif to == "requested":
        raise errors.conflict("invalid_transition", "이미 배달을 요청했어요")

    allowed = {"requested": ("assigned", "failed"), "assigned": ("picked_up", "failed"), "picked_up": ("delivered", "failed")}
    if to not in allowed.get(cur, ()):
        raise errors.conflict("invalid_transition", "지금 배달 상태에서는 그렇게 바꿀 수 없어요")
    need_order = {"assigned": "ready", "picked_up": "ready", "delivered": "delivering"}.get(to)
    if need_order and o["status"] != need_order:
        raise errors.conflict("invalid_transition", "주문 상태가 맞지 않아요. 화면을 새로 고쳐 주세요")

    _advance_adapter(conn, o, d, to, actor_type)
    if to == "failed":
        _set_status(conn, d, "failed", fail_reason="courier_failed")
        _alert(conn, o, "delivery_failed", "courier_failed")
    else:
        _set_status(conn, d, to)
        order_to = {"picked_up": "delivering", "delivered": "delivered"}.get(to)
        if order_to:
            order_status.transition(conn, o["id"], order_to, actor_type=actor_type, actor_user_id=actor_user_id,
                                    expect_from=need_order, note="테스트 배달")
    _emit_update(conn, o, to)


# ------------------------------------------------------------------ API 처리
def _order_for_viewer(conn, actor, public_id: str):
    o = order_status.get_order_by_public_id(conn, public_id)
    if not o:
        raise errors.not_found("주문을 찾을 수 없어요")
    if actor.role == "admin":
        return o
    if actor.role == "merchant":
        staff = conn.execute("SELECT 1 FROM restaurant_staff WHERE restaurant_id = ? AND user_id = ?", (o["restaurant_id"], actor.user_id)).fetchone()
        seen_by_store = o["status"] in S.PAID_STATES or (o["status"] in ("canceled", "store_rejected") and o["refund_pending"])
        if not staff or not seen_by_store:
            raise errors.not_found("주문을 찾을 수 없어요")
        return o
    if actor.user_id == o["user_id"]:
        return o
    # 보호자가 구성원 주문을 보면 접근 기록을 남긴다(연결이 active 일 때). 연결이 끝났어도 자기가 넣었거나 결제한 주문은 본다.
    if actor.user_id in (o["placed_by_user_id"], o["payer_user_id"]) and not access.can_view(conn, actor, o["user_id"]):
        return o
    access.require_view(conn, actor, o["user_id"], "orders", resource=f"delivery:{public_id}")
    return o


def get_for_actor(conn, actor, public_id: str) -> dict:
    with tx(conn):                     # require_view 가 접근 기록을 남긴다
        o = _order_for_viewer(conn, actor, public_id)
        return {"delivery": delivery_for_order(conn, o["id"]), "notice": NOTICE}


def list_adapters() -> dict:
    ad = get_adapter("test")
    return {"adapters": [{"id": ad.id, "label": ad.label, "is_test": True, "available": ad.available()}]}


def advance(conn, actor, public_id: str, to: str) -> dict:
    """가게(자기 가게)·운영자가 테스트 배달 단계를 손으로 넘긴다. 어댑터 오류는 기록을 커밋한 뒤 오류로 답한다."""
    if to not in MANUAL_TARGETS:
        raise errors.bad_request(fields={"to": "requested, assigned, picked_up, delivered, failed 가운데 하나예요"})
    failure: AdapterError | None = None
    with tx(conn):
        o = order_status.get_order_by_public_id(conn, public_id)
        if not o:
            raise errors.not_found("주문을 찾을 수 없어요")
        if actor.role == "merchant":
            staff = conn.execute("SELECT 1 FROM restaurant_staff WHERE restaurant_id = ? AND user_id = ?", (o["restaurant_id"], actor.user_id)).fetchone()
            if not staff or o["status"] not in S.PAID_STATES + ("canceled", "store_rejected"):
                raise errors.not_found("주문을 찾을 수 없어요")
        try:
            _step(conn, o, to, actor_type="delivery_adapter", actor_user_id=actor.user_id)
        except AdapterError as e:
            failure = e
        audit.audit(conn, "delivery.advance", actor_user_id=actor.user_id, target_type="order", target_id=public_id,
                    detail={"to": to, "ok": failure is None, "error": failure.kind if failure else None, "adapter": "test"})
    if failure is not None:
        if failure.kind == "out_of_service_area":
            raise errors.conflict("out_of_service_area", failure.message + ". 주문은 '조리 완료'에 머물러 있어요")
        if failure.kind == "connection_error":
            raise errors.ApiError(503, "delivery_adapter_error", "테스트 배달 어댑터에 연결하지 못했어요. 잠시 뒤 다시 해 주세요(운영자에게 알렸어요)")
        raise errors.conflict("invalid_transition", failure.message)
    return {"delivery": delivery_for_order(conn, o["id"]), "order": order_brief(conn, o)}


def list_calls(conn, *, ok: bool | None, limit: int, before: int | None) -> dict:
    limit = max(1, min(int(limit), 100))
    sql, params = "SELECT c.*, o.public_id FROM delivery_adapter_calls c LEFT JOIN orders o ON o.id = c.order_id WHERE 1=1", []
    if ok is not None:
        sql += " AND c.ok = ?"
        params.append(1 if ok else 0)
    if before is not None:
        sql += " AND c.id < ?"
        params.append(before)
    rows = conn.execute(sql + " ORDER BY c.id DESC LIMIT ?", params + [limit + 1]).fetchall()
    calls = [{"id": r["id"], "adapter": r["adapter"], "op": r["op"], "order_id": r["public_id"], "ok": bool(r["ok"]),
              "error": r["error"], "created_at": r["created_at"], "is_test": r["adapter"] == "test"} for r in rows[:limit]]
    return {"calls": calls, "has_more": len(rows) > limit}


# ------------------------------------------------------------------ 취소 정리
def on_order_canceled(conn, order_id: int) -> None:
    """주문이 취소·거절된 트랜잭션 안에서 부른다: 진행 중인 테스트 배달을 취소한다. 어댑터 오류는 기록만 하고 넘어간다."""
    with tx(conn):
        d = _row(conn, order_id)
        if d is None or d["adapter"] != "test" or d["status"] not in ACTIVE:
            return
        o = order_status.get_order(conn, order_id)
        ad = get_adapter("test")
        try:
            _call(conn, "test", "cancel", o, lambda: ad.cancel(dict(d)), {"order_id": o["public_id"], "from": d["status"]})
        except AdapterError:
            return                           # 다음 정리 작업이 다시 시도한다
        _set_status(conn, d, "canceled")
        _emit_update(conn, o, "canceled")


def sync_canceled(conn) -> int:
    """주기 작업: 주문은 끝났는데(취소·거절) 테스트 배달이 진행 중이면 취소한다. 정리한 건수를 돌려준다."""
    rows = conn.execute(
        f"""SELECT d.order_id FROM deliveries d JOIN orders o ON o.id = d.order_id
            WHERE d.adapter = 'test' AND d.status IN ('requested','assigned','picked_up')
              AND o.status IN ({','.join('?' * len(S.DONE_FAIL))})""", S.DONE_FAIL).fetchall()
    n = 0
    for r in rows:
        on_order_canceled(conn, r["order_id"])
        n += 1
    return n


# ------------------------------------------------------------------ 데모 자동 진행
def _paid_at(conn, o):
    r = conn.execute("SELECT created_at FROM order_status_history WHERE order_id = ? AND to_status = 'paid' ORDER BY id LIMIT 1", (o["id"],)).fetchone()
    return clock.parse(r["created_at"] if r else o["status_changed_at"])


def _demo_one(conn, order_id: int) -> int:
    """demo 가게 주문 하나를 결제 뒤 경과 시간만큼 DEMO_AUTO_PLAN 대로 넘긴다. 넘긴 단계 수를 돌려준다."""
    steps = 0
    with tx(conn):
        o = order_status.get_order(conn, order_id)
        r = conn.execute("SELECT status, demo_auto_progress FROM restaurants WHERE id = ?", (o["restaurant_id"],)).fetchone()
        if r["status"] != "demo" or not r["demo_auto_progress"]:
            return 0
        plan = S.DEMO_AUTO_PLAN[o["fulfillment"]]
        names = [p[0] for p in plan]
        elapsed = (clock.now() - _paid_at(conn, o)).total_seconds()
        while True:
            o = order_status.get_order(conn, order_id)
            if o["status"] == "paid":
                idx = -1
            elif o["status"] in names:
                idx = names.index(o["status"])
            else:
                break
            if idx + 1 >= len(plan) or elapsed < plan[idx + 1][1]:
                break
            nxt = plan[idx + 1][0]
            d = _row(conn, order_id)
            own_delivery = o["fulfillment"] == "delivery" and (d is None or d["adapter"] == "test")
            try:
                if nxt == "delivering" and own_delivery:
                    if d is not None and d["status"] == "failed":
                        break                        # 요청이 실패한 주문은 자동으로 다시 요청하지 않는다(운영자가 처리)
                    if d is None or d["status"] == "requested":
                        _step(conn, o, "assigned", actor_type="demo_auto", actor_user_id=None)
                        o = order_status.get_order(conn, order_id)
                    _step(conn, o, "picked_up", actor_type="demo_auto", actor_user_id=None)
                elif nxt == "delivered" and own_delivery:
                    _step(conn, o, "delivered", actor_type="demo_auto", actor_user_id=None)
                else:
                    order_status.transition(conn, order_id, nxt, actor_type="demo_auto", expect_from=o["status"], note="데모 자동 진행")
                    if nxt == "ready" and own_delivery:
                        _step(conn, order_status.get_order(conn, order_id), "assigned", actor_type="demo_auto", actor_user_id=None)
            except AdapterError:
                break                                # 실패 기록·알림은 남았다. 주문은 ready 에 머문다
            steps += 1
    return steps


def run_demo_auto(conn) -> int:
    """주기 작업: demo 가게(데모 자동 진행 켜짐)의 진행 중 주문을 넘긴다. 다른 가게는 시간으로 넘어가지 않는다."""
    rows = conn.execute(
        """SELECT o.id FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
           WHERE r.status = 'demo' AND r.demo_auto_progress = 1
             AND o.status IN ('paid','accepted','cooking','ready','delivering') ORDER BY o.id""").fetchall()
    total = 0
    for r in rows:
        try:
            total += _demo_one(conn, r["id"])
        except errors.ApiError:
            continue                                 # 그 사이 다른 요청이 상태를 바꿨다 — 다음 차례에 다시 본다
    return total


jobs.register("delivery.demo_auto", 2, run_demo_auto)
jobs.register("delivery.sync_canceled", 10, sync_canceled)
