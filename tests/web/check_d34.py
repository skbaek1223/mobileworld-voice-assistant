"""T040(D34) 같은 메뉴 여러 개 → 보호자 승인. Playwright(headless Chromium), 390×844, 전부 실제 API.
실행: scripts/run_dev.sh 8666 을 띄운 뒤  python3 tests/web/check_d34.py [http://127.0.0.1:8666] [--shots]
하는 일: 데모 보호자 → 어르신(김순자) 한도 탭의 '같은 메뉴 …개' 입력 확인(기본 3·범위 오류·비우면 끄기·저장)
→ 다른 승인 사유가 끼지 않게 금액 한도를 잠시 비움 → 어르신 장바구니 같은 메뉴 2개(사유 없음)·3개(사유 same_item_qty)
→ 어르신 주문 → awaiting_approval → 보호자 홈 승인 카드에 "같은 메뉴를 여러 개 주문하려고 해요" → 주문 취소·한도 되돌리기.
추가(Manager): 하루 한도 초과(over_limit)·'이 금액 넘으면 승인'(threshold) 승인 카드도 각각 사유 하나만 보이게 캡처. 아이 '주문마다 허락' 꺼짐 확인(D30)."""
import json, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8666")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
REASON_TXT = "같은 메뉴를 여러 개 주문하려고 해요"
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

