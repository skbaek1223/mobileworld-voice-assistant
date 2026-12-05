#!/usr/bin/env python3
"""어린이 화면(web/child/) 브라우저 점검 — T031 작성, T038(D30 아동 간편 주문·D32 별점)로 갱신, frontend-engineer.

아동 UX 문서(docs/05_child_ux_requirements.md 7절) T-1~T-17 중 화면으로 확인할 수 있는 T-11~T-16 과
공통 항목(가로 스크롤·대비·제목·콘솔)을 실제 렌더 결과로 잰다. T-1~T-10 은 서버 통합 테스트 몫이고, T-17(아동 사용성 평가)은 사람 참여자가 없어 미실시.
먼저 서버를 띄운다:  scripts/run_dev.sh 8664
사용:  python3 tests/web/check_child.py [--base http://127.0.0.1:8664] [--shots]

  A. 실제 서버: 데모 아이(미취학 '별', 저학년 '하늘')로 로그인해 첫 화면.
  A2. 실제 서버 간편 주문(D30): 추천 카드 → POST /api/cart/quick → 확인 → POST /api/orders → 주문 상태.
      하늘: 한도 안 바로 주문(→ 안 먹을래요 취소), 별: 보호자가 '주문마다 내 허락 받기'를 켠 뒤 → 물어보고 있어요 → 보호자 승인 → 좋대요(폴링).
  B. 계약 모양 모의 응답(page.route, 테스트 안에서만): 고르기·확인·물어보고 있어요·거절·시간 지남·준비 중·도착 → 얼굴 별점 0~5(POST rating, 글 없음),
     review.prompt 이벤트 → 별점 화면, 409 한도 문구, 쉬는 시간, 빈 목록.
     **화면 코드에는 가짜 데이터가 없다.**
"""
import argparse, json, os, re, sys, time
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8664")
ap.add_argument("--shots", action="store_true")
args = ap.parse_args()
BASE = args.base.rstrip("/")
SHOT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "06_design_captures")
SHOT_PREFIX = "v6_d30_child_"

