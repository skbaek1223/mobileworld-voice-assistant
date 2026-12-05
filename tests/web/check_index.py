"""T030·T043(D37) 첫 화면(/)·로그인·가입·가족 번호·데모·나란히 보기(/split.html)·PWA 점검 — Playwright(headless Chromium), 390×844(나란히 보기는 1440×900).
실행: scripts/run_dev.sh 8650 을 띄운 뒤  python3 tests/web/check_index.py [http://127.0.0.1:8650] [--shots] [--all-shots]
--shots: D37·D38 캡처 v6_d37_index_start.png · v6_d37_split_1440.png · v6_d37_split_child_1440.png · v6_d38_signup.png"""
import json, random, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8650")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
res = {"pages": {}, "steps": [], "js_errors": [], "api_status": {}}

def step(name, ok, detail=""):
    res["steps"].append({"step": name, "ok": bool(ok), "detail": detail}); print(("OK  " if ok else "FAIL"), name, detail)
def measure(pg, name):
    pg.wait_for_timeout(300)
    sw = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    bad = pg.evaluate("(document.body.innerText.match(/\\b(undefined|null|NaN|false|true)\\b|\\[object/g)||[]).join(',')")
    if bad: res.setdefault("bad_text", {})[name] = bad
    res["pages"][name] = {"scroll": sw, "h_scroll": sw[0] > sw[1]}
    if "--all-shots" in sys.argv: CAP.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(CAP / f"v6_index_{name}.png"))  # T030 캡처(기본은 D37 캡처 3장만)
def call(pg, method, path, body=None, slot="app"):
    return pg.evaluate("""async ([m,p,b,s])=>{const h={'X-BM-Slot':s}; if(b!==null) h['Content-Type']='application/json';
      const r=await fetch(p,{method:m,headers:h,body:b===null?undefined:JSON.stringify(b)}); let d=null; try{d=await r.json()}catch(e){}; return {status:r.status,data:d}}""", [method, path, body, slot])
