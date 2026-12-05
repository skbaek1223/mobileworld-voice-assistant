#!/usr/bin/env python3
"""실행 중인 시연 서버(127.0.0.1:8443)의 현재 화면을 읽기만 해서 캡처한다 (T002 기준선 증거).
- GET 만 한다. 접속 코드를 넣지 않으므로 음성 웹소켓은 서버가 거절하고(4401) 서버 상태는 바뀌지 않는다.
- 브라우저 저장소는 이 headless 컨텍스트 안에서만 바뀐다."""
import json, os, sys, time
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:8443/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deployed_8443")
log = []
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    p = ctx.new_page()
    errs = []
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    def shot(name):
        p.wait_for_timeout(1200)
        p.screenshot(path=os.path.join(OUT, name + ".png"))
        log.append({"shot": name, "url": p.url, "title": p.title(),
                    "variant": p.evaluate("localStorage.getItem('neulbab_variant')"),
                    "theme_color": p.evaluate("(document.querySelector('meta[name=theme-color]')||{}).content||null"),
                    "has_widget": p.evaluate("!!document.querySelector('script[src*=\"widget.js\"]')"),
                    "server_sync_on": p.evaluate("!!(window.NeulbapServer && window.NeulbapServer.on)"),
                    "hinted": p.evaluate("!!(window.NeulbapServer && window.NeulbapServer.isHinted && window.NeulbapServer.isHinted())")})
    p.goto(BASE, wait_until="load"); shot("01_root_redirect_login")
    p.click("#login-role-parent"); p.wait_for_load_state("load"); shot("02_parent_home")
    time.sleep(2)
    p.goto(BASE + "login.html", wait_until="load")
    p.click("#login-role-guardian"); p.wait_for_load_state("load"); shot("03_guardian_home")
    time.sleep(2)
    p.goto(BASE + "split.html", wait_until="load"); p.set_viewport_size({"width": 1280, "height": 900}); shot("04_split")
    log.append({"pageerrors": errs})
    b.close()
json.dump(log, open(os.path.join(OUT, "capture_log.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(log, ensure_ascii=False, indent=1))
