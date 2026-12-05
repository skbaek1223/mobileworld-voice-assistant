#!/usr/bin/env python3
"""실제 브라우저(headless Chromium)로 늘밥 앱을 눌러 보는 e2e 검증 도구.

스크립트 안에서 product/app 을 127.0.0.1 의 빈 포트에 임시 웹서버로 띄우고, 끝나면 반드시 끈다.
에이전트가 웹서버를 따로 띄울 필요가 없다 (헌장 8절의 웹서버 금지와 충돌하지 않음).

사용:
  python3 scripts/e2e.py                       # product/app 검사 → company/artifacts/qa/screens/run_<n>/
  python3 scripts/e2e.py --app archive/v1/product/app --out company/artifacts/qa/screens/v1_baseline
  python3 scripts/e2e.py --json                # 마지막에 JSON 전체를 stdout 으로
  python3 scripts/e2e.py --variant b           # (v4) 디자인 B안으로 같은 시나리오 검사

시나리오 (헌장 v2 "e2e 계약" 참고):
  S1 메인 → 어르신 화면 → 추천 선택 → 주문 → 메인 복귀
  S2 어르신 주문 후 보호자 화면에 상태와 "본인 주문" 표시
  S3 보호자 대리 주문 → 어르신 화면에 큰 글씨 알림
  S4 모든 화면에서 메인 버튼이 첫 화면 안에 보임 (막다른 길 검사)
  S5 상태가 배달중·도착까지 바뀌고, 보호자 화면에 상태 변경 배너가 뜸 (가짜 시계로 시간 앞당김)
  S6 (v3) 고령자 UI 수치 기준 — CEO2 조사 반영: 모든 캡처 화면에서 글자 22px↑, 터치 60px↑, 버튼 간격 24px↑,
     명암 대비 4.5:1↑, 한글 단어 단위 줄바꿈(word-break: keep-all), 확인 화면 "주문하기"가 스크롤 없이 보임,
     "다른 메뉴 보기" 다음 화면에 메뉴 카드가 바로 나옴(카테고리 단계 없음)
  S7 (v4) 건강 맞춤 추천 — data/health_rules.json 의 질환마다 보호자 설정(healthConditions)을 심고, 어르신 첫 화면과
     "다른 메뉴" 화면의 모든 카드가 data/nutrition.json 수치로 기준을 지키는지, 쉬운 말 안내(health-note)가 보이는지
  S8 (v4) 플랫폼 어댑터 — data/platforms.json 의 플랫폼마다 설정(platform)을 심고 주문하면, 주문 기록에 platform·platformOrderId가
     남고 보호자 화면에 어느 플랫폼으로 주문됐는지(order-platform) 보이는지

  S9 (v4) 앱처럼 로그인 — 로그인 전에는 로그인 화면만 보이고(어르신 화면 직접 열어도 막힘), 틀린 비밀번호 안내, 보호자 데모 계정
     로그인 → 보호자 화면, 어르신 가족 코드(숫자 키패드) 로그인 → 추천 카드, 새로 열어도 로그인 유지, 로그아웃하면 다시 로그인 화면.
     계정은 data/demo_accounts.json. S1~S8 은 데모 세션(neulbab_session)을 심고 시작한다(파일이 있을 때).

디자인 A/B (v4): --variant a|b 를 주면 모든 페이지가 열리기 전에 localStorage neulbab_variant 를 그 값으로 심는다.

종료 코드: 0 전부 통과, 1 실패 시나리오 있음, 2 도구 오류(설치·서버 등)
결과: <out>/result.json, <out>/summary.md, <out>/NN_<시나리오>_<단계>.png (390×844)
"""
import argparse
import functools
import glob
import http.server
import json
import os
import re
import signal
import sys
import threading
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCREENS = os.path.join(ROOT, "company", "artifacts", "qa", "screens")
VIEWPORT = {"width": 390, "height": 844}
STATUS_WORDS = {"접수": "received", "조리중": "cooking", "배달중": "delivering", "도착": "arrived"}
HOME_TEXT = r"처음으로|처음 화면|메인으로|메인 화면|홈으로|^\s*홈\s*$"
GLOBAL_TIMEOUT_S = 300
# S6 기준값 (헌장 v3, CEO2 조사: Yeh 2020 큰 글씨, Jin 2007·Gomez-Hernandez 2023 터치·간격, Sheard 2001·Lee 2024 얕은 메뉴)
MIN_FONT_PX, MIN_TARGET_PX, MIN_GAP_PX, MIN_CONTRAST = 22, 60, 24, 4.5

# 화면에서 보이는 요소만 다루는 공용 JS
JS_VIS = """
const __vis = e => { if (!e) return false; if (e.closest('[hidden]')) return false;
  const s = getComputedStyle(e); if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0) return false;
  const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
"""

JS_FIND_HOME = JS_VIS + """
(() => {
  document.querySelectorAll('[data-e2e-home]').forEach(e => e.removeAttribute('data-e2e-home'));
  const c = [...document.querySelectorAll('[data-testid="home-button"]')];
  for (const a of document.querySelectorAll('a[href]')) {
    const u = new URL(a.getAttribute('href'), location.href);
    if (u.origin === location.origin && (/\\/index\\.html$/.test(u.pathname) || u.pathname === '/')) c.push(a);
  }
  const re = new RegExp(%s);
  for (const b of document.querySelectorAll('a,button,[role=button]')) if (re.test((b.textContent || '').trim())) c.push(b);
  const v = c.filter(__vis);
  if (!v.length) return null;
  const e = v[0]; e.setAttribute('data-e2e-home', '1');
  const r = e.getBoundingClientRect();
  return {tag: e.tagName.toLowerCase(), testid: e.dataset.testid || null, text: (e.textContent || '').trim().slice(0, 30),
          width: Math.round(r.width), height: Math.round(r.height),
          in_viewport: r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth};
})()
""" % json.dumps(HOME_TEXT)

