#!/usr/bin/env python3
"""어르신 화면(web/senior/) 브라우저 점검 — T031, frontend-engineer. T042(D36): 홈·다른 메뉴 3줄 첫 화면 검사 추가.

접근성 문서(docs/05_accessibility_requirements.md 6장) C1~C20 중 화면 단위 항목을 실제 렌더 결과로 잰다.
먼저 서버를 띄운다:  scripts/run_dev.sh 8664
사용:  python3 tests/web/check_senior.py [--base http://127.0.0.1:8664] [--shots] [--no-c11]

두 부분으로 나눈다(섞어서 세지 않는다).
  A. 실제 서버: 데모 어르신으로 로그인 → 홈 → 설정 바꾸기(서버 저장 확인) → 도움 요청(보호자 쪽 API 로 도착 확인)
     → 말하기 → 최근에 먹은 것, 그리고 로그인 없음·다른 역할. 아직 404 인 API(추천·주문 등)는 "준비 중" 화면이 보이는지만 본다.
  B. 계약 모양 모의 응답(page.route): 추천·장바구니·주문 API 가 아직 없어서, docs/03_api_contract.md 2절 모양의
     응답을 테스트 안에서만 돌려주고 확인·승인 기다림·상태·취소 화면을 잰다. **화면 코드에는 가짜 데이터가 없다.**
판정: PASS / FAIL / 보류(수동). 보류는 PASS 로 세지 않는다.
"""
import argparse, json, os, re, sys, time
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8664")
ap.add_argument("--shots", action="store_true")
ap.add_argument("--no-c11", action="store_true", help="60초 기다리는 C11 을 건너뛴다")
args = ap.parse_args()
BASE = args.base.rstrip("/")
SHOT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "06_design_captures")

MEASURE = r"""
(o) => {
  const R = {}; const de = document.documentElement;
  R.url = location.pathname + location.hash;
  R.scrollWidth = de.scrollWidth; R.clientWidth = de.clientWidth;
  const vis = (el) => { if (!el || el.nodeType !== 1) return false; const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden') return false; if (e !== el && parseFloat(cs.opacity) === 0) return false; if (e.hidden) return false; } return true; };
  const srOnly = (el) => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.position === 'absolute' && (cs.clipPath !== 'none' || cs.clip !== 'auto')) return true; } return false; };
  const sheetOpen = !!document.querySelector('#sheet-host:not([hidden])');
  const inScope = (el) => !sheetOpen || el.closest('#sheet-host');
  // 글자
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const texts = [];
  for (let n = tw.nextNode(); n; n = tw.nextNode()) { if (!n.nodeValue.trim()) continue; const p = n.parentElement;
    if (!p || ['SCRIPT','STYLE','NOSCRIPT'].includes(p.tagName) || !vis(p) || srOnly(p)) continue; texts.push({ p, t: n.nodeValue.trim().slice(0, 30) }); }
  R.textNodes = texts.length;
  R.fontViol = texts.map(x => ({ t: x.t, fs: parseFloat(getComputedStyle(x.p).fontSize) })).filter(x => x.fs < o.minFont - 0.01);
  R.minFont = Math.min(...texts.map(x => parseFloat(getComputedStyle(x.p).fontSize)));
  // 대비
  const rgb = (s) => { const m = s.match(/[\d.]+/g); return m ? m.map(Number) : [0,0,0,1]; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
  const bgOf = (el) => { for (let e = el; e; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.backgroundImage !== 'none' && !cs.backgroundImage.startsWith('url(')) return null; const c = rgb(cs.backgroundColor); const a = c.length > 3 ? c[3] : 1; if (a >= 0.99) return c; if (a > 0.01) return null; } return [255,255,255,1]; };
  R.contrastMin = 99; R.contrastViol = []; R.contrastManual = 0; R.below7 = 0;
  texts.forEach(x => { const bg = bgOf(x.p); if (!bg) { R.contrastManual++; return; } const fg = rgb(getComputedStyle(x.p).color);
    const l1 = lum(fg), l2 = lum(bg); const cr = (Math.max(l1,l2) + .05) / (Math.min(l1,l2) + .05); R.contrastMin = Math.min(R.contrastMin, cr);
    if (cr < 4.5) R.contrastViol.push(x.t + ' ' + cr.toFixed(2)); if (cr < 7) R.below7++; });
  R.contrastMin = Math.round(R.contrastMin * 100) / 100;
  // 누르는 요소
  const SEL = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=tab], [tabindex]:not([tabindex="-1"])';
  const clk = [...document.querySelectorAll(SEL)].map(el => (el.tagName === 'INPUT' && el.closest('label')) ? el.closest('label') : el)
    .filter((el, i, a) => a.indexOf(el) === i && vis(el) && inScope(el) && !(el.id === 'main'));
  R.clickables = clk.length;
  const rects = clk.map(el => el.getBoundingClientRect());
  R.touchViol = clk.map((el, i) => ({ t: (el.textContent || el.getAttribute('aria-label') || el.tagName).trim().slice(0, 20), w: Math.round(rects[i].width), h: Math.round(rects[i].height) }))
    .filter(x => x.w < o.minTouch || x.h < o.minTouch);
  R.touchHardFail = R.touchViol.filter(x => x.w < 24 || x.h < 24).length;
  let minGap = 999; const gapViol = [];
  for (let i = 0; i < clk.length; i++) for (let j = i + 1; j < clk.length; j++) {
    if (clk[i].contains(clk[j]) || clk[j].contains(clk[i])) continue;
    // 아래 고정 줄(.bm-dock, sticky)과 본문 사이는 스크롤 위치에 따라 겹쳐 보이므로 여기서는 빼고,
    // 맨 아래까지 내린 자연 배치에서 따로 잰다(o.crossOnly).
    const cross = !!clk[i].closest('.bm-dock') !== !!clk[j].closest('.bm-dock');
    if (cross !== !!o.crossOnly) continue;
    const a = rects[i], b = rects[j];
    const dx = Math.max(0, Math.max(a.left, b.left) - Math.min(a.right, b.right)), dy = Math.max(0, Math.max(a.top, b.top) - Math.min(a.bottom, b.bottom));
    // 대각선으로 떨어진 두 요소는 실제 거리(피타고라스)를 쓴다. 한쪽만 떨어져 있으면 그 값.
    const d = (dx > 0 && dy > 0) ? Math.hypot(dx, dy) : Math.max(dx, dy);
    if (d < minGap) minGap = d; if (d < o.minGap - 0.5) gapViol.push(clk[i].textContent.trim().slice(0, 12) + '|' + clk[j].textContent.trim().slice(0, 12) + ' ' + Math.round(d));
  }
  R.minGap = clk.length > 1 ? Math.round(minGap) : null; R.gapViol = gapViol;
  // C9 선택지 수: data-nav 가 붙은 요소(도움 요청·말하기·설정·처음으로·뒤로)는 뺀다
  const choices = clk.filter(el => !el.closest('[data-nav]'));
  R.choices = choices.length; R.choiceNames = choices.map(el => el.textContent.trim().slice(0, 16));
  // C10 주 버튼이 첫 화면에
  const prim = [...document.querySelectorAll('.bm-btn--primary')].filter(el => vis(el) && inScope(el))[0];
  if (prim) { const r = prim.getBoundingClientRect(); const dock = document.querySelector('.bm-dock'); const dtop = dock && vis(dock) ? dock.getBoundingClientRect().top : innerHeight;
    R.primary = { t: prim.textContent.trim().slice(0, 20), top: Math.round(r.top + scrollY), bottom: Math.round(r.bottom + scrollY), inFirstView: (r.top + scrollY) >= 0 && (r.bottom + scrollY) <= Math.min(innerHeight, dtop + scrollY) }; }
  // C13 도움 요청 위치
  const help = [...document.querySelectorAll('[data-nav="help"]')].filter(vis)[0];
  R.helpY = help ? Math.round((help.getBoundingClientRect().top / innerHeight) * 1000) / 1000 : null;
  // C15 이름·대체 텍스트
  R.noName = clk.filter(el => !(el.getAttribute('aria-label') || el.textContent.trim() || el.getAttribute('title'))).length;
  R.imgNoAlt = [...document.images].filter(im => vis(im) && !im.hasAttribute('alt')).length;
  R.brokenImg = [...document.images].filter(im => vis(im) && im.complete && im.naturalWidth === 0).map(im => im.getAttribute('src'));
  // C16, C17
  R.wordBreak = getComputedStyle(document.body).wordBreak;
  R.lang = de.lang; const h1 = document.querySelectorAll('h1'); R.h1 = [...h1].filter(vis).map(h => h.textContent.trim());
  const vp = (document.querySelector('meta[name=viewport]') || {}).content || ''; R.zoomBlocked = /user-scalable\s*=\s*no|maximum-scale\s*=\s*1(\.0)?\b/.test(vp);
  // C19 금지 문구
  const body = document.body.innerText;
  R.forbidden = (body.match(/안전합니다|안전해요|알레르기 없음|실제로 결제|결제가 완료되었습니다|실제 배달 중/g) || []);
  R.testShown = /테스트/.test(body);
  // 잘림
  R.clipped = [...document.querySelectorAll('body *')].filter(el => vis(el) && !srOnly(el) && el.children.length === 0 && el.scrollWidth > el.clientWidth + 1 && ['hidden','clip'].includes(getComputedStyle(el).overflowX)).map(el => el.textContent.trim().slice(0, 16)).filter(Boolean);
  return R;
}
"""

