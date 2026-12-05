#!/usr/bin/env python3
"""고령자 UI 정적 점검 (간이). product/app의 CSS와 HTML <style>을 읽어
본문 글자 크기, 버튼 높이, 아이콘 라벨, 화면당 버튼 수를 검사한다."""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "product", "app")
MIN_FONT, MIN_BTN, MAX_CHOICES = 22, 60, 3  # v3: 글자 22px (CEO2 조사, Yeh 2020)
MAX_GRID_TILES = 6  # 헌장 v2-4/v3: "다른 메뉴 보기" 다음 화면은 큰 그림 카드 6개까지 CEO 허용
SMALL_OK = re.compile(r"(caption|small|meta|hint|footnote|badge|label-sub)", re.I)

issues, checks = [], 0

def px(value):
    m = re.search(r"([\d.]+)\s*(px|rem|em)", value)
    if not m:
        return None
    n = float(m.group(1))
    return n if m.group(2) == "px" else n * 16

def css_sources():
    for path in glob.glob(os.path.join(APP, "**", "*.css"), recursive=True):
        yield path, open(path, encoding="utf-8", errors="ignore").read()
    for path in glob.glob(os.path.join(APP, "**", "*.html"), recursive=True):
        text = open(path, encoding="utf-8", errors="ignore").read()
        for block in re.findall(r"<style[^>]*>(.*?)</style>", text, re.S | re.I):
            yield path, block

if not os.path.isdir(APP):
    print("판정: FAIL\nproduct/app 폴더가 없음")
    sys.exit(0)

for path, css in css_sources():
    rel = os.path.relpath(path, ROOT)
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        selector = selector.strip()
        for prop, val in re.findall(r"(font-size|min-height|height)\s*:\s*([^;]+)", body):
            size = px(val)
            if size is None:
                continue
            checks += 1
            if prop == "font-size" and size < MIN_FONT and not SMALL_OK.search(selector):
                issues.append(f"{rel}: '{selector}' font-size {size:.0f}px < {MIN_FONT}px")
            if prop in ("min-height", "height") and re.search(r"button|btn", selector, re.I) and size < MIN_BTN:
                issues.append(f"{rel}: '{selector}' {prop} {size:.0f}px < {MIN_BTN}px")

for path in glob.glob(os.path.join(APP, "*.html")):
    rel = os.path.relpath(path, ROOT)
    html = open(path, encoding="utf-8", errors="ignore").read()
    for btn in re.findall(r"<button[^>]*>(.*?)</button>", html, re.S | re.I):
        checks += 1
        text = re.sub(r"<[^>]+>", "", btn).strip()
        if not text:
            issues.append(f"{rel}: 텍스트 라벨이 없는 버튼 (아이콘만 있음)")
    for img in re.findall(r"<img[^>]*>", html, re.I):
        checks += 1
        if not re.search(r'alt\s*=\s*"[^"]+"', img):
            issues.append(f"{rel}: alt 없는 이미지")
    for attrs, section in re.findall(r'<section([^>]*class="[^"]*screen[^"]*"[^>]*)>(.*?)</section>', html, re.S | re.I):
        checks += 1
        n = len(re.findall(r'class="[^"]*choice[^"]*"', section))
        grid = re.search(r'category-grid|more-menus|data-grid="category"', attrs)
        limit = MAX_GRID_TILES if grid else MAX_CHOICES
        if n > limit:
            issues.append(f"{rel}: 한 화면 선택지 {n}개 > {limit}개" + (" (카테고리 그리드 예외 한도)" if grid else ""))

print(f"판정: {'PASS' if not issues else 'FAIL'}")
print(f"검사 항목 {checks}개, 문제 {len(issues)}개")
for i in issues:
    print(" -", i)
print("\n참고: 간이 정적 점검이다. 대비, 간격, 실제 터치 크기는 QA가 코드로 추가 확인해야 한다.")
print("규칙: 화면 단위 요소는 <section class=\"screen\">, 선택지 요소는 class에 'choice'를 넣으면 개수 점검이 된다.")
print("      '다른 메뉴' 화면은 <section class=\"screen more-menus\"> 로 표시하면 6개까지 허용 (헌장 v2-4·v3 예외).")
print("      JS로 그리는 카드는 이 정적 점검에 안 잡히므로 scripts/e2e.py 의 화면 측정값도 함께 볼 것.")
