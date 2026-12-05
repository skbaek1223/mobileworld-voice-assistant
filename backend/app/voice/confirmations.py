"""두 단계 확인 번호(준비 → 사용자의 "네" → 실행). 계약 3.3 의 모양을 따른다.

    prepare(conn, user_id, kind, payload, state_hash, via="voice") -> token
    consume(conn, user_id, token, kind, *, state_hash=None) -> payload

- 계약상 구현 위치는 `app/services/confirmations.py`(backend-engineer)인데 이번 개발 지시서 어디에도 그 파일이 없다.
  그 파일이 생기면 그것을 쓰고(아래 `_shared()`), 없으면 같은 표(`action_confirmations`)를 쓰는 이 구현을 쓴다(change_requests 에 적음).
- 번호 원문은 저장하지 않는다(해시만). LLM 에게도 보여 주지 않는다 — 세션 객체만 들고 있다.
- 한 번만(used_at), 짧게(기본 120초), 사용자·종류에 묶인다. 준비 때의 상태 해시와 실행 때의 상태가 다르면 거절한다.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import secrets
from datetime import timedelta

from ..core import clock, errors
from ..core.db import tx

DEFAULT_TTL_SEC = 120
KINDS = ("order", "cancel", "settings_change", "approval_response", "profile_change")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def state_hash(obj) -> str:
    """상태(장바구니·설정 등)를 비교용 해시로."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _shared():
    name = __package__.rsplit(".", 1)[0] + ".services.confirmations"
    try:
        mod = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name != name:
            raise
        return None
    return mod if hasattr(mod, "prepare") and hasattr(mod, "consume") else None


def invalid(message: str = "확인 시간이 지났거나 이미 처리했어요. 처음부터 다시 말씀해 주세요"):
    return errors.ApiError(409, "confirmation_invalid", message)


def prepare(conn, user_id: int, kind: str, payload: dict, state_hash: str, via: str = "voice",
            ttl_sec: int = DEFAULT_TTL_SEC) -> str:
    if kind not in KINDS:
        raise ValueError("모르는 확인 종류: " + kind)
    shared = _shared()
    if shared:
        return shared.prepare(conn, user_id, kind, payload, state_hash, via)
    token = secrets.token_urlsafe(24)
    now = clock.now()
    with tx(conn):
        conn.execute(
            """INSERT INTO action_confirmations(token_hash, user_id, kind, payload_json, state_hash, via, expires_at, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (_hash(token), user_id, kind, json.dumps(payload, ensure_ascii=False), state_hash, via,
             clock.iso(now + timedelta(seconds=ttl_sec)), clock.iso(now)))
    return token


def consume(conn, user_id: int, token: str | None, kind: str, *, state_hash: str | None = None) -> dict:
    """확인 번호를 한 번 쓰고 준비 때의 내용을 돌려준다. 틀림·만료·이미 씀·다른 사용자·다른 종류는 모두 409 confirmation_invalid,
    상태가 바뀌었으면 409 confirmation_stale(번호는 쓴 것으로 처리 — 다시 준비해야 한다)."""
    if not token:
        raise invalid()
    shared = _shared()
    if shared:
        payload = shared.consume(conn, user_id, token, kind)
        return payload
    now_s = clock.now_iso()
    with tx(conn):
        r = conn.execute("SELECT * FROM action_confirmations WHERE token_hash = ?", (_hash(token),)).fetchone()
        if not r or r["user_id"] != user_id or r["kind"] != kind or r["used_at"] or now_s >= r["expires_at"]:
            raise invalid()
        cur = conn.execute("UPDATE action_confirmations SET used_at = ? WHERE id = ? AND used_at IS NULL", (now_s, r["id"]))
        if cur.rowcount != 1:
            raise invalid()
        stored_state = r["state_hash"]
        payload = json.loads(r["payload_json"])
    if state_hash is not None and state_hash != stored_state:
        raise errors.ApiError(409, "confirmation_stale", "그 사이에 내용이 바뀌었어요. 다시 말씀해 주세요")
    return payload
