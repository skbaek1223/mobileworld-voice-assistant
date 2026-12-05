"""시계. 모든 코드는 여기서만 지금 시각을 얻는다(테스트가 시간을 움직일 수 있게).

저장 형식: UTC 'YYYY-MM-DDTHH:MM:SS.mmmZ' — 글자 순서가 시간 순서와 같다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

UTC = timezone.utc
KST = timezone(timedelta(hours=9), "KST")
_now_fn = None


def now() -> datetime:
    return _now_fn() if _now_fn else datetime.now(UTC)


def set_clock(fn) -> None:
    """테스트용. fn() 은 UTC 시각(datetime, tz 있음)을 돌려준다. None 이면 진짜 시계."""
    global _now_fn
    _now_fn = fn


def iso(dt: datetime) -> str:
    dt = dt.astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def now_iso() -> str:
    return iso(now())


def parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


def after(delta: timedelta, base: datetime | None = None) -> str:
    return iso((base or now()) + delta)


def kst(dt: datetime | None = None) -> datetime:
    return (dt or now()).astimezone(KST)