def cancel_active(pg, uid):
    for o in (call(pg, "GET", f"/api/orders/active?for_user_id={uid}")["data"] or {}).get("orders", []):
        call(pg, "POST", f"/api/orders/{o['id']}/cancel", {"reason_code": "etc"}, idem=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR").new_page()
    pg.on("pageerror", lambda e: res["js_errors"].append("pageerror: " + str(e)))
    pg.on("console", lambda m: res["js_errors"].append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text and "bad HTTP response" not in m.text else None)
    def on_resp(r):
        if "/api/" in r.url and r.status >= 400:
            k = f"{r.status} {r.request.method} {re.sub(r'[0-9]+|(ord|apr|pay)_[A-Za-z0-9]+', '#', r.url.split(BASE)[-1].split('?')[0])}"
            res["api_status"][k] = res["api_status"].get(k, 0) + 1
    pg.on("response", on_resp)
    pg.goto(BASE + "/?stay=1")
    al = call(pg, "GET", "/api/auth/demo-accounts", slot="app")["data"]["accounts"]
    accts = {"guardian": next(a for a in al if a["role"] == "guardian"),
             "senior": next((a for a in al if a["role"] == "senior" and a.get("display_name") == "김순자"), next(a for a in al if a["role"] == "senior"))}
    for role, slot in [("guardian", "guardian"), ("senior", "senior")]:
        r = call(pg, "POST", "/api/auth/demo-login", {"user_id": accts[role]["user_id"]}, slot=slot)
        step(f"데모 로그인 {role}", r["status"] == 200, accts[role].get("display_name", ""))
    fam = call(pg, "GET", "/api/family")["data"]["members"]
    senior = next(m for m in fam if m["user_id"] == accts["senior"]["user_id"])  # 로그인한 어르신(김순자)과 같은 구성원
    LP = f"/api/family/members/{senior['id']}/limits"
    orig = call(pg, "GET", LP)["data"]["limits"]
    step("서버: limits 에 same_item_qty_threshold 있음(T039)", "same_item_qty_threshold" in orig, f"값 {orig.get('same_item_qty_threshold', '없음')}")
    keep = {k: orig.get(k) for k in ("per_order_max", "daily_max", "weekly_max", "monthly_max", "approval_threshold", "same_item_qty_threshold")}
    keep["require_approval_each_order"] = bool(orig.get("require_approval_each_order", orig.get("always_require_approval")))

    # 1) 한도 탭 입력
    call(pg, "PUT", LP, {"same_item_qty_threshold": 3})
    pg.goto(BASE + f"/guardian/#/member/{senior['id']}?tab=limits"); pg.wait_for_timeout(1500)
    inp = pg.locator("#lm-same_item_qty_threshold")
    lbl = pg.locator("label[for=lm-same_item_qty_threshold]").inner_text() if inp.count() else ""
    step("한도 탭: '같은 메뉴 … (개)' 입력 칸", inp.count() == 1 and "같은 메뉴" in lbl and not inp.is_disabled(), lbl)
    if inp.count() and not inp.is_disabled():
        step("한도 탭: 저장된 값 3 표시", inp.input_value() == "3", inp.input_value())
        for bad in ("1", "25"):
            inp.fill(bad); pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(500)
            step(f"한도 탭: {bad}개 → 범위 오류(2~20)", pg.locator(".bm-error-text[data-for=same_item_qty_threshold]").count() == 1)
        inp.fill(""); pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(1500)
        v = call(pg, "GET", LP)["data"]["limits"].get("same_item_qty_threshold", "없음")
        step("한도 탭: 비우고 저장 → 끄기(null)", v is None, str(v))
        pg.locator("#lm-same_item_qty_threshold").fill("3"); pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(1500)
        v = call(pg, "GET", LP)["data"]["limits"].get("same_item_qty_threshold", "없음")
        step("한도 탭: 3 저장(PUT limits)", v == 3, str(v))
        pg.locator("#lm-same_item_qty_threshold").scroll_into_view_if_needed(); pg.evaluate("window.scrollBy(0, -260)")
        measure(pg, "limits"); shot(pg, "v6_d34_guardian_limits.png")

    # 2) 시나리오 공통: 가족 모두의 진행 중 주문 취소(홈에 카드 1장만) → 한도 설정 → 어르신 주문 → 보호자 홈 승인 카드 캡처
    LABELS = {"same_item_qty": REASON_TXT, "over_limit": "한도를 넘었어요", "threshold": "정한 금액 이상이에요", "child_always": "주문마다 허락 받기로 정해 두었어요", "payment_request": "보호자가 직접 결제해야 해요"}
    for k in [m for m in fam if m["member_role"] == "child"]:
        lk = call(pg, "GET", f"/api/family/members/{k['id']}/limits")["data"]["limits"]
        on = bool(lk.get("require_approval_each_order", lk.get("always_require_approval")))
        step(f"아이 {k.get('display_name') or k['id']}: '주문마다 내 허락 받기' 꺼져 있음(D30)", not on, f"require_approval_each_order={on}, locked={lk.get('always_require_approval_locked')}")
    reco = call(pg, "GET", "/api/recommendations?include_more=true", slot="senior")["data"] or {}
    menu = ((reco.get("cards") or []) + (reco.get("more") or []) or [{}])[0]
    mid = menu.get("id")
    BASE_LIM = {"per_order_max": None, "daily_max": None, "weekly_max": None, "monthly_max": None, "approval_threshold": None,
                "require_approval_each_order": False, "same_item_qty_threshold": 3, "over_limit_action": "request_approval"}
    made = []

    def scenario(code, lim_body, qty, fname, ui_threshold=None):
        for m in fam: cancel_active(pg, m["user_id"])
        r = call(pg, "PUT", LP, dict(BASE_LIM, **lim_body))
        if ui_threshold is not None:   # 보호자가 한도 탭에서 직접 정한다
            pg.goto(BASE + f"/guardian/#/member/{senior['id']}?tab=limits"); pg.wait_for_timeout(1500)
            pg.fill("#lm-approval_threshold", str(ui_threshold)); pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(1500)
            r = {"status": 200 if call(pg, "GET", LP)["data"]["limits"].get("approval_threshold") == ui_threshold else 0}
        q = call(pg, "POST", "/api/cart/quick", {"menu_id": mid, "quantity": qty}, slot="senior")
        cart = (q.get("data") or {}).get("cart") or {}
        rs = (cart.get("limit") or {}).get("approval_reasons") or []
        cr = call(pg, "POST", "/api/orders", {"confirm": True}, slot="senior", idem=True)
        o = (cr.get("data") or {}).get("order") or {}
        amt = o.get("total_amount", (cart.get("amounts") or {}).get("total_amount"))
        step(f"[{code}] 한도 준비·장바구니 사유 {code} 하나만 → 주문 awaiting_approval", r["status"] == 200 and rs == [code] and o.get("status") == "awaiting_approval",
             f"{menu.get('name')} {qty}개 {amt}원, 사유 {rs}, 주문 {o.get('status') or json.dumps(cr.get('data'), ensure_ascii=False)[:100]}")
        pg.goto(BASE + "/guardian/#/"); pg.wait_for_timeout(2200)
        cards = pg.locator("article.bm-card:has([data-act=approve])")
        cap = cards.first.locator("p.bm-caption").first.inner_text() if cards.count() else ""
        others = [v for k, v in LABELS.items() if k != code and v in cap]
        step(f"[{code}] 보호자 홈: 승인 카드 1장, 사유 '{LABELS[code]}'만", cards.count() == 1 and cap.startswith(LABELS[code]) and not others, f"카드 {cards.count()}, 문구 '{cap}'")
        # 홈은 주기적으로 다시 그려지므로 locator 대신 그때그때 찾아 스크롤
        pg.evaluate("(()=>{const b=document.querySelector('article.bm-card [data-act=approve]'); if(b){b.closest('article').scrollIntoView({block:'start'}); window.scrollBy(0,-200)}})()")
        measure(pg, "home_" + code); shot(pg, fname)
        made.append({"capture": fname, "member": accts["senior"].get("display_name"), "menu": menu.get("name"), "qty": qty, "total_amount": amt, "limits": dict(lim_body, **({"approval_threshold": ui_threshold} if ui_threshold else {})), "reasons": rs, "card_text": cap})
        return o

    # 같은 메뉴 2개는 사유 없음(기준 3)
    for m in fam: cancel_active(pg, m["user_id"])
    call(pg, "PUT", LP, BASE_LIM)
    q2 = call(pg, "POST", "/api/cart/quick", {"menu_id": mid, "quantity": 2}, slot="senior")
    l2 = ((q2.get("data") or {}).get("cart") or {}).get("limit") or {}
    step("어르신 같은 메뉴 2개 → 승인 사유 없음", q2["status"] == 200 and not (l2.get("approval_reasons") or []), f"{menu.get('name')} 사유 {l2.get('approval_reasons')}")
    scenario("same_item_qty", {}, 3, "v6_d34_guardian_home_same_item.png")
    pg.goto(BASE + "/guardian/#/approvals?status=all"); pg.wait_for_timeout(1800)
    step("승인 요청 목록에도 같은 사유 문구", pg.locator(f"text={REASON_TXT}").count() >= 1)
    measure(pg, "approvals")
    # 하루 한도를 넘는 주문(1개, 한도 5,000원)
    scenario("over_limit", {"daily_max": 5000}, 1, "v6_d34_guardian_over_limit.png")
    # '이 금액 넘으면 내 승인 받기' 5,000원(한도 탭에서 입력) + 한도는 넉넉히(하루 100,000원) → 1개 주문
    scenario("threshold", {"daily_max": 100000}, 1, "v6_d34_guardian_threshold.png", ui_threshold=5000)
    res["captures"] = made

    # 3) 정리
    for m in fam: cancel_active(pg, m["user_id"])
    call(pg, "DELETE", "/api/cart", slot="senior")
    r = call(pg, "PUT", LP, {k: v for k, v in keep.items() if k in orig or k == "require_approval_each_order"})
    step("정리: 주문 취소·한도 되돌리기", r["status"] == 200, f"HTTP {r['status']}")
    b.close()

hs = [k for k, v in res["pages"].items() if v.get("h_scroll")]
print("\n화면", len(res["pages"]), "개 · 가로 스크롤", len(hs), hs)
print("자바스크립트 오류", len(res["js_errors"]), res["js_errors"][:5])
print("화면에 나온 내부 값", res.get("bad_text", {}))
print("API 4xx/5xx", json.dumps(res["api_status"], ensure_ascii=False))
fails = [s for s in res["steps"] if not s["ok"]]
print("단계", len(res["steps"]), "· 실패", len(fails))
Path(__file__).with_name("check_d34_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(1 if fails or hs or res["js_errors"] or res.get("bad_text") else 0)
