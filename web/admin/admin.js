/* 운영자 화면(T032, 화면 명세 A-01~A-07, 계약 19절 + 15·17절 일부). 모든 판단은 서버가 한다. 다른 사람 정보를 열면 서버가 접근 기록을 남긴다. */
(function () {
  "use strict";
  const { esc, icon, badge, TEST_BADGE } = UI;
  const $ = (s, r = document) => r.querySelector(s);
  const main = $("#main");
  const API = (m, p, b, o) => BM.api(m, p, b, o);
  const S = { me: null, tab: "metrics", sub: {}, rests: null };
  const TABS = [["metrics", "지표"], ["applications", "입점 심사"], ["restaurants", "음식점·메뉴"], ["orders", "주문"], ["payments", "결제"], ["failures", "장애·실패"],
    ["inquiries", "문의"], ["accounts", "계정·가족"], ["logs", "기록·개인정보"], ["settings", "운영 설정"]];
  const ORDER_ST = [["", "모든 상태"], ["awaiting_approval", "승인 기다림"], ["awaiting_payment", "결제 기다림"], ["paid", "결제 완료(접수 전)"], ["accepted", "접수"], ["cooking", "조리 중"], ["ready", "준비 끝"],
    ["delivering", "배달 중"], ["delivered", "도착"], ["picked_up", "가져감"], ["approval_rejected", "승인 거절"], ["approval_expired", "승인 시간 지남"], ["payment_failed", "결제 실패"], ["canceled", "취소"], ["store_rejected", "가게 거절"]];
  /* 운영자 취소 사유: 서버(admin_orders.CANCEL_REASONS) 기준 7개 */
  const CANCEL_REASONS = [["customer_request", "고객 요청"], ["store_issue", "가게 사정"], ["delivery_issue", "배달 문제"], ["payment_issue", "결제 문제"], ["duplicate", "중복 주문"], ["test_cleanup", "테스트 정리"], ["etc", "그 밖의 이유"]];
  const REASON_LABEL = Object.fromEntries(CANCEL_REASONS);
  const FAIL_ST = new Set(["approval_rejected", "approval_expired", "payment_failed", "canceled", "store_rejected"]);
  const ROLE = { general: "일반", senior: "어르신", child: "아동", guardian: "보호자", merchant: "가게", admin: "운영자" };
  const ROLE_BADGE = { senior: "role-senior", child: "role-child", guardian: "role-guardian" };
  const qs = (o) => { const p = Object.entries(o).filter(([, v]) => v !== "" && v != null && v !== false); return p.length ? "?" + p.map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&") : ""; };
  const won = (n) => (n == null ? "—" : BM.won(n));
  const stat = (label, v, unit, delta) => `<div class="bm-stat"><p class="bm-stat__label">${esc(label)}</p><p class="bm-stat__value ui-num">${esc(v ?? "—")}<span class="bm-stat__unit">${esc(unit || "")}</span></p>${delta || ""}</div>`;
  const panel = () => $("#panel");
  function table(cols, rows, rowAttr) {
    return `<div class="bm-table-wrap"><table class="bm-table bm-table--stack"><thead><tr>${cols.map((c) => `<th scope="col"${c.num ? ' class="is-num"' : ""}>${esc(c.label)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) =>
      `<tr${rowAttr ? " " + rowAttr(r) : ""}>${cols.map((c) => c.actions ? `<td><div class="bm-table__actions">${c.get(r)}</div></td>` : `<td data-label="${esc(c.label)}" class="${c.num ? "is-num" : ""}${c.strong ? " is-strong" : ""}">${c.get(r)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  /* 모양이 계약에 다 적히지 않은 줄(장애 기록 등)은 칸 이름 그대로 보인다 */
  function genericTable(rows) {
    const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))].slice(0, 8);
    return table(keys.map((k) => ({ label: k, get: (r) => { const v = r[k]; return esc(v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : /_at$/.test(k) ? UI.kstFull(v) : v); } })), rows);
  }
  const kv = (obj) => `<dl class="ui-kv">${Object.entries(obj || {}).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : v)}</dd>`).join("")}</dl>`;
  const periodRange = (p) => { const to = UI.kstDate(); return { from: p === "today" ? to : UI.addDays(to, p === "7d" ? -6 : -29), to }; };
  const dateFilters = (prefix, from, to) => `${UI.field(prefix + "_from", "시작 날짜", { type: "date", value: from || "" })}${UI.field(prefix + "_to", "끝 날짜", { type: "date", value: to || "" })}`;
  async function restaurantsList() {
    if (S.rests) return S.rests;
    try { S.rests = (await API("GET", "/api/admin/restaurants")).restaurants || []; } catch (e) { S.rests = []; }
    return S.rests;
  }

  /* ───────── 시작 ───────── */
  $("#logout").addEventListener("click", () => UI.logout());
  UI.boot({ role: "admin", mount: main, title: "운영자 들어가기", onReady: start });
  async function start(me) {
    S.me = me;
    $("#logout").hidden = false;
    $("#who").textContent = me.user.display_name + (me.user.is_demo ? " (데모)" : "");
    S.poller = UI.events({ onEvents, onStatus: (ok) => { const n = $("#conn"); if (n) n.hidden = ok; } });
    await S.poller.ready;
    main.innerHTML = `<h1 class="bm-sr-only">밥마중 운영 관리</h1>
      <p class="bm-notice bm-notice--danger" id="conn" role="alert" hidden>${icon("x-circle")}<span class="bm-notice__main"><span class="bm-notice__title">서버와 연결이 끊겼어요</span><span class="bm-notice__body">새 알림을 받지 못하고 있어요. 연결되면 저절로 다시 받아요.</span></span></p>
      <div class="ui-shell ui-shell--side"><nav class="bm-tabs ui-nav" role="tablist" aria-label="운영 메뉴" id="nav"></nav><section class="ui-panel" id="panel" aria-live="polite"></section></div>`;
    const h = location.hash.slice(1);
    S.tab = TABS.some(([v]) => v === h) ? h : "metrics";
    UI.tabs($("#nav"), TABS, S.tab, showTab);
    showTab(S.tab);
  }
  function showTab(v) {
    S.tab = v; history.replaceState(null, "", "#" + v);
    ({ metrics: pMetrics, applications: pApps, restaurants: pRests, orders: pOrders, payments: pPayments, failures: pFailures, inquiries: pInquiries, accounts: pAccounts, logs: pLogs, settings: pSettings })[v]();
  }
  function onEvents(evs) {
    const alerts = evs.filter((e) => e.type === "admin.alert" || e.notify);
    if (alerts.length) BM.toast(alerts[0].title || "새 운영 알림이 있어요");
    if (evs.some((e) => /^order\.|^payment\./.test(e.type)) && (S.tab === "orders" || S.tab === "payments" || S.tab === "metrics")) showTab(S.tab);
  }

  /* ───────── A-01 지표 ───────── */
  function pMetrics() {
    S.period = S.period || "today";
    panel().innerHTML = `<div class="bm-section-head"><h2 class="bm-h2">지표</h2><div class="bm-segment" role="group" aria-label="기간" id="per"></div></div>
      <p class="bm-notice bm-notice--demo">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">숫자는 모두 테스트 주문 기준이에요</span><span class="bm-notice__body">실제 결제·매출이 아니에요.</span></span></p>
      <div id="mt"></div><h3 class="bm-h3">가게별 주문·매출</h3><div id="mt-r"></div>`;
    UI.segment($("#per"), [["today", "오늘"], ["7d", "최근 7일"], ["30d", "최근 30일"]], S.period, (v) => { S.period = v; pMetrics(); });
    const { from, to } = periodRange(S.period);
    const el = $("#mt");
    UI.load(el, async () => {
      const cur = await API("GET", "/api/admin/metrics" + qs({ from, to }));
      let prev = null;
      if (S.period === "today") { const y = UI.addDays(to, -1); prev = await API("GET", "/api/admin/metrics" + qs({ from: y, to: y })).catch(() => null); }
      const inq = await API("GET", "/api/admin/inquiries").then((r) => (r.counts && r.counts.open != null ? r.counts.open : (r.inquiries || []).filter((q) => q.status === "open").length)).catch(() => null);
      return { cur, prev, inq };
    }, ({ cur, prev, inq }) => {
      const o = cur.orders || {}, a = cur.approvals || {}, p = cur.payments || {};
      const fails = (x) => { const b = (x && x.orders && x.orders.by_status) || {}; return ["payment_failed", "store_rejected", "approval_expired", "approval_rejected"].reduce((s, k) => s + (b[k] || 0), 0); };
      const delta = (now, before) => { if (before == null) return ""; const d = now - before; if (!d) return `<p class="bm-stat__delta">어제와 같아요</p>`; return `<p class="bm-stat__delta">${icon(d > 0 ? "chevron-up" : "chevron-down")}어제보다 ${Math.abs(d)}건 ${d > 0 ? "많아요" : "적어요"}</p>`; };
      const pendingApr = a.requested != null ? Math.max(0, (a.requested || 0) - (a.approved || 0) - (a.rejected || 0) - (a.expired || 0)) : null;
      if (!o.count && !p.paid_amount && !(cur.active_users)) {
        el.innerHTML = UI.stateEmpty("아직 모인 숫자가 없어요", "이 기간에는 주문이 없어요.");
      } else el.innerHTML = "";
      el.innerHTML += `<div class="bm-stats">${stat("주문", o.count ?? 0, "건", delta(o.count || 0, prev && prev.orders ? prev.orders.count || 0 : null))}${stat("주문 실패·거절", fails(cur), "건", delta(fails(cur), prev ? fails(prev) : null))}
        ${stat("승인 기다림(추정)", pendingApr, "건")}${stat("문의 대기", inq, "건")}${stat("완료", o.completed ?? 0, "건")}${stat("취소", o.canceled ?? 0, "건")}
        ${stat("결제 금액(테스트)", (p.paid_amount ?? 0).toLocaleString("ko-KR"), "원")}${stat("환불 금액(테스트)", (p.refunded_amount ?? 0).toLocaleString("ko-KR"), "원")}${stat("음성 주문", cur.voice_orders ?? 0, "건")}${stat("이용한 사람", cur.active_users ?? "—", "명")}</div>
        <h3 class="bm-h3">역할별 사용자</h3>${table([{ label: "역할", get: (r) => esc(ROLE[r[0]] || r[0]) }, { label: "사람 수", num: true, get: (r) => esc(r[1]) }], Object.entries(cur.users_by_role || {}))}
        <h3 class="bm-h3">상태별 주문</h3>${table([{ label: "상태", get: (r) => esc((ORDER_ST.find((x) => x[0] === r[0]) || [0, r[0]])[1]) }, { label: "건수", num: true, get: (r) => esc(r[1]) }], Object.entries(o.by_status || {}))}
        <p class="bm-caption">승인 기다림(추정) = 요청 − 승인 − 거절 − 시간 지남. 서버가 따로 주지 않아 화면에서 뺄셈한 값이에요.${cur.note ? " " + esc(cur.note) : ""}</p>`;
    }, "GET /api/admin/metrics");
    const er = $("#mt-r");
    UI.load(er, () => API("GET", "/api/admin/stats/restaurants" + qs({ from, to })), (r) => {
      const rows = r.rows || [];
      er.innerHTML = rows.length ? table([{ label: "가게", strong: true, get: (x) => esc(x.name) }, { label: "주문 수", num: true, get: (x) => esc(x.order_count) }, { label: "매출(테스트)", num: true, get: (x) => esc(won(x.gross_amount)) }, { label: "환불", num: true, get: (x) => esc(won(x.refund_amount)) }], rows) : UI.stateEmpty("아직 모인 숫자가 없어요", "");
    }, "GET /api/admin/stats/restaurants");
  }

  /* ───────── A-02 입점 심사 ───────── */
  function pApps() {
    S.sub.apps = S.sub.apps || "submitted";
    panel().innerHTML = `<h2 class="bm-h2">입점 심사</h2><p class="bm-caption">승인 전 가게는 손님 화면에 "입점 준비 중"으로만 보여요. 승인하면 가게가 '입점 진행 중'이 되고, 제휴(partner)로 바꾸는 것은 음식점 메뉴에서 근거 메모와 함께 해요.</p>
      <div class="bm-tabs" role="tablist" aria-label="심사 상태" id="ap-t"></div><div id="ap-l"></div>`;
    UI.tabs($("#ap-t"), [["submitted", "심사 기다림"], ["reviewing", "심사 중"], ["approved", "승인"], ["rejected", "반려"]], S.sub.apps, (v) => { S.sub.apps = v; loadApps(); });
    loadApps();
  }
  function loadApps() {
    const el = $("#ap-l");
    UI.load(el, () => API("GET", "/api/admin/merchant-applications" + qs({ status: S.sub.apps })), (r) => {
      const list = r.applications || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty(S.sub.apps === "submitted" ? "심사할 신청이 없어요" : "이 목록에는 신청이 없어요", ""); return; }
      el.innerHTML = table([{ label: "가게", strong: true, get: (a) => esc(a.business_name) }, { label: "신청자", get: (a) => esc(a.owner_name || "—") }, { label: "주소", get: (a) => esc(a.road_address || "—") },
        { label: "카테고리", get: (a) => esc(a.category || "—") }, { label: "신청일", get: (a) => esc(UI.kstFull(a.created_at)) }, { label: "상태", get: (a) => badge(a.status, a.status === "approved" ? "success" : a.status === "rejected" ? "danger" : "warning") },
        { actions: true, label: "처리", get: (a) => `<button type="button" class="bm-btn bm-btn--sm ${a.status === "submitted" || a.status === "reviewing" ? "bm-btn--primary" : ""}" data-ap="${a.id}">${a.status === "submitted" || a.status === "reviewing" ? "심사하기" : "자세히"}</button>` }], list);
      el.querySelectorAll("[data-ap]").forEach((b) => b.addEventListener("click", () => reviewApp(list.find((x) => String(x.id) === b.dataset.ap))));
    }, "GET /api/admin/merchant-applications");
  }
  async function reviewApp(a) {
    const open = a.status === "submitted" || a.status === "reviewing";
    const info = `<dl class="ui-kv"><dt>가게 이름</dt><dd>${esc(a.business_name)}</dd><dt>신청자</dt><dd>${esc(a.owner_name || "—")}</dd><dt>도로명 주소</dt><dd>${esc(a.road_address || "—")}</dd>
      <dt>연락처</dt><dd>${esc(a.phone ? UI.mask(a.phone) : "—")}</dd><dt>카테고리</dt><dd>${esc(a.category || "—")}</dd><dt>남긴 말</dt><dd>${esc(a.message || "—")}</dd><dt>연결할 조사 가게</dt><dd>${esc(a.restaurant_id || "없음(새 가게)")}</dd>${a.review_note ? `<dt>심사 메모</dt><dd>${esc(a.review_note)}</dd>` : ""}</dl>`;
    if (!open) return UI.sheet({ title: "입점 신청 " + a.business_name, body: info });
    const checks = ["가게 주소를 확인했어요", "메뉴·가격을 확인했어요", "사업자 확인 자료를 받았어요"];
    let decision = "approve";
    const r = await UI.sheet({ title: "입점 신청 심사", desc: "확인한 것만 체크해 주세요. 체크 내용과 메모가 심사 기록으로 남아요.",
      body: `${info}<fieldset class="bm-stack bm-stack--tight" style="border:0;padding:0;margin:0"><legend class="bm-label">확인 목록</legend>${checks.map((c, i) => `<label class="bm-check"><input type="checkbox" name="ck${i}"><span class="bm-check__box"></span><span>${esc(c)}</span></label>`).join("")}</fieldset>
        ${UI.field("src_url", "확인한 출처 주소(URL)", { type: "url" })}${UI.field("src_date", "확인 날짜", { type: "date", value: UI.kstDate() })}
        ${UI.field("note", "메모(반려할 때는 이유를 꼭 적어 주세요)", { type: "textarea" })}
        <div class="bm-field"><span class="bm-label" id="dc-l">결정</span><div class="bm-segment" role="group" aria-labelledby="dc-l" id="dc"></div></div>`,
      onOpen: (box) => UI.segment(box.querySelector("#dc"), [["approve", "승인"], ["reject", "반려"]], "approve", (v) => { decision = v; box.querySelector("[data-sheet-ok]").textContent = v === "approve" ? "승인하기" : "반려하기"; box.querySelector("[data-sheet-ok]").className = "bm-btn " + (v === "approve" ? "bm-btn--primary" : "bm-btn--danger-fill"); }),
      submit: { label: "승인하기", run: (box) => {
        const memo = UI.val(box, "note");
        if (decision === "reject" && !memo) throw Object.assign(new Error("반려 이유를 적어 주세요"), { fields: { note: "반려 이유를 적어 주세요" } });
        const parts = checks.map((c, i) => `${c.replace(/을 확인했어요|를 확인했어요|를 받았어요/, "")}: ${UI.val(box, "ck" + i) ? "확인" : "미확인"}`);
        const url = UI.val(box, "src_url"), d = UI.val(box, "src_date");
        if (url) parts.push("출처: " + url); if (d) parts.push("확인 날짜: " + d); if (memo) parts.push("메모: " + memo);
        return API("POST", `/api/admin/merchant-applications/${a.id}/${decision}`, { note: parts.join(" / ") });
      } } });
    if (r) { BM.toast(decision === "approve" ? "승인했어요" : "반려했어요"); S.rests = null; loadApps(); }
  }

  /* ───────── 음식점·메뉴 검증 ───────── */
  const R_ST = [["", "모든 상태"], ["candidate", "입점 준비 중(조사)"], ["contacted", "연락함"], ["onboarding", "입점 진행 중"], ["partner", "제휴"], ["demo", "데모"]];
  const V_ST = [["", "모든 검증 상태"], ["확인됨", "확인됨"], ["부분확인", "부분확인"], ["미확인", "미확인"]];
  function pRests() {
    const f = S.sub.rf = S.sub.rf || { status: "", verify_status: "", q: "" };
    panel().innerHTML = `<h2 class="bm-h2">음식점·메뉴 검증</h2>
      <form class="ui-filters" id="rf">${UI.selectField("status", "상태", R_ST, f.status)}${UI.selectField("verify_status", "검증 상태", V_ST, f.verify_status)}${UI.field("q", "이름 찾기", { type: "search", value: f.q })}<button type="submit" class="bm-btn">${icon("search")}찾기</button></form><div id="rl"></div>`;
    $("#rf").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.rf = { status: UI.val(t, "status"), verify_status: UI.val(t, "verify_status"), q: UI.val(t, "q") }; loadRests(); });
    loadRests();
  }
  function loadRests() {
    const el = $("#rl");
    UI.load(el, () => API("GET", "/api/admin/restaurants" + qs(S.sub.rf)), (r) => {
      const list = r.restaurants || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("조건에 맞는 음식점이 없어요", ""); return; }
      el.innerHTML = table([{ label: "번호", get: (x) => esc(x.id) }, { label: "가게", strong: true, get: (x) => esc(x.name) },
        { label: "상태", get: (x) => badge(x.status_label || x.status, x.status === "demo" ? "demo" : x.status === "partner" ? "success" : "prep") },
        { label: "운영자 승인", get: (x) => (x.admin_approved ? badge("승인", "success") : badge("미승인", "warning")) },
        { label: "검증", get: (x) => esc((x.source && x.source.verify_status) || x.verify_status || "—") },
        { label: "출처", get: (x) => (x.source && x.source.url ? `<a class="bm-link" href="${esc(x.source.url)}" target="_blank" rel="noopener noreferrer">출처</a> · ${esc(x.source.verified_date || "날짜 없음")}` : "—") },
        { actions: true, label: "처리", get: (x) => `<button type="button" class="bm-btn bm-btn--sm" data-re="${x.id}">${icon("edit")}고치기</button><button type="button" class="bm-btn bm-btn--sm" data-rm="${x.id}">메뉴 검증</button>` }], list);
      el.querySelectorAll("[data-re]").forEach((b) => b.addEventListener("click", () => editRest(list.find((x) => String(x.id) === b.dataset.re))));
      el.querySelectorAll("[data-rm]").forEach((b) => b.addEventListener("click", () => restMenus(list.find((x) => String(x.id) === b.dataset.rm))));
    }, "GET /api/admin/restaurants");
  }
  async function editRest(x) {
    const isDemo = x.status === "demo";
    const r = await UI.sheet({ title: x.name + " 정보 검증", desc: isDemo ? "데모 가게는 상태를 바꿀 수 없어요(시드로만 만들어요)." : "제휴(partner)로 바꾸려면 제휴 근거 메모가 꼭 있어야 해요.",
      body: `${isDemo ? "" : UI.selectField("status", "상태", R_ST.filter(([v]) => v && v !== "demo"), x.status)}
        ${UI.switchField("admin_approved", "운영자 승인(공개 화면 주문 가능 조건)", !!x.admin_approved, "승인함", "승인 안 함")}
        ${UI.selectField("verify_status", "정보 검증 상태", V_ST.slice(1), (x.source && x.source.verify_status) || x.verify_status || "미확인")}
        ${UI.field("source_notes", "출처·제휴 근거 메모", { type: "textarea", value: (x.source && x.source.notes) || "" })}`,
      submit: { label: "저장하기", run: (box) => {
        const body = {};
        if (!isDemo && UI.val(box, "status") !== x.status) body.status = UI.val(box, "status");
        if (UI.val(box, "admin_approved") !== !!x.admin_approved) body.admin_approved = UI.val(box, "admin_approved");
        body.verify_status = UI.val(box, "verify_status");
        const n = UI.val(box, "source_notes"); if (n) body.source_notes = n;
        return API("PATCH", "/api/admin/restaurants/" + x.id, body);
      } } });
    if (r) { BM.toast("저장했어요"); S.rests = null; loadRests(); }
  }
  async function restMenus(x) {
    UI.sheet({ title: x.name + " 메뉴 검증", desc: "메뉴마다 조사 출처와 확인 날짜를 보고 검증 상태를 정해요. 알레르기 재료를 모르면 '모름'으로 둬요.", body: `<div id="rmx">${UI.stateLoading(2)}</div>`, onOpen: (box) => {
      const el = box.querySelector("#rmx");
      UI.load(el, () => API("GET", `/api/admin/restaurants/${x.id}/menus`), (r) => {
        const list = r.menus || [];
        if (!list.length) { el.innerHTML = UI.stateEmpty("등록된 메뉴가 없어요", ""); return; }
        el.innerHTML = list.map((m) => `<form class="bm-card bm-stack bm-stack--tight" data-mv="${m.id}">
          <p class="bm-h3">${esc(m.name)} · ${esc(BM.won(m.price))}</p>
          <p class="bm-caption">${m.source && m.source.url ? `출처 <a class="bm-link" href="${esc(m.source.url)}" target="_blank" rel="noopener noreferrer">${esc(m.source.type || "링크")}</a> · 확인 ${esc(m.source.verified_date || "날짜 없음")}${m.source.price_note ? " · " + esc(m.source.price_note) : ""}` : "출처 없음"}</p>
          ${UI.selectField("verify_status", "검증 상태", V_ST.slice(1), (m.source && m.source.verify_status) || m.verify_status || "미확인")}
          ${UI.field("allergens", "알레르기 재료(쉼표로)", { value: (m.allergens || []).join(", ") })}
          <label class="bm-check"><input type="checkbox" name="al_unknown"${m.allergens == null ? " checked" : ""}><span class="bm-check__box"></span><span>알레르기 정보 모름</span></label>
          ${UI.switchField("is_available", "판매", m.is_available !== false, "판매 중", "판매 중지")}
          <button type="submit" class="bm-btn bm-btn--sm">이 메뉴 저장</button></form>`).join("");
        el.querySelectorAll("[data-mv]").forEach((f) => f.addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const body = { verify_status: UI.val(f, "verify_status"), is_available: UI.val(f, "is_available"),
            allergens: UI.val(f, "al_unknown") ? null : UI.val(f, "allergens").split(",").map((s) => s.trim()).filter(Boolean) };
          try { await UI.act(f.querySelector("button[type=submit]"), () => API("PATCH", "/api/admin/menus/" + f.dataset.mv, body), "메뉴를 저장했어요"); } catch (e) { /* 토스트 */ }
        }));
      }, "GET /api/admin/restaurants/{id}/menus");
    } });
  }

  /* ───────── A-03 주문 현황 ───────── */
  async function pOrders() {
    const f = S.sub.of = S.sub.of || { status: "", restaurant_id: "", from: "", to: "", refund_pending: false };
    panel().innerHTML = `<h2 class="bm-h2">주문 현황</h2><form class="ui-filters" id="of">${UI.selectField("status", "상태", ORDER_ST, f.status)}<div id="of-r"></div>${dateFilters("of", f.from, f.to)}
      <label class="bm-check"><input type="checkbox" name="refund_pending"${f.refund_pending ? " checked" : ""}><span class="bm-check__box"></span><span>환불 진행 중만</span></label><button type="submit" class="bm-btn">${icon("filter")}거르기</button></form>
      <div id="ol"></div><p class="bm-caption">모두 테스트 주문이에요.</p>`;
    restaurantsList().then((rs) => { const box = $("#of-r"); if (box) box.outerHTML = UI.selectField("restaurant_id", "가게", [["", "모든 가게"], ...rs.map((x) => [x.id, x.name])], f.restaurant_id); });
    $("#of").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.of = { status: UI.val(t, "status"), restaurant_id: UI.val(t, "restaurant_id") || "", from: UI.val(t, "of_from"), to: UI.val(t, "of_to"), refund_pending: UI.val(t, "refund_pending") }; loadOrders(); });
    loadOrders();
  }
  function orderBadge(o) { return badge(o.status_label || o.status, FAIL_ST.has(o.status) ? "danger" : o.is_active ? "brand" : "success"); }
  function loadOrders() {
    const el = $("#ol");
    UI.load(el, () => API("GET", "/api/admin/orders" + qs(S.sub.of)), (r) => {
      const list = r.orders || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("조건에 맞는 주문이 없어요", ""); return; }
      el.innerHTML = table([{ label: "주문 번호", strong: true, get: (o) => esc(o.id) }, { label: "시각", get: (o) => esc(BM.kst(o.created_at)) }, { label: "가게", get: (o) => esc((o.restaurant && o.restaurant.name) || "—") + (o.restaurant && o.restaurant.is_demo ? " " + badge("데모", "demo") : "") },
        { label: "주문한 사람", get: (o) => (o.ordered_by === "guardian" ? badge("보호자가 대신", "role-guardian") : badge("본인", "")) + (o.via === "voice" ? " " + badge("음성", "") : "") },
        { label: "금액", num: true, get: (o) => esc(won(o.amounts && o.amounts.total_amount)) + " " + TEST_BADGE },
        { label: "상태", get: (o) => orderBadge(o) + (o.refund_pending ? " " + badge("환불 중", "warning") : "") + (o.cancel_request && o.cancel_request.status === "pending" ? " " + badge("취소 요청", "danger") : "") + (o.payment ? `<br><span class="bm-caption">결제 ${esc(o.payment.status)}</span>` : "") },
        { actions: true, label: "처리", get: (o) => `<button type="button" class="bm-btn bm-btn--sm" data-od="${esc(o.id)}">자세히</button>` }], list);
      el.querySelectorAll("[data-od]").forEach((b) => b.addEventListener("click", () => orderDetail(b.dataset.od)));
    }, "GET /api/admin/orders");
  }
  async function orderDetail(id) {
    let o;
    try { o = (await API("GET", "/api/admin/orders/" + encodeURIComponent(id))).order; } catch (e) { if (e.status !== 401) BM.toast(UI.errorText(e)); return; }
    const a = o.amounts || {};
    const hist = (o.history || []).map((h) => `<li class="bm-timeline__item is-done"><span class="bm-timeline__dot"></span><div class="bm-timeline__main"><p class="bm-timeline__title">${esc(h.label || h.status)}${h.demo_auto ? " " + badge("데모 자동 진행", "demo") : ""}${FAIL_ST.has(h.status) ? " " + badge("실패·취소", "danger") : ""}</p><p class="bm-timeline__meta">${esc(UI.kstFull(h.at))} · ${esc(h.actor_type || "")}${h.reason_code ? " · 이유 " + esc(REASON_LABEL[h.reason_code] || h.reason_code) : ""}</p></div></li>`).join("");
    const pay = o.payment;
    const cr = o.cancel_request && o.cancel_request.status === "pending";
    const canCancel = o.is_active || o.status === "paid";
    const body = `<p>${orderBadge(o)} ${TEST_BADGE} ${o.restaurant ? esc(o.restaurant.name) : ""}</p>
      <dl class="bm-summary">${(o.items || []).map((i) => `<div class="bm-summary__row"><dt>${esc(i.name)} ${esc(i.quantity)}개</dt><dd>${esc(won(i.line_amount))}</dd></div>`).join("")}
        <div class="bm-summary__row bm-summary__row--total"><dt>합계(테스트 결제)</dt><dd>${esc(won(a.total_amount))}</dd></div></dl>
      <dl class="ui-kv"><dt>주문한 사람</dt><dd>${esc(o.user ? o.user.display_name : "—")}${o.ordered_by === "guardian" ? " (보호자 " + esc(o.placed_by ? o.placed_by.display_name : "") + " 가 대신)" : ""}</dd>
        <dt>받는 방법</dt><dd>${esc(o.fulfillment === "pickup" ? "포장" : "배달")}</dd><dt>결제</dt><dd>${pay ? esc(`${pay.status} · ${pay.provider || ""} · ${pay.id || ""}`) : "—"}</dd>
        <dt>배달</dt><dd>${o.delivery ? esc(`${o.delivery.adapter === "test" ? "테스트 배달" : "가게 직접"} · ${o.delivery.status}`) : "—"}</dd>${o.cancel ? `<dt>취소</dt><dd>${esc((REASON_LABEL[o.cancel.reason_code] || o.cancel.reason_code || "") + " " + (o.cancel.reason_text || ""))}</dd>` : ""}</dl>
      <h3 class="bm-h3">진행 기록</h3><ol class="bm-timeline">${hist || "<li>기록이 없어요</li>"}</ol>
      <div class="bm-actions bm-actions--row">${cr ? `<button type="button" class="bm-btn bm-btn--danger" data-x="cr-approve">취소 요청 승인</button><button type="button" class="bm-btn" data-x="cr-reject">취소 요청 거절</button>` : ""}
        ${canCancel ? `<button type="button" class="bm-btn bm-btn--danger" data-x="cancel">운영자 취소·환불</button>` : ""}
        ${o.delivery && o.delivery.adapter === "test" && o.is_active ? `<button type="button" class="bm-btn" data-x="adv">테스트 배달 넘기기</button>` : ""}</div>`;
    UI.sheet({ title: "주문 " + o.id, body, onOpen: (box, close) => {
      box.querySelectorAll("[data-x]").forEach((b) => b.addEventListener("click", async () => {
        const x = b.dataset.x; close(null);
        if (x === "cancel") return adminCancel(o);
        if (x === "adv") {
          const r = await UI.sheet({ title: "테스트 배달 넘기기", desc: "테스트 배달 어댑터 상태를 손으로 바꿔요. 실제 배달이 아니에요.", body: UI.selectField("to", "바꿀 상태", [["assigned", "배달원 배정"], ["picked_up", "음식 가져감"], ["delivered", "도착"], ["failed", "배달 실패"]], "assigned"),
            submit: { label: "바꾸기", run: (bx) => API("POST", "/api/delivery/test/orders/" + encodeURIComponent(o.id) + "/advance", { to: UI.val(bx, "to") }) } });
          if (r) { BM.toast("테스트 배달 상태를 바꿨어요"); loadOrders(); } return;
        }
        const yes = x === "cr-approve";
        const r = await UI.sheet({ title: yes ? "고객의 취소 요청을 승인할까요?" : "취소 요청을 거절할까요?", desc: yes ? "주문이 취소되고 전액 환불(테스트)이 시작돼요." : "주문은 계속 진행돼요.", role: "alertdialog",
          body: UI.field("note", "메모(선택)", { type: "textarea" }), submit: { label: yes ? "승인하기" : "거절하기", kind: yes ? "bm-btn--danger-fill" : "bm-btn--primary", run: (bx) => { const n = UI.val(bx, "note"); return API("POST", `/api/admin/orders/${encodeURIComponent(o.id)}/cancel-request/${yes ? "approve" : "reject"}`, n ? { note: n } : {}); } } });
        if (r) { BM.toast("처리했어요"); loadOrders(); }
      }));
    } });
  }
  /* 운영자 취소(어느 단계에서든, 환불 시작) — Idempotency-Key 필수. 시트를 연 동안 같은 키를 쓴다 */
  async function adminCancel(o, after) {
    const key = BM.newKey();
    const r = await UI.sheet({ title: `주문 ${o.id} 을(를) 취소하고 환불할까요?`, role: "alertdialog", desc: `${(o.restaurant && o.restaurant.name) || ""} · ${won(o.amounts && o.amounts.total_amount)} (테스트 결제). 되돌릴 수 없어요.`,
      body: `${UI.selectField("reason_code", "이유", CANCEL_REASONS, "etc")}${UI.field("note", "자세한 이유(꼭)", { type: "textarea" })}`,
      submit: { label: "취소·환불하기", kind: "bm-btn--danger-fill", run: (bx) => {
        const note = UI.val(bx, "note");
        if (!note) throw Object.assign(new Error("자세한 이유를 적어 주세요"), { fields: { note: "자세한 이유를 적어 주세요" } });
        return API("POST", `/api/admin/orders/${encodeURIComponent(o.id)}/cancel`, { reason_code: UI.val(bx, "reason_code"), note }, { idempotent: true, idempotencyKey: key });
      } }, cancelLabel: "그만두기" });
    if (r) { BM.toast("취소했어요. 환불을 시작했어요(테스트)"); (after || loadOrders)(); }
  }

  /* ───────── A-04 결제 상태 ───────── */
  const P_ST = [["", "모든 상태"], ["pending", "기다림"], ["confirming", "확인 중"], ["unknown", "알 수 없음"], ["paid", "결제됨"], ["partial_refunded", "일부 환불"], ["refunded", "환불됨"], ["failed", "실패"], ["expired", "시간 지남"], ["canceled", "취소"]];
  function pPayments() {
    const f = S.sub.pf = S.sub.pf || { status: "", from: "", to: "" };
    panel().innerHTML = `<h2 class="bm-h2">결제 상태</h2><p class="bm-notice bm-notice--demo">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">모든 결제는 테스트 결제예요</span><span class="bm-notice__body">실제 돈이 오가지 않아요.</span></span></p>
      <form class="ui-filters" id="pf">${UI.selectField("status", "결제 상태", P_ST, f.status)}${dateFilters("pf", f.from, f.to)}<button type="submit" class="bm-btn">${icon("filter")}거르기</button></form><div id="pl"></div>`;
    $("#pf").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.pf = { status: UI.val(t, "status"), from: UI.val(t, "pf_from"), to: UI.val(t, "pf_to") }; loadPayments(); });
    loadPayments();
  }
  function loadPayments() {
    const el = $("#pl");
    UI.load(el, () => API("GET", "/api/admin/payments" + qs(S.sub.pf)), (r) => {
      const list = r.payments || [], viol = r.consistency_violations || [];
      const bad = new Set(viol.flatMap((v) => [v.payment_id, v.order_id, v.id].filter(Boolean).map(String)));
      const at = r.attention || {}, atN = Object.values(at).reduce((s, n) => s + (Number(n) || 0), 0);
      const atHtml = atN ? `<div class="bm-notice bm-notice--warning">${icon("alert")}<div class="bm-notice__main"><p class="bm-notice__title">살펴볼 결제·환불이 ${atN}건 있어요</p><p class="bm-notice__body">결제 결과 모름 ${at.payment_unknown || 0} · 환불 실패 ${at.refund_failed || 0} · 환불 결과 모름 ${at.refund_unknown || 0} · 환불 진행 중 주문 ${at.refund_pending_orders || 0}</p></div></div>` : "";
      const vHtml = atHtml + (Array.isArray(viol) && viol.length ? `<div class="bm-notice bm-notice--warning" role="alert">${icon("alert")}<div class="bm-notice__main"><p class="bm-notice__title">결제와 주문 상태가 맞지 않는 것이 ${viol.length}건 있어요</p><div class="bm-notice__body">${viol.slice(0, 10).map((v) => esc(typeof v === "object" ? Object.entries(v).map(([k, x]) => k + "=" + x).join(", ") : v)).join("<br>")}</div></div></div>` : "");
      if (!list.length) { el.innerHTML = vHtml + UI.stateEmpty("조건에 맞는 결제가 없어요", ""); return; }
      el.innerHTML = vHtml + table([{ label: "결제 번호", strong: true, get: (p) => esc(p.id) }, { label: "주문 번호", get: (p) => esc(p.order_id) }, { label: "금액", num: true, get: (p) => esc(won(p.amount)) + (p.refunded_amount ? `<br><span class="bm-caption">환불 ${esc(won(p.refunded_amount))}</span>` : "") },
        { label: "결제 상태", get: (p) => badge(p.status, p.status === "failed" || p.status === "unknown" ? "danger" : p.status === "paid" ? "success" : "") + " " + TEST_BADGE + (p.failure_kind || p.failure_code ? `<br><span class="bm-caption">${esc([p.failure_kind, p.failure_code].filter(Boolean).join(" · "))}</span>` : "") },
        { label: "주문 상태", get: (p) => esc(p.order_status || (p.order && p.order.status) || "—") },
        { label: "맞는지", get: (p) => (bad.has(String(p.id)) || bad.has(String(p.order_id)) ? badge("확인 필요", "warning", "alert") : badge("맞음", "success")) },
        { actions: true, label: "처리", get: (p) => (["paid", "partial_refunded", "unknown", "confirming"].includes(p.status) ? `<button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-pc="${esc(p.order_id)}" data-amt="${esc(p.amount)}">주문 취소·환불</button>` : "") }], list);
      el.querySelectorAll("[data-pc]").forEach((b) => b.addEventListener("click", () => adminCancel({ id: b.dataset.pc, amounts: { total_amount: Number(b.dataset.amt) } }, loadPayments)));
    }, "GET /api/admin/payments");
  }

  /* ───────── 장애·실패 기록 ───────── */
  function pFailures() {
    const f = S.sub.ff = S.sub.ff || { kind: "", from: "", to: "" };
    panel().innerHTML = `<h2 class="bm-h2">장애·실패 기록</h2><form class="ui-filters" id="ff">${UI.selectField("kind", "종류", [["", "모두"], ["order", "주문 실패"], ["payment", "결제 실패"], ["delivery", "배달 연결 오류"], ["server", "서버 오류"]], f.kind)}${dateFilters("ff", f.from, f.to)}<button type="submit" class="bm-btn">${icon("filter")}거르기</button></form>
      <div id="fl"></div><h3 class="bm-h3">배달 어댑터 호출 실패(테스트 어댑터)</h3><div id="dl"></div>`;
    $("#ff").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.ff = { kind: UI.val(t, "kind"), from: UI.val(t, "ff_from"), to: UI.val(t, "ff_to") }; pFailures(); });
    const el = $("#fl");
    UI.load(el, () => API("GET", "/api/admin/failures" + qs(S.sub.ff)), (r) => {
      const parts = [["order_failures", "주문 실패"], ["payment_failures", "결제 실패"], ["refund_failures", "환불 실패"], ["adapter_errors", "배달 연결 오류"], ["server_errors", "서버 오류"]];
      const any = parts.some(([k]) => (r[k] || []).length);
      el.innerHTML = any ? parts.map(([k, t]) => (r[k] || []).length ? `<h3 class="bm-h3">${t} ${badge(r[k].length + "건", "danger")}</h3>${genericTable(r[k])}` : "").join("") : UI.stateEmpty("이 기간에는 장애·실패 기록이 없어요", "");
    }, "GET /api/admin/failures");
    const dl = $("#dl");
    UI.load(dl, () => API("GET", "/api/admin/delivery/calls?ok=false&limit=50"), (r) => {
      const c = r.calls || [];
      dl.innerHTML = c.length ? table([{ label: "시각", get: (x) => esc(UI.kstFull(x.created_at)) }, { label: "어댑터", get: (x) => esc(x.adapter) + " " + TEST_BADGE }, { label: "동작", get: (x) => esc(x.op) }, { label: "주문", get: (x) => esc(x.order_id || "—") }, { label: "오류", get: (x) => badge(x.error || "실패", "danger") }], c) : UI.stateEmpty("배달 연결 오류가 없어요", "");
    }, "GET /api/admin/delivery/calls");
  }

  /* ───────── A-05 문의 관리 ───────── */
  function pInquiries() {
    panel().innerHTML = `<h2 class="bm-h2">문의 관리</h2><div id="ql"></div>`;
    const el = $("#ql");
    const ST_Q = { open: ["답을 기다려요", "warning"], answered: ["답했어요", "success"], closed: ["끝남", ""] };
    UI.load(el, () => API("GET", "/api/admin/inquiries"), (r) => {
      const list = r.inquiries || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("들어온 문의가 없어요", ""); return; }
      el.innerHTML = table([{ label: "번호", get: (q) => esc(q.id) }, { label: "제목", strong: true, get: (q) => esc(q.title) }, { label: "보낸 사람", get: (q) => esc(ROLE[q.author_role || (q.user && q.user.role)] || q.author_role || "—") },
        { label: "받는 곳", get: (q) => esc(q.target === "restaurant" ? "가게" : "플랫폼") }, { label: "종류", get: (q) => esc(q.category || "—") }, { label: "날짜", get: (q) => esc(UI.kstFull(q.created_at)) },
        { label: "상태", get: (q) => { const [t, k] = ST_Q[q.status] || [q.status, ""]; return badge(t, k); } }, { actions: true, label: "처리", get: (q) => `<button type="button" class="bm-btn bm-btn--sm" data-q="${q.id}">답변</button>` }], list);
      el.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", async () => {
        const q = list.find((x) => String(x.id) === b.dataset.q);
        const msgs = (q.messages || []).map((m) => `<div class="ui-msg${m.author_role === "admin" ? " ui-msg--mine" : ""}"><p class="bm-caption">${esc(ROLE[m.author_role] || m.author_role)} · ${esc(BM.kst(m.created_at))}</p><p>${esc(m.body)}</p></div>`).join("");
        const ok = await UI.sheet({ title: q.title, body: `<div class="ui-msgs">${msgs || (q.body ? `<div class="ui-msg"><p>${esc(q.body)}</p></div>` : '<p class="bm-sub">문의 내용이 목록에 없어요</p>')}</div>${UI.field("body", "답변", { type: "textarea" })}${q.status !== "closed" ? '<button type="button" class="bm-btn bm-btn--sm" data-close>문의 끝내기</button>' : ""}`,
          onOpen: (box, close) => { const c = box.querySelector("[data-close]"); if (c) c.addEventListener("click", async () => { try { await UI.act(c, () => API("POST", `/api/admin/inquiries/${q.id}/close`), "문의를 끝냈어요"); close(true); } catch (e) { /* 토스트 */ } }); },
          submit: { label: "답변 보내기", run: (box) => API("POST", `/api/admin/inquiries/${q.id}/reply`, { body: UI.val(box, "body") }) } });
        if (ok) pInquiries();
      }));
    }, "GET /api/admin/inquiries");
  }

  /* ───────── A-06 계정·가족 ───────── */
  function pAccounts() {
    S.sub.acc = S.sub.acc || "users";
    panel().innerHTML = `<h2 class="bm-h2">계정·가족 관리</h2><p class="bm-caption">아이디는 끝자리만 보여요. 한 사람을 자세히 열면 개인정보 접근 기록이 남아요. 건강·메모리 내용은 운영자 화면에 없어요.</p>
      <div class="bm-tabs" role="tablist" aria-label="계정 종류" id="ac-t"></div><div id="ac"></div>`;
    UI.tabs($("#ac-t"), [["users", "사용자"], ["families", "가족"]], S.sub.acc, (v) => { S.sub.acc = v; S.sub.acc === "users" ? users() : families(); });
    S.sub.acc === "users" ? users() : families();
  }
  function users() {
    const f = S.sub.uf = S.sub.uf || { role: "", status: "", q: "" };
    $("#ac").innerHTML = `<form class="ui-filters" id="uf">${UI.selectField("role", "역할", [["", "모든 역할"], ...Object.entries(ROLE)], f.role)}${UI.selectField("status", "상태", [["", "모두"], ["active", "사용 중"], ["suspended", "정지"]], f.status)}${UI.field("q", "이름·아이디 찾기", { type: "search", value: f.q })}<button type="submit" class="bm-btn">${icon("search")}찾기</button></form><div id="ul"></div>`;
    $("#uf").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.uf = { role: UI.val(t, "role"), status: UI.val(t, "status"), q: UI.val(t, "q") }; users(); });
    const el = $("#ul");
    UI.load(el, () => API("GET", "/api/admin/users" + qs(S.sub.uf)), (r) => {
      const list = r.users || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("조건에 맞는 사용자가 없어요", ""); return; }
      el.innerHTML = table([{ label: "번호", get: (u) => esc(u.id) }, { label: "이름", strong: true, get: (u) => esc(u.display_name) + (u.is_demo ? " " + badge("데모", "demo") : "") },
        { label: "역할", get: (u) => badge(ROLE[u.role] || u.role, ROLE_BADGE[u.role] || "") }, { label: "아이디", get: (u) => esc(u.login_id ? UI.mask(u.login_id) : "없음(기기 연결)") },
        { label: "상태", get: (u) => (u.status === "suspended" ? badge("정지", "danger") : badge(u.status || "사용 중", "success")) }, { label: "가입일", get: (u) => esc(UI.kstFull(u.created_at)) },
        { actions: true, label: "처리", get: (u) => `<button type="button" class="bm-btn bm-btn--sm" data-ud="${u.id}">자세히</button>${u.role === "admin" ? "" : u.status === "suspended" ? `<button type="button" class="bm-btn bm-btn--sm" data-us="restore" data-id="${u.id}">풀기</button>` : `<button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-us="suspend" data-id="${u.id}">정지</button>`}` }], list);
      el.querySelectorAll("[data-ud]").forEach((b) => b.addEventListener("click", async () => {
        if (!(await UI.sheet({ title: "이 사용자를 자세히 볼까요?", desc: "열면 '운영자가 개인정보를 열람함'으로 접근 기록이 남아요.", submit: { label: "열기", run: async () => true } }))) return;
        try { const d = await UI.act(b, () => API("GET", "/api/admin/users/" + b.dataset.ud)); const u = d.user || d; UI.sheet({ title: u.display_name || "사용자", body: kv(Object.fromEntries(Object.entries(u).filter(([k]) => k !== "login_id"))) }); } catch (e) { /* 토스트 */ }
      }));
      el.querySelectorAll("[data-us]").forEach((b) => b.addEventListener("click", async () => {
        const u = list.find((x) => String(x.id) === b.dataset.id), sus = b.dataset.us === "suspend";
        const ok = await UI.sheet({ title: sus ? `${u.display_name} 님 계정을 정지할까요?` : `${u.display_name} 님 계정 정지를 풀까요?`, role: "alertdialog", desc: sus ? "정지하면 그 사람의 모든 기기에서 로그아웃돼요." : "다시 로그인할 수 있게 돼요.",
          body: UI.field("reason", "이유(꼭)", { type: "textarea" }), submit: { label: sus ? "정지하기" : "풀기", kind: sus ? "bm-btn--danger-fill" : "bm-btn--primary", run: (bx) => {
            const reason = UI.val(bx, "reason"); if (!reason) throw Object.assign(new Error("이유를 적어 주세요"), { fields: { reason: "이유를 적어 주세요" } });
            return API("POST", `/api/admin/users/${u.id}/${sus ? "suspend" : "restore"}`, { reason }); } }, cancelLabel: "그만두기" });
        if (ok) { BM.toast(sus ? "정지했어요" : "정지를 풀었어요"); users(); }
      }));
    }, "GET /api/admin/users");
  }
  function families() {
    const el = $("#ac");
    UI.load(el, () => API("GET", "/api/admin/families"), (r) => {
      const list = r.families || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("가족이 없어요", ""); return; }
      el.innerHTML = table([{ label: "번호", get: (x) => esc(x.id) }, { label: "가족 이름", strong: true, get: (x) => esc(x.name) }, { label: "보호자", get: (x) => esc(typeof x.guardian === "object" && x.guardian ? x.guardian.display_name : x.guardian || "—") },
        { label: "구성원 수", num: true, get: (x) => esc(x.member_count) }, { actions: true, label: "처리", get: (x) => `<button type="button" class="bm-btn bm-btn--sm" data-fd="${x.id}">구성원·연결 상태</button>` }], list);
      el.querySelectorAll("[data-fd]").forEach((b) => b.addEventListener("click", async () => {
        try {
          const d = await UI.act(b, () => API("GET", "/api/admin/families/" + b.dataset.fd)); const fam = d.family || d; const mem = fam.members || d.members || [];
          UI.sheet({ title: (fam.name || "가족") + " 구성원", desc: "열람 기록이 남아요.", body: mem.length ? table([{ label: "이름", get: (m) => esc(m.display_name) }, { label: "역할", get: (m) => badge(ROLE[m.member_role] || m.member_role, ROLE_BADGE[m.member_role] || "") }, { label: "연결 상태", get: (m) => esc(m.status || m.link_status || "—") }, { label: "기기", num: true, get: (m) => esc(m.device_count ?? "—") }], mem) : kv(fam) });
        } catch (e) { /* 토스트 */ }
      }));
    }, "GET /api/admin/families");
  }

  /* ───────── A-07 기록·개인정보 요청 ───────── */
  function pLogs() {
    S.sub.lg = S.sub.lg || "access";
    panel().innerHTML = `<h2 class="bm-h2">기록·개인정보 요청</h2>
      <p class="bm-notice">${icon("lock")}<span class="bm-notice__main"><span class="bm-notice__title">지울 수 없는 기록이에요</span><span class="bm-notice__body">누가 어떤 정보를 봤는지, 운영 설정을 누가 바꿨는지 남아요.</span></span></p>
      <div class="bm-tabs" role="tablist" aria-label="기록 종류" id="lg-t"></div><div id="lg"></div>`;
    UI.tabs($("#lg-t"), [["access", "개인정보 접근 기록"], ["audit", "감사 기록"], ["privacy", "개인정보 요청"]], S.sub.lg, (v) => { S.sub.lg = v; logBody(); });
    logBody();
  }
  function logBody() {
    const box = $("#lg");
    if (S.sub.lg === "privacy") return privacyReqs(box);
    const f = S.sub.lf = S.sub.lf || { from: "", to: "", subject_user_id: "", actor_user_id: "", action: "" };
    box.innerHTML = `<form class="ui-filters" id="lf">${dateFilters("lf", f.from, f.to)}${UI.field("subject_user_id", "대상 사용자 번호", { type: "number", value: f.subject_user_id })}${UI.field("actor_user_id", "한 사람 번호", { type: "number", value: f.actor_user_id })}${UI.field("action", "동작", { value: f.action })}<button type="submit" class="bm-btn">${icon("filter")}거르기</button></form><div id="ll"></div>`;
    $("#lf").addEventListener("submit", (ev) => { ev.preventDefault(); const t = ev.target; S.sub.lf = { from: UI.val(t, "lf_from"), to: UI.val(t, "lf_to"), subject_user_id: UI.val(t, "subject_user_id"), actor_user_id: UI.val(t, "actor_user_id"), action: UI.val(t, "action") }; logBody(); });
    const el = $("#ll"), path = S.sub.lg === "access" ? "/api/admin/access-log" : "/api/admin/audit-log";
    UI.load(el, () => API("GET", path + qs(S.sub.lf)), (r) => {
      const list = r.entries || r.logs || r.items || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("이 조건에 맞는 기록이 없어요", ""); return; }
      const has = (k) => list.some((x) => x[k] != null);
      el.innerHTML = has("created_at") && (has("action") || has("actor_name")) ? table([{ label: "시각", get: (x) => esc(UI.kstFull(x.created_at)) }, { label: "누가", get: (x) => { const a = x.actor || {}; const role = x.actor_role || a.role; return esc(x.actor_name || a.display_name || x.actor_user_id || x.actor_type || "—") + (role ? " " + badge(ROLE[role] || role, "") : ""); } },
        { label: "무엇을", get: (x) => esc([x.action, x.scope, x.resource].filter(Boolean).join(" · ") || "—") }, { label: "대상", get: (x) => esc(x.subject_name || (x.subject && x.subject.display_name) || x.subject_user_id || (x.target_type ? x.target_type + " " + (x.target_id ?? "") : "—")) },
        { label: "자세히", get: (x) => esc(x.via || (x.detail && typeof x.detail === "object" ? (Object.keys(x.detail).length ? JSON.stringify(x.detail) : "") : x.detail || "")) }], list) : genericTable(list);
      if (r.has_more) el.insertAdjacentHTML("beforeend", '<p class="bm-caption">더 오래된 기록이 있어요. 기간을 좁혀 보세요.</p>');
    }, "GET " + path);
  }
  function privacyReqs(box) {
    box.innerHTML = `<p class="bm-caption">처리 기한은 접수일부터 10일이에요(설정값). 기한이 지난 요청은 빨간 표시가 붙어요.</p><div id="pr"></div>`;
    const el = $("#pr"), KIND = { access: "열람", correction: "정정", deletion: "삭제", suspension: "처리 정지", account_deletion: "계정 삭제" };
    UI.load(el, () => API("GET", "/api/admin/privacy-requests"), (r) => {
      const list = r.requests || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("들어온 개인정보 요청이 없어요", ""); return; }
      const openSt = (x) => !["completed", "done", "rejected"].includes(x.status);
      el.innerHTML = table([{ label: "번호", get: (x) => esc(x.id) }, { label: "종류", strong: true, get: (x) => esc(KIND[x.kind] || x.kind) }, { label: "요청한 사람", get: (x) => esc(x.user_name || x.user_id || "—") },
        { label: "접수", get: (x) => esc(UI.kstFull(x.received_at || x.created_at)) }, { label: "기한", get: (x) => esc(UI.kstFull(x.due_at)) + (openSt(x) && x.due_at && new Date(x.due_at) < new Date() ? " " + badge("기한 지남", "danger") : "") },
        { label: "상태", get: (x) => badge(x.status, openSt(x) ? "warning" : "success") }, { actions: true, label: "처리", get: (x) => (openSt(x) ? `<button type="button" class="bm-btn bm-btn--sm bm-btn--primary" data-pr="complete" data-id="${x.id}">처리 완료</button><button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-pr="reject" data-id="${x.id}">거절</button>` : "") }], list);
      el.querySelectorAll("[data-pr]").forEach((b) => b.addEventListener("click", async () => {
        const done = b.dataset.pr === "complete";
        const ok = await UI.sheet({ title: done ? "처리 완료로 바꿀까요?" : "이 요청을 거절할까요?", desc: "결과 메모는 요청한 사람에게 알리는 내용의 근거가 돼요.", body: UI.field("result_note", "결과 메모(꼭)", { type: "textarea" }),
          submit: { label: done ? "완료하기" : "거절하기", kind: done ? "bm-btn--primary" : "bm-btn--danger-fill", run: (bx) => {
            const n = UI.val(bx, "result_note"); if (!n) throw Object.assign(new Error("결과 메모를 적어 주세요"), { fields: { result_note: "결과 메모를 적어 주세요" } });
            return API("POST", `/api/admin/privacy-requests/${b.dataset.id}/${done ? "complete" : "reject"}`, { result_note: n }); } } });
        if (ok) { BM.toast("처리했어요"); privacyReqs(box); }
      }));
    }, "GET /api/admin/privacy-requests");
  }

  /* ───────── 운영 설정 ───────── */
  function pSettings() {
    panel().innerHTML = `<h2 class="bm-h2">운영 설정</h2><p class="bm-caption">바꾸면 누가 언제 바꿨는지 감사 기록에 남아요.</p><div id="st"></div>
      <h2 class="bm-h2">서비스 지역(행정동)</h2><div id="sa"></div>
      <h2 class="bm-h2">데모 데이터</h2><div class="bm-card bm-stack bm-stack--tight"><p>데모 계정의 주문·알림을 처음 상태로 돌려요. 데모가 아닌 데이터는 건드리지 않아요.</p><button type="button" class="bm-btn bm-btn--danger" id="demo-reset">${icon("refresh")}데모 데이터 처음으로</button></div>`;
    const el = $("#st");
    UI.load(el, () => API("GET", "/api/admin/settings"), (r) => {
      const s = r.settings || r;
      el.innerHTML = `<form class="bm-card bm-stack" id="sf">
        ${UI.switchField("candidate_public", "입점 준비 중(조사) 가게를 공개 화면에 보이기", !!s.candidate_public, "보여요 — '입점 준비 중', 주문 불가, 메뉴마다 출처", "숨겨요")}
        <div class="bm-grid">${UI.field("merchant_accept_timeout_min", "가게 접수 제한 시간(분)", { type: "number", value: s.merchant_accept_timeout_min ?? "", hint: "이 시간 안에 접수하지 않으면 자동 취소·환불", attrs: 'min="1"' })}
        ${UI.field("approval_ttl_min", "보호자 승인 유효 시간(분)", { type: "number", value: s.approval_ttl_min ?? "", attrs: 'min="1"' })}
        ${UI.field("payment_ttl_min", "결제 대기 유효 시간(분)", { type: "number", value: s.payment_ttl_min ?? "", attrs: 'min="1"' })}
        ${UI.selectField("week_start", "주간 한도 시작 요일", ["월", "화", "수", "목", "금", "토", "일"].map((d, i) => [i, d + "요일 0시(한국 시간)"]), s.week_start)}
        ${UI.selectField("cancel_after_accept", "접수 뒤 주문한 쪽의 취소", [["request", "취소 요청 → 가게·운영자 승인"], ["none", "앱에서 취소 못 함"]], s.cancel_after_accept)}</div>
        ${UI.switchField("refund_restores_order_day", "환불하면 주문한 날의 한도를 되살리기", !!s.refund_restores_order_day, "되살려요", "되살리지 않아요")}
        <p class="bm-error-text" id="sf-err" hidden></p><button type="submit" class="bm-btn bm-btn--primary">설정 저장</button></form>`;
      $("#sf").addEventListener("submit", async (ev) => {
        ev.preventDefault(); const f = ev.target, err = $("#sf-err"); err.hidden = true;
        const next = { candidate_public: UI.val(f, "candidate_public"), merchant_accept_timeout_min: Number(UI.val(f, "merchant_accept_timeout_min")), approval_ttl_min: Number(UI.val(f, "approval_ttl_min")),
          payment_ttl_min: Number(UI.val(f, "payment_ttl_min")), week_start: Number(UI.val(f, "week_start")), cancel_after_accept: UI.val(f, "cancel_after_accept"), refund_restores_order_day: UI.val(f, "refund_restores_order_day") };
        const body = Object.fromEntries(Object.entries(next).filter(([k, v]) => v !== s[k]));
        if (!Object.keys(body).length) { BM.toast("바뀐 것이 없어요"); return; }
        if (!(await UI.confirm("운영 설정을 바꿀까요?", Object.keys(body).join(", ") + " 를 바꿔요. 감사 기록에 남아요.", "바꾸기", "bm-btn--primary"))) return;
        try { const res = await UI.act(f.querySelector("button[type=submit]"), () => API("PUT", "/api/admin/settings", body), "설정을 저장했어요"); Object.assign(s, (res && res.settings) || body); }
        catch (e) { err.innerHTML = icon("alert") + esc(UI.errorText(e)); err.hidden = false; }
      });
    }, "GET /api/admin/settings");
    const sa = $("#sa");
    const loadAreas = () => UI.load(sa, () => API("GET", "/api/admin/service-areas"), (r) => {
      const list = r.areas || [];
      sa.innerHTML = `${list.length ? table([{ label: "구", get: (a) => esc(a.sigungu) }, { label: "동", strong: true, get: (a) => esc(a.dong) }, { label: "배달", get: (a) => `<label class="bm-switch"><span class="bm-sr-only">${esc(a.dong)} 서비스</span><input type="checkbox" role="switch" data-area="${a.id}"${a.active !== false ? " checked" : ""}><span class="bm-switch__track"></span></label>` }], list) : UI.stateEmpty("등록된 서비스 지역이 없어요", "")}
        <form class="ui-filters" id="saf">${UI.field("sigungu", "구", { value: "성북구" })}${UI.field("dong", "동")}<button type="submit" class="bm-btn">${icon("plus")}지역 더하기</button></form>`;
      sa.querySelectorAll("[data-area]").forEach((c) => c.addEventListener("change", async () => {
        try { await UI.act(c, () => API("PATCH", "/api/admin/service-areas/" + c.dataset.area, { active: c.checked }), c.checked ? "배달 지역으로 켰어요" : "배달 지역에서 뺐어요"); } catch (e) { c.checked = !c.checked; }
      }));
      $("#saf").addEventListener("submit", async (ev) => {
        ev.preventDefault(); const t = ev.target;
        try { await UI.act(t.querySelector("button"), () => API("POST", "/api/admin/service-areas", { sigungu: UI.val(t, "sigungu"), dong: UI.val(t, "dong"), active: true }), "지역을 더했어요"); loadAreas(); } catch (e) { /* 토스트 */ }
      });
    }, "GET /api/admin/service-areas");
    loadAreas();
    $("#demo-reset").addEventListener("click", async (ev) => {
      const b = ev.currentTarget;
      if (!(await UI.confirm("데모 데이터를 처음 상태로 돌릴까요?", "데모 계정의 주문·알림이 지워지고 처음 상태가 돼요. 데모가 아닌 데이터는 그대로예요.", "처음으로 돌리기"))) return;
      try { await UI.act(b, () => API("POST", "/api/admin/demo/reset", { confirm: true }), "데모 데이터를 처음 상태로 돌렸어요"); } catch (e) { /* 토스트 */ }
    });
  }
})();
