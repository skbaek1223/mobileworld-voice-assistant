#!/usr/bin/env python3
"""(v4) SVG를 PNG로 바꾼다 (headless Chromium). 만화 컷·홍보 카드처럼 SVG로 그린 그림을 PPTX에 넣을 때 쓴다.

사용: python3 scripts/svg2png.py <입력.svg> <출력.png> [가로px]   (가로 기본 1600, 세로는 SVG 비율대로)
종료 코드: 0 성공, 2 도구 오류
"""
import os
import re
import sys


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        return 2
    src, dst = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    width = int(sys.argv[3]) if len(sys.argv) == 4 else 1600
    svg = open(src, encoding="utf-8").read()
    m = re.search(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', svg)
    ratio = (float(m.group(2)) / float(m.group(1))) if m else 0.75
    height = max(1, round(width * ratio))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("도구 오류: playwright 없음")
        return 2
    import base64
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode()
    html = ("<html><body style='margin:0;background:transparent'>"
            f"<img src='{uri}' style='width:{width}px;height:{height}px;display:block'></body></html>")
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": width, "height": height})
        pg.set_content(html, wait_until="load")
        pg.wait_for_timeout(300)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        pg.screenshot(path=dst, omit_background=True)
        b.close()
    print(f"{os.path.relpath(dst)} ({width}×{height})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
