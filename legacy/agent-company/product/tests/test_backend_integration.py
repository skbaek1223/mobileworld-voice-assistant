#!/usr/bin/env python3
"""밥마중 서버 모드 통합 테스트 (v5 BE, T66): python3 product/tests/test_backend_integration.py

- 테스트 안에서 임시 SQLite 파일과 빈 포트로 product/server/server.py 를 스레드로 띄우고, 끝나면 반드시 끈다.
- 이미 설치된 Playwright(headless Chromium)로 서버가 서빙하는 앱을 연다. 설치하지 않는다(없으면 '도구 오류'로 실패).
- 보호자와 어르신은 **서로 다른 브라우저 컨텍스트**(= 다른 기기, localStorage 를 나누지 않음)다.
  둘이 이어지는 길은 서버뿐이므로, 보호자 화면에 어르신 주문이 뜨면 서버 모드 연동이 실제로 동작한 것이다.
- 흐름: 보호자 틀린 비밀번호 → 데모 로그인(child.html) → 어르신 키패드 가족 코드 로그인(parent.html) → 추천 카드 → 주문하기
  → DB 에 주문(orderedBy=parent, platform, platformOrderId) → 보호자 화면에 상태·주문자(새로고침 없이) → 조리중으로 바뀌고 배너
  → 서버 알림 목록. 마지막에 file:// 로 열면 서버 모드가 아닌지 확인.
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PRODUCT = os.path.dirname(HERE)
APP = os.path.join(PRODUCT, "app")
sys.path.insert(0, os.path.join(PRODUCT, "server"))

import server as SV  # noqa: E402

DEMO = json.load(open(os.path.join(APP, "data", "demo_accounts.json"), encoding="utf-8"))
VIEWPORT = {"width": 390, "height": 844}
results = []


def step(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("ok" if ok else "FAIL") + ": " + name + (" — " + detail if detail else ""))
    if not ok:
        raise AssertionError(name + " " + detail)


def api(base, method, path, body=None, token=None):
    req = urllib.request.Request(base + path.lstrip("/"), method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({"Content-Type": "application/json"},
                                              **({"Authorization": "Bearer " + token} if token else {})))
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def run(pw, base, db_path):
    browser = pw.chromium.launch()
    errors = []
    try:
        def new_page():
            ctx = browser.new_context(viewport=VIEWPORT, locale="ko-KR")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)[:200]))
            return ctx, page

        # ---------- 보호자 (기기 1)
        gctx, g = new_page()
        g.goto(base + "login.html", wait_until="load")
        on = g.evaluate("window.NeulbapServer.ready")
        step("같은 출처 /api/health 응답 → 서버 모드", on is True and g.evaluate("window.NeulbapServer.isHinted()") is True)
        g.click("[data-testid=login-role-guardian]")
        g.fill("[data-testid=input-login-id]", DEMO["guardian"]["id"])
        g.fill("[data-testid=input-login-password]", "wrong-pass")
        g.click("#lg-g [data-testid=btn-login]")
        g.wait_for_selector("[data-testid=login-error]:visible", timeout=5000)
        step("틀린 비밀번호 → 서버가 거절하고 쉬운 말 안내", "login.html" in g.url,
             g.inner_text("#guardian-error"))
        g.fill("[data-testid=input-login-password]", DEMO["guardian"]["password"])
        g.click("#lg-g [data-testid=btn-login]")
        g.wait_for_url("**/child.html*", timeout=10000)
        tok = g.evaluate("JSON.parse(localStorage.getItem('bapmajung_server_tokens') || '{}')")
        step("보호자 데모 로그인 → child.html, 서버 토큰 받음", bool(tok.get("guardian")))
        g.wait_for_selector("[data-testid=guardian-order-start]:visible", timeout=8000)
        step("보호자 홈: 서버에서 가져온 설정으로 열림", g.evaluate("!!localStorage.getItem('neulbab_settings')"))

        # ---------- 어르신 (기기 2, 저장소 따로)
        pctx, p = new_page()
        p.goto(base + "login.html", wait_until="load")
        p.click("[data-testid=login-role-parent]")
        for d in str(DEMO["parent"]["familyCode"]):
            p.click("[data-testid=keypad-%s]" % d)
        p.click("#lg-p [data-testid=btn-login]")
        p.wait_for_url("**/parent.html*", timeout=10000)
        p.wait_for_selector("[data-testid=menu-card]:visible", timeout=8000)
        step("어르신 가족 코드 로그인 → parent.html 추천 카드", p.locator("[data-testid=menu-card]:visible").count() >= 1)
        card = p.locator("[data-testid=menu-card]:visible").first
        menu_name = card.locator("[data-testid=menu-name]").inner_text().strip()
        card.click()
        p.click("[data-testid=btn-order]")
        p.wait_for_selector("[data-testid=order-status][data-status=received]", timeout=5000)

        # 서버(DB)에 주문이 들어갔는지 — 화면 밖에서 직접 확인
        row = None
        for _ in range(40):
            with sqlite3.connect(db_path) as c:
                c.row_factory = sqlite3.Row
                row = c.execute("SELECT * FROM orders ORDER BY created_at DESC LIMIT 1").fetchone()
            if row:
                break
            time.sleep(0.25)
        step("어르신 주문 → 서버 DB 에 저장 (orderedBy=parent, platform, platformOrderId)",
             row is not None and row["ordered_by"] == "parent" and row["menu_name"] == menu_name
             and row["platform"] and row["platform_order_id"],
             "%s / %s / %s" % (row["menu_name"], row["platform"], row["platform_order_id"]) if row else "없음")
        p.wait_for_function("id => (JSON.parse(localStorage.getItem('neulbab_orders') || '[]').slice(-1)[0] || {}).id === id",
                            arg=row["id"], timeout=5000)
        step("어르신 기기의 주문 기록이 서버 주문 번호로 맞춰짐", True, row["id"])

        # ---------- 보호자 화면: 새로고침 없이 상태가 뜬다 (2초마다 서버에서 가져옴)
        g.wait_for_selector("[data-testid=order-status][data-status=received], [data-testid=order-status][data-status=cooking]",
                            timeout=8000)
        by = g.get_attribute("#ch2-ordered-by", "data-ordered-by")
        text = g.inner_text("#ch2-ordered-by")
        step("보호자 화면(다른 기기)에 어르신 주문·주문자가 새로고침 없이 뜸", by == "parent" and menu_name in g.inner_text("#ch2-order"),
             text)
        step("보호자 화면에 플랫폼(order-platform) 표시", g.is_visible("[data-testid=order-platform]"),
             g.inner_text("[data-testid=order-platform]"))
        g.wait_for_selector("[data-testid=order-status][data-status=cooking]", timeout=20000)
        step("시간이 지나면 조리중으로 바뀌고 상태 배너가 뜸", g.is_visible("[data-testid=status-banner]"),
             g.inner_text("[data-testid=status-banner]"))

        # ---------- 서버 알림 목록 (API 로 직접)
        notes = api(base, "GET", "/api/notifications", token=tok["guardian"])["notifications"]
        step("서버 알림함: 주문·조리 알림", [n["status"] for n in notes][:2] == ["cooking", "received"], notes[-1]["text"])
        gctx.close()
        pctx.close()

        # ---------- file:// 는 서버 모드가 아니다
        fctx, f = new_page()
        f.goto("file://" + os.path.join(APP, "login.html"), wait_until="load")
        step("file:// 로 열면 서버 모드 아님 (localStorage 모드 그대로)",
             f.evaluate("window.NeulbapServer.isHinted() === false && window.NeulbapServer.on === false"))
        fctx.close()
        step("브라우저 스크립트 오류 없음", not errors, "; ".join(errors))
    finally:
        browser.close()


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("도구 오류: playwright 가 설치돼 있지 않음 (설치하지 말 것)")
        return 2
    tmp = tempfile.mkdtemp(prefix="bapmajung_be_")
    db_path = os.path.join(tmp, "test.db")
    httpd = SV.make_server("127.0.0.1", 0, db_path=db_path)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d/" % httpd.server_address[1]
    code = 0
    try:
        with sync_playwright() as pw:
            run(pw, base, db_path)
    except AssertionError:
        code = 1
    except Exception as e:  # 예상 못 한 오류도 실패로
        print("FAIL: 실행 오류 — %s: %s" % (type(e).__name__, str(e)[:500]))
        code = 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=5)
        for fn in os.listdir(tmp):
            os.remove(os.path.join(tmp, fn))
        os.rmdir(tmp)
    passed = sum(1 for r in results if r[1])
    print()
    print("결과: 통과 %d / 실패 %d / 전체 %d (서버는 테스트 안에서 띄우고 껐음)" % (passed, len(results) - passed, len(results)))
    print("판정: " + ("PASS" if code == 0 else "FAIL"))
    return code


if __name__ == "__main__":
    sys.exit(main())