JS_MEASURE = JS_VIS + """
(() => {
  let minF = 999, minFT = '';
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const t = w.currentNode; const s = t.textContent.trim(); if (!s) continue;
    const e = t.parentElement; if (!__vis(e)) continue; const f = parseFloat(getComputedStyle(e).fontSize);
    if (f < minF) { minF = f; minFT = s.slice(0, 24); } }
  let minT = 999, minTT = '';
  for (const b of document.querySelectorAll('button,a[href],[role=button]')) { if (!__vis(b)) continue;
    const r = b.getBoundingClientRect(); const m = Math.min(r.width, r.height);
    if (m < minT) { minT = m; minTT = (b.textContent || '').trim().slice(0, 24); } }
  const scr = [...document.querySelectorAll('section.screen')].filter(__vis);
  const choices = scr.length ? scr.reduce((n, s) => n + [...s.querySelectorAll('.choice')].filter(__vis).length, 0) : null;
  const imgs = [...document.querySelectorAll('svg,img')].filter(__vis).length;
  // 버튼 사이 간격: 서로 포함하지 않는 보이는 컨트롤 쌍의 떨어진 거리(겹치면 0)
  const ctl = [...document.querySelectorAll('button,a[href],[role=button],input:not([type=hidden]),select,textarea')].filter(__vis);
  let minG = 999, minGT = '';
  for (let i = 0; i < ctl.length; i++) for (let j = i + 1; j < ctl.length; j++) {
    const a = ctl[i], b = ctl[j]; if (a.contains(b) || b.contains(a)) continue;
    if (a.closest('label') && a.closest('label') === b.closest('label')) continue;
    const r = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    const dx = Math.max(0, q.left - r.right, r.left - q.right), dy = Math.max(0, q.top - r.bottom, r.top - q.bottom);
    const g = Math.max(dx, dy);
    if (g < minG) { minG = g; minGT = ((a.textContent || a.value || '').trim().slice(0, 12) + ' ↔ ' + (b.textContent || b.value || '').trim().slice(0, 12)); }
  }
  // 명암 대비: 글자색 vs 가장 가까운 불투명 배경색
  const rgb = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const v = m[1].split(',').map(x => parseFloat(x)); return {r: v[0], g: v[1], b: v[2], a: v.length > 3 ? v[3] : 1}; };
  const lum = c => { const f = x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const bgOf = e => { for (let x = e; x; x = x.parentElement) { const c = rgb(getComputedStyle(x).backgroundColor); if (c && c.a >= 0.99) return c; } return {r: 255, g: 255, b: 255, a: 1}; };
  let minC = 99, minCT = '';
  const w2 = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w2.nextNode()) { const t = w2.currentNode; const s = t.textContent.trim(); if (!s) continue; const e = t.parentElement; if (!__vis(e)) continue;
    const fg = rgb(getComputedStyle(e).color); if (!fg) continue; const bg = bgOf(e);
    const L1 = lum(fg), L2 = lum(bg); const cr = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    if (cr < minC) { minC = cr; minCT = s.slice(0, 24); } }
  const wb = getComputedStyle(document.body).wordBreak;
  return {min_font_px: minF === 999 ? null : minF, min_font_text: minFT,
          min_target_px: minT === 999 ? null : Math.round(minT), min_target_text: minTT,
          min_gap_px: minG === 999 ? null : Math.round(minG), min_gap_pair: minGT,
          min_contrast: minC === 99 ? null : Math.round(minC * 100) / 100, min_contrast_text: minCT,
          word_break: wb, visible_choices: choices, visible_images: imgs,
          text_chars: (document.body.innerText || '').replace(/\\s+/g, '').length};
})()
"""


# ---------------------------------------------------------------- 임시 웹서버
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class TempServer:
    """127.0.0.1 빈 포트에 app 폴더를 서비스. with 블록을 벗어나면 반드시 종료."""

    def __init__(self, directory):
        self.directory = directory
        self.httpd = None
        self.thread = None

    def __enter__(self):
        handler = functools.partial(QuietHandler, directory=self.directory)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        return self

    def __exit__(self, *exc):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.thread.join(timeout=5)
        return False


