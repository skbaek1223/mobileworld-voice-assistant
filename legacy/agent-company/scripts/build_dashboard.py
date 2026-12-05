#!/usr/bin/env python3
"""company/dashboard.html 생성. 실행 스크립트가 매 사이클 후 호출한다.
보기: 프로젝트 폴더에서 python3 -m http.server 8000 → http://localhost:8000/company/dashboard.html"""
import glob
import html
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metrics import compute, compare, ROOT  # noqa: E402

OUT = os.path.join(ROOT, "company", "dashboard.html")
esc = html.escape


def read(rel, default=""):
    p = os.path.join(ROOT, rel)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else default


def pct(x):
    return "–" if x is None else f"{x * 100:.0f}%"


def board_rows():
    rows = []
    for line in read("company/board.md").splitlines():
        m = re.match(r"\s*-\s*(?:\[.\]\s*)?(T\d+)\s*\|(.*)", line)
        if not m:
            continue
        parts = [p.strip() for p in m.group(2).split("|")]
        status = next((re.sub(r"상태:\s*", "", p) for p in parts if p.startswith("상태")), "?")
        tries = next((re.sub(r"시도:\s*", "", p) for p in parts if p.startswith("시도")), "")
        rest = [p for p in parts if not p.startswith(("상태", "시도"))]
        rows.append((m.group(1), *(rest + ["", "", ""])[:3], status, tries))
    return rows


def last_section(text, n_chars=2500):
    secs = re.split(r"(?=^## )", text, flags=re.M)
    return secs[-1][:n_chars] if secs and secs[-1].strip() else ""


m = compute()
cmp_ = compare(cur=m)
status = read("company/STATUS", "RUNNING").strip() or "RUNNING"
artifacts = sorted(glob.glob(os.path.join(ROOT, "company", "artifacts", "**", "*.md"), recursive=True))
report_exists = os.path.exists(os.path.join(ROOT, "company", "report.md"))
app_exists = os.path.exists(os.path.join(ROOT, "product", "app", "index.html"))
parent_exists = os.path.exists(os.path.join(ROOT, "product", "app", "parent.html"))
child_exists = os.path.exists(os.path.join(ROOT, "product", "app", "child.html"))

badge = {"DONE": "ok", "TODO": "muted", "DOING": "info", "REVIEW": "info", "BLOCKED": "bad",
         "APPROVED": "ok", "PROVISIONAL": "warn", "PENDING": "warn", "REJECTED": "bad",
         "PASS": "ok", "FAIL": "bad", "RUNNING": "info"}

def chip(s):
    return f'<span class="chip {badge.get(s.upper(), "muted")}">{esc(s)}</span>'

kpis = [
    ("업무 수행률", pct(m["completion_rate"]), f'{m["tasks_done"]}/{m["tasks_total"]} 작업 완료'),
    ("QA 1회차 통과율", pct(m["qa_first_pass_rate"]), f'전체 통과율 {pct(m["qa_pass_rate"])} · 검증 {m["qa_checks"]}회'),
    ("재작업", str(m["rework_records"]), f'평균 시도 {m["avg_attempts"] or "–"}회'),
    ("사람 개입", str(m["human_interventions"]), "CEO 피드백으로 생긴 작업"),
    ("추정 비용", f'${m["total_cost_usd"]}', f'완료 작업당 ${m["cost_per_done_task"] or "–"}'),
    ("사이클", str(m["cycles"]), f'{m["total_minutes"]}분 · 오류 {m["cycle_errors"]}회'),
    ("e2e 통과율", pct(m.get("e2e_latest_pass_rate")), f'실행 {m.get("e2e_runs", 0)}회 · 전부 통과 {m.get("e2e_runs_all_pass", 0)}회'),
]

agents = sorted(set(m["per_agent"]) | set(m["agent_calls"]))
agent_rows = "".join(
    f"<tr><td>{esc(a)}</td><td>{m['agent_calls'].get(a, 0)}</td><td>{m['per_agent'].get(a, {}).get('done', 0)}</td>"
    f"<td>{m['per_agent'].get(a, {}).get('rework', 0)}</td><td>{m['per_agent'].get(a, {}).get('failed', 0)}</td></tr>"
    for a in agents) or '<tr><td colspan="5" class="empty">아직 기록 없음</td></tr>'