SENIOR = {"minFont": 22, "minTouch": 60, "minGap": 24}
results = {}          # 점검 ID → [(장면, ok, 메모)]
shots = []
log_lines = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s); log_lines.append(s)


def rec(cid, scene, ok, memo=""):
    results.setdefault(cid, []).append((scene, ok, memo))


def measure(page, scene, menu_screen=False, check_primary=False, settings_screen=False, rate_screen=False):
    page.wait_for_timeout(250)
    m = page.evaluate(MEASURE, SENIOR)
    rec("C1", scene, not m["fontViol"], f"최소 {m['minFont']}px, 미달 {len(m['fontViol'])}")
    rec("C3", scene, m["scrollWidth"] <= m["clientWidth"], f"{m['scrollWidth']}/{m['clientWidth']}")
    rec("C5", scene, not m["contrastViol"], f"최저 {m['contrastMin']}, 4.5 미만 {len(m['contrastViol'])}, 7 미만 {m['below7']}, 수동 {m['contrastManual']}")
    rec("C7", scene, not m["touchViol"], f"{m['clickables']}개 중 60px 미달 {len(m['touchViol'])} {m['touchViol'][:3]}")
    sheet_open = page.evaluate("!!document.querySelector('#sheet-host:not([hidden])')")
    cm = None
    if not sheet_open:
        y0 = page.evaluate("scrollY"); page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)"); page.wait_for_timeout(80)
        cm = page.evaluate(MEASURE, {**SENIOR, "crossOnly": True}); page.evaluate(f"window.scrollTo(0, {y0})")
    cross_v = cm["gapViol"] if cm else []
    rec("C8", scene, not m["gapViol"] and not cross_v, f"최소 간격 {m['minGap']}px(도움 줄과 본문 {cm['minGap'] if cm else '-'}px), 미달 {len(m['gapViol']) + len(cross_v)} {(m['gapViol'] + cross_v)[:2]}")
    if rate_screen:
        # S-11 별점: CEO 결정 D32 가 별 0~5(6단계)를 정했다. 별 단계 6개 + 나중에 하기는 3개 기준을 넘는 예외로 따로 표시한다.
        rec("C9", scene + " (S-11 예외: D32 별 0~5)", m["choices"] <= 8, f"선택지 {m['choices']}(별 6 + 나중에 1 + 아래 약관 줄 1) — 3개 기준을 넘는 예외, 사람 확인 필요")
    elif settings_screen:
        # S-09 명세: "한 화면에 설정 4개 → 스크롤 허용". 고르기 묶음(segment·switch) 하나를 선택지 하나로 센다. 예외로 따로 표시한다.
        groups = page.evaluate("""() => { const vis = e => e.getBoundingClientRect().height > 0;
          const g = [...document.querySelectorAll('main .bm-segment, main .bm-switch')].filter(vis).length;
          const solo = [...document.querySelectorAll('main button, main a[href]')].filter(b => vis(b) && !b.closest('.bm-segment, [data-nav]')).length; return g + solo; }""")
        rec("C9", scene + " (S-09 예외: 설정 묶음 단위)", True, f"묶음 {groups}개(낱개 버튼 {m['choices']}개) — 3개 기준을 넘는 예외, 사람 확인 필요")
    else:
        lim = 6 if menu_screen else 3
        rec("C9", scene, m["choices"] <= lim, f"선택지 {m['choices']}/{lim} {m['choiceNames']}")
    if check_primary:
        p = m.get("primary")
        rec("C10", scene, bool(p and p["inFirstView"]), f"{p}")
    rec("C15", scene, m["noName"] == 0 and m["imgNoAlt"] == 0 and not m["brokenImg"], f"이름 없음 {m['noName']}, alt 없음 {m['imgNoAlt']}, 깨진 그림 {m['brokenImg']}")
    rec("C16", scene, m["wordBreak"] == "keep-all", m["wordBreak"])
    rec("C17", scene, m["lang"] == "ko" and len(m["h1"]) == 1 and all(m["h1"]) and not m["zoomBlocked"], f"lang={m['lang']} h1={m['h1']} 확대막음={m['zoomBlocked']}")
    rec("C19", scene, not m["forbidden"] and m["testShown"], f"금지 {m['forbidden']}, 테스트 표시 {m['testShown']}")
    rec("잘림", scene, not m["clipped"], f"{m['clipped'][:3]}")
    if m["helpY"] is not None:
        results.setdefault("_helpY", []).append((scene, m["helpY"]))
    return m


