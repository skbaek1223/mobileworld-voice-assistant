"""감사 기록·접근 기록·오류 기록과 로그 가리기(PR-34, PR-35)."""
from __future__ import annotations

import json
import logging
import re
import traceback

from . import clock

# 기록에 원문을 남기지 않는 칸 이름(부분 일치)
SENSITIVE_PARTS = ("password", "token", "secret", "cookie", "authorization", "address", "phone",
                   "allerg", "health", "card", "cvc")
SENSITIVE_EXACT = ("code", "invite_code", "memo", "note", "body", "value", "detail", "conditions")


def _is_sensitive_key(k) -> bool:
    k = str(k).lower()
    return k in SENSITIVE_EXACT or any(w in k for w in SENSITIVE_PARTS)
_PATTERNS = [
    (re.compile(r"(bm_sid[a-z_]*=)[^;\s]+", re.I), r"\1***"),
    (re.compile(r"((?:password|passwd|token|secret|code|authorization)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,&}]+", re.I), r"\1***"),
    (re.compile(r"\b(?:test|live)_(?:sk|ck|gsk|gck)_[A-Za-z0-9]+"), "***"),
    (re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{1,4}\b"), "****"),      # 카드번호처럼 보이는 숫자
    (re.compile(r"\b01\d[- ]?\d{3,4}[- ]?\d{4}\b"), "***-****-****"),          # 휴대전화
    (re.compile(r"(?<!\d)\d{8}(?!\d)"), "********"),                           # 초대 번호처럼 보이는 8자리
]


def mask_text(s: str) -> str:
    for pat, rep in _PATTERNS:
        s = pat.sub(rep, s)
    return s


def mask_detail(d):
    """감사 기록에 넣기 전에 민감한 칸을 가린다."""
    if isinstance(d, dict):
        return {k: ("***" if _is_sensitive_key(k) else mask_detail(v)) for k, v in d.items()}
    if isinstance(d, (list, tuple)):
        return [mask_detail(x) for x in d]
    if isinstance(d, str):
        return mask_text(d)
    return d


class MaskingFilter(logging.Filter):
    """로그 줄에서 토큰·비밀번호·번호처럼 보이는 글자를 가린다."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            record.msg, record.args = mask_text(msg), ()
        except Exception:        # 로그 때문에 요청이 죽으면 안 된다
            pass
        return True


def audit(conn, action: str, *, actor_user_id=None, actor_type="user", target_type=None, target_id=None,
          detail: dict | None = None, ip_key: str | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log(actor_user_id, actor_type, action, target_type, target_id, detail_json, ip_key, created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (actor_user_id, actor_type, action, target_type, None if target_id is None else str(target_id),
         json.dumps(mask_detail(detail or {}), ensure_ascii=False), ip_key, clock.now_iso()))


def log_access(conn, *, actor_user_id: int, actor_role: str, subject_user_id: int, scope: str,
               action: str = "view", resource: str = "", via: str = "app") -> None:
    """다른 사람의 정보를 보거나 바꿀 때 한 줄. 본인이 자기 정보를 볼 때는 남기지 않는다."""
    if actor_user_id == subject_user_id:
        return
    conn.execute(
        "INSERT INTO access_log(actor_user_id, actor_role, subject_user_id, scope, action, resource, via, created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (actor_user_id, actor_role, subject_user_id, scope, action, resource, via, clock.now_iso()))


def record_error(app, request_id: str, method: str, path: str, status: int, exc: BaseException) -> None:
    """예상 못 한 오류를 error_log 표와 파일 로그에 남긴다. 메시지는 가린다."""
    msg = mask_text("".join(traceback.format_exception_only(type(exc), exc)).strip())[:500]
    logging.getLogger("bapmajung.error").error("rid=%s %s", request_id, mask_text(traceback.format_exc())[-4000:])
    try:
        from . import db
        conn = db.connect(app.state.settings.db_path)
        try:
            conn.execute("INSERT INTO error_log(request_id, method, path, status, error_type, message, created_at) VALUES (?,?,?,?,?,?,?)",
                         (request_id, method, path, status, type(exc).__name__, msg, clock.now_iso()))
        finally:
            conn.close()
    except Exception:
        pass