def hook(pg):
    pg.on("pageerror", lambda e: res["js_errors"].append("pageerror: " + str(e)))
    pg.on("console", lambda m: res["js_errors"].append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    def on_resp(r):
        if "/api/" in r.url and r.status >= 400:
            k = f"{r.status} {r.request.method} {re.sub(r'[0-9]+', '#', r.url.split(BASE)[-1].split('?')[0])}"
            res["api_status"][k] = res["api_status"].get(k, 0) + 1
    pg.on("response", on_resp)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page(); hook(pg)
    pg.goto(BASE + "/"); pg.wait_for_timeout(1500)
    roles = pg.locator(".bm-role-btn").count()
    step("시작 화면: 역할 버튼 4개 + 운영자 링크", roles == 4 and pg.locator("a[href='/admin/']").count() == 1, f"역할 {roles}")
    names = pg.locator(".bm-role-btn").all_inner_texts()
    mb = pg.locator(".bm-role-btn[href='/merchant/']")
    step("D37: '혼자 주문하기' 없음 · '가게 사장님으로 시작' 버튼(→ /merchant/, 사장님 그림)",
         "혼자 주문하기" not in pg.locator("#view").inner_text() and mb.count() == 1 and "가게 사장님으로 시작" in mb.inner_text() and "주문을 받고 관리해요" in mb.inner_text()
         and mb.locator("img[src='/shared/brand/role-merchant.svg']").count() == 1, " / ".join(n.replace(chr(10), " ") for n in names))
    sl = pg.locator("#split-link")
    sl_top = sl.bounding_box()["y"] if sl.count() else 9999
    first_role_top = pg.locator(".bm-role-btn").first.bounding_box()["y"]
    step("D37: '보호자·어르신 나란히 보기' 버튼이 역할 버튼보다 위·첫 화면 안", sl.count() == 1 and "보호자·어르신 나란히 보기" in sl.inner_text() and sl_top < first_role_top and sl_top < 844, f"버튼 y={sl_top:.0f}, 첫 역할 y={first_role_top:.0f}")
    sb = pg.locator(".bm-role-btn--senior")
    step("D38-1: '어르신으로 시작' → 가족 번호 입력(#/code/senior), 안내 '가족 번호를 눌러요'", sb.get_attribute("href") == "#/code/senior" and "가족 번호를 눌러요" in sb.inner_text(), sb.inner_text().replace(chr(10), " "))
    img = call(pg, "GET", "/shared/brand/role-merchant.svg")
    step("사장님 그림 파일 200", img["status"] == 200, str(img["status"]))
    step("시작 화면: 테스트 띠", "테스트" in pg.locator(".bm-teststrip").inner_text())
    measure(pg, "start")
    sb.click(); pg.wait_for_timeout(600)
    step("D38-1: 어르신 버튼 누르면 키패드 화면", "#/code/senior" in pg.url and pg.locator(".bm-keypad").count() == 1, pg.url.split(BASE)[-1])
    pg.goto(BASE + "/?stay=1"); pg.wait_for_timeout(1000)
    if SHOTS: pg.screenshot(path=str(CAP / "v6_d37_index_start.png"))
    # 가게 사장님 버튼 → 기존 사장님 로그인(데모 사장님 계정 보임)
    mb.click(); pg.wait_for_url("**/merchant/**", timeout=8000); pg.wait_for_timeout(1500)
    demo_txt = pg.locator("[data-demo-list]").inner_text() if pg.locator("[data-demo-list]").count() else ""
    step("가게 사장님 버튼 → /merchant/ 로그인 + 데모 사장님 계정", "/merchant/" in pg.url and pg.locator("[data-login]").count() == 1 and "사장님" in demo_txt, demo_txt.replace(chr(10), " / "))
    pg.goto(BASE + "/"); pg.wait_for_timeout(1000)
    # 로그인 실패 → 성공(보호자)
    pg.click("a[href='#/login/guardian']"); pg.wait_for_timeout(500); measure(pg, "login")
    pg.fill("#lg-id", "demo"); pg.fill("#lg-pw", "wrong-password"); pg.click("#login-form [type=submit]"); pg.wait_for_timeout(1200)
    err = pg.locator("#lg-err").inner_text()
    step("로그인 틀림 → 쉬운 오류 문구", "맞지 않아요" in err, err)
    pg.fill("#lg-pw", "demo1234"); pg.click("#login-form [type=submit]"); pg.wait_for_url("**/guardian/**", timeout=8000); pg.wait_for_timeout(1500)
    step("보호자 로그인 → /guardian/", "/guardian/" in pg.url, pg.url)
    # 일반 사용자 계정으로 '보호자' 칸에서 로그인해도 맞는 화면으로
    pg.goto(BASE + "/?stay=1#/login/guardian"); pg.wait_for_timeout(800)
    pg.fill("#lg-id", "demouser"); pg.fill("#lg-pw", "demo1234"); pg.click("#login-form [type=submit]"); pg.wait_for_timeout(2500)
    step("다른 역할 계정 → 그 역할 화면(/app/)", "/app/" in pg.url, pg.url)
    # 가입: 역할 선택에 '혼자 주문하기' 없음(D37) → 검증 오류 → 성공(보호자)
    pg.goto(BASE + "/?stay=1#/login/general"); pg.wait_for_timeout(600)
    step("D37: 일반 로그인 화면에 가입 링크 없음", pg.locator("a[href='#/signup/general']").count() == 0)
    pg.goto(BASE + "/?stay=1#/login/senior"); pg.wait_for_timeout(600)
    step("D38-1: 어르신 로그인 화면에 가입 링크 없음", pg.locator("a[href^='#/signup']").count() == 0)
    pg.goto(BASE + "/?stay=1#/senior"); pg.wait_for_timeout(600)
    step("D38-1: 어르신 안내 화면에 '혼자 가입하기' 없음", pg.locator("a[href='#/signup/senior']").count() == 0 and "혼자 가입하기" not in pg.locator("#view").inner_text())
    pg.goto(BASE + "/?stay=1#/signup/guardian"); pg.wait_for_timeout(800); measure(pg, "signup")
    if SHOTS: pg.screenshot(path=str(CAP / "v6_d38_signup.png"))
    rv = pg.eval_on_selector_all("#signup-form input[name=role]", "els=>els.map(e=>[e.type,e.value])")
    ftxt = pg.locator("#view").inner_text()
    step("D37·D38-1: 가입 = 보호자만(역할 선택 칸 없음, '보호자로 가입')", rv == [["hidden", "guardian"]] and pg.locator("#signup-form fieldset[data-field=role]").count() == 0
         and "보호자로 가입" in pg.locator("h1").inner_text() and "혼자 주문하기" not in ftxt and "내 식사를 주문해요" not in ftxt, str(rv))
    pg.goto(BASE + "/?stay=1#/signup/senior"); pg.wait_for_timeout(600)
    rv2 = pg.eval_on_selector_all("#signup-form input[name=role]", "els=>els.map(e=>e.value)")
    step("D38-1: 주소 #/signup/senior 로 와도 보호자 가입만", rv2 == ["guardian"], str(rv2))
    pg.click("#signup-form [type=submit]"); pg.wait_for_timeout(400)
    n = pg.locator(".bm-error-text[data-for]").count()
    step("가입: 빈 칸 입력 오류", n >= 3, f"오류 줄 {n}")
    uid = "t030u" + str(random.randint(10000, 99999))
    pg.fill("#su-name", "시험사용자"); pg.fill("#su-id", uid); pg.fill("#su-pw", "pass1234!"); pg.fill("#su-pw2", "pass1234!")
    pg.evaluate("document.querySelectorAll('#signup-form input[type=checkbox]').forEach(e=>e.checked=true)")
    pg.click("#signup-form [type=submit]"); pg.wait_for_timeout(2500)
    step("가입(보호자) → /guardian/", "/guardian/" in pg.url, pg.url)
    # 가족 번호: 보호자가 아이 프로필·번호를 만들고, 아이 칸에서 키패드로 넣는다
    call(pg, "POST", "/api/auth/login", {"login_id": "demo", "password": "demo1234"}, slot="guardian")
    mem = call(pg, "POST", "/api/family/members", {"member_role": "child", "display_name": "번호시험", "child_age_band": "lower_elementary", "guardian_consent": True}, slot="guardian")
    inv = call(pg, "POST", f"/api/family/members/{mem['data']['member']['id']}/invite", None, slot="guardian")
    code = inv["data"]["invite"]["code"]
    pg.goto(BASE + "/?stay=1#/code/child"); pg.wait_for_timeout(800); measure(pg, "code")
    for d in "12345678": pg.click(f".bm-keypad [data-k='{d}']")  # (아이 칸)
    pg.click("[data-k=ok]"); pg.wait_for_timeout(1500)
    msg = pg.locator("#code-msg").inner_text()
    step("틀린 가족 번호 → 안내 문구", "맞지 않아요" in msg, msg)
    for d in code: pg.click(f".bm-keypad [data-k='{d}']")
    step("키패드 8칸 채움", pg.locator(".bm-code__slot.is-filled").count() == 8)
    pg.click("[data-k=ok]"); pg.wait_for_timeout(2500)
    step("맞는 가족 번호 → /child/", "/child/" in pg.url, pg.url)
    call(pg, "DELETE", f"/api/family/members/{mem['data']['member']['id']}", None, slot="guardian")
    # 데모로 둘러보기
    pg.goto(BASE + "/?stay=1#/demo"); pg.wait_for_timeout(1500); measure(pg, "demo")
    nd = pg.locator("[data-demo]").count()
    step("데모 계정 목록", nd >= 5, f"{nd}개")
    pg.locator("[data-demo][data-home='/senior/']").first.click(); pg.wait_for_timeout(2000)
    step("데모 어르신으로 들어감 → /senior/", "/senior/" in pg.url, pg.url)
    # 이미 들어와 있으면: 여러 역할이면 '이어서 하기' 목록
    pg.goto(BASE + "/"); pg.wait_for_timeout(1500)
    step("여러 역할 로그인 상태 → 이어서 하기 목록", pg.locator("text=이어서 하기").count() >= 2, str(pg.locator("text=이어서 하기").count()))
    # PWA
    man = call(pg, "GET", "/manifest.webmanifest")
    sw = pg.evaluate("navigator.serviceWorker.getRegistration('/').then(r=>!!r)")
    step("PWA: 매니페스트·서비스 워커 등록", man["status"] == 200 and sw, f"manifest {man['status']}, sw {sw}")
    ctx.set_offline(True)
    pg.goto(BASE + "/offline-test-page"); pg.wait_for_timeout(800)
    step("오프라인 안내 화면", "연결이 끊겼어요" in pg.content())
    ctx.set_offline(False)
    # 나란히 보기(D37: 세로 2분할 — 왼쪽 보호자, 오른쪽 어르신/어린이)
    def split_state(sp):
        urls = [f.url.split(BASE)[-1] for f in sp.frames[1:]]
        sw2 = sp.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        boxes = sp.evaluate("""['#pane-left .sp-phone','#pane-right .sp-phone'].map(q=>{const r=document.querySelector(q).getBoundingClientRect();return [r.x,r.y,r.width,r.height]})""")
        return urls, sw2, boxes
    def frame_ok(sp, part):
        f = next((f for f in sp.frames if part in f.url), None)
        return f is not None and f.locator("h1").count() > 0 and "/?role" not in f.url and "login" not in f.url
    sp = b.new_page(viewport={"width": 1440, "height": 900}); hook(sp)
    sp.goto(BASE + "/split.html"); sp.wait_for_timeout(5000)
    urls, sw2, boxes = split_state(sp)
    step("나란히 보기: 칸 2개(보호자·어르신), 음식점·일반 칸 없음", len(urls) == 2 and "/guardian/" in urls[0] and "/senior/" in urls[1] and sp.locator("#third, #f-third").count() == 0, " | ".join(urls))
    step("나란히 보기: 데모 자동 로그인 — 보호자·어르신 칸 화면 뜸", frame_ok(sp, "/guardian/") and frame_ok(sp, "/senior/"))
    who_in = lambda slot: ((call(sp, "GET", "/api/me", None, slot=slot).get("data") or {}).get("user") or {}).get("display_name")
    gn, sn = who_in("guardian"), who_in("senior")
    step("나란히 보기: 칸별 데모 계정 = 이정민(보호자)·김순자(어르신)", gn == "이정민" and sn == "김순자", f"{gn}, {sn}")
    L, Rb = boxes
    step("나란히 보기 1440×900: 왼쪽·오른쪽 나란히, 창 안에 들어옴, 크게(높이 ≥ 창의 80%)",
         L[0] + L[2] <= Rb[0] and abs(L[1] - Rb[1]) < 2 and Rb[0] + Rb[2] <= 1440 and L[1] + L[3] <= 900 and L[3] >= 0.8 * 900,
         f"왼쪽 {L[2]:.0f}×{L[3]:.0f}@({L[0]:.0f},{L[1]:.0f}) 오른쪽 x={Rb[0]:.0f} 비율 {L[3]/L[2]:.3f}")
    res["pages"]["split_1440"] = {"scroll": sw2, "h_scroll": sw2[0] > sw2[1]}
    pressed = sp.locator("#pick [aria-pressed=true]").inner_text()
    step("토글 기본 = 어르신", pressed == "어르신", pressed)
    if SHOTS: sp.screenshot(path=str(CAP / "v6_d37_split_1440.png"))
    sp.click("#pick [data-who=child]"); sp.wait_for_timeout(4000)
    urls, sw2, boxes = split_state(sp)
    cn = who_in("child")
    step("토글 [어린이] → 오른쪽 /child/(하늘), 주소 #child", len(urls) == 2 and "/child/" in urls[1] and sp.url.endswith("#child") and frame_ok(sp, "/child/") and cn == "하늘", " | ".join(urls) + f" {sp.url.split(BASE)[-1]} {cn}")
    res["pages"]["split_child_1440"] = {"scroll": sw2, "h_scroll": sw2[0] > sw2[1]}
    if SHOTS: sp.screenshot(path=str(CAP / "v6_d37_split_child_1440.png"))
    sp.close()
    # 주소 #child 로 바로 열기(새 브라우저 상태)
    c2 = b.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR"); sp = c2.new_page(); hook(sp)
    sp.goto(BASE + "/split.html#child"); sp.wait_for_timeout(5000)
    urls, sw2, boxes = split_state(sp)
    step("주소 #child 로 열기 → 어린이 칸·토글 어린이", len(urls) == 2 and "/child/" in urls[1] and sp.locator("#pick [aria-pressed=true]").inner_text() == "어린이" and frame_ok(sp, "/child/"), " | ".join(urls))
    # 좁은 화면(폭 < 820): 위아래로 쌓기, 가로 스크롤 없음
    for w, h in ((800, 900), (390, 844)):
        sp.set_viewport_size({"width": w, "height": h}); sp.wait_for_timeout(600)
        urls, sw2, boxes = split_state(sp)
        L, Rb = boxes
        step(f"나란히 보기 {w}×{h}: 위아래로 쌓기·가로 스크롤 없음", Rb[1] >= L[1] + L[3] and sw2[0] <= sw2[1] and L[0] + L[2] <= w, f"왼쪽 아래 {L[1]+L[3]:.0f} 오른쪽 위 {Rb[1]:.0f} 폭 {L[2]:.0f} scroll {sw2}")
        res["pages"][f"split_{w}"] = {"scroll": sw2, "h_scroll": sw2[0] > sw2[1]}
    c2.close()
    b.close()

hs = [k for k, v in res["pages"].items() if v.get("h_scroll")]
print("\n화면", len(res["pages"]), "개 · 가로 스크롤", len(hs), hs)
print("자바스크립트 오류", len(res["js_errors"]), res["js_errors"][:5])
print("화면에 나온 내부 값(undefined·null·true 등)", res.get("bad_text", {}))
print("API 4xx/5xx", json.dumps(res["api_status"], ensure_ascii=False))
fails = [s for s in res["steps"] if not s["ok"]]
print("단계", len(res["steps"]), "· 실패", len(fails))
Path(__file__).with_name("check_index_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(1 if fails or hs or res["js_errors"] or res.get("bad_text") else 0)