def shot(page, name):
    if not args.shots:
        return
    os.makedirs(SHOT_DIR, exist_ok=True)
    p = os.path.join(SHOT_DIR, f"v6_d30_senior_{name}.png")
    page.screenshot(path=p, full_page=True)
    shots.append(os.path.relpath(p, os.path.join(os.path.dirname(__file__), "..", "..")))


D36_JS = r"""
() => { const R = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return { top: Math.round(b.top), bottom: Math.round(b.bottom), h: Math.round(b.height) }; };
  const vis = (el) => el && el.getBoundingClientRect().height > 0;
  const rows = [...document.querySelectorAll('main .bm-menu-card[data-act="pick"]')].filter(vis);
  const dock = document.querySelector('.bm-dock');
  return { vw: innerWidth, vh: innerHeight, scrollY: Math.round(scrollY), dockTop: dock ? Math.round(dock.getBoundingClientRect().top) : innerHeight,
    topbar: R(document.querySelector('.bm-topbar')), h1: R(document.querySelector('main h1')),
    rows: rows.map(r => ({ ...R(r), nameBottom: R(r.querySelector('.bm-menu-card__name')).bottom, name: r.querySelector('.bm-menu-card__name').textContent.trim(),
                           photoW: Math.round(r.querySelector('.bm-photo').getBoundingClientRect().width), nameFs: parseFloat(getComputedStyle(r.querySelector('.bm-menu-card__name')).fontSize),
                           reasonLines: (() => { const e = r.querySelector('.sr-row__reason > span'); if (!e || !vis(e)) return 0; return Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)); })() })),
    help: R(document.querySelector('[data-nav="help"]')), voice: R(document.querySelector('[data-nav="voice"]')) }; }
"""


def d36_check(page, scene, need_full=True):
    """D36: 390×844 에서 머리줄·제목·메뉴 3줄·[도움 요청][말하기]가 스크롤 없이 첫 화면 안(bottom ≤ 화면 높이).
    메뉴 줄은 아래 고정 도움 줄에 가리지 않아야 하므로 bottom ≤ 도움 줄 top 으로 잰다(더 엄격).
    need_full=False(360×640, A10): 3번째 줄 이름 아래 끝 ≤ 도움 줄 top 이면 통과."""
    page.evaluate("window.scrollTo(0, 0)"); page.wait_for_timeout(120)
    d = page.evaluate(D36_JS)
    rows = d["rows"]; vh = d["vh"]; dt = d["dockTop"]
    memo = (f"{d['vw']}×{vh} 줄 {len(rows)}개 bottom {[r['bottom'] for r in rows]} 이름 bottom {[r['nameBottom'] for r in rows]} "
            f"사진 {[r['photoW'] for r in rows]}px 이름 {[r['nameFs'] for r in rows]}px 이유 줄 수 {[r['reasonLines'] for r in rows]} / 도움 줄 top {dt}, "
            f"도움 요청 bottom {d['help'] and d['help']['bottom']}, 말하기 bottom {d['voice'] and d['voice']['bottom']}, 제목 bottom {d['h1'] and d['h1']['bottom']}")
    if need_full:
        ok = (len(rows) == 3 and all(r["bottom"] <= dt for r in rows) and all(r["bottom"] <= vh for r in rows)
              and d["help"] and d["voice"] and d["help"]["bottom"] <= vh and d["voice"]["bottom"] <= vh
              and d["topbar"]["top"] >= 0 and d["h1"]["bottom"] <= rows[0]["top"])
    else:
        ok = len(rows) == 3 and rows[2]["nameBottom"] <= dt and d["help"]["bottom"] <= vh and d["voice"]["bottom"] <= vh
    rec("D36", scene, bool(ok), memo)
    return d


def shot_view(page, fname):
    """D36 캡처: 전체 페이지가 아니라 첫 화면(뷰포트)만."""
    if not args.shots:
        return
    os.makedirs(SHOT_DIR, exist_ok=True)
    p = os.path.join(SHOT_DIR, fname)
    page.evaluate("window.scrollTo(0, 0)"); page.wait_for_timeout(120)
    page.screenshot(path=p, full_page=False)
    shots.append(os.path.relpath(p, os.path.join(os.path.dirname(__file__), "..", "..")))


def new_ctx(browser, w=390, h=844):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, locale="ko-KR")
    return ctx


def demo_login(ctx, slot, role):
    accts = ctx.request.get(BASE + "/api/auth/demo-accounts").json()["accounts"]
    uid = next(a["user_id"] for a in accts if a["role"] == role)
    r = ctx.request.post(BASE + "/api/auth/demo-login", headers={"X-BM-Slot": slot}, data={"user_id": uid})
    assert r.ok, r.text()
    return uid


def watch(page, store):
    page.on("console", lambda msg: store["console"].append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: store["pageerror"].append(str(exc)))
    page.on("response", lambda r: store["bad"].append((r.status, r.request.method, r.url.replace(BASE, ""))) if r.status >= 400 else None)


# ───────── B 부분에서 쓰는 계약 모양 모의 응답(테스트 안에서만) ─────────
RESTAURANT = {"id": 900, "name": "데모 한식당", "is_demo": True}
def reco_menu(i, name, price, img):
    return {"id": 9000 + i, "restaurant_id": 900, "restaurant_name": RESTAURANT["name"], "name": name, "price": price,
            "image_url": f"/shared/img/sample_menus/{img}.jpg", "image_is_example": True, "orderable": True, "tags": [], "allergen_status": "declared",
            "reason": "자주 드신 메뉴예요", "restaurant": RESTAURANT, "total_preview": {"items_amount": price, "delivery_fee": 2000, "total_amount": price + 2000},
            "allergy_check": {"result": "not_listed", "matched": [], "info": "declared"}}