MEASURE = r"""
() => {
  const R = {}; const de = document.documentElement;
  R.scrollWidth = de.scrollWidth; R.clientWidth = de.clientWidth;
  const vis = (el) => { if (!el || el.nodeType !== 1) return false; const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden' || e.hidden) return false; if (e !== el && parseFloat(cs.opacity) === 0) return false; } return true; };
  const srOnly = (el) => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.position === 'absolute' && (cs.clipPath !== 'none' || cs.clip !== 'auto')) return true; } return false; };
  const sheetOpen = !!document.querySelector('#sheet-host:not([hidden])');
  const inScope = (el) => !sheetOpen || el.closest('#sheet-host');
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const texts = [];
  for (let n = tw.nextNode(); n; n = tw.nextNode()) { if (!n.nodeValue.trim()) continue; const p = n.parentElement;
    if (!p || ['SCRIPT','STYLE'].includes(p.tagName) || !vis(p) || srOnly(p)) continue; texts.push({ p, t: n.nodeValue.trim().slice(0, 30) }); }
  R.minFont = Math.min(...texts.map(x => parseFloat(getComputedStyle(x.p).fontSize)));
  const rgb = (s) => (s.match(/[\d.]+/g) || [0,0,0]).map(Number);
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
  const bgOf = (el) => { for (let e = el; e; e = e.parentElement) { const cs = getComputedStyle(e); const c = rgb(cs.backgroundColor); const a = c.length > 3 ? c[3] : 1; if (a >= 0.99) return c; if (a > 0.01) return null; } return [255,255,255]; };
  R.contrastMin = 99; R.contrastViol = [];
  texts.forEach(x => { const bg = bgOf(x.p); if (!bg) return; const fg = rgb(getComputedStyle(x.p).color); const l1 = lum(fg), l2 = lum(bg);
    const cr = (Math.max(l1,l2) + .05) / (Math.min(l1,l2) + .05); R.contrastMin = Math.min(R.contrastMin, cr); if (cr < 4.5) R.contrastViol.push(x.t); });
  R.contrastMin = Math.round(R.contrastMin * 100) / 100;
  const SEL = 'a[href], button, input, select, textarea, [role=button], [role=link], [tabindex]:not([tabindex="-1"])';
  const clk = [...document.querySelectorAll(SEL)].filter(el => vis(el) && inScope(el) && el.id !== 'main');
  R.clickables = clk.length;
  R.minTouch = Math.min(...clk.map(el => { const r = el.getBoundingClientRect(); return Math.min(r.width, r.height); }).concat([999]));
  R.touch44 = clk.filter(el => { const r = el.getBoundingClientRect(); return r.width < 44 || r.height < 44; }).map(el => el.textContent.trim().slice(0, 12));
  R.touch76 = clk.filter(el => { const r = el.getBoundingClientRect(); return r.width < 76 || r.height < 76; }).map(el => el.textContent.trim().slice(0, 12));
  R.pickCards = [...document.querySelectorAll('.bm-pick-card')].filter(vis).length;
  // T-11 외부 링크·광고·타이머
  R.externalLinks = [...document.querySelectorAll('a[href]')].filter(a => { try { return new URL(a.href).origin !== location.origin; } catch (e) { return true; } }).map(a => a.href);
  R.inputs = [...document.querySelectorAll('input, textarea, select, [contenteditable]')].filter(vis).length;
  R.thirdPartyScripts = [...document.scripts].filter(s => s.src && new URL(s.src).origin !== location.origin).length;
  R.listen = [...document.querySelectorAll('.bm-listen')].filter(vis).length;
  R.watch = /볼 수 있어요/.test(document.body.innerText);
  R.text = document.body.innerText;
  R.h1 = [...document.querySelectorAll('h1')].filter(vis).map(h => h.textContent.trim());
  R.lang = de.lang; R.wordBreak = getComputedStyle(document.body).wordBreak;
  R.brokenImg = [...document.images].filter(im => vis(im) && im.complete && im.naturalWidth === 0).map(im => im.getAttribute('src'));
  R.noName = clk.filter(el => !(el.getAttribute('aria-label') || el.textContent.trim())).length;
  return R;
}
"""
FORBID = re.compile(r"주문하기|결제|카드|남은 시간|초 남|분 남|서둘러|한정|인기|곧 품절|지금 안 먹으면|포인트|스티커|보상|안 돼요|나쁜|안전해요|광고")
PRICE = re.compile(r"\d[\d,]*\s*원")
results, shots = {}, []


def rec(cid, scene, ok, memo=""):
    results.setdefault(cid, []).append((scene, ok, memo))


def measure(page, scene, pre=True, expect_watch=True, pick_screen=False):
    page.wait_for_timeout(250)
    m = page.evaluate(MEASURE)
    rec("C3 가로 스크롤", scene, m["scrollWidth"] <= m["clientWidth"], f"{m['scrollWidth']}/{m['clientWidth']}")
    rec("C5 대비", scene, not m["contrastViol"], f"최저 {m['contrastMin']}, 4.5 미만 {len(m['contrastViol'])}")
    rec("C17 제목·언어", scene, len(m["h1"]) == 1 and m["lang"] == "ko" and m["wordBreak"] == "keep-all", f"h1={m['h1']}")
    rec("C15 이름·그림", scene, m["noName"] == 0 and not m["brokenImg"], f"이름 없음 {m['noName']}, 깨진 그림 {m['brokenImg']}")
    rec("T-11 외부 링크·광고·타이머·금지 문구", scene, not m["externalLinks"] and m["thirdPartyScripts"] == 0 and not FORBID.findall(m["text"]),
        f"외부 링크 {len(m['externalLinks'])}, 외부 스크립트 {m['thirdPartyScripts']}, 금지 낱말 {FORBID.findall(m['text'])}")
    lim = 4 if pre else 6
    rec("T-12 버튼 크기·선택지 수", scene, not m["touch44"] and (not pick_screen or m["pickCards"] <= lim),
        f"누르는 요소 {m['clickables']}개, 최소 변 {round(m['minTouch'])}px, 44 미만 {m['touch44']}, 76(약 2cm) 미만 {len(m['touch76'])}, 그림 카드 {m['pickCards']}/{lim}")
    rec("T-13 듣기 버튼·입력칸 없음", scene, m["listen"] >= 1 and m["inputs"] == 0, f"다시 듣기 {m['listen']}, 입력칸 {m['inputs']}")
    if expect_watch:
        rec("T-14 보호자가 볼 수 있음 표시", scene, m["watch"], "")
    rec("T-15 '주문하기·결제' 없음 / 금액·한도 없음(D33·D35)", scene, not re.search(r"주문하기|결제|한도", m["text"]) and not PRICE.search(m["text"]), f"금액 글자 {PRICE.findall(m['text'])} 한도 글자 {re.findall(r'[^ ]*한도[^ ]*', m['text'])}")
    rec("T-16 테스트 표시", scene, "연습" in m["text"] or "테스트" in m["text"], "")
    return m


