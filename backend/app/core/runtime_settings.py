"""운영 설정: 운영자가 바꿀 수 있는 값(app_settings 표). 줄이 없으면 아래 기본값을 쓴다.

기본값은 결정 기록 D16~D26 을 따른다. 값을 코드 여기저기에 박지 말고 `runtime_settings.get(conn, "이름")` 으로 읽는다.
"""
from __future__ import annotations

import json

from . import clock, errors

DEFAULTS = {
    "candidate_public": True,              # D26: 제휴 전(candidate) 음식점을 공개 화면에 보인다("입점 준비 중", 주문 불가, 메뉴마다 출처 표시)
    "merchant_accept_timeout_min": 5,      # D22: 음식점이 이 시간 안에 접수하지 않으면 자동 취소·환불
    "approval_ttl_min": 15,                # D18: 보호자 승인 유효 시간
    "payment_ttl_min": 15,                 # D18: 결제 대기 유효 시간
    "week_start": 0,                       # D18: 주 시작(0 = 월요일 0시, 한국 시간)
    "cancel_after_accept": "request",      # D16: 접수 뒤 주문한 쪽의 취소 = 'request'(취소 요청 → 음식점·운영자 승인) | 'none'
    "refund_restores_order_day": True,     # D18: 환불은 주문한 날의 한도를 되살린다
}
_TYPES = {"candidate_public": bool, "merchant_accept_timeout_min": int, "approval_ttl_min": int, "payment_ttl_min": int,
          "week_start": int, "cancel_after_accept": str, "refund_restores_order_day": bool}
_RANGES = {"merchant_accept_timeout_min": (1, 60), "approval_ttl_min": (1, 24 * 60), "payment_ttl_min": (1, 60), "week_start": (0, 6)}
_CHOICES = {"cancel_after_accept": ("request", "none")}


def get(conn, key: str):
    if key not in DEFAULTS:
        raise KeyError(key)
    r = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
    return json.loads(r[0]) if r else DEFAULTS[key]


def all_(conn) -> dict:
    out = dict(DEFAULTS)
    for r in conn.execute("SELECT key, value_json FROM app_settings"):
        if r[0] in out:
            out[r[0]] = json.loads(r[1])
    return out


def set_(conn, key: str, value, by_user_id: int | None) -> None:
    """쓰기 트랜잭션 안에서 부른다. 모르는 이름·틀린 값은 400."""
    if key not in DEFAULTS:
        raise errors.bad_request("invalid_setting", "없는 설정이에요", fields={key: "없는 설정이에요"})
    t = _TYPES[key]
    ok = isinstance(value, t) and not (t is int and isinstance(value, bool))
    if ok and key in _RANGES:
        ok = _RANGES[key][0] <= value <= _RANGES[key][1]
    if ok and key in _CHOICES:
        ok = value in _CHOICES[key]
    if not ok:
        raise errors.bad_request("invalid_setting", "설정 값을 다시 확인해 주세요", fields={key: "넣을 수 없는 값이에요"})
    conn.execute(
        """INSERT INTO app_settings(key, value_json, updated_at, updated_by_user_id) VALUES (?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at,
             updated_by_user_id = excluded.updated_by_user_id""", (key, json.dumps(value), clock.now_iso(), by_user_id))
