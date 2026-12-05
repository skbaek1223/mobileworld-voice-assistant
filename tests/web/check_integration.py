"""T034 통합 점검: 첫 화면 → 6개 역할 데모 진입, 모든 화면 법적 고지 푸터, 세션 만료 경고, 음성 위젯 어르신 모드,
운영자 취소 사유 7개, BM.poll 첫 호출(after 없음), 나란히 보기 세 화면.
실행: scripts/run_dev.sh 8661 을 띄운 뒤  python3 tests/web/check_integration.py [http://127.0.0.1:8661] [--shots]"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8661")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
OUT = Path(__file__).with_name("check_integration_result.json")
R = {"steps": [], "pageerrors": [], "console_errors": [], "hscroll": [], "api_errors": {}}
SLOT_HOME = {"app": "/app/", "guardian": "/guardian/", "senior": "/senior/", "child": "/child/", "merchant": "/merchant/", "admin": "/admin/"}
ROLE_SLOT = {"general": "app", "guardian": "guardian", "senior": "senior", "child": "child", "merchant": "merchant", "admin": "admin"}


def step(name, ok, detail=""):
    R["steps"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(("OK   " if ok else "FAIL ") + name, detail)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def shot(pg, name):
    if SHOTS:
        pg.screenshot(path=str(CAP / f"v6_integration_{name}.png"), full_page=False)


def watch(pg):
    pg.on("pageerror", lambda e: R["pageerrors"].append(f"{pg.url}: {e}"))
    pg.on("console", lambda m: m.type == "error" and "401" not in m.text and R["console_errors"].append(f"{pg.url}: {m.text}"))

    def resp(r):
        if "/api/" in r.url and r.status >= 400:
            k = f"{r.status} {r.request.method} {re.sub(r'[0-9]+|(ord|apr|pay)_[A-Za-z0-9]+', '#', r.url.split(BASE)[-1].split('?')[0])}"
            R["api_errors"][k] = R["api_errors"].get(k, 0) + 1
    pg.on("response", resp)


def hscroll(pg, label):
    if pg.evaluate("() => document.documentElement.scrollWidth > document.documentElement.clientWidth"):
        R["hscroll"].append(label)


with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page(); watch(pg)

    # 1) 첫 화면: 역할 입구 + 데모로 둘러보기
    pg.goto(BASE + "/?stay=1"); pg.wait_for_timeout(1200)
    foot = pg.locator("[data-legal-foot]")
    step("첫 화면 푸터: 처리방침·약관·환불 링크", foot.count() == 1 and foot.locator("a[href='/shared/legal/privacy.html']").count() == 1
         and foot.locator("a[href='/shared/legal/terms.html']").count() == 1 and foot.locator("a[href='/shared/legal/refund.html']").count() == 1)
    idx = ctx.request.get(BASE + "/shared/legal/index.html").text()
    step("약관·정책 목록에 세 문서 링크", all(h in idx for h in ["privacy.html", "terms.html", "refund.html"]))
    for href in ["/shared/legal/privacy.html", "/shared/legal/terms.html", "/shared/legal/refund.html"]:
        r = ctx.request.get(BASE + href)
        step(f"법적 문서 열림 {href}", r.status == 200 and "초안" in r.text(), str(r.status))
    pg.goto(BASE + "/#/demo"); pg.wait_for_selector("[data-demo]", timeout=8000)
    accounts = pg.evaluate("() => [...document.querySelectorAll('[data-demo]')].map(b => ({id: b.dataset.demo, home: b.dataset.home, text: b.textContent.trim()}))")
    homes = sorted({a["home"] for a in accounts})
    step("데모로 둘러보기: 6개 역할 버튼", set(SLOT_HOME.values()) <= set(homes), " ".join(homes))
    hscroll(pg, "/#/demo")
    shot(pg, "index_demo")

    # 1-2) 다른 칸에 넣은 가족 번호: 409 invite_wrong_slot(번호 소모 없음) → "어르신 번호예요" → 같은 번호로 맞는 칸 들어가기
    GH = {"X-BM-Slot": "guardian", "Content-Type": "application/json"}
    ctx.request.post(BASE + "/api/auth/login", headers=GH, data=json.dumps({"login_id": "demo", "password": "demo1234"}))
    mem = ctx.request.post(BASE + "/api/family/members", headers=GH, data=json.dumps({"member_role": "senior", "display_name": "칸시험"})).json()["member"]
    code = ctx.request.post(BASE + f"/api/family/members/{mem['id']}/invite", headers=GH).json()["invite"]["code"]
    pg.goto(BASE + "/?stay=1#/code/child"); pg.wait_for_timeout(800)
    with pg.expect_response(lambda r: r.url.endswith("/api/auth/invite/redeem"), timeout=5000) as rr:
        for d in code:
            pg.click(f".bm-keypad [data-k='{d}']")
        pg.click("[data-k=ok]")
    pg.wait_for_timeout(600)
    msg = pg.locator("#code-msg").inner_text()
    step("다른 칸 가족 번호 → 409 invite_wrong_slot·'어르신 번호예요'·다시 넣기 버튼",
         rr.value.status == 409 and "어르신 번호예요" in msg and pg.locator("[data-k=retry]").count() == 1, f"{rr.value.status} {msg[:40]}")
    shot(pg, "invite_wrong_slot")
    pg.click("[data-k=retry]"); pg.wait_for_timeout(2500)
    step("같은 번호로 어르신 칸에서 들어감(번호 소모 안 됨)", "/senior/" in pg.url, pg.url.split(BASE)[-1])
    ctx.request.delete(BASE + f"/api/family/members/{mem['id']}", headers=GH)

    # 2) 역할마다 데모 버튼 한 번으로 들어가기 → 그 화면의 푸터·세션 경고 도우미
    seen_homes = set()
    for a in accounts:
        if a["home"] in seen_homes:
            continue
        seen_homes.add(a["home"])
        pg.goto(BASE + "/#/demo"); pg.wait_for_selector("[data-demo]", timeout=8000)
        pg.click(f"[data-demo='{a['id']}']")
        try:
            pg.wait_for_url(re.compile(re.escape(BASE + a["home"])), timeout=8000)
        except Exception:
            pass
        pg.wait_for_timeout(2500)
        path = pg.url.split(BASE)[-1]
        landed = path.startswith(a["home"])
        foot = pg.locator("[data-legal-foot]")
        links = foot.locator("a[href^='/shared/legal/']").count() if foot.count() else 0
        if a["home"] == "/senior/":  # 어르신: 선택지 3개 규칙(C9) 때문에 '약관·정책 보기' 링크 하나 → 목록 쪽에 세 문서
            links = 3 if foot.locator("a[href='/shared/legal/index.html']").count() == 1 else 0
        txt = foot.first.inner_text() if foot.count() else ""
        guard = pg.evaluate("() => !!window.BMSession")
        step(f"데모 진입 {a['home']} ({a['text'][:12]})", landed and foot.count() == 1 and links == 3 and ("시연용" in txt) and guard,
             f"url={path} 푸터={foot.count()} 링크={links} guard={guard}")
        hscroll(pg, a["home"])
        if a["home"] in ("/senior/", "/merchant/", "/admin/", "/child/"):
            foot.first.scroll_into_view_if_needed(); shot(pg, "footer_" + a["home"].strip("/"))

    # 3) 세션 만료 경고: 어르신·보호자·일반에서 '안 써서 끝남' 4분 전 → [계속 쓰기] → /api/me 로 연장, 닫힘
    for home in ["/senior/", "/guardian/", "/app/"]:
        pg.goto(BASE + home); pg.wait_for_timeout(2000)
        me = pg.evaluate("() => BM.api('GET', '/api/me')")
        now = datetime.now(timezone.utc)
        fake = dict(me); fake["session"] = dict(me["session"], idle_expires_at=iso(now + timedelta(minutes=4)), expires_at=iso(now + timedelta(hours=10)))
        pg.evaluate("(m) => BMSession.check(m)", fake)
        dlg = pg.locator(".bm-session-warn [role=alertdialog]")
        vis = dlg.count() == 1 and dlg.is_visible()
        txt = dlg.inner_text() if vis else ""
        if home == "/senior/":
            fs = pg.evaluate("() => parseFloat(getComputedStyle(document.querySelector('.bm-session-warn .bm-sheet__desc')).fontSize)")
            step("세션 경고(어르신) 글자 22px 이상", fs >= 22, f"{fs}px")
            shot(pg, "session_warn_senior")
        focus_in = pg.evaluate("() => !!document.activeElement.closest('.bm-session-warn')")
        with pg.expect_response(lambda r: r.url.endswith("/api/me") and r.request.method == "GET", timeout=5000) as rr:
            pg.click(".bm-session-warn [data-sw=keep]")
        pg.wait_for_timeout(500)
        step(f"세션 경고 {home}: 안내→계속 쓰기→연장", vis and "계속 쓰기" in txt and "분쯤 뒤에" in txt and focus_in and rr.value.status == 200
             and pg.locator(".bm-session-warn").count() == 0, txt.replace("\n", " ")[:70])
    # 무조건 끝나는 시각 + 데모 세션 → 같은 데모 계정으로 다시 들어가기
    pg.goto(BASE + "/guardian/"); pg.wait_for_timeout(1500)
    me = pg.evaluate("() => BM.api('GET', '/api/me')")
    now = datetime.now(timezone.utc)
    fake = dict(me); fake["session"] = dict(me["session"], kind="demo", expires_at=iso(now + timedelta(minutes=3)), idle_expires_at=iso(now + timedelta(hours=5)))
    pg.evaluate("(m) => BMSession.check(m)", fake)
    txt = pg.locator(".bm-session-warn").inner_text()
    with pg.expect_response(lambda r: r.url.endswith("/api/auth/demo-login"), timeout=5000) as rr:
        pg.click(".bm-session-warn [data-sw=keep]")
    pg.wait_for_timeout(500)
    step("세션 경고(무조건 만료·데모): 같은 데모 계정으로 다시 들어가기", "데모 사용 시간" in txt and rr.value.status == 200 and pg.locator(".bm-session-warn").count() == 0, str(rr.value.status))
    # 무조건 만료·비밀번호 세션 → 늘릴 수 없다고 정직하게(계속 쓰기 버튼 없음)
    fake["session"] = dict(fake["session"], kind="password")
    pg.evaluate("(m) => BMSession.check(m)", fake)
    n_keep = pg.locator(".bm-session-warn [data-sw=keep]").count()
    txt = pg.locator(".bm-session-warn").inner_text()
    pg.click(".bm-session-warn [data-sw=close]")
    step("세션 경고(무조건 만료·비밀번호): 연장 버튼 없이 다시 로그인 안내", n_keep == 0 and "늘릴 수 없어서" in txt)
    # 먼 시각이면 안내 없음
    fake["session"] = dict(fake["session"], expires_at=iso(now + timedelta(hours=3)), idle_expires_at=iso(now + timedelta(hours=2)))
    pg.evaluate("(m) => BMSession.check(m)", fake)
    step("세션 경고: 5분보다 많이 남으면 안 뜸", pg.locator(".bm-session-warn").count() == 0)

    # 4) 음성 위젯: 어르신 모드(22px 이상·입력칸 없음) / 보호자 기존대로(입력칸 있음)
    for slot in ["senior", "guardian"]:
        pg.goto(BASE + f"/shared/voice/demo.html?slot={slot}"); pg.wait_for_timeout(1500)
        info = pg.evaluate("""() => { const r = document.getElementById('voice').shadowRoot; const cs = (e) => parseFloat(getComputedStyle(e).fontSize);
            const vis = (e) => e && !e.hidden && getComputedStyle(e).display !== 'none';
            const fs = [...r.querySelectorAll('button, .note, .log')].filter(vis).map(cs);
            const form = r.querySelector('form');
            return { formVisible: vis(form), minFont: Math.min(...fs), senior: window.voiceWidget.senior, note: r.querySelector('.note').textContent }; }""")
        if slot == "senior":
            step("음성 위젯 어르신 모드: 입력칸 숨김·글자 22px 이상", not info["formVisible"] and info["minFont"] >= 22 and info["senior"], json.dumps(info, ensure_ascii=False))
            shot(pg, "voice_senior")
        else:
            step("음성 위젯 보호자: 입력칸 그대로", info["formVisible"] and not info["senior"], json.dumps(info, ensure_ascii=False))
    # 어르신 화면에서 [말하기] (키 없으면 '준비 중' 안내, 있으면 위젯)
    pg.goto(BASE + "/senior/"); pg.wait_for_timeout(1500)
    pg.click("[data-act=voice]"); pg.wait_for_timeout(1500)
    host = pg.locator("#voice-host")
    if host.count():
        inp = pg.evaluate("() => { const f = document.getElementById('voice-host').shadowRoot.querySelector('form'); return !f.hidden; }")
        step("어르신 화면 말하기: 위젯 붙음·입력칸 없음", not inp)
    else:
        t = pg.locator("#sheet-host").inner_text()
        step("어르신 화면 말하기: 음성 키 없음 → 준비 중 안내(정직)", "준비 중" in t or "어려워요" in t or "동의" in t, t.replace("\n", " ")[:60])
    shot(pg, "senior_voice_sheet")

    # 5) BM.poll: 첫 호출은 after 없이(지난 이벤트 안 받음), 그다음 after=<last_id>
    evs = []
    pg2 = ctx.new_page(); watch(pg2)
    pg2.on("request", lambda q: "/api/events" in q.url and evs.append(q.url.split("/api/events")[-1]))
    pg2.goto(BASE + "/guardian/"); pg2.wait_for_timeout(8000)
    after0 = [e for e in evs if re.search(r"after=0(&|$)", e)]
    step("BM.poll: after=0 호출 없음, 첫 호출에 after 없음", evs and evs[0] == "" and not after0 and any("after=" in e for e in evs[1:]), " | ".join(evs[:4]))
    pg2.close()

    # 6) 운영자 취소 사유 7개(서버 기준) — 일반 데모 계정으로 데모 가게 테스트 주문 1건을 만들어 둔다(결제 전)
    AH = {"X-BM-Slot": "app", "Content-Type": "application/json"}
    oid = None
    try:
        rs = ctx.request.get(BASE + "/api/restaurants?limit=50", headers=AH).json()["restaurants"]
        rid = next(r["id"] for r in rs if r.get("is_demo"))
        mid = next(m["id"] for m in ctx.request.get(BASE + f"/api/restaurants/{rid}", headers=AH).json()["menus"] if m.get("orderable"))
        ctx.request.post(BASE + "/api/cart/quick", headers=AH, data=json.dumps({"menu_id": mid}))
        ctx.request.put(BASE + "/api/cart", headers=AH, data=json.dumps({"fulfillment": "pickup"}))
        o = ctx.request.post(BASE + "/api/orders", headers=dict(AH, **{"Idempotency-Key": "t034-" + datetime.now().strftime("%H%M%S%f")}),
                             data=json.dumps({"confirm": True, "acknowledge_unknown_allergy": True}))
        oid = o.json()["order"]["id"]
    except Exception as e:  # noqa: BLE001
        print("주문 만들기 실패", e)
    pg.goto(BASE + "/admin/"); pg.wait_for_timeout(1500)
    if pg.locator("[data-demo-user]").count():
        pg.click("[data-demo-user]")
    pg.wait_for_selector("#nav [data-tab]", timeout=8000)
    pg.click("#nav [data-tab=orders]"); pg.wait_for_timeout(2000)
    sel = f"[data-od='{oid}']" if oid and pg.locator(f"[data-od='{oid}']").count() else "[data-od]"
    if pg.locator(sel).count():
        pg.locator(sel).first.click(); pg.wait_for_timeout(1500)
        btn = pg.locator("[data-x=cancel]")
        if btn.count():
            btn.first.click(); pg.wait_for_timeout(800)
            opts = pg.evaluate("() => [...document.querySelectorAll('select[name=reason_code] option')].map(o => o.value)")
            want = ["customer_request", "store_issue", "delivery_issue", "payment_issue", "duplicate", "test_cleanup", "etc"]
            step("운영자 취소 사유 = 서버 7개", sorted(opts) == sorted(want), ",".join(opts))
            shot(pg, "admin_cancel_reasons")
            pg.keyboard.press("Escape")
        else:
            step("운영자 취소 사유 = 서버 7개", False, "취소할 수 있는 주문이 없음(먼저 check_app/guardian 실행)")
    else:
        step("운영자 취소 사유 = 서버 7개", False, "주문 없음(먼저 check_app/guardian 실행)")

    # 7) 나란히 보기(D37 세로 2분할): 데모로 두 화면 → 보호자·어르신 iframe 이 각자 로그인 상태, [어린이] 토글 → 어린이 칸
    pw_ctx = b.new_context(viewport={"width": 1400, "height": 1000}, locale="ko-KR")
    sp = pw_ctx.new_page(); watch(sp)
    sp.goto(BASE + "/split.html"); sp.wait_for_timeout(1000)
    sp.click("#demo-all"); sp.wait_for_timeout(5000)
    def split_frames():
        fr = {}
        for fid in ["f-guardian", "f-right"]:
            fr[fid] = sp.evaluate(f"() => document.getElementById('{fid}').contentWindow.location.pathname")
            fr[fid + "_foot"] = sp.frame_locator("#" + fid).locator("[data-legal-foot]").count()
        fr["logged"] = sp.evaluate("""() => ['f-guardian','f-right'].map(id => { const d = document.getElementById(id).contentDocument; return !!d && !d.querySelector('form[data-login], #login, [data-route=login]') && !/로그인/.test((d.querySelector('h1')||{}).textContent||''); })""")
        return fr
    frames = split_frames()
    ok = frames["f-guardian"] == "/guardian/" and frames["f-right"] == "/senior/" and sp.locator("iframe").count() == 2
    step("나란히 보기: 보호자·어르신 두 화면 동시·각자 로그인", ok and all(frames["logged"]) and frames["f-guardian_foot"] == 1 and frames["f-right_foot"] == 1, json.dumps(frames, ensure_ascii=False))
    sp.click("#pick [data-who=child]"); sp.wait_for_timeout(4000)
    frames = split_frames()
    step("나란히 보기: [어린이] 토글 → 보호자·어린이 각자 로그인", frames["f-guardian"] == "/guardian/" and frames["f-right"] == "/child/" and all(frames["logged"]), json.dumps(frames, ensure_ascii=False))
    if SHOTS:
        sp.screenshot(path=str(CAP / "v6_integration_split.png"))
    b.close()

fails = [s for s in R["steps"] if not s["ok"]]
print(f"\n가로 스크롤 {len(R['hscroll'])} {R['hscroll']}")
print(f"자바스크립트 오류 {len(R['pageerrors'])} {R['pageerrors'][:3]}")
print(f"콘솔 오류 {len(R['console_errors'])} {R['console_errors'][:3]}")
print(f"API 4xx/5xx {json.dumps(R['api_errors'], ensure_ascii=False)}")
print(f"단계 {len(R['steps'])} · 실패 {len(fails)}")
OUT.write_text(json.dumps(R, ensure_ascii=False, indent=1))
sys.exit(1 if fails or R["pageerrors"] or R["hscroll"] else 0)
