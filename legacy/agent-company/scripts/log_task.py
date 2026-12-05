#!/usr/bin/env python3
"""Manager가 작업 결과를 tasks.jsonl에 한 줄 추가할 때 쓰는 도구. 형식을 검증한다.
사용: python3 scripts/log_task.py '{"cycle":1,"task_id":"T1",...}'
version 필드(v1~v5)를 생략하면 환경변수 COMPANY_VERSION, 그것도 없으면 현재 버전(v5)으로 기록한다.
"""
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "company", "logs", "tasks.jsonl")
REQUIRED = ["cycle", "task_id", "phase", "agent", "title", "status", "attempt"]
STATUS = {"done", "failed", "rework", "blocked"}
QA = {"pass", "fail", "n/a"}
VERSIONS = {"v1", "v2", "v3", "v4", "v5"}
CURRENT_VERSION = "v5"

if len(sys.argv) < 2:
    sys.exit("사용법: python3 scripts/log_task.py '<json>'")
try:
    rec = json.loads(sys.argv[1])
except json.JSONDecodeError as e:
    sys.exit(f"JSON 형식 오류: {e}")

missing = [k for k in REQUIRED if k not in rec]
if missing:
    sys.exit(f"필수 필드 누락: {missing}")
if rec["status"] not in STATUS:
    sys.exit(f"status는 {sorted(STATUS)} 중 하나여야 함")
rec.setdefault("qa", "n/a")
if rec["qa"] not in QA:
    sys.exit(f"qa는 {sorted(QA)} 중 하나여야 함")
rec.setdefault("artifacts", [])
rec.setdefault("human_intervention", False)
rec.setdefault("notes", "")
rec.setdefault("version", os.environ.get("COMPANY_VERSION") or CURRENT_VERSION)
if rec["version"] not in VERSIONS:
    sys.exit(f"version은 {sorted(VERSIONS)} 중 하나여야 함")
rec["ts"] = rec.get("ts") or datetime.now(timezone.utc).isoformat(timespec="seconds")

os.makedirs(os.path.dirname(PATH), exist_ok=True)
with open(PATH, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
print(f"기록됨: [{rec['version']}] {rec['task_id']} {rec['status']}")
