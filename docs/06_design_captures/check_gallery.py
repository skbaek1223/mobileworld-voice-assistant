#!/usr/bin/env python3
"""gallery.html 자동 점검 + 캡처 (designer, T018).

먼저 미리보기 서버를 띄운다:  python3 -m http.server 8620 --bind 127.0.0.1 --directory web
사용:  python3 docs/06_design_captures/check_gallery.py <출력 폴더> [--shots] [--pairs]
  --shots  두 화면 크기·세 모드 전체 화면을 PNG 로 저장
  --pairs  대비 7:1 미만인 글자색·바탕색 조합을 같이 출력
결과: <출력 폴더>/check_results.json 과 표준 출력 요약.
"""
import json, sys, os
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8620/shared/gallery.html"
OUT = sys.argv[1]
SHOTS = "--shots" in sys.argv
os.makedirs(OUT, exist_ok=True)

JS = r"""
(mode) => {
  const R = {};
  const de = document.documentElement;
  R.scrollWidth = de.scrollWidth; R.clientWidth = de.clientWidth; R.pageHeight = de.scrollHeight;
  const vis = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return false;
      if (e !== el && parseFloat(cs.opacity) === 0) return false;
    }
    return true;
  };
  const srOnly = (el) => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.clipPath && cs.clipPath !== 'none' && cs.position === 'absolute') return true; } return false; };
  // ---- 글자 노드 수집
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const texts = [];
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (!n.nodeValue.trim()) continue;
    const p = n.parentElement;
    if (!p || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'OPTION'].includes(p.tagName)) continue;
    if (!vis(p) || srOnly(p)) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const rects = [...rg.getClientRects()].filter(r => r.width > 0.5 && r.height > 0.5);
    if (!rects.length) continue;
    texts.push({ n, p, rects, t: n.nodeValue.trim().slice(0, 24) });
  }
  R.textNodes = texts.length;
  // ---- 글자 크기
  const sizes = texts.map(x => parseFloat(getComputedStyle(x.p).fontSize));
  R.minFont = Math.min(...sizes);
  R.fontHist = {}; sizes.forEach(s => { const k = Math.round(s * 10) / 10; R.fontHist[k] = (R.fontHist[k] || 0) + 1; });
  // ---- 가로로 넘치는 요소
  R.overflowRight = [];
  document.querySelectorAll('body *').forEach(el => {
    if (!vis(el) || srOnly(el)) return;
    const r = el.getBoundingClientRect();
    if (r.right > de.clientWidth + 1 || r.left < -1) R.overflowRight.push((el.className || el.tagName) + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
  });
  // ---- 글자가 자기 상자(버튼·배지·칩 등) 밖으로 나감
  R.textOutOfBox = [];
  const boxSel = 'button, a.bm-btn, .bm-badge, .bm-chip, .bm-tab, .bm-photo__label, .bm-toast, .bm-notice, .bm-card, .bm-menu-card, .bm-store-card, .bm-pick-card, .bm-list-row, .bm-stat, .bm-code__slot, .bm-keypad__key, .bm-bottom-nav__item, .bm-role-btn, .bm-cat, .bm-sheet, .g-cell, td, th';
  texts.forEach(x => {
    const box = x.p.closest(boxSel); if (!box) return;
    const b = box.getBoundingClientRect();
    for (const r of x.rects) {
      const cy = (r.top + r.bottom) / 2;
      if (r.left < b.left - 1 || r.right > b.right + 1 || cy < b.top || cy > b.bottom) { R.textOutOfBox.push(x.t + ' @' + (box.className || box.tagName).toString().slice(0, 40)); break; }
    }
  });
  // ---- 잘린 글자(overflow hidden 인데 내용이 더 넓음)
  R.clipped = [];
  document.querySelectorAll('body *').forEach(el => {
    if (!vis(el) || srOnly(el)) return;
    const cs = getComputedStyle(el);
    if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && el.scrollWidth > el.clientWidth + 1 && el.textContent.trim() && !el.querySelector('img')) R.clipped.push((el.className || el.tagName) + ' ' + el.scrollWidth + '>' + el.clientWidth);
  });
  // ---- 글자 겹침: 서로 다른 글자 노드의 줄 상자가 겹치는지(위아래 20%씩은 글자가 없는 여백으로 보고 뺀다)
  const boxes = [];
  const clipBox = (el) => { for (let e = el, k = 0; e && e.nodeType === 1 && k < 4; e = e.parentElement, k++) { const cs = getComputedStyle(e); if (cs.overflowY === 'hidden' || cs.overflowX === 'hidden') return e.getBoundingClientRect(); } return null; };
  texts.forEach((x, i) => { const cb = clipBox(x.p); x.rects.forEach(r => { const h = r.height; let t = r.top + h * 0.2, bt = r.bottom - h * 0.2; if (cb && (t >= cb.bottom - 1 || bt <= cb.top + 1)) return; boxes.push({ i, l: r.left, r: r.right, t: t, b: bt }); }); });
  boxes.sort((a, b) => a.t - b.t);
  R.textOverlap = [];
  const seen = new Set();
  for (let a = 0; a < boxes.length; a++) {
    for (let b = a + 1; b < boxes.length && boxes[b].t < boxes[a].b; b++) {
      const A = boxes[a], B = boxes[b];
      if (A.i === B.i) continue;
      const w = Math.min(A.r, B.r) - Math.max(A.l, B.l), h = Math.min(A.b, B.b) - Math.max(A.t, B.t);
      if (w > 1.5 && h > 1.5) {
        const k = Math.min(A.i, B.i) + '-' + Math.max(A.i, B.i);
        if (!seen.has(k)) { seen.add(k); R.textOverlap.push(texts[A.i].t + ' × ' + texts[B.i].t); }
      }
    }
  }
  // ---- 대비
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const v = m[1].split(/[,\s/]+/).filter(Boolean).map(Number); return { r: v[0], g: v[1], b: v[2], a: v.length > 3 ? v[3] : 1 }; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const over = (top, bot) => ({ r: top.r * top.a + bot.r * (1 - top.a), g: top.g * top.a + bot.g * (1 - top.a), b: top.b * top.a + bot.b * (1 - top.a), a: 1 });
  const bgOf = (el) => {
    const stack = []; let manual = false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') manual = true;
      if (e.tagName === 'IMG') manual = true;
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) { stack.push(c); if (c.a >= 1) break; }
    }
    let base = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = stack.length - 1; i >= 0; i--) base = over(stack[i], base);
    return { c: base, manual, translucent: stack.some(c => c.a < 1) };
  };
  R.contrast = { n: 0, min: 99, below45: [], below7: 0, manual: 0, disabledBelow45: [] , minItem: ''};
  texts.forEach(x => {
    const cs = getComputedStyle(x.p);
    let fg = parse(cs.color); if (!fg) return;
    const bg = bgOf(x.p);
    if (x.p.closest('.bm-photo')) { // 사진 위 표시: 가장 불리한 흰 사진 위로 계산
      bg.manual = false;
    }
    if (bg.manual) { R.contrast.manual++; return; }
    let op = 1; for (let e = x.p; e && e.nodeType === 1; e = e.parentElement) op *= parseFloat(getComputedStyle(e).opacity);
    fg = over({ r: fg.r, g: fg.g, b: fg.b, a: fg.a * op }, bg.c);
    const L1 = lum(fg), L2 = lum(bg.c); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const disabled = !!x.p.closest('[disabled], [aria-disabled="true"]');
    R.contrast.n++;
    if (disabled) { if (ratio < 4.5) R.contrast.disabledBelow45.push(x.t + ' ' + ratio.toFixed(2)); return; }
    if (ratio < R.contrast.min) { R.contrast.min = ratio; R.contrast.minItem = x.t + ' fg=' + cs.color + ' bg=' + JSON.stringify(bg.c); }
    if (ratio < 4.5) R.contrast.below45.push(x.t + ' ' + ratio.toFixed(2));
    if (ratio < 7) { R.contrast.below7++; const k = cs.color + ' on rgb(' + [bg.c.r, bg.c.g, bg.c.b].map(Math.round).join(',') + ') ' + ratio.toFixed(2); R.contrast.pairs7 = R.contrast.pairs7 || {}; R.contrast.pairs7[k] = (R.contrast.pairs7[k] || 0) + 1; }
  });
  R.contrast.min = Math.round(R.contrast.min * 100) / 100;
  // ---- 누르는 요소 크기·간격
  const pressSel = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=checkbox], [role=radio], [role=tab], [tabindex]:not([tabindex="-1"]), [onclick]';
  const press = [...document.querySelectorAll(pressSel)].filter(el => { const r = el.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none'; });
  const need = mode === 'senior' ? 60 : (mode === 'child' ? 76 : 44);
  R.press = { n: press.length, need, small: [], minW: 999, minH: 999, hardFail: [] };
  press.forEach(el => {
    const r = el.getBoundingClientRect(); const name = (el.className || el.tagName).toString().slice(0, 36) + ' "' + (el.textContent || el.value || '').trim().slice(0, 10) + '"';
    if (el.classList.contains('bm-link')) return;  // 문장 속 링크는 예외
    R.press.minW = Math.min(R.press.minW, r.width); R.press.minH = Math.min(R.press.minH, r.height);
    const need2 = (mode === 'general' && (el.classList.contains('bm-chip') || (el.parentElement && el.parentElement.classList.contains('bm-segment')))) ? 40 : need;  // 일반 모드 칩·세그먼트는 40px(문서에 적은 예외)
    if (r.width < need2 - 0.5 || r.height < need2 - 0.5) R.press.small.push(name + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    if (r.width < 24 || r.height < 24) R.press.hardFail.push(name);
  });
  R.press.minW = Math.round(R.press.minW); R.press.minH = Math.round(R.press.minH);
  const gapNeed = mode === 'senior' ? 24 : (mode === 'child' ? 16 : 0);  // 일반 모드는 간격 기준 없음(각 요소가 40px 이상)
  R.gap = { need: gapNeed, bad: [], min: 999 };
  for (let a = 0; a < press.length; a++) for (let b = a + 1; b < press.length; b++) {
    const A = press[a], B = press[b];
    if (A.contains(B) || B.contains(A)) continue;
    if (A.classList.contains('bm-link') || B.classList.contains('bm-link')) continue;
    const ra = A.getBoundingClientRect(), rb = B.getBoundingClientRect();
    const dx = Math.max(0, Math.max(ra.left, rb.left) - Math.min(ra.right, rb.right));
    const dy = Math.max(0, Math.max(ra.top, rb.top) - Math.min(ra.bottom, rb.bottom));
    const d = (dx > 0 && dy > 0) ? Math.hypot(dx, dy) : Math.max(dx, dy);
    if (d < R.gap.min) R.gap.min = d;
    if (d < gapNeed - 0.5) R.gap.bad.push((A.textContent || '').trim().slice(0, 8) + ' ~ ' + (B.textContent || '').trim().slice(0, 8) + ' ' + d.toFixed(0));
  }
  R.gap.min = Math.round(R.gap.min);
  R.wordBreak = getComputedStyle(document.body).wordBreak;
  R.lang = de.lang;
  R.imgNoAlt = [...document.querySelectorAll('img')].filter(i => !i.hasAttribute('alt')).length;
  R.imgBroken = [...document.querySelectorAll('img')].filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src'));
  R.noName = press.filter(el => !((el.textContent || '').trim() || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.id && document.querySelector('label[for="' + el.id + '"]') || el.closest('label'))).map(el => (el.className || el.tagName).toString().slice(0, 30));
  return R;
}
"""