board = "".join(
    f"<tr><td class='mono'>{esc(t)}</td><td>{esc(ph)}</td><td>{esc(ag)}</td><td>{esc(ti)}</td><td>{chip(st)}</td><td>{esc(tr)}</td></tr>"
    for t, ph, ag, ti, st, tr in board_rows()) or '<tr><td colspan="6" class="empty">아직 작업 없음</td></tr>'

gates = "".join(f"<li><b>{esc(g['gate'])}</b> {esc(g['title'])} {chip(g['status'])}</li>" for g in m["gates"]) \
    or '<li class="empty">아직 게이트 없음</li>'

runs = "".join(
    f"<tr><td class='mono'>{esc(r['file'].replace('.json', ''))}</td><td>{'오류' if r.get('error') else '정상'}</td>"
    f"<td>{r.get('minutes', '–')}</td><td>{r.get('turns', '–')}</td><td>${r.get('cost_usd', 0):.2f}</td>"
    f"<td class='small'>{esc(r.get('summary', ''))}</td></tr>"
    for r in reversed(m["runs"])) or '<tr><td colspan="6" class="empty">아직 실행 없음</td></tr>'

arts = "".join(
    f'<li><a href="{esc(os.path.relpath(p, os.path.dirname(OUT)))}">{esc(os.path.relpath(p, ROOT))}</a></li>'
    for p in artifacts) or '<li class="empty">아직 산출물 없음</li>'
if report_exists:
    arts = '<li><a href="report.md"><b>company/report.md (최종 보고서)</b></a></li>' + arts

if app_exists or parent_exists:
    links = []
    if app_exists:
        links.append('<a href="../product/app/index.html">시작 화면</a>')
    if parent_exists:
        links.append('<a href="../product/app/parent.html">부모용</a>')
    if child_exists:
        links.append('<a href="../product/app/child.html">자녀용</a>')
    frames = ""
    if parent_exists:
        frames += '<figure><figcaption>부모용</figcaption><iframe src="../product/app/parent.html" title="부모용 화면"></iframe></figure>'
    if child_exists:
        frames += '<figure><figcaption>자녀용</figcaption><iframe src="../product/app/child.html" title="자녀용 화면"></iframe></figure>'
    product = f'<p class="links">{" · ".join(links)}</p><div class="phones">{frames}</div>'
else:
    product = '<p class="empty">개발 단계(P3) 이후에 화면이 여기에 나타나요.</p>'

# 버전별 지표 비교 (metrics.compare: archive/v1, archive/v2 … + 현재)
vers = cmp_["versions"]
cmp_rows = "".join("<tr><td>" + esc(r["label"]) + "</td>" +
                   "".join(f"<td>{'<b>' if n == vers[-1] else ''}{esc(r['values'][n])}{'</b>' if n == vers[-1] else ''}</td>" for n in vers) +
                   "</tr>" for r in cmp_["rows"])
head = "".join(f"<th>{esc(n)}{' (현재)' if n == vers[-1] else ''}</th>" for n in vers)
compare_html = (f'<div class="scroll"><table><tr><th>지표</th>{head}</tr>{cmp_rows}</table></div>'
                '<p class="sub">이전 버전은 archive/ 기록. v1 e2e는 사후 측정. e2e 시나리오 수는 v1·v2 S1~S5, v3 S1~S6, v4·v5 S1~S9.</p>')


def e2e_gallery(run_dir, title, max_imgs=24):
    """e2e 캡처 갤러리. 경로는 dashboard.html(company/) 기준 상대 경로라 어디서 서비스해도 안 깨진다."""
    if not run_dir:
        return f'<p class="empty">{esc(title)}: 아직 e2e 실행 없음 (python3 scripts/e2e.py)</p>'
    rel = lambda p: os.path.relpath(p, os.path.dirname(OUT)).replace(os.sep, "/")
    res = {}
    try:
        import json as _json
        res = _json.load(open(os.path.join(run_dir, "result.json"), encoding="utf-8"))
    except Exception:
        pass
    sc = res.get("scenarios") or {}
    chips = " ".join(f"{esc(k)} {chip('PASS' if v.get('pass') else 'FAIL')}" for k, v in sorted(sc.items()))
    imgs = sorted(glob.glob(os.path.join(run_dir, "*.png")))[:max_imgs]
    figs = "".join(f'<figure class="shot"><a href="{esc(rel(p))}"><img src="{esc(rel(p))}" loading="lazy" alt="{esc(os.path.basename(p))}"></a>'
                   f'<figcaption>{esc(os.path.basename(p)[:-4])}</figcaption></figure>' for p in imgs)
    links = f'<a href="{esc(rel(os.path.join(run_dir, "summary.md")))}">summary.md</a> · <a href="{esc(rel(os.path.join(run_dir, "result.json")))}">result.json</a>'
    return (f'<p><b>{esc(title)}</b> · <span class="mono">{esc(os.path.relpath(run_dir, ROOT))}</span> · '
            f'{res.get("passed", "?")}/{res.get("total", "?")} 통과 · {links}</p><p>{chips}</p><div class="shots">{figs}</div>')


