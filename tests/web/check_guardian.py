"""T030 보호자 화면(/guardian/) 브라우저 점검 — Playwright(headless Chromium), 390×844. T038(D30~D32)로 갱신.
실행: scripts/run_dev.sh 8664 를 띄운 뒤  python3 tests/web/check_guardian.py [http://127.0.0.1:8664] [--shots]
T038 추가: 가족 추가 1단계 유형 고르기 → 유형별 설정 순서, 가족 카드(구성원마다 한도·허용 메뉴·주문마다 허락·화면 설정),
'주문마다 내 허락 받기' 켜고 끄기, 허용 메뉴 탭(아이: 고른 음식만 / 어르신: 빼는 메뉴), 부드러운 음식 스위치,
아이 간편 주문(허락 켬) → 승인 카드, 별점 요청 시트(모의 응답, 0점 저장).
하는 일(전부 실제 API): 데모 보호자로 들어가 가족 추가(아동·동의) → 가족 번호 발급·지우기 → 한도 저장 → 화면 설정 대신 바꾸기 →
아이 허용 음식 저장 → (아이 세션이 '먹고 싶어요' 요청) → 홈의 승인 카드 → 승인하고 테스트 결제 → (어르신 도움 요청) → 확인했어요 →
어르신 대신 주문 → 주문 내역·지출."""
import json, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8664")
SHOTS = "--shots" in sys.argv
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
res = {"pages": {}, "steps": [], "js_errors": [], "api_status": {}}

def step(name, ok, detail=""):
    res["steps"].append({"step": name, "ok": bool(ok), "detail": detail}); print(("OK  " if ok else "FAIL"), name, detail)

def measure(pg, name):
    pg.wait_for_timeout(400)
    sw = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    bad = pg.evaluate("(document.body.innerText.match(/\\b(undefined|null|NaN|false|true)\\b|\\[object/g)||[]).join(',')")
    if bad: res.setdefault("bad_text", {})[name] = bad
    state = pg.evaluate("(document.querySelector('#view [data-state]')||{dataset:{}}).dataset.state || 'ok'")
    res["pages"][name] = {"scroll": sw, "h_scroll": sw[0] > sw[1], "state": state}
    if SHOTS:
        CAP.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(CAP / f"v6_d30_guardian_{name}.png"), full_page=name in ("family", "family_new", "member_menus_child", "member_menus_senior", "setup_child"))

def call(pg, method, path, body=None, slot="guardian", idem=False):
    return pg.evaluate("""async ([m,p,b,s,i])=>{const h={'X-BM-Slot':s}; if(b!==null) h['Content-Type']='application/json'; if(i) h['Idempotency-Key']=crypto.randomUUID();
      const r=await fetch(p,{method:m,headers:h,body:b===null?undefined:JSON.stringify(b)}); let d=null; try{d=await r.json()}catch(e){}; return {status:r.status,data:d}}""", [method, path, body, slot, idem])