RUNS = []
for mode in ["general", "senior", "child"]:
    for (w, h) in [(390, 844), (1280, 800)]:
        RUNS.append(dict(name=f"gallery_{mode}_{w}", mode=mode, w=w, h=h, q=f"?mode={mode}", shot=True))
    RUNS.append(dict(name=f"gallery_{mode}_320", mode=mode, w=320, h=568, q=f"?mode={mode}", shot=False))
RUNS.append(dict(name="gallery_senior_390_xl", mode="senior", w=390, h=844, q="?mode=senior&fs=xl&bs=xl", shot=True))
RUNS.append(dict(name="gallery_senior_320_xl", mode="senior", w=320, h=568, q="?mode=senior&fs=xl&bs=xl", shot=False))
RUNS.append(dict(name="gallery_general_390_xl", mode="general", w=390, h=844, q="?mode=general&fs=xl&bs=xl", shot=False))
RUNS.append(dict(name="gallery_child_390_xl", mode="child", w=390, h=844, q="?mode=child&fs=xl&bs=xl", shot=False))
RUNS.append(dict(name="gallery_senior_360_rem200", mode="senior", w=360, h=640, q="?mode=senior", shot=False, css="html{font-size:200%}"))
RUNS.append(dict(name="gallery_general_390_rem200", mode="general", w=390, h=844, q="?mode=general", shot=False, css="html{font-size:200%}"))

results = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for run in RUNS:
        ctx = b.new_context(viewport={"width": run["w"], "height": run["h"]}, device_scale_factor=1, reduced_motion="reduce")
        pg = ctx.new_page()
        errs, bad = [], []
        pg.on("console", lambda m, errs=errs: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
        pg.on("response", lambda r, bad=bad: bad.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        pg.goto(BASE + run["q"], wait_until="networkidle")
        if run.get("css"):
            pg.add_style_tag(content=run["css"])
        pg.wait_for_function("document.querySelectorAll('#g-icons li').length > 10")
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(300)
        r = pg.evaluate(JS, run["mode"])
        r["consoleErrors"] = errs; r["badResponses"] = bad
        results[run["name"]] = r
        if SHOTS and run["shot"]:
            from PIL import Image
            import io
            H = r["pageHeight"]; W = run["w"]; step = 4000
            canvas = Image.new("RGB", (W, H), "white")
            for y in range(0, H, step):
                hh = min(step, H - y)
                png = pg.screenshot(full_page=True, clip={"x": 0, "y": y, "width": W, "height": hh})
                canvas.paste(Image.open(io.BytesIO(png)).convert("RGB"), (0, y))
            canvas.save(os.path.join(OUT, run["name"] + ".png"), optimize=True)
        ctx.close()
    b.close()

json.dump(results, open(os.path.join(OUT, "check_results.json"), "w"), ensure_ascii=False, indent=1)
for name, r in results.items():
    c = r["contrast"]
    print(f"== {name}: scroll {r['scrollWidth']}/{r['clientWidth']} h={r['pageHeight']} texts={r['textNodes']} minFont={r['minFont']}"
          f" | overflowRight={len(r['overflowRight'])} outOfBox={len(r['textOutOfBox'])} clipped={len(r['clipped'])} overlap={len(r['textOverlap'])}"
          f" | contrast n={c['n']} min={c['min']} <4.5={len(c['below45'])} <7={c['below7']} manual={c['manual']} disabled<4.5={len(c['disabledBelow45'])}"
          f" | press n={r['press']['n']} need={r['press']['need']} small={len(r['press']['small'])} min={r['press']['minW']}x{r['press']['minH']} hard={len(r['press']['hardFail'])}"
          f" | gap need={r['gap']['need']} bad={len(r['gap']['bad'])} min={r['gap']['min']}"
          f" | console={len(r['consoleErrors'])} http4xx={len(r['badResponses'])} imgBroken={len(r['imgBroken'])} noAlt={r['imgNoAlt']} noName={len(r['noName'])}")
    for k in ["overflowRight", "textOutOfBox", "clipped", "textOverlap"]:
        if r[k]: print("   ", k, r[k][:8])
    if c["below45"]: print("    below45", c["below45"][:10])
    if c["disabledBelow45"]: print("    disabledBelow45", c["disabledBelow45"][:6])
    if r["press"]["small"]: print("    small", r["press"]["small"][:12])
    if r["gap"]["bad"]: print("    gapBad", r["gap"]["bad"][:10])
    if r["consoleErrors"] or r["badResponses"]: print("    errs", r["consoleErrors"][:3], r["badResponses"][:3])
    if r["noName"]: print("    noName", r["noName"][:5])
    print("    minContrastItem:", c["minItem"])
    if "--pairs" in sys.argv: print("    <7 pairs:", json.dumps(c.get("pairs7", {}), ensure_ascii=False))
