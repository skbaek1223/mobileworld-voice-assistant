"""설정: 전부 환경 변수에서 읽는다(.env.example 참고). 비밀값을 코드·로그에 두지 않는다."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # 프로젝트 루트
VERSION = "6.0.0-base"

# 화면 주소(역할별 첫 화면)
HOME_PATHS = {"general": "/app/", "senior": "/senior/", "child": "/child/",
              "guardian": "/guardian/", "merchant": "/merchant/", "admin": "/admin/"}
# 쿠키 이름 구분(한 브라우저에서 어르신·보호자 화면을 나란히 볼 때). X-BM-Slot 헤더로 고른다.
SLOTS = ("app", "senior", "child", "guardian", "merchant", "admin")


def _b(env, name, default):
    v = env.get(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _i(env, name, default):
    v = env.get(name)
    return default if v is None or v == "" else int(v)


@dataclass(frozen=True)
class Settings:
    env: str = "dev"                                 # dev | test | prod
    db_path: Path = ROOT / "var" / "bapmajung.db"
    web_dir: Path = ROOT / "web"
    log_dir: Path = ROOT / "var" / "log"
    legacy_data_dir: Path = ROOT / "legacy" / "running_app_1116" / "data"
    research_data_dir: Path = ROOT / "data"
    secret_key: str = ""
    cookie_secure: bool = False                      # HTTPS 뒤에서는 1
    trust_proxy_headers: bool = False                # 터널·프록시 뒤(127.0.0.1 에만 묶었을 때)에서만 1
    allowed_origins: tuple = ()                      # 추가로 허용할 Origin (기본은 같은 주소만)

    # 세션 유지 시간(D19, 시간 단위)
    session_hours_password: int = 24 * 14            # 보호자·일반(비밀번호 로그인): 14일
    session_hours_staff: int = 12                    # 음식점·운영자: 12시간
    session_idle_hours_device: int = 24 * 30         # 어르신·아이 기기: 30일 안 쓰면 끝남(쓸 때마다 연장)
    session_abs_hours_device: int = 24 * 365         # 어르신·아이 기기: 계속 써도 끝나는 시간(보호자가 언제든 끊을 수 있음)
    session_idle_hours_demo: int = 12
    session_abs_hours_demo: int = 24

    # 비밀번호
    password_min_len: int = 8
    scrypt_n: int = 2 ** 15

    # 로그인 시도 제한(PR-31)
    login_window_min: int = 10
    login_max_fail_per_account_ip: int = 5
    login_max_fail_per_account: int = 20
    login_max_fail_per_ip: int = 30

    # 초대 번호(PR-32)
    invite_digits: int = 8
    invite_ttl_min: int = 15
    invite_window_min: int = 10
    invite_max_fail_per_ip: int = 5
    invite_max_fail_global: int = 60
    family_max_members: int = 10

    # 데모
    demo_seed: bool = False
    demo_login: bool = False
    demo_admin: bool = False                         # 데모 운영자 계정(공개 배포에서는 끈다 — 누구나 운영자 화면에 들어오게 됨)
    admin_login_id: str = ""
    admin_password: str = ""

    # 그 밖
    poll_interval_ms: int = 3000
    terms_version: str = "draft-2026-12-04"
    privacy_version: str = "draft-2026-12-04"
    privacy_request_due_days: int = 10               # PR-22 (시행령 기한. 설정값으로 둔다)
    payment_provider: str = "mock"
    extra: dict = field(default_factory=dict)

    def with_(self, **kw) -> "Settings":
        return replace(self, **kw)


def _dev_secret(var_dir: Path) -> str:
    """개발용: 비밀값이 없으면 var/ 아래에 한 번 만들어 둔다(커밋되지 않는 폴더)."""
    p = var_dir / "dev_secret.key"
    if p.exists():
        return p.read_text().strip()
    var_dir.mkdir(parents=True, exist_ok=True)
    s = secrets.token_hex(32)
    p.write_text(s)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return s


def load_settings(env=None) -> Settings:
    e = os.environ if env is None else env
    s = Settings()
    db_path = Path(e.get("BM_DB_PATH") or s.db_path)
    mode = (e.get("BM_ENV") or "dev").lower()
    secret = e.get("BM_SECRET_KEY") or ""
    if not secret:
        if mode == "prod":
            raise RuntimeError("BM_SECRET_KEY 가 없습니다. 운영 환경에서는 꼭 넣어야 합니다.")
        secret = _dev_secret(db_path.parent)
    # 실결제 키는 받지 않는다(docs/04_payment_design.md 5-2). 값은 출력하지 않는다.
    for k in ("TOSS_CLIENT_KEY", "TOSS_SECRET_KEY"):
        if (e.get(k) or "").startswith("live_"):
            raise RuntimeError(f"{k} 가 live_ 로 시작합니다. 이 서비스에는 실결제 경로가 없어 시작하지 않습니다.")
    demo_seed = _b(e, "BM_DEMO_SEED", False)
    return Settings(
        env=mode, db_path=db_path,
        web_dir=Path(e.get("BM_WEB_DIR") or s.web_dir),
        log_dir=Path(e.get("BM_LOG_DIR") or s.log_dir),
        legacy_data_dir=Path(e.get("BM_LEGACY_DATA_DIR") or s.legacy_data_dir),
        research_data_dir=Path(e.get("BM_RESEARCH_DATA_DIR") or s.research_data_dir),
        secret_key=secret,
        cookie_secure=_b(e, "BM_COOKIE_SECURE", False),
        trust_proxy_headers=_b(e, "BM_TRUST_PROXY_HEADERS", False),
        allowed_origins=tuple(o.strip().rstrip("/") for o in (e.get("BM_ALLOWED_ORIGINS") or "").split(",") if o.strip()),
        session_hours_password=_i(e, "BM_SESSION_HOURS", s.session_hours_password),
        session_hours_staff=_i(e, "BM_STAFF_SESSION_HOURS", s.session_hours_staff),
        session_idle_hours_device=_i(e, "BM_DEVICE_SESSION_IDLE_HOURS", s.session_idle_hours_device),
        session_abs_hours_device=_i(e, "BM_DEVICE_SESSION_ABS_HOURS", s.session_abs_hours_device),
        scrypt_n=_i(e, "BM_SCRYPT_N", s.scrypt_n),
        login_window_min=_i(e, "BM_LOGIN_WINDOW_MIN", s.login_window_min),
        login_max_fail_per_account_ip=_i(e, "BM_LOGIN_MAX_FAIL", s.login_max_fail_per_account_ip),
        invite_ttl_min=_i(e, "BM_INVITE_TTL_MIN", s.invite_ttl_min),
        invite_max_fail_per_ip=_i(e, "BM_INVITE_MAX_FAIL", s.invite_max_fail_per_ip),
        invite_max_fail_global=_i(e, "BM_INVITE_MAX_FAIL_GLOBAL", s.invite_max_fail_global),
        demo_seed=demo_seed,
        demo_login=_b(e, "BM_DEMO_LOGIN", demo_seed),
        demo_admin=_b(e, "BM_DEMO_ADMIN", False),
        admin_login_id=(e.get("BM_ADMIN_LOGIN_ID") or "").strip().lower(),
        admin_password=e.get("BM_ADMIN_PASSWORD") or "",
        poll_interval_ms=_i(e, "BM_POLL_INTERVAL_MS", s.poll_interval_ms),
        payment_provider=(e.get("PAYMENT_PROVIDER") or "mock").strip().lower(),
    )
