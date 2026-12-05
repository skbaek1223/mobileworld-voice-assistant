"""주기 작업(정리 작업) 한 곳에서 돌리기. 서버 프로세스 하나에 스레드 하나.

도메인 모듈이 자기 작업을 등록한다(모듈을 import 할 때 한 번):
    from app.core import jobs
    jobs.register("payments.reconcile", 30, run)      # run(conn) — 자기 트랜잭션은 스스로 연다
- 테스트에서는 스레드를 띄우지 않는다(BM_JOBS=0 또는 env=test). 테스트는 jobs.run_once("이름", conn) 으로 직접 돌린다.
- 작업 하나가 실패해도 다른 작업은 계속 돈다. 실패는 error_log 에 남는다.
"""
from __future__ import annotations

import logging
import threading
import time

from . import audit, db

log = logging.getLogger("bapmajung.jobs")
_jobs: dict[str, dict] = {}
_thread = None
_stop = threading.Event()


def register(name: str, interval_sec: float, fn) -> None:
    _jobs[name] = {"interval": float(interval_sec), "fn": fn, "next": 0.0, "runs": 0, "fails": 0}


def names() -> list[str]:
    return sorted(_jobs)


def run_once(name: str, conn) -> None:
    _jobs[name]["fn"](conn)


def _loop(app) -> None:
    while not _stop.wait(1.0):
        now = time.monotonic()
        for name, j in list(_jobs.items()):
            if now < j["next"]:
                continue
            j["next"] = now + j["interval"]
            conn = db.connect(app.state.settings.db_path)
            try:
                j["fn"](conn)
                j["runs"] += 1
            except Exception as exc:        # 작업 하나의 실패가 서버를 멈추면 안 된다
                j["fails"] += 1
                audit.record_error(app, "job", "JOB", name, 500, exc)
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                conn.close()


def start(app) -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(app,), name="bm-jobs", daemon=True)
    _thread.start()


def stop() -> None:
    global _thread
    _stop.set()
    if _thread:
        _thread.join(timeout=5)
    _thread = None
