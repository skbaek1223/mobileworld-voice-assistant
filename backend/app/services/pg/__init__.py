"""결제 제공자 고르기(registry). 기본은 내부 모의 PG(mock). 결제 설계 5-3, D12.

- PAYMENT_PROVIDER=toss_test 이고 TOSS_CLIENT_KEY·TOSS_SECRET_KEY 가 둘 다 `test_` 로 시작할 때만 toss_test.
  하나라도 없거나 test_ 가 아니면 mock 으로 돌아가고 그 이유를 `fallback_reason` 에 남긴다(값은 남기지 않는다).
- `live_` 로 시작하는 키가 있으면 RuntimeError(서버 시작 거부 — config.load_settings 도 같은 검사를 한다).
"""
from __future__ import annotations

import logging
import os

from .base import ProviderError, WebhookRejected  # noqa: F401
from .mock import MockPG

log = logging.getLogger("bapmajung.payments")
_cache: dict = {}
_override = None
fallback_reason: str | None = None


def check_env(env=None) -> None:
    e = os.environ if env is None else env
    for k in ("TOSS_CLIENT_KEY", "TOSS_SECRET_KEY", "TOSS_SECURITY_KEY"):
        if (e.get(k) or "").startswith("live_"):
            raise RuntimeError(f"{k} 가 live_ 로 시작합니다. 실결제 경로가 없어 시작하지 않습니다.")


def choose(env=None) -> str:
    """어떤 제공자를 쓸지 이름만 정한다."""
    global fallback_reason
    e = os.environ if env is None else env
    check_env(e)
    want = (e.get("PAYMENT_PROVIDER") or "mock").strip().lower()
    if want != "toss_test":
        fallback_reason = None if want == "mock" else "unknown_provider"
        return "mock"
    ck, sk = e.get("TOSS_CLIENT_KEY") or "", e.get("TOSS_SECRET_KEY") or ""
    if ck.startswith("test_") and sk.startswith("test_"):
        fallback_reason = None
        return "toss_test"
    fallback_reason = "toss_test_keys_missing"
    log.warning("PAYMENT_PROVIDER=toss_test 이지만 test_ 키가 없어 mock 으로 돌아갑니다")
    return "mock"


def get(db_path):
    """db_path 의 DB 에 장부를 두는 제공자. 테스트는 set_override 로 바꿀 수 있다."""
    if _override is not None:
        return _override
    name = choose()
    key = (name, str(db_path))
    if key not in _cache:
        if name == "toss_test":
            from .toss_test import TossTest
            _cache[key] = TossTest(os.environ["TOSS_CLIENT_KEY"], os.environ["TOSS_SECRET_KEY"], os.environ.get("TOSS_SECURITY_KEY"))
        else:
            _cache[key] = MockPG(db_path)
    return _cache[key]


def set_override(provider) -> None:
    global _override
    _override = provider
