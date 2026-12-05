/* 밥마중 플랫폼 어댑터 — "나 배달앱" (연습용 모의 배달앱, 실제 서비스와 연결되지 않음)
 * 원래 형식: 메뉴 {data:{menu_list:[{no,nm,amt}]}}, 주문번호는 숫자 글자, 상태 {step:1~4, canceled:bool}.
 * 어댑터가 밥마중 형식(getMenus/createOrder/getStatus/cancelOrder)으로 바꾼다. 단계 시각은 인자 times 로 받는다.
 * 브라우저: window.NeulbabAdapters.pb / node: module.exports */
(function (root) {
  "use strict";
  /* [밥마중 id, 상품 번호(숫자), 이름, 가격, 판매 중] — data/menus.json 과 같다 */
  var CATALOG = [
    ["m01", 501, "들깨미역국 정식", 8500, true], ["m02", 502, "고등어구이 정식", 9500, true],
    ["m03", 503, "새우탕 정식", 9000, true], ["m04", 504, "전복죽", 10000, true],
    ["m05", 505, "단호박죽", 7000, true], ["m06", 506, "가자미조림 정식", 9800, true],
    ["m07", 507, "된장찌개 정식", 8000, true], ["m08", 508, "닭가슴살 채소찜", 9200, true],
    ["m09", 509, "소불고기 정식", 11000, true], ["m10", 510, "새우볶음밥", 8000, false],
    ["m11", 511, "잔치국수", 7000, true], ["m12", 512, "버섯두부전골", 9000, false]
  ];
  var STEP_TO_NEULBAB = { 1: "received", 2: "cooking", 3: "delivering", 4: "arrived" };

  function step(createdAt, now, times) {
    var e = (now - createdAt) / 1000, idx = 0;
    for (var i = 0; i < times.length; i++) if (e >= times[i]) idx = i;
    return idx + 1;
  }
  function cancelled(order) { return !!(order && (order.cancelled || order.cancelledAt)); }

  var raw = {
    listMenus: function () {
      return { data: { menu_list: CATALOG.filter(function (c) { return c[4]; })
        .map(function (c) { return { no: c[1], nm: c[2], amt: c[3] }; }) } };
    },
    placeOrder: function (req) {
      var c = CATALOG.filter(function (x) { return x[0] === req.menuId; })[0];
      if (!c || !c[4]) return { code: 409, message: "SOLD_OUT" };
      return { code: 200, order_id: req.createdAt % 1000000000 };
    },
    fetchStatus: function (ref, now, times) {
      return { step: ref.canceled ? 1 : step(ref.createdAt, now, times), canceled: !!ref.canceled };
    },
    cancel: function (ref, now, times) {
      var ok = !ref.canceled && step(ref.createdAt, now, times) === 1;
      return { code: ok ? 200 : 400 };
    }
  };

  function ref(order) { return { order_id: Number(order.platformOrderId), createdAt: order.createdAt, canceled: cancelled(order) }; }

  var adapter = {
    id: "pb", label: "나 배달앱", raw: raw,
    getMenus: function () {
      return raw.listMenus().data.menu_list.map(function (it) {
        var c = CATALOG.filter(function (x) { return x[1] === it.no; })[0];
        return { menuId: c[0], name: it.nm, price: it.amt };
      });
    },
    createOrder: function (req) {
      var r = raw.placeOrder(req);
      if (r.code !== 200) throw new Error("나 배달앱: 주문을 받지 못했어요 " + r.message);
      return { platformOrderId: String(r.order_id) };
    },
    getStatus: function (order, now, times) {
      var r = raw.fetchStatus(ref(order), now, times);
      return r.canceled ? "cancelled" : STEP_TO_NEULBAB[r.step];
    },
    cancelOrder: function (order, now, times) { return { ok: raw.cancel(ref(order), now, times).code === 200 }; }
  };

  if (root) { root.NeulbabAdapters = root.NeulbabAdapters || {}; root.NeulbabAdapters.pb = adapter; }
  if (typeof module !== "undefined") module.exports = adapter;
})(typeof window !== "undefined" ? window : null);
