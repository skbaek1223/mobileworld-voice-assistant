"""T030 일반 사용자 화면(/app/) 브라우저 점검 — Playwright(headless Chromium), 390×844.
실행: scripts/run_dev.sh 8650 을 띄운 뒤  python3 tests/web/check_app.py [http://127.0.0.1:8650] [--shots]
하는 일: 데모 일반 사용자로 들어가 홈 → 데모 가게 → 메뉴(옵션) → 담기 → 장바구니 → 주문 확인 → 주문 → 테스트 결제창 → 주문 상태 까지 실제 API 로 눌러 본다.
기록: 화면마다 가로 스크롤(scrollWidth/clientWidth), 자바스크립트 오류(pageerror·console.error 중 리소스 404 제외), API 4xx/5xx 수."""
import json, re, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8650")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
res = {"pages": {}, "steps": [], "js_errors": [], "api_status": {}}

def step(name, ok, detail=""):
    res["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    print(("OK  " if ok else "FAIL"), name, detail)

def measure(pg, name):
    pg.wait_for_timeout(400)
    sw = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    bad = pg.evaluate("(document.body.innerText.match(/\\b(undefined|null|NaN|false|true)\\b|\\[object/g)||[]).join(',')")
    if bad: res.setdefault("bad_text", {})[name] = bad
    res["pages"][name] = {"scroll": sw, "h_scroll": sw[0] > sw[1]}
    if SHOTS:
        CAP.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(CAP / f"v6_app_{name}.png"), full_page=False)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: res["js_errors"].append("pageerror: " + str(e)))
    pg.on("console", lambda m: res["js_errors"].append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text and "bad HTTP response" not in m.text else None)
    def on_resp(r):
        if "/api/" in r.url and r.status >= 400:
            k = f"{r.status} {r.request.method} {re.sub(r'[0-9]+|ord_[A-Za-z0-9]+', '#', r.url.split(BASE)[-1].split('?')[0])}"
            res["api_status"][k] = res["api_status"].get(k, 0) + 1
    pg.on("response", on_resp)

    pg.goto(BASE + "/?stay=1")
    accts = pg.evaluate("fetch('/api/auth/demo-accounts').then(r=>r.json())")["accounts"]
    gen = next(a for a in accts if a["role"] == "general")
    st = pg.evaluate("""async (u)=>{const r=await fetch('/api/auth/demo-login',{method:'POST',headers:{'Content-Type':'application/json','X-BM-Slot':'app'},body:JSON.stringify({user_id:u})});
      await fetch('/api/cart',{method:'DELETE',headers:{'X-BM-Slot':'app'}}); return r.status}""", gen["user_id"])
    step("데모 일반 사용자 로그인(slot app)", st == 200, f"HTTP {st}")

    pg.goto(BASE + "/app/"); pg.wait_for_selector("h1"); pg.wait_for_timeout(1200)
    cards = pg.locator(".bm-store-card").count()
    step("홈: 가게 카드", cards > 0, f"{cards}개")
    prep = pg.locator(".bm-store-card .bm-badge--prep").count()
    step("홈: 입점 준비 중 표시", prep > 0, f"{prep}개")
    measure(pg, "home")

    pg.goto(BASE + "/app/#/list?status=candidate"); pg.wait_for_timeout(1200)
    measure(pg, "list_candidate")
    pg.locator(".bm-store-card").first.click(); pg.wait_for_timeout(1200)
    order_btn = pg.locator("[data-act=add]").count() + pg.locator(".bm-cartbar").count()
    src = pg.locator("text=조사 출처").count()
    step("입점 준비 중 가게: 주문 버튼 없음 + 메뉴마다 조사 출처", order_btn == 0 and src > 0, f"주문 버튼 {order_btn}, 출처 표시 {src}")
    measure(pg, "store_candidate")

    pg.goto(BASE + "/app/#/store/1"); pg.wait_for_timeout(1200)
    step("데모 가게 상세: 데모 표시", pg.locator(".bm-badge--demo").count() > 0)
    measure(pg, "store_demo")
    pg.locator(".bm-menu-card").first.click(); pg.wait_for_timeout(1200)
    measure(pg, "menu")
    radios = pg.locator("input[type=radio][data-change=opt]")
    if radios.count():
        radios.first.evaluate("e=>e.click()"); pg.wait_for_timeout(300)
    pg.locator("[data-act=add]").click(); pg.wait_for_timeout(1200)
    step("메뉴 담기 → 확인 시트", pg.locator(".bm-sheet").count() == 1)
    pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1200)
    items = pg.locator("[data-act=iqty]").count()
    step("장바구니: 담긴 메뉴", items > 0, f"수량 버튼 {items}")
    pg.locator("[data-act=iqty][data-q='2']").first.click(); pg.wait_for_timeout(1000)
    q = pg.locator(".bm-stepper__value").first.inner_text()
    step("장바구니: 수량 더하기(PATCH)", q.strip() == "2", f"수량 {q}")
    measure(pg, "cart")
    pg.locator("a[href='#/checkout']").click(); pg.wait_for_timeout(1500)
    measure(pg, "checkout")
    if pg.locator("input[name=addr]").count() and not pg.locator("input[name=addr]:checked").count():
        pg.locator("input[name=addr]").first.check(force=True); pg.wait_for_timeout(1000)
    pg.locator("[data-act=order]").click(); pg.wait_for_timeout(600)
    step("주문 재확인 시트", pg.locator(".bm-sheet").count() == 1)
    pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(2500)
    h = pg.evaluate("location.hash")
    step("주문 만들기 → 결제 또는 상태 화면", h.startswith("#/pay/") or h.startswith("#/order/"), h)
    order_id = h.split("/")[-1]
    if h.startswith("#/pay/"):
        measure(pg, "pay")
        if pg.locator("[data-act=open-checkout]").count():
            pg.locator("[data-act=open-checkout]").click(); pg.wait_for_timeout(2000)
            step("테스트 결제창 열림", "/mockpg/" in pg.url, pg.url.split("?")[0])
            if SHOTS: pg.screenshot(path=str(CAP / "v6_app_mockpg.png"))
            btn = pg.locator("button:has-text('승인'), input[type=submit]")
            if btn.count():
                btn.first.click(); pg.wait_for_timeout(3000)
            step("결제 뒤 돌아옴", "/mockpg/" not in pg.url, pg.url)
    pg.goto(BASE + f"/app/#/order/{order_id}"); pg.wait_for_timeout(1500)
    status = pg.locator(".bm-status__now").inner_text() if pg.locator(".bm-status__now").count() else ""
    step("주문 상태 화면", bool(status), status)
    measure(pg, "order")
    if pg.locator("[data-act=cancel]").count():
        pg.locator("[data-act=cancel]").click(); pg.wait_for_timeout(500)
        pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(2000)
        st2 = pg.locator(".bm-status__now").inner_text()
        step("주문 취소(멱등키)", "취소" in st2 or pg.locator("text=취소 요청을 보냈어요").count() > 0, st2)
    for name, hsh in [("orders", "#/orders?tab=past"), ("search", "#/search?q=죽"), ("favorites", "#/favorites"), ("my", "#/my"), ("addresses", "#/addresses"),
                      ("address_new", "#/addresses/new"), ("coupons", "#/coupons"), ("inquiries", "#/inquiries"), ("inquiry_new", "#/inquiries/new"),
                      ("notifications", "#/notifications"), ("settings", "#/settings"), ("sessions", "#/sessions"), ("privacy", "#/privacy"), ("credits", "#/credits")]:
        pg.goto(BASE + "/app/" + hsh); pg.wait_for_timeout(1200)
        state = pg.evaluate("(document.querySelector('#view [data-state]')||{}).dataset?.state || 'ok'")
        res["pages"].setdefault(name, {})
        measure(pg, name); res["pages"][name]["state"] = state
    # 찾기 결과
    pg.goto(BASE + "/app/#/search?q=죽"); pg.wait_for_timeout(1200)
    step("찾기: 결과 수 표시", pg.locator("text=/가게 \\d+곳, 메뉴 \\d+개/").count() == 1)
    # 받는 곳 추가(서비스 지역 밖)
    pg.goto(BASE + "/app/#/addresses/new"); pg.wait_for_timeout(1000)
    pg.select_option("#ad-area", "other"); pg.fill("#ad-sg", "종로구"); pg.fill("#ad-dong", "시험동"); pg.fill("#ad-detail", "(시연) 1번지")
    pg.evaluate("document.querySelector('input[name=is_default]').checked=false")
    pg.locator("form[data-form=addr] [type=submit]").click(); pg.wait_for_timeout(1200)
    t = pg.locator(".bm-sheet__title").inner_text() if pg.locator(".bm-sheet__title").count() else ""
    step("받는 곳 추가: 서비스 지역 밖 안내", "배달하지 않는" in t, t)
    # 좁은 폭(320)·글자 '아주 크게'(xl)에서도 가로 스크롤이 없는지
    pg.set_viewport_size({"width": 320, "height": 640})
    for name, hsh in [("home", "#/"), ("store_demo", "#/store/1"), ("menu", "#/menu/1"), ("cart", "#/cart"), ("checkout", "#/checkout"), ("orders", "#/orders?tab=past"), ("my", "#/my")]:
        pg.goto(BASE + "/app/" + hsh); pg.wait_for_timeout(1000)
        pg.evaluate("document.documentElement.dataset.fontScale='xl';document.documentElement.dataset.buttonScale='xl'")
        measure(pg, f"{name}_320_xl")
    b.close()

hs = [k for k, v in res["pages"].items() if v.get("h_scroll")]
print("\n화면", len(res["pages"]), "개 · 가로 스크롤", len(hs), hs)
print("자바스크립트 오류", len(res["js_errors"]), res["js_errors"][:5])
print("화면에 나온 내부 값(undefined·null·true 등)", res.get("bad_text", {}))
print("API 4xx/5xx", json.dumps(res["api_status"], ensure_ascii=False))
print("준비 중 상태 화면", [k for k, v in res["pages"].items() if v.get("state") == "preparing"])
fails = [s for s in res["steps"] if not s["ok"]]
print("단계", len(res["steps"]), "· 실패", len(fails))
out = Path(__file__).with_name("check_app_result.json"); out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(1 if fails or hs or res["js_errors"] or res.get("bad_text") else 0)
