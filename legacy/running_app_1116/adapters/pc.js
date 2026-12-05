/* 밥마중 플랫폼 어댑터 — "다 배달앱" (연습용 모의 배달앱, 실제 서비스와 연결되지 않음)
 * 원래 형식: 메뉴는 배열 [{sku, label:{ko}, price:{value,currency}}], 주문번호 "nc_" + 36진수,
 * 상태 {data:{progress:"PLACED|PREPARING|ON_THE_WAY|COMPLETED|VOID"}}. 단계 시각은 인자 times 로 받는다.
 * 브라우저: window.NeulbabAdapters.pc / node: module.exports */
(function (root) {
  "use strict";
  /* [밥마중 id, sku, 이름, 가격, 판매 중] — data/menus.json 과 같다 */
  var CATALOG = [
    ["m01", "sku-soup-perilla", "들깨미역국 정식", 8500, true], ["m02", "sku-fish-mackerel", "고등어구이 정식", 9500, true],
    ["m03", "sku-soup-shrimp", "새우탕 정식", 9000, true], ["m04", "sku-porridge-abalone", "전복죽", 10000, true],
    ["m05", "sku-porridge-pumpkin", "단호박죽", 7000, true], ["m06", "sku-fish-flounder", "가자미조림 정식", 9800, true],
    ["m07", "sku-soup-doenjang", "된장찌개 정식", 8000, true], ["m08", "sku-meat-chicken", "닭가슴살 채소찜", 9200, true],
    ["m09", "sku-meat-bulgogi", "소불고기 정식", 11000, true], ["m10", "sku-rice-shrimp", "새우볶음밥", 8000, false],
    ["m11", "sku-noodle-banquet", "잔치국수", 7000, true], ["m12", "sku-soup-mushroom", "버섯두부전골", 9000, false]
  ];
  var PROGRESS = ["PLACED", "PREPARING", "ON_THE_WAY", "COMPLETED"];
  var TO_NEULBAB = { PLACED: "received", PREPARING: "cooking", ON_THE_WAY: "delivering", COMPLETED: "arrived", VOID: "cancelled" };

  function stepIndex(createdAt, now, times) {
    var e = (now - createdAt) / 1000, idx = 0;
    for (var i = 0; i < times.length; i++) if (e >= times[i]) idx = i;
    return idx;
  }
  function cancelled(order) { return !!(order && (order.cancelled || order.cancelledAt)); }

  var raw = {
    listMenus: function () {
      return CATALOG.filter(function (c) { return c[4]; })
        .map(function (c) { return { sku: c[1], label: { ko: c[2] }, price: { value: c[3], currency: "KRW" } }; });
    },
    placeOrder: function (req) {
      var c = CATALOG.filter(function (x) { return x[0] === req.menuId; })[0];
      if (!c || !c[4]) return { ok: false, error: { reason: "unavailable_item" } };
      return { ok: true, result: { reference: "nc_" + req.createdAt.toString(36) } };
    },
    fetchStatus: function (ref, now, times) {
      return { data: { progress: ref.canceled ? "VOID" : PROGRESS[stepIndex(ref.createdAt, now, times)] } };
    },
    cancel: function (ref, now, times) {
      var ok = !ref.canceled && stepIndex(ref.createdAt, now, times) === 0;
      return { ok: ok, result: ok ? { voided: true } : null };
    }
  };

  function ref(order) { return { reference: order.platformOrderId, createdAt: order.createdAt, canceled: cancelled(order) }; }

  var adapter = {
    id: "pc", label: "다 배달앱", raw: raw,
    getMenus: function () {
      return raw.listMenus().map(function (it) {
        var c = CATALOG.filter(function (x) { return x[1] === it.sku; })[0];
        return { menuId: c[0], name: it.label.ko, price: it.price.value };
      });
    },
    createOrder: function (req) {
      var r = raw.placeOrder(req);
      if (!r.ok) throw new Error("다 배달앱: 주문을 받지 못했어요 " + r.error.reason);
      return { platformOrderId: r.result.reference };
    },
    getStatus: function (order, now, times) { return TO_NEULBAB[raw.fetchStatus(ref(order), now, times).data.progress]; },
    cancelOrder: function (order, now, times) { return { ok: raw.cancel(ref(order), now, times).ok === true }; }
  };

  if (root) { root.NeulbabAdapters = root.NeulbabAdapters || {}; root.NeulbabAdapters.pc = adapter; }
  if (typeof module !== "undefined") module.exports = adapter;
})(typeof window !== "undefined" ? window : null);
