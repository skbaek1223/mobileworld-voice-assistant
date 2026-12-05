"""별점 말 알아듣기(D32, T037). LLM 없이 규칙으로 "별 네 개", "4개", "다섯", "0점" 같은 말에서 0~5 를 꺼낸다.

- "네"(예) 와 "네 개"(4) 를 헷갈리지 않게, '한·두·세·네' 같은 말은 뒤에 '개'·'점'이 붙을 때만 숫자로 본다.
- 숫자가 여러 개면("다섯 개 중에 네 개") 마지막 것을 쓴다. 0~5 밖이면 모른다(None).
"""
from __future__ import annotations

import re

_WORDS = {"영": 0, "빵": 0, "공": 0, "하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "석": 3, "넷": 4, "네": 4, "다섯": 5}
_ALONE = {"하나": 1, "둘": 2, "셋": 3, "넷": 4, "다섯": 5}          # '개' 없이 혼자 말해도 숫자로 보는 말
_PAT = re.compile(r"(\d+)\s*(?:개|점)?|(다섯|하나|둘|셋|넷|영|빵|공|한|두|세|석|네)\s*(개|점)?|(만점)")
_LATER = ("나중에", "다음에", "안 줄", "안줄", "싫어", "됐어", "그만")


def parse_stars(text: str) -> int | None:
    found = None
    for m in _PAT.finditer(text or ""):
        if m.group(1) is not None:
            n = int(m.group(1))
            found = n if 0 <= n <= 5 else -1
        elif m.group(4):
            found = 5
        else:
            w, unit = m.group(2), m.group(3)
            if unit:
                found = _WORDS[w]
            elif w in _ALONE:
                found = _ALONE[w]
    return found if found is not None and found >= 0 else None


def is_later(text: str) -> bool:
    t = (text or "").replace(" ", "")
    return any(k.replace(" ", "") in t for k in _LATER) or t in ("아니요", "아니", "아뇨", "아니오")
