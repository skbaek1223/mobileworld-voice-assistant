"""금액 계산(순수 함수). 금액은 원 단위 정수이고 항상 서버가 계산한다 — 화면·LLM 이 보낸 금액은 쓰지 않는다."""
from __future__ import annotations

import hashlib
import json


def line_amount(unit_price: int, options_amount: int, quantity: int) -> int:
    if unit_price is None or unit_price < 0 or options_amount < -unit_price or not (1 <= quantity <= 20):
        raise ValueError("금액 또는 수량이 맞지 않습니다")
    return (unit_price + options_amount) * quantity


def items_amount(lines: list[dict]) -> int:
    """lines: [{"unit_price", "options_amount", "quantity"}]"""
    return sum(line_amount(l["unit_price"], l.get("options_amount", 0), l["quantity"]) for l in lines)


def delivery_fee(fulfillment: str, restaurant_fee: int | None) -> int:
    return 0 if fulfillment == "pickup" else int(restaurant_fee or 0)


def meets_minimum(items: int, min_order_amount: int | None) -> bool:
    return items >= int(min_order_amount or 0)


def coupon_discount(coupon: dict | None, items: int, fee: int) -> int:
    """coupon: {"kind": amount|percent|delivery_fee, "value", "max_discount", "min_order_amount"}. 못 쓰는 쿠폰이면 0."""
    if not coupon or items < int(coupon.get("min_order_amount") or 0):
        return 0
    kind, value = coupon["kind"], int(coupon["value"])
    if kind == "amount":
        d = min(value, items)
    elif kind == "percent":
        d = items * value // 100
    elif kind == "delivery_fee":
        d = min(value, fee)
    else:
        return 0
    if coupon.get("max_discount") is not None:
        d = min(d, int(coupon["max_discount"]))
    return max(0, min(d, items + fee))


def totals(lines: list[dict], *, fulfillment: str, restaurant_fee: int | None, coupon: dict | None = None) -> dict:
    items = items_amount(lines)
    fee = delivery_fee(fulfillment, restaurant_fee)
    disc = coupon_discount(coupon, items, fee)
    return {"items_amount": items, "delivery_fee": fee, "discount_amount": disc, "total_amount": items + fee - disc}


def snapshot_hash(*, user_id: int, restaurant_id: int, fulfillment: str, lines: list[dict], amounts: dict) -> str:
    """주문 내용 해시. 승인 요청·결제가 이 값을 같이 저장하고, 실행 직전에 다시 비교한다(금액·메뉴가 바뀌면 재승인)."""
    canon = {
        "user_id": user_id, "restaurant_id": restaurant_id, "fulfillment": fulfillment,
        "lines": sorted(([l["menu_id"], l["quantity"], l["unit_price"], l.get("options_amount", 0),
                          sorted(o.get("name", "") for o in l.get("options", []))] for l in lines), key=json.dumps),
        "amounts": [amounts["items_amount"], amounts["delivery_fee"], amounts["discount_amount"], amounts["total_amount"]],
    }
    return hashlib.sha256(json.dumps(canon, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def won(n: int) -> str:
    return f"{int(n):,}원"
