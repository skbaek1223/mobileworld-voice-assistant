#!/usr/bin/env python3
"""밥마중 테스트 진입점 (v3): python3 product/tests/run_tests.py

- 표준 라이브러리만 사용한다. 서버를 띄우지 않는다.
- 동작 테스트: node 로 tests/logic_test.js(mock_api.js 함수 실제 호출)와
  tests/ui_test.js(common.js 를 가짜 DOM 에서 실제 실행)를 돌린다.
- 이 파일은 마크업·CSS 구조(값은 tokens.css 변수를 풀어서 계산)와 금지 요소 부재 검사(D)만 맡는다.
- 각 결과를 "AC-xx ok: ..." / "AC-V3-xx FAIL: ..." 한 줄로 출력하고, 실패가 있거나
  node 가 없으면 0이 아닌 코드로 끝난다 (AC-57).
- v3 에서 대체된 v2 기준(AC-3·7·8·40·41·44·45·51·61·64·65·80)은 검사하지 않고 AC-V3-xx 로 확인한다.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PRODUCT = os.path.dirname(HERE)
APP = os.path.join(PRODUCT, "app")
ROOT = os.path.dirname(PRODUCT)
NODE_TESTS = ["logic_test.js", "ui_test.js", "v4_test.js"]
SERVER_SYNC = "server_sync.js"   # v5 BE: 서버 모드 연결 (같은 출처 /api/ 만, 힌트 쿠키가 있을 때만)
AC_RE = r"AC-(?:V3-|V4-L?)?\d+"

results = []  # (ac, ok, name, detail)


def check(ac, name):
    def deco(fn):
        try:
            fn()
            results.append((ac, True, name, ""))
        except Exception as e:  # noqa: BLE001 — 실패 내용을 한 줄로 기록
            results.append((ac, False, name, f"{type(e).__name__}: {e}"))
        return fn
    return deco


def ac_key(ac):
    m = re.match(r"AC-(V3-|V4-L|V4-|V5-N|V5-BE)?(\d+)", ac)
    return ({None: 0, "V3-": 1, "V4-": 2, "V4-L": 3, "V5-N": 4, "V5-BE": 5}[m.group(1)], int(m.group(2)))


def read(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as f:
        return f.read()


def all_app_text(exts=(".html", ".js", ".css")):
    out = {}
    for dirpath, _, files in os.walk(APP):
        for fn in files:
            if fn.endswith(exts):
                p = os.path.join(dirpath, fn)
                out[os.path.relpath(p, APP)] = open(p, encoding="utf-8").read()
    return out


def sections(html):
    """{section id: (class 속성, 내부 HTML)}"""
    out = {}
    for attrs, body in re.findall(r"<section([^>]*)>(.*?)</section>", html, re.S):
        cls = re.search(r'class="([^"]*)"', attrs)
        if cls and "screen" in cls.group(1).split():
            out[re.search(r'id="([^"]+)"', attrs).group(1)] = (cls.group(1), body)
    return out


def css_rules(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decls = dict((p.strip(), v.strip()) for p, v in re.findall(r"([\w-]+)\s*:\s*([^;]+)", body))
        rules.append(([s.strip() for s in sel.split(",")], decls))
    return rules


INDEX, PARENT, CHILD, CSS = read("index.html"), read("parent.html"), read("child.html"), read("style.css")
TOKENS = read("assets/tokens.css")
TOKEN = dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+?)\s*;", re.sub(r"/\*.*?\*/", "", TOKENS, flags=re.S)))
RULES = css_rules(CSS)
PA, CH = sections(PARENT), sections(CHILD)


def resolve(val):
    """var(--x) 를 tokens.css 값으로 푼다."""
    for _ in range(5):
        m = re.search(r"var\(--([\w-]+)\)", val)
        if not m:
            break
        val = val.replace(m.group(0), TOKEN[m.group(1)])
    return val


def px(val):
    m = re.match(r"\s*([\d.]+)\s*(px|rem|em)?", resolve(val))
    if not m:
        return None
    return float(m.group(1)) * (16 if m.group(2) in ("rem", "em") else 1)


def prop_for(rules, selector, prop):
    return [d[prop] for sels, d in rules if selector in sels and prop in d]


def lum(hexcolor):
    h = hexcolor.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tag_with_testid(html, testid):
    m = re.search(r'<(\w+)([^>]*data-testid="%s"[^>]*)>' % re.escape(testid), html)
    return (m.group(1), m.group(2)) if m else (None, None)


def visible_text(html):
    """HTML 에서 화면에 보이는 글자만 (script·style·속성 제외)."""
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    return [t.strip() for t in re.split(r"<[^>]+>", body) if t.strip()]


# ---------------------------------------------------------------- 1. 구조
@check("AC-1", "필수 파일 존재 + index.html 의 글자 링크 2개 (어르신/보호자)")
def _():
    for f in ["index.html", "parent.html", "child.html", "style.css", "mock_api.js", "common.js", "parent.js", "child.js",
              "data/menus.json", "data/sample_settings.json", "assets/tokens.css"]:
        assert os.path.isfile(os.path.join(APP, f)), f"{f} 없음"
    for target, label in (("parent.html", "어르신 화면 열기"), ("child.html", "보호자 화면 열기")):
        m = re.search(r'<a[^>]*href="%s"[^>]*>([^<]+)</a>' % re.escape(target), INDEX)
        assert m and m.group(1).strip() == label, f"{target} 링크/라벨"


@check("AC-4", "file:// 동작: fetch 없음, 세 HTML 이 상대 경로 script 로 mock_api.js·common.js 를 먼저 불러옴")
def _():
    for name, text in all_app_text((".html", ".js")).items():
        if name == SERVER_SYNC:
            continue  # v5 BE: 서버 모드 연결 파일만 예외 (아래 AC-V5-BE01 이 같은 출처 /api/ 만 부르는지 확인)
        assert "fetch(" not in text, name
    for html, page in ((PARENT, "parent.js"), (CHILD, "child.js")):
        srcs = re.findall(r'<script src="([^"]+)"></script>', html)
        # v4: 어댑터 3개 → mock_api.js (head, 로그인 보호를 위해 동기) → (v5) server_sync.js → common.js → 화면 JS
        assert srcs == ["adapters/pa.js", "adapters/pb.js", "adapters/pc.js", "mock_api.js", SERVER_SYNC, "common.js", page], srcs


# ---------------------------------------------------------------- 2. 부모 흐름 (마크업)
@check("AC-11", "단계 시각 10/20/30 숫자는 앱 JS 에서 STATUS_TIMES_SEC 한 줄에만 있다 (보조 검사, 동작은 node AC-11)")
def _():
    hits = []
    for name, text in all_app_text((".js",)).items():
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"(?<![\w.])(10|20|30)\s*(\*\s*1000|초|sec)", line, re.I) and "const STATUS_TIMES_SEC = [0, 10, 20, 30];" not in line:
                hits.append(f"{name}:{i}")
    assert not hits, hits


@check("AC-12", "PA-3 에 취소 확인 질문 자리, confirm()/alert()/모달 없음")
def _():
    assert "주문을 취소할까요?" in PA["pa-3"][1]
    assert "<dialog" not in PARENT and "modal" not in PARENT.lower()
    for name, text in all_app_text((".js",)).items():
        assert not re.search(r"(?<![\w.])(confirm|alert|prompt)\s*\(", text), name


@check("AC-13", "PA-3 에 조리중 이후 취소 불가 문구")
def _():
    assert "이미 만들고 있어서 취소할 수 없어요. 자녀분께 연락해 주세요" in PA["pa-3"][1]


@check("AC-16", "도착 알림 문구, 글자 32px(본문보다 큼), 자동 숨김 타이머 없음")
def _():
    assert "음식이 도착했어요. 문 앞을 확인해 주세요" in PA["pa-3"][1]
    assert px(prop_for(RULES, ".arrival-banner", "font-size")[0]) == 32
    assert px(prop_for(RULES, ".arrival-banner", "font-size")[0]) > px(prop_for(RULES, "body", "font-size")[0])
    for name in ("parent.js", "child.js", "common.js"):
        assert "setTimeout" not in read(name), name


# ---------------------------------------------------------------- 3. 보호자 화면 (마크업)
@check("AC-20", "CH-1 에 error-address / error-payment 자리")
def _():
    body = CH["ch-1"][1]
    assert 'data-testid="error-address"' in body and 'data-testid="error-payment"' in body


@check("AC-21", "카드번호·유효기간·CVC 칸, autocomplete=cc-* 없음, 결제는 연습용 카드 토글(저장값 가상 카드 A/B)")
def _():
    low = CHILD.lower()
    for bad in ("카드번호", "유효기간", "cvc", "cvv", 'autocomplete="cc-', "card-number", "cardnumber"):
        assert bad not in low, bad
    inputs = re.findall(r"<input[^>]*>", CHILD)
    assert len(inputs) == 2 and all('type="text"' in i for i in inputs), inputs
    opt = re.search(r'data-testid="opt-payment"[^>]*>(.*?)</div>', CHILD, re.S).group(1)
    assert re.findall(r'data-value="([^"]+)"', opt) == ["가상 카드 A", "가상 카드 B"]
    assert re.findall(r'data-value="[^"]+">([^<]+)<', opt) == ["등록한 첫째 카드", "등록한 둘째 카드"]  # T50 D-05 쉬운 말
    opt = re.search(r'data-testid="opt-guardian-title"[^>]*>(.*?)</div>', CHILD, re.S).group(1)
    assert re.findall(r'data-value="([^"]+)"', opt) == ["자녀분", "따님", "아드님", "보호자"]  # T50 D-03 중립 호칭 추가


@check("AC-23", "CH-2 에 그림 자리·order-status·status-desc·주문자·타임라인·배너, 1초 간격 갱신")
def _():
    body = CH["ch-2"][1]
    for tid in ("ch2-order", "order-status", "status-desc", "ordered-by", "status-steps", "status-banner"):
        assert f'data-testid="{tid}"' in body, tid
    assert 'id="ch2-pic"' in body
    assert re.search(r"setInterval\(\w+, 1000\)", read("child.js"))


@check("AC-24", "CH-2 에 '아직 주문이 없어요' 문구")
def _():
    assert "아직 주문이 없어요" in CH["ch-2"][1]


# ---------------------------------------------------------------- 4. 메뉴 데이터
@check("AC-36", "menus.json: 8개 이상, 필수 필드, 태그 4종만, available:false·새우 메뉴 포함, id 고유")
def _():
    menus = json.loads(read("data/menus.json"))
    assert len(menus) >= 8
    tags = {"저염", "당뇨식", "부드러운음식", "고단백"}
    for m in menus:
        for k in ("id", "name", "price", "category", "nutritionTags", "allergens", "available"):
            assert k in m, (m.get("id"), k)
        assert set(m["nutritionTags"]) <= tags, m["id"]
    assert len({m["id"] for m in menus}) == len(menus)
    assert any(not m["available"] for m in menus)
    assert any("새우" in m["allergens"] for m in menus)
    s = json.loads(read("data/sample_settings.json"))
    assert s["address"] and s["payment"] == "가상 카드 A"


@check("AC-37", "건강 효과 주장 문구 없음")
def _():
    for name, text in all_app_text((".html", ".js", ".css", ".json")).items():
        for bad in ("혈압에 좋", "치료", "예방", "건강에 좋", "낫게", "효능", "효과가"):
            assert bad not in text, f"{name}: {bad}"


# ---------------------------------------------------------------- 5. 고령자 UI (CSS·마크업)
@check("AC-39", "button/.btn/.choice/.option/input min-height 60px 이상, 카드 120·다른 메뉴 카드 168, 체크박스·라디오 없음")
def _():
    for sel in ("button", ".btn", ".choice", ".option", 'input[type="text"]', ".topbar .btn"):
        vals = prop_for(RULES, sel, "min-height")
        assert vals and all(px(v) >= 60 for v in vals), (sel, vals)
    assert px(prop_for(RULES, ".menu-card", "min-height")[0]) >= 120
    assert px(prop_for(RULES, ".menu-card-tall", "min-height")[0]) >= 168
    assert px(prop_for(RULES, ".topbar .btn", "min-width")[0]) >= 120
    for sels, d in RULES:
        for prop in ("min-height", "height"):
            if prop in d and px(d[prop]) is not None and any(re.search(r"button|btn|choice|option|input|card|tile", s) for s in sels):
                assert px(d[prop]) >= 60, (sels, prop, d[prop])
    for html in (PARENT, CHILD, INDEX):
        assert not re.search(r'type="(checkbox|radio)"', html)


@check("AC-42", "색은 tokens.css 변수만, 같은 규칙의 글자/배경 4.5:1 이상, 테두리 3:1 이상")
def _():
    var = {k: v for k, v in TOKEN.items() if re.fullmatch(r"#[0-9A-Fa-f]{6}", v)}
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b|rgba?\(|hsla?\(", css), "style.css 에 직접 쓴 색"
    for name, text in all_app_text((".html", ".js")).items():
        # v4 L: <meta name="theme-color"> 는 HTML 이 색 값을 직접 가져야 한다(브라우저 상태 표시줄) → 그 한 줄만 제외
        text = re.sub(r'<meta name="theme-color" content="#[0-9A-Fa-f]{6}">', "", text)
        assert not re.search(r"#[0-9A-Fa-f]{6}\b", text), f"{name}: 색 하드코딩"
    pairs = 0
    for sels, d in RULES:
        if "color" in d and "background" in d:
            fg = re.search(r"var\(--([\w-]+)\)", d["color"]).group(1)
            bg = re.search(r"var\(--([\w-]+)\)", d["background"]).group(1)
            r = contrast(var[fg], var[bg])
            assert r >= 4.5, (sels, fg, bg, round(r, 2))
            pairs += 1
    assert pairs >= 15, pairs
    for fg, bg in (("nb-line", "nb-bg"), ("nb-line", "nb-surface"), ("nb-banner-line", "nb-banner-bg"),
                   ("nb-st-todo", "nb-bg"), ("nb-focus", "nb-bg"), ("nb-danger", "nb-white")):
        assert contrast(var[fg], var[bg]) >= 3.0, (fg, bg)
    assert any("outline" in d and "4px" in d["outline"] for sels, d in RULES if "button:focus-visible" in sels)


@check("AC-43", "각 section 의 정적 주 버튼(btn-primary) 1개 이하")
def _():
    for sid, (_, body) in list(PA.items()) + list(CH.items()):
        assert len(re.findall(r'class="[^"]*\bbtn-primary\b', body)) <= 1, sid


@check("AC-46", "모든 <button> 에 글자, 모든 <img> 에 비어 있지 않은 alt, JS 그림도 alt 지정, 이모지 없음")
def _():
    for html in (PARENT, CHILD, INDEX):
        for b in re.findall(r"<button[^>]*>(.*?)</button>", html, re.S):
            assert re.sub(r"<[^>]+>", "", b).strip(), b
        for img in re.findall(r"<img[^>]*>", html):
            assert re.search(r'alt="[^"]+"', img), img
    assert re.search(r"img\.alt = alt", read("common.js"))
    emoji = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    for name, text in all_app_text().items():
        assert not emoji.search(text), name


@check("AC-47", "PA-2·PA-M 의 '뒤로'는 상단 막대의 60px 이상 글자 버튼, PA-3 [주문 취소하기]는 큰 버튼(btn-big)")
def _():
    tag, attrs = tag_with_testid(PARENT, "btn-nav-back")
    assert tag == "button" and re.search(r'data-testid="btn-nav-back"[^>]*>뒤로</button>', PARENT)
    assert re.search(r'const BACK_SCREENS = \["pa-m", "pa-2"\]', read("parent.js"))
    assert 'U.el("button", "btn btn-big choice "' in read("parent.js")


@check("AC-48", "pa-1·m·2·3 각각에 '자녀분께 알림이 가요'가 하나씩, 숨김 없음")
def _():
    assert list(PA) == ["pa-1", "pa-m", "pa-2", "pa-3"]
    for sid, (_, body) in PA.items():
        m = re.findall(r"<p([^>]*)>자녀분께 알림이 가요</p>", body)
        assert len(m) == 1, sid
        assert "hidden" not in m[0] and 'data-testid="child-notice"' in m[0], sid
    assert "child-notice" not in read("parent.js")


@check("AC-49", "탭만 사용: touchmove/dblclick/contextmenu/draggable 없음")
def _():
    for name, text in all_app_text().items():
        for bad in ("touchmove", "touchstart", "dblclick", "contextmenu", "draggable", "dragstart", "swipe", "longpress"):
            assert bad not in text.lower(), f"{name}: {bad}"


# ---------------------------------------------------------------- 6. 범위·기술
@check("AC-52", "package.json·node_modules·빌드 설정 없음, run_tests.py 는 표준 라이브러리만, 앱 JS 에 require/import 없음")
def _():
    banned = {"package.json", "package-lock.json", "node_modules", "webpack.config.js", "vite.config.js", "tsconfig.json", "dist"}
    for dirpath, dirs, files in os.walk(PRODUCT):
        assert not (banned & (set(dirs) | set(files))), dirpath
    tree = ast.parse(open(__file__, encoding="utf-8").read())
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add(node.module.split(".")[0])
    assert mods <= set(sys.stdlib_module_names), mods - set(sys.stdlib_module_names)
    for name, text in all_app_text((".js",)).items():
        assert "require(" not in text and not re.search(r"^\s*import ", text, re.M), name


@check("AC-53", "외부 네트워크 없음 (http(s)://, //cdn, fetch, XHR, WebSocket, sendBeacon), 그림은 assets/ 상대 경로")
def _():
    for name, text in all_app_text().items():
        # v4 H: 내장 데이터 블록의 출처 URL 은 화면에 글자로만 보이는 값이다(요청하지 않음) → 그 블록만 제외
        text = re.sub(r"/\* @@DATA-BEGIN \*/.*?/\* @@DATA-END \*/", "", text, flags=re.S)
        for bad in ("http://", "https://", "//cdn", "fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource"):
            if bad == "fetch(" and name == SERVER_SYNC:
                continue  # v5 BE 예외: 같은 출처 /api/ 만 (AC-V5-BE01)
            assert bad not in text, f"{name}: {bad}"
        assert not re.search(r'(src|href)="//', text), name
    for html in (PARENT, CHILD):
        for src in re.findall(r'<img[^>]*src="([^"]+)"', html):
            assert src.startswith("assets/"), src


@check("AC-54", "결제 PG·SDK 이름 없음")
def _():
    for name, text in all_app_text().items():
        for bad in ("iamport", "portone", "toss", "kakaopay", "naverpay", "paymentrequest", "stripe", "paypal", "inicis"):
            assert bad not in text.lower(), f"{name}: {bad}"


@check("AC-55", "런타임 LLM 호출 문자열 없음")
def _():
    for name, text in all_app_text((".html", ".js", ".css", ".json")).items():
        for bad in ("openai", "anthropic", "claude", "gpt", "gemini", "/v1/chat", "/v1/messages", "llm"):
            assert bad not in text.lower(), f"{name}: {bad}"


@check("AC-56", "검색창·장바구니·수량 없음, 카테고리를 고르는 단계·탭 없음 (로그인·회원가입은 헌장 v4-4 L 로 추가됨)")
def _():
    for name, text in all_app_text((".html", ".js")).items():
        for bad in ('type="search"', "장바구니", "수량", 'type="number"',
                    "category-tile", "category-grid", 'role="tab'):
            assert bad not in text, f"{name}: {bad}"


@check("AC-58", "화면 JS 는 저장 키를 직접 쓰지 않음 (mock_api.js 의 neulbab_ 만)")
def _():
    assert 'const KEY_PREFIX = "neulbab_";' in read("mock_api.js")
    for name in ("parent.js", "child.js", "common.js"):
        text = read(name)
        assert "localStorage" not in text and "neulbab_" not in text and "neulbap_" not in text, name


# ---------------------------------------------------------------- 7. v2 R1~R4 (마크업·CSS)
@check("AC-59", "parent·child 에 home-button 1개: section 밖 상단 막대, <a href=index.html>, 숨김 없음, 60px 이상 / index 에는 없음")
def _():
    for html in (PARENT, CHILD):
        assert html.count('data-testid="home-button"') == 1
        top = re.search(r'<header class="topbar">(.*?)</header>', html, re.S)
        assert top and html.index("<header") < html.index("<section"), "상단 막대가 section 앞"
        tag, attrs = tag_with_testid(top.group(1), "home-button")
        assert tag == "a" and 'href="index.html"' in attrs and "hidden" not in attrs, attrs
        assert re.search(r'<a [^>]*data-testid="home-button"[^>]*>처음으로</a>', html)
    assert "home-button" not in INDEX
    for name in ("parent.js", "child.js", "common.js"):
        assert "home-button" not in read(name), f"{name} 이 처음으로 버튼을 건드림"


@check("AC-62", "'처음으로'·'메인'·'홈' 글자 버튼은 home-button 하나뿐 (v1 btn-home 폐기)")
def _():
    for html in (PARENT, CHILD):
        labels = re.findall(r"<(?:button|a)\b[^>]*>([^<]*)</(?:button|a)>", html)
        hits = [x for x in labels if re.search(r"처음으로|메인|홈", x)]
        assert hits == ["처음으로"], hits
    for name in ("mock_api.js", "parent.js", "child.js", "common.js"):
        text = read(name)
        assert "처음으로" not in text and "btn-home" not in text, name


@check("AC-63", "PA-1: 제목 '오늘 뭐 드실래요?', 카드 목록 자리, more-menus '다른 메뉴 보기'(choice 아님), child-notice")
def _():
    body = PA["pa-1"][1]
    assert re.search(r'data-testid="pa1-title">오늘 뭐 드실래요\?<', body)
    assert 'id="pa1-cards"' in body
    tag, attrs = tag_with_testid(body, "more-menus")
    assert tag == "button" and re.search(r'data-testid="more-menus">다른 메뉴 보기</button>', body)
    assert not re.search(r'class="[^"]*\bchoice\b', attrs)


@check("AC-66", "카드 메뉴명 28px(다른 메뉴 카드 26px), 가격 24px")
def _():
    assert px(prop_for(RULES, ".menu-name", "font-size")[0]) == 28
    assert px(prop_for(RULES, ".menu-card-tall .menu-name", "font-size")[0]) == 26
    assert px(prop_for(RULES, ".menu-price", "font-size")[0]) == 24


@check("AC-67", "참조한 그림 파일(assets/*.svg)이 전부 있고, 실제 배달 서비스 이름이 없다")
def _():
    refs = set()
    for name, text in all_app_text((".html", ".js")).items():
        refs |= set(re.findall(r'assets/(?:menus|categories|status)/[\w-]+\.svg', text))
    assert len(refs) >= 5, refs
    for r in refs:
        assert os.path.isfile(os.path.join(APP, r)), r
    for name, text in all_app_text((".html", ".js", ".css", ".svg")).items():
        for bad in ("배달의민족", "배민", "요기요", "쿠팡이츠", "baemin", "yogiyo", "coupang"):
            assert bad not in text.lower(), f"{name}: {bad}"


@check("AC-68", "parent.js·child.js 가 Date.now() 로 계산, setInterval 1초 + storage 이벤트로 다시 그림")
def _():
    for name in ("parent.js", "child.js"):
        js = read(name)
        assert "Date.now()" in js and re.search(r"setInterval\(\w+, 1000\)", js), name
        assert 'addEventListener("storage"' in js, name


@check("AC-69", "CH-2 상태 배너: 상단 막대 바로 아래(첫 요소), role=status, 32px")
def _():
    body = CH["ch-2"][1].strip()
    assert re.match(r'<div class="status-banner"[^>]*data-testid="status-banner"[^>]*role="status"', body)
    assert px(prop_for(RULES, ".status-banner", "font-size")[0]) == 32


@check("AC-71", "PA-3·CH-2 타임라인 4칸: data-step 4종, 칸마다 그림(assets/status) + 글자 + '끝/지금' 자리")
def _():
    for body in (PA["pa-3"][1], CH["ch-2"][1]):
        steps = re.findall(r'<li[^>]*data-step="(\w+)"[^>]*><img[^>]*src="assets/status/(\w+)\.svg"[^>]*>'
                           r'<span class="step-label">([^<]+)</span><span class="step-mark"', body)
        assert steps == [("received", "received", "접수"), ("cooking", "cooking", "조리중"),
                         ("delivering", "delivering", "배달중"), ("arrived", "arrived", "도착")], steps


@check("AC-75", "PA-3 대리 주문 알림: 맨 위, data-testid=proxy-order-notice, 글자 24px 이상(설계 32px)")
def _():
    body = PA["pa-3"][1].strip()
    assert re.match(r'<div class="proxy-notice"[^>]*data-testid="proxy-order-notice"', body)
    assert px(prop_for(RULES, ".proxy-notice", "font-size")[0]) >= 24


@check("AC-76", "PA-3·CH-2 에 ordered-by (data-ordered-by 속성)")
def _():
    for body in (PA["pa-3"][1], CH["ch-2"][1]):
        assert re.search(r'data-testid="ordered-by" data-ordered-by=""', body)
    assert "dataset.orderedBy" in read("parent.js") and "dataset.orderedBy" in read("child.js")


# ---------------------------------------------------------------- ui_lint (AC-38)
@check("AC-38", "scripts/ui_lint.py 판정 PASS, 문제 0개")
def _():
    out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "ui_lint.py")],
                         capture_output=True, text=True, timeout=60).stdout
    assert out.splitlines() and out.splitlines()[0].strip() == "판정: PASS", out
    assert "문제 0개" in out, out


# ================================================================ v3 U1~U9 (acceptance.md 9절)
@check("AC-V3-01", "parent.html section = pa-1·pa-m·pa-2·pa-3, pa-m 만 'screen more-menus', category-tile·pa-g·pa-c 없음, choice 한도")
def _():
    assert list(PA) == ["pa-1", "pa-m", "pa-2", "pa-3"], list(PA)
    # v4: CH-5(영양 정보), v4 L: CH-H(주문 내역)·CH-N(알림)·CH-MY(내 정보) 추가
    assert list(CH) == ["ch-1", "ch-2", "ch-3", "ch-4", "ch-5", "ch-h", "ch-n", "ch-my"], list(CH)
    assert PA["pa-m"][0].split() == ["screen", "more-menus"]
    more = [sid for sid, (cls, _) in list(PA.items()) + list(CH.items()) if "more-menus" in cls.split()]
    assert more == ["pa-m"], more
    assert 'id="pam-cards"' in PA["pa-m"][1]
    for name, text in all_app_text((".html", ".js")).items():
        for bad in ("category-tile", "category-grid", '"pa-g"', '"pa-c"', 'id="pa-g"', 'id="pa-c"'):
            assert bad not in text, f"{name}: {bad}"
    for sid, (cls, body) in list(PA.items()) + list(CH.items()):
        n = len(re.findall(r'class="[^"]*\bchoice\b', body))
        assert n <= (6 if "more-menus" in cls.split() else 3), (sid, n)
    js = read("parent.js")
    assert 'A.pamView(' in js and 'choose(id, "pa-m")' in js


@check("AC-V3-05", "같은 일을 하는 버튼은 하나: btn-back·guardian-btn-back·btn-ch1-back 없음, section 안 같은 글자 버튼 없음")
def _():
    for name, text in all_app_text((".html", ".js")).items():
        for bad in ('"btn-back"', "guardian-btn-back", "btn-ch1-back", "다시 고르기</button>", "저장하지 않고 돌아가기"):
            assert bad not in text, f"{name}: {bad}"
    for sid, (_, body) in list(PA.items()) + list(CH.items()):
        # 설정 토글(class option)은 다른 질문의 답이라 글자가 같아도 같은 일이 아니다 → 행동 버튼만 본다
        labels = [re.sub(r"<[^>]+>", "", b).strip()
                  for attrs, b in re.findall(r"<button([^>]*)>(.*?)</button>", body, re.S) if 'class="option"' not in attrs]
        dup = {x for x in labels if labels.count(x) > 1}
        assert not dup, (sid, dup)
    for html in (PARENT, CHILD):
        assert html.count('data-testid="btn-nav-back"') == 1
        assert re.search(r'<header class="topbar">.*data-testid="btn-nav-back".*</header>', html, re.S)


@check("AC-V3-06", "'뒤로'는 pa-m·pa-2·ch-3·ch-4·(설정 있을 때) ch-1 에서만 보이도록 화면 JS 가 정함")
def _():
    assert re.search(r'const BACK_SCREENS = \["pa-m", "pa-2"\];', read("parent.js"))
    cj = read("child.js")
    assert re.search(r'const BACK_SCREENS = \["ch-3", "ch-4", "ch-5"\];', cj)   # v4: CH-5 영양 정보
    assert 'id === "ch-1" && !!A.loadSettings()' in cj


@check("AC-V3-07", "(보조) 화면이 참조하는 SVG 가 모두 있고, 파일마다 그라디언트 1개 이상, <image·http·이모지 없음")
def _():
    emoji = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    files = [os.path.join("assets", "menus", f) for f in os.listdir(os.path.join(APP, "assets", "menus"))]
    files += [os.path.join("assets", "status", f) for f in os.listdir(os.path.join(APP, "assets", "status"))]
    assert len(files) >= 16, len(files)   # v4: designer 가 m13 그림을 미리 그려 둠 (메뉴 보강 대기)
    for f in files:
        text = read(f)
        assert re.search(r"<(linearGradient|radialGradient)", text), f
        assert "<image" not in text and "http" not in text.replace("http://www.w3.org", "") and not emoji.search(text), f


@check("AC-V3-08", "그림이 든 타임라인 칸·알림·확인 화면에 보이는 글자가 함께 있다 (그림만 있는 요소 없음)")
def _():
    for body in (PA["pa-3"][1], CH["ch-2"][1]):
        for li in re.findall(r"<li[^>]*>(.*?)</li>", body, re.S):
            assert re.search(r'<span class="step-label">[^<]+</span>', li), li
    assert 'id="proxy-text"' in PA["pa-3"][1] and 'id="banner-text"' in CH["ch-2"][1]
    assert 'data-testid="pa2-menu"' in PA["pa-2"][1] and 'data-testid="ch4-menu"' in CH["ch-4"][1]


@check("AC-V3-10", "버튼·카드를 담는 컨테이너(.actions·.card-list·.card-grid·.options·.links·.topbar·.steps) 간격 24px 이상, 토큰 24px")
def _():
    for sel in (".actions", ".card-list", ".card-grid", ".options", ".links", ".topbar", ".steps"):
        vals = prop_for(RULES, sel, "gap")
        assert vals and all(px(v) >= 24 for v in vals), (sel, vals)
    assert px("var(--nb-gap-touch)") >= 24 and px("var(--nb-gap-card)") >= 24
    for sid, (_, body) in PA.items():  # 부모 화면 정적 버튼은 모두 .actions 안
        loose = re.sub(r'<div class="actions"[^>]*>.*?</div>', "", body, flags=re.S)
        assert "<button" not in loose, f"{sid}: 간격 컨테이너 밖 버튼"
    assert prop_for(RULES, ".card-grid", "grid-template-columns") == ["1fr 1fr"]


@check("AC-V3-11", "모든 font-size 22px 이상(변수 풀어서), body 22px 이상, 인라인 스타일 없음")
def _():
    n = 0
    for sels, d in RULES:
        if "font-size" in d:
            n += 1
            assert px(d["font-size"]) >= 22, (sels, d["font-size"])
    assert n >= 20, n
    assert px(prop_for(RULES, "body", "font-size")[0]) >= 22
    for k, v in TOKEN.items():
        if k.startswith("nb-fs-"):
            assert px(v) >= 22, (k, v)
    for name, text in all_app_text((".html", ".js")).items():
        assert "style=" not in text and ".style." not in text, f"{name}: 인라인 스타일"


@check("AC-V3-12", "핵심 문구 26px 이상: 메뉴명·확인 메뉴·지금 상태·배너·대리 주문 알림·도착 알림·버튼·제목")
def _():
    for sel in (".menu-name", ".menu-card-tall .menu-name", ".confirm-menu", ".status", ".status-banner",
                ".proxy-notice", ".arrival-banner", "button", "h1"):
        vals = prop_for(RULES, sel, "font-size")
        assert vals and all(px(v) >= 26 for v in vals), (sel, vals)
    assert 'class="confirm-menu" id="pa2-menu"' in PA["pa-2"][1]


@check("AC-V3-13", "tokens 글자색/배경 조합 4.5:1 이상(필수) — 본문 조합 7:1 이상(목표)")
def _():
    c = lambda a, b: contrast(TOKEN[a], TOKEN[b])
    body_pairs = [("nb-text", "nb-bg"), ("nb-text", "nb-surface"), ("nb-text", "nb-white"), ("nb-text", "nb-notice-bg"),
                  ("nb-text", "nb-banner-bg"), ("nb-text-sub", "nb-bg"), ("nb-text-sub", "nb-surface"),
                  ("nb-on-primary", "nb-primary"), ("nb-primary-text", "nb-bg"), ("nb-primary-text", "nb-surface"),
                  ("nb-danger", "nb-white"), ("nb-st-todo", "nb-bg")]
    for st in ("nb-st-received", "nb-st-cooking", "nb-st-delivering", "nb-st-arrived"):
        body_pairs += [("nb-on-primary", st), (st, "nb-bg")]
    for a, b in body_pairs:
        assert c(a, b) >= 7.0, (a, b, round(c(a, b), 2))


@check("AC-V3-14", "body word-break 가 keep-all (tokens 변수), overflow-wrap break-word")
def _():
    assert resolve(prop_for(RULES, "body", "word-break")[0]) == "keep-all"
    assert prop_for(RULES, "body", "overflow-wrap") == ["break-word"]


@check("AC-V3-15", "쉬운 말: 세 HTML 의 보이는 글자에 시연·가상 카드·가상 주소·(선택함)·' · '·' — '·[ ]·! 없음, 연습용 고지 문구")
def _():
    banned = ["시연", "가상 카드", "가상 주소", "(선택함)", " · ", " — ", "·", "[", "]", "!"]
    for name, html in (("index.html", INDEX), ("parent.html", PARENT), ("child.html", CHILD)):
        texts = visible_text(html)
        for t in texts:
            # v4 H: "의사·영양사 상담을 대신하지 않아요"는 헌장 v4-2 가 정한 문구 그대로 → 그 낱말만 제외
            t = t.replace("의사·영양사", "의사 영양사")
            for b in banned:
                assert b not in t, f"{name}: '{b}' in '{t}'"
        body = html[re.search(r"<body[^>]*>", html).start():]
        first = re.search(r"<p[^>]*>([^<]+)</p>", body)
        assert first and first.group(1) == "연습용 화면이에요. 진짜 주문이나 결제는 되지 않아요", first and first.group(1)
        assert 'data-testid="demo-notice"' in first.group(0)
    for name in ("parent.js", "child.js", "common.js"):
        for lit in re.findall(r'"([^"\n]*)"', read(name)):
            for b in ("시연", "가상 카드", "가상 주소", "(선택함)", " · ", " — ", "[저장하기]", "[주문하기]"):
                assert b not in lit, f"{name}: '{b}' in '{lit}'"
    assert "(골랐어요)" in CHILD and "처음 상태로 되돌리기" in CHILD


# ================================================================ v4 H·P·AB·L (acceptance.md 11절·v4-L, 정적 확인)
LOGIN, SIGNUP = read("login.html"), read("signup.html")
ALL_HTML = {"index.html": INDEX, "parent.html": PARENT, "child.html": CHILD, "login.html": LOGIN,
            "signup.html": SIGNUP, "split.html": read("split.html")}


@check("AC-V4-07", "CH-1 opt-health 토글 = health_rules 조건 수·순서·label, data-condition-id, 여러 개 고름(single 아님)")
def _():
    rules = json.load(open(os.path.join(APP, "data", "health_rules.json"), encoding="utf-8"))["conditions"]
    body = CH["ch-1"][1]
    got = re.findall(r'data-testid="opt-health" data-condition-id="([\w-]+)"[^>]*>([^<]+)<', body)
    assert got == [(c["id"], c["label"]) for c in rules], got
    grp = re.search(r'<div class="([^"]*)" data-group="healthConditions"([^>]*)>', body)
    assert grp and "data-single" not in grp.group(2)


@check("AC-V4-10", "'의사·영양사 상담을 대신하지 않아요'가 CH-1·CH-4·CH-5 에 숨김 없이 있다")
def _():
    for sid in ("ch-1", "ch-4", "ch-5"):
        m = re.search(r'<p([^>]*data-testid="health-disclaimer"[^>]*)>([^<]*)</p>', CH[sid][1])
        assert m and "의사·영양사 상담을 대신하지 않아요" in m.group(2) and "hidden" not in m.group(1), sid


@check("AC-V4-18", "CH-1 opt-platform 토글 3개(platforms.json 순서·label), 하나만 고름, 배지 그림 + 글자")
def _():
    plats = json.load(open(os.path.join(APP, "data", "platforms.json"), encoding="utf-8"))["platforms"]
    body = CH["ch-1"][1]
    got = re.findall(r'data-testid="opt-platform" data-platform-id="(\w+)"[^>]*><img[^>]*>([^<]+)<', body)
    assert got == [(p["id"], p["label"]) for p in plats], got
    assert re.search(r'data-group="platform" data-single="true"', body)


@check("AC-V4-20", "어르신 화면(parent.html·parent.js)에 order-platform·주문번호·플랫폼 이름·영양 수치 없음, 탭·로그아웃 없음 (L12)")
def _():
    for text in (PARENT, read("parent.js")):
        for bad in ("order-platform", "platformOrderId", "주문번호", "배달앱", "nutritionRows", "kcal",
                    "tabbar", "logout", "로그아웃", "아이디"):
            assert bad not in text, bad


@check("AC-V4-22", "index: link-parent·link-child 다음 link-variant-a(?variant=a)·b(?variant=b), 지금 화면 표시")
def _():
    order = re.findall(r'data-testid="(link-[\w-]+)"', INDEX)
    assert order == ["link-parent", "link-child", "link-split", "link-variant-a", "link-variant-b"], order
    assert 'href="index.html?variant=a"' in INDEX and 'href="index.html?variant=b"' in INDEX
    assert "(지금 보는 화면)" in INDEX


@check("AC-V4-L03", "모든 화면이 <head> 에서 mock_api.js 를 부르고 runGuard 를 동기 실행 (setTimeout 안 이동 없음)")
def _():
    for name, page in (("index.html", "index"), ("parent.html", "parent"), ("child.html", "child"),
                       ("login.html", "login"), ("signup.html", "signup"), ("split.html", "split")):
        head = ALL_HTML[name].split("</head>")[0]
        assert '<script src="mock_api.js"></script>' in head, name
        assert '<script>NeulbapAPI.runGuard("%s");</script>' % page in head, name
    src = read("mock_api.js")
    fn = src[src.index("function runGuard"):src.index("function whenText")]
    assert "setTimeout" not in fn and "location.replace(target)" in fn


@check("AC-V4-L07", "login.html: login-screen 안에 LG-0(역할 버튼 2 + 회원가입), LG-G(아이디·비밀번호·로그인·오류), LG-P(키패드 0~9·지우기·들어가기), home-button 없음")
def _():
    assert 'data-testid="login-screen"' in LOGIN and "home-button" not in LOGIN
    s = sections(LOGIN)
    assert list(s) == ["lg-0", "lg-g", "lg-p"], list(s)
    for tid in ("login-role-guardian", "login-role-parent", "link-signup", "practice-notice", "demo-guide", "lg0-title"):
        assert 'data-testid="%s"' % tid in s["lg-0"][1], tid
    for tid in ("input-login-id", "input-login-password", "btn-login", "login-error"):
        assert 'data-testid="%s"' % tid in s["lg-g"][1], tid
    for tid in ["keypad-%d" % d for d in range(10)] + ["keypad-del", "code-display", "btn-login", "login-error"]:
        assert 'data-testid="%s"' % tid in s["lg-p"][1], tid
    assert len(re.findall(r'class="code-slot"', s["lg-p"][1])) == 6 and "<input" not in s["lg-p"][1]
    assert "keypad" not in "".join(re.findall(r'class="([^"]*choice[^"]*)"', LOGIN))
    js = read("login.js")
    assert "setTimeout(endSplash, 700)" in js and "sessionStorage" in js   # 시작 화면 0.7초, 탭마다 한 번


@check("AC-V4-L16", "signup.html SU-1~3, 모든 단계에 home-button(→index.html), 입력·오류·발급·첫 설정 testid")
def _():
    s = sections(SIGNUP)
    assert list(s) == ["su-1", "su-2", "su-3"], list(s)
    tag, attrs = tag_with_testid(SIGNUP, "home-button")
    assert tag == "a" and 'href="index.html"' in attrs and "hidden" not in attrs, attrs
    assert SIGNUP.index('data-testid="home-button"') < SIGNUP.index("<section")   # 상단 막대 = 모든 단계
    for tid in ("input-signup-name", "input-signup-id", "input-signup-password", "signup-error", "btn-signup-next",
                "opt-parent-name", "btn-issue-code", "family-code", "btn-go-setup"):
        assert 'data-testid="%s"' % tid in SIGNUP, tid
    assert "child.html#setup" in SIGNUP


@check("AC-V4-L17", "child.html 탭 막대: nav-home·orders·alerts·my(그림 + 글자), section 밖, 탭 화면에서만 보임, nav-my 화면에 btn-logout")
def _():
    nav = re.search(r'<nav class="tabbar"[^>]*data-testid="tabbar"[^>]*>(.*?)</nav>', CHILD, re.S)
    assert nav
    tabs = re.findall(r'data-testid="(nav-[\w]+)" data-tab="([\w-]+)"><img[^>]*alt="[^"]+"><span>([^<]+)</span>', nav.group(1))
    assert [t[0] for t in tabs] == ["nav-home", "nav-orders", "nav-alerts", "nav-my"], tabs
    assert dict((t[0], t[1]) for t in tabs)["nav-my"] == "ch-my" and 'data-testid="btn-logout"' in CH["ch-my"][1]
    assert 'const TAB_SCREENS = ["ch-2", "ch-h", "ch-n", "ch-my"];' in read("child.js")
    assert "confirm(" not in read("child.js")   # 로그아웃은 확인 창 없이


@check("AC-V4-L21", "manifest.webmanifest JSON(name·short_name 밥마중, standalone, theme_color, 아이콘 파일 있음), 모든 HTML 에 manifest·theme-color·icon")
def _():
    man = json.load(open(os.path.join(APP, "manifest.webmanifest"), encoding="utf-8"))
    assert man["name"] == man["short_name"] == "밥마중" and man["display"] == "standalone" and man["start_url"]
    for ic in man["icons"]:
        assert os.path.isfile(os.path.join(APP, ic["src"])), ic["src"]
    for name, html in ALL_HTML.items():
        assert '<link rel="manifest" href="manifest.webmanifest">' in html, name
        assert '<meta name="theme-color" content="%s">' % man["theme_color"] in html, name
        assert re.search(r'<link rel="icon" href="assets/app_icon\.svg"', html), name
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    m = re.search(r"@keyframes nb-screen-in \{ from \{ opacity: ([\d.]+);", css)
    assert m and float(m.group(1)) > 0.3, "전환은 opacity 0 근처에서 시작하지 않음"
    assert "prefers-reduced-motion" in css and TOKEN["l-anim-ms"] == "180ms"


@check("AC-V4-L22", "placeholder·disabled 로 흐리게 만든 버튼 없음(HTML), 새 화면 img 에 alt, 입력칸 위 라벨")
def _():
    for name, html in ALL_HTML.items():
        assert "placeholder=" not in html, name
        assert not re.search(r"<button[^>]*\bdisabled\b", html), name
        for img in re.findall(r"<img[^>]*>", html):
            assert re.search(r'alt="[^"]+"', img), (name, img)
    for html in (LOGIN, SIGNUP):
        for iid in re.findall(r'<input[^>]*id="([\w-]+)"', html):
            assert 'for="%s"' % iid in html, iid


@check("AC-V3-17", "PA-2 에는 제목·그림·메뉴·가격·'자녀분 카드로 결제돼요'·주문하기·자녀 알림(+오류)만")
def _():
    body = PA["pa-2"][1]
    tids = re.findall(r'data-testid="([\w-]+)"', body)
    assert tids == ["pa2-title", "pa2-pic", "pa2-menu", "pa2-price", "pa2-payment", "pa2-error", "btn-order", "child-notice"], tids
    assert re.search(r'data-testid="pa2-payment">자녀분 카드로 결제돼요<', body)
    assert len(re.findall(r"<button", body)) == 1
    assert "pa2-address" not in read("parent.js") and "pa2-reason" not in read("parent.js")


@check("AC-V3-19", "PA-3 순서: 대리 주문 알림 → 도착 알림 → 제목 → 지금 상태 → 설명 → 행동 버튼 → 타임라인")
def _():
    body = PA["pa-3"][1]
    order = ["proxy-order-notice", "arrival-banner", "pa3-title", "order-status", "status-desc", 'id="pa3-actions"', "status-steps"]
    pos = [body.index(x) for x in order]
    assert pos == sorted(pos), list(zip(order, pos))
    body = CH["ch-2"][1]
    order = ["status-banner", "ch2-title", "ordered-by", "order-status", "status-desc", "status-steps", 'data-testid="ch2-order"']
    pos = [body.index(x) for x in order]
    assert pos == sorted(pos), list(zip(order, pos))


@check("AC-V3-20", "CH-2 에 받는 곳·결제한 카드(ch2-address), CH-4 에 받는 곳·카드(ch4-detail)·추천 이유(ch4-reason)")
def _():
    assert 'data-testid="ch2-address"' in CH["ch-2"][1]
    for tid in ("ch4-detail", "ch4-reason", "ch4-guide", "guardian-btn-order"):
        assert f'data-testid="{tid}"' in CH["ch-4"][1], tid
    cj = read("child.js")
    assert "A.ch2DetailView(" in cj and "A.ch4View(" in cj


@check("AC-V3-21", "v2 기능 testid 가 앱에 모두 있다 (기능 보존)")
def _():
    text = "\n".join(all_app_text((".html", ".js")).values())
    for tid in ("btn-cancel", "btn-cancel-yes", "btn-cancel-no", "btn-ack", "btn-restart", "arrival-banner", "more-menus",
                "btn-nav-back", "home-button", "guardian-order-start", "guardian-btn-order", "status-banner",
                "proxy-order-notice", "ordered-by", "btn-edit-settings", "btn-save", "btn-reset", "btn-reset-yes",
                "btn-reset-no", "guardian-order-blocked", "cancel-unavailable", "cancel-confirm", "pa1-empty", "pam-empty",
                "ch2-empty", "ch3-empty", "error-address", "error-payment"):
        assert re.search(r'(data-testid="|testid: "|testid = "|"btn-cancel)%s' % re.escape(tid), text) or \
            f'"{tid}"' in text, tid


@check("AC-V3-22", "'글자 크게' 토글 없음 (F18 Won't, CEO G2)")
def _():
    for name, text in all_app_text((".html", ".js")).items():
        for bad in ("글자 크게", "글씨 크게", "font-toggle", "big-text"):
            assert bad not in text, f"{name}: {bad}"


# ---------------------------------------------------------------- v5 N 이름 변경 · BE 서버 모드
@check("AC-V5-N01", "product/app 에 옛 이름 '늘밥' 0곳(그림·데이터 포함), 화면 제목·manifest 는 '밥마중', 저장 키 neulbab_ 는 그대로")
def _():
    old = "늘밥"  # 옛 이름 (이 파일에도 글자로 남기지 않는다)
    for dirpath, _, files in os.walk(APP):
        for fn in files:
            p = os.path.join(dirpath, fn)
            if fn.endswith((".html", ".js", ".css", ".json", ".svg", ".webmanifest", ".md")):
                assert old not in open(p, encoding="utf-8").read(), os.path.relpath(p, APP)
    for name, html in ALL_HTML.items():
        assert re.search(r"<title>밥마중( - [^<]+)?</title>", html), name
    assert 'const KEY_PREFIX = "neulbab_";' in read("mock_api.js")


@check("AC-V5-BE01", "server_sync.js: fetch 는 같은 출처 '/api/' 만, 힌트 쿠키 + http(s) 일 때만 서버 모드, 모든 화면 HTML 이 mock_api.js 바로 뒤에 불러옴")
def _():
    js = read(SERVER_SYNC)
    calls = re.findall(r"fetch\(([^,)]+)", js)
    assert calls and set(c.strip() for c in calls) <= {'"/api/health"', "path"}, calls
    paths = re.findall(r'api\("(?:GET|POST|PUT)", "([^"]+)"', js)
    assert paths and all(p.startswith("/api/") for p in paths), paths
    assert "/^https?:$/.test(window.location.protocol)" in js and 'HINT_COOKIE = "bapmajung_server"' in js
    server = open(os.path.join(PRODUCT, "server", "server.py"), encoding="utf-8").read()
    assert 'HINT_COOKIE = "bapmajung_server"' in server
    for name in ("parent.html", "child.html", "login.html", "signup.html", "split.html"):
        srcs = re.findall(r'<script src="([^"]+)"></script>', read(name))
        i = srcs.index("mock_api.js")
        assert srcs[i + 1] == SERVER_SYNC, (name, srcs)


@check("AC-V5-BE02", "[node] file:// 에서 server_sync.js 는 서버 모드가 아니고 fetch 를 부르지 않으며 createOrder 등은 원래 결과 그대로")
def _():
    node = shutil.which("node")
    assert node, "node 없음"
    script = r"""
