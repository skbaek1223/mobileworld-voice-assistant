"""T032 음식점 관리자 화면 확인 (frontend-engineer).

사용:  python3 tests/web/check_merchant.py [포트=8652]   (먼저 scripts/run_dev.sh 8652)

1부 — 실제 서버: 로그인 화면 → demostore 로그인 → 서버에 아직 없는 API 는 "준비 중" 상태가 보이는지, 입점 신청 폼 오류 표시.
2부 — 계약 모양 가로채기(route mock, **테스트 안에서만**): 계약 12·15절 모양의 응답을 넣어 화면이 그려지는지,
       버튼을 누르면 계약에 적힌 주소·방식·본문으로 요청이 나가는지 기록한다. 화면 코드에는 가짜 데이터가 없다.
결과 숫자는 마지막 줄 JSON 으로 출력한다. 캡처: docs/06_design_captures/v6_merchant_*.png
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8652
BASE = f"http://127.0.0.1:{PORT}"
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
CAP.mkdir(parents=True, exist_ok=True)
R = {"real": {}, "mock": {}}

NOW = "2026-12-05T03:00:00.000Z"
REST = {"id": 1, "name": "밥마중 데모 식당", "status": "demo", "status_label": "데모 가게", "is_demo": True, "orderable": True, "open_state": "auto",
        "hours": [], "prep_minutes_default": 15, "demo_auto_progress": False, "image_is_example": True}
ORDERS = [
    {"id": "ord_A1", "status": "paid", "status_label": "새 주문", "fulfillment": "delivery", "items": [{"name": "전복죽", "quantity": 1}],
     "amounts": {"items_amount": 12000, "delivery_fee": 2000, "discount_amount": 0, "total_amount": 14000}, "customer_label": "어르신 고객",
     "request_note": "문 앞에 두고 벨 눌러 주세요", "address_text": "안암동 (보기)", "created_at": NOW, "accept_deadline_at": "2099-01-01T00:00:00.000Z", "history": [], "is_test": True},
    {"id": "ord_B2", "status": "cooking", "status_label": "조리중", "fulfillment": "pickup", "items": [{"name": "된장찌개", "quantity": 2}],
     "amounts": {"total_amount": 16000}, "customer_label": "일반 고객", "created_at": NOW, "history": [], "is_test": True},
    {"id": "ord_C3", "status": "ready", "status_label": "준비 끝", "fulfillment": "delivery", "items": [{"name": "잔치국수", "quantity": 1}],
     "amounts": {"total_amount": 7000}, "customer_label": "어린이 고객", "created_at": NOW, "history": [], "is_test": True,
     "cancel_request": {"status": "pending", "requested_at": NOW}},
]
MENUS = [{"id": 11, "name": "전복죽", "price": 12000, "allergens": None, "allergen_status": "unknown", "is_available": True, "sold_out": False,
          "option_groups": [], "tags": [], "category": {"id": 1, "name": "죽"}, "image_is_example": True}]


def json_route(route, body, status=200):
    route.fulfill(status=status, content_type="application/json", body=json.dumps(body, ensure_ascii=False))


def metrics(page):
    return page.evaluate("""() => ({hscroll: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        notReady: document.querySelectorAll('[data-state=not-ready]').length, errors: document.querySelectorAll('[data-state=error]').length,
        h1: document.querySelectorAll('h1').length})""")


def watch(page, bag):
    bag.setdefault("pageerrors", [])
    bag.setdefault("console_errors", [])
    page.on("pageerror", lambda e: bag["pageerrors"].append(str(e)))
    page.on("console", lambda m: m.type == "error" and bag["console_errors"].append(m.text))


def real_part(pw):
    b = pw.chromium.launch()
    for w, h in [(390, 844), (1280, 860)]:
        bag = R["real"].setdefault(f"{w}", {})
        ctx = b.new_context(viewport={"width": w, "height": h})
        page = ctx.new_page()
        watch(page, bag)
        page.goto(BASE + "/merchant/")
        page.wait_for_selector("form[data-login]")
        bag["login_form"] = True
        bag["teststrip"] = page.locator(".bm-teststrip").count()
        # 틀린 비밀번호 → 오류 문구
        page.fill("[name=login_id]", "demostore")
        page.fill("[name=password]", "wrongpass1")
        page.click("form[data-login] button[type=submit]")
        page.wait_for_selector("[data-login-err]:not([hidden])")
        bag["wrong_pw_msg"] = page.inner_text("[data-login-err]")
        page.fill("[name=password]", "demo1234")
        page.click("form[data-login] button[type=submit]")
        page.wait_for_selector("[data-state=not-ready], #nav, [data-state=error]", timeout=10000)
        bag["after_login"] = metrics(page)
        page.screenshot(path=str(CAP / f"v6_merchant_real_{w}.png"), full_page=True)
        # 입점 신청 폼(로그인 없이)
        ctx2 = b.new_context(viewport={"width": w, "height": h})
        p2 = ctx2.new_page()
        watch(p2, bag)
        p2.goto(BASE + "/merchant/#apply")
        p2.wait_for_selector("#ap-form")
        p2.click("#ap-form button[type=submit]")
        p2.wait_for_selector("#ap-err:not([hidden])")
        bag["apply_err"] = p2.inner_text("#ap-err")
        bag["apply"] = metrics(p2)
        p2.screenshot(path=str(CAP / f"v6_merchant_apply_{w}.png"), full_page=True)
        ctx.close(); ctx2.close()
    b.close()


def mock_part(pw):
    b = pw.chromium.launch()
    calls = []
    bag = R["mock"]
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    watch(page, bag)

    def handler(route):
        req = route.request
        url = req.url.replace(BASE, "")
        path = url.split("?")[0]
        body = req.post_data
        if not path.startswith("/api/merchant") and not path.startswith("/api/delivery") and not path.startswith("/api/orders/") and not path.startswith("/api/restaurants/"):
            return route.continue_()
        calls.append({"method": req.method, "url": url, "body": json.loads(body) if body else None})
        if path == "/api/merchant/restaurants":
            return json_route(route, {"restaurants": [REST]})
        if path == "/api/merchant/restaurants/1/orders":
            st = (url.split("status=")[1].split("&")[0]) if "status=" in url else "all"
            lst = {"new": ORDERS[:1], "in_progress": ORDERS[1:], "done": [], "all": ORDERS}[st]
            return json_route(route, {"orders": lst, "counts": {"new": 1, "in_progress": 2}})
        if path == "/api/merchant/restaurants/1/menus":
            return json_route(route, {"menu_categories": [{"id": 1, "name": "죽"}], "menus": MENUS})
        if path == "/api/merchant/restaurants/1":
            return json_route(route, {"restaurant": REST})
        if path.endswith("/sales"):
            return json_route(route, {"summary": {"order_count": 0, "gross_amount": 0, "refund_amount": 0, "net_amount": 0}, "rows": [], "is_test": True})
        if path.endswith("/settlements"):
            return json_route(route, {"settlements": [], "note": "테스트"})
        if path.endswith("/inquiries") or path.endswith("/reviews"):
            return json_route(route, {"inquiries": [], "reviews": []})
        if path == "/api/merchant/applications/mine":
            return json_route(route, {"applications": []})
        if path.startswith("/api/merchant/orders/") and req.method == "GET":
            return json_route(route, {"order": dict(ORDERS[0], history=[{"status": "paid", "label": "결제 완료", "at": NOW, "actor_type": "system", "demo_auto": False}])})
        if path.startswith("/api/orders/") and path.endswith("/delivery"):
            return json_route(route, {"delivery": None, "notice": "테스트 배달이에요. 실제로 배달되지 않아요."})
        return json_route(route, {"order": ORDERS[0], "menu": MENUS[0], "restaurant": REST, "ok": True})

    page.route("**/api/**", handler)
    page.goto(BASE + "/merchant/")
    page.wait_for_selector("form[data-login]")
    page.fill("[name=login_id]", "demostore"); page.fill("[name=password]", "demo1234")
    page.click("form[data-login] button[type=submit]")
    page.wait_for_selector("#o-list table")
    bag["order_rows"] = page.locator("#o-list tbody tr").count()
    page.click("#o-tabs [data-tab=all]")
    page.wait_for_selector("#o-list tbody tr >> nth=2")
    bag["all_rows"] = page.locator("#o-list tbody tr").count()
    bag["deadline_text"] = page.inner_text("[data-deadline]")
    page.screenshot(path=str(CAP / "v6_merchant_orders_1280.png"), full_page=True)
    # 접수: 시트에서 20분 고르고 접수
    page.click("[data-act=accept][data-id=ord_A1]")
    page.click("#pm-seg button[data-v='20']")
    page.click("[data-sheet-ok]")
    page.wait_for_timeout(400)
    page.click("[data-act=start] >> nth=0") if page.locator("[data-act=start]").count() else None
    page.click("[data-act=ready][data-id=ord_B2]")
    page.wait_for_timeout(300)
    page.click("[data-act=testdel][data-id=ord_C3]")
    page.wait_for_timeout(300)
    page.click("[data-act=cr-approve][data-id=ord_C3]")
    page.click("[data-sheet-ok]")
    page.wait_for_timeout(300)
    page.click("[data-act=reject][data-id=ord_A1]")
    page.click("[data-sheet-ok]")
    page.wait_for_timeout(300)
    page.click("[data-act=detail][data-id=ord_A1] >> nth=0")
    page.wait_for_selector("#dl-box [data-adv]")
    page.click("#dl-box [data-adv=assigned]")
    page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    # 영업 상태
    page.click("#open-seg button[data-v=paused]")
    page.wait_for_timeout(300)
    # 메뉴: 품절 스위치, 추가
    page.click("#nav [data-tab=menus]")
    page.wait_for_selector("#m-list table")
    page.click("[data-soldout='11']", force=True)
    page.wait_for_timeout(300)
    page.click("#m-add")
    page.fill(".ui-sheet [name=name]", "시험 메뉴")
    page.fill(".ui-sheet [name=price]", "9000")
    page.click(".ui-sheet [data-al='우유']")
    page.click("[data-sheet-ok]")
    page.wait_for_timeout(300)
    page.screenshot(path=str(CAP / "v6_merchant_menus_1280.png"), full_page=True)
    # 영업시간 저장
    page.click("#nav [data-tab=hours]")
    page.wait_for_selector("#h-form")
    page.click("#h-form button[type=submit]")
    page.wait_for_timeout(300)
    for t in ["sales", "inquiries", "info"]:
        page.click(f"#nav [data-tab={t}]")
        page.wait_for_timeout(500)
    page.screenshot(path=str(CAP / "v6_merchant_info_1280.png"), full_page=True)
    # 좁은 폭
    page.set_viewport_size({"width": 390, "height": 844})
    page.click("#nav [data-tab=orders]")
    page.wait_for_selector("#o-list table")
    bag["m390"] = metrics(page)
    page.screenshot(path=str(CAP / "v6_merchant_orders_390.png"), full_page=True)
    writes = [c for c in calls if c["method"] != "GET"]
    bag["write_calls"] = [f'{c["method"]} {c["url"]} {json.dumps(c["body"], ensure_ascii=False) if c["body"] is not None else ""}'.strip() for c in writes]
    bag["get_calls"] = sorted({c["url"].split("?")[0] for c in calls if c["method"] == "GET"})
    b.close()


def make_paid_order(pw, tag, fulfillment="pickup"):
    """데모 일반 사용자(demouser)로 데모 가게에 테스트 주문 1건 → 모의 PG 승인(테스트 결제). 실제 서버 API 만 쓴다."""
    api = pw.request.new_context(base_url=BASE, extra_http_headers={"X-BM-Slot": "app", "Origin": BASE})
    assert api.post("/api/auth/login", data={"login_id": "demouser", "password": "demo1234"}).ok
    api.delete("/api/cart")
    r = api.post("/api/cart/items", data={"menu_id": 1, "quantity": 1, "option_ids": [1]})
    assert r.ok, r.text()
    api.put("/api/cart", data={"fulfillment": fulfillment})
    r = api.post("/api/orders", data={"confirm": True}, headers={"Idempotency-Key": f"t032-{tag}-{time.time()}"})
    assert r.status == 201, r.text()
    order = r.json()["order"]
    pay = order.get("payment") or {}
    url = None
    r2 = api.post(f"/api/orders/{order['id']}/payments", headers={"Idempotency-Key": f"t032-p-{tag}-{time.time()}"})
    body = r2.json()
    p = body.get("payment") or (body.get("error") or {}).get("payment") or pay
    url = ((p.get("checkout") or {}).get("params") or {}).get("url")
    oid_pg = url.split("orderId=")[1].split("&")[0]
    r3 = api.post("/mockpg/authorize", form={"orderId": oid_pg, "action": "approve"})
    paid_at = time.time()
    api.dispose()
    return order["id"], r3.status, paid_at


def real_flow(pw):
    """실제 흐름: 가게 화면을 열어 둔 채 손님이 테스트 주문·결제 → 새 주문이 몇 초 만에 보이는지 → 접수·조리 시작·조리 끝·가져감 / 두 번째 주문 거절."""
    bag = R.setdefault("flow", {"pageerrors": [], "console_errors": []})
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    watch(page, bag)
    page.goto(BASE + "/merchant/")
    page.wait_for_selector("form[data-login]")
    page.fill("[name=login_id]", "demostore"); page.fill("[name=password]", "demo1234")
    page.click("form[data-login] button[type=submit]")
    page.wait_for_selector("#o-tabs")
    page.wait_for_timeout(1500)
    oid, st, paid_at = make_paid_order(pw, "a")
    bag["order1"] = oid; bag["mockpg_status"] = st
    page.wait_for_selector(f"tr[data-id='{oid}']", timeout=20000)
    bag["new_order_visible_sec"] = round(time.time() - paid_at, 2)
    bag["row_highlight"] = page.locator(f"tr[data-id='{oid}'].is-new").count()
    page.screenshot(path=str(CAP / "v6_merchant_flow_new_1280.png"), full_page=True)
    steps = []
    page.click(f"[data-act=accept][data-id='{oid}']"); page.click("#pm-seg button[data-v='10']"); page.click("[data-sheet-ok]")
    page.click("#o-tabs [data-tab=all]")
    for act in ["start", "ready", "complete"]:
        sel = f"[data-act={act}][data-id='{oid}']"
        page.wait_for_selector(sel, timeout=8000)
        page.click(sel)
        page.wait_for_timeout(900)
    page.wait_for_timeout(800)
    steps.append(page.inner_text(f"tr[data-id='{oid}'] td[data-label='상태']"))
    bag["order1_final_status_text"] = steps[-1]
    page.click(f"[data-act=detail][data-id='{oid}'] >> nth=0")
    page.wait_for_selector(".ui-sheet .bm-timeline")
    bag["order1_timeline_items"] = page.locator(".ui-sheet .bm-timeline__item").count()
    page.screenshot(path=str(CAP / "v6_merchant_flow_detail_1280.png"), full_page=True)
    page.keyboard.press("Escape")
    oid2, _, _ = make_paid_order(pw, "b")
    page.wait_for_selector(f"[data-act=reject][data-id='{oid2}']", timeout=20000)
    page.click(f"[data-act=reject][data-id='{oid2}']"); page.click("[data-sheet-ok]")
    page.wait_for_timeout(1200)
    bag["order2_after_reject"] = page.inner_text(f"tr[data-id='{oid2}'] td[data-label='상태']") if page.locator(f"tr[data-id='{oid2}']").count() else "목록에서 빠짐"
    b.close()


with sync_playwright() as pw:
    real_part(pw)
    real_flow(pw)
    mock_part(pw)
R["flow"]["console_errors_non_http"] = [e for e in R["flow"].get("console_errors", []) if "Failed to load resource" not in e]

for k in ("real", "mock"):
    for v in ([R[k]] if k == "mock" else R[k].values()):
        v["console_errors_non_http"] = [e for e in v.get("console_errors", []) if "Failed to load resource" not in e]
print(json.dumps(R, ensure_ascii=False, indent=1))
