/* 밥마중 v6 — 보호자 화면(/guardian/) (T030). 화면 명세 4절 P-01~P-12 + 일반 탐색 전부(D28).
 * 계약: 6절(가족·초대) 7절(화면 설정) 8절(도움 요청) 11절(주문) 13절(한도·승인) 16절(개인화·메모리) 17절(동의). */
import {
  BM, html, raw, icon, won, kst, kstTime, kstDay, minutesLeft, WEEKDAYS, errMsg, isPreparing, loading, empty, errorState, inlineError, notice, badge,
  testPayBadge, statusBadge, itemsText, sheet, showFieldErrors, clearFieldErrors, setBusy, toast, idemKey, idemDone, go, $, $$,
} from "/app/bm-ui.js";
import { settle } from "/app/router.js";
import { bootShell } from "/app/shell.js";
import { shopRoutes, uiSettingsForm, APPROVAL_REASON } from "/app/shop.js";

const api = (m, p, b, o) => BM.api(m, p, b, o);
const ROLE_LABEL = (m) => (m.member_role === "senior" ? "어르신" : m.child_age_band === "preschool" ? "어린이(미취학)" : "어린이(초등 저학년)");
const ROLE_BADGE = (m) => badge(m.member_role === "senior" ? "role-senior" : "role-child", ROLE_LABEL(m));
const STATUS = { invited: ["warning", "가족 번호를 아직 넣지 않았어요"], pending_consent: ["warning", "어르신 동의를 기다려요"], active: ["success", "연결됐어요"] };
const statusBadgeM = (m) => badge(...(STATUS[m.status] || ["", m.status]));
const avatar = (m, lg) => html`<span class="bm-avatar ${lg ? "bm-avatar--lg" : ""} bm-avatar--${m.member_role || "guardian"}" aria-hidden="true">${(m.display_name || "?").slice(0, 1)}</span>`;
const back = (href, label = "뒤로") => html`<a class="bm-btn bm-btn--ghost bm-btn--sm bm-back" href="${href}">${icon("chevron-left")}${label}</a>`;
const sec = (title, body, more) => html`<section class="bm-stack" aria-label="${title}"><div class="bm-section-head"><h2 class="bm-h2">${title}</h2>${more || ""}</div>${body}</section>`;
const meter = (label, d) => {
  if (!d || d.max == null) return html`<div class="bm-meter"><div class="bm-meter__head"><span class="bm-meter__label">${label}</span><span class="bm-meter__value"><b>${won(d ? d.used || 0 : 0)}</b> 썼어요 · 한도 없음</span></div></div>`;
  const pct = d.max ? Math.min(100, Math.round((d.used / d.max) * 100)) : 100;
  const kind = pct >= 100 ? "bm-meter--danger" : pct >= 80 ? "bm-meter--warning" : "";
  return html`<div class="bm-meter ${kind}" role="meter" aria-valuemin="0" aria-valuemax="${d.max}" aria-valuenow="${d.used}" aria-label="${label} 쓴 금액">
    <div class="bm-meter__head"><span class="bm-meter__label">${label}</span><span class="bm-meter__value"><b>${won(d.used)}</b> / ${won(d.max)}</span></div>
    <div class="bm-meter__track"><div class="bm-meter__fill" style="width:${pct}%"></div></div>
    <p class="bm-meter__note">${d.remaining > 0 ? `${won(d.remaining)} 더 쓸 수 있어요` : "한도를 다 썼어요. 넘으면 내 승인이 필요해요(설정에 따라 막혀요)"}</p></div>`;
};
const APPR_ERR = { approval_not_pending: "이미 처리한 요청이에요.", approval_expired: "시간이 지나 끝난 요청이에요.", approval_superseded: "금액이 바뀌어서 다시 확인이 필요해요." };
/* '주문마다 내 허락 받기'(D30): 서버가 구성원 설정 require_approval_each_order 를 주면 그것을, 아니면 기존 always_require_approval 을 쓴다 */
const apKey = (L) => (L && "require_approval_each_order" in L ? "require_approval_each_order" : "always_require_approval");
const apLocked = (L) => !!(L && (L[apKey(L) + "_locked"] ?? L.always_require_approval_locked));
const SOFT_TAG = "부드러운음식"; // 메뉴 태그(데모·조사 데이터)와 같은 낱말
const limitSummary = (L) => {
  const parts = [["per_order_max", "한 번"], ["daily_max", "하루"], ["weekly_max", "한 주"], ["monthly_max", "한 달"]].filter(([k]) => L[k] != null).map(([k, l]) => `${l} ${won(L[k])}`);
  return parts.length ? parts.join(" · ") : "금액 한도 없음";
};
const menuSummary = (m, L) => {
  const n = (L.allowed_menu_ids || []).length;
  if (m.member_role === "child") return n ? `고를 수 있는 음식 ${n}개` : "고를 수 있는 음식이 아직 없어요";
  const x = (L.excluded_menu_ids || []).length;
  return L.menus_mode === "allowlist" ? `고른 메뉴 ${n}개만` : `모든 메뉴${x ? `(${x}개 빼고)` : ""}`;
};
const REJECT = [["not_meal_time", "지금은 식사 시간이 아니에요"], ["already_ate", "이미 먹었어요"], ["too_expensive", "금액이 커요"], ["etc", "그 밖의 이유"]];

let FAMILY = null; // 마지막으로 읽은 가족 목록(요청자 역할 표시에 씀)
async function loadFamily() { FAMILY = await api("GET", "/api/family"); return FAMILY; }
const memberByUser = (uid) => (FAMILY ? (FAMILY.members || []).find((m) => m.user_id === uid) : null);
const memberById = (id) => (FAMILY ? (FAMILY.members || []).find((m) => String(m.id) === String(id)) : null);

/* ───── 승인·거절(P-09) — 홈·목록·상세에서 같이 쓴다 ───── */
function apprWho(a) {
  const m = a.requester && memberById(a.requester.member_id);
  const name = a.requester ? a.requester.display_name : "가족";
  if (m && m.member_role === "child") return `${name}(이)가 먹고 싶다고 했어요`;
  return `${name}님이 주문을 요청했어요`;
}
function apprCard(a, detailLink = true) {
  const m = a.requester && memberById(a.requester.member_id);
  const left = minutesLeft(a.expires_at);
  return html`<article class="bm-card bm-stack bm-stack--tight" aria-label="승인 요청">
    <div class="bm-member">${m ? avatar(m) : ""}<div class="bm-grow"><p class="bm-h3">${apprWho(a)}</p><p class="bm-sub">${m ? ROLE_BADGE(m) : ""} ${a.restaurant ? a.restaurant.name : ""}</p></div></div>
    <p class="bm-body">${(a.items || []).map((i) => `${i.name} ${i.quantity}개`).join(", ")}</p>
    <p class="bm-row bm-row--between"><span class="bm-price">${won(a.amount)}</span>${testPayBadge()}</p>
    <p class="bm-caption">${(a.reasons || []).map((r) => APPROVAL_REASON[r] || r).join(" · ")}${a.status === "pending" && left != null ? ` · ${kstTime(a.expires_at)}까지(${left}분 남음)` : ""}</p>
    ${a.status === "pending" ? html`<div class="bm-actions bm-actions--row"><button type="button" class="bm-btn bm-btn--primary" data-act="approve" data-id="${a.id}">승인</button><button type="button" class="bm-btn" data-act="reject" data-id="${a.id}">거절</button></div>`
      : html`<p>${badge(a.status === "approved" ? "success" : a.status === "rejected" ? "danger" : "", { approved: "승인함", rejected: "거절함", expired: "시간 지남", superseded: "내용이 바뀜", canceled: "취소됨" }[a.status] || a.status)}</p>`}
    ${detailLink ? html`<a class="bm-link" href="#/approval/${a.id}">자세히 보기</a>` : ""}</article>`;
}
async function approveFlow(a, btn, ctx) {
  const ok = await sheet({
    title: "승인하고 결제할까요?",
    body: html`<p class="bm-body">${apprWho(a)}</p><ul class="bm-list">${(a.items || []).map((i) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${i.name} ${i.quantity}개</span></span><span class="bm-list-row__trail">${won(i.line_amount)}</span></div></li>`)}</ul>
      <dl class="bm-summary"><div class="bm-summary__row"><dt>결제하는 사람</dt><dd>나(보호자)</dd></div><div class="bm-summary__row bm-summary__row--total"><dt>모두 합쳐서</dt><dd>${won(a.amount)}</dd></div></dl>
      ${notice("demo", "테스트 결제예요", "실제 돈은 나가지 않고, 음식도 오지 않아요.")}`,
    confirm: "승인하고 결제하기",
  });
  if (!ok) return;
  setBusy(btn, true, "승인하는 중");
  try {
    const r = await api("POST", `/api/approvals/${a.id}/approve`, undefined, { idempotent: true, idempotencyKey: idemKey("apr" + a.id) });
    idemDone("apr" + a.id);
    const nx = r.next || {};
    if (nx.action === "open_checkout") go(`#/pay/${r.order.id}`);
    else { toast("승인했어요"); if (r.order) go(`#/order/${r.order.id}`); else ctx.reload(); }
  } catch (err) {
    setBusy(btn, false);
    if (err.code !== "network") idemDone("apr" + a.id);
    await sheet({ title: "승인하지 못했어요", desc: APPR_ERR[err.code] || errMsg(err), cancel: "확인" });
    ctx.reload();
  }
}
async function rejectFlow(a, btn, ctx) {
  const fd = await sheet({
    title: "이번 주문은 거절할까요?", desc: apprWho(a) + " 거절 이유는 고르지 않아도 돼요. 아이에게는 쉬운 말로만 전해져요.",
    body: html`<fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-label">거절 이유</legend>${REJECT.map(([v, l], i) => html`<label class="bm-check"><input type="radio" name="reason_code" value="${v}" ${i === 3 ? raw("checked") : ""}><span class="bm-check__box"></span><span>${l}</span></label>`)}</fieldset>`,
    confirm: "거절하기", danger: true,
  });
  if (!fd) return;
  setBusy(btn, true, "보내는 중");
  try {
    await api("POST", `/api/approvals/${a.id}/reject`, { reason_code: fd.get("reason_code") }, { idempotent: true, idempotencyKey: idemKey("rej" + a.id) });
    idemDone("rej" + a.id); toast("거절했어요"); ctx.reload();
  } catch (err) {
    setBusy(btn, false); if (err.code !== "network") idemDone("rej" + a.id);
    await sheet({ title: "거절하지 못했어요", desc: APPR_ERR[err.code] || errMsg(err), cancel: "확인" }); ctx.reload();
  }
}
const findAppr = (ctx, id) => (ctx.state.apprList || []).find((x) => String(x.id) === String(id)) || ctx.state.appr;
const apprActions = {
  approve: (el, e, c) => approveFlow(findAppr(c, el.dataset.id), el, c),
  reject: (el, e, c) => rejectFlow(findAppr(c, el.dataset.id), el, c),
};