const vm = require("vm"), fs = require("fs"), path = require("path");
const app = process.argv[1];
const mem = {}; let fetched = 0;
const localStorage = { getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); },
  removeItem: k => { delete mem[k]; }, key: i => Object.keys(mem)[i], get length() { return Object.keys(mem).length; } };
const window = { location: { protocol: "file:", pathname: "/x/parent.html", search: "" }, localStorage,
  fetch: () => { fetched++; return Promise.reject(new Error("no")); }, addEventListener() {}, dispatchEvent() {} };
window.window = window;
const ctx = vm.createContext({ window, localStorage, document: { cookie: "bapmajung_server=1" }, console, setInterval() {}, Promise, JSON, Date, Math, String, Array, Object });
for (const f of ["adapters/pa.js", "adapters/pb.js", "adapters/pc.js", "mock_api.js", "server_sync.js"])
  vm.runInContext(fs.readFileSync(path.join(app, f), "utf8"), ctx, { filename: f });
const A = window.NeulbapAPI, S = window.NeulbapServer;
if (!S || S.isHinted() !== false) throw new Error("file: 에서 힌트가 켜짐");
A.saveSettings(A.SAMPLE_SETTINGS, 1000);
const o = A.createOrder(A.MENUS[0], A.loadSettings(), 5000, "parent");
if (o.id !== "o5000" || A.loadOrders().length !== 1) throw new Error("createOrder 결과가 다름");
if (!A.cancelOrder(6000) || !A.loadOrders()[0].cancelled) throw new Error("cancelOrder 결과가 다름");
S.ready.then(on => { if (on !== false || fetched !== 0) throw new Error("fetch 호출 " + fetched); console.log("OK"); })
  .catch(e => { console.error(e.message); process.exit(1); });
