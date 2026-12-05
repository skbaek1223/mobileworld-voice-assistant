"""서버 쪽 모의 플랫폼 어댑터 3종 (연습용 — 실제 배달앱과 연결되지 않는다).

product/app/adapters/pa.js·pb.js·pc.js 와 같은 동작이다. 플랫폼마다 '원래' 응답 형식(raw_*)이 일부러 다르고,
어댑터가 밥마중 공통 인터페이스로 바꾼다:
    get_menus() -> [{menuId, name, price}]
    create_order({menuId, price, createdAt}) -> {platformOrderId}
    get_status(order, now, times) -> "received|cooking|delivering|arrived|cancelled"
    cancel_order(order, now, times) -> {ok: bool}
상품 이름·가격·판매 여부는 product/app/data/menus.json 에서 읽고, 플랫폼 상품 코드만 여기 둔다.
모든 raw 호출은 log 콜백(있으면)으로 남긴다(DB platform_calls 테이블).
"""

PA_CODES = {"m%02d" % i: "PA-10%02d" % i for i in range(1, 13)}
PB_CODES = {"m%02d" % i: 500 + i for i in range(1, 13)}
PC_CODES = {
    "m01": "sku-soup-perilla", "m02": "sku-fish-mackerel", "m03": "sku-soup-shrimp", "m04": "sku-porridge-abalone",
    "m05": "sku-porridge-pumpkin", "m06": "sku-fish-flounder", "m07": "sku-soup-doenjang", "m08": "sku-meat-chicken",
    "m09": "sku-meat-bulgogi", "m10": "sku-rice-shrimp", "m11": "sku-noodle-banquet", "m12": "sku-soup-mushroom",
}


class AdapterError(Exception):
    """플랫폼이 주문을 받지 않았다."""


def _step_index(created_at, now, times):
    e = (now - created_at) / 1000
    idx = 0
    for i, t in enumerate(times):
        if e >= t:
            idx = i
    return idx


def _cancelled(order):
    return bool(order and (order.get("cancelled") or order.get("cancelledAt")))


def _to36(n):
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0:
        return "0"
    s = ""
    while n:
        n, r = divmod(n, 36)
        s = digits[r] + s
    return s


class BaseAdapter:
    id = ""
    label = ""
    codes = {}

    def __init__(self, menus, log=None):
        self.catalog = [(m["id"], self.codes[m["id"]], m["name"], m["price"], m.get("available") is not False)
                        for m in menus if m["id"] in self.codes]
        self.log = log

    def _log(self, op, request, response):
        if self.log:
            self.log(self.id, op, request, response)
        return response

    def _by_menu(self, menu_id):
        for c in self.catalog:
            if c[0] == menu_id:
                return c
        return None

    def _by_code(self, code):
        for c in self.catalog:
            if c[1] == code:
                return c
        return None


class PaAdapter(BaseAdapter):
    """가 배달앱: {items:[{itemCode,title,priceWon}]}, 주문번호 "PA-<ms>", 상태 영문 대문자 코드."""
    id, label, codes = "pa", "가 배달앱", PA_CODES
    STATES = ["ACCEPTED", "COOKING", "RIDER_PICKUP", "DELIVERED"]
    TO = {"ACCEPTED": "received", "COOKING": "cooking", "RIDER_PICKUP": "delivering", "DELIVERED": "arrived", "CANCELED": "cancelled"}

    def raw_list_menus(self):
        return {"items": [{"itemCode": c[1], "title": c[2], "priceWon": c[3]} for c in self.catalog if c[4]]}

    def raw_place_order(self, req):
        c = self._by_menu(req["menuId"])
        if not c or not c[4]:
            raise AdapterError("가 배달앱: 팔지 않는 메뉴예요 " + str(req["menuId"]))
        return {"orderNo": "PA-" + str(req["createdAt"])}

    def raw_fetch_status(self, ref, now, times):
        if ref["canceled"]:
            return {"state": "CANCELED"}
        return {"state": self.STATES[_step_index(ref["createdAt"], now, times)]}

    def raw_cancel(self, ref, now, times):
        if ref["canceled"]:
            return {"result": "REJECTED"}
        return {"result": "OK" if _step_index(ref["createdAt"], now, times) == 0 else "REJECTED"}

    def _ref(self, o):
        return {"orderNo": o.get("platformOrderId"), "createdAt": o["createdAt"], "canceled": _cancelled(o)}

    def get_menus(self):
        r = self._log("listMenus", None, self.raw_list_menus())
        return [{"menuId": self._by_code(it["itemCode"])[0], "name": it["title"], "price": it["priceWon"]} for it in r["items"]]

    def create_order(self, req):
        try:
            r = self.raw_place_order(req)
        except AdapterError as e:
            self._log("placeOrder", req, {"error": str(e)})
            raise
        self._log("placeOrder", req, r)
        return {"platformOrderId": r["orderNo"]}

    def get_status(self, order, now, times):
        return self.TO[self.raw_fetch_status(self._ref(order), now, times)["state"]]

    def cancel_order(self, order, now, times):
        ref = self._ref(order)
        r = self._log("cancel", ref, self.raw_cancel(ref, now, times))
        return {"ok": r["result"] == "OK"}