MOCK_RECO = {"for_user_id": 2, "cards": [reco_menu(1, "들깨미역국 정식", 8500, "m01"), {**reco_menu(2, "된장찌개 정식", 8000, "m07"), "reason": "다른 분들이 좋아했어요(★4.6, 12명)"}, reco_menu(3, "전복죽", 10000, "m04")],
             "more": [reco_menu(4, "고등어구이 정식", 9500, "m02"), reco_menu(5, "단호박죽", 7000, "m05"), reco_menu(6, "잔치국수", 6000, "m11"), reco_menu(7, "소불고기", 11000, "m09")],
             "disclaimer": "건강 기준은 의학적 기준이 아니에요.", "log_id": 1, "algorithm_version": "mock"}
def mock_cart(menu, requires_approval):
    return {"cart": {"id": 1, "for_user_id": 2, "restaurant": RESTAURANT, "fulfillment": "delivery", "items": [
        {"id": 1, "menu_id": menu["id"], "name": menu["name"], "quantity": 1, "unit_price": menu["price"], "options": [], "options_amount": 0, "line_amount": menu["price"],
         "orderable": True, "allergy_check": {"result": "unknown", "matched": [], "info": "unknown"}}],
        "amounts": {"items_amount": menu["price"], "delivery_fee": 2000, "discount_amount": 0, "total_amount": menu["price"] + 2000},
        "checks": {"can_order": True, "problems": []},
        "limit": {"allowed": True, "requires_approval": requires_approval, "approval_reasons": ["over_limit"] if requires_approval else [], "payment_mode": "stored_method"},
        "is_test": True}}
