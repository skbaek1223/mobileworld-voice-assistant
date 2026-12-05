"""우리 API 의 멱등키(Idempotency-Key 헤더). 주문 만들기·결제·취소·환불이 쓴다(docs/04_payment_design.md 8-2).

쓰는 법(쓰기 트랜잭션 안에서):
    saved = idempotency.begin(conn, actor.user_id, "orders.create", key, body_dict)
    if saved: return JSONResponse(saved.body, status_code=saved.status)
    ... 실제 처리 ...
    idempotency.finish(conn, actor.user_id, "orders.create", key, 201, body)
같은 키 + 같은 내용 → 저장해 둔 응답 / 같은 키 + 다른 내용 → 422 / 처리 중 → 409.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from . import clock, errors

MAX_KEY_LEN = 200


@dataclass
class Saved:
    status: int
    body: dict


def request_hash(body) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def check_key(key: str | None) -> str:
    if not key or not key.strip():
        raise errors.bad_request("idempotency_key_required", "같은 요청이 두 번 처리되지 않도록 Idempotency-Key 가 필요해요")
    key = key.strip()
    if len(key) > MAX_KEY_LEN:
        raise errors.bad_request("idempotency_key_invalid", "Idempotency-Key 가 너무 길어요")
    return key


def begin(conn, user_id: int, endpoint: str, key: str, body) -> Saved | None:
    key = check_key(key)
    h = request_hash(body)
    r = conn.execute("SELECT request_hash, state, response_status, response_body FROM api_idempotency"
                     " WHERE user_id = ? AND endpoint = ? AND idem_key = ?", (user_id, endpoint, key)).fetchone()
    if r is None:
        conn.execute("INSERT INTO api_idempotency(user_id, endpoint, idem_key, request_hash, state, created_at) VALUES (?,?,?,?,'in_progress',?)",
                     (user_id, endpoint, key, h, clock.now_iso()))
        return None
    if r["request_hash"] != h:
        raise errors.ApiError(422, "idempotency_key_reused", "같은 키로 다른 내용을 보냈어요. 새 요청은 새 키로 보내 주세요")
    if r["state"] != "done":
        raise errors.conflict("idempotency_in_progress", "같은 요청을 처리하고 있어요. 잠시 뒤에 확인해 주세요")
    return Saved(r["response_status"], json.loads(r["response_body"]))


def finish(conn, user_id: int, endpoint: str, key: str, status: int, body: dict) -> None:
    conn.execute("UPDATE api_idempotency SET state = 'done', response_status = ?, response_body = ?"
                 " WHERE user_id = ? AND endpoint = ? AND idem_key = ?",
                 (status, json.dumps(body, ensure_ascii=False), user_id, endpoint, key.strip()))