class PbAdapter(BaseAdapter):
    """나 배달앱: {data:{menu_list:[{no,nm,amt}]}}, 주문번호 숫자, 상태 {step:1~4, canceled}."""
    id, label, codes = "pb", "나 배달앱", PB_CODES
    STEP_TO = {1: "received", 2: "cooking", 3: "delivering", 4: "arrived"}

    def raw_list_menus(self):
        return {"data": {"menu_list": [{"no": c[1], "nm": c[2], "amt": c[3]} for c in self.catalog if c[4]]}}

    def raw_place_order(self, req):
        c = self._by_menu(req["menuId"])
        if not c or not c[4]:
            return {"code": 409, "message": "SOLD_OUT"}
        return {"code": 200, "order_id": req["createdAt"] % 1000000000}

    def raw_fetch_status(self, ref, now, times):
        return {"step": 1 if ref["canceled"] else _step_index(ref["createdAt"], now, times) + 1, "canceled": bool(ref["canceled"])}

    def raw_cancel(self, ref, now, times):
        ok = (not ref["canceled"]) and _step_index(ref["createdAt"], now, times) == 0
        return {"code": 200 if ok else 400}

    def _ref(self, o):
        return {"order_id": int(o.get("platformOrderId") or 0), "createdAt": o["createdAt"], "canceled": _cancelled(o)}

    def get_menus(self):
        r = self._log("listMenus", None, self.raw_list_menus())
        return [{"menuId": self._by_code(it["no"])[0], "name": it["nm"], "price": it["amt"]} for it in r["data"]["menu_list"]]

    def create_order(self, req):
        r = self._log("placeOrder", req, self.raw_place_order(req))
        if r["code"] != 200:
            raise AdapterError("나 배달앱: 주문을 받지 못했어요 " + r["message"])
        return {"platformOrderId": str(r["order_id"])}

    def get_status(self, order, now, times):
        r = self.raw_fetch_status(self._ref(order), now, times)
        return "cancelled" if r["canceled"] else self.STEP_TO[r["step"]]

    def cancel_order(self, order, now, times):
        ref = self._ref(order)
        r = self._log("cancel", ref, self.raw_cancel(ref, now, times))
        return {"ok": r["code"] == 200}


class PcAdapter(BaseAdapter):
    """다 배달앱: [{sku, label:{ko}, price:{value,currency}}], 주문번호 "nc_<36진수>", 상태 {data:{progress}}."""
    id, label, codes = "pc", "다 배달앱", PC_CODES
    PROGRESS = ["PLACED", "PREPARING", "ON_THE_WAY", "COMPLETED"]
    TO = {"PLACED": "received", "PREPARING": "cooking", "ON_THE_WAY": "delivering", "COMPLETED": "arrived", "VOID": "cancelled"}

    def raw_list_menus(self):
        return [{"sku": c[1], "label": {"ko": c[2]}, "price": {"value": c[3], "currency": "KRW"}} for c in self.catalog if c[4]]

    def raw_place_order(self, req):
        c = self._by_menu(req["menuId"])
        if not c or not c[4]:
            return {"ok": False, "error": {"reason": "unavailable_item"}}
        return {"ok": True, "result": {"reference": "nc_" + _to36(int(req["createdAt"]))}}

    def raw_fetch_status(self, ref, now, times):
        return {"data": {"progress": "VOID" if ref["canceled"] else self.PROGRESS[_step_index(ref["createdAt"], now, times)]}}

    def raw_cancel(self, ref, now, times):
        ok = (not ref["canceled"]) and _step_index(ref["createdAt"], now, times) == 0
        return {"ok": ok, "result": {"voided": True} if ok else None}

    def _ref(self, o):
        return {"reference": o.get("platformOrderId"), "createdAt": o["createdAt"], "canceled": _cancelled(o)}

    def get_menus(self):
        r = self._log("listMenus", None, self.raw_list_menus())
        return [{"menuId": self._by_code(it["sku"])[0], "name": it["label"]["ko"], "price": it["price"]["value"]} for it in r]

    def create_order(self, req):
        r = self._log("placeOrder", req, self.raw_place_order(req))
        if not r["ok"]:
            raise AdapterError("다 배달앱: 주문을 받지 못했어요 " + r["error"]["reason"])
        return {"platformOrderId": r["result"]["reference"]}

    def get_status(self, order, now, times):
        return self.TO[self.raw_fetch_status(self._ref(order), now, times)["data"]["progress"]]

    def cancel_order(self, order, now, times):
        ref = self._ref(order)
        r = self._log("cancel", ref, self.raw_cancel(ref, now, times))
        return {"ok": r["ok"] is True}


ADAPTER_CLASSES = {"pa": PaAdapter, "pb": PbAdapter, "pc": PcAdapter}


def make_adapters(menus, platforms, log=None):
    """platforms.json 의 id 마다 어댑터를 만든다. 모르는 id 는 오류."""
    out = {}
    for p in platforms:
        cls = ADAPTER_CLASSES.get(p["id"])
        if not cls:
            raise ValueError("어댑터가 없는 플랫폼이에요: " + p["id"])
        out[p["id"]] = cls(menus, log)
    return out
