"""시도 제한(로그인, 초대 번호). auth_attempts 표의 실패 횟수를 센다.

미는 창(window) 방식: 지난 N분 안의 실패가 한도 이상이면 막고, 가장 오래된 실패가 창을 벗어날 때 풀린다.
같은 (subject, ip) 로 성공하면 그 열쇠의 실패는 더 세지 않는다.
"""
from __future__ import annotations

from datetime import timedelta

from . import clock


def retry_after(conn, kind: str, *, window_min: int, max_fail: int, subject: str | None = None, ip_key: str | None = None) -> int:
    """막혀 있으면 풀릴 때까지 남은 초, 아니면 0. subject·ip_key 중 준 것만 조건으로 쓴다(둘 다 None 이면 전체)."""
    now = clock.now()
    since = clock.iso(now - timedelta(minutes=window_min))
    where, params = ["kind = ?", "at > ?"], [kind, since]
    if subject is not None:
        where.append("subject = ?")
        params.append(subject)
    if ip_key is not None:
        where.append("ip_key = ?")
        params.append(ip_key)
    w = " AND ".join(where)
    last_ok = conn.execute(f"SELECT max(at) FROM auth_attempts WHERE {w} AND success = 1", params).fetchone()[0]
    if last_ok and subject is not None and ip_key is not None:
        w += " AND at > ?"
        params.append(last_ok)
    rows = conn.execute(f"SELECT at FROM auth_attempts WHERE {w} AND success = 0 ORDER BY at DESC LIMIT ?",
                        params + [max_fail]).fetchall()
    if len(rows) < max_fail:
        return 0
    oldest = clock.parse(rows[-1][0])
    left = (oldest + timedelta(minutes=window_min) - now).total_seconds()
    return max(1, int(left) + 1)


def record(conn, kind: str, *, subject: str = "", ip_key: str, success: bool) -> None:
    conn.execute("INSERT INTO auth_attempts(kind, subject, ip_key, success, at) VALUES (?,?,?,?,?)",
                 (kind, subject, ip_key, 1 if success else 0, clock.now_iso()))


def prune(conn, keep_hours: int = 48) -> int:
    cur = conn.execute("DELETE FROM auth_attempts WHERE at < ?", (clock.iso(clock.now() - timedelta(hours=keep_hours)),))
    return cur.rowcount
