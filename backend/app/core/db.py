"""SQLite 연결·트랜잭션·마이그레이션.

- 워커 1개 + WAL + busy_timeout. 쓰기는 `with tx(conn):` (BEGIN IMMEDIATE) 안에서 한다.
- 요청마다 연결 1개(deps.get_db). 엔드포인트는 동기 def 라 스레드풀에서 돈다.
"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import clock

log = logging.getLogger("bapmajung.db")
APP_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = APP_DIR / "db" / "schema.sql"
MIGRATIONS_DIR = APP_DIR / "db" / "migrations"
BUSY_TIMEOUT_MS = 5000


def connect(db_path) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection):
    """쓰기 트랜잭션. 이미 트랜잭션 안이면 그 트랜잭션에 그대로 얹힌다(안쪽에서 커밋하지 않는다)."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def all_(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _apply(conn, name: str, sql: str) -> None:
    script = "BEGIN IMMEDIATE;\n" + sql + "\n;INSERT INTO schema_migrations(name, sha256, applied_at) VALUES (" \
             + "'%s','%s','%s');\nCOMMIT;" % (name.replace("'", ""), _sha(sql), clock.now_iso())
    try:
        conn.executescript(script)
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def migrate(conn, schema_path: Path = SCHEMA_PATH, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """기반 스키마(000_base)와 migrations/NNN_*.sql 을 이름 순서대로, 아직 안 한 것만 적용한다. 적용한 이름 목록을 돌려준다."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TEXT NOT NULL)")
    done = {r["name"]: r["sha256"] for r in conn.execute("SELECT name, sha256 FROM schema_migrations")}
    files = [("000_base", Path(schema_path))]
    if Path(migrations_dir).is_dir():
        files += [(p.stem, p) for p in sorted(Path(migrations_dir).glob("[0-9][0-9][0-9]_*.sql"))]
    applied = []
    for name, path in files:
        sql = path.read_text(encoding="utf-8")
        if name in done:
            if done[name] != _sha(sql):
                log.warning("이미 적용한 스키마 파일이 바뀌었습니다: %s (개발 DB 는 지우고 다시 만들고, 운영 DB 는 새 마이그레이션을 추가하세요)", name)
            continue
        _apply(conn, name, sql)
        applied.append(name)
    return applied