/* 대신 주문(P-10) */
async function startProxy(S, preset) {
  const fam = FAMILY || (await loadFamily());
  const act = (fam.members || []).filter((m) => m.status === "active");
  let pick = preset;
  if (!pick) {
    if (!act.length) { await sheet({ title: "대신 주문할 가족이 없어요", desc: "가족이 가족 번호로 연결되고(어르신은 동의까지) 나면 대신 주문할 수 있어요.", cancel: "확인" }); return; }
    const fd = await sheet({
      title: "누구 것을 주문할까요?",
      body: html`<fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-sr-only">가족 고르기</legend>${act.map((m, i) => html`<label class="bm-check"><input type="radio" name="u" value="${m.user_id}" ${i === 0 ? raw("checked") : ""}><span class="bm-check__box"></span><span>${m.display_name} ${ROLE_BADGE(m)}</span></label>`)}
        <label class="bm-check"><input type="radio" name="u" value="me"><span class="bm-check__box"></span><span>나(보호자 본인)</span></label></fieldset>
        <p class="bm-sub">알레르기·한도·승인은 고른 가족 기준으로 서버가 확인해요. 받는 곳은 그 가족의 주소예요.</p>`,
      confirm: "가게 고르러 가기",
    });
    if (!fd) return;
    const u = fd.get("u");
    pick = u === "me" ? null : act.find((m) => String(m.user_id) === u);
  }
  S.setProxy(pick ? { user_id: pick.user_id, display_name: pick.display_name } : null);
  S.chrome();
  go("#/shop");
}

