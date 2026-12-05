#!/usr/bin/env python3
"""SubagentStart/SubagentStop 훅: 에이전트 호출을 자동 기록한다 (Manager의 자기 보고와 별개인 객관적 기록)."""
import json
import os
import sys
from datetime import datetime, timezone

event = sys.argv[1] if len(sys.argv) > 1 else "unknown"
try:
    data = json.load(sys.stdin)
except Exception:
    data = {}

root = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(root, "company", "logs", "agent_events.jsonl")
os.makedirs(os.path.dirname(path), exist_ok=True)

record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
          "event": event, "cycle": os.environ.get("COMPANY_CYCLE")}
for key in ("agent_type", "agent_id", "session_id"):
    if key in data:
        record[key] = data[key]
if isinstance(data.get("last_assistant_message"), str):
    record["last_message"] = data["last_assistant_message"][:300]

with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(record, ensure_ascii=False) + "\n")
sys.exit(0)
