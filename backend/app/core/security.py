"""비밀번호 해시, 세션 토큰, 초대 번호. 표준 라이브러리만 쓴다.

- 비밀번호: scrypt(N·r·p 와 salt 를 해시 글자에 같이 저장). 옛 v5 의 PBKDF2 해시도 검증만 한다(가져온 계정용).
- 세션 토큰: 무작위 32바이트. DB 에는 SHA-256 만 둔다.
- 초대 번호: 숫자 8자리. DB 에는 서버 비밀값으로 만든 HMAC 만 둔다(DB 가 새도 번호를 되찾을 수 없다).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

SCRYPT_R, SCRYPT_P, SCRYPT_LEN = 8, 1, 32


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_password(password: str, n: int = 2 ** 15) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P,
                       dklen=SCRYPT_LEN, maxmem=256 * 1024 * 1024)
    return "scrypt$%d$%d$%d$%s$%s" % (n, SCRYPT_R, SCRYPT_P, _b64(salt), _b64(h))


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        parts = stored.split("$")
        if parts[0] == "scrypt":
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            salt, want = base64.b64decode(parts[4]), base64.b64decode(parts[5])
            got = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(want), maxmem=256 * 1024 * 1024)
            return hmac.compare_digest(got, want)
        if parts[0] == "pbkdf2_sha256":            # v5 에서 가져온 계정: salt·hash 는 16진
            it, salt_hex, want_hex = int(parts[1]), parts[2], parts[3]
            got = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), it).hex()
            return hmac.compare_digest(got, want_hex)
    except (ValueError, IndexError):
        return False
    return False


def needs_rehash(stored: str, n: int) -> bool:
    return not stored.startswith("scrypt$%d$" % n)


_DUMMY = None


def dummy_verify(password: str, n: int) -> None:
    """없는 아이디일 때도 같은 시간이 걸리게 한다(계정이 있는지 응답 시간으로 알 수 없게 — PR-31)."""
    global _DUMMY
    if _DUMMY is None or not _DUMMY.startswith("scrypt$%d$" % n):
        _DUMMY = hash_password("bapmajung-dummy-password", n)
    verify_password(password, _DUMMY)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_public_id(prefix: str) -> str:
    """주문·결제·환불·승인의 공개 id (예: ord_k3J9x…). 추측할 수 없는 값."""
    return prefix + "_" + secrets.token_urlsafe(12).replace("-", "a").replace("_", "b")


def new_invite_code(digits: int = 8) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(digits))


def keyed_hash(secret: str, purpose: str, value: str) -> str:
    return hmac.new(secret.encode("utf-8"), (purpose + ":" + value).encode("utf-8"), hashlib.sha256).hexdigest()


def invite_hmac(secret: str, code: str) -> str:
    return keyed_hash(secret, "invite", code)


def ip_key(secret: str, ip: str) -> str:
    """IP 원문 대신 저장하는 키(같은 IP 인지 비교만 할 수 있다)."""
    return keyed_hash(secret, "ip", ip or "")[:32]