"""
    proc = subprocess.run([node, "-e", script, APP], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and proc.stdout.strip() == "OK", (proc.stdout + proc.stderr)[-400:]


# ---------------------------------------------------------------- node 동작 테스트
def run_node():
    node = shutil.which("node") or ("/usr/local/bin/node" if os.path.exists("/usr/local/bin/node") else None)
    if not node:
        print("node 를 찾지 못했습니다. 동작 테스트를 실행할 수 없어 실패로 처리합니다 (AC-57).")
        return None
    out = []
    for test in NODE_TESTS:
        proc = subprocess.run([node, os.path.join(HERE, test)], capture_output=True, text=True, timeout=120)
        got = []
        for line in proc.stdout.splitlines():
            m = re.match(r"(%s) (ok|FAIL): (.*)" % AC_RE, line)
            if m:
                name, _, detail = m.group(3).partition(" — ")
                got.append((m.group(1), m.group(2) == "ok", f"[node {test}] " + name, detail))
        if proc.returncode != 0 and all(ok for _, ok, _, _ in got):
            got.append(("AC-2", False, f"[node {test}] 실행 오류", (proc.stderr or proc.stdout)[-500:]))
        if not got:
            got.append(("AC-2", False, f"[node {test}] 결과 없음", proc.stderr[-500:]))
        out += got
    return out


def main():
    node_results = run_node()
    all_results = list(results) + (node_results or [])
    for ac, ok, name, detail in sorted(all_results, key=lambda r: (ac_key(r[0]), r[2])):
        print(f"{ac} {'ok' if ok else 'FAIL'}: {name}" + (f" — {detail}" if detail else ""))
    passed = sum(1 for r in all_results if r[1])
    failed = len(all_results) - passed
    covered = sorted({r[0] for r in all_results}, key=ac_key)
    print()
    print(f"자동 확인한 AC {len(covered)}개: {', '.join(covered)}")
    print(f"결과: 통과 {passed} / 실패 {failed} / 전체 {len(all_results)}")
    if node_results is None:
        print("판정: FAIL (node 없음)")
        return 2
    print("판정: " + ("PASS" if failed == 0 else "FAIL"))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