def shot(page, name):
    if not args.shots:
        return
    os.makedirs(SHOT_DIR, exist_ok=True)
    p = os.path.join(SHOT_DIR, f"{SHOT_PREFIX}{name}.png"); page.screenshot(path=p, full_page=True)
    shots.append(os.path.relpath(p, os.path.join(os.path.dirname(__file__), "..", "..")))


def login(br, name=None, role="child", w=390, h=844, slot=None):
    slot = slot or ("guardian" if role == "guardian" else "child")
    ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, locale="ko-KR")
    accts = ctx.request.get(BASE + "/api/auth/demo-accounts").json()["accounts"]
    uid = next(a["user_id"] for a in accts if a["role"] == role and (name is None or a["display_name"] == name))
    r = ctx.request.post(BASE + "/api/auth/demo-login", headers={"X-BM-Slot": slot}, data={"user_id": uid}); assert r.ok, r.text()
    return ctx


def watch(page, store):
    page.on("console", lambda msg: store["console"].append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: store["pageerror"].append(str(exc)))
    page.on("response", lambda r: store["bad"].append((r.status, r.request.method, r.url.replace(BASE, ""))) if r.status >= 400 else None)


REST = {"id": 900, "name": "데모 분식", "is_demo": True}
MENUS = [{"id": 800 + i, "name": n, "restaurant_name": REST["name"], "restaurant": REST, "image_url": f"/shared/img/sample_menus/{img}.jpg", "image_is_example": True,
          "price": 6000, "reason": "엄마 아빠가 골라 준 음식이야"}
         for i, (n, img) in enumerate([("단호박죽", "m05"), ("잔치국수", "m11"), ("소불고기", "m09"), ("고등어구이", "m02"), ("전복죽", "m04"), ("들깨미역국", "m01")])]
GH = {"X-BM-Slot": "guardian"}


def gapi(g, method, path, body=None, idem=False):
    h = dict(GH)
    if idem:
        h["Idempotency-Key"] = "t038-" + str(time.time())
    r = g.request.fetch(BASE + path, method=method, headers=h, data=body)
    try:
        return r.status, r.json()
    except Exception:
        return r.status, None


