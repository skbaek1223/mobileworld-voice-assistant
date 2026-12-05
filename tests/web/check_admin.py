"""T032 운영자 화면 확인 (frontend-engineer).

사용:  python3 tests/web/check_admin.py [포트=8652]   (먼저 scripts/run_dev.sh 8652 — 데모 운영자 demoadmin 이 켜져 있어야 한다)

실제 서버만 쓴다(가로채기 없음): 데모 운영자로 들어가 탭 10개를 모두 열고, 탭마다 "준비 중"(서버에 아직 없는 API)·오류·빈 상태 수를 센다.
입점 심사는 실제로 흐름을 눌러 본다: API 로 입점 신청 1건 만들기 → 운영자 화면에서 [심사하기] → 승인.
결과 숫자는 마지막에 JSON 으로 출력한다. 캡처: docs/06_design_captures/v6_admin_*.png
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8652
BASE = f"http://127.0.0.1:{PORT}"
CAP = Path(__file__).resolve().parents[2] / "docs" / "06_design_captures"
TABS = ["metrics", "applications", "restaurants", "orders", "payments", "failures", "inquiries", "accounts", "logs", "settings"]
R = {}


def state(page):
    return page.evaluate("""() => ({hscroll: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        notReady: document.querySelectorAll('#panel [data-state=not-ready]').length, error: document.querySelectorAll('#panel [data-state=error]').length,
        empty: document.querySelectorAll('#panel [data-state=empty]').length, tables: document.querySelectorAll('#panel table').length,
        loading: document.querySelectorAll('#panel [aria-busy=true]').length})""")


with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h in [(1280, 900), (390, 844)]:
        bag = R.setdefault(str(w), {"pageerrors": [], "console_errors": [], "tabs": {}})
        ctx = b.new_context(viewport={"width": w, "height": h})
        page = ctx.new_page()
        page.on("pageerror", lambda e, bag=bag: bag["pageerrors"].append(str(e)))
        page.on("console", lambda m, bag=bag: m.type == "error" and bag["console_errors"].append(m.text))
        page.goto(BASE + "/admin/")
        page.wait_for_selector("form[data-login]")
        page.wait_for_selector("[data-demo-user]", timeout=5000)
        page.click("[data-demo-user]")
        page.wait_for_selector("#nav [data-tab]")
        for t in TABS:
            page.click(f"#nav [data-tab={t}]")
            try:
                page.wait_for_function("() => !document.querySelector('#panel [aria-busy=true]')", timeout=8000)
            except Exception:
                pass
            page.wait_for_timeout(200)
            bag["tabs"][t] = state(page)
            if w == 1280 or t in ("metrics", "orders"):
                page.screenshot(path=str(CAP / f"v6_admin_{t}_{w}.png"), full_page=True)
        if w == 1280:
            # 입점 신청 1건(실제 API) → 운영자 화면에서 승인
            lid = "t032a" + str(int(time.time()))[-6:]
            api = pw.request.new_context(base_url=BASE, extra_http_headers={"X-BM-Slot": "merchant", "Origin": BASE})
            res = api.post("/api/merchant/applications", data={"login_id": lid, "password": "testpass99", "owner_name": "시험 사장", "business_name": "T032 시험 가게 " + lid,
                                                            "road_address": "서울 성북구 안암로 1 (시험)", "agree_terms": True, "agree_privacy": True})
            bag["apply_status"] = res.status
            api.dispose()
            page.click("#nav [data-tab=applications]")
            page.wait_for_timeout(800)
            btn = page.locator("[data-ap]", has_text="심사하기")
            bag["pending_apps"] = btn.count()
            if btn.count():
                btn.first.click()
                page.check(".ui-sheet [name=ck0]")
                page.fill(".ui-sheet [name=note]", "T032 화면 확인용 시험 승인")
                page.click("[data-sheet-ok]")
                page.wait_for_timeout(800)
                bag["sheet_open_after_approve"] = page.locator(".ui-sheet").count()
                bag["sheet_error"] = page.inner_text("[data-sheet-err]") if page.locator(".ui-sheet").count() else ""
                if page.locator(".ui-sheet").count():
                    page.keyboard.press("Escape")
                page.click("#ap-t [data-tab=approved]")
                page.wait_for_timeout(800)
                bag["approved_rows_with_test_store"] = page.locator("#ap-l tr", has_text="T032 시험 가게 " + lid).count()
        ctx.close()
    b.close()

for v in R.values():
    v["console_errors_non_http"] = [e for e in v["console_errors"] if "Failed to load resource" not in e]
    v["http_error_count"] = len(v["console_errors"]) - len(v["console_errors_non_http"])
    del v["console_errors"]
print(json.dumps(R, ensure_ascii=False, indent=1))
