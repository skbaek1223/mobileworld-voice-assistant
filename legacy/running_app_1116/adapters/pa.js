/* 밥마중 플랫폼 어댑터 — "가 배달앱" (연습용 모의 배달앱, 실제 서비스와 연결되지 않음)
 * 공통 인터페이스(screens.md 10-4): getMenus → createOrder → getStatus → cancelOrder
 * raw.* 는 이 모의 플랫폼의 "원래" 응답 형식이다. 영문 대문자 상태 코드, {items:[{itemCode,title,priceWon}]} 메뉴 형식.
 * 단계 시각은 mock_api 의 STATUS_TIMES_SEC 를 인자(times)로 받는다(여기에 시각 상수를 두지 않는다).
 * 브라우저: window.NeulbabAdapters.pa / node: module.exports */
(function (root) {
  "use strict";
  /* 밥마중 메뉴 id ↔ 이 플랫폼 상품 코드 (메뉴·가격·판매 여부는 data/menus.json 과 같다) */
  var CATALOG = [
    ["m01", "PA-1001", "들깨미역국 정식", 8500, true], ["m02", "PA-1002", "고등어구이 정식", 9500, true],
    ["m03", "PA-1003", "새우탕 정식", 9000, true], ["m04", "PA-1004", "전복죽", 10000, true],
    ["m05", "PA-1005", "단호박죽", 7000, true], ["m06", "PA-1006", "가자미조림 정식", 9800, true],
    ["m07", "PA-1007", "된장찌개 정식", 8000, true], ["m08", "PA-1008", "닭가슴살 채소찜", 9200, true],
    ["m09", "PA-1009", "소불고기 정식", 11000, true], ["m10", "PA-1010", "새우볶음밥", 8000, false],
    ["m11", "PA-1011", "잔치국수", 7000, true], ["m12", "PA-1012", "버섯두부전골", 9000, false]
  ];
  var STATES = ["ACCEPTED", "COOKING", "RIDER_PICKUP", "DELIVERED"];
  var TO_NEULBAB = { ACCEPTED: "received", COOKING: "cooking", RIDER_PICKUP: "delivering", DELIVERED: "arrived", CANCELED: "cancelled" };

  function stepIndex(createdAt, now, times) {
    var e = (now - createdAt) / 1000, idx = 0;
    for (var i = 0; i < times.length; i++) if (e >= times[i]) idx = i;
    return idx;
  }
  function cancelled(order) { return !!(order && (order.cancelled || order.cancelledAt)); }

  var raw = {
    listMenus: function () {
      return { items: CATALOG.filter(function (c) { return c[4]; })
        .map(function (c) { return { itemCode: c[1], title: c[2], priceWon: c[3] }; }) };
    },
    placeOrder: function (req) {
      var c = CATALOG.filter(function (x) { return x[0] === req.menuId; })[0];
      if (!c || !c[4]) throw new Error("가 배달앱: 팔지 않는 메뉴예요 " + req.menuId);
      return { orderNo: "PA-" + req.createdAt };
    },
    fetchStatus: function (ref, now, times) {
      if (ref.canceled) return { state: "CANCELED" };
      return { state: STATES[stepIndex(ref.createdAt, now, times)] };
    },
    cancel: function (ref, now, times) {
      if (ref.canceled) return { result: "REJECTED" };
      return { result: stepIndex(ref.createdAt, now, times) === 0 ? "OK" : "REJECTED" };
    }
  };

  function ref(order) { return { orderNo: order.platformOrderId, createdAt: order.createdAt, canceled: cancelled(order) }; }

  var adapter = {
    id: "pa", label: "가 배달앱", raw: raw,
    getMenus: function () {
      return raw.listMenus().items.map(function (it) {
        var c = CATALOG.filter(function (x) { return x[1] === it.itemCode; })[0];
        return { menuId: c[0], name: it.title, price: it.priceWon };
      });
    },
    createOrder: function (req) { return { platformOrderId: raw.placeOrder(req).orderNo }; },
    getStatus: function (order, now, times) { return TO_NEULBAB[raw.fetchStatus(ref(order), now, times).state]; },
    cancelOrder: function (order, now, times) { return { ok: raw.cancel(ref(order), now, times).result === "OK" }; }
  };

  if (root) { root.NeulbabAdapters = root.NeulbabAdapters || {}; root.NeulbabAdapters.pa = adapter; }
  if (typeof module !== "undefined") module.exports = adapter;
})(typeof window !== "undefined" ? window : null);
