#!/usr/bin/env python3
"""data/*.json 을 mock_api.js 의 @@DATA-BEGIN ~ @@DATA-END 블록에 내장한다 (file:// 에서 fetch 를 못 쓰므로).
사용: python3 product/tests/embed_data.py   (표준 라이브러리만)
run_tests.py 가 내장값과 파일값이 같은지 확인하므로, data/*.json 을 고친 뒤 이 스크립트를 다시 돌린다."""
import json
import os
import re

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
MOCK = os.path.join(APP, "mock_api.js")


def load(name):
    with open(os.path.join(APP, "data", name), encoding="utf-8") as f:
        return json.load(f)


def block():
    items = [
        ("NUTRITION", load("nutrition.json")),
        ("HEALTH_RULES", load("health_rules.json")),
        ("PLATFORMS", load("platforms.json")["platforms"]),
        ("DEMO_ACCOUNTS", load("demo_accounts.json")),
        ("SAMPLE_SETTINGS", load("sample_settings.json")),
    ]
    lines = ["/* @@DATA-BEGIN */"]
    for name, value in items:
        lines.append(f"const {name} = {json.dumps(value, ensure_ascii=False)};")
    lines.append("/* @@DATA-END */")
    return "\n".join(lines)


def main():
    with open(MOCK, encoding="utf-8") as f:
        src = f.read()
    new, n = re.subn(r"/\* @@DATA-BEGIN \*/.*?/\* @@DATA-END \*/", lambda m: block(), src, flags=re.S)
    if n != 1:
        raise SystemExit("mock_api.js 에 @@DATA-BEGIN/@@DATA-END 블록이 하나 있어야 해요")
    if new != src:
        with open(MOCK, "w", encoding="utf-8") as f:
            f.write(new)
        print("mock_api.js 데이터 블록을 다시 만들었어요")
    else:
        print("바뀐 것 없음")


if __name__ == "__main__":
    main()