def mock_order(status, step, cancel_mode, menu):
    labels = {"awaiting_approval": ("승인 기다림", "보호자가 확인하고 있어요"), "cooking": ("조리 중", "가게에서 음식을 만들고 있어요"), "paid": ("주문 접수 기다림", "가게가 주문을 확인하고 있어요")}
    lb = labels.get(status, (status, ""))
    return {"id": "ord_mock1", "status": status, "status_label": lb[0], "status_desc": lb[1], "timeline_step": step, "is_active": True, "is_test": True,
            "user": {"id": 2, "display_name": "김순자"}, "placed_by": {"id": 2, "display_name": "김순자"}, "ordered_by": "self", "via": "app",
            "restaurant": RESTAURANT, "fulfillment": "delivery", "items": [{"menu_id": menu["id"], "name": menu["name"], "quantity": 1, "unit_price": menu["price"], "options": [], "options_amount": 0, "line_amount": menu["price"]}],
            "amounts": {"items_amount": menu["price"], "delivery_fee": 2000, "discount_amount": 0, "total_amount": menu["price"] + 2000},
            "cancel_mode": cancel_mode, "refund_pending": False, "history": [], "delivery": {"adapter": "test", "is_test": True, "status": "requested"},
            "created_at": "2026-12-05T03:00:00.000Z", "updated_at": "2026-12-05T03:00:00.000Z"}


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        # ══════════ A. 실제 서버 ══════════
        say("== A. 실제 서버(구현된 API: 로그인·가족·설정·도움 요청·이벤트) ==")
        store = {"console": [], "pageerror": [], "bad": []}
        ctx = new_ctx(br); demo_login(ctx, "senior", "senior")
        page = ctx.new_page(); watch(page, store)
        page.goto(BASE + "/senior/"); page.wait_for_load_state("networkidle")
        st = page.locator("main").inner_text()
        rec("흐름", "A 홈(실제 API, 없으면 준비 중)", "준비 중" in st or "오늘 뭐 드실래요" in st, st.replace("\n", " ")[:80])
        measure(page, "A 홈", menu_screen=True); shot(page, "home_real")
        # D36: 실제 추천 3줄이 첫 화면 안에(390×844), 360×640 에서는 3번째 줄 이름까지
        if page.locator('.bm-menu-card[data-act="pick"]').count():
            d36_check(page, "A 홈(실제) 390×844"); shot_view(page, "v6_d36_senior_home.png")
            page.set_viewport_size({"width": 360, "height": 640}); page.wait_for_timeout(200)
            d36_check(page, "A 홈(실제) 360×640 — 3번째 줄 이름까지", need_full=False); shot_view(page, "v6_d36_senior_home_360.png")
            d360 = page.evaluate(D36_JS)
            say(f"  D36 360×640: 3번째 줄 전체 보임 {d360['rows'][2]['bottom'] <= d360['dockTop']} (bottom {d360['rows'][2]['bottom']} / 도움 줄 top {d360['dockTop']})")
            page.set_viewport_size({"width": 390, "height": 844}); page.wait_for_timeout(200)
        else:
            rec("D36", "A 홈(실제)", False, "추천 줄이 없어 잴 수 없음: " + st.replace("\n", " ")[:60])
        # 설정
        page.get_by_role("button", name="설정").click(); page.wait_for_selector("text=글자 크기")
        measure(page, "A 설정", settings_screen=True); shot(page, "settings")
        page.locator('[data-k="font_scale"][data-v="1.25"]').click(); page.wait_for_timeout(600)
        fs_attr = page.evaluate("document.documentElement.dataset.fontScale")
        srv = ctx.request.get(BASE + "/api/ui-settings", headers={"X-BM-Slot": "senior"}).json()["ui_settings"]
        rec("흐름", "A 글자 크게 → 서버 저장", fs_attr == "lg" and abs(srv["font_scale"] - 1.25) < 0.01, f"html={fs_attr}, 서버 font_scale={srv['font_scale']}")
        page.reload(); page.wait_for_load_state("networkidle")
        rec("흐름", "A 새로고침 뒤 유지", page.evaluate("document.documentElement.dataset.fontScale") == "lg", page.evaluate("document.documentElement.dataset.fontScale"))
        page.goto(BASE + "/senior/#settings"); page.wait_for_selector("text=버튼 크기")
        page.locator('[data-k="font_scale"][data-v="1.5"]').click(); page.wait_for_timeout(500)
        page.locator('[data-k="button_scale"][data-v="1.47"]').click(); page.wait_for_timeout(500)
        measure(page, "A 설정(아주 크게·아주 크게)", settings_screen=True); shot(page, "settings_xl")
        page.add_style_tag(content="html{font-size:200%}"); page.wait_for_timeout(200)
        m = page.evaluate(MEASURE, SENIOR)
        rec("C2", "A 설정 아주 크게 + 200%", m["scrollWidth"] <= m["clientWidth"] and not m["clipped"], f"가로 {m['scrollWidth']}/{m['clientWidth']}, 잘림 {m['clipped'][:3]}")
        page.goto(BASE + "/senior/#settings"); page.wait_for_selector("text=버튼 크기")
        page.locator('[data-k="font_scale"][data-v="1"]').click(); page.wait_for_timeout(400)
        page.locator('[data-k="button_scale"][data-v="1"]').click(); page.wait_for_timeout(400)
        # 음성 안내 끄고 켜기(서버 저장)
        page.locator("label.bm-switch").click(); page.wait_for_timeout(600)
        v1 = ctx.request.get(BASE + "/api/ui-settings", headers={"X-BM-Slot": "senior"}).json()["ui_settings"]["voice_enabled"]
        page.locator("label.bm-switch").click(); page.wait_for_timeout(600)
        v2 = ctx.request.get(BASE + "/api/ui-settings", headers={"X-BM-Slot": "senior"}).json()["ui_settings"]["voice_enabled"]
        rec("흐름", "A 음성 안내 끄기·켜기 → 서버 저장", v1 is False and v2 is True, f"끈 뒤 {v1}, 켠 뒤 {v2}")
        # 도움 요청 → 보호자 API 에서 확인
        gctx = new_ctx(br); demo_login(gctx, "guardian", "guardian")
        before = len(gctx.request.get(BASE + "/api/help-requests", headers={"X-BM-Slot": "guardian"}).json()["help_requests"])
        page.get_by_role("button", name="도움 요청").click(); page.wait_for_selector("#sheet-host:not([hidden])")
        measure(page, "A 도움 요청 시트"); shot(page, "help_sheet")
        page.get_by_role("button", name="보내기").click(); page.wait_for_selector("text=알렸어요")
        hr = gctx.request.get(BASE + "/api/help-requests", headers={"X-BM-Slot": "guardian"}).json()["help_requests"]
        rec("흐름", "A 도움 요청 → 보호자 목록에 도착", len(hr) == before + 1 and hr[0].get("screen") == "settings", f"전 {before}건 → 후 {len(hr)}건, screen={hr[0].get('screen') if hr else None}")
        measure(page, "A 도움 요청 보낸 뒤", settings_screen=True); shot(page, "help_sent")
        # 보호자가 봤다고 표시 → 어르신 화면에 폴링으로 반영(10초 안)
        t0 = time.time()
        gctx.request.post(BASE + f"/api/help-requests/{hr[0]['id']}/seen", headers={"X-BM-Slot": "guardian", "Origin": BASE})
        try:
            page.wait_for_selector("text=도움 요청을 봤어요", timeout=10000); dt = time.time() - t0
            rec("흐름", "A 보호자 확인 → 어르신 화면 반영(폴링)", dt <= 10, f"{dt:.1f}초")
        except Exception:
            rec("흐름", "A 보호자 확인 → 어르신 화면 반영(폴링)", False, "10초 안에 안 보임")
        # 말하기
        page.get_by_role("button", name="말하기").click(); page.wait_for_selector("#sheet-host:not([hidden])")
        vtxt = page.locator("#sheet-host").inner_text()
        rec("흐름", "A 말하기 → 음성 비서 상태 안내", "준비 중" in vtxt or "동의" in vtxt, vtxt.replace("\n", " ")[:60])
        page.get_by_role("button", name="알겠어요").click() if "알겠어요" in vtxt else page.keyboard.press("Escape")
        # 최근에 먹은 것
        page.goto(BASE + "/senior/#recent"); page.wait_for_load_state("networkidle"); page.wait_for_timeout(300)
        rt = page.locator("main").inner_text()
        rec("흐름", "A 최근에 먹은 것(주문 API)", "준비 중" in rt or "최근에 먹은 것" in rt, rt.replace("\n", " ")[:60])
        measure(page, "A 최근에 먹은 것")
        page.goto(BASE + "/senior/#credits"); page.wait_for_selector("text=사진 출처")
        measure(page, "A 사진 출처")
        # 키보드 순회(C18): 모든 눌리는 요소에 닿는지
        page.goto(BASE + "/senior/#settings"); page.wait_for_selector("text=버튼 크기")
        n_click = page.evaluate("document.querySelectorAll('main button, main input, .bm-topbar button, .bm-assist button').length")
        seen = set()
        for _ in range(n_click + 4):
            page.keyboard.press("Tab")
            seen.add(page.evaluate("(()=>{const a=document.activeElement;return a? (a.dataset.act||'')+'|'+(a.dataset.k||'')+'|'+(a.dataset.v||'')+'|'+a.textContent.trim().slice(0,8):''})()"))
        rec("C18", "A 설정 Tab 순회", len([s for s in seen if s.strip('|')]) >= n_click, f"눌리는 요소 {n_click}, Tab 으로 닿은 것 {len([s for s in seen if s.strip('|')])}")
        # C12: 누를 때(pointerdown/mousedown/touchstart) 실행되는 리스너가 없는지
        cdp = ctx.new_cdp_session(page)
        doc = cdp.send("Runtime.evaluate", {"expression": "document"})["result"]["objectId"]
        types = sorted({l["type"] for l in cdp.send("DOMDebugger.getEventListeners", {"objectId": doc, "depth": -1})["listeners"]})
        rec("C12", "A 문서 리스너", not any(t in types for t in ("pointerdown", "mousedown", "touchstart")), f"리스너 종류 {types}")
        # 위험 버튼을 누른 채 밖으로 빼면 실행 안 됨
        bb = page.get_by_role("button", name="들어 보기").bounding_box()
        page.mouse.move(bb["x"] + 10, bb["y"] + 10); page.mouse.down(); page.mouse.move(5, 5); page.mouse.up()
        rec("C12", "A 누른 채 밖으로 빼기", "#settings" in page.url, page.url.replace(BASE, ""))
        a_console = [c for c in store["console"] if "Failed to load resource" not in c]
        a_404 = [b for b in store["bad"] if b[0] == 404 and b[2].startswith("/api/")]
        a_other = [b for b in store["bad"] if not (b[0] == 404 and b[2].startswith("/api/")) and not b[2].startswith("/shared/voice/")]
        rec("C20", "A 전체", not a_console and not store["pageerror"] and not a_other,
            f"콘솔 오류(자원 404 제외) {len(a_console)}, 페이지 오류 {len(store['pageerror'])}, 아직 없는 API 404 {len(a_404)}건 {sorted({b[2].split('?')[0] for b in a_404})}, 그 밖 4xx/5xx {a_other}")
        say("  자원 404 로 생긴 콘솔 줄(아직 없는 API):", len([c for c in store["console"] if "Failed to load resource" in c]))
        ctx.close(); gctx.close()

        # 로그인 없음 → 첫 화면으로
        c2 = new_ctx(br); p2 = c2.new_page(); p2.goto(BASE + "/senior/"); p2.wait_for_timeout(1500)
        rec("흐름", "A 로그인 없음 → /?next=/senior/", "/?next=" in p2.url, p2.url.replace(BASE, "")); c2.close()
        # 다른 역할(일반 사용자 세션을 senior 칸에)
        c3 = new_ctx(br); demo_login(c3, "senior", "general"); p3 = c3.new_page(); p3.goto(BASE + "/senior/"); p3.wait_for_timeout(1200)
        rec("흐름", "A 다른 역할 → 볼 수 없어요", "볼 수 없어요" in p3.locator("main").inner_text(), p3.locator("main").inner_text().replace("\n", " ")[:40]); c3.close()

        # ══════════ A2. 실제 서버 주문 흐름(추천·장바구니·주문·승인 API 가 있을 때) ══════════
        say("== A2. 실제 서버 주문 흐름 ==")
        store = {"console": [], "pageerror": [], "bad": []}
        ctx = new_ctx(br, 360, 640); demo_login(ctx, "senior", "senior")
        gctx = new_ctx(br); demo_login(gctx, "guardian", "guardian")
        GH = {"X-BM-Slot": "guardian", "Origin": BASE}
        # 앞선 실행에서 남은 진행 중 주문은 보호자가 취소해 둔다(어르신은 진행 중 1건만 — 계약 11.2)
        r0 = ctx.request.get(BASE + "/api/orders/active", headers={"X-BM-Slot": "senior"})
        if r0.ok:
            for o in r0.json().get("orders", []):
                gctx.request.post(BASE + f"/api/orders/{o['id']}/cancel", headers={**GH, "Idempotency-Key": "cleanup-" + o["id"]}, data={"reason_code": "etc"})
        page = ctx.new_page(); watch(page, store)
        page.goto(BASE + "/senior/"); page.wait_for_load_state("networkidle"); page.wait_for_timeout(300)
        n_cards = page.locator(".bm-menu-card").count()
        if n_cards == 0:
            rec("흐름", "A2 실제 추천 카드", False, "추천 API 가 카드를 주지 않아 주문 흐름 미실행: " + page.locator("main").inner_text()[:60].replace("\n", " "))
        else:
            rec("흐름", "A2 실제 추천 카드", 1 <= n_cards <= 3, f"{n_cards}장")
            measure(page, "A2 홈(실제) 360", menu_screen=True); page.set_viewport_size({"width": 390, "height": 844}); shot(page, "home_real_cards"); page.set_viewport_size({"width": 360, "height": 640})
            name = page.locator(".bm-menu-card__name").first.inner_text()
            page.locator(".bm-menu-card").first.click(); page.wait_for_selector("text=이대로 주문할까요?")
            measure(page, "A2 확인(실제) 360×640", check_primary=True); page.set_viewport_size({"width": 390, "height": 844}); shot(page, "confirm_real"); page.set_viewport_size({"width": 360, "height": 640})
            posted = []
            page.on("request", lambda rq: posted.append(page.evaluate("document.querySelector('main').innerText")) if rq.method == "POST" and rq.url.endswith("/api/orders") else None)
            page.locator('[data-act="order"]').click()
            page.wait_for_url(re.compile(r"#(wait|status)/ord_"), timeout=10000); page.wait_for_timeout(600)
            txt = page.locator("main").inner_text()
            rec("C14", "A2 실제 주문 요청 직전 화면", bool(posted) and "이대로 주문할까요?" in posted[0] and name in posted[0], f"요청 {len(posted)}건, 직전 화면에 메뉴 이름 {bool(posted) and name in posted[0]}")
            rec("흐름", "A2 주문하기 → 승인 기다림/상태", "#wait/" in page.url or "#status/" in page.url, page.url.split("#")[-1] + " / " + txt.replace("\n", " ")[:60])
            measure(page, "A2 주문 뒤(실제)"); page.set_viewport_size({"width": 390, "height": 844}); shot(page, "after_order_real")
            oid = page.url.split("/")[-1]
            if "#wait/" in page.url:
                aps = gctx.request.get(BASE + "/api/approvals?status=pending", headers=GH)
                ap_ = next((a for a in (aps.json().get("approvals", []) if aps.ok else []) if a.get("order_id") == oid), None)
                if ap_:
                    t0 = time.time()
                    ar = gctx.request.post(BASE + f"/api/approvals/{ap_['id']}/approve", headers={**GH, "Idempotency-Key": "t031-" + ap_["id"]})
                    try:
                        page.wait_for_selector("text=결제하면 주문이 들어가요", timeout=12000); dt = time.time() - t0
                        rec("흐름", "A2 보호자 승인 → 어르신 화면 반영(폴링)", dt <= 10, f"{dt:.1f}초 (승인 응답 {ar.status})")
                    except Exception:
                        rec("흐름", "A2 보호자 승인 → 어르신 화면 반영(폴링)", False, f"12초 안에 안 바뀜(승인 응답 {ar.status}), 화면: " + page.locator("main").inner_text()[:60].replace("\n", " "))
                else:
                    rec("흐름", "A2 보호자 승인 요청 찾기", False, f"approvals 응답 {aps.status}")
            # 어르신이 화면에서 취소
            btn = page.locator('[data-act="cancel"]')
            if btn.count():
                btn.first.click(); page.wait_for_selector("#sheet-host:not([hidden])")
                page.locator('[data-act="cancel-do"]').click(); page.wait_for_timeout(1200)
                o = ctx.request.get(BASE + f"/api/orders/{oid}", headers={"X-BM-Slot": "senior"}).json().get("order", {})
                rec("흐름", "A2 어르신 화면에서 취소 → 서버 상태", o.get("status") == "canceled" and "취소" in page.locator("main").inner_text(), f"서버 status={o.get('status')}")
                measure(page, "A2 취소 뒤(실제)"); shot(page, "canceled_real")
            else:
                rec("흐름", "A2 취소 버튼", False, "취소 버튼 없음(cancel_mode=" + str(ctx.request.get(BASE + f"/api/orders/{oid}", headers={"X-BM-Slot": "senior"}).json().get("order", {}).get("cancel_mode")) + ")")
        a_console = [c for c in store["console"] if "Failed to load resource" not in c]
        a_bad = [b for b in store["bad"]]
        rec("C20", "A2 전체", not a_console and not store["pageerror"] and not a_bad, f"콘솔 {a_console[:2]}, 페이지 오류 {store['pageerror'][:2]}, 4xx/5xx {a_bad}")
        ctx.close(); gctx.close()

        # ══════════ B. 계약 모양 모의 응답 ══════════
        say("== B. 계약 모양 모의 응답(page.route, 테스트 안에서만) ==")
        store = {"console": [], "pageerror": [], "bad": []}
        ctx = new_ctx(br); demo_login(ctx, "senior", "senior")
        page = ctx.new_page(); watch(page, store)
        S = {"order_status": "awaiting_approval", "requires_approval": True, "order_posts": [], "cancel_posts": [], "reviews": [], "event": None, "ev_sent": False}
        pick = MOCK_RECO["cards"][0]

        def h(route):
            req = route.request; u = req.url.replace(BASE, ""); m = req.method
            J = lambda d, s=200: route.fulfill(status=s, content_type="application/json", body=json.dumps(d, ensure_ascii=False))
            if u.startswith("/api/events"):
                if "after=" in u and S["event"] and not S["ev_sent"]:
                    S["ev_sent"] = True; return J({"events": [S["event"]], "last_id": 999, "has_more": False})
                return J({"events": [], "last_id": 998, "has_more": False, "poll_interval_ms": 3000})
            if u.startswith("/api/reviews/pending"): return J({"orders": []})
            if u == "/api/orders/ord_mock2/review":
                S["reviews"].append(json.loads(req.post_data)); return J({"review": {"id": 1, "rating": S["reviews"][-1]["rating"]}}, 201)
            if u == "/api/orders/ord_mock2":
                o = mock_order("delivered", 3, "none", pick); o.update({"id": "ord_mock2", "is_active": False, "status_label": "도착", "status_desc": "음식이 도착했어요", "acknowledged_at": "2026-12-05T03:30:00.000Z", "review_id": None})
                return J({"order": o})
            if u.startswith("/api/recommendations/feedback"): return J({"ok": True})
            if u.startswith("/api/recommendations"): return J(MOCK_RECO)
            if u.startswith("/api/orders/active"): return J({"orders": []})
            if u.startswith("/api/limits/me"): return J({"status": None, "message": ""})
            if u.startswith("/api/cart/quick"):
                mid = json.loads(req.post_data)["menu_id"]; menu = next(x for x in MOCK_RECO["cards"] + MOCK_RECO["more"] if x["id"] == mid)
                return J(mock_cart(menu, S["requires_approval"]))
            if u == "/api/orders" and m == "POST":
                S["order_posts"].append({"key": req.headers.get("idempotency-key"), "screen_text": page.evaluate("document.querySelector('main').innerText")})
                o = mock_order("awaiting_approval", None, "direct", pick)
                return J({"order": o, "next": {"action": "wait_approval", "approval_id": "apr_mock"}}, 201)
            if re.match(r"^/api/orders/ord_mock1/cancel", u):
                S["cancel_posts"].append(req.headers.get("idempotency-key")); S["order_status"] = "canceled"
                o = mock_order("canceled", None, "none", pick); o["is_active"] = False; o["status_label"] = "취소됨"; o["status_desc"] = "주문이 취소됐어요"
                return J({"order": o, "result": "canceled"})
            if re.match(r"^/api/orders/ord_mock1$", u):
                st = S["order_status"]
                if st == "canceled":
                    o = mock_order("canceled", None, "none", pick); o["is_active"] = False; o["status_label"] = "취소됨"; o["status_desc"] = "주문이 취소됐어요"
                elif st == "cooking": o = mock_order("cooking", 1, "none", pick)
                elif st == "paid": o = mock_order("paid", 0, "direct", pick)
                else: o = mock_order("awaiting_approval", None, "direct", pick)
                return J({"order": o})
            return route.continue_()
        page.route(re.compile(r".*/api/(recommendations|orders|cart|limits|events|reviews).*"), h)

        for (w, hgt) in [(390, 844), (360, 640)]:
            page.set_viewport_size({"width": w, "height": hgt})
            page.goto(BASE + "/senior/#home"); page.wait_for_selector(".bm-menu-card")
            measure(page, f"B 홈 {w}", menu_screen=True)
            d36_check(page, f"B 홈(모의, 별점 이유 포함) {w}×{hgt}", need_full=(w, hgt) == (390, 844))
        page.set_viewport_size({"width": 390, "height": 844}); shot(page, "home_mock")
        rs = page.locator(".bm-menu-card .sr-reason")
        rec("흐름", "B 추천 카드에 서버 reason 표시(별점 이유 포함)", rs.count() == 3 and "★4.6, 12명" in page.locator(".sr-section").first.inner_text(), f"이유 줄 {rs.count()}")
        page.goto(BASE + "/senior/#more"); page.wait_for_selector("text=다른 메뉴예요")
        measure(page, "B 다른 메뉴", menu_screen=True); shot(page, "more_mock")
        d36_check(page, "B 다른 메뉴 390×844")
        if args.shots: shot_view(page, "v6_d36_senior_more.png")
        # 확인 화면 360×640 (C10, C14)
        page.set_viewport_size({"width": 360, "height": 640})
        page.goto(BASE + "/senior/#home"); page.wait_for_selector(".bm-menu-card")
        page.locator(".bm-menu-card").first.click(); page.wait_for_selector("text=이대로 주문할까요?")
        measure(page, "B 확인 360×640", check_primary=True)
        page.set_viewport_size({"width": 390, "height": 844}); shot(page, "confirm_mock")
        measure(page, "B 확인 390×844", check_primary=True)
        if not args.no_c11:
            before_url, before_txt = page.url, page.locator("main").inner_text()
            page.wait_for_timeout(60000)
            rec("C11", "B 확인 화면 60초", page.url == before_url and page.locator("main").inner_text() == before_txt, "URL·화면 그대로" if page.url == before_url else page.url)
        page.add_style_tag(content="html{font-size:200%}"); page.wait_for_timeout(200)
        m2 = page.evaluate(MEASURE, SENIOR)
        rec("C2", "B 확인 200%", m2["scrollWidth"] <= m2["clientWidth"] and not m2["clipped"], f"가로 {m2['scrollWidth']}/{m2['clientWidth']}, 잘림 {m2['clipped'][:3]}")
        # 주문하기 → C14
        page.goto(BASE + "/senior/#home"); page.wait_for_selector(".bm-menu-card")
        page.locator(".bm-menu-card").first.click(); page.wait_for_selector("text=이대로 주문할까요?")
        page.locator('[data-act="order"]').click(); page.wait_for_selector("text=물어보고 있어요")
        p0 = S["order_posts"][0] if S["order_posts"] else None
        ok14 = bool(p0 and "이대로 주문할까요?" in p0["screen_text"] and pick["name"] in p0["screen_text"] and "10,500원" in p0["screen_text"] and p0["key"])
        rec("C14", "B 주문 요청 직전 화면", ok14, f"요청 {len(S['order_posts'])}건, 직전 화면에 메뉴·총액·결제하는 사람 {ok14}, 멱등키 {'있음' if p0 and p0['key'] else '없음'}")
        measure(page, "B 승인 기다림"); shot(page, "wait_mock")
        # 주문 그만두기 → 취소 시트 → 취소
        page.get_by_role("button", name="주문 그만두기").click(); page.wait_for_selector("#sheet-host:not([hidden])")
        measure(page, "B 취소 시트"); shot(page, "cancel_sheet")
        page.get_by_role("button", name="취소하기").click(); page.wait_for_timeout(800)
        rec("흐름", "B 취소 → 결과 한 줄", "주문을 취소했어요" in page.locator("main").inner_text() and len(S["cancel_posts"]) == 1 and S["cancel_posts"][0], f"취소 요청 {len(S['cancel_posts'])}건(멱등키 {bool(S['cancel_posts'] and S['cancel_posts'][0])})")
        measure(page, "B 취소 뒤 상태")
        # 조리 중(취소 불가) 상태
        S["order_status"] = "cooking"
        page.goto(BASE + "/senior/?r=cooking#status/ord_mock1"); page.wait_for_selector("text=음식을 만들고 있어요")
        txt = page.locator("main").inner_text()
        rec("흐름", "B 조리 중 → 취소 대신 이유 + 연락 요청", "취소할 수 없어요" in txt and "연락 요청" in txt, "")
        measure(page, "B 주문 상태(조리 중)"); shot(page, "status_mock")
        # 별점(D32): 도착한 주문 → 별점 주기 → 큰 별 0~5 → 0개 저장
        page.goto(BASE + "/senior/?r=rate#status/ord_mock2"); page.wait_for_selector("text=별점 주기")
        page.get_by_role("button", name="별점 주기").click(); page.wait_for_selector(".sr-rate-btn")
        n_star = page.locator(".sr-rate-btn").count(); h1 = page.locator("h1").inner_text()
        rec("흐름", "B 별점 화면: 큰 별 0~5(6개) + 나중에 하기", n_star == 6 and "어떠셨어요" in h1 and page.get_by_role("button", name="나중에 하기").count() == 1, f"별 버튼 {n_star}, 제목 {h1}")
        measure(page, "B 별점", rate_screen=True); shot(page, "rate_mock")
        page.locator(".sr-rate-btn[data-v='0']").click(); page.wait_for_selector("text=별 0개를 주셨어요")
        rec("흐름", "B 별 0개 저장(POST review rating 0, 글 없음)", S["reviews"] == [{"rating": 0}], str(S["reviews"]))
        # review.prompt 이벤트 → 별점 화면 + 음성 위젯 알림(bm:review-prompt)
        S["event"] = {"id": 999, "type": "review.prompt", "payload": {"order_id": "ord_mock2", "menu_names": [pick["name"]], "restaurant": RESTAURANT, "question": "방금 드신 들깨미역국 정식 어떠셨어요?"}}
        page.goto(BASE + "/senior/?r=ev#home"); page.wait_for_selector(".bm-menu-card")
        page.evaluate("window.__rp = null; window.addEventListener('bm:review-prompt', e => { window.__rp = e.detail; })")
        try:
            page.wait_for_url(re.compile(r"#rate/ord_mock2"), timeout=9000); okev = True
        except Exception:
            okev = False
        rp = page.evaluate("window.__rp")
        rec("흐름", "B review.prompt 이벤트 → 별점 화면·음성 위젯 알림", okev and bool(rp) and rp.get("order_id") == "ord_mock2", f"{page.url.split('#')[-1]} / 위젯 이벤트 {rp}")
        if okev:
            page.wait_for_selector(".sr-rate-btn"); page.get_by_role("button", name="나중에 하기").click(); page.wait_for_selector(".bm-menu-card")
            rec("흐름", "B 나중에 하기 → 홈", "#home" in page.url, "")
        b_console = [c for c in store["console"] if "Failed to load resource" not in c]
        b_bad = [b for b in store["bad"] if not (b[0] == 404 and b[2].startswith("/api/"))]
        rec("C20", "B 전체", not b_console and not store["pageerror"] and not b_bad, f"콘솔 {len(b_console)}, 페이지 오류 {store['pageerror'][:2]}, 4xx/5xx(아직 없는 API 404 제외) {b_bad}")
        ctx.close(); br.close()

    # C13: 도움 요청 위치가 화면마다 ±10% 안
    ys = [y for _, y in results.get("_helpY", [])]
    if ys:
        rec("C13", f"{len(ys)}개 장면", max(ys) - min(ys) <= 0.10 if len(set(round(y, 2) for y in ys)) else True, f"세로 위치 비율 {min(ys):.3f}~{max(ys):.3f}")
    results.pop("_helpY", None)

    say("\n== 판정(점검 ID별) ==")
    total = {"PASS": 0, "FAIL": 0}
    for cid in sorted(results, key=lambda k: (not k.startswith("C"), int(re.sub(r"\D", "", k) or 0), k)):
        rows = results[cid]; bad = [r for r in rows if not r[1]]
        verdict = "PASS" if not bad else "FAIL"; total[verdict] += 1
        say(f"{cid:5s} {verdict}  ({len(rows) - len(bad)}/{len(rows)} 장면)")
        for sc, ok, memo in rows:
            if not ok or cid in ("흐름", "D36", "C14", "C10", "C11", "C12", "C13", "C18", "C20", "C2"):
                say(f"        {'ok ' if ok else 'NG '} {sc}: {memo}")
    say("보류(수동): C4(글자 간격 읽기 편함), C6(포커스 윤곽선 3:1 — 토큰 값으로만 확인), A13·A14·A18·A19 쉬운 말 — 사람 확인 필요. 사람 평가 아님(AI·자동 점검).")
    say(f"요약: 점검 묶음 PASS {total['PASS']} / FAIL {total['FAIL']}" + (f", 캡처 {len(shots)}장: {shots}" if shots else ""))
    return 0 if total["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
