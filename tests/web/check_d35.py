"""T040 추가(D35) 아동은 보호자가 고른 메뉴만 · 아이 화면 금액 없음. Playwright(headless Chromium), 390×844, 전부 실제 API.
실행: scripts/run_dev.sh 8666 을 띄운 뒤  python3 tests/web/check_d35.py [http://127.0.0.1:8666] [--shots]
하는 일: 보호자 '허용 메뉴'(아이 하늘) 탭 — 상단 안내·'모든 메뉴' 선택지 없음·메뉴마다 알레르기 줄과 영양 줄(출처 없는 수치 없음)
→ 하늘의 고른 메뉴를 비움(menus_mode all 로) → 간편 주문 API 가 child_menu_not_set 으로 막는지 → 아이 화면 안내 문구·금액/한도 글자 없음
→ 미취학 별도 같은 확인 → 하늘 메뉴 되돌리기."""
import json, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8666")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
PRICE = re.compile(r"\d[\d,]*\s*원")
res = {"steps": [], "js_errors": [], "api_status": {}, "pages": {}}

def step(name, ok, detail=""):
    res["steps"].append({"step": name, "ok": bool(ok), "detail": detail}); print(("OK  " if ok else "FAIL"), name, detail)

def call(pg, method, path, body=None, slot="guardian", idem=False):
    return pg.evaluate("""async ([m,p,b,s,i])=>{const h={'X-BM-Slot':s}; if(b!==null) h['Content-Type']='application/json'; if(i) h['Idempotency-Key']=crypto.randomUUID();
      const r=await fetch(p,{method:m,headers:h,body:b===null?undefined:JSON.stringify(b)}); let d=null; try{d=await r.json()}catch(e){}; return {status:r.status,data:d}}""", [method, path, body, slot, idem])

def measure(pg, name):
    pg.wait_for_timeout(300)
    sw = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    bad = pg.evaluate("(document.body.innerText.match(/\\b(undefined|null|NaN|false|true)\\b|\\[object/g)||[]).join(',')")
    if bad: res.setdefault("bad_text", {})[name] = bad
    res["pages"][name] = {"scroll": sw, "h_scroll": sw[0] > sw[1]}

