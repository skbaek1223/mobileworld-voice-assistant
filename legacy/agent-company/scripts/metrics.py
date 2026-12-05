#!/usr/bin/env python3
"""에이전트 조직 평가 지표.
입력: company/logs/tasks.jsonl (Manager 기록), agent_events.jsonl (훅 자동 기록), runs/*.json (사이클별 비용·시간)
      company/artifacts/qa/screens/run_*/result.json (scripts/e2e.py 결과)
이전 버전 기록은 archive/v1/, archive/v2/ … 에서 같은 방식으로 읽어 현재 버전과 나란히 비교한다.
v1 의 e2e 는 v1 실행 중에는 없었고, v2 업그레이드 때 v1 앱에 사후 측정한 archive/v1/e2e_posthoc/result.json 을 쓴다.
e2e 시나리오 수는 버전마다 다르다 (v1 사후·v2: S1~S5, v3: S1~S6, v4: S1~S9 — A안·B안 각각).
사용: python3 scripts/metrics.py          # 사람이 읽는 표 (현재 버전 + v1 대비 비교)
      python3 scripts/metrics.py --json   # 대시보드용 JSON
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(ROOT, "company", "logs")
V1_ROOT = os.path.join(ROOT, "archive", "v1")
CURRENT_VERSION = "v5"


def read_jsonl(path):
    rows = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows


def gates(base=ROOT):
    path = os.path.join(base, "company", "ceo", "approvals.md")
    if not os.path.exists(path):
        return []
    text = open(path, encoding="utf-8").read()
    latest = {}  # 같은 게이트가 여러 번 나오면(예: "## G3 (v2 재요청) — ...") 마지막 요청이 현재 상태
    for m in re.finditer(r"^##\s*(G\d+)\s*(\([^)]*\))?\s*[—-]\s*(.*?)$(.*?)(?=^##\s|\Z)", text, re.M | re.S):
        status = re.search(r"상태:\s*(\w+)", m.group(4))
        latest[m.group(1)] = {"gate": m.group(1) + (f" {m.group(2)}" if m.group(2) else ""), "title": m.group(3).strip(),
                              "status": status.group(1) if status else "?"}
    return [latest[k] for k in sorted(latest, key=lambda g: int(g[1:]))]


def e2e_stats(result_files):
    """e2e result.json 목록 → 실행 수, 전부 통과한 실행 수, 최신 실행의 시나리오 통과율."""
    runs = []
    for path in result_files:
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        runs.append({"file": path, "passed": d.get("passed", 0), "total": d.get("total", 0),
                     "all_pass": bool(d.get("all_pass")), "finished": d.get("finished", ""),
                     "scenarios": {k: v.get("pass") for k, v in (d.get("scenarios") or {}).items()}})
    runs.sort(key=lambda r: r["finished"])
    latest = runs[-1] if runs else None
    return {
        "e2e_runs": len(runs),
        "e2e_runs_all_pass": sum(r["all_pass"] for r in runs),
        "e2e_latest_pass_rate": round(latest["passed"] / latest["total"], 3) if latest and latest["total"] else None,
        "e2e_latest": latest,
    }


def e2e_files(base):
    files = glob.glob(os.path.join(base, "company", "artifacts", "qa", "screens", "run_*", "result.json"))
    if not files and os.path.exists(os.path.join(base, "e2e_posthoc", "result.json")):
        files = [os.path.join(base, "e2e_posthoc", "result.json")]
    return files


def compute(base=ROOT):
    logs = os.path.join(base, "company", "logs")
    tasks = read_jsonl(os.path.join(logs, "tasks.jsonl"))
    events = read_jsonl(os.path.join(logs, "agent_events.jsonl"))

    # 작업별 최종 상태 (같은 task_id의 마지막 기록)
    final, attempts = {}, defaultdict(int)
    for t in tasks:
        final[t["task_id"]] = t
        attempts[t["task_id"]] = max(attempts[t["task_id"]], int(t.get("attempt", 1)))
    n_tasks = len(final)
    n_done = sum(1 for t in final.values() if t["status"] == "done")

    qa_rows = [t for t in tasks if t.get("qa") in ("pass", "fail")]
    qa_first = [t for t in qa_rows if int(t.get("attempt", 1)) == 1]

    per_agent = defaultdict(lambda: {"records": 0, "done": 0, "failed": 0, "rework": 0, "blocked": 0})
    for t in tasks:
        a = per_agent[t["agent"]]
        a["records"] += 1
        a[t["status"]] = a.get(t["status"], 0) + 1
    calls = Counter(e.get("agent_type", "?") for e in events if e.get("event") == "start")

    runs = []
    for path in sorted(glob.glob(os.path.join(logs, "runs", "cycle_*.json"))):
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception:
            runs.append({"file": os.path.basename(path), "error": True})
            continue
        runs.append({"file": os.path.basename(path),
                     "cost_usd": d.get("total_cost_usd") or 0,
                     "turns": d.get("num_turns") or 0,
                     "minutes": round((d.get("duration_ms") or 0) / 60000, 1),
                     "error": bool(d.get("is_error")),
                     "summary": (d.get("result") or "")[:400]})

    versions = Counter(t.get("version", "v1") for t in tasks)
    return {
        "version": (versions.most_common(1)[0][0] if versions else (CURRENT_VERSION if base == ROOT else "v1")),
        "tasks_total": n_tasks,
        "tasks_done": n_done,
        "completion_rate": round(n_done / n_tasks, 3) if n_tasks else None,
        "status_counts": dict(Counter(t["status"] for t in final.values())),
        "rework_records": sum(1 for t in tasks if t["status"] == "rework"),
        "avg_attempts": round(sum(attempts.values()) / n_tasks, 2) if n_tasks else None,
        "qa_checks": len(qa_rows),
        "qa_pass_rate": round(sum(t["qa"] == "pass" for t in qa_rows) / len(qa_rows), 3) if qa_rows else None,
        "qa_first_pass_rate": round(sum(t["qa"] == "pass" for t in qa_first) / len(qa_first), 3) if qa_first else None,
        "human_interventions": sum(1 for t in tasks if t.get("human_intervention")),
        "per_agent": dict(per_agent),
        "agent_calls": dict(calls),
        "cycles": len(runs),
        "cycle_errors": sum(1 for r in runs if r.get("error")),
        "total_cost_usd": round(sum(r.get("cost_usd", 0) for r in runs), 2),
        "total_minutes": round(sum(r.get("minutes", 0) for r in runs), 1),
        "total_turns": sum(r.get("turns", 0) for r in runs),
        "cost_per_done_task": round(sum(r.get("cost_usd", 0) for r in runs) / n_done, 2) if n_done else None,
        "runs": runs,
        "gates": gates(base),
        **e2e_stats(e2e_files(base)),
    }


COMPARE_ROWS = [  # (라벨, 키, 형식)
    ("업무 수행률", "completion_rate", "pct"),
    ("QA 1회차 통과율", "qa_first_pass_rate", "pct"),
    ("재작업 기록", "rework_records", "n"),
    ("평균 시도", "avg_attempts", "n"),
    ("사람 개입", "human_interventions", "n"),
    ("e2e 통과율(최신 실행)", "e2e_latest_pass_rate", "pct"),
    ("e2e 실행 / 전부 통과", "e2e_runs", "e2e"),
    ("추정 비용 (USD)", "total_cost_usd", "usd"),
    ("시간 (분, 사이클 합)", "total_minutes", "n"),
    ("사이클 수", "cycles", "n"),
    ("작업 수", "tasks_total", "n"),
]


def fmt(m, key, kind):
    v = m.get(key)
    if kind == "pct":
        return pct(v)
    if kind == "usd":
        return "-" if v is None else f"${v}"
    if kind == "e2e":
        return f"{m.get('e2e_runs', 0)} / {m.get('e2e_runs_all_pass', 0)}"
    return "-" if v is None else str(v)


def archived_versions():
    """archive/v1, archive/v2 … 중 company/ 가 있는 것 (이름순)."""
    out = []
    for d in sorted(glob.glob(os.path.join(ROOT, "archive", "v*"))):
        if os.path.isdir(os.path.join(d, "company")):
            out.append((os.path.basename(d), d))
    return out


def compare(cur=None):
    cur = cur if cur is not None else compute()
    cols = [(name, compute(base)) for name, base in archived_versions() if name != CURRENT_VERSION]
    cols.append((CURRENT_VERSION, cur))
    names = [n for n, _ in cols]
    rows = [{"label": l, "values": {n: fmt(m, k, f) for n, m in cols}} for l, k, f in COMPARE_ROWS]
    return {"versions": names, "current": cur, "by_version": dict(cols), "rows": rows}


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


if __name__ == "__main__":
    c = compare()
    m = c["current"]
    if "--json" in sys.argv:
        print(json.dumps(c, ensure_ascii=False, indent=2))
        sys.exit(0)
    print(f"== 에이전트 조직 지표 ({m['version']}) ==")
    print(f"작업 수 {m['tasks_total']} | 완료 {m['tasks_done']} | 업무 수행률 {pct(m['completion_rate'])}")
    print(f"상태별 {m['status_counts']} | 재작업 기록 {m['rework_records']} | 평균 시도 {m['avg_attempts']}")
    print(f"QA 검증 {m['qa_checks']}회 | 통과율 {pct(m['qa_pass_rate'])} | 1회차 통과율 {pct(m['qa_first_pass_rate'])}")
    print(f"사람 개입 {m['human_interventions']}건")
    print(f"사이클 {m['cycles']}회 (오류 {m['cycle_errors']}) | 총 {m['total_minutes']}분 | {m['total_turns']}턴")
    print(f"추정 비용 ${m['total_cost_usd']} | 완료 작업당 ${m['cost_per_done_task']}")
    print("\n에이전트별 (기록 / 호출 수):")
    for name in sorted(set(m["per_agent"]) | set(m["agent_calls"])):
        a = m["per_agent"].get(name, {})
        print(f"  {name:16s} 기록 {a.get('records', 0):3d}  완료 {a.get('done', 0):3d}  재작업 {a.get('rework', 0):3d}  호출 {m['agent_calls'].get(name, 0):3d}")
    print("\n게이트:", ", ".join(f"{g['gate']}={g['status']}" for g in m["gates"]) or "없음")
    lt = m.get("e2e_latest")
    print(f"e2e: 실행 {m['e2e_runs']}회, 전부 통과 {m['e2e_runs_all_pass']}회" +
          (f", 최신 {lt['passed']}/{lt['total']} ({os.path.relpath(lt['file'], ROOT)})" if lt else ""))

    if len(c["versions"]) > 1:
        print(f"\n== 버전 비교 ({' · '.join(c['versions'])}; 이전 버전은 archive/, v1 e2e는 사후 측정) ==")
        w = max(len(r["label"]) for r in c["rows"]) + 2
        print(f"{'지표':<{w}}" + "".join(f"{n:>12}" for n in c["versions"]))
        for r in c["rows"]:
            print(f"{r['label']:<{w}}" + "".join(f"{r['values'][n]:>12}" for n in c["versions"]))
