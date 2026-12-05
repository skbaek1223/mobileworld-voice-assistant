"""알레르기 판정(순수 함수). 정보가 없으면 '안전'이라고 하지 않는다(헌장 2-5, 원문 10.4).

결과는 셋 중 하나:
  blocked     사용자의 알레르기 재료가 메뉴의 알레르기 표시와 겹친다 → 추천·주문 불가
  unknown     메뉴에 알레르기 정보가 없다 → 알레르기가 등록된 사용자에게는 추천하지 않고, 주문 때 경고·차단(아동은 숨김)
  not_listed  가게가 알린 재료와 겹치지 않는다 → 통과. 화면에는 "가게가 알린 재료 기준"이라고만 쓰고 안전하다고 쓰지 않는다
"""
from __future__ import annotations


def allergy_check(menu_allergens: list | None, user_allergies: list | None) -> dict:
    """menu_allergens: None = 정보 없음, [] = 가게가 '표시할 재료 없음'이라고 알림."""
    mine = [a for a in (user_allergies or []) if a]
    if menu_allergens is None:
        return {"result": "unknown", "matched": [], "info": "unknown"}
    matched = [a for a in menu_allergens if a in mine]
    return {"result": "blocked" if matched else "not_listed", "matched": matched, "info": "declared"}


def orderable_for(result: str, *, has_allergies: bool, is_child: bool) -> bool:
    """알레르기 판정만 놓고 본 주문 가능 여부(다른 조건은 따로 본다)."""
    if result == "blocked":
        return False
    if result == "unknown":
        return not (has_allergies or is_child)     # 아동 화면에서는 정보 없는 메뉴를 숨긴다(아동 UX P5)
    return True
