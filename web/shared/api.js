/* 밥마중 v6 화면 공통 도우미 (Manager 작성, 화면 담당은 고치지 말고 필요하면 change_requests.md 에 요청)
 * 사용: <script src="/shared/api.js"></script>  →  BM.api("GET", "/api/me")
 * 계약: docs/03_api_contract.md 1절 */
(function () {
  "use strict";
  const slotOf = () => (document.documentElement.dataset.slot || location.pathname.split("/")[1] || "app");
  async function api(method, path, body, opts = {}) {
    const headers = { "X-BM-Slot": opts.slot || slotOf() };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (opts.idempotent) headers["Idempotency-Key"] = opts.idempotencyKey || newKey();
    let res;
    try { res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin" }); }
    catch (e) { throw Object.assign(new Error("인터넷 연결을 확인해 주세요"), { code: "network", status: 0 }); }
    const text = await res.text();
    let data = null; try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!res.ok) {
      const err = (data && data.error) || { code: "server_error", message: "잠깐 문제가 생겼어요. 다시 해 주세요" };
      const e = Object.assign(new Error(err.message), err, { status: res.status });
      if (res.status === 401 && !opts.noRedirect && BM.onAuthRequired) BM.onAuthRequired(e);
      throw e;
    }
    return data;
  }
  const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  /* 이벤트 폴링: 화면이 안 보이면 멈춘다(계약 1.7, 8절)
   * skipBacklog(기본 true): 계약 8절 1단계처럼 처음에 after 없이 불러 last_id 만 받고, 화면을 연 뒤 생긴 이벤트만 넘긴다.
   * after: 이어 받을 출발점을 직접 줄 때. skipBacklog:false 면 after=0 부터 지난 이벤트도 받는다(예전 동작). (T034) */
  function poll(onEvents, { intervalMs = 3000, slot, skipBacklog = true, after: start } = {}) {
    let after = start != null ? Number(start) : (skipBacklog ? null : 0), timer = null, stopped = false;
    async function tick() {
      if (stopped) return;
      if (document.hidden) { timer = setTimeout(tick, intervalMs); return; }
      let again = false;
      try {
        const first = after == null;
        const r = await api("GET", first ? "/api/events" : "/api/events?after=" + after, undefined, { slot, noRedirect: true });
        if (r && !stopped) {
          const evs = r.events || [];
          if (r.last_id != null) after = r.last_id; else if (r.next_after != null) after = r.next_after; else if (evs.length) after = evs[evs.length - 1].id; else if (first) after = 0;
          if (r.poll_interval_ms) intervalMs = Math.min(5000, Math.max(3000, r.poll_interval_ms));
          if (evs.length && !first) onEvents(evs);
          again = !!r.has_more;
        }
      } catch (e) { /* 다음 차례에 다시 */ }
      if (!stopped) timer = setTimeout(tick, again ? 0 : intervalMs);
    }
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }
  const won = (n) => (n == null ? "가격 미확인" : Number(n).toLocaleString("ko-KR") + "원");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const kst = (iso) => (iso ? new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
  function toast(msg) {
    let el = document.getElementById("bm-toast");
    if (!el) { el = document.createElement("div"); el.id = "bm-toast"; el.setAttribute("role", "status"); el.className = "bm-toast"; document.body.appendChild(el); }
    el.textContent = msg; el.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => (el.hidden = true), 2600);
  }
  window.BM = { api, poll, newKey, won, esc, kst, toast, onAuthRequired: null };
})();
