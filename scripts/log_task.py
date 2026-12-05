#!/usr/bin/env python3
"""에이전트 작업 기록 1건을 docs/agents/agent_work_log.jsonl 에 추가한다.

사용 예:
  python3 scripts/log_task.py --task T012 --agent payment-engineer --status done \
    --summary "보호자 결제 한도 검사 구현" \
    --inputs docs/03_api_contract.md --tools Bash,Read,Edit \
    --outputs backend/app/payments/limits.py tests/test_limits.py \
    --changed backend/app/payments/limits.py \
    --problems "동시 주문 시 한도 초과 가능" --fixes "BEGIN IMMEDIATE 로 직렬화" \
    --tests "pytest tests/test_limits.py: 14 passed" \
    --feedback "backend-engineer: orders.create 가 limits.check 를 호출해야 함" \
    --ceo none

status: done | partial | blocked | failed
ceo: none | approval_needed | approved | rejected  (사람 CEO 개입·승인 여부)
지시서 원문은 docs/agents/briefs/<task>_*.md 에 있으므로 여기에는 경로만 남는다.
"""
import argparse
import datetime
import fcntl
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "docs", "agents", "agent_work_log.jsonl")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--task", required=True, help="작업 ID (예: T012)")
    p.add_argument("--agent", required=True, help="담당 에이전트 이름 (.claude/agents/ 파일명)")
    p.add_argument("--status", required=True, choices=["done", "partial", "blocked", "failed"])
    p.add_argument("--summary", required=True, help="한 일 (2~3문장)")
    p.add_argument("--inputs", nargs="*", default=[], help="받은 입력 자료(파일 경로)")
    p.add_argument("--tools", default="", help="쓴 도구 (쉼표로 구분)")
    p.add_argument("--outputs", nargs="*", default=[], help="만든 산출물")
    p.add_argument("--changed", nargs="*", default=[], help="고친 코드·파일")
    p.add_argument("--problems", default="", help="발견한 문제")
    p.add_argument("--fixes", default="", help="수정 과정")
    p.add_argument("--tests", default="", help="테스트 결과 (명령과 숫자)")
    p.add_argument("--feedback", default="", help="다른 에이전트에게 넘긴 피드백")
    p.add_argument("--ceo", default="none", choices=["none", "approval_needed", "approved", "rejected"])
    p.add_argument("--attempt", type=int, default=1, help="같은 작업의 몇 번째 시도인지")
    a = p.parse_args()

    briefs = sorted(glob.glob(os.path.join(ROOT, "docs", "agents", "briefs", a.task + "_*.md")))
    rec = {
        "task_id": a.task,
        "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "agent": a.agent,
        "manager_instruction": [os.path.relpath(b, ROOT) for b in briefs],
        "inputs": a.inputs,
        "tools": [t.strip() for t in a.tools.split(",") if t.strip()],
        "outputs": a.outputs,
        "changed_files": a.changed,
        "summary": a.summary,
        "problems": a.problems,
        "fixes": a.fixes,
        "tests": a.tests,
        "feedback_to_others": a.feedback,
        "status": a.status,
        "attempt": a.attempt,
        "ceo_involvement": a.ceo,
    }
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("기록함:", a.task, a.agent, a.status)


if __name__ == "__main__":
    main()
