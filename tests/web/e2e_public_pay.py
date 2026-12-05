"""공개 주소 2단계: 보호자 브라우저에서 모의 결제창 승인 → 가게 접수·조리 → 테스트 배달 → 도착 → 어르신·보호자 화면 확인."""
import sys, json, re
from playwright.sync_api import sync_playwright
U = sys.argv[1].rstrip("/"); oid = json.load(open("/tmp/claude-2061/e2e_state.json"))["order_id"]; OUT = sys.argv[2]
JS = """async ([m,p,b,slot]) => { const r = await fetch(p,{method:m,headers:Object.assign({'X-BM-Slot':slot},b!==null?{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()}:{}),body:b!==null?JSON.stringify(b):undefined}); let d=null; try{d=await r.json()}catch(e){}; return [r.status,d]; }"""
with sync_playwright() as p:
    br = p.chromium.launch()
    def page(slot):
        pg = br.new_context(viewport={"width": 390, "height": 844}).new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e))); pg.goto(U + "/"); pg.wait_for_timeout(800)
        acc = pg.evaluate(JS, ["GET", "/api/auth/demo-accounts", None, slot])[1]["accounts"]
        role = {"guardian": "guardian", "senior": "senior", "merchant": "merchant"}[slot]
        uid = [a for a in acc if a["role"] == role][0]["user_id"]
        print(slot, "login", pg.evaluate(JS, ["POST", "/api/auth/demo-login", {"user_id": uid}, slot])[0]); return pg, errs
    g, ge = page("guardian")
    st, d = g.evaluate(JS, ["GET", f"/api/orders/{oid}", None, "guardian"]); o = d["order"]
    pid = (o.get("payment") or {}).get("id") or o.get("payment_id")
    st, d = g.evaluate(JS, ["POST", f"/api/orders/{oid}/payments", {}, "guardian"]) if not pid else g.evaluate(JS, ["GET", f"/api/payments/{pid}", None, "guardian"])
    pay = d["payment"]; print("payment", st, pay.get("status"), "checkout:", json.dumps(pay.get("checkout"), ensure_ascii=False)[:200])
    ck = pay.get("checkout") or {}; url = ck.get("url") or ck.get("checkout_url") or (ck.get("params") or {}).get("url")
    g.goto(url if url.startswith("http") else U + url); g.wait_for_timeout(1500); g.screenshot(path=f"{OUT}/pub_mockpg.png")
    g.get_by_role("button", name=re.compile("테스트 결제 승인")).click(); g.wait_for_timeout(3000)
    print("after pay url:", g.url[:120])
    m, me = page("merchant")
    for path, body in [("accept", {"prep_minutes": 15}), ("start-cooking", None), ("ready", None)]:
        print(path, m.evaluate(JS, ["POST", f"/api/merchant/orders/{oid}/{path}", body if body is not None else {}, "merchant"])[0])
    for to in ["requested", "assigned", "picked_up", "delivered"]:
        st, d = m.evaluate(JS, ["POST", f"/api/delivery/test/orders/{oid}/advance", {"to": to}, "merchant"]); print("delivery", to, st, (d or {}).get("error", ""))
    s, se = page("senior"); s.goto(U + "/senior/"); s.wait_for_timeout(4000); s.screenshot(path=f"{OUT}/pub_senior.png")
    print("senior text:", s.locator("body").inner_text()[:160].replace("\n", " / "))
    st, d = g.evaluate(JS, ["GET", f"/api/orders/{oid}", None, "guardian"]); print("최종 상태:", d["order"]["status"])
    g.goto(U + "/guardian/"); g.wait_for_timeout(4000); g.screenshot(path=f"{OUT}/pub_guardian.png")
    m.goto(U + "/merchant/"); m.set_viewport_size({"width": 1280, "height": 800}); m.wait_for_timeout(4000); m.screenshot(path=f"{OUT}/pub_merchant.png")
    print("js errors:", ge + me + se); br.close()