runs_e2e = sorted(glob.glob(os.path.join(ROOT, "company", "artifacts", "qa", "screens", "run_*")),
                  key=lambda d: int(re.search(r"run_(\d+)$", d).group(1)) if re.search(r"run_(\d+)$", d) else 0)
v1_e2e = os.path.join(ROOT, "archive", "v1", "e2e_posthoc")
gallery_html = e2e_gallery(runs_e2e[-1] if runs_e2e else None, f"최신 e2e ({m.get('version', '')})")
v3_e2e = os.path.join(ROOT, "archive", "v3", "e2e_v4criteria")
if os.path.isdir(v3_e2e):
    gallery_html += '<details><summary>v3 앱을 v4 기준(S7·S8)으로 잰 기준선</summary>' + e2e_gallery(v3_e2e, "v3 앱 · v4 기준", 8) + '</details>'
v2_e2e = os.path.join(ROOT, "archive", "v2", "e2e_v3criteria")
if os.path.isdir(v2_e2e):
    gallery_html += '<details><summary>v2 앱을 v3 기준(S6)으로 잰 기준선</summary>' + e2e_gallery(v2_e2e, "v2 앱 · v3 기준", 8) + '</details>'
if os.path.isdir(v1_e2e):
    gallery_html += '<details><summary>v1 앱 사후 e2e 캡처 (v1 QA가 놓친 막다른 길)</summary>' + e2e_gallery(v1_e2e, "v1 사후 측정", 8) + '</details>'
briefs = sorted(glob.glob(os.path.join(ROOT, "company", "ceo", "briefing_G*.md")))
brief_html = "".join(f'<li><a href="{esc(os.path.relpath(p, os.path.dirname(OUT)))}">{esc(os.path.basename(p))}</a></li>' for p in briefs)

notes = esc(last_section(read("company/logs/cycle_notes.md"))) or "아직 없음"
approvals_pending = sum(1 for g in m["gates"] if g["status"].upper() in ("PENDING", "PROVISIONAL", "BLOCKED"))

page = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="60">
<title>늘밥 에이전트 회사</title>
<style>
:root {{ --bg:#f6f5f2; --card:#fff; --ink:#1d1d1b; --sub:#6b6a66; --line:#e4e2dc; --accent:#2f6b4f;
  --ok:#2f6b4f; --okbg:#e3f0e8; --warn:#8a5a00; --warnbg:#fbefd5; --bad:#a3322a; --badbg:#f8e0dd; --info:#2c5a8c; --infobg:#e2ecf7; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#151513; --card:#1f1f1c; --ink:#ecebe6; --sub:#a09e97; --line:#33322e;
  --okbg:#1f3a2c; --ok:#8fd0aa; --warnbg:#3d3018; --warn:#f0c46c; --badbg:#3f2220; --bad:#f19a91; --infobg:#1d2c3e; --info:#93bdf0; --accent:#8fd0aa; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.55 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }}
main {{ max-width:1180px; margin:0 auto; padding:28px 16px 60px; }}
header {{ display:flex; flex-wrap:wrap; gap:12px; align-items:baseline; justify-content:space-between; margin-bottom:20px; }}
h1 {{ font-size:24px; margin:0; letter-spacing:-.01em; }}
h2 {{ font-size:15px; margin:0 0 12px; color:var(--sub); font-weight:600; }}
.sub {{ color:var(--sub); font-size:13px; }}
.grid {{ display:grid; gap:14px; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); margin-bottom:14px; }}
.two {{ display:grid; gap:14px; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); margin-bottom:14px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px 18px; min-width:0; }}
.kpi .v {{ font-size:28px; font-weight:700; font-variant-numeric:tabular-nums; }}
.kpi .l {{ font-size:13px; color:var(--sub); }} .kpi .d {{ font-size:12px; color:var(--sub); margin-top:2px; }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }}
th, td {{ text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); vertical-align:top; }}
th {{ color:var(--sub); font-weight:600; font-size:12px; }}
.scroll {{ overflow-x:auto; }}
.mono {{ font-family:ui-monospace, Menlo, monospace; font-size:13px; }}
.small {{ font-size:12px; color:var(--sub); max-width:420px; }}
.chip {{ display:inline-block; padding:1px 8px; border-radius:99px; font-size:12px; font-weight:600; }}
.ok {{ background:var(--okbg); color:var(--ok); }} .warn {{ background:var(--warnbg); color:var(--warn); }}
.bad {{ background:var(--badbg); color:var(--bad); }} .info {{ background:var(--infobg); color:var(--info); }}
.muted {{ background:var(--line); color:var(--sub); }}
ul {{ margin:0; padding-left:18px; }} li {{ margin:4px 0; }}
a {{ color:var(--accent); }}
.empty {{ color:var(--sub); }}
pre {{ white-space:pre-wrap; font-size:13px; margin:0; max-height:320px; overflow:auto; }}
.phones {{ display:flex; flex-wrap:wrap; gap:18px; }}
figure {{ margin:0; }} figcaption {{ font-size:12px; color:var(--sub); margin-bottom:6px; }}
iframe {{ width:360px; max-width:calc(100vw - 72px); height:680px; border:1px solid var(--line); border-radius:22px; background:#fff; }}
.links {{ margin-top:0; }}
.shots {{ display:flex; flex-wrap:wrap; gap:10px; }}
.shot img {{ width:130px; height:auto; border:1px solid var(--line); border-radius:10px; display:block; background:#fff; }}
.shot figcaption {{ max-width:130px; font-size:11px; word-break:break-all; }}
details {{ margin-top:12px; }} summary {{ cursor:pointer; color:var(--sub); font-size:13px; }}
</style></head>
<body><main>
<header>
  <div><h1>늘밥 · 에이전트 회사 대시보드</h1>
  <div class="sub">가족 연결형 고령자 식사 주문 서비스 · {esc(m.get("version", "v2"))} · Manager / Research / Product / Design / Dev / QA / UX / Fact-check</div></div>
  <div>{chip(status)} <span class="sub">갱신 {datetime.now().strftime('%m-%d %H:%M')} · 60초마다 새로고침</span></div>
</header>

<section class="grid">
{''.join(f'<div class="card kpi"><div class="l">{esc(l)}</div><div class="v">{esc(v)}</div><div class="d">{esc(d)}</div></div>' for l, v, d in kpis)}
</section>

<section class="two">
  <div class="card"><h2>CEO 승인 게이트 {f'· 확인 필요 {approvals_pending}건' if approvals_pending else ''}</h2><ul>{gates}</ul>
  {f'<p class="sub">게이트 브리핑:</p><ul>{brief_html}</ul>' if brief_html else ''}
  <p class="sub">승인/반려: company/ceo/approvals.md에서 상태와 피드백을 고치면 다음 사이클에 반영돼요.</p></div>
  <div class="card"><h2>에이전트별 활동</h2><div class="scroll"><table>
  <tr><th>에이전트</th><th>호출</th><th>완료</th><th>재작업</th><th>실패</th></tr>{agent_rows}</table></div></div>
</section>

<section class="card" style="margin-bottom:14px"><h2>버전별 지표 비교</h2>{compare_html}</section>

<section class="card" style="margin-bottom:14px"><h2>브라우저 e2e 화면 캡처 (390×844)</h2>{gallery_html}</section>

<section class="card" style="margin-bottom:14px"><h2>프로덕트 화면</h2>{product}</section>

<section class="card" style="margin-bottom:14px"><h2>작업 보드</h2><div class="scroll"><table>
<tr><th>ID</th><th>단계</th><th>담당</th><th>작업</th><th>상태</th><th>시도</th></tr>{board}</table></div></section>

<section class="two">
  <div class="card"><h2>산출물</h2><ul>{arts}</ul></div>
  <div class="card"><h2>최근 사이클 노트</h2><pre>{notes}</pre></div>
</section>

<section class="card"><h2>사이클 실행 기록</h2><div class="scroll"><table>
<tr><th>사이클</th><th>결과</th><th>분</th><th>턴</th><th>추정 비용</th><th>Manager 요약</th></tr>{runs}</table></div></section>
</main></body></html>"""

with open(OUT, "w", encoding="utf-8") as f:
    f.write(page)
print(f"대시보드 생성: {os.path.relpath(OUT, ROOT)}")