# ---------------------------------------------------------------- 실행기
class Run:
    def __init__(self, browser, base, app_dir, out, variant=None):
        self.browser, self.base, self.app_dir, self.out = browser, base, app_dir, out
        self.variant = variant
        self.steps, self.console = [], []
        self.seq = 0
        self.settings = None
        p = os.path.join(app_dir, "data", "sample_settings.json")
        if os.path.exists(p):
            try:
                self.settings = json.load(open(p, encoding="utf-8"))
            except Exception:
                self.settings = None

    # -- 공용
    def new_context(self, clock=False):
        ctx = self.browser.new_context(viewport=VIEWPORT, locale="ko-KR", device_scale_factor=1)
        if self.variant:
            ctx.add_init_script("try { localStorage.setItem('neulbab_variant', %s); } catch (e) {}" % json.dumps(self.variant))
        if clock:
            ctx.clock.install()
        return ctx

    def new_page(self, ctx, scenario):
        page = ctx.new_page()
        page.on("pageerror", lambda e: self.console.append({"scenario": scenario, "type": "pageerror", "text": str(e)[:300]}))
        page.on("console", lambda m: m.type == "error" and self.console.append(
            {"scenario": scenario, "type": "console", "text": m.text[:300]}))
        return page

    def goto(self, page, path):
        page.goto(self.base + path, wait_until="load")
        page.wait_for_timeout(400)

    def data(self, name):
        """product/app/data/<name> JSON (없거나 깨졌으면 None)."""
        p = os.path.join(self.app_dir, "data", name)
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return None

    def seed(self, page, extra=None):
        """data/sample_settings.json 을 보호자 설정(neulbab_settings)으로 심는다 (헌장 v2 e2e 계약). extra 는 덮어쓸 필드."""
        if self.settings is None:
            return False
        s = dict(self.settings)
        s.update(extra or {})
        demo = self.data("demo_accounts.json")
        if demo:  # (v4 L) 두 역할 모두 로그인된 데모 세션 — 헌장 v4-4 L
            sess = {"guardian": {"id": demo["guardian"]["id"]}, "parent": {"familyCode": demo["parent"]["familyCode"]}}
            page.evaluate("s => { s.loggedInAt = Date.now(); localStorage.setItem('neulbab_session', JSON.stringify(s)); }", sess)
        page.evaluate("s => { s.updatedAt = Date.now(); localStorage.setItem('neulbab_settings', JSON.stringify(s)); }", s)
        return True

    def snap(self, page, scenario, name, home=True):
        self.seq += 1
        fname = f"{self.seq:02d}_{scenario}_{name}.png"
        page.screenshot(path=os.path.join(self.out, fname))
        step = {"seq": self.seq, "scenario": scenario, "name": name, "file": fname,
                "url": page.url.replace(self.base, "/"), "home_required": home}
        try:
            step["home"] = page.evaluate(JS_FIND_HOME)
            step["measure"] = page.evaluate(JS_MEASURE)
            step["order_btn_in_viewport"] = page.evaluate(JS_VIS + """(() => { const b = [...document.querySelectorAll('[data-testid="btn-order"]')].find(__vis);
                if (!b) return null; const r = b.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()""")
        except Exception as e:  # 측정 실패는 기록만
            step["home"], step["measure"] = None, {"error": str(e)[:200]}
        self.steps.append(step)
        return step

    def visible(self, page, selectors, timeout=2500):
        """후보 셀렉터 중 처음으로 보이는 요소의 locator (없으면 None)."""
        deadline = time.time() + timeout / 1000
        while True:
            for sel in selectors:
                loc = page.locator(sel)
                try:
                    for i in range(min(loc.count(), 20)):
                        if loc.nth(i).is_visible():
                            return loc.nth(i)
                except Exception:
                    pass
            if time.time() > deadline:
                return None
            page.wait_for_timeout(150)

    def click(self, page, selectors, what):
        loc = self.visible(page, selectors)
        if loc is None:
            raise Fail(f"{what}을(를) 찾지 못함 (찾은 셀렉터: {', '.join(selectors)})")
        loc.click(timeout=5000)
        page.wait_for_timeout(500)
        return loc

    def click_home(self, page):
        """메인 버튼을 찾아 누른다. 화면이 주기적으로 다시 그려져도 되도록 찾기+누르기를 몇 번 재시도한다."""
        info = None
        for _ in range(4):
            info = page.evaluate(JS_FIND_HOME)
            if not info:
                return None
            try:
                page.locator("[data-e2e-home]").first.click(timeout=1500)
                page.wait_for_timeout(600)
                return info
            except Exception:
                page.wait_for_timeout(200)
        raise Fail(f"메인 버튼('{info and info.get('text')}')을 누를 수 없음 (화면이 계속 다시 그려지거나 가려짐)")

    def pick_card(self, page, what):
        """첫 번째 보이는 메뉴 카드의 이름을 누르기 전에 읽고 누른다 (누르면 화면이 다시 그려질 수 있음)."""
        card = self.visible(page, ['[data-testid="menu-card"]', ".menu-card"])
        if card is None:
            raise Fail(f"{what}을(를) 찾지 못함 ([data-testid=menu-card])")
        name = self.menu_name(card)
        card.click(timeout=5000)
        page.wait_for_timeout(500)
        if not name:
            raise Fail(f"{what}에서 메뉴 이름을 읽지 못함 ([data-testid=menu-name] 필요)")
        return name

    def menu_name(self, card):
        for sel in ['[data-testid="menu-name"]', ".menu-name"]:
            n = card.locator(sel)
            if n.count():
                return n.first.inner_text().strip()
        return (card.inner_text().strip().splitlines() or [""])[0].strip()

    def status_of(self, page):
        loc = self.visible(page, ['[data-testid="order-status"]'], timeout=300)
        if loc is None:
            return None, None
        ds = loc.get_attribute("data-status") or ""
        text = loc.inner_text().strip()
        if ds in STATUS_WORDS.values():
            return ds, text
        for w, k in STATUS_WORDS.items():
            if w in text:
                return k, text
        return ds or None, text

    def parent_order(self, page, scenario, snaps=True, extra=None):
        """메인 → 어르신 화면 → 첫 추천 카드 → 주문하기. 고른 메뉴 이름을 돌려준다."""
        self.goto(page, "index.html")
        self.seed(page, extra)
        self.goto(page, "index.html")
        if snaps:
            self.snap(page, scenario, "main", home=False)
        self.click(page, ['[data-testid="link-parent"]', 'a[href$="parent.html"]'], "메인의 '어르신(부모님) 화면' 링크")
        if snaps:
            self.snap(page, scenario, "parent_start")
        name = self.pick_card(page, "어르신 첫 화면의 추천 메뉴 카드")
        if snaps:
            self.snap(page, scenario, "parent_confirm")
        self.click(page, ['[data-testid="btn-order"]', 'button:has-text("주문하기")'], "'주문하기' 버튼")
        if snaps:
            self.snap(page, scenario, "parent_ordered")
        return name

    # -- 시나리오
    def s1(self):
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S1")
            self.parent_order(page, "S1")
            home = self.click_home(page)
            if not home:
                raise Fail("주문 후 어르신 화면에 메인(처음 화면)으로 가는 버튼이 없음 → 막다른 길")
            self.snap(page, "S1", "after_home", home=False)
            ok = re.search(r"/(index\.html)?$", page.url.split("?")[0]) and \
                self.visible(page, ['[data-testid="link-parent"]', 'a[href$="parent.html"]'], 1500) is not None
            if not ok:
                raise Fail(f"메인 버튼('{home['text']}')을 눌렀지만 메인 화면이 아님: {page.url}")
            return f"메인 복귀 성공 ('{home['text']}' 버튼)"
        finally:
            ctx.close()

    def s2(self):
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S2")
            name = self.parent_order(page, "S2")
            g = self.new_page(ctx, "S2")
            self.goto(g, "child.html")
            self.snap(g, "S2", "guardian_view")
            problems = []
            st, text = self.status_of(g)
            if not st:
                problems.append("보호자 화면에 주문 상태([data-testid=order-status])가 보이지 않음")
            if name and name not in (g.inner_text("body") or ""):
                problems.append(f"보호자 화면에 주문한 메뉴 이름('{name}')이 없음")
            ob = self.visible(g, ['[data-testid="ordered-by"]'], 800)
            if ob is None:
                problems.append("보호자 화면에 주문자 표시([data-testid=ordered-by])가 없음")
            else:
                who, txt = ob.get_attribute("data-ordered-by"), ob.inner_text()
                if who != "parent" and not re.search(r"본인|어머님이|아버님이|부모님이", txt):
                    problems.append(f"주문자 표시가 '어르신 본인 주문'이 아님: {who!r} / {txt[:40]!r}")
            if problems:
                raise Fail("; ".join(problems))
            return f"보호자 화면에 상태 '{text}', 주문자 표시 확인 (메뉴 '{name}')"
        finally:
            ctx.close()

    def s3(self):
        ctx = self.new_context()
        try:
            g = self.new_page(ctx, "S3")
            self.goto(g, "index.html")
            self.seed(g)
            self.goto(g, "child.html")
            self.snap(g, "S3", "guardian_start")
            self.click(g, ['[data-testid="guardian-order-start"]'], "보호자 '대신 주문하기' 버튼")
            self.snap(g, "S3", "guardian_pick")
            name = self.pick_card(g, "보호자 화면의 메뉴 카드")
            self.snap(g, "S3", "guardian_confirm")
            self.click(g, ['[data-testid="guardian-btn-order"]', '[data-testid="btn-order"]'], "보호자 '주문하기' 버튼")
            self.snap(g, "S3", "guardian_ordered")
            problems = []
            ob = self.visible(g, ['[data-testid="ordered-by"]'], 800)
            if ob is None or (ob.get_attribute("data-ordered-by") != "guardian"
                              and not re.search(r"대리|대신|보호자|따님|아드님|제가", ob.inner_text())):
                problems.append("보호자 화면에 '보호자 대리 주문' 표시([data-testid=ordered-by])가 없음")
            p = self.new_page(ctx, "S3")
            self.goto(p, "parent.html")
            self.snap(p, "S3", "parent_notice")
            n = self.visible(p, ['[data-testid="proxy-order-notice"]'], 1500)
            if n is None:
                problems.append("어르신 화면에 대리 주문 알림([data-testid=proxy-order-notice])이 없음")
            else:
                txt = n.inner_text()
                fs = n.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
                if name and name not in txt:
                    problems.append(f"알림에 메뉴 이름('{name}')이 없음: {txt[:60]!r}")
                if not re.search(r"\d+\s*시", txt):
                    problems.append(f"알림에 도착 예정 시각('○시쯤')이 없음: {txt[:60]!r}")
                if fs < 24:
                    problems.append(f"알림 글자가 작음 ({fs:.0f}px < 24px)")
            if problems:
                raise Fail("; ".join(problems))
            return f"대리 주문 '{name}' → 어르신 화면 알림 확인"
        finally:
            ctx.close()

    def s4(self):
        """어르신·보호자 주요 화면을 돌며 메인 버튼을 찾고, 앞선 시나리오의 모든 캡처도 합쳐 판정."""
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S4")
            self.goto(page, "index.html")
            self.seed(page)
            self.goto(page, "parent.html")
            self.snap(page, "S4", "parent_start")
            more = self.visible(page, ['[data-testid="more-menus"]'], 500)
            if more is not None:
                more.click()
                page.wait_for_timeout(500)
                self.snap(page, "S4", "parent_more_menus")
                cat = self.visible(page, ['[data-testid="category-tile"]'], 800)
                if cat is not None:
                    cat.click()
                    page.wait_for_timeout(500)
                    self.snap(page, "S4", "parent_category")
            g = self.new_page(ctx, "S4")
            self.goto(g, "child.html")
            self.snap(g, "S4", "guardian_start")
            edit = self.visible(g, ['[data-testid="btn-edit-settings"]'], 500)
            if edit is not None:
                edit.click()
                g.wait_for_timeout(500)
                self.snap(g, "S4", "guardian_settings")
            home = self.click_home(g)
            if home:
                if not re.search(r"/(index\.html)?$", g.url.split("?")[0]):
                    raise Fail(f"보호자 화면의 메인 버튼이 메인으로 가지 않음: {g.url}")
        finally:
            ctx.close()
        dead = []
        for s in self.steps:
            if not s.get("home_required"):
                continue
            h = s.get("home")
            if not h:
                dead.append(f"{s['file']} (메인 버튼 없음)")
            elif not h.get("in_viewport"):
                dead.append(f"{s['file']} (메인 버튼이 첫 화면 밖, 스크롤해야 보임)")
        checked = sum(1 for s in self.steps if s.get("home_required"))
        if dead:
            raise Fail(f"막다른 화면 {len(dead)}/{checked}개: " + "; ".join(dead))
        return f"검사한 화면 {checked}개 모두 메인 버튼 보임"

    def s5(self):
        ctx = self.new_context(clock=True)
        try:
            page = self.new_page(ctx, "S5")
            name = self.parent_order(page, "S5", snaps=False)
            g = self.new_page(ctx, "S5")
            self.goto(g, "child.html")
            st0, _ = self.status_of(g)
            self.snap(g, "S5", "t0")
            seen, banner_seen, last = [st0] if st0 else [], False, st0
            for i in range(240):  # 5초씩 최대 20분 (단계 간격이 짧아도 중간 상태를 놓치지 않게)
                ctx.clock.run_for(5_000)
                g.wait_for_timeout(120)
                st, _ = self.status_of(g)
                if st and st != last:
                    seen.append(st)
                    b = self.visible(g, ['[data-testid="status-banner"]'], 600)
                    if b is not None:
                        banner_seen = True
                    self.snap(g, "S5", f"{st}")
                    last = st
                if st == "arrived":
                    break
            pst, _ = self.status_of(page)
            self.snap(page, "S5", "parent_final")
            problems = []
            for need in ("delivering", "arrived"):
                if need not in seen:
                    problems.append(f"보호자 화면이 새로고침 없이 '{need}' 상태로 바뀌지 않음 (본 상태: {seen})")
            if not banner_seen:
                problems.append("상태가 바뀔 때 보호자 화면에 알림 배너([data-testid=status-banner])가 뜨지 않음")
            if pst != "arrived":
                problems.append(f"어르신 화면 최종 상태가 도착이 아님: {pst}")
            if problems:
                raise Fail("; ".join(problems))
            return f"보호자 화면 상태 변화 {' → '.join(seen)}, 배너 확인"
        finally:
            ctx.close()


    def s6(self):
        """(v3) CEO2 조사 반영 고령자 UI 수치 기준. 자체 경로(얕은 메뉴·확인 화면) + 앞선 모든 캡처를 합쳐 판정."""
        problems = []
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S6")
            self.goto(page, "index.html")
            self.seed(page)
            self.goto(page, "parent.html")
            self.snap(page, "S6", "parent_start")
            more = self.visible(page, ['[data-testid="more-menus"]'], 800)
            if more is None:
                problems.append("어르신 첫 화면에 '다른 메뉴 보기'([data-testid=more-menus])가 없음")
            else:
                more.click()
                page.wait_for_timeout(500)
                self.snap(page, "S6", "more_menus")
                card = self.visible(page, ['[data-testid="menu-card"]'], 800)
                if card is None:
                    tile = self.visible(page, ['[data-testid="category-tile"]'], 300)
                    problems.append("'다른 메뉴 보기' 다음 화면에 메뉴 카드가 바로 없음" +
                                    (" (카테고리 단계가 하나 더 있음 → 얕고 넓은 메뉴 아님)" if tile is not None else ""))
                else:
                    self.pick_card(page, "'다른 메뉴' 화면의 메뉴 카드")
                    self.snap(page, "S6", "more_confirm")
                    btn = self.visible(page, ['[data-testid="btn-order"]'], 1000)
                    if btn is None:
                        problems.append("'다른 메뉴'에서 고른 뒤 확인 화면에 '주문하기'가 없음 (탭 2번 안에 확인 화면 도달 실패)")
        finally:
            ctx.close()
        # 확인 화면들: 주문하기 버튼이 스크롤 없이 보이는지
        for st in self.steps:
            if st["name"] in ("parent_confirm", "more_confirm") and st.get("order_btn_in_viewport") is False:
                problems.append(f"{st['file']}: '주문하기' 버튼이 첫 화면 밖(스크롤해야 보임)")
        # 모든 캡처 화면 수치
        bad = {"font": [], "target": [], "gap": [], "contrast": [], "wb": []}
        for st in self.steps:
            m = st.get("measure") or {}
            if m.get("min_font_px") is not None and m["min_font_px"] < MIN_FONT_PX:
                bad["font"].append(f"{st['file']} {m['min_font_px']:.0f}px '{m.get('min_font_text', '')}'")
            if m.get("min_target_px") is not None and m["min_target_px"] < MIN_TARGET_PX:
                bad["target"].append(f"{st['file']} {m['min_target_px']}px '{m.get('min_target_text', '')}'")
            if m.get("min_gap_px") is not None and m["min_gap_px"] < MIN_GAP_PX:
                bad["gap"].append(f"{st['file']} {m['min_gap_px']}px ({m.get('min_gap_pair', '')})")
            if m.get("min_contrast") is not None and m["min_contrast"] < MIN_CONTRAST:
                bad["contrast"].append(f"{st['file']} {m['min_contrast']}:1 '{m.get('min_contrast_text', '')}'")
            if m.get("word_break") not in (None, "keep-all"):
                bad["wb"].append(st["file"])
        labels = {"font": f"글자 {MIN_FONT_PX}px 미만", "target": f"터치 영역 {MIN_TARGET_PX}px 미만",
                  "gap": f"버튼 간격 {MIN_GAP_PX}px 미만", "contrast": f"명암 대비 {MIN_CONTRAST}:1 미만",
                  "wb": "한글 단어 단위 줄바꿈(body word-break: keep-all) 아님"}
        for k, v in bad.items():
            if v:
                problems.append(f"{labels[k]} {len(v)}개 화면: " + "; ".join(v[:4]) + (" …" if len(v) > 4 else ""))
        if problems:
            raise Fail(" / ".join(problems))
        return f"캡처 {len(self.steps)}개 화면 모두 기준 충족, '다른 메뉴'는 카테고리 단계 없이 확인 화면까지 탭 2번"

    # -- v4
    def card_ids(self, page):
        return page.evaluate(JS_VIS + """(() => [...document.querySelectorAll('[data-testid="menu-card"]')].filter(__vis)
            .map(c => c.getAttribute('data-menu-id')))()""")

    def s7(self):
        """(v4) 건강 맞춤 추천: 질환별로 보이는 모든 카드가 영양 기준을 지키는지."""
        rules, nut, menus = self.data("health_rules.json"), self.data("nutrition.json"), self.data("menus.json")
        if not rules or not isinstance(rules.get("conditions"), list):
            raise Fail("data/health_rules.json 이 없거나 형식이 틀림 ({\"conditions\": [...]})")
        if not nut or not isinstance(nut.get("menus"), dict):
            raise Fail("data/nutrition.json 이 없거나 형식이 틀림 ({\"menus\": {메뉴id: {...}}})")
        conds = rules["conditions"]
        problems = []
        if len(conds) < 3:
            problems.append(f"질환(조건)이 {len(conds)}개 (3개 이상 필요)")
        nm = nut["menus"]
        for m in (menus or []):
            e = nm.get(m.get("id"))
            if not e:
                problems.append(f"메뉴 {m.get('id')} 영양 정보 없음")
            elif not any(str(x.get("url", "")).startswith("http") for x in (e.get("sources") or [])):
                problems.append(f"메뉴 {m.get('id')} 영양 정보에 출처 URL 없음")
        for c in conds:
            if not c.get("sources") or not any(str(x.get("url", "")).startswith("http") for x in c["sources"]):
                problems.append(f"조건 {c.get('id')} 기준에 출처 URL 없음")
        tags = {m.get("id"): set(m.get("nutritionTags") or []) for m in (menus or [])}
        checked = 0
        for i, c in enumerate(conds):
            cid = c.get("id")
            ctx = self.new_context()
            try:
                page = self.new_page(ctx, "S7")
                self.goto(page, "index.html")
                self.seed(page, {"healthConditions": [cid]})
                self.goto(page, "parent.html")
                if i == 0:
                    self.snap(page, "S7", f"health_{cid}_start")
                ids = self.card_ids(page)
                if not ids:
                    problems.append(f"{cid}: 어르신 첫 화면에 메뉴 카드가 없음 (기준을 지키는 메뉴를 갖춰야 함)")
                    continue
                if self.visible(page, ['[data-testid="health-note"]'], 800) is None:
                    problems.append(f"{cid}: 첫 화면에 건강 맞춤 안내 [data-testid=health-note]가 안 보임")
                more = self.visible(page, ['[data-testid="more-menus"]'], 500)
                if more is not None:
                    more.click()
                    page.wait_for_timeout(500)
                    if i == 0:
                        self.snap(page, "S7", f"health_{cid}_more")
                    ids += self.card_ids(page)
                for mid in ids:
                    checked += 1
                    if not mid:
                        problems.append(f"{cid}: 메뉴 카드에 data-menu-id 없음")
                        continue
                    e = nm.get(mid) or {}
                    for key, lim in (c.get("limits") or {}).items():
                        v = e.get(key)
                        if v is None:
                            problems.append(f"{cid}: {mid}의 {key} 값 없음")
                        elif "max" in lim and v > lim["max"]:
                            problems.append(f"{cid}: {mid} {key}={v} > 기준 {lim['max']}")
                        elif "min" in lim and v < lim["min"]:
                            problems.append(f"{cid}: {mid} {key}={v} < 기준 {lim['min']}")
                    for t in c.get("requireTags") or []:
                        if t not in tags.get(mid, set()):
                            problems.append(f"{cid}: {mid}에 필수 태그 '{t}' 없음")
            finally:
                ctx.close()
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S7")
            self.goto(page, "index.html")
            self.seed(page)
            self.goto(page, "child.html")
            if page.locator('[data-testid="opt-health"]').count() == 0:
                problems.append("보호자 화면에 건강 상태 설정 [data-testid=opt-health]가 없음")
        finally:
            ctx.close()
        if problems:
            raise Fail(" / ".join(problems[:12]) + (f" … 외 {len(problems) - 12}건" if len(problems) > 12 else ""))
        return f"조건 {len(conds)}개 × 보이는 카드 {checked}개 모두 영양 기준 충족, 영양 정보 출처 URL 있음"

    def s8(self):
        """(v4) 플랫폼 어댑터: 플랫폼마다 주문 기록과 보호자 화면 표시."""
        pl = self.data("platforms.json")
        if not pl or not isinstance(pl.get("platforms"), list):
            raise Fail("data/platforms.json 이 없거나 형식이 틀림 ({\"platforms\": [{\"id\":..., \"label\":...}]})")
        plats = pl["platforms"]
        problems = []
        if len(plats) < 3:
            problems.append(f"플랫폼이 {len(plats)}개 (3개 이상 필요)")
        for i, p in enumerate(plats):
            pid = p.get("id")
            ctx = self.new_context()
            try:
                page = self.new_page(ctx, "S8")
                self.parent_order(page, "S8", snaps=False, extra={"platform": pid})
                order = page.evaluate("(() => { const a = JSON.parse(localStorage.getItem('neulbab_orders') || '[]'); return a[a.length - 1] || null; })()")
                if not order:
                    problems.append(f"{pid}: 주문 기록 없음")
                    continue
                if order.get("platform") != pid:
                    problems.append(f"{pid}: 주문 기록 platform={order.get('platform')!r}")
                if not order.get("platformOrderId"):
                    problems.append(f"{pid}: 주문 기록에 platformOrderId 없음 (어댑터가 돌려준 주문번호)")
                self.goto(page, "child.html")
                loc = self.visible(page, ['[data-testid="order-platform"]'], 1500)
                if loc is None:
                    problems.append(f"{pid}: 보호자 화면에 [data-testid=order-platform]이 안 보임")
                elif p.get("label") and p["label"] not in loc.inner_text():
                    problems.append(f"{pid}: 보호자 화면 플랫폼 표시에 '{p['label']}'가 없음")
                if i == 0:
                    self.snap(page, "S8", f"platform_{pid}_guardian")
            finally:
                ctx.close()
        if problems:
            raise Fail(" / ".join(problems[:10]))
        return f"플랫폼 {len(plats)}개 모두 주문 기록(platform·platformOrderId)과 보호자 화면 표시 확인"


    def s9(self):
        """(v4 L) 실제 앱처럼: 로그인 화면 → 보호자 로그인 → 어르신 가족 코드 로그인 → 로그인 유지 → 로그아웃."""
        demo = self.data("demo_accounts.json")
        if not demo or "guardian" not in demo or "parent" not in demo:
            raise Fail("data/demo_accounts.json 이 없거나 형식이 틀림 ({\"guardian\": {\"id\", \"password\"}, \"parent\": {\"familyCode\"}})")
        g, code = demo["guardian"], str(demo["parent"]["familyCode"])
        login_sel = ['[data-testid="login-screen"]']
        ctx = self.new_context()
        try:
            page = self.new_page(ctx, "S9")
            self.goto(page, "index.html")
            if self.visible(page, login_sel, 2000) is None:
                raise Fail("로그인 전 index.html 에서 로그인 화면 [data-testid=login-screen]이 안 보임")
            self.snap(page, "S9", "login_start", home=False)
            self.goto(page, "parent.html")
            if self.visible(page, login_sel, 2000) is None or self.visible(page, ['[data-testid="menu-card"]'], 300) is not None:
                raise Fail("로그인 전에 parent.html 을 열면 로그인 화면으로 막혀야 함 (메뉴 카드가 보이거나 로그인 화면이 없음)")
            # 보호자: 틀린 비밀번호 → 안내, 맞는 비밀번호 → 보호자 화면
            self.goto(page, "login.html")
            if page.locator('[data-testid="link-signup"]').count() == 0:
                raise Fail("로그인 화면(login.html)에 회원가입 [data-testid=link-signup]이 없음")
            self.click(page, ['[data-testid="login-role-guardian"]'], "보호자 로그인 선택 [data-testid=login-role-guardian]")
            page.locator('[data-testid="input-login-id"]').fill(g["id"])
            page.locator('[data-testid="input-login-password"]').fill(g["password"] + "x")
            self.click(page, ['[data-testid="btn-login"]'], "로그인 버튼 [data-testid=btn-login]")
            if self.visible(page, ['[data-testid="login-error"]'], 1500) is None:
                raise Fail("틀린 비밀번호에 오류 안내 [data-testid=login-error]가 안 보임")
            self.snap(page, "S9", "login_error", home=False)
            page.locator('[data-testid="input-login-password"]').fill(g["password"])
            self.click(page, ['[data-testid="btn-login"]'], "로그인 버튼 [data-testid=btn-login]")
            page.wait_for_timeout(500)
            if "child.html" not in page.url:
                raise Fail(f"보호자 로그인 뒤 child.html 로 가야 함 (지금 {page.url.replace(self.base, '/')})")
            self.snap(page, "S9", "guardian_home")
            # 어르신: 가족 코드 숫자 키패드
            self.goto(page, "login.html")
            self.click(page, ['[data-testid="login-role-parent"]'], "어르신 로그인 선택 [data-testid=login-role-parent]")
            self.snap(page, "S9", "parent_keypad", home=False)
            for d in code:
                self.click(page, [f'[data-testid="keypad-{d}"]'], f"숫자 키패드 [data-testid=keypad-{d}]")
            self.click(page, ['[data-testid="btn-login"]'], "로그인 버튼 [data-testid=btn-login]")
            page.wait_for_timeout(500)
            if "parent.html" not in page.url or self.visible(page, ['[data-testid="menu-card"]'], 2000) is None:
                raise Fail("어르신 가족 코드 로그인 뒤 parent.html 에 추천 메뉴 카드가 보여야 함 (데모 보호자 설정이 연결돼야 함)")
            self.snap(page, "S9", "parent_home")
            # 로그인 유지: 새 페이지로 다시 열어도 그대로
            p2 = self.new_page(ctx, "S9")
            self.goto(p2, "parent.html")
            if self.visible(p2, ['[data-testid="menu-card"]'], 2000) is None:
                raise Fail("새로 열었을 때 어르신 로그인이 유지되지 않음 (자동 로그인)")
            p2.close()
            # 로그아웃 (보호자)
            self.goto(page, "child.html")
            btn = self.visible(page, ['[data-testid="btn-logout"]'], 800)
            if btn is None:
                nav = self.visible(page, ['[data-testid="nav-my"]'], 800)
                if nav is not None:
                    nav.click()
                    page.wait_for_timeout(400)
                btn = self.visible(page, ['[data-testid="btn-logout"]'], 800)
            if btn is None:
                raise Fail("보호자 화면에서 로그아웃 [data-testid=btn-logout]을 찾지 못함 (바로 또는 [data-testid=nav-my] 안)")
            btn.click()
            page.wait_for_timeout(500)
            self.goto(page, "child.html")
            if self.visible(page, login_sel, 2000) is None:
                raise Fail("로그아웃 뒤 child.html 을 열면 로그인 화면이 보여야 함")
        finally:
            ctx.close()
        return "로그인 화면·접근 막기·틀린 비밀번호 안내·보호자 로그인·어르신 키패드 로그인·로그인 유지·로그아웃 확인"

