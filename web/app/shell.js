/* 밥마중 v6 — 일반·보호자 화면의 뼈대(머리줄·아래 내비게이션·로그인 확인·이벤트 폴링) (T030) */
import { BM, html, raw, icon, empty, navItems, applyUi, applyUiCached, startEvents, toLogin, toast, sheet, errMsg, $ } from "./bm-ui.js";
import { createRouter, settle } from "./router.js";

export async function bootShell(cfg) {
  /* cfg: { role, slot, nav: [{key,label,icon,href}], navKey(path), buildRoutes(S), onEvents(evs,S), counts(S) → {key: n}, proxy: bool } */
  applyUiCached();
  BM.onAuthRequired = (e) => toLogin(cfg.role, e);
  const root = document.getElementById("app");
  const S = { role: cfg.role, _me: null, _proxy: null, counts: {} };
  S.me = () => S._me;
  S.proxy = () => S._proxy;
  if (cfg.proxy) {
    try { S._proxy = JSON.parse(sessionStorage.getItem("bm_proxy") || "null"); } catch (e) { S._proxy = null; }
  }
  S.setProxy = (u) => {
    S._proxy = u;
    try { if (u) sessionStorage.setItem("bm_proxy", JSON.stringify(u)); else sessionStorage.removeItem("bm_proxy"); } catch (e) { /* */ }
    paintChrome();
  };

  /* 시험 띠 문구는 서버(meta)가 정한다 */
  const meta = await settle(BM.api("GET", "/api/meta", undefined, { noRedirect: true }));
  const testNotice = meta.ok ? meta.data.test_notice : "테스트 서비스예요. 실제 결제와 배달은 이루어지지 않아요.";

  /* 모든 화면 공통 푸터: 처리방침·약관·환불 정책 + 시연용 안내(T034) */
  const legalFoot = raw(`<footer class="bm-footer bm-legal-foot bm-caption" data-legal-foot><span class="bm-legal-foot__note">테스트 결제·시연용 서비스예요. 실제 결제와 배달은 이루어지지 않아요.</span><a class="bm-link" href="/shared/legal/privacy.html">개인정보 처리방침</a><span class="bm-legal-foot__sep" aria-hidden="true"> · </span><a class="bm-link" href="/shared/legal/terms.html">이용약관</a><span class="bm-legal-foot__sep" aria-hidden="true"> · </span><a class="bm-link" href="/shared/legal/refund.html">환불 정책</a><span class="bm-legal-foot__sep" aria-hidden="true"> · </span><a class="bm-link" href="#/credits">사진 출처</a><span class="bm-legal-foot__sep" aria-hidden="true"> · </span><a class="bm-link" href="/?stay=1">처음 화면</a></footer>`);

  let me;
  try { me = await BM.api("GET", "/api/me", undefined, { noRedirect: true }); }
  catch (err) {
    if (err.status === 401) { toLogin(cfg.role, err); return; }
    root.innerHTML = String(html`<p class="bm-teststrip">${testNotice}</p><main class="bm-page">${empty("연결이 끊겼어요", errMsg(err), { label: "다시 해 보기", href: location.href })}</main>${legalFoot}`);
    return;
  }
  if (me.user.role !== cfg.role) {
    root.innerHTML = String(html`<p class="bm-teststrip">${testNotice}</p><main class="bm-page bm-page--phone"><div class="bm-state"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
      <h1 class="bm-state__title">이 화면은 ${cfg.role === "guardian" ? "보호자" : "일반 사용자"}용이에요</h1><p class="bm-state__desc">지금은 ${me.user.display_name}님(${me.user.role})으로 들어와 있어요.</p>
      <a class="bm-btn bm-btn--primary" href="${me.user.home_path}">내 화면으로 가기</a><button type="button" class="bm-btn" id="sw-out">로그아웃하고 다시 들어가기</button></div></main>${legalFoot}`);
    $("#sw-out").addEventListener("click", async () => { await settle(BM.api("POST", "/api/auth/logout")); location.href = `/?role=${cfg.role}&login=1`; });
    return;
  }
  S._me = me;
  applyUi(me.ui_settings);

  root.innerHTML = String(html`<div class="bm-shell bm-shell--nav">
    <p class="bm-teststrip">${testNotice}</p>
    <header class="bm-topbar bm-topbar--sticky" id="topbar"></header>
    <div id="proxybar"></div>
    <main class="bm-page" id="view" tabindex="-1"></main>
    <div class="bm-dock bm-dock--nav"><nav class="bm-bottom-nav" aria-label="주 메뉴" id="bottomnav"></nav></div>
    ${legalFoot}
  </div>`);
  const view = $("#view");

  function paintChrome(route) {
    const path = route ? route.path : (location.hash.replace(/^#/, "").split("?")[0] || "/");
    const key = cfg.navKey(path);
    const items = cfg.nav.map((n) => ({ ...n, count: S.counts[n.key] || 0 }));
    $("#bottomnav").innerHTML = String(html`${navItems(items, key)}`);
    const cartN = S.counts.cart || 0;
    $("#topbar").innerHTML = String(html`<a class="bm-topbar__brand" href="#/"><img src="/shared/brand/logo-mark.svg" alt="">밥마중</a>
      ${cfg.role === "guardian" ? html`<span class="bm-badge bm-badge--role-guardian">보호자</span>` : ""}
      <nav class="bm-topnav" aria-label="주 메뉴(넓은 화면)">${navItems(items, key)}</nav>
      <div class="bm-topbar__actions">
        <a class="bm-icon-btn" href="#/search">${icon("search")}<span class="bm-label-auto">찾기</span></a>
        <a class="bm-icon-btn" href="#/notifications">${icon("bell")}<span class="bm-label-auto">알림</span>${S.counts.notif ? html`<span class="bm-icon-btn__count">${S.counts.notif}<span class="bm-sr-only">개 안 읽음</span></span>` : ""}</a>
        <a class="bm-icon-btn" href="#/cart">${icon("cart")}<span class="bm-label-auto">장바구니</span>${cartN ? html`<span class="bm-icon-btn__count">${cartN}<span class="bm-sr-only">개 담김</span></span>` : ""}</a>
      </div>`);
    const p = S.proxy();
    $("#proxybar").innerHTML = p ? String(html`<div class="bm-proxybar" role="status"><span>${icon("family")} ${p.display_name}님 대신 주문 중</span><button type="button" class="bm-btn bm-btn--sm" id="proxy-stop">그만하기</button></div>`) : "";
    const stop = $("#proxy-stop");
    if (stop) stop.addEventListener("click", async () => {
      if (await sheet({ title: "대신 주문을 그만할까요?", desc: "장바구니는 그 가족 것으로 남아 있어요. 이제부터는 내 주문으로 돌아가요.", confirm: "그만하기" })) { S.setProxy(null); refreshCounts(); router.refresh(); }
    });
  }

  async function refreshCounts() {
    const fu = S.proxy() ? "?for_user_id=" + S.proxy().user_id : "";
    const [n, c, extra] = await Promise.all([
      settle(BM.api("GET", "/api/notifications?unread=true&limit=1", undefined, { noRedirect: true })),
      settle(BM.api("GET", "/api/cart" + fu, undefined, { noRedirect: true })),
      cfg.counts ? settle(cfg.counts(S)) : Promise.resolve({ ok: false }),
    ]);
    S.counts.notif = n.ok ? n.data.unread_count || 0 : 0;
    S.counts.cart = c.ok && c.data.cart ? (c.data.cart.items || []).reduce((s, i) => s + i.quantity, 0) : 0;
    if (extra.ok && extra.data) Object.assign(S.counts, extra.data);
    paintChrome(router.current());
  }
  S.chrome = refreshCounts;

  const routes = cfg.buildRoutes(S);
  routes.push(["404", () => ({ title: "없는 화면", render: () => html`<h1 class="bm-sr-only">없는 화면</h1>${empty("없는 화면이에요", "주소를 다시 확인해 주세요.", { label: "홈으로", href: "#/" })}` })]);
  const router = createRouter({ view, routes, onRoute: (ctx) => paintChrome(ctx) });
  S.router = router;

  /* 결제창에서 돌아왔을 때(주소에 주문 번호가 붙어 오면 그 주문으로) */
  const sp = new URLSearchParams(location.search);
  const back = sp.get("order") || sp.get("order_id");
  const payId = sp.get("payment");
  if (back || payId) history.replaceState(null, "", location.pathname + location.hash);
  if (back && back.startsWith("ord_") && !location.hash) location.hash = `#/order/${back}`;
  else if (payId && payId.startsWith("pay_") && !location.hash) {
    const pr = await settle(BM.api("GET", `/api/payments/${payId}`, undefined, { noRedirect: true }));
    if (pr.ok && pr.data.payment && pr.data.payment.order_id) location.hash = pr.data.payment.status === "paid" ? `#/order/${pr.data.payment.order_id}` : `#/pay/${pr.data.payment.order_id}`;
    if (sp.get("result") === "paid") toast("테스트 결제를 마쳤어요");
    else if (sp.get("result")) toast("결제하지 못했어요. 돈은 나가지 않았어요.");
  }

  await router.start();
  refreshCounts();
  /* 별점 요청(D32): 처음 열 때 GET /api/reviews/pending, 이후 review.prompt 이벤트 */
  settle(BM.api("GET", "/api/reviews/pending", undefined, { noRedirect: true })).then((r) => {
    if (!r.ok) return;
    const list = (r.data.orders || r.data.pending || r.data.items || []).map(normPending).filter((x) => x.order_id && !laterHas(x.order_id));
    if (list.length) reviewPrompt(list[0]);
  });
  startEvents((evs) => {
    const rp = evs.find((e) => e.type === "review.prompt");
    if (rp) reviewPrompt(normPending(rp.payload || {}));
    router.event(evs);
    refreshCounts();
    if (cfg.onEvents) cfg.onEvents(evs, S);
  });
  return S;
}
/* ───── 별점 요청 시트(D32): 별 0~5 + 글(골라도 됨) + 나중에 하기 ───── */
const normPending = (x) => ({ order_id: x.order_id || x.id, name: (x.menu_names && x.menu_names.join(", ")) || (x.items && x.items.map((i) => i.name).join(", ")) || x.menu_name || "",
  restaurant: (x.restaurant && x.restaurant.name) || x.restaurant_name || "", is_demo: !!((x.restaurant && x.restaurant.is_demo) || x.is_demo), body: x.can_write_body !== false });
const LATER = "bm_review_later";
const laterGet = () => { try { return JSON.parse(sessionStorage.getItem(LATER) || "[]"); } catch (e) { return []; } };
const laterHas = (id) => laterGet().includes(String(id));
const laterAdd = (id) => { try { sessionStorage.setItem(LATER, JSON.stringify([...laterGet(), String(id)].slice(-30))); } catch (e) { /* 보조 저장 */ } };
let prompting = false;
async function reviewPrompt(p) {
  if (!p.order_id || laterHas(p.order_id) || prompting) return;
  /* 다른 확인 시트가 열려 있으면 끊지 않고 알림만(알림 화면·주문 화면에서 다시 할 수 있다) */
  if (document.querySelector(".bm-sheet-host")) { toast("별점 주기 요청이 왔어요. 알림에서 볼 수 있어요."); return; }
  prompting = true;
  const fd = await sheet({
    title: `방금 드신 ${p.name || "음식"} 어떠셨어요?`,
    desc: p.restaurant ? `${p.restaurant}${p.is_demo ? " (데모 가게)" : ""}` : "",
    body: html`<fieldset class="bm-field bm-fieldset" data-field="rating"><legend class="bm-label">별점(0~5개)</legend><div class="bm-segment" role="radiogroup">
      ${[0, 1, 2, 3, 4, 5].map((n) => html`<label class="bm-seg-radio"><input type="radio" name="rating" value="${n}"><span>${n}개</span></label>`)}</div>
      <p class="bm-hint">0개는 별로였어요, 5개는 아주 좋았어요.</p></fieldset>
      ${p.body ? html`<div class="bm-field"><label class="bm-label" for="rp-body">한마디(골라도 돼요)</label><textarea class="bm-textarea" id="rp-body" name="body" maxlength="1000"></textarea></div>` : ""}
      ${p.is_demo ? html`<p class="bm-caption">데모 가게 별점은 '데모 리뷰'로 표시돼요.</p>` : ""}`,
    confirm: "별점 주기", cancel: "나중에 하기",
    validate: (f) => (f.get("rating") == null ? "별을 골라 주세요(0개도 고를 수 있어요)." : ""),
  });
  prompting = false;
  if (!fd) { laterAdd(p.order_id); return; }
  try {
    await BM.api("POST", `/api/orders/${p.order_id}/review`, { rating: Number(fd.get("rating")), body: (fd.get("body") || "").trim() || undefined });
    toast("별점을 남겼어요. 고맙습니다");
  } catch (err) {
    laterAdd(p.order_id);
    toast(err.code === "review_exists" ? "이미 별점을 남긴 주문이에요" : errMsg(err));
  }
}
export { raw };