def shot(pg, fname):
    if SHOTS:
        CAP.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(CAP / fname)); print("캡처", CAP / fname)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: res["js_errors"].append("pageerror: " + str(e)))
    pg.on("console", lambda m: res["js_errors"].append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text and "bad HTTP response" not in m.text else None)
    def on_resp(r):
        if "/api/" in r.url and r.status >= 400:
            k = f"{r.status} {r.request.method} {re.sub(r'[0-9]+|(ord|apr|pay)_[A-Za-z0-9]+', '#', r.url.split(BASE)[-1].split('?')[0])}"
            res["api_status"][k] = res["api_status"].get(k, 0) + 1
    pg.on("response", on_resp)
    pg.goto(BASE + "/?stay=1")
    al = call(pg, "GET", "/api/auth/demo-accounts", slot="app")["data"]["accounts"]
    g = next(a for a in al if a["role"] == "guardian")
    step("데모 로그인 보호자", call(pg, "POST", "/api/auth/demo-login", {"user_id": g["user_id"]})["status"] == 200, g.get("display_name", ""))
    fam = call(pg, "GET", "/api/family")["data"]["members"]
    kids = {m.get("child_age_band"): m for m in fam if m["member_role"] == "child"}
    sky = kids.get("lower_elementary")
    star = kids.get("preschool")
    LP = f"/api/family/members/{sky['id']}/limits"
    orig = call(pg, "GET", LP)["data"]["limits"]
    keep = {"menus_mode": orig.get("menus_mode"), "menu_ids": orig.get("allowed_menu_ids") or [], "excluded_menu_ids": orig.get("excluded_menu_ids") or []}

    # 1) 보호자 허용 메뉴 탭(아이)
    pg.goto(BASE + f"/guardian/#/member/{sky['id']}?tab=menus"); pg.wait_for_timeout(2500)
    body = pg.locator("#view").inner_text()
    step("보호자 아이 메뉴 탭: 상단 안내(건강·알레르기, 고른 메뉴만)", "미리 고른 메뉴만 아이가 주문할 수 있어요" in body and "당류·지방" in body, body.replace("\n", " ")[:90])
    step("보호자 아이 메뉴 탭: '모든 메뉴' 선택지 없음", pg.locator("input[name=menus_mode]").count() == 0 and "모든 메뉴" not in body, f"menus_mode 칸 {pg.locator('input[name=menus_mode]').count()}")
    n_menu = pg.locator("input[name=allow_m]").count()
    n_alg = pg.locator("[data-info=allergen]").count(); n_nut = pg.locator("[data-info=nutrition]").count()
    nut_txt = pg.locator("[data-info=nutrition]").all_inner_texts()
    honest = sum(t == "영양 정보는 아직 가게에서 받지 못했어요" for t in nut_txt)
    step("메뉴마다 알레르기 줄·영양 줄", n_menu > 0 and n_alg == n_menu and n_nut == n_menu, f"메뉴 {n_menu}, 알레르기 줄 {n_alg}, 영양 줄 {n_nut}")
    step("영양 수치는 출처 있을 때만(없으면 '받지 못했어요')", all(t == "영양 정보는 아직 가게에서 받지 못했어요" or "출처" in t for t in nut_txt), f"'받지 못했어요' {honest}/{len(nut_txt)}")
    measure(pg, "guardian_child_menus")
    pg.evaluate("(()=>{const e=document.querySelector('#view h2'); if(e){e.scrollIntoView({block:'start'}); window.scrollBy(0,-70)}})()")
    shot(pg, "v6_d35_guardian_child_menus.png")

    # 2) 하늘 고른 메뉴 비우기(모드 all 로 — D35: all 이어도 아이에겐 전체 허용이 아님)
    r = call(pg, "PUT", LP + "/allowed-menus", {"menus_mode": "all", "menu_ids": [], "excluded_menu_ids": []})
    step("시험 준비: 하늘 고른 메뉴 비움(menus_mode all)", r["status"] == 200, f"HTTP {r['status']}")
    for kid in (sky, star):
        if not kid: continue
        for o in (call(pg, "GET", f"/api/orders/active?for_user_id={kid['user_id']}")["data"] or {}).get("orders", []):
            call(pg, "POST", f"/api/orders/{o['id']}/cancel", {"reason_code": "etc"}, idem=True)
    kctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    kp = kctx.new_page()
    kp.on("pageerror", lambda e: res["js_errors"].append("child pageerror: " + str(e)))
    kp.on("console", lambda m: res["js_errors"].append("child console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    kp.goto(BASE + "/?stay=1")
    step("데모 로그인 하늘", call(kp, "POST", "/api/auth/demo-login", {"user_id": sky["user_id"]}, slot="child")["status"] == 200)
    reco = call(kp, "GET", "/api/recommendations?include_more=true", slot="child")
    rd = reco["data"] or {}
    n_cards = len((rd.get("cards") or []) + (rd.get("more") or []))
    step("서버: 고른 메뉴 없는 아이 추천 0개", reco["status"] == 200 and n_cards == 0, f"HTTP {reco['status']} 카드 {n_cards} zero_result_reason {rd.get('zero_result_reason')}")
    anymenu = (keep["menu_ids"] or [1])[0]
    q = call(kp, "POST", "/api/cart/quick", {"menu_id": anymenu, "quantity": 1}, slot="child")
    code = (q.get("data") or {}).get("code") or (((q.get("data") or {}).get("error") or {}).get("code"))
    lim = (((q.get("data") or {}).get("cart") or {}).get("limit") or {})
    step("서버: 간편 주문이 child_menu_not_set 으로 막힘", code == "child_menu_not_set" or lim.get("block_code") == "child_menu_not_set", f"HTTP {q['status']} code {code} block_code {lim.get('block_code')}")
    kp.goto(BASE + "/child/#pick"); kp.wait_for_timeout(2500)
    txt = kp.locator("#main").inner_text()
    step("아이 화면(하늘): '메뉴를 골라 주면 주문할 수 있어요' 안내", "골라 주면 주문할 수 있어요" in txt, txt.replace("\n", " ")[:90])
    step("아이 화면(하늘): 금액·한도 글자 없음", not PRICE.search(txt) and "한도" not in txt, str(PRICE.findall(txt)))
    measure(kp, "child_no_menu_lower"); shot(kp, "v6_d35_child_no_menu.png")
    # 미취학(별): 고른 메뉴가 있으면 그대로 두고 화면 금액만 본다(데이터를 바꾸지 않음)
    if star:
        sl = call(pg, "GET", f"/api/family/members/{star['id']}/limits")["data"]["limits"]
        call(kp, "POST", "/api/auth/demo-login", {"user_id": star["user_id"]}, slot="child")
        kp.goto(BASE + "/child/?s=2#pick"); kp.wait_for_timeout(2500)
        t2 = kp.locator("#main").inner_text()
        has = bool(sl.get("allowed_menu_ids"))
        step(f"아이 화면(별, 미취학, 고른 메뉴 {len(sl.get('allowed_menu_ids') or [])}개): 금액·한도 글자 없음" + ("" if has else " + 그림과 짧은 안내"),
             not PRICE.search(t2) and "한도" not in t2 and (has or ("골라 주면" in t2 and kp.locator(".bm-state__art").count() == 1)), t2.replace("\n", " ")[:80])
        measure(kp, "child_star")

    # 3) 되돌리기
    r = call(pg, "PUT", LP + "/allowed-menus", keep)
    back = call(pg, "GET", LP)["data"]["limits"]
    step("정리: 하늘 고른 메뉴 되돌리기", r["status"] == 200 and sorted(back.get("allowed_menu_ids") or []) == sorted(keep["menu_ids"]), f"HTTP {r['status']} {back.get('menus_mode')} {back.get('allowed_menu_ids')}")
    b.close()

hs = [k for k, v in res["pages"].items() if v.get("h_scroll")]
print("\n화면", len(res["pages"]), "개 · 가로 스크롤", len(hs), hs)
print("자바스크립트 오류", len(res["js_errors"]), res["js_errors"][:5])
print("화면에 나온 내부 값", res.get("bad_text", {}))
print("API 4xx/5xx", json.dumps(res["api_status"], ensure_ascii=False))
fails = [s for s in res["steps"] if not s["ok"]]
print("단계", len(res["steps"]), "· 실패", len(fails))
Path(__file__).with_name("check_d35_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(1 if fails or hs or res["js_errors"] or res.get("bad_text") else 0)