def g(pg, hsh, wait=1300):
    pg.goto(BASE + "/guardian/" + hsh); pg.wait_for_timeout(wait)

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
    accts = {a["role"] + (a.get("child_age_band") or ""): a for a in call(pg, "GET", "/api/auth/demo-accounts", slot="app")["data"]["accounts"]}
    for role, slot in [("guardian", "guardian"), ("senior", "senior"), ("childlower_elementary", "child")]:
        r = call(pg, "POST", "/api/auth/demo-login", {"user_id": accts[role]["user_id"]}, slot=slot)
        step(f"데모 로그인 {role}", r["status"] == 200)
    call(pg, "DELETE", "/api/cart", slot="guardian")

    g(pg, "#/"); measure(pg, "home")
    step("홈: 가족별 카드", pg.locator("article.bm-card").count() >= 1, str(pg.locator("article.bm-card").count()))

    # 가족 추가(아동) → 가족 번호
    g(pg, "#/family/new"); measure(pg, "family_new")
    n_choice = pg.locator("a[data-type]").count()
    step("가족 추가 1단계: 유형 고르기(어르신/어린이)", n_choice == 2 and pg.locator("form[data-form=add]").count() == 0, f"고르기 카드 {n_choice}")
    pg.locator("a[data-type=child]").click(); pg.wait_for_timeout(1000)
    step("유형 고르기 → 어린이 입력(연령대·동의 칸 보임)", pg.locator("#child-only").is_visible(), pg.evaluate("location.hash"))
    pg.fill("#fm-name", "시험아이")
    pg.locator("form[data-form=add] [type=submit]").click(); pg.wait_for_timeout(500)
    errs = pg.locator(".bm-error-text[data-for]").count()
    step("가족 추가: 연령대·보호자 동의 빠지면 입력 오류", errs >= 2, f"오류 줄 {errs}")
    pg.locator("input[name=child_age_band][value=preschool]").check(force=True)
    pg.evaluate("document.querySelector('input[name=guardian_consent]').checked=true")
    pg.locator("form[data-form=add] [type=submit]").click(); pg.wait_for_timeout(1500)
    h = pg.evaluate("location.hash"); step("가족 추가 → 가족 상세(연결 탭)", h.startswith("#/member/"), h)
    new_mid = h.split("/")[2].split("?")[0]
    sec_txt = pg.locator("section[aria-label='설정 순서']").inner_text() if pg.locator("section[aria-label='설정 순서']").count() else ""
    step("아이 유형별 설정 순서(허용 메뉴·알레르기·주문 시간)", "아이 설정 순서" in sec_txt and "고를 수 있는 음식" in sec_txt and "주문 시간" in sec_txt, sec_txt.replace("\n", " ")[:80])
    measure(pg, "setup_child")
    pg.locator("[data-act=invite]").click(); pg.wait_for_timeout(1200)
    slots = pg.locator(".bm-invite .bm-code__slot").count()
    step("가족 번호 발급(8자리 표시)", slots == 8, f"칸 {slots}")
    measure(pg, "invite")
    pg.locator("[data-act=revokeInvite]").click(); pg.wait_for_timeout(1000)
    step("가족 번호 지우기", pg.locator(".bm-invite").count() == 0)
    pg.locator("[data-act=unlink]").click(); pg.wait_for_timeout(300); pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1200)
    step("가족에서 빼기(연결 해제)", pg.evaluate("location.hash") == "#/family")

    fam = call(pg, "GET", "/api/family")["data"]["members"]
    senior = next(m for m in fam if m["member_role"] == "senior")
    child = next(m for m in fam if m.get("child_age_band") == "lower_elementary")
    # 가족 카드(D31): 구성원마다 [한도][허용 메뉴][화면 설정] + '주문마다 내 허락 받기'
    g(pg, "#/family", 2000); measure(pg, "family")
    cards = pg.locator("article.bm-member-card")
    n_cards, n_sw = cards.count(), pg.locator("input[data-change=eachApproval]").count()
    act = [m for m in fam if m["status"] == "active"]
    step("가족 카드: 구성원 수만큼 + 구성원별 설정 버튼", n_cards == len(fam) and all(cards.nth(i).locator("a[href*='tab=limits'], a[href*='tab=menus'], a[href*='tab=screen']").count() == 3 for i in range(n_cards)),
         f"카드 {n_cards}/{len(fam)}(어르신 {sum(m['member_role'] == 'senior' for m in fam)}, 아이 {sum(m['member_role'] == 'child' for m in fam)})")
    step("가족 카드: 연결된 구성원마다 '주문마다 내 허락 받기' 스위치", n_sw == len(act), f"스위치 {n_sw}/{len(act)}")
    sw = pg.locator(f"input[data-change=eachApproval][data-id='{child['id']}']")
    before = call(pg, "GET", f"/api/family/members/{child['id']}/limits")["data"]["limits"]
    key = "require_approval_each_order" if "require_approval_each_order" in before else "always_require_approval"
    if sw.count():
        sw.evaluate("e => e.click()"); pg.wait_for_timeout(400); pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1500)
        after = call(pg, "GET", f"/api/family/members/{child['id']}/limits")["data"]["limits"]
        step(f"가족 카드에서 하늘 '주문마다 내 허락 받기' 바꾸기(limits.{key})", bool(after.get(key)) != bool(before.get(key)), f"{before.get(key)} → {after.get(key)}")
        call(pg, "PUT", f"/api/family/members/{child['id']}/limits", {key: bool(before.get(key))})
    # 한도
    g(pg, f"#/member/{senior['id']}?tab=limits"); measure(pg, "limits")
    pg.fill("#lm-per_order_max", "50000"); pg.fill("#lm-daily_max", "30000")
    pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(500)
    step("한도: 한 번 > 하루 입력 오류", pg.locator(".bm-error-text[data-for=per_order_max]").count() == 1)
    pg.fill("#lm-per_order_max", "20000"); pg.fill("#lm-daily_max", "40000"); pg.fill("#lm-weekly_max", "150000")
    pg.locator("form[data-form=limits] [type=submit]").click(); pg.wait_for_timeout(1500)
    lim = call(pg, "GET", f"/api/family/members/{senior['id']}/limits")["data"]["limits"]
    step("한도 저장(PUT limits)", lim.get("daily_max") == 40000 and lim.get("per_order_max") == 20000, f"daily {lim.get('daily_max')} per_order {lim.get('per_order_max')}")
    # D34(T040): 같은 메뉴 개수 입력 — 서버가 필드를 주면 켜진 칸, 아니면 '준비 중'(꺼진 칸). 흐름 전체는 check_d34.py
    sq = pg.locator("#lm-same_item_qty_threshold")
    step("한도: '같은 메뉴 …(개)' 입력 칸(D34)", sq.count() == 1 and sq.is_disabled() == ("same_item_qty_threshold" not in lim),
         f"서버 필드 {'있음 ' + str(lim.get('same_item_qty_threshold')) if 'same_item_qty_threshold' in lim else '없음(준비 중 표시)'}")
    # 화면 설정
    g(pg, f"#/member/{senior['id']}?tab=screen"); measure(pg, "screen")
    pg.locator("[data-act=seg][data-k=font_scale][data-v='1.25']").click(); pg.wait_for_timeout(1000)
    ui = call(pg, "GET", f"/api/family/members/{senior['id']}/ui-settings")["data"]["ui_settings"]
    step("어르신 글자 크기 대신 바꾸기", float(ui["font_scale"]) == 1.25, str(ui["font_scale"]))
    call(pg, "PUT", f"/api/family/members/{senior['id']}/ui-settings", {"font_scale": 1.0})
    for t in ["link", "food", "memory"]:
        g(pg, f"#/member/{senior['id']}?tab={t}"); measure(pg, f"senior_{t}")
    # 어르신 부드러운 음식(required_tag) 켜고 끄기
    g(pg, f"#/member/{senior['id']}?tab=food", 1800)
    soft = pg.locator("input[data-change=soft]")
    if soft.count():
        was = soft.is_checked()
        soft.evaluate("e => e.click()"); pg.wait_for_timeout(1800)
        pr = call(pg, "GET", f"/api/profile?for_user_id={senior['user_id']}")
        has = pr["status"] == 200 and any(i["kind"] == "required_tag" and i["key"] == "부드러운음식" for i in pr["data"].get("items", []))
        step("어르신 '부드러운 음식만 추천' 스위치(프로필 required_tag)", has != was, f"전 {was} → 후 {has} (HTTP {pr['status']})")
        pg.locator("input[data-change=soft]").evaluate("e => e.click()"); pg.wait_for_timeout(1500)
    else:
        step("어르신 '부드러운 음식만 추천' 스위치", False, "스위치 없음")
    # 어르신 허용 메뉴: 모든 메뉴 + 빼는 메뉴(D31)
    g(pg, f"#/member/{senior['id']}?tab=menus", 2500); measure(pg, "member_menus_senior")
    ex = pg.locator("input[name=excl_m]")
    step("어르신 허용 메뉴 탭: 범위 고르기 + 빼는 메뉴 목록", pg.locator("input[name=menus_mode]").count() == 2 and ex.count() > 0, f"빼는 메뉴 칸 {ex.count()}")
    if ex.count() and pg.locator("#excl-menus").is_visible():
        ex.first.evaluate("e => e.checked = true"); pg.locator("[data-act=saveMenus]").click(); pg.wait_for_timeout(1500)
        ls = call(pg, "GET", f"/api/family/members/{senior['id']}/limits")["data"]["limits"]
        step("어르신 빼는 메뉴 저장(PUT allowed-menus excluded_menu_ids)", ls.get("menus_mode") == "all" and len(ls.get("excluded_menu_ids") or []) >= 1, f"mode {ls.get('menus_mode')}, 빼는 메뉴 {ls.get('excluded_menu_ids')}")
        call(pg, "PUT", f"/api/family/members/{senior['id']}/limits/allowed-menus", {"menus_mode": "all", "menu_ids": ls.get("allowed_menu_ids") or [], "excluded_menu_ids": []})
    # 아이 허용 음식(허용 메뉴 탭)
    g(pg, f"#/member/{child['id']}?tab=menus", 2500); measure(pg, "member_menus_child")
    boxes = pg.locator("input[name=allow_m]:not([disabled])")
    n_allow = boxes.count()
    for i in range(min(3, n_allow)):
        boxes.nth(i).evaluate("e=>e.checked=true")
    if n_allow:
        pg.locator("[data-act=saveMenus]").click(); pg.wait_for_timeout(1500)
    lim_c = call(pg, "GET", f"/api/family/members/{child['id']}/limits")["data"]["limits"]
    step("아이 허용 음식 저장(허용 메뉴 탭)", n_allow > 0 and len(lim_c.get("allowed_menu_ids") or []) >= 1, f"고를 수 있는 메뉴 {n_allow}, 저장된 {len(lim_c.get('allowed_menu_ids') or [])}")
    g(pg, f"#/member/{child['id']}?tab=food", 2000); measure(pg, "child_food")
    # 알레르기 추가(아이) — 동의 먼저
    if pg.locator("[data-act=consent]").count():
        pg.locator("[data-act=consent]").click(); pg.wait_for_timeout(300); pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1500)
    pg.fill("#pf-key", "땅콩"); pg.locator("form[data-form=addItem] [type=submit]").click(); pg.wait_for_timeout(400)
    if pg.locator("[data-sheet-ok]").count(): pg.locator("[data-sheet-ok]").click()
    pg.wait_for_timeout(1500)
    prof = call(pg, "GET", f"/api/profile?for_user_id={child['user_id']}")
    has = prof["status"] == 200 and any(i["kind"] == "allergy" and i["key"] == "땅콩" for i in prof["data"].get("items", []))
    step("아이 알레르기 저장(확인 시트 거침)", has, f"HTTP {prof['status']}")

    # 아이 요청 → 승인 카드 → 승인하고 결제 (앞선 실행이 남긴 진행 중 주문은 보호자가 먼저 취소해 둔다)
    for o in (call(pg, "GET", f"/api/orders/active?for_user_id={child['user_id']}")["data"] or {}).get("orders", []):
        call(pg, "POST", f"/api/orders/{o['id']}/cancel", {"reason_code": "etc"}, idem=True)
    # D30: 아이 간편 주문. '주문마다 내 허락 받기'를 켜 두면 승인 요청이 온다
    call(pg, "PUT", f"/api/family/members/{child['id']}/limits", {key: True})
    reco = call(pg, "GET", "/api/recommendations?include_more=true", slot="child")["data"] or {}
    mid = ((reco.get("cards") or []) + (reco.get("more") or []) or [{}])[0].get("id")
    q = call(pg, "POST", "/api/cart/quick", {"menu_id": mid, "quantity": 1}, slot="child") if mid else {"status": 0, "data": reco}
    cr = call(pg, "POST", "/api/orders", {"confirm": True}, slot="child", idem=True) if q["status"] == 200 else q
    st_o = (cr.get("data") or {}).get("order", {}).get("status") if cr["status"] == 201 else None
    step("아이 간편 주문(허락 켬) → awaiting_approval", cr["status"] == 201 and st_o == "awaiting_approval", f"HTTP {cr['status']} {st_o or json.dumps(cr['data'], ensure_ascii=False)[:120]}")
    call(pg, "PUT", f"/api/family/members/{child['id']}/limits", {key: False})
    g(pg, "#/", 2000); measure(pg, "home_approval")
    n_ap = pg.locator("[data-act=approve]").count()
    step("홈: 승인 기다리는 요청 카드", n_ap >= 1, f"{n_ap}건")
    if n_ap:
        pg.locator("[data-act=approve]").first.click(); pg.wait_for_timeout(400)
        step("승인 재확인 시트(테스트 결제 표시)", pg.locator(".bm-sheet .bm-notice--demo").count() == 1)
        pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(2500)
        h = pg.evaluate("location.hash"); step("승인 → 결제 또는 주문 화면", h.startswith("#/pay/") or h.startswith("#/order/"), h)
        if pg.locator("[data-act=open-checkout]").count():
            pg.locator("[data-act=open-checkout]").click(); pg.wait_for_timeout(2000)
            btn = pg.locator("button:has-text('승인'), input[type=submit]")
            if btn.count(): btn.first.click(); pg.wait_for_timeout(3000)
            step("보호자 테스트 결제 뒤 돌아옴", "/guardian/" in pg.url and "/mockpg/" not in pg.url, pg.url)
    g(pg, "#/approvals?status=all"); measure(pg, "approvals")

    # 도움 요청
    hr = call(pg, "POST", "/api/help-requests", {"screen": "home"}, slot="senior")
    g(pg, "#/", 2000)
    n_help = pg.locator("[data-act=seen]").count()
    step("어르신 도움 요청 → 보호자 홈에 보임", hr["status"] == 201 and n_help >= 1, f"HTTP {hr['status']}, 카드 {n_help}")
    if n_help:
        pg.locator("[data-act=seen]").first.click(); pg.wait_for_timeout(1500)
        step("도움 요청 '확인했어요'", pg.locator("[data-act=seen]").count() == n_help - 1)

    # 대신 주문(어르신) — 앞선 실행이 남긴 어르신 진행 중 주문은 먼저 취소(어르신은 진행 중 주문 1건 규칙)
    for o in (call(pg, "GET", f"/api/orders/active?for_user_id={senior['user_id']}")["data"] or {}).get("orders", []):
        call(pg, "POST", f"/api/orders/{o['id']}/cancel", {"reason_code": "etc"}, idem=True)
    g(pg, "#/")
    pg.locator("[data-act=proxy]").click(); pg.wait_for_timeout(400)
    pg.locator(f".bm-sheet input[name=u][value='{senior['user_id']}']").check(force=True)
    pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1500)
    step("대신 주문 시작 → 대신 주문 띠", pg.locator(".bm-proxybar").count() == 1)
    measure(pg, "proxy_shop")
    g(pg, "#/store/1"); pg.locator(".bm-menu-card").first.click(); pg.wait_for_timeout(1200)
    radios = pg.locator("input[type=radio][data-change=opt]")
    if radios.count(): radios.first.evaluate("e=>e.click()"); pg.wait_for_timeout(300)
    pg.locator("[data-act=add]").click(); pg.wait_for_timeout(1200)
    if pg.locator("[data-sheet-ok]").count(): pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1200)
    cart = call(pg, "GET", f"/api/cart?for_user_id={senior['user_id']}")
    step("대신 담기(for_user_id 장바구니)", cart["status"] == 200 and len(cart["data"]["cart"]["items"]) >= 1)
    g(pg, "#/checkout", 1800); measure(pg, "proxy_checkout")
    if pg.locator("input[name=addr]").count() and not pg.locator("input[name=addr]:checked").count():
        pg.locator("input[name=addr]").first.check(force=True); pg.wait_for_timeout(1000)
    pg.locator("[data-act=order]").click(); pg.wait_for_timeout(400)
    if pg.locator("[data-sheet-ok]").count(): pg.locator("[data-sheet-ok]").click()
    pg.wait_for_timeout(2500)
    h = pg.evaluate("location.hash")
    msg = pg.locator(".bm-sheet__desc").inner_text() if pg.locator(".bm-sheet__desc").count() else ""
    step("어르신 대신 주문 넣기", h.startswith("#/pay/") or h.startswith("#/order/"), h + " " + msg)
    pg.evaluate("sessionStorage.removeItem('bm_proxy')")
    g(pg, f"#/orders?tab=orders&for={senior['user_id']}"); measure(pg, "orders_member")
    g(pg, "#/orders?tab=spend", 1800); measure(pg, "spending")
    step("지출 탭: 숫자 타일", pg.locator(".bm-stat").count() >= 3, str(pg.locator(".bm-stat").count()))
    for name, hsh in [("notifications", "#/notifications"), ("my", "#/my"), ("shop", "#/shop")]:
        g(pg, hsh); measure(pg, name)

    # 별점 요청 시트(D32) — 서버의 지연 알림을 기다리지 않도록 이 장면만 계약 모양 모의 응답(page.route, 테스트 안에서만)
    posted = []
    def rv(route):
        u = route.request.url.replace(BASE, "")
        if u.startswith("/api/reviews/pending"):
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"orders": [{"order_id": "ord_mockrv", "restaurant": {"id": 1, "name": "데모 한식당", "is_demo": True}, "menu_names": ["된장찌개 정식"], "can_write_body": True, "rating_range": [0, 5]}]}, ensure_ascii=False))
        if u == "/api/orders/ord_mockrv/review":
            posted.append(json.loads(route.request.post_data)); return route.fulfill(status=201, content_type="application/json", body=json.dumps({"review": {"id": 1, "rating": posted[-1]["rating"]}}))
        return route.continue_()
    pg.route(re.compile(r".*/api/(reviews/pending|orders/ord_mockrv/review).*"), rv)
    pg.evaluate("sessionStorage.removeItem('bm_review_later')")
    pg.goto(BASE + "/guardian/?rv=1#/"); pg.wait_for_timeout(2000)
    shown = pg.locator(".bm-sheet input[name=rating]").count()
    step("별점 요청 시트: 별 0~5(6개)·한마디 칸·나중에 하기", shown == 6 and pg.locator(".bm-sheet textarea[name=body]").count() == 1 and pg.locator(".bm-sheet [data-sheet-cancel]").inner_text() == "나중에 하기",
         f"별 {shown}, 제목 {pg.locator('.bm-sheet__title').inner_text() if pg.locator('.bm-sheet__title').count() else '-'}")
    measure(pg, "review_prompt")
    if shown:
        pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(300)
        step("별을 안 고르면 안내(0개도 고를 수 있어요)", pg.locator("[data-sheet-err]").is_visible())
        pg.locator(".bm-sheet input[name=rating][value='0']").check(force=True); pg.locator("[data-sheet-ok]").click(); pg.wait_for_timeout(1200)
        step("별 0개 저장(POST review rating 0)", posted == [{"rating": 0}], str(posted))
    pg.goto(BASE + "/guardian/?rv=2#/"); pg.wait_for_timeout(1800)
    if pg.locator(".bm-sheet [data-sheet-cancel]").count():
        pg.locator(".bm-sheet [data-sheet-cancel]").click(); pg.wait_for_timeout(300)
    pg.goto(BASE + "/guardian/?rv=3#/"); pg.wait_for_timeout(1800)
    step("나중에 하기 → 같은 세션에서 다시 묻지 않음", pg.locator(".bm-sheet input[name=rating]").count() == 0)
    pg.unroute(re.compile(r".*/api/(reviews/pending|orders/ord_mockrv/review).*"))
    b.close()

hs = [k for k, v in res["pages"].items() if v.get("h_scroll")]
print("\n화면", len(res["pages"]), "개 · 가로 스크롤", len(hs), hs)
print("자바스크립트 오류", len(res["js_errors"]), res["js_errors"][:5])
print("화면에 나온 내부 값(undefined·null·true 등)", res.get("bad_text", {}))
print("API 4xx/5xx", json.dumps(res["api_status"], ensure_ascii=False))
print("준비 중·오류 상태 화면", {k: v["state"] for k, v in res["pages"].items() if v.get("state") not in (None, "ok")})
fails = [s for s in res["steps"] if not s["ok"]]
print("단계", len(res["steps"]), "· 실패", len(fails))
Path(__file__).with_name("check_guardian_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(1 if fails or hs or res["js_errors"] or res.get("bad_text") else 0)
