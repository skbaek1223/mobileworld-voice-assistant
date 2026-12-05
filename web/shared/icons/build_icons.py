#!/usr/bin/env python3
"""밥마중 v6 아이콘 만들기 (designer, T018).

이 파일이 아이콘의 원본이다. 고친 뒤 `python3 web/shared/icons/build_icons.py` 를 돌리면
  - web/shared/icons/<이름>.svg  (낱개 파일)
  - web/shared/icons/sprite.svg  (<symbol id="이름"> 묶음, <use href="/shared/icons/sprite.svg#이름"> 으로 쓴다)
  - web/shared/icons/icons.json  (이름·한국어 뜻·묶음 목록)
을 다시 만든다.

그리는 규칙(모든 아이콘 같음)
  - 24×24 격자, 바깥 2px 는 비워 둔다(그림은 2~22 안).
  - 선만 쓴다: fill 없음, stroke=currentColor, 끝과 모서리는 둥글게. 굵기는 CSS(--bm-icon-stroke)가 정한다(낱개 파일 기본 2).
  - 점은 길이 0.01 짜리 선으로 찍는다(굵기가 곧 점 크기).
  - 실제 상표·로고를 그리지 않는다.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


# (이름, 한국어 뜻, 묶음, 그림)
ICONS = [
    # ── 내비게이션·공통 ──
    ("home", "홈", "nav", '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/><path d="M10 20v-5.5h4V20"/>'),
    ("search", "검색", "nav", '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>'),
    ("orders", "주문 내역", "nav", '<path d="M6 3.5h12v17l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5-2 1.5z"/><path d="M9.5 8.5h5M9.5 12.5h5"/>'),
    ("heart", "즐겨찾기", "nav", '<path d="M12 20S4.5 15.5 4.5 10A4.2 4.2 0 0 1 12 7.5 4.2 4.2 0 0 1 19.5 10c0 5.5-7.5 10-7.5 10z"/>'),
    ("user", "내 정보", "nav", '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5c.7-4 3.700-6 7.500-6s6.800 2 7.500 6"/>'),
    ("bell", "알림", "nav", '<path d="M6 16.500V11a6 6 0 0 1 12 0v5.500l1.500 2h-15z"/><path d="M10 21h4"/>'),
    ("cart", "장바구니", "nav", '<path d="M3 4.500h2.500L7.700 15h10l2-7.500H6.500"/><path d="M9 19.500v.01M17 19.500v.01"/>'),
    ("bag", "포장", "nav", '<path d="M5.500 8.500h13l1 12h-15z"/><path d="M9 8.500V7a3 3 0 0 1 6 0v1.500"/>'),
    ("store", "음식점", "nav", '<path d="M4 9.500 5.500 4.500h13L20 9.500"/><path d="M4 9.500a2.670 2.670 0 0 0 5.330 0 2.670 2.670 0 0 0 5.340 0 2.670 2.670 0 0 0 5.330 0"/><path d="M5.500 12.500V20h13v-7.500"/><path d="M10 20v-4.500h4V20"/>'),
    ("family", "가족", "nav", '<circle cx="8.500" cy="8" r="3"/><circle cx="16.500" cy="9.500" r="2.500"/><path d="M3 19.500c.500-3.500 2.700-5.500 5.500-5.500s5 2 5.500 5.500"/><path d="M15.500 14.200c.300-.100.700-.200 1-.200 2.300 0 4 1.700 4.500 4.500"/>'),
    ("settings", "설정", "nav", '<circle cx="12" cy="12" r="3"/><path d="M12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M5.300 18.700l2.100-2.100M16.600 7.400l2.100-2.100"/><circle cx="12" cy="12" r="6.500"/>'),
    ("help", "도움말·문의", "nav", '<circle cx="12" cy="12" r="8.500"/><path d="M9.500 9.700a2.500 2.500 0 1 1 3.700 2.200c-.800.400-1.200 1-1.200 1.800v.300"/><path d="M12 17v.01"/>'),
    ("help-hand", "도움 요청", "nav", '<path d="M8 13V6.500a1.500 1.500 0 0 1 3 0V11"/><path d="M11 11V4.500a1.500 1.500 0 0 1 3 0V11"/><path d="M14 11V6a1.500 1.500 0 0 1 3 0v8"/><path d="M8 13.500V10a1.500 1.500 0 0 0-3 0v4.500c0 4 2.700 6.500 6.500 6.500 3 0 4.700-1.300 6-3.800l2.300-4.400a1.500 1.500 0 0 0-2.600-1.500L17 13.500"/>'),
    ("chat", "문의·메시지", "nav", '<path d="M4 5.500h16v11h-9l-4 3.500v-3.500H4z"/><path d="M8 9.500h8M8 13h5"/>'),
    ("chart", "지표", "nav", '<path d="M4 4v16h16"/><path d="M8.500 16v-4M12.500 16V8M16.500 16v-6"/>'),
    ("review-check", "입점 심사", "nav", '<rect x="5" y="4.500" width="14" height="16" rx="2"/><path d="M9.500 3h5v3h-5z"/><path d="m8.500 13 2.500 2.500 4.500-5"/>'),
    ("memory", "기억 수첩(메모리)", "nav", '<rect x="5" y="3.500" width="14" height="17" rx="2"/><path d="M9 3.500v17M12.500 8.500h3M12.500 12h3"/>'),
    ("share", "공유 설정", "nav", '<circle cx="6.500" cy="12" r="2.500"/><circle cx="17.500" cy="6" r="2.500"/><circle cx="17.500" cy="18" r="2.500"/><path d="m8.700 10.800 6.600-3.600M8.700 13.200l6.600 3.600"/>'),
    ("logout", "로그아웃", "nav", '<path d="M10 4.500H5.500v15H10"/><path d="m14.500 8 4 4-4 4M18.500 12H9.500"/>'),

    # ── 동작 ──
    ("chevron-left", "뒤로", "action", '<path d="m14.500 5-7 7 7 7"/>'),
    ("chevron-right", "다음·들어가기", "action", '<path d="m9.500 5 7 7-7 7"/>'),
    ("chevron-down", "펼치기", "action", '<path d="m5 9 7 7 7-7"/>'),
    ("chevron-up", "접기", "action", '<path d="m5 15 7-7 7 7"/>'),
    ("arrow-left", "이전", "action", '<path d="M20 12H4.500M11 5.500 4.500 12l6.500 6.500"/>'),
    ("arrow-right", "다음", "action", '<path d="M4 12h15.500M13 5.500l6.500 6.500-6.500 6.500"/>'),
    ("close", "닫기", "action", '<path d="M6 6l12 12M18 6 6 18"/>'),
    ("plus", "더하기", "action", '<path d="M12 5v14M5 12h14"/>'),
    ("minus", "빼기", "action", '<path d="M5 12h14"/>'),
    ("check", "확인", "action", '<path d="m5 12.500 4.500 4.500L19 7.500"/>'),
    ("menu", "메뉴 열기", "action", '<path d="M4 7h16M4 12h16M4 17h16"/>'),
    ("more", "더 보기", "action", '<path d="M5.500 12v.01M12 12v.01M18.500 12v.01"/>'),
    ("filter", "필터", "action", '<path d="M4 7h8M18 7h2M4 17h2M12 17h8"/><circle cx="15" cy="7" r="2.500"/><circle cx="9" cy="17" r="2.500"/>'),
    ("edit", "고치기", "action", '<path d="M4 20l1-4.500L16.200 4.300a2 2 0 0 1 2.800 0l.700.700a2 2 0 0 1 0 2.800L8.500 19z"/><path d="m14.500 6 3.500 3.500"/>'),
    ("trash", "지우기", "action", '<path d="M4.500 6.500h15M9.500 6.500v-2.500h5v2.500M6.500 6.500l1 14h9l1-14M10 10.500v6M14 10.500v6"/>'),
    ("refresh", "다시 하기", "action", '<path d="M19.500 12a7.500 7.500 0 1 1-2.200-5.300"/><path d="M19.500 4v5H14.500"/>'),
    ("swap", "다른 것 고르기", "action", '<path d="M4 8h14.500M15 4.500 18.500 8 15 11.500M20 16H5.500M9 12.500 5.500 16 9 19.500"/>'),
    ("send", "보내기", "action", '<path d="M20.500 3.500 3.500 10.500l6.500 3 3 6.500z"/><path d="M20.500 3.500 10 13.500"/>'),
    ("mic", "말하기", "action", '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3M8.500 21h7"/>'),
    ("speaker", "듣기", "action", '<path d="M4 9.500h3.500L12 5.500v13l-4.500-4H4z"/><path d="M15.500 9a4.200 4.200 0 0 1 0 6M18 6.500a7.800 7.800 0 0 1 0 11"/>'),
    ("phone", "전화", "action", '<path d="M6.500 3.500h3l1.500 4-2 1.500a11 11 0 0 0 6 6l1.500-2 4 1.500v3a2 2 0 0 1-2 2A15.500 15.500 0 0 1 4.500 5.500a2 2 0 0 1 2-2z"/>'),
    ("eye", "보기", "action", '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="3"/>'),
    ("pause", "잠시 멈춤", "action", '<circle cx="12" cy="12" r="8.500"/><path d="M10 9v6M14 9v6"/>'),

    # ── 정보·대상 ──
    ("pin", "주소", "object", '<path d="M12 21s-6.500-6-6.500-11a6.500 6.500 0 0 1 13 0c0 5-6.500 11-6.500 11z"/><circle cx="12" cy="10" r="2.500"/>'),
    ("clock", "시간", "object", '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>'),
    ("calendar", "날짜", "object", '<rect x="4" y="5.500" width="16" height="15" rx="2"/><path d="M4 10h16M8.500 3.500v4M15.500 3.500v4"/>'),
    ("star", "평점", "object", '<path d="m12 3.800 2.500 5.200 5.700.800-4.100 4 1 5.700-5.100-2.700-5.100 2.700 1-5.700-4.100-4 5.700-.800z"/>'),
    ("card", "결제", "object", '<rect x="3" y="5.500" width="18" height="13" rx="2"/><path d="M3 10h18M7 14.500h4"/>'),
    ("coin", "금액·한도", "object", '<circle cx="12" cy="12" r="8.500"/><path d="m8 9 1.600 6.500L12 9.500l2.400 6L16 9M7.500 12h9"/>'),
    ("coupon", "쿠폰", "object", '<path d="M3.500 7h17v3.500a1.500 1.500 0 0 0 0 3V17h-17v-3.500a1.500 1.500 0 0 0 0-3z"/><path d="M14 9.500v.01M14 12v.01M14 14.500v.01"/>'),
    ("lock", "잠금", "object", '<rect x="5" y="10.500" width="14" height="10" rx="2"/><path d="M8 10.500V8a4 4 0 0 1 8 0v2.500"/>'),
    ("shield", "개인정보 보호", "object", '<path d="M12 3.500 19.500 6v6c0 4.500-3.200 7.500-7.500 9-4.300-1.500-7.500-4.500-7.500-9V6z"/><path d="m8.500 12 2.500 2.500 4.500-5"/>'),
    ("image", "사진", "object", '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M8.500 9.800v.01"/><path d="m4 17 5-4.500 3.500 3 3-2.500 4.500 4"/>'),
    ("text-size", "글자 크기", "object", '<path d="M3.500 6h7.500c0 6-2.500 10-7.500 12.500"/><path d="M16 3.500v17M16 12h4.500"/>'),
    ("leaf", "순한 맛·건강", "object", '<path d="M5 19C5 11 10 5.500 19.500 4.500 20 13.500 15 19 7.500 19"/><path d="M5 19c2.500-5 6-8 10-10"/>'),
    ("moon", "쉬는 시간", "object", '<path d="M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z"/>'),
    ("smile", "좋아요", "object", '<circle cx="12" cy="12" r="8.500"/><path d="M8.500 13.500a4 4 0 0 0 7 0M9 9.500v.01M15 9.500v.01"/>'),

    # ── 상태 ──
    ("info", "안내", "status", '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5.500M12 7.500v.01"/>'),
    ("alert", "주의", "status", '<path d="M12 4 21 19.500H3z"/><path d="M12 10v4.500M12 17v.01"/>'),
    ("check-circle", "완료", "status", '<circle cx="12" cy="12" r="8.500"/><path d="m8 12.500 3 3 5.500-6"/>'),
    ("x-circle", "취소·실패", "status", '<circle cx="12" cy="12" r="8.500"/><path d="m9 9 6 6M15 9l-6 6"/>'),
    ("hourglass", "기다리는 중", "status", '<path d="M7 3.500h10M7 20.500h10"/><path d="M8 3.500c0 5 4 5.500 4 8.500s-4 3.500-4 8.500M16 3.500c0 5-4 5.500-4 8.500s4 3.500 4 8.500"/>'),
    ("status-received", "접수", "status", '<rect x="5" y="3.500" width="14" height="17" rx="2"/><path d="M9 8h6M9 11.500h3"/><path d="m10.500 16 1.800 1.800 3.200-3.600"/>'),
    ("status-cooking", "조리 중", "status", '<path d="M3.500 12h12v2a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5z"/><path d="M15.500 13.500 21 11"/><path d="M7 8.500c-1-1.200 1-2.300 0-3.500M11.500 8.500c-1-1.200 1-2.300 0-3.500"/>'),
    ("status-delivering", "배달 중", "status", '<path d="M10 9.500h9.500l1 10.500H9z"/><path d="M12.500 9.500V8a2.250 2.250 0 0 1 4.500 0v1.500"/><path d="M2.500 11.500H6M3.500 15h2.500M2.500 18.500H5"/>'),
    ("status-arrived", "도착", "status", '<path d="M3 11.500 12 4l9 7.500"/><path d="M5.500 10v10h13V10"/><path d="m9 14.500 2.200 2.200 4-4.400"/>'),

    # ── 음식 카테고리 ──
    ("cat-all", "전체", "category", '<rect x="4" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.500"/>'),
    ("cat-korean", "한식·밥", "category", '<path d="M3.500 11.500h17c0 4.700-3.800 8-8.500 8s-8.500-3.300-8.500-8z"/><path d="M6 11.500C6.500 8 9 6 12 6s5.500 2 6 5.500"/><path d="M9.500 19.500v1h5v-1"/>'),
    ("cat-soup", "국·찌개", "category", '<path d="M4.500 11h15l-1.200 6.500a3 3 0 0 1-3 2.500H8.700a3 3 0 0 1-3-2.500z"/><path d="M2.500 11h19"/><path d="M9.500 7.500c-1-1.200 1-2.300 0-3.500M14.500 7.500c-1-1.200 1-2.300 0-3.500"/>'),
    ("cat-porridge", "죽", "category", '<path d="M3 12h18c0 4-3.500 7-9 7s-9-3-9-7z"/><path d="M13.500 12 19 4.500"/><path d="M7.500 15.500h4"/>'),
    ("cat-noodle", "면", "category", '<path d="M3.500 12h17c0 4.700-3.800 8-8.500 8s-8.500-3.300-8.500-8z"/><path d="M8.500 12 15.500 3.500M12 12l7-7.500"/><path d="M7.500 15.500c1.500-1 2.500 1 4 0s2.500 1 4 0"/>'),
    ("cat-fish", "생선", "category", '<path d="M3 12c2-3.700 5-5.500 8-5.500s5 2 6.500 5.500c-1.500 3.500-3.500 5.500-6.500 5.500S5 15.700 3 12z"/><path d="M17.500 12 21 8v8z"/><path d="M7.500 11.500v.01"/><path d="M11 9.500c.800 1.500.800 3.500 0 5"/>'),
    ("cat-meat", "고기", "category", '<path d="M4.500 12.500c0-4.500 4-8 8.500-8 4 0 6.500 2.500 6.500 5.500 0 2.500-1.500 4-3.500 4.500-2 .500-2.500 1.500-3 3-.600 1.800-2.500 2.500-4.500 2-2.500-.700-4-3.500-4-7z"/><circle cx="13" cy="10" r="2.200"/>'),
    ("cat-chicken", "치킨", "category", '<path d="M9.500 14.500C7 12 7.500 7.500 11 5.500s8-.500 8.500 4-3 8-7 7.500c-1.200-.100-2.200-1.200-3-2.500z"/><path d="m9.500 14.500-2.700 2.700"/><path d="M6.800 17.200a1.500 1.500 0 1 0-2.300.300 1.500 1.500 0 1 0 2.600 2 1.500 1.500 0 0 0-.300-2.300z"/>'),
    ("cat-snack", "분식", "category", '<circle cx="8" cy="16" r="2.400"/><circle cx="12" cy="12" r="2.400"/><circle cx="16" cy="8" r="2.400"/><path d="M4 20l2.200-2.200M17.800 6.200 20 4"/>'),
    ("cat-lunchbox", "도시락", "category", '<rect x="3.500" y="6" width="17" height="12.500" rx="2"/><path d="M12 6v12.500M12 12.200h8.500"/><circle cx="7.700" cy="12.200" r="2"/>'),
    ("cat-salad", "샐러드", "category", '<path d="M3.500 12h17c0 4.700-3.800 8-8.500 8s-8.500-3.300-8.500-8z"/><path d="M8.500 12C7 9.500 8 6.500 11 5c1.200 2.700.500 5.200-1 7"/><path d="M13.500 12c.200-2.700 1.800-4.500 4.500-5 .500 2.300-.500 4-2 5"/>'),
    ("cat-cafe", "카페·디저트", "category", '<path d="M5 9.500h11v5.500a4.500 4.500 0 0 1-4.500 4.500h-2A4.500 4.500 0 0 1 5 15z"/><path d="M16 11h1.500a2.250 2.250 0 0 1 0 4.500H16"/><path d="M8.500 6.500c-.800-1 .800-1.800 0-3M12.500 6.500c-.800-1 .800-1.800 0-3"/>'),
    ("cat-western", "양식·피자", "category", '<path d="M12 21 4 7c5-3 11-3 16 0z"/><path d="M5.500 9.700c4.200-2 8.800-2 13 0"/><path d="M11 13.500v.01M14 11.500v.01M12 16.500v.01"/>'),
    ("cat-burger", "버거", "category", '<path d="M4.500 11C4.500 7.400 7.900 5 12 5s7.500 2.400 7.500 6z"/><path d="M3.500 14.500h17"/><path d="M5 18h14v.500a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2z"/>'),
]


def clean(body: str) -> str:
    """경로 숫자를 다듬는다: '8.500' → '8.5', '.800' → '.8', '2.670' → '2.67'."""
    import re

    def fix(m):
        s = m.group(0).rstrip("0")
        return s[:-1] if s.endswith(".") else s

    return re.sub(r"\d*\.\d+", fix, body)


def main():
    ATTR = 'fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"'
    names = set()
    symbols = []
    listing = []
    for name, label, group, body in ICONS:
        assert name not in names, name
        names.add(name)
        body = clean(body)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
            f'{ATTR} stroke-width="2" role="img" aria-label="{label}">{body}</svg>\n'
        )
        with open(os.path.join(HERE, f"{name}.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        symbols.append(f'<symbol id="{name}" viewBox="0 0 24 24">{body}</symbol>')
        listing.append({"name": name, "label": label, "group": group})
    sprite = (
        '<svg xmlns="http://www.w3.org/2000/svg" ' + ATTR + ">\n"
        + "\n".join(symbols)
        + "\n</svg>\n"
    )
    with open(os.path.join(HERE, "sprite.svg"), "w", encoding="utf-8") as f:
        f.write(sprite)
    with open(os.path.join(HERE, "icons.json"), "w", encoding="utf-8") as f:
        json.dump(listing, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"icons: {len(listing)}")


if __name__ == "__main__":
    main()