def cleanup_kids(g, kids):
    """앞선 실행이 남긴 아이 진행 중 주문·승인 대기를 보호자가 정리한다(실제 API)."""
    st, pend = gapi(g, "GET", "/api/approvals?status=pending")
    for a in ((pend or {}).get("approvals") or []):
        gapi(g, "POST", f"/api/approvals/{a['id']}/reject", {"reason_code": "etc"}, idem=True)
    for m in kids.values():
        st, act = gapi(g, "GET", f"/api/orders/active?for_user_id={m['user_id']}")
        for o in ((act or {}).get("orders") or []):
            gapi(g, "POST", f"/api/orders/{o['id']}/cancel", {"reason_code": "etc"}, idem=True)


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        print("== A. 실제 서버 첫 화면 ==")
        for name, pre in (("별", True), ("하늘", False)):
            store = {"console": [], "pageerror": [], "bad": []}
            ctx = login(br, name); page = ctx.new_page(); watch(page, store)
            page.goto(BASE + "/child/"); page.wait_for_load_state("networkidle"); page.wait_for_timeout(600)
            txt = page.locator("main").inner_text().replace("\n", " ")
            strip = page.locator("#teststrip").inner_text()
            rec("흐름", f"A {name}({'미취학' if pre else '저학년'}) 첫 화면", any(k in txt for k in ("준비 중", "뭐 먹고 싶어요", "고른 음식", "고를 음식", "물어보고", "좋아요", "좋대요", "맛이 어땠어요", "쉬는 시간")), txt[:70])
            rec("흐름", f"A {name} 테스트 띠 문구", strip == ("이건 연습이에요. 진짜 음식은 안 와요." if pre else "테스트 주문이에요. 실제 음식은 배달되지 않아요."), strip)
            measure(page, f"A {name} 첫 화면", pre=pre); shot(page, f"real_{'pre' if pre else 'lower'}")
            cons = [c for c in store["console"] if "Failed to load resource" not in c]
            other = [b for b in store["bad"] if not (b[0] == 404 and b[2].startswith("/api/"))]
            rec("C20 콘솔·응답", f"A {name}", not cons and not store["pageerror"] and not other, f"콘솔 {len(cons)}, 페이지 오류 {len(store['pageerror'])}, 그 밖 4xx/5xx {other}")
            ctx.close()
        c = br.new_context(); p = c.new_page(); p.goto(BASE + "/child/"); p.wait_for_timeout(1500)
        rec("흐름", "A 로그인 없음 → /?next=/child/", "/?next=" in p.url, p.url.replace(BASE, "")); c.close()
        c = login(br, role="senior"); p = c.new_page(); p.goto(BASE + "/child/"); p.wait_for_timeout(1200)
        rec("흐름", "A 어르신 세션 → 볼 수 없어요", "볼 수 없어요" in p.locator("main").inner_text(), ""); c.close()

        print("== A2. 실제 서버 간편 주문(D30) ==")
        g = login(br, role="guardian")
        st, fam = gapi(g, "GET", "/api/family")
        kids = {m["display_name"]: m for m in (fam or {}).get("members", []) if m["member_role"] == "child"}
        rec("흐름", "A2 데모 가족 아이 2명(하늘·별)", {"하늘", "별"} <= set(kids), f"아이 {sorted(kids)}")
        cleanup_kids(g, kids)
        for name, pre, ask in (("하늘", False, False), ("별", True, True)):
            m = kids.get(name)
            if not m:
                continue
            st, lim = gapi(g, "GET", f"/api/family/members/{m['id']}/limits")
            L = (lim or {}).get("limits") or {}
            key = "require_approval_each_order" if "require_approval_each_order" in L else "always_require_approval"
            st_put, _ = gapi(g, "PUT", f"/api/family/members/{m['id']}/limits", {key: ask})
            rec("흐름", f"A2 {name} 보호자 '주문마다 내 허락 받기' {'켬' if ask else '끔'}(PUT limits.{key})", st_put == 200, f"HTTP {st_put}, 허용 메뉴 {len(L.get('allowed_menu_ids') or [])}개")
            store = {"console": [], "pageerror": [], "bad": []}
            ctx = login(br, name); page = ctx.new_page(); watch(page, store)
            page.goto(BASE + "/child/#pick"); page.wait_for_load_state("networkidle"); page.wait_for_timeout(500)
            n = page.locator(".bm-pick-card").count()
            if not n:
                rec("흐름", f"A2 {name} 추천 카드", False, page.locator("main").inner_text()[:60].replace("\n", " ")); ctx.close(); continue
            rec("흐름", f"A2 {name} 추천 카드(허용 메뉴만)", 1 <= n <= (4 if pre else 6), f"{n}장")
            measure(page, f"A2 {name} 고르기(실제)", pre=pre, pick_screen=True); shot(page, f"pick_real_{'pre' if pre else 'lower'}")
            page.locator(".bm-pick-card").first.click()
            page.wait_for_url(re.compile(r"#(confirm|end)"), timeout=8000); page.wait_for_timeout(500)
            txt = page.locator("main").inner_text().replace("\n", " ")
            want_btn = "물어볼래요" if ask else "이거 먹을래요"
            rec("흐름", f"A2 {name} 누르기 → 확인 화면(cart/quick)", "#confirm" in page.url and want_btn in txt, page.url.split("#")[-1] + " / " + txt[:60])
            if "#confirm" not in page.url:
                ctx.close(); continue
            measure(page, f"A2 {name} 확인(실제)", pre=pre); shot(page, f"confirm_real_{'pre' if pre else 'lower'}")
            page.get_by_role("button", name=want_btn).click()
            page.wait_for_url(re.compile(r"#(order|end)/"), timeout=10000); page.wait_for_timeout(800)
            txt = page.locator("main").inner_text().replace("\n", " ")
            oid = page.url.split("/")[-1] if "#order/" in page.url else None
            o = (gapi(g, "GET", f"/api/orders/{oid}")[1] or {}).get("order", {}) if oid else {}
            if ask:
                rec("흐름", f"A2 {name} 주문 → 물어보고 있어요(awaiting_approval)", o.get("status") == "awaiting_approval" and "물어보고 있어요" in txt, f"서버 {o.get('status')} / {txt[:50]}")
                measure(page, f"A2 {name} 물어보고 있어요(실제)", pre=pre); shot(page, "asking_real_pre")
                st, aps = gapi(g, "GET", "/api/approvals?status=pending")
                mine = [a for a in ((aps or {}).get("approvals") or []) if a.get("order_id") == oid]
                if mine:
                    t0 = time.time(); ar = gapi(g, "POST", f"/api/approvals/{mine[0]['id']}/approve", None, idem=True)
                    try:
                        page.wait_for_selector("h1:has-text('좋대요')", timeout=12000); dt = time.time() - t0
                        rec("흐름", f"A2 {name} 보호자 승인 → 좋대요(폴링)", dt <= 10, f"{dt:.1f}초 (승인 응답 {ar[0]})")
                        measure(page, f"A2 {name} 좋대요(실제)", pre=pre); shot(page, "approved_real_pre")
                    except Exception:
                        rec("흐름", f"A2 {name} 보호자 승인 → 좋대요(폴링)", False, f"12초 안에 안 바뀜(승인 응답 {ar[0]} {json.dumps(ar[1], ensure_ascii=False)[:80]}) " + page.locator("main").inner_text()[:50].replace("\n", " "))
                else:
                    rec("흐름", f"A2 {name} 보호자 승인 요청 찾기", False, f"approvals HTTP {st}")
            else:
                ok = o.get("status") in ("paid", "accepted", "cooking", "ready", "delivering", "delivered") and ("좋아요" in txt or "준비" in txt)
                rec("흐름", f"A2 {name} 한도 안 → 승인 없이 바로 주문(결제됨)", ok, f"서버 {o.get('status')} / {txt[:50]}")
                measure(page, f"A2 {name} 주문 상태(실제)", pre=pre); shot(page, "ordered_real_lower")
                if page.get_by_role("button", name="안 먹을래요").count():
                    page.get_by_role("button", name="안 먹을래요").click(); page.wait_for_selector("#sheet-host:not([hidden])")
                    page.get_by_role("button", name="네, 그만할래요").click(); page.wait_for_selector("h1:has-text('그만했어요')", timeout=8000)
                    st2 = (gapi(g, "GET", f"/api/orders/{oid}")[1] or {}).get("order", {}).get("status")
                    rec("흐름", f"A2 {name} 안 먹을래요 → 서버 주문 취소", st2 == "canceled", f"서버 status={st2}")
                else:
                    rec("흐름", f"A2 {name} 안 먹을래요(접수 전 취소)", True, f"취소 버튼 없음 — 서버 cancel_mode={o.get('cancel_mode')}(가게가 이미 받음)")
            cons = [c for c in store["console"] if "Failed to load resource" not in c]
            rec("C20 콘솔·응답", f"A2 {name}", not cons and not store["pageerror"] and not store["bad"], f"콘솔 {cons[:2]}, 4xx/5xx {store['bad']}")
            ctx.close()
            gapi(g, "PUT", f"/api/family/members/{m['id']}/limits", {key: False})
        cleanup_kids(g, kids)
        g.close()

        print("== B. 계약 모양 모의 응답(page.route) ==")
        for name, pre in (("별", True), ("하늘", False)):
            store = {"console": [], "pageerror": [], "bad": []}
            ctx = login(br, name); page = ctx.new_page(); watch(page, store)
            S = {"reco": {"cards": MENUS[:3], "more": MENUS[3:], "log_id": 1, "disclaimer": ""}, "menus": {"menus": MENUS, "orderable_now": True, "is_test": True},
                 "quick_error": None, "ask": True, "status": "awaiting_approval", "posts": [], "cancels": 0, "reviews": [], "pending": [], "event": None, "ev_sent": False}

            def order(st):
                step = {"paid": 0, "cooking": 1, "delivering": 2, "delivered": 3}.get(st)
                return {"id": "ord_c1", "status": st, "status_label": {"paid": "가게에 주문을 보냈어요", "delivered": "음식이 도착했어요"}.get(st, st), "timeline_step": step,
                        "is_active": st not in ("delivered", "canceled", "approval_rejected", "approval_expired"), "is_test": True, "fulfillment": "delivery",
                        "restaurant": REST, "items": [{"menu_id": MENUS[0]["id"], "name": MENUS[0]["name"], "quantity": 1}], "cancel_mode": "direct" if st in ("awaiting_approval", "paid") else "none",
                        "history": [{"status": "awaiting_approval"}] if S["ask"] else [], "review_id": None, "created_at": "2026-12-05T03:00:00.000Z"}

            def h(route):
                req = route.request; u = req.url.replace(BASE, ""); m = req.method
                J = lambda d, s=200: route.fulfill(status=s, content_type="application/json", body=json.dumps(d, ensure_ascii=False))
                if u.startswith("/api/events"):
                    if "after=" in u and S["event"] and not S["ev_sent"]:
                        S["ev_sent"] = True; return J({"events": [S["event"]], "last_id": 999, "has_more": False})
                    return J({"events": [], "last_id": 998, "has_more": False, "poll_interval_ms": 3000})
                if u.startswith("/api/recommendations"): return J(S["reco"])
                if u.startswith("/api/child/menus"): return J(S["menus"])
                if u.startswith("/api/child/requests"): return J({"requests": []})
                if u.startswith("/api/reviews/pending"): return J({"orders": S["pending"]})
                if u == "/api/cart/quick":
                    if S["quick_error"]: return J({"error": S["quick_error"]}, 409)
                    mid = json.loads(req.post_data)["menu_id"]; mn = next(x for x in MENUS if x["id"] == mid)
                    return J({"cart": {"items": [{"menu_id": mid, "name": mn["name"], "quantity": 1, "line_amount": 6000}], "restaurant": REST, "amounts": {"total_amount": 8000},
                                       "checks": {"can_order": True, "problems": []}, "limit": {"allowed": True, "requires_approval": S["ask"], "approval_reasons": ["child_always"] if S["ask"] else []}, "is_test": True}})
                if u == "/api/orders" and m == "POST":
                    S["posts"].append({"key": req.headers.get("idempotency-key"), "body": json.loads(req.post_data)})
                    return J({"order": order(S["status"]), "next": {"action": "wait_approval" if S["ask"] else "none"}}, 201)
                if u.startswith("/api/orders/active"): return J({"orders": []})
                if u == "/api/orders/ord_c1/cancel": S["cancels"] += 1; S["status"] = "canceled"; return J({"order": order("canceled"), "result": "canceled"})
                if u == "/api/orders/ord_c1/review":
                    S["reviews"].append(json.loads(req.post_data)); return J({"review": {"id": 1, "rating": S["reviews"][-1]["rating"]}}, 201)
                if u.startswith("/api/orders/ord_c1"): return J({"order": order(S["status"])})
                return route.continue_()
            page.route(re.compile(r".*/api/(events|recommendations|child|reviews|cart|orders).*"), h)
            tag = "pre" if pre else "lower"
            page.goto(BASE + "/child/#pick"); page.wait_for_selector(".bm-pick-card")
            measure(page, f"B {name} 고르기", pre=pre, pick_screen=True); shot(page, f"pick_{tag}")
            why = page.locator(".ch-why").count()
            rec("흐름", f"B {name} 카드 이유 문구({'미취학은 그림만' if pre else '저학년은 아이 말투 이유'})", why == (0 if pre else 6), f"이유 줄 {why}")
            if pre:
                page.get_by_role("button", name="다음").click(); page.wait_for_timeout(300)
                rec("흐름", "B 별 다음 쪽(4개씩)", page.locator(".bm-pick-card").count() == 2, f"둘째 쪽 카드 {page.locator('.bm-pick-card').count()}개")
                page.get_by_role("button", name="이전").click(); page.wait_for_timeout(300)
            # 확인 → 물어볼래요 → 물어보고 있어요
            page.locator(".bm-pick-card").first.click(); page.wait_for_selector("text=물어볼래요")
            measure(page, f"B {name} 확인(허락 필요)", pre=pre); shot(page, f"confirm_{tag}")
            page.get_by_role("button", name="물어볼래요").click(); page.wait_for_selector("h1:has-text('물어보고 있어요')")
            p0 = S["posts"][-1] if S["posts"] else {}
            rec("흐름", f"B {name} 주문 1건(confirm, 멱등키)", len(S["posts"]) == 1 and p0.get("body") == {"confirm": True} and bool(p0.get("key")), f"{p0}")
            t = page.locator(".bm-state__title").inner_text()
            rec("흐름", f"B {name} 물어보고 있어요 문구", "물어보고 있어요" in t, t)
            measure(page, f"B {name} 물어보고 있어요", pre=pre); shot(page, f"asking_{tag}")
            # 그만할래요 → 주문 취소
            page.get_by_role("button", name="그만할래요").click(); page.wait_for_selector("#sheet-host:not([hidden])")
            measure(page, f"B {name} 그만할까요 시트", pre=pre, expect_watch=False)
            page.get_by_role("button", name="네, 그만할래요").click(); page.wait_for_selector("h1:has-text('그만했어요')")
            rec("흐름", f"B {name} 그만할래요 → 주문 취소 API 1건", S["cancels"] == 1, f"{S['cancels']}건")
            # 한도 안 바로 주문
            S["ask"] = False; S["status"] = "paid"
            page.goto(BASE + "/child/?r=direct#pick"); page.wait_for_selector(".bm-pick-card")
            page.locator(".bm-pick-card").nth(1).click(); page.wait_for_selector("text=이거 먹을래요")
            txt = page.locator("main").inner_text()
            rec("흐름", f"B {name} 확인: 쉬운 말(내 줘요)·금액 없음", "내 줘요" in txt and not PRICE.search(txt), txt.replace("\n", " ")[:70])
            page.get_by_role("button", name="이거 먹을래요").click(); page.wait_for_selector("h1:has-text('좋아요')")
            measure(page, f"B {name} 바로 주문(좋아요)", pre=pre); shot(page, f"ordered_{tag}")
            for st, expect in (("approval_rejected", "안 먹기로 했어요" if pre else "먹지 않기로 했어요"), ("approval_expired", "대답이 없었어요" if pre else "시간이 지나서")):
                S["status"] = st; page.goto(BASE + f"/child/?r={st}#order/ord_c1"); page.wait_for_selector(".bm-state__title")
                t = page.locator("main").inner_text()
                rec("흐름", f"B {name} {st} 화면", expect in t, t.replace("\n", " ")[:50])
                measure(page, f"B {name} {st}", pre=pre)
            # 도착 → 맛이 어땠어요 → 얼굴 별점 0
            S["status"] = "delivered"
            page.goto(BASE + "/child/?r=dlv#order/ord_c1"); page.wait_for_selector("text=맛이 어땠어요?")
            measure(page, f"B {name} 도착", pre=pre)
            page.get_by_role("button", name="맛이 어땠어요?").click(); page.wait_for_selector(".ch-face-btn")
            n_face = page.locator(".ch-face-btn").count()
            rec("흐름", f"B {name} 별점: 얼굴 그림 0~5(6개)·입력칸 없음", n_face == 6 and page.locator("textarea, input").count() == 0, f"얼굴 {n_face}개")
            measure(page, f"B {name} 별점(얼굴)", pre=pre); shot(page, f"rate_{tag}")
            page.get_by_role("button", name="별로였어요", exact=True).click(); page.wait_for_selector("h1:has-text('고마워요')")
            r0 = S["reviews"][-1] if S["reviews"] else {}
            rec("흐름", f"B {name} 0점 저장(POST review, 글 없음)", r0 == {"rating": 0}, f"{r0}")
            measure(page, f"B {name} 고마워요", pre=pre)
            # review.prompt 이벤트 → 별점 화면
            S["event"] = {"id": 999, "type": "review.prompt", "payload": {"order_id": "ord_c1", "menu_names": [MENUS[0]["name"]], "restaurant": REST, "can_write_body": False, "rating_range": [0, 5]}}
            page.goto(BASE + "/child/?r=ev#pick"); page.wait_for_selector(".bm-pick-card")
            try:
                page.wait_for_url(re.compile(r"#rate/ord_c1"), timeout=9000); okev = True
            except Exception:
                okev = False
            rec("흐름", f"B {name} review.prompt 이벤트 → 별점 화면", okev, page.url.split("#")[-1])
            if okev:
                page.wait_for_selector(".ch-face-btn"); page.get_by_role("button", name="나중에 할래요").click(); page.wait_for_selector(".bm-pick-card")
                rec("흐름", f"B {name} 나중에 할래요 → 고르기로", "#pick" in page.url, "")
            S["event"] = None
            # 409 한도 → 아동 문구
            S["quick_error"] = {"code": "limit_daily_exceeded", "message": "오늘은 여기까지예요."}
            page.goto(BASE + "/child/?r=409#pick"); page.wait_for_selector(".bm-pick-card")
            page.locator(".bm-pick-card").first.click(); page.wait_for_selector(".bm-state__title")
            t = page.locator(".bm-state__title").inner_text()
            rec("흐름", f"B {name} 한도 초과(409 limit) 문구", t.startswith("오늘"), t)
            measure(page, f"B {name} 한도 초과", pre=pre, expect_watch=False)
            S["quick_error"] = None
            # 쉬는 시간·빈 목록
            S["menus"] = {"menus": [], "orderable_now": False, "message_key": "closed_time", "is_test": True}; S["reco"] = {"cards": [], "more": [], "zero_result_reason": "outside_allowed_hours"}
            page.goto(BASE + "/child/?r=rest#pick"); page.wait_for_selector(".bm-state__title")
            t = page.locator(".bm-state__title").inner_text()
            rec("흐름", f"B {name} 쉬는 시간", "쉬는 시간" in t or "수 없는 시간" in t, t)
            measure(page, f"B {name} 쉬는 시간", pre=pre); shot(page, f"rest_{tag}")
            S["menus"] = {"menus": [], "orderable_now": True, "is_test": True}; S["reco"] = {"cards": [], "more": []}
            page.goto(BASE + "/child/?r=empty#pick"); page.wait_for_selector(".bm-state__title")
            _t = page.locator(".bm-state__title").inner_text()
            rec("흐름", f"B {name} 허용 음식 없음(D35: 골라 주면 주문할 수 있어요)", "골라 주면" in _t and "아직 고를 음식이 없어요" in page.locator("h1").inner_text(), _t)
            cons = [c for c in store["console"] if "Failed to load resource" not in c]
            other = [b for b in store["bad"] if not (b[0] == 404 and b[2].startswith("/api/")) and b[0] != 409]
            rec("C20 콘솔·응답", f"B {name}", not cons and not store["pageerror"] and not other, f"콘솔 {cons[:2]}, 페이지 오류 {store['pageerror'][:2]}, 4xx/5xx(의도한 409 제외) {other}")
            ctx.close()
        br.close()

    print("\n== 판정 ==")
    tot = {"PASS": 0, "FAIL": 0}
    for cid in results:
        rows = results[cid]; bad = [r for r in rows if not r[1]]
        v = "PASS" if not bad else "FAIL"; tot[v] += 1
        print(f"{cid}: {v} ({len(rows) - len(bad)}/{len(rows)} 장면)")
        for sc, ok, memo in rows:
            if not ok or cid.startswith(("흐름", "T-12", "C20")):
                print(f"    {'ok' if ok else 'NG'} {sc}: {memo}")
    print("미실시·보류: T-1~T-10(서버 통합 테스트 몫), T-17(아동 사용성 평가 — 사람 참여자 없음), 문구가 아이에게 쉬운지(사람 확인). AI·자동 점검이며 사람 평가가 아니다.")
    print(f"요약: PASS {tot['PASS']} / FAIL {tot['FAIL']}" + (f", 캡처 {len(shots)}장" if shots else ""))
    return 0 if tot["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