export function guardianRoutes(S) {
  /* ───── P-01 홈 ───── */
  const home = () => ({
    title: "보호자 홈",
    async load(c) {
      const [fam, appr, help] = await Promise.all([settle(loadFamily()), settle(api("GET", "/api/approvals?status=pending")), settle(api("GET", "/api/help-requests"))]);
      Object.assign(c.state, { fam, appr, help });
      c.state.apprList = appr.ok ? appr.data.approvals || [] : [];
      const act = fam.ok ? (fam.data.members || []).filter((m) => m.status === "active") : [];
      c.state.per = await Promise.all(act.map(async (m) => ({
        m, orders: await settle(api("GET", `/api/orders/active?for_user_id=${m.user_id}`)),
        spend: await settle(api("GET", `/api/family/members/${m.id}/spending?period=week`)),
      })));
    },
    render(c) {
      const { fam, appr, help, per } = c.state;
      const helps = help.ok ? (help.data.help_requests || []).filter((h) => h.status === "sent") : [];
      const members = fam.ok ? fam.data.members || [] : [];
      const me = S.me().user;
      return html`<div class="bm-stack bm-stack--loose">
        <h1 class="bm-h1">${me.display_name}님, 가족 식사를 챙겨요</h1>
        ${helps.length ? sec("도움 요청", html`${helps.map((h) => html`<div class="bm-card bm-help-card bm-stack bm-stack--tight" role="alert"><p class="bm-h3">${icon("help-hand")} ${h.display_name}님이 도움을 요청했어요</p>
          <p class="bm-sub">${kst(h.created_at)}${h.screen ? ` · 화면: ${h.screen}` : ""}${h.order_id ? " · 주문 관련" : ""}</p>
          <div class="bm-actions bm-actions--row"><button type="button" class="bm-btn bm-btn--primary" data-act="seen" data-id="${h.id}">확인했어요</button>${h.order_id ? html`<a class="bm-btn" href="#/order/${h.order_id}">주문 보기</a>` : ""}</div></div>`)}
          <p class="bm-caption">'확인했어요'를 누르면 어르신 화면에 "보호자가 봤어요"가 보여요. 전화·문자는 보내지 않아요.</p>`) : ""}
        ${!help.ok ? inlineError(help.err, "retry", "도움 요청") : ""}
        ${appr.ok ? (c.state.apprList.length ? sec(`승인 기다리는 요청 ${c.state.apprList.length}건`, html`<div class="bm-grid">${c.state.apprList.map((a) => apprCard(a))}</div>`, html`<a class="bm-link" href="#/approvals">모두 보기</a>`) : "") : inlineError(appr.err, "retry", "승인 요청")}
        ${!fam.ok ? errorState(fam.err) : !members.length ? empty("아직 가족이 없어요", "어르신이나 아이를 가족으로 추가하면 주문·한도·승인을 여기에서 챙길 수 있어요.", { label: "가족 추가하기", href: "#/family/new" })
          : sec("가족별 지금 주문", html`<div class="bm-grid">${members.map((m) => {
            const pp = per.find((x) => x.m.id === m.id);
            let body;
            if (m.status !== "active") body = html`<p class="bm-sub">${statusBadgeM(m)}</p><a class="bm-link" href="#/member/${m.id}">연결 마치기</a>`;
            else {
              const os = pp && pp.orders.ok ? pp.orders.data.orders || [] : null;
              const sp = pp && pp.spend.ok ? pp.spend.data : null;
              body = html`${os == null ? inlineError(pp.orders.err, null, "주문") : os.length ? os.map((o) => html`<a class="bm-status bm-notice--link" href="#/order/${o.id}"><p class="bm-status__now">${o.status_label}</p><p class="bm-status__desc">${o.restaurant.name} · ${itemsText(o.items)}</p></a>`) : html`<p class="bm-sub">진행 중인 주문이 없어요.</p>`}
                ${sp ? meter("이번 주", sp.limit ? { max: sp.limit.max, used: sp.limit.used, remaining: sp.limit.remaining } : { used: sp.total_amount }) : pp && !pp.spend.ok ? inlineError(pp.spend.err, null, "지출") : ""}`;
            }
            return html`<article class="bm-card bm-stack bm-stack--tight"><div class="bm-member">${avatar(m)}<div class="bm-grow"><p class="bm-h3">${m.display_name}</p><p>${ROLE_BADGE(m)}</p></div><a class="bm-btn bm-btn--sm" href="#/member/${m.id}">관리</a></div>${body}</article>`;
          })}</div>`)}
        <div class="bm-actions"><button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="proxy">${icon("cart")}대신 주문하기</button>
          <a class="bm-btn bm-btn--block" href="#/shop">${icon("store")}가게 둘러보기</a></div>
        <p class="bm-caption">가족이 받은 주문 내역은 연결된 동안 보호자가 볼 수 있어요. 가족은 언제든 연결을 끊을 수 있고, 내가 본 기록은 가족에게 남아요.</p>
      </div>`;
    },
    actions: {
      ...apprActions,
      proxy: () => startProxy(S),
      async seen(el, e, c) { try { await api("POST", `/api/help-requests/${el.dataset.id}/seen`); toast("확인했다고 알렸어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
    },
    onEvent(evs, c) { if (evs.some((e) => /^(approval|help|order|family|limits)\./.test(e.type))) c.reload(); },
  });

  /* ───── P-02 가족 관리 ───── */
  /* P-02 가족: 어르신·아이 여러 명을 카드로 나란히. 구성원마다 [한도] [허용 메뉴] [주문마다 내 허락 받기] [화면 설정](D31) */
  const family = () => ({
    title: "가족",
    async load(c) {
      c.state.fam = await loadFamily();
      const ms = c.state.fam.members || [];
      const lims = await Promise.all(ms.map((m) => (m.status === "active" ? settle(api("GET", `/api/family/members/${m.id}/limits`)) : Promise.resolve(null))));
      c.state.lims = Object.fromEntries(ms.map((m, i) => [m.id, lims[i]]));
    },
    render(c) {
      const ms = c.state.fam.members || [];
      const order = [...ms.filter((m) => m.member_role === "senior"), ...ms.filter((m) => m.member_role !== "senior")];
      const card = (m) => {
        const lr = c.state.lims[m.id], L = lr && lr.ok ? lr.data.limits : null;
        const k = L ? apKey(L) : null, locked = apLocked(L);
        const tabBtn = (tab, label, ic) => html`<a class="bm-btn bm-btn--sm" href="#/member/${m.id}?tab=${tab}">${icon(ic)}${label}</a>`;
        return html`<article class="bm-card bm-stack bm-stack--tight bm-member-card" aria-label="${m.display_name}">
          <div class="bm-member">${avatar(m)}<div class="bm-grow"><p class="bm-h3">${m.display_name}${m.relation_label ? ` (${m.relation_label})` : ""}</p><div class="bm-tags">${ROLE_BADGE(m)}${statusBadgeM(m)}${m.is_demo ? badge("demo", "데모 가족") : ""}</div></div></div>
          ${m.status !== "active" ? html`<p class="bm-sub">연결이 끝나면 한도·허용 메뉴·허락 규칙을 정할 수 있어요.</p><a class="bm-btn bm-btn--primary" href="#/member/${m.id}?tab=link">연결 마치기</a>`
            : !L ? inlineError(lr && lr.err, "retry", "한도")
            : html`<dl class="bm-summary bm-summary--compact"><div class="bm-summary__row"><dt>한도</dt><dd>${limitSummary(L)}</dd></div><div class="bm-summary__row"><dt>메뉴</dt><dd>${menuSummary(m, L)}</dd></div></dl>
              <label class="bm-switch"><span class="bm-switch__text"><span>주문마다 내 허락 받기</span><span class="bm-switch__state">${locked ? "이 아이는 항상 허락이 필요해서 끌 수 없어요" : L[k] ? "켜져 있어요 — 주문할 때마다 내게 물어봐요" : "꺼져 있어요 — 한도 안이면 바로 주문돼요"}</span></span>
                <input type="checkbox" role="switch" data-change="eachApproval" data-id="${m.id}" ${L[k] ? raw("checked") : ""} ${locked ? raw("disabled") : ""}><span class="bm-switch__track"></span></label>`}
          <div class="bm-actions bm-actions--row bm-actions--wrap">${tabBtn("limits", "한도", "coin")}${tabBtn("menus", "허용 메뉴", "menu")}${tabBtn("screen", "화면 설정", "text-size")}${tabBtn(m.member_role === "senior" ? "food" : "link", m.member_role === "senior" ? "건강·알레르기" : "연결", m.member_role === "senior" ? "leaf" : "family")}</div>
        </article>`;
      };
      return html`<div class="bm-stack">
        <h1 class="bm-h1">가족</h1>
        ${ms.length ? html`<p class="bm-sub">어르신 ${ms.filter((m) => m.member_role === "senior").length}명 · 아이 ${ms.filter((m) => m.member_role === "child").length}명. 구성원마다 한도·허용 메뉴·허락 규칙을 따로 정해요.</p>
          <div class="bm-grid">${order.map(card)}</div>`
          : empty("아직 가족이 없어요", "어르신이나 아이를 추가하고, 가족 번호를 그 기기에 넣으면 연결돼요.")}
        <a class="bm-btn bm-btn--primary bm-btn--block" href="#/family/new">${icon("plus")}가족 추가하기</a>
        <p class="bm-caption">가족은 10명까지 추가할 수 있어요. 한도·허락 판단은 서버가 해요.</p></div>`;
    },
    changes: { eachApproval: (el, e, c) => toggleEachApproval(el, c, memberById(el.dataset.id), c.state.lims[el.dataset.id]) },
    onEvent(evs, c) { if (evs.some((e) => /^(family|limits)\./.test(e.type))) c.reload(); },
  });
  async function toggleEachApproval(el, c, m, lr) {
    const L = lr && lr.ok ? lr.data.limits : null; if (!L || !m) return;
    const on = el.checked;
    const ok = await sheet({ title: on ? "주문마다 허락을 받을까요?" : "허락 없이 주문되게 할까요?",
      desc: on ? `${m.display_name}님이 주문할 때마다 내게 승인 요청이 와요. 내가 승인해야 주문이 들어가요.` : `한도·허용 메뉴·주문 시간 안의 주문은 내 허락 없이 바로 들어가요(테스트 결제). 한도를 넘으면 그때는 물어봐요.`,
      confirm: on ? "켜기" : "끄기" });
    if (!ok) { el.checked = !on; return; }
    try { await api("PUT", `/api/family/members/${m.id}/limits`, { [apKey(L)]: on }); toast(on ? "주문마다 허락을 받아요" : "한도 안 주문은 바로 들어가요"); c.reload(); }
    catch (err) { el.checked = !on; await sheet({ title: "바꾸지 못했어요", desc: err.code === "preschool_approval_locked" ? "미취학 아이는 항상 허락이 필요해서 끌 수 없어요." : errMsg(err), cancel: "확인" }); }
  }
  /* 가족 추가: 1단계 유형(어르신/아이) → 2단계 이름·연령대 → 유형별 설정 순서(D31) */
  const familyNew = (p, query) => ({
    title: "가족 추가",
    render() {
      const type = query.get("type");
      if (type !== "senior" && type !== "child") {
        const choice = (t, title, desc, next) => html`<a class="bm-card bm-card--link bm-stack bm-stack--tight" href="#/family/new?type=${t}" data-type="${t}">
          <div class="bm-member"><span class="bm-avatar bm-avatar--lg bm-avatar--${t}" aria-hidden="true">${t === "senior" ? "어" : "아"}</span><div class="bm-grow"><p class="bm-h2">${title}</p><p class="bm-sub">${desc}</p></div>${icon("chevron-right")}</div>
          <p class="bm-caption">다음에 정할 것: ${next}</p></a>`;
        return html`<div class="bm-stack">${back("#/family", "가족")}<h1 class="bm-h1">누구를 추가할까요?</h1>
          <p class="bm-sub">고른 유형에 따라 보이는 메뉴와 다음 설정이 달라져요.</p>
          ${choice("senior", "어르신", "건강·부드러운 음식 중심으로 추천해요.", "건강·알레르기 · 부드러운 음식 · 허용 메뉴 · 한도")}
          ${choice("child", "어린이", "보호자가 허용한 음식만 그림으로 보여요.", "허용 메뉴 · 알레르기 · 주문 시간 · 한도")}</div>`;
      }
      const child = type === "child";
      return html`<div class="bm-stack">${back("#/family/new", "유형 다시 고르기")}<h1 class="bm-h1">${child ? "어린이" : "어르신"} 추가하기</h1>
        ${notice("demo", "시연용이에요", "실제 이름·정보를 넣지 마세요. 아이는 별명과 연령대만 받아요(생년월일·연락처·주소 칸 없음).")}
        <form class="bm-stack" data-form="add" novalidate>
          <input type="hidden" name="member_role" value="${type}">
          <div class="bm-field"><label class="bm-label" for="fm-name">부를 이름</label><input class="bm-input" id="fm-name" name="display_name" maxlength="20" autocomplete="off" placeholder="예: 어머니, 하늘"></div>
          <div class="bm-field"><label class="bm-label" for="fm-rel">관계(골라도 돼요)</label><input class="bm-input" id="fm-rel" name="relation_label" maxlength="20" autocomplete="off" placeholder="예: 어머니, 딸"></div>
          <div class="bm-field"><label class="bm-label" for="fm-gt">가족 화면에서 나를 부를 이름(골라도 돼요)</label><input class="bm-input" id="fm-gt" name="guardian_title" maxlength="20" autocomplete="off" placeholder="예: 딸, 엄마"></div>
          <div id="child-only" class="bm-stack" ${child ? "" : raw("hidden")}>
            <fieldset class="bm-fieldset bm-stack bm-stack--tight" data-field="child_age_band"><legend class="bm-label">연령대</legend>
              <label class="bm-check"><input type="radio" name="child_age_band" value="preschool"><span class="bm-check__box"></span><span>미취학</span></label>
              <label class="bm-check"><input type="radio" name="child_age_band" value="lower_elementary"><span class="bm-check__box"></span><span>초등 저학년</span></label></fieldset>
            <label class="bm-check" data-field="guardian_consent"><input type="checkbox" name="guardian_consent"><span class="bm-check__box"></span><span>이 아이의 법정대리인으로서 아이 정보(별명·연령대)를 밥마중에 등록하는 데 동의해요</span></label></div>
          <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">추가하기</button></form></div>`;
    },
    forms: {
      async add(f) {
        const fd = new FormData(f); const role = fd.get("member_role"); const errs = {};
        if (!fd.get("display_name").trim()) errs.display_name = "부를 이름을 적어 주세요.";
        if (role === "child" && !fd.get("child_age_band")) errs.child_age_band = "연령대를 골라 주세요.";
        if (role === "child" && !fd.get("guardian_consent")) errs.guardian_consent = "보호자 동의가 있어야 아이를 추가할 수 있어요.";
        if (Object.keys(errs).length) { showFieldErrors(f, errs); return; }
        const body = { member_role: role, display_name: fd.get("display_name").trim() };
        ["relation_label", "guardian_title"].forEach((k) => { const v = fd.get(k).trim(); if (v) body[k] = v; });
        if (role === "child") { body.child_age_band = fd.get("child_age_band"); body.guardian_consent = true; }
        const b = f.querySelector("[type=submit]"); setBusy(b, true, "추가하는 중");
        try { const r = await api("POST", "/api/family/members", body); toast("가족을 추가했어요. 이제 가족 번호를 만들어 주세요."); go(`#/member/${r.member.id}?tab=link&setup=1`); }
        catch (err) { setBusy(b, false); if (err.fields) showFieldErrors(f, err.fields); else await sheet({ title: "추가하지 못했어요", desc: errMsg(err), cancel: "확인" }); }
      },
    },
  });

  /* ───── P-03 가족 상세(탭: 연결·한도·음식·화면·기억) ───── */
  const TABS = [["link", "연결·기기"], ["limits", "한도"], ["menus", "허용 메뉴"], ["food", "음식·건강"], ["screen", "화면"], ["memory", "기억"]];
  const member = (p, query) => ({
    title: "가족 관리",
    async load(c) {
      c.state.tab = query.get("tab") || "limits";
      const [m] = await Promise.all([api("GET", `/api/family/members/${p.id}`), settle(loadFamily())]);
      c.state.m = m.member;
      c.state.lim = await settle(api("GET", `/api/family/members/${p.id}/limits`));
      const t = c.state.tab, uid = c.state.m.user_id;
      if (t === "link") c.state.sess = await settle(api("GET", `/api/family/members/${p.id}/sessions`));
      if (t === "limits") {
        const [sm, rs] = await Promise.all([settle(api("GET", `/api/family/members/${p.id}/stored-method`)), settle(api("GET", "/api/restaurants?limit=50"))]);
        c.state.sm = sm; c.state.rs = rs;
      }
      if (t === "food") {
        const [prof, hc] = await Promise.all([settle(api("GET", `/api/profile?for_user_id=${uid}`)), settle(api("GET", "/api/health-conditions"))]);
        c.state.prof = prof; c.state.hc = hc;
      }
      if (t === "menus") c.state.menus = await settle(c.state.m.member_role === "child" ? loadChildCandidates(c.state.m, uid) : loadAllowable(uid));
      if (t === "screen") { const [o, s] = await Promise.all([api("GET", "/api/ui-settings/options"), settle(api("GET", `/api/family/members/${p.id}/ui-settings`))]); c.state.opt = o.options; c.state.ui = s; }
      if (t === "memory") c.state.mem = await settle(api("GET", `/api/memory?for_user_id=${uid}&limit=30`));
    },
    render(c) {
      const m = c.state.m, t = c.state.tab;
      const lim = c.state.lim.ok ? c.state.lim.data : null;
      let body = "";
      if (t === "link") body = linkTab(c);
      else if (m.status !== "active" && t !== "screen") body = notice("warning", "아직 연결되지 않았어요", m.status === "pending_consent" ? "어르신이 자기 화면에서 연결을 받아들이면 한도·음식·기억을 볼 수 있어요." : "‘연결·기기’ 탭에서 가족 번호를 만들어 그 기기에 넣어 주세요.");
      else if (t === "limits") body = limitsTab(c);
      else if (t === "menus") body = allowMenus(c);
      else if (t === "food") body = foodTab(c);
      else if (t === "screen") body = screenTab(c);
      else if (t === "memory") body = memoryTab(c);
      return html`<div class="bm-stack">
        ${back("#/family", "가족")}
        <div class="bm-member">${avatar(m, true)}<div class="bm-grow bm-stack bm-stack--tight"><h1 class="bm-h1">${m.display_name}</h1><div class="bm-tags">${ROLE_BADGE(m)}${statusBadgeM(m)}${m.is_demo ? badge("demo", "데모 가족") : ""}</div></div></div>
        ${m.status === "active" && lim ? html`<label class="bm-switch"><span class="bm-switch__text"><span>주문 잠시 멈춤</span><span class="bm-switch__state">${lim.limits.paused ? "켜져 있어요 — 이 가족은 지금 주문할 수 없어요" : "꺼져 있어요"}</span></span><input type="checkbox" role="switch" data-change="pause" ${lim.limits.paused ? raw("checked") : ""}><span class="bm-switch__track"></span></label>` : ""}
        ${m.status === "active" ? html`<div class="bm-actions bm-actions--row"><button type="button" class="bm-btn" data-act="proxy">${icon("cart")}대신 주문하기</button><a class="bm-btn" href="#/orders?for=${m.user_id}">${icon("orders")}주문 내역</a></div>` : ""}
        <div class="bm-tabs" role="tablist" aria-label="가족 관리">${TABS.map(([k, l]) => html`<a class="bm-tab" role="tab" href="#/member/${m.id}?tab=${k}" aria-selected="${t === k}">${l}</a>`)}</div>
        <div role="tabpanel" class="bm-stack">${body}</div></div>`;
    },
    changes: {
      async pause(el, e, c) {
        const on = el.checked;
        const ok = await sheet({ title: on ? "주문을 잠시 멈출까요?" : "주문을 다시 열까요?", desc: on ? `${c.state.m.display_name}님은 다시 열 때까지 주문할 수 없어요.` : "한도 안에서 다시 주문할 수 있어요.", confirm: on ? "멈추기" : "다시 열기", danger: on });
        if (!ok) { el.checked = !on; return; }
        try { await api("POST", `/api/family/members/${p.id}/limits/${on ? "pause" : "resume"}`); toast(on ? "주문을 멈췄어요" : "주문을 다시 열었어요"); c.reload(); } catch (err) { el.checked = !on; toast(errMsg(err)); }
      },
      allowmode(el) { const box = $("#allow-rest"); if (box) box.hidden = el.value !== "allowlist"; },
      menumode(el) { const a = $("#allow-menus"), x = $("#excl-menus"); if (a) a.hidden = el.value !== "allowlist"; if (x) x.hidden = el.value === "allowlist"; },
      async soft(el, e, c) {
        const on = el.checked, uid = c.state.m.user_id;
        const cur = c.state.prof && c.state.prof.ok ? (c.state.prof.data.items || []).find((i) => i.kind === "required_tag" && i.key === SOFT_TAG) : null;
        try {
          if (on && !cur) await api("POST", "/api/profile/items", { for_user_id: uid, kind: "required_tag", key: SOFT_TAG });
          if (!on && cur) await api("DELETE", `/api/profile/items/${cur.id}`);
          toast(on ? "부드러운 음식만 추천해요" : "부드러운 음식 조건을 뺐어요"); c.reload();
        } catch (err) { el.checked = !on; toast(errMsg(err)); }
      },
      hours(el) { const box = $("#hours-box"); if (box) box.hidden = !el.checked; },
      fkind(el, e, c) { c.state.fkind = el.value; const k = $("#pf-keybox"); if (k) k.innerHTML = String(keyInput(el.value, c)); },
    },
    forms: {
      limits: (f, e, c) => saveLimits(f, c),
      async edit(f, e, c) {
        const fd = new FormData(f); const body = {};
        ["display_name", "relation_label", "guardian_title"].forEach((k) => { const v = (fd.get(k) || "").trim(); if (k === "display_name" && !v) return; body[k] = v || null; });
        if (fd.get("child_age_band")) body.child_age_band = fd.get("child_age_band");
        if (!body.display_name) { showFieldErrors(f, { display_name: "부를 이름을 적어 주세요." }); return; }
        try { await api("PATCH", `/api/family/members/${p.id}`, body); toast("저장했어요"); c.reload(); } catch (err) { if (err.fields) showFieldErrors(f, err.fields); else toast(errMsg(err)); }
      },
      addItem: (f, e, c) => addProfileItem(f, c),
    },
    actions: {
      proxy: (el, e, c) => startProxy(S, c.state.m),
      async invite(el, e, c) {
        if (c.state.m.invite && !(await sheet({ title: "새 가족 번호를 만들까요?", desc: "전에 만든 번호는 더 쓸 수 없어요.", confirm: "새로 만들기" }))) return;
        setBusy(el, true, "만드는 중");
        try { c.state.invite = (await api("POST", `/api/family/members/${p.id}/invite`)).invite; const m = await api("GET", `/api/family/members/${p.id}`); c.state.m = m.member; c.rerender(); }
        catch (err) { setBusy(el, false); toast(errMsg(err)); }
      },
      async revokeInvite(el, e, c) { try { await api("DELETE", `/api/family/members/${p.id}/invite`); c.state.invite = null; toast("가족 번호를 지웠어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async logoutDevices(el, e, c) {
        if (!(await sheet({ title: "이 가족의 기기를 모두 로그아웃할까요?", desc: "다시 쓰려면 새 가족 번호가 필요해요.", confirm: "모두 로그아웃", danger: true }))) return;
        try { const r = await api("DELETE", `/api/family/members/${p.id}/sessions`); toast(`기기 ${r.revoked || 0}대를 로그아웃했어요`); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async unlink(el, e, c) {
        const m = c.state.m;
        if (!(await sheet({ title: `${m.display_name}님을 가족에서 뺄까요?`, desc: "연결이 끊기고 그 기기들은 로그아웃돼요. 주문 내역은 남아요.", confirm: "가족에서 빼기", danger: true, alert: true }))) return;
        try { await api("DELETE", `/api/family/members/${p.id}`); toast("가족에서 뺐어요"); go("#/family"); } catch (err) { toast(errMsg(err)); }
      },
      async storedOn(el, e, c) {
        if (!(await sheet({ title: "무인 결제에 동의할까요?", desc: "내가 자리에 없어도, 한도와 승인 조건 안의 주문은 등록한 테스트 결제수단으로 결제돼요(실제 카드 아님). 언제든 철회할 수 있어요.", confirm: "동의하기" }))) return;
        try { await api("PUT", `/api/family/members/${p.id}/stored-method`, { agree: true }); toast("무인 결제에 동의했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async storedOff(el, e, c) {
        if (!(await sheet({ title: "무인 결제 동의를 철회할까요?", desc: "이제부터는 주문마다 내가 결제창에서 결제해야 해요.", confirm: "철회하기", danger: true }))) return;
        try { await api("DELETE", `/api/family/members/${p.id}/stored-method`); toast("철회했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async revoke(el, e, c) {
        if (!(await sheet({ title: "결제 권한을 해제할까요?", desc: "이 가족은 주문할 수 없게 돼요. 다시 켜려면 한도를 다시 저장하고 동의해야 해요.", confirm: "해제하기", danger: true, alert: true }))) return;
        try { await api("POST", `/api/family/members/${p.id}/limits/revoke-payment`); toast("결제 권한을 해제했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async saveRest(el, e, c) {
        const mode = ($("input[name=restaurants_mode]:checked") || {}).value || "all";
        const ids = $$("input[name=allow_r]:checked").map((x) => Number(x.value));
        try { await api("PUT", `/api/family/members/${p.id}/limits/allowed-restaurants`, { restaurants_mode: mode, restaurant_ids: ids }); toast("허용 가게를 저장했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async saveMenus(el, e, c) {
        const child = c.state.m.member_role === "child";
        const mode = child ? "allowlist" : (($("input[name=menus_mode]:checked") || {}).value || "all");
        const ids = $$("input[name=allow_m]:checked").map((x) => Number(x.value));
        if (mode === "allowlist" && !ids.length && !(await sheet({ title: "고른 메뉴가 없어요", desc: child ? "이대로 저장하면 아이 화면에 아무것도 보이지 않아요." : "이대로 저장하면 어르신 화면에 추천 메뉴가 보이지 않아요.", confirm: "그래도 저장" }))) return;
        setBusy(el, true, "저장하는 중");
        const body = { menus_mode: mode, menu_ids: ids };
        if (!child) body.excluded_menu_ids = mode === "all" ? $$("input[name=excl_m]:checked").map((x) => Number(x.value)) : [];
        try { await api("PUT", `/api/family/members/${p.id}/limits/allowed-menus`, body); toast("허용 메뉴를 저장했어요"); c.reload(); } catch (err) { setBusy(el, false); toast(errMsg(err)); }
      },
      async pconfirm(el, e, c) { try { await api("POST", `/api/profile/items/${el.dataset.id}/confirm`); toast("확인했어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async pretract(el, e, c) { try { await api("POST", `/api/profile/items/${el.dataset.id}/retract`); toast("철회했어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async pdel(el, e, c) {
        const sens = el.dataset.sensitive === "1";
        if (!(await sheet({ title: "이 정보를 지울까요?", desc: sens ? "지우면 이 기준으로 막히던 메뉴를 주문할 수 있게 돼요. 확실할 때만 지워 주세요." : "추천과 음성 안내에서 바로 빠져요.", confirm: "지우기", danger: true, alert: sens }))) return;
        try { await api("DELETE", `/api/profile/items/${el.dataset.id}`); toast("지웠어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async consent(el, e, c) {
        if (!(await sheet({ title: "아이의 건강·알레르기 정보 저장에 동의할까요?", desc: "알레르기 차단과 음식 추천에만 써요. 언제든 철회할 수 있고, 철회하면 지워져요. 시연에서는 실제 정보를 넣지 마세요.", confirm: "동의하기" }))) return;
        try { await api("POST", "/api/consents", { for_user_id: c.state.m.user_id, kind: "health_info", granted: true }); toast("동의했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async seg(el, e, c) {
        const k = el.dataset.k; let v = el.dataset.v; v = v === "true" ? true : v === "false" ? false : Number(v);
        try { c.state.ui = { ok: true, data: await api("PUT", `/api/family/members/${p.id}/ui-settings`, { [k]: v }) }; c.rerender(); toast(`저장했어요. ${c.state.m.display_name}님 화면에 바로 반영돼요.`); }
        catch (err) { toast(err.code === "link_not_active" ? "어르신이 연결을 받아들인 뒤에 바꿀 수 있어요." : "저장하지 못했어요. 다시 눌러 주세요."); }
      },
      async medit(el, e, c) {
        const it = (c.state.mem.data.notes || []).find((x) => String(x.id) === el.dataset.id);
        const fd = await sheet({ title: "기억 고치기", body: html`<div class="bm-field"><label class="bm-label" for="me-v">내용</label><input class="bm-input" id="me-v" name="value" value="${typeof it.value === "string" ? it.value : ""}" maxlength="200" autocomplete="off"></div>`, confirm: "고치기", validate: (f) => (!f.get("value").trim() ? "내용을 적어 주세요." : "") });
        if (!fd) return;
        try { await api("PATCH", `/api/memory/${it.id}`, { value: fd.get("value").trim() }); toast("고쳤어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async mdel(el, e, c) {
        if (!(await sheet({ title: "이 기억을 지울까요?", desc: "추천과 음성 비서에서 바로 빠져요.", confirm: "지우기", danger: true }))) return;
        try { await api("DELETE", `/api/memory/${el.dataset.id}`); toast("지웠어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async mmore(el, e, c) {
        const d = c.state.mem.data; const last = d.notes[d.notes.length - 1];
        try { const r = await api("GET", `/api/memory?for_user_id=${c.state.m.user_id}&limit=30&before=${last.id}`); d.notes.push(...(r.notes || [])); d.has_more = r.has_more; c.rerender(); } catch (err) { toast(errMsg(err)); }
      },
      fchip(el) { const inp = $("#pf-key"); if (inp) { inp.value = el.dataset.v; inp.focus(); } },
    },
    onEvent(evs, c) { if (evs.some((e) => /^(family|limits|ui_settings|profile|memory)\./.test(e.type))) c.reload(); },
  });

  /* 유형별 설정 순서(D31): 어르신은 건강·알레르기·부드러운 음식, 아이는 허용 메뉴·알레르기·주문 시간 */
  function setupSteps(m) {
    const linked = m.status === "active";
    const step = (done, label, tab, hint) => html`<li class="bm-list-row"><span class="bm-list-row__lead">${icon(done ? "check-circle" : "chevron-right")}</span><span class="bm-list-row__main"><span class="bm-list-row__title">${label}</span>${hint ? html`<span class="bm-list-row__sub">${hint}</span>` : ""}</span>
      ${tab && linked ? html`<a class="bm-btn bm-btn--sm" href="#/member/${m.id}?tab=${tab}">정하기</a>` : ""}</li>`;
    const steps = m.member_role === "senior" ? [
      step(linked || m.status === "pending_consent", "가족 번호로 기기 연결", null, "아래에서 번호를 만들어요"),
      step(linked, "어르신 연결 동의", null, "어르신 화면에서 받아들여요"),
      step(false, "건강·알레르기·부드러운 음식", "food", "추천과 주문 확인에 쓰여요"),
      step(false, "추천할 메뉴", "menus", "모든 메뉴 또는 고른 메뉴만"),
      step(false, "한도·주문마다 허락", "limits", ""),
    ] : [
      step(linked, "가족 번호로 기기 연결", null, "아이 기기에서 번호를 넣으면 바로 연결돼요"),
      step(false, "고를 수 있는 음식", "menus", "고른 음식만 아이 화면에 보여요"),
      step(false, "알레르기", "food", "알레르기 재료가 든 음식은 막혀요"),
      step(false, "주문 시간·한도·주문마다 허락", "limits", ""),
    ];
    return html`<section class="bm-stack bm-stack--tight" aria-label="설정 순서"><h2 class="bm-h2">${m.member_role === "senior" ? "어르신" : "아이"} 설정 순서</h2>
      <ol class="bm-list">${steps}</ol>${linked ? "" : html`<p class="bm-caption">연결이 끝나야 나머지를 정할 수 있어요.</p>`}</section>`;
  }
  function linkTab(c) {
    const m = c.state.m, inv = c.state.invite;
    const sess = c.state.sess;
    const digits = inv ? String(inv.code_display || inv.code).replace(/\D/g, "").split("") : [];
    return html`${setupSteps(m)}
      ${m.status !== "active" ? html`<section class="bm-stack"><h2 class="bm-h2">가족 번호로 기기 연결</h2>
        <ol class="bm-stack bm-stack--tight bm-body"><li>1. 아래에서 가족 번호(8자리)를 만들어요.</li><li>2. ${m.display_name}님 기기에서 밥마중 첫 화면 → ‘${m.member_role === "senior" ? "어르신" : "어린이"}로 시작’ → 번호를 눌러요.</li>
          ${m.member_role === "senior" ? html`<li>3. 어르신이 화면에서 연결을 받아들이면 끝나요(받아들이기 전에는 주문 내역을 볼 수 없어요).</li>` : html`<li>3. 아이는 번호를 넣으면 바로 연결돼요.</li>`}</ol>
        ${inv ? html`<div class="bm-invite bm-stack" aria-live="polite"><p class="bm-key">가족 번호</p>
            <div class="bm-code bm-code--8" role="img" aria-label="가족 번호 ${digits.join(" ")}">${digits.map((d) => html`<span class="bm-code__slot is-filled">${d}</span>`)}</div>
            <p class="bm-sub">${kstTime(inv.expires_at)}까지(${Math.round((inv.ttl_sec || 900) / 60)}분) 한 번만 쓸 수 있어요. 이 화면을 닫으면 번호를 다시 볼 수 없어요.</p>
            <p class="bm-caption">아이 화면에는 이 번호를 보여 주지 않아요. 직접 눌러 주세요.</p></div>`
          : m.invite ? notice("", "만든 가족 번호가 있어요", `${kstTime(m.invite.expires_at)}까지 쓸 수 있어요. 번호가 기억나지 않으면 새로 만들어 주세요.`) : ""}
        <div class="bm-actions bm-actions--row"><button type="button" class="bm-btn bm-btn--primary" data-act="invite">${inv || m.invite ? "새 번호 만들기" : "가족 번호 만들기"}</button>${inv || m.invite ? html`<button type="button" class="bm-btn" data-act="revokeInvite">번호 지우기</button>` : ""}</div></section>` : ""}
      ${m.status === "active" ? notice("success", "연결돼 있어요", m.member_role === "senior" ? "어르신이 연결을 받아들였어요. 어르신은 언제든 연결을 끊을 수 있고, 내가 주문 내역을 본 기록은 어르신이 볼 수 있어요." : "아이 화면에는 ‘엄마 아빠가 볼 수 있어요’가 계속 보여요.") : ""}
      ${notice("", "공유 범위 안내", "연결된 동안 보호자는 이 가족의 주문 내역을 그대로 봐요. 항목별로 공유를 끄는 기능은 두지 않기로 했어요(CEO 결정 D27). 대신 연결 전 본인 동의, 화면 안내, 열람 기록, 언제든 연결 끊기를 지켜요.")}
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">연결된 기기</h2>
        ${!sess ? loading() : !sess.ok ? inlineError(sess.err, "retry") : (sess.data.sessions || []).length ? html`<ul class="bm-list">${sess.data.sessions.map((s) => html`<li><div class="bm-list-row"><span class="bm-list-row__lead">${icon("phone")}</span><span class="bm-list-row__main"><span class="bm-list-row__title">${s.device_label || "기기"}</span><span class="bm-list-row__sub">마지막 사용 ${kst(s.last_seen_at)} · ${kst(s.expires_at)}까지</span></span></div></li>`)}</ul>
          <button type="button" class="bm-btn bm-btn--danger" data-act="logoutDevices">기기 모두 로그아웃</button>` : html`<p class="bm-sub">연결된 기기가 없어요.</p>`}</section>
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">정보 고치기</h2>
        <form class="bm-stack" data-form="edit" novalidate>
          <div class="bm-field"><label class="bm-label" for="ed-n">부를 이름</label><input class="bm-input" id="ed-n" name="display_name" value="${m.display_name}" maxlength="20" autocomplete="off"></div>
          <div class="bm-field"><label class="bm-label" for="ed-r">관계</label><input class="bm-input" id="ed-r" name="relation_label" value="${m.relation_label || ""}" maxlength="20" autocomplete="off"></div>
          <div class="bm-field"><label class="bm-label" for="ed-g">나를 부를 이름</label><input class="bm-input" id="ed-g" name="guardian_title" value="${m.guardian_title || ""}" maxlength="20" autocomplete="off"></div>
          ${m.member_role === "child" ? html`<fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-label">연령대</legend>
            <label class="bm-check"><input type="radio" name="child_age_band" value="preschool" ${m.child_age_band === "preschool" ? raw("checked") : ""}><span class="bm-check__box"></span><span>미취학</span></label>
            <label class="bm-check"><input type="radio" name="child_age_band" value="lower_elementary" ${m.child_age_band === "lower_elementary" ? raw("checked") : ""}><span class="bm-check__box"></span><span>초등 저학년</span></label></fieldset>` : ""}
          <button type="submit" class="bm-btn">저장하기</button></form></section>
      <button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="unlink">${icon("trash")}가족에서 빼기(연결 해제)</button>`;
  }

  function limitsTab(c) {
    if (!c.state.lim.ok) return inlineError(c.state.lim.err, "retry", "한도");
    const { limits: L, status: st } = c.state.lim.data;
    const m = c.state.m;
    const num = (k, label, hint) => html`<div class="bm-field"><label class="bm-label" for="lm-${k}">${label}</label><input class="bm-input" id="lm-${k}" name="${k}" type="number" inputmode="numeric" min="0" step="1000" value="${L[k] == null ? "" : L[k]}" placeholder="비우면 한도 없음"><p class="bm-hint">${hint}</p></div>`;
    const hrs = (L.allowed_hours || [])[0];
    const rs = c.state.rs && c.state.rs.ok ? (c.state.rs.data.restaurants || []).filter((r) => !["candidate", "contacted", "onboarding"].includes(r.status)) : [];
    const sm = c.state.sm;
    return html`
      <section class="bm-stack"><h2 class="bm-h2">지금 쓴 금액</h2>
        ${st ? html`${meter("오늘", st.daily)}${meter("이번 주", st.weekly)}${meter("이번 달", st.monthly)}
          ${st.orderable_now === false ? notice("warning", "지금은 주문할 수 없는 상태예요", st.block_code ? ({ payment_paused: "주문을 잠시 멈춰 두었어요.", outside_allowed_hours: "주문할 수 있는 시간이 아니에요." }[st.block_code] || st.block_code) + (st.next_allowed_at ? ` ${kst(st.next_allowed_at)}부터 돼요.` : "") : "") : ""}` : html`<p class="bm-sub">아직 기록이 없어요.</p>`}
        <p class="bm-caption">테스트 결제 기준이에요. 환불되면 주문한 날의 한도가 되살아나요.</p></section>
      <form class="bm-stack" data-form="limits" novalidate><h2 class="bm-h2">한도 정하기</h2>
        ${num("per_order_max", "한 번 주문 한도", "한 번에 이 금액까지")}${num("daily_max", "하루 한도", "")}${num("weekly_max", "한 주 한도", "월요일 0시에 새로 시작해요")}${num("monthly_max", "한 달 한도", "")}
        ${num("approval_threshold", "이 금액 넘으면 내 승인 받기", "비우면 금액으로는 승인을 묻지 않아요")}
        ${sameQty(L)}
        <fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-label">한도를 넘으면</legend>
          <label class="bm-check"><input type="radio" name="over_limit_action" value="request_approval" ${L.over_limit_action !== "block" ? raw("checked") : ""}><span class="bm-check__box"></span><span>내게 승인 요청 보내기(기본)</span></label>
          <label class="bm-check"><input type="radio" name="over_limit_action" value="block" ${L.over_limit_action === "block" ? raw("checked") : ""}><span class="bm-check__box"></span><span>막기</span></label></fieldset>
        <label class="bm-switch"><span class="bm-switch__text"><span>주문마다 내 허락 받기</span><span class="bm-switch__state">${apLocked(L) ? "이 아이는 항상 허락이 필요해서 끌 수 없어요" : L[apKey(L)] ? "켜져 있어요 — 주문할 때마다 내게 물어봐요" : "꺼져 있어요 — 한도 안이면 바로 주문돼요"}</span></span><input type="checkbox" role="switch" name="each_approval" ${L[apKey(L)] ? raw("checked") : ""} ${apLocked(L) ? raw("disabled") : ""}><span class="bm-switch__track"></span></label>
        ${m.member_role === "child" && m.child_age_band === "lower_elementary" ? html`<label class="bm-switch"><span class="bm-switch__text"><span>한도 안이면 자동 승인</span><span class="bm-switch__state">${L.auto_approve_within_limits ? "켜져 있어요" : "꺼져 있어요(기본)"}</span></span><input type="checkbox" role="switch" name="auto_approve_within_limits" ${L.auto_approve_within_limits ? raw("checked") : ""}><span class="bm-switch__track"></span></label>` : ""}
        <label class="bm-switch"><span class="bm-switch__text"><span>주문할 수 있는 시간 정하기</span><span class="bm-switch__state">${hrs ? "정해져 있어요" : "언제든"}</span></span><input type="checkbox" role="switch" name="hours_on" data-change="hours" ${hrs ? raw("checked") : ""}><span class="bm-switch__track"></span></label>
        <div id="hours-box" class="bm-stack bm-stack--tight" ${hrs ? "" : raw("hidden")} data-field="allowed_hours">
          <div class="bm-chips" role="group" aria-label="요일">${WEEKDAYS.map((d, i) => html`<label class="bm-check"><input type="checkbox" name="day" value="${i}" ${!hrs || hrs.days.includes(i) ? raw("checked") : ""}><span class="bm-check__box"></span><span>${d}</span></label>`)}</div>
          <div class="bm-row"><div class="bm-field bm-grow"><label class="bm-label" for="lm-s">부터</label><input class="bm-input" id="lm-s" name="h_start" type="time" value="${hrs ? hrs.start : "11:00"}"></div>
            <div class="bm-field bm-grow"><label class="bm-label" for="lm-e">까지</label><input class="bm-input" id="lm-e" name="h_end" type="time" value="${hrs ? hrs.end : "20:00"}"></div></div></div>
        <p class="bm-caption">${L.updated_at ? `마지막으로 바꾼 때: ${kst(L.updated_at)}` : "아직 한 번도 바꾸지 않았어요."} 승인 요청은 ${L.approval_ttl_min || 15}분 동안 기다려요.</p>
        <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">저장하기</button></form>
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">주문할 수 있는 가게</h2>
        <label class="bm-check"><input type="radio" name="restaurants_mode" value="all" data-change="allowmode" ${L.restaurants_mode !== "allowlist" ? raw("checked") : ""}><span class="bm-check__box"></span><span>모든 가게</span></label>
        <label class="bm-check"><input type="radio" name="restaurants_mode" value="allowlist" data-change="allowmode" ${L.restaurants_mode === "allowlist" ? raw("checked") : ""}><span class="bm-check__box"></span><span>고른 가게만</span></label>
        <div id="allow-rest" class="bm-checklist" ${L.restaurants_mode === "allowlist" ? "" : raw("hidden")}>${c.state.rs && !c.state.rs.ok ? inlineError(c.state.rs.err, null, "가게 목록") : rs.length ? rs.map((r) => html`<label class="bm-check"><input type="checkbox" name="allow_r" value="${r.id}" ${(L.allowed_restaurant_ids || []).includes(r.id) ? raw("checked") : ""}><span class="bm-check__box"></span><span>${r.name}${r.is_demo ? " (데모 가게)" : ""}</span></label>`) : html`<p class="bm-sub">고를 수 있는 가게가 없어요.</p>`}</div>
        <button type="button" class="bm-btn" data-act="saveRest">가게 설정 저장</button></section>
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">무인 결제 ${testPayBadge()}</h2>
        ${!sm || !sm.ok ? inlineError(sm && sm.err, "retry", "무인 결제") : sm.data.consent ? html`<p class="bm-body">동의함 · ${sm.data.consent.method_label} · ${kst(sm.data.consent.consented_at)}</p><button type="button" class="bm-btn" data-act="storedOff">동의 철회</button>`
          : sm.data.supported === false ? html`<p class="bm-sub">지금 결제 방식에서는 무인 결제를 쓸 수 없어요. 주문마다 내가 결제창에서 결제해요.</p>`
          : html`<p class="bm-sub">동의하지 않으면 주문마다 내가 결제창에서 직접 결제해요.</p><button type="button" class="bm-btn" data-act="storedOn">무인 결제 동의하기</button>`}</section>
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">결제 권한</h2>${L.payment_revoked_at ? notice("danger", "결제 권한을 해제했어요", kst(L.payment_revoked_at)) : html`<button type="button" class="bm-btn bm-btn--danger" data-act="revoke">결제 권한 해제</button>`}</section>`;
  }
  // D34: 같은 메뉴 개수 기준(이번 주문 + 최근 60분). 판단은 서버가 한다.
  function sameQty(L) {
    const ready = Object.prototype.hasOwnProperty.call(L, "same_item_qty_threshold");
    const v = L.same_item_qty_threshold;
    return html`<div class="bm-field" data-field="same_item_qty_threshold"><label class="bm-label" for="lm-same_item_qty_threshold">같은 메뉴를 이만큼 넘게 시키면 내 승인 받기 (개)</label>
      <input class="bm-input" id="lm-same_item_qty_threshold" name="same_item_qty_threshold" type="number" inputmode="numeric" min="2" max="20" step="1" value="${v == null ? "" : v}" placeholder="비우면 끄기" ${ready ? "" : raw("disabled")}>
      <p class="bm-hint">${ready ? "이번 주문과 최근 1시간 안에 시킨 같은 메뉴를 합쳐 이 개수 이상이면 내게 물어봐요. 2~20개, 비우면 끄기." : "이 설정은 아직 준비 중이에요."}</p></div>`;
  }
  async function saveLimits(f, c) {
    const fd = new FormData(f); const L = c.state.lim.data.limits;
    const n = (k) => { const v = (fd.get(k) || "").trim(); return v === "" ? null : Math.round(Number(v)); };
    const vals = { per_order_max: n("per_order_max"), daily_max: n("daily_max"), weekly_max: n("weekly_max"), monthly_max: n("monthly_max"), approval_threshold: n("approval_threshold") };
    const errs = {};
    Object.entries(vals).forEach(([k, v]) => { if (v != null && (isNaN(v) || v < 0)) errs[k] = "0 이상의 숫자로 적어 주세요."; });
    const order = [["per_order_max", "한 번"], ["daily_max", "하루"], ["weekly_max", "한 주"], ["monthly_max", "한 달"]];
    for (let i = 0; i < order.length - 1; i++) for (let j = i + 1; j < order.length; j++) {
      const a = vals[order[i][0]], b = vals[order[j][0]];
      if (a != null && b != null && a > b && !errs[order[i][0]]) errs[order[i][0]] = `${order[i][1]} 금액이 ${order[j][1]} 금액보다 커요. 다시 적어 주세요.`;
    }
    const sqReady = Object.prototype.hasOwnProperty.call(L, "same_item_qty_threshold");
    const sq = sqReady ? n("same_item_qty_threshold") : undefined;
    if (sq != null && (isNaN(sq) || sq < 2 || sq > 20)) errs.same_item_qty_threshold = "2부터 20까지의 개수로 적어 주세요. 끄려면 비워 두세요.";
    let hours = null;
    if (fd.get("hours_on")) {
      const days = fd.getAll("day").map(Number);
      if (!days.length) errs.allowed_hours = "요일을 하나 이상 골라 주세요.";
      else if (!fd.get("h_start") || !fd.get("h_end")) errs.allowed_hours = "시작·끝 시각을 적어 주세요.";
      else hours = [{ days, start: fd.get("h_start"), end: fd.get("h_end") }];
    }
    if (Object.keys(errs).length) { showFieldErrors(f, errs); return; }
    clearFieldErrors(f);
    const body = {};
    Object.entries(vals).forEach(([k, v]) => { if (v !== L[k]) body[k] = v; });
    if (sqReady && sq !== (L.same_item_qty_threshold ?? null)) body.same_item_qty_threshold = sq;
    if (fd.get("over_limit_action") !== L.over_limit_action) body.over_limit_action = fd.get("over_limit_action");
    if (!apLocked(L) && !!fd.get("each_approval") !== !!L[apKey(L)]) body[apKey(L)] = !!fd.get("each_approval");
    if (f.querySelector("[name=auto_approve_within_limits]") && !!fd.get("auto_approve_within_limits") !== !!L.auto_approve_within_limits) body.auto_approve_within_limits = !!fd.get("auto_approve_within_limits");
    if (JSON.stringify(hours) !== JSON.stringify(L.allowed_hours && L.allowed_hours.length ? L.allowed_hours : null)) body.allowed_hours = hours;
    if (!Object.keys(body).length) { toast("바뀐 것이 없어요"); return; }
    const b = f.querySelector("[type=submit]"); setBusy(b, true, "저장하는 중");
    try { await api("PUT", `/api/family/members/${c.state.m.id}/limits`, body); toast("한도를 저장했어요"); c.reload(); }
    catch (err) {
      setBusy(b, false);
      if (err.fields) showFieldErrors(f, err.fields);
      else await sheet({ title: "저장하지 못했어요", desc: err.code === "preschool_approval_locked" ? "미취학 아이는 항상 승인이 필요해서 끌 수 없어요." : errMsg(err), cancel: "확인" });
    }
  }

  /* P-05 음식·건강 */
  const KIND = { allergy: "알레르기", health_condition: "건강 조건", dietary_restriction: "먹지 않는 음식", food_like: "좋아하는 음식", food_dislike: "싫어하는 음식", recent_preference: "요즘 선호", category_pref: "좋아하는 종류", tag_pref: "좋아하는 특징", required_tag: "꼭 필요한 조건", restaurant_pref: "좋아하는 가게", price_pref: "가격 선호", time_pattern: "식사 시간", voice_pref: "음성 선호", note: "메모", basic: "기본 정보" };
  const SOURCE = { self_stated: "본인이 말함", guardian_entered: "보호자가 입력", expert_entered: "전문가 입력", behavior: "주문 기록에서", llm_inferred: "대화에서 추측한 것", import_legacy: "예전 앱에서 가져옴" };
  const CONF = { confirmed: ["success", "확인됨"], unconfirmed: ["", "확인 안 됨"], pending_confirmation: ["warning", "확인 기다림"], self_corrected: ["", "본인이 고침"], retracted: ["", "철회됨"], superseded: ["", "예전 값"] };
  const ALLERGENS = ["난류", "우유", "메밀", "땅콩", "대두", "밀", "고등어", "게", "새우", "돼지고기", "복숭아", "토마토", "아황산류", "호두", "닭고기", "쇠고기", "오징어", "조개류", "잣"];
  const SENS = ["allergy", "health_condition", "dietary_restriction"];
  function keyInput(kind, c) {
    if (kind === "health_condition") {
      const hc = c.state.hc && c.state.hc.ok ? c.state.hc.data.conditions || [] : [];
      return html`<div class="bm-field"><label class="bm-label" for="pf-key">건강 조건</label><select class="bm-select" id="pf-key" name="key">${hc.map((h) => html`<option value="${h.id}">${h.label}</option>`)}</select>
        <p class="bm-hint">${c.state.hc && c.state.hc.ok ? c.state.hc.data.disclaimer || "의학적 기준이 아니에요." : "건강 조건 목록을 불러오지 못했어요."}</p></div>`;
    }
    const chips = kind === "allergy" ? html`<div class="bm-chips" role="group" aria-label="자주 쓰는 알레르기 재료">${ALLERGENS.map((a) => html`<button type="button" class="bm-chip" data-act="fchip" data-v="${a}">${a}</button>`)}</div>` : "";
    return html`<div class="bm-field"><label class="bm-label" for="pf-key">${kind === "allergy" ? "알레르기 재료" : "내용"}</label><input class="bm-input" id="pf-key" name="key" maxlength="60" autocomplete="off" placeholder="${kind === "allergy" ? "예: 땅콩" : "예: 순한 맛"}">${chips}</div>`;
  }
  function foodTab(c) {
    const m = c.state.m, pr = c.state.prof;
    if (!pr.ok) return inlineError(pr.err, "retry", "음식·건강 정보");
    const items = pr.data.items || [], pend = pr.data.pending_confirmations || [];
    const consent = pr.data.consent && pr.data.consent.health_info;
    const kinds = [...new Set(items.map((i) => i.kind))];
    const row = (it) => html`<li><div class="bm-list-row bm-list-row--top"><span class="bm-list-row__main"><span class="bm-list-row__title">${it.key}${typeof it.value === "string" && it.value && it.value !== "true" ? ` — ${it.value}` : typeof it.value === "number" ? ` — ${it.value}` : ""}</span>
      <span class="bm-tags">${badge(...(CONF[it.confirm_status] || ["", it.confirm_status]))}${it.is_sensitive ? badge("", "민감 정보", "lock") : ""}${it.effective ? "" : badge("", "지금은 쓰지 않음")}</span>
      <span class="bm-list-row__sub">${it.source === "llm_inferred" ? "~인 것 같아요 · " : ""}${SOURCE[it.source] || it.source} · ${kst(it.updated_at || it.created_at)}${it.expires_at ? ` · ${kstDay(it.expires_at)}까지` : ""}</span>
      <span class="bm-row bm-row--tight">${it.confirm_status === "pending_confirmation" ? html`<button type="button" class="bm-btn bm-btn--sm bm-btn--primary" data-act="pconfirm" data-id="${it.id}">맞아요(확인)</button><button type="button" class="bm-btn bm-btn--sm" data-act="pretract" data-id="${it.id}">아니에요(철회)</button>` : ""}
        <button type="button" class="bm-btn bm-btn--sm bm-btn--ghost" data-act="pdel" data-id="${it.id}" data-sensitive="${it.is_sensitive ? 1 : 0}">${icon("trash")}지우기</button></span></span></div></li>`;
    const kind = c.state.fkind || "allergy";
    const soft = items.some((i) => i.kind === "required_tag" && i.key === SOFT_TAG);
    return html`
      ${m.member_role === "senior" ? html`<label class="bm-switch"><span class="bm-switch__text"><span>부드러운 음식만 추천</span><span class="bm-switch__state">${soft ? "켜져 있어요 — '부드러운음식' 표시가 있는 메뉴만 추천해요" : "꺼져 있어요"}</span></span><input type="checkbox" role="switch" data-change="soft" ${soft ? raw("checked") : ""}><span class="bm-switch__track"></span></label>
        <p class="bm-caption">가게가 알려 준 메뉴 표시를 따라요. 표시가 없는 메뉴는 부드러운지 알 수 없어서 빠져요.</p>` : ""}
      ${notice("", "의사·영양사 상담을 대신하지 않아요", "여기 적은 알레르기는 주문할 때 막는 데 쓰여요. 정보가 없는 메뉴는 '안전하다'고 보지 않아요. 건강 기준은 의학적 기준이 아니에요.")}
      ${!consent ? (m.member_role === "child" ? html`${notice("warning", "건강·알레르기 정보 동의가 없어요", "저장하려면 보호자 동의가 필요해요.")}<button type="button" class="bm-btn" data-act="consent">보호자로 동의하기</button>`
        : notice("warning", "어르신 본인의 건강 정보 동의가 필요해요", "어르신 화면(또는 음성)에서 본인이 동의해야 저장할 수 있어요. 동의 없이 저장하면 서버가 막아요.")) : ""}
      ${pend.length ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">확인을 기다리는 정보 ${pend.length}개</h2><p class="bm-sub">대화에서 들은 것이에요. 확인 전에도 막는 쪽(알레르기)은 바로 적용돼요. 맞으면 ‘맞아요’, 아니면 ‘아니에요’를 눌러 주세요.</p><ul class="bm-list">${pend.map(row)}</ul></section>` : ""}
      ${kinds.length ? kinds.map((k) => html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">${KIND[k] || k}</h2><ul class="bm-list">${items.filter((i) => i.kind === k).map(row)}</ul></section>`) : html`<p class="bm-sub">아직 적은 정보가 없어요.</p>`}
      <form class="bm-stack bm-card" data-form="addItem" novalidate><h2 class="bm-h3">정보 더하기</h2>
        <div class="bm-field"><label class="bm-label" for="pf-kind">종류</label><select class="bm-select" id="pf-kind" name="kind" data-change="fkind">${["allergy", "health_condition", "dietary_restriction", "food_like", "food_dislike", "note"].map((k) => html`<option value="${k}" ${k === kind ? raw("selected") : ""}>${KIND[k]}</option>`)}</select></div>
        <div id="pf-keybox">${keyInput(kind, c)}</div>
        <div class="bm-field"><label class="bm-label" for="pf-val">더 적을 것(골라도 돼요)</label><input class="bm-input" id="pf-val" name="value" maxlength="100" autocomplete="off"></div>
        <button type="submit" class="bm-btn bm-btn--primary">저장하기</button></form>
      <p class="bm-sub">${m.member_role === "child" ? "아이가 고를 수 있는 음식은" : "추천에 나올 메뉴를 고르려면"} <a class="bm-link" href="#/member/${m.id}?tab=menus">허용 메뉴</a> 탭에서 정해요.</p>`;
  }
  async function addProfileItem(f, c) {
    const fd = new FormData(f); const kind = fd.get("kind"); const key = (fd.get("key") || "").trim();
    if (!key) { showFieldErrors(f, { key: "내용을 적어 주세요." }); return; }
    if (SENS.includes(kind)) {
      const ok = await sheet({ title: `${KIND[kind]} 정보를 저장할까요?`, desc: `${c.state.m.display_name}님: ${key}. ${kind === "allergy" ? "이 재료가 든 메뉴와 재료 정보가 없는 메뉴는 주문할 때 막혀요." : "추천과 주문 확인에 쓰여요."} 의사·영양사 상담을 대신하지 않아요.`, confirm: "저장하기" });
      if (!ok) return;
    }
    const body = { for_user_id: c.state.m.user_id, kind, key };
    if ((fd.get("value") || "").trim()) body.value = fd.get("value").trim();
    try { await api("POST", "/api/profile/items", body); toast("저장했어요"); c.reload(); }
    catch (err) {
      if (err.code === "health_consent_required") await sheet({ title: "건강 정보 동의가 필요해요", desc: c.state.m.member_role === "child" ? "위의 ‘보호자로 동의하기’를 먼저 눌러 주세요." : "어르신 본인이 동의해야 저장할 수 있어요.", cancel: "확인" });
      else if (err.fields) showFieldErrors(f, err.fields); else toast(errMsg(err));
    }
  }
  /* D35: 아이 메뉴 후보는 서버가 확인된 정보만 준다(설명·알레르기 출처·nutrition null, selectable). 서버가 아직 없으면 예전 방식 */
  async function loadChildCandidates(m, uid) {
    let d;
    try { d = await api("GET", `/api/family/members/${m.id}/limits/menu-candidates`); }
    catch (err) { if (err.status === 404) return loadAllowable(uid); throw err; }
    const by = new Map();
    for (const mn of d.menus || []) {
      if (!by.has(mn.restaurant_id)) by.set(mn.restaurant_id, { restaurant: { id: mn.restaurant_id, name: mn.restaurant_name, is_demo: mn.is_demo }, menus: [] });
      by.get(mn.restaurant_id).menus.push(mn.selectable === false && !mn.allergy_check ? { ...mn, allergen_status: "unknown" } : mn);
    }
    return [...by.values()];
  }
  async function loadAllowable(uid) {
    const rs = (await api("GET", "/api/restaurants?limit=50")).restaurants || [];
    const ok = rs.filter((r) => !["candidate", "contacted", "onboarding"].includes(r.status)).slice(0, 6);
    const det = await Promise.all(ok.map((r) => settle(api("GET", `/api/restaurants/${r.id}?for_user_id=${uid}`))));
    return det.filter((d) => d.ok).map((d) => d.data);
  }
  /* D35: 아이 메뉴 고르기에는 확인된 정보만 — 설명, 알레르기(가게가 알린 목록과 그 출처), 영양은 출처 있는 자료가 있을 때만 */
  function childMenuInfo(mn) {
    const src = mn.allergen_source || mn.allergens_source || (mn.source && mn.source.url ? (mn.source.type === "demo" ? "데모 자료" : "가게 자료") : null);
    const srcTxt = typeof src === "string" ? src : src && (src.label || src.type || src.url) || "";
    const alg = mn.allergen_status === "declared"
      ? (mn.allergens && mn.allergens.length ? `알레르기 재료: ${mn.allergens.join(", ")}` : "알레르기 재료: 표시된 것 없음") + (srcTxt ? ` · 출처: ${srcTxt}` : "")
      : "알레르기 정보: 가게가 알려 주지 않았어요";
    const n = mn.nutrition, nSrc = n && (n.source || n.source_url);
    const nut = n && nSrc && (n.sugar_g != null || n.fat_g != null)
      ? `영양(출처: ${typeof nSrc === "string" ? nSrc : nSrc.url || ""}): ${n.sugar_g != null ? `당류 ${n.sugar_g}g` : ""}${n.sugar_g != null && n.fat_g != null ? " · " : ""}${n.fat_g != null ? `지방 ${n.fat_g}g` : ""}`
      : "영양 정보는 아직 가게에서 받지 못했어요";
    return html`${mn.description ? html`<span class="bm-caption" style="display:block">${mn.description}</span>` : ""}<span class="bm-caption" style="display:block" data-info="allergen">${alg}</span><span class="bm-caption" style="display:block" data-info="nutrition">${nut}</span>`;
  }
  /* 허용 메뉴(D31): 아이는 고른 음식만, 어르신은 "모든 메뉴(빼는 메뉴 고르기)" 또는 "고른 메뉴만" */
  function allowMenus(c) {
    if (!c.state.lim.ok) return inlineError(c.state.lim.err, "retry", "허용 메뉴");
    const L = c.state.lim.data.limits;
    const allowed = L.allowed_menu_ids || [], excluded = L.excluded_menu_ids || [];
    const ms = c.state.menus, child = c.state.m.member_role === "child";
    const listMode = child || L.menus_mode === "allowlist";
    const blockedOf = (mn) => mn.allergen_status === "unknown" || (mn.allergy_check && ["blocked", "unknown"].includes(mn.allergy_check.result));
    const groups = (name, picked, disableBlocked) => ms.data.map((d) => html`<fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-h3">${d.restaurant.name} ${d.restaurant.is_demo ? badge("demo", "데모 가게") : ""}</legend>
        ${(d.menus || []).map((mn) => {
          const blocked = disableBlocked && blockedOf(mn);
          return html`<label class="bm-check"><input type="checkbox" name="${name}" value="${mn.id}" ${picked.includes(mn.id) && !blocked ? raw("checked") : ""} ${blocked ? raw("disabled") : ""}><span class="bm-check__box"></span><span class="bm-grow">${mn.name} <span class="bm-sub">${mn.price == null ? "" : won(mn.price)}</span>${child ? childMenuInfo(mn) : ""}</span>
            ${blocked ? html`<span class="bm-caption">${mn.allergy_check && mn.allergy_check.result === "blocked" ? "알레르기 재료 있음 — 고를 수 없어요" : "정보 없음 — 고를 수 없어요"}</span>` : ""}</label>`;
        })}</fieldset>`);
    return html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h2">${child ? "아이가 고를 수 있는 음식" : "어르신께 추천할 메뉴"}</h2>
      ${child ? notice("", "미리 고른 메뉴만 아이가 주문할 수 있어요", "아이 건강(당류·지방 등)과 알레르기를 생각해 보호자가 고른 메뉴만 아이 화면에 그림으로 보여요. 하나도 고르지 않으면 아이는 주문할 수 없어요.") : ""}
      <p class="bm-sub">${child ? "알레르기 정보가 없는 메뉴는 고를 수 없어요. 메뉴 설명과 알레르기는 가게가 알려 준 것만 보여요." : "어르신 추천은 건강·알레르기 기준을 먼저 지키고, 그 안에서 여기서 정한 대로 보여요."}</p>
      ${child ? "" : html`<fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-sr-only">메뉴 범위</legend>
        <label class="bm-check"><input type="radio" name="menus_mode" value="all" data-change="menumode" ${!listMode ? raw("checked") : ""}><span class="bm-check__box"></span><span>모든 메뉴(빼는 메뉴만 고르기)</span></label>
        <label class="bm-check"><input type="radio" name="menus_mode" value="allowlist" data-change="menumode" ${listMode ? raw("checked") : ""}><span class="bm-check__box"></span><span>고른 메뉴만</span></label></fieldset>`}
      ${!ms ? loading() : !ms.ok ? inlineError(ms.err, "retry", "메뉴") : html`
        <div id="allow-menus" class="bm-stack bm-stack--tight" ${listMode ? "" : raw("hidden")}>${child ? "" : html`<p class="bm-key">추천할 메뉴 고르기</p>`}${groups("allow_m", allowed, true)}
          ${child && !allowed.length ? notice("warning", "허용한 음식이 없어요", "아이 화면에 아무것도 보이지 않아요.") : ""}</div>
        ${child ? "" : html`<div id="excl-menus" class="bm-stack bm-stack--tight" ${listMode ? raw("hidden") : ""}><p class="bm-key">빼는 메뉴(골라도 돼요)</p><p class="bm-sub">고른 메뉴는 어르신 추천과 주문에서 빠져요.</p>${groups("excl_m", excluded, false)}</div>`}
        <button type="button" class="bm-btn bm-btn--primary" data-act="saveMenus">허용 메뉴 저장</button>`}</section>`;
  }

  function screenTab(c) {
    const m = c.state.m;
    if (!c.state.ui.ok) return inlineError(c.state.ui.err, "retry", "화면 설정");
    const ui = c.state.ui.data.ui_settings;
    const fs = { 1: "md", 1.25: "lg", 1.5: "xl" }[Number(ui.font_scale)] || "md";
    const bs = Number(ui.button_scale) >= 1.4 ? "xl" : Number(ui.button_scale) >= 1.15 ? "lg" : "md";
    const mode = m.member_role === "senior" ? "senior" : "child";
    const preview = html`<div class="bm-preview" data-mode="${mode}" data-font-scale="${fs}" data-button-scale="${bs}" aria-label="${m.display_name}님 화면 미리보기">
      <p class="bm-caption">미리보기</p><p class="bm-h2">${mode === "senior" ? "오늘 뭐 드실래요?" : "뭐 먹고 싶어요?"}</p><button type="button" class="bm-btn bm-btn--primary bm-btn--block" tabindex="-1" aria-hidden="true">${mode === "senior" ? "주문하기" : "먹고 싶어요"}</button></div>`;
    return html`<p class="bm-sub">${m.display_name}님 화면의 글자·버튼 크기와 음성 안내를 대신 바꿔요. 바꾸면 그 기기에 바로 반영돼요.</p>${uiSettingsForm(c.state.opt, ui, preview)}`;
  }
  const memText = (n) => (typeof n.value === "string" && n.value && n.value !== "true" ? (n.key && n.kind !== "note" ? `${n.key}: ${n.value}` : n.value) : n.key);
  function memoryTab(c) {
    const mem = c.state.mem;
    if (!mem.ok) return inlineError(mem.err, "retry", "기억");
    const ns = mem.data.notes || [];
    return html`<p class="bm-sub">음성 비서가 대화에서 기억한 것이에요. 틀리면 고치거나 지워 주세요. 추측한 것은 ‘~인 것 같아요’로 표시해요. 내가 이 화면을 본 일은 가족의 열람 기록에 남아요.</p>
      ${ns.length ? html`<ul class="bm-list">${ns.map((n) => html`<li><div class="bm-list-row bm-list-row--top"><span class="bm-list-row__lead">${icon("memory")}</span><span class="bm-list-row__main">
        <span class="bm-list-row__title">${n.source === "llm_inferred" && n.confirm_status !== "confirmed" ? `${memText(n)}인 것 같아요` : memText(n)}</span>
        <span class="bm-list-row__sub">${KIND[n.kind] || n.kind} · ${SOURCE[n.source] || n.source} · ${kstDay(n.created_at)}</span>
        <span class="bm-row bm-row--tight"><button type="button" class="bm-btn bm-btn--sm" data-act="medit" data-id="${n.id}">${icon("edit")}고치기</button><button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-act="mdel" data-id="${n.id}">${icon("trash")}지우기</button></span></span></div></li>`)}</ul>
        ${mem.data.has_more ? html`<button type="button" class="bm-btn bm-btn--block" data-act="mmore">더 보기</button>` : ""}` : empty("아직 기억한 것이 없어요")}
      <p class="bm-caption">기억 전체 지우기는 본인 화면에서만 할 수 있어요.</p>`;
  }

  /* ───── 승인 목록·상세(P-09) ───── */
  const approvals = (p, query) => ({
    title: "승인 요청",
    async load(c) {
      c.state.st = query.get("status") || "pending";
      await settle(loadFamily());
      const r = await api("GET", `/api/approvals?status=${c.state.st}&limit=30`);
      c.state.apprList = r.approvals || [];
    },
    render(c) {
      const s = c.state.st;
      return html`<div class="bm-stack"><h1 class="bm-h1">승인 요청</h1>
        <div class="bm-tabs" role="tablist"><a class="bm-tab" role="tab" href="#/approvals?status=pending" aria-selected="${s === "pending"}">기다리는 것</a><a class="bm-tab" role="tab" href="#/approvals?status=all" aria-selected="${s === "all"}">전체</a></div>
        ${c.state.apprList.length ? html`<div class="bm-grid">${c.state.apprList.map((a) => apprCard(a))}</div>` : empty(s === "pending" ? "기다리는 승인 요청이 없어요" : "승인 요청이 없어요")}
        <p class="bm-caption">승인·거절은 한 번만 처리돼요. 두 번 눌러도 한 번만 반영돼요.</p></div>`;
    },
    actions: apprActions,
    onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("approval."))) c.reload(); },
  });
  const approval = (p) => ({
    title: "승인 요청",
    async load(c) {
      await settle(loadFamily());
      c.state.appr = (await api("GET", `/api/approvals/${p.id}`)).approval;
      const m = memberById(c.state.appr.requester && c.state.appr.requester.member_id);
      c.state.lim = m ? await settle(api("GET", `/api/family/members/${m.id}/limits`)) : null;
    },
    render(c) {
      const a = c.state.appr;
      const st = c.state.lim && c.state.lim.ok ? c.state.lim.data.status : null;
      return html`<div class="bm-stack">${back("#/approvals", "승인 요청")}<h1 class="bm-h1">${apprWho(a)}</h1>
        ${apprCard(a, false)}
        ${a.status === "pending" && st ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">승인하면</h2>
          ${["weekly", "daily", "monthly"].filter((k) => st[k] && st[k].max != null).slice(0, 1).map((k) => { const d = st[k]; const after = d.remaining - a.amount; return html`${meter({ daily: "오늘", weekly: "이번 주", monthly: "이번 달" }[k], d)}<p class="bm-body">${after >= 0 ? `승인하면 ${{ daily: "오늘", weekly: "이번 주", monthly: "이번 달" }[k]} ${won(after)} 남아요.` : `승인하면 한도를 ${won(-after)} 넘어요.`}</p>`; })}</section>` : ""}
        ${a.status === "expired" ? notice("", "시간이 지나 끝난 요청이에요") : ""}${a.status === "superseded" ? notice("warning", "금액이 바뀌어서 다시 확인이 필요해요") : ""}
        <a class="bm-btn bm-btn--ghost" href="#/order/${a.order_id}">주문 보기</a></div>`;
    },
    actions: apprActions,
    onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("approval."))) c.reload(); },
  });

  /* ───── P-11 주문 내역·지출 ───── */
  const ordersG = (p, query) => ({
    title: "주문 내역",
    async load(c) {
      c.state.tab = query.get("tab") || "orders";
      c.state.who = query.get("for") || "";
      c.state.period = query.get("period") || "week";
      const fam = await settle(loadFamily()); c.state.fam = fam;
      const fq = c.state.who ? `for_user_id=${c.state.who}&` : "";
      if (c.state.tab === "orders") { const r = await api("GET", `/api/orders?${fq}limit=20`); c.state.items = r.orders || []; c.state.has_more = r.has_more; }
      else {
        const act = fam.ok ? (fam.data.members || []).filter((m) => m.status === "active") : [];
        const [mine, ...per] = await Promise.all([settle(api("GET", `/api/spending/me?period=${c.state.period}`)), ...act.map((m) => settle(api("GET", `/api/family/members/${m.id}/spending?period=${c.state.period}`)))]);
        c.state.sp = { mine, per: act.map((m, i) => ({ m, r: per[i] })) };
      }
    },
    render(c) {
      const t = c.state.tab, who = c.state.who;
      const ms = c.state.fam.ok ? (c.state.fam.data.members || []).filter((m) => m.status === "active") : [];
      const chip = (val, label) => html`<a class="bm-chip" href="#/orders?tab=orders${val ? "&for=" + val : ""}" aria-pressed="${String(who) === String(val)}">${label}</a>`;
      let body;
      if (t === "orders") {
        body = html`<div class="bm-chips" role="group" aria-label="누구 주문">${chip("", "나")}${ms.map((m) => chip(m.user_id, m.display_name))}</div>
          ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map((o) => html`<li><a class="bm-list-row" href="#/order/${o.id}"><span class="bm-list-row__main"><span class="bm-list-row__title">${o.restaurant ? o.restaurant.name : ""} · ${itemsText(o.items)}</span>
            <span class="bm-list-row__sub">${kst(o.created_at)} · ${won(o.amounts && o.amounts.total_amount)}</span>
            <span class="bm-tags">${statusBadge(o)}${o.ordered_by === "guardian" ? badge("role-guardian", "내가 대신 주문") : who ? badge(memberByUser(Number(who)) && memberByUser(Number(who)).member_role === "child" ? "role-child" : "role-senior", "본인이 주문") : ""}${o.via === "voice" ? badge("", "말로 주문") : ""}</span></span>${icon("chevron-right", "bm-list-row__chev")}</a></li>`)}</ul>
            ${c.state.has_more ? html`<button type="button" class="bm-btn bm-btn--block" data-act="more">더 보기</button>` : ""}` : empty("이 기간에는 주문이 없어요")}
          ${who ? html`<p class="bm-caption">가족의 주문 내역을 본 일은 그 가족의 열람 기록에 남아요.</p>` : ""}`;
      } else {
        const { mine, per } = c.state.sp; const pd = c.state.period;
        const stat = (r) => (r.ok ? html`<div class="bm-stats"><div class="bm-stat"><p class="bm-stat__label">쓴 금액</p><p class="bm-stat__value">${won(r.data.total_amount)}</p></div><div class="bm-stat"><p class="bm-stat__label">주문</p><p class="bm-stat__value">${r.data.order_count}<span class="bm-stat__unit">건</span></p></div><div class="bm-stat"><p class="bm-stat__label">환불</p><p class="bm-stat__value">${won(r.data.refunded_amount)}</p></div></div>` : inlineError(r.err, "retry", "지출"));
        body = html`<div class="bm-segment" role="group" aria-label="기간">${[["week", "이번 주"], ["month", "이번 달"]].map(([v, l]) => html`<button type="button" data-act="period" data-v="${v}" aria-pressed="${pd === v}">${l}</button>`)}</div>
          ${per.map(({ m, r }) => html`<section class="bm-card bm-stack bm-stack--tight"><div class="bm-member">${avatar(m)}<p class="bm-h3 bm-grow">${m.display_name}</p>${ROLE_BADGE(m)}</div>${stat(r)}${r.ok && r.data.limit ? meter(pd === "week" ? "이번 주 한도" : "이번 달 한도", r.data.limit) : ""}</section>`)}
          <section class="bm-card bm-stack bm-stack--tight"><p class="bm-h3">나(보호자 본인 주문)</p>${stat(mine)}</section>
          <p class="bm-caption">금액은 모두 테스트 결제 기준이에요.</p>`;
      }
      return html`<div class="bm-stack"><h1 class="bm-h1">주문 내역·지출</h1>
        <div class="bm-tabs" role="tablist"><a class="bm-tab" role="tab" href="#/orders?tab=orders" aria-selected="${t === "orders"}">주문</a><a class="bm-tab" role="tab" href="#/orders?tab=spend" aria-selected="${t === "spend"}">지출</a></div>${body}</div>`;
    },
    actions: {
      period: (el) => go(`#/orders?tab=spend&period=${el.dataset.v}`),
      async more(el, e, c) {
        const last = c.state.items[c.state.items.length - 1];
        try { const r = await api("GET", `/api/orders?${c.state.who ? `for_user_id=${c.state.who}&` : ""}limit=20&before=${last.id}`); c.state.items.push(...(r.orders || [])); c.state.has_more = r.has_more; c.rerender(); } catch (err) { toast(errMsg(err)); }
      },
    },
    onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("order."))) c.reload(); },
  });

  const shop = shopRoutes(S).map(([pat, f]) => [pat === "__home" ? "shop" : pat, f]);
  return [
    ["", home], ["family", family], ["family/new", familyNew], ["member/:id", member], ["approvals", approvals], ["approval/:id", approval], ["orders", ordersG],
    ...shop,
  ];
}

const NAV = [
  { key: "home", label: "홈", icon: "home", href: "#/" },
  { key: "family", label: "가족", icon: "family", href: "#/family" },
  { key: "orders", label: "주문", icon: "orders", href: "#/orders" },
  { key: "notif", label: "알림", icon: "bell", href: "#/notifications" },
  { key: "my", label: "내 정보", icon: "user", href: "#/my" },
];
function navKey(path) {
  const p = path.split("/").filter(Boolean)[0] || "";
  if (!p || p === "approvals" || p === "approval") return "home";
  if (p === "family" || p === "member") return "family";
  if (["orders", "order", "pay", "review"].includes(p)) return "orders";
  if (p === "notifications") return "notif";
  if (["shop", "search", "list", "store", "menu", "cart", "checkout"].includes(p)) return "";
  return "my";
}
bootShell({
  role: "guardian", nav: NAV, navKey, proxy: true,
  buildRoutes: guardianRoutes,
  async counts() {
    const r = await BM.api("GET", "/api/approvals?status=pending&limit=1", undefined, { noRedirect: true });
    return { home: r.pending_count || 0 };
  },
  onEvents(evs) {
    const imp = evs.find((e) => e.type === "approval.requested" || e.type === "help.requested");
    if (imp) toast(imp.title || (imp.type === "help.requested" ? "가족이 도움을 요청했어요" : "새 승인 요청이 왔어요"));
  },
}).then((S) => {
  if (!S) return;
  S.notifHref = (n) => {
    const pl = n.payload || {};
    if (n.type.startsWith("approval") && pl.approval_id) return `#/approval/${pl.approval_id}`;
    if (n.type.startsWith("help")) return "#/";
    if (n.type.startsWith("family")) return pl.member_id ? `#/member/${pl.member_id}?tab=link` : "#/family";
    if (pl.order_id) return `#/order/${pl.order_id}`;
    return null;
  };
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