class Fail(Exception):
    pass


SCENARIOS = [("S1", "메인 → 어르신 → 추천 선택 → 주문 → 메인 복귀"),
             ("S2", "어르신 주문 → 보호자 화면에 상태·본인 주문 표시"),
             ("S3", "보호자 대리 주문 → 어르신 화면 큰 글씨 알림"),
             ("S4", "모든 화면에 메인 버튼 (막다른 길 검사)"),
             ("S5", "상태가 배달중·도착까지 실시간 변경 + 보호자 배너"),
             ("S6", "(v3) 고령자 UI 수치 기준 — 글자·터치·간격·대비·줄바꿈·얕은 메뉴"),
             ("S7", "(v4) 건강 맞춤 추천 — 질환별 영양 기준·출처·쉬운 말 안내"),
             ("S8", "(v4) 플랫폼 어댑터 — 플랫폼별 주문 기록·보호자 화면 표시"),
             ("S9", "(v4) 앱처럼 로그인 — 로그인·접근 막기·키패드·로그인 유지·로그아웃")]


def next_run_dir():
    os.makedirs(SCREENS, exist_ok=True)
    nums = [int(m.group(1)) for d in glob.glob(os.path.join(SCREENS, "run_*"))
            if (m := re.search(r"run_(\d+)$", d))]
    return os.path.join(SCREENS, f"run_{max(nums, default=0) + 1}")


def warnings_of(steps):
    out = []
    for s in steps:
        m = s.get("measure") or {}
        if m.get("min_font_px") is not None and m["min_font_px"] < MIN_FONT_PX:
            out.append(f"{s['file']}: 가장 작은 글자 {m['min_font_px']:.0f}px ('{m.get('min_font_text', '')}') < {MIN_FONT_PX}px")
        if m.get("min_target_px") is not None and m["min_target_px"] < MIN_TARGET_PX:
            out.append(f"{s['file']}: 가장 작은 터치 영역 {m['min_target_px']}px ('{m.get('min_target_text', '')}') < {MIN_TARGET_PX}px")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", default=os.path.join(ROOT, "product", "app"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None, help="예: S1,S4")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--variant", default=None, choices=["a", "b"], help="(v4) 디자인 A/B: localStorage neulbab_variant 를 심음")
    args = ap.parse_args()

    app = os.path.abspath(args.app)
    out = os.path.abspath(args.out) if args.out else next_run_dir()
    if not os.path.exists(os.path.join(app, "index.html")):
        print(f"도구 오류: {app}/index.html 이 없음")
        return 2
    os.makedirs(out, exist_ok=True)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("도구 오류: playwright 가 설치돼 있지 않음. 밤샘 중에는 설치하지 말고 CEO에게 알릴 것.")
        return 2

    def on_timeout(*_):
        raise TimeoutError(f"e2e 전체 제한시간 {GLOBAL_TIMEOUT_S}초 초과")
    signal.signal(signal.SIGALRM, on_timeout)
    signal.alarm(GLOBAL_TIMEOUT_S)

    only = set(args.only.split(",")) if args.only else None
    started = datetime.now().isoformat(timespec="seconds")
    results = {}
    tool_error = None
    run = None
    try:
        with TempServer(app) as srv, sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                run = Run(browser, srv.base, app, out, args.variant)
                # S4·S6은 앞선 시나리오(S7~S9 포함)의 모든 캡처를 합쳐 판정하므로 마지막에 실행 (보고 순서는 S1~S9)
                for key, desc in sorted(SCENARIOS, key=lambda s: {"S4": 1, "S6": 2}.get(s[0], 0)):
                    if only and key not in only:
                        continue
                    t0 = time.time()
                    try:
                        detail = getattr(run, key.lower())()
                        results[key] = {"pass": True, "desc": desc, "detail": detail}
                    except Fail as e:
                        results[key] = {"pass": False, "desc": desc, "detail": str(e)}
                    except TimeoutError:
                        raise
                    except Exception as e:
                        results[key] = {"pass": False, "desc": desc, "detail": f"실행 중 예외: {type(e).__name__}: {str(e)[:300]}"}
                    results[key]["seconds"] = round(time.time() - t0, 1)
            finally:
                browser.close()
    except TimeoutError as e:
        tool_error = str(e)
    except Exception as e:
        tool_error = f"{type(e).__name__}: {str(e)[:400]}"
    finally:
        signal.alarm(0)

    steps = run.steps if run else []
    passed = sum(1 for r in results.values() if r["pass"])
    data = {
        "tool": "scripts/e2e.py", "started": started, "finished": datetime.now().isoformat(timespec="seconds"),
        "app": os.path.relpath(app, ROOT), "variant": args.variant, "out": os.path.relpath(out, ROOT), "viewport": VIEWPORT,
        "passed": passed, "total": len(results), "all_pass": bool(results) and passed == len(results) and not tool_error,
        "tool_error": tool_error, "scenarios": results, "steps": steps,
        "warnings": warnings_of(steps), "console_errors": run.console if run else [],
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    lines = [f"# e2e 결과 — {data['passed']}/{data['total']} 통과" + (" (도구 오류)" if tool_error else ""),
             "", f"- 앱: `{data['app']}`" + (f" · 디자인 {args.variant.upper()}안" if args.variant else "") + f" · 화면 {VIEWPORT['width']}×{VIEWPORT['height']} · {started}",
             f"- 캡처·JSON: `{data['out']}/`", ""]
    if tool_error:
        lines += [f"**도구 오류:** {tool_error}", ""]
    lines += ["| 시나리오 | 결과 | 내용 |", "|---|---|---|"]
    for key, desc in SCENARIOS:
        if key in results:
            r = results[key]
            lines.append(f"| {key} {desc} | {'PASS' if r['pass'] else '**FAIL**'} | {r['detail'].replace('|', '/')} |")
    lines += ["", "## 단계별 캡처", "", "| # | 시나리오 | 단계 | 메인 버튼 | 최소 글자 | 최소 터치 | 최소 간격 | 최소 대비 | 줄바꿈 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for s in steps:
        h = s.get("home")
        hs = "—(메인)" if not s["home_required"] else ("없음" if not h else (f"'{h['text']}'" + ("" if h["in_viewport"] else " (화면 밖)")))
        m = s.get("measure") or {}
        lines.append(f"| {s['seq']} | {s['scenario']} | [{s['name']}]({s['file']}) | {hs} | "
                     f"{m.get('min_font_px', '–')} | {m.get('min_target_px', '–')} | {m.get('min_gap_px', '–')} | "
                     f"{m.get('min_contrast', '–')} | {m.get('word_break', '–')} |")
    if data["warnings"]:
        lines += ["", "## 경고 (판정에는 안 들어감, ux-tester·QA 참고)", ""] + [f"- {w}" for w in data["warnings"]]
    if data["console_errors"]:
        lines += ["", "## 브라우저 오류", ""] + [f"- {c['scenario']} {c['type']}: {c['text']}" for c in data["console_errors"]]
    summary = "\n".join(lines) + "\n"
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(summary)

    print(summary)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    if tool_error:
        return 2
    return 0 if data["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
