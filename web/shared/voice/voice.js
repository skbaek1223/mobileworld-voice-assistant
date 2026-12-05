/* 밥마중 음성 비서 위젯 (voice-lead, 계약 18절). 빌드 없이 <script src="/shared/voice/voice.js"></script> 로 붙인다.

   사용:  BMVoice.mount(document.getElementById("voice"), { slot: "senior" });

   - 먼저 GET /api/voice/config 를 읽는다. 쓸 수 없으면 버튼을 숨기지 않고 "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"를 보인다.
   - 웹소켓 /ws/voice?slot=… 은 쿠키 세션으로 인증한다(역할을 주소에 적지 않는다).
   - 주문·설정은 이 위젯이 만들지 않는다. 서버가 바꾼 뒤 보내는 {type:"changed"} 를 받아
     window 에 "bm:changed" 이벤트를 쏘면 화면이 해당 API 를 다시 읽는다. {type:"ui"} 는 "bm:ui" 이벤트.
   - 확인 질문(say.expects === "yes_no")에는 큰 [네] [아니요] 버튼을 보인다. 누르면 그 말을 보낸다.
   - 어르신 모드(opts.senior, slot "senior" 이면 기본 켜짐): 글자 22px 이상, 자유 입력칸 숨김(버튼·말하기만).
     보호자 등 다른 화면은 기존대로 글자 입력칸을 보인다. (T034)
*/
(function () {
  "use strict";
  var UNAVAILABLE = "지금은 말로 하기가 어려워요. 화면을 눌러 주세요";
  var CONSENT = "음성 비서를 쓰려면 말한 내용을 외부 AI 로 보내는 것에 동의가 필요해요. 설정에서 동의해 주세요";
  var MIC = '<svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>';
  var CSS = [
    ":host{all:initial;font-family:inherit;color:var(--bm-text,#1f1f1f)}",
    ".box{display:flex;flex-direction:column;gap:12px;padding:12px;border-radius:16px;background:var(--bm-surface,#fff8ef);border:2px solid var(--bm-line,#e7d9c4)}",
    "button{font:inherit;font-size:calc(20px*var(--font-scale,1));min-height:calc(60px*var(--button-scale,1));border-radius:14px;border:2px solid var(--bm-accent,#b45309);cursor:pointer;padding:0 18px}",
    ".mic{display:flex;align-items:center;justify-content:center;gap:10px;background:var(--bm-accent,#b45309);color:#fff}",
    ".mic[aria-pressed=true]{background:#7c2d12}",
    ".row{display:flex;gap:10px}.row button{flex:1}",
    ".yes{background:#166534;color:#fff;border-color:#166534}.no{background:#fff;color:#7f1d1d;border-color:#7f1d1d}",
    ".log{max-height:240px;overflow:auto;display:flex;flex-direction:column;gap:6px;font-size:calc(19px*var(--font-scale,1));line-height:1.5}",
    ".me{align-self:flex-end;background:#e0f2fe;border-radius:12px;padding:6px 10px}",
    ".bot{align-self:flex-start;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:6px 10px}",
    ".note{font-size:calc(18px*var(--font-scale,1));color:#7c2d12}",
    "form{display:flex;gap:8px}input{flex:1;font:inherit;font-size:calc(19px*var(--font-scale,1));padding:10px;border-radius:12px;border:2px solid #d6d3d1;min-width:0}",
    "[hidden]{display:none!important}",
    /* 어르신 모드: 모든 글자 22px 이상(접근성 A1), 버튼 더 크게 */
    ".box.senior button{font-size:calc(24px*var(--font-scale,1));min-height:calc(64px*var(--button-scale,1))}",
    ".box.senior .log{font-size:calc(22px*var(--font-scale,1));max-height:320px}",
    ".box.senior .note{font-size:calc(22px*var(--font-scale,1))}"
  ].join("");

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function mount(host, opts) {
    opts = opts || {};
    var slot = opts.slot || "";
    var senior = opts.senior != null ? !!opts.senior : slot === "senior";
    var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;
    var style = el("style"); style.textContent = CSS; root.appendChild(style);
    var box = el("div", senior ? "box senior" : "box"); root.appendChild(box);
    var mic = el("button", "mic"); mic.type = "button"; mic.setAttribute("aria-pressed", "false");
    mic.innerHTML = MIC + "<span>말로 하기</span>";
    var note = el("p", "note"); note.setAttribute("role", "status"); note.hidden = true;
    var log = el("div", "log"); log.setAttribute("aria-live", "polite");
    var yesno = el("div", "row"); yesno.hidden = true;
    var yes = el("button", "yes", "네"), no = el("button", "no", "아니요"); yes.type = no.type = "button";
    yesno.appendChild(yes); yesno.appendChild(no);
    var form = el("form"); var input = el("input"); input.placeholder = "글로 말하기"; input.setAttribute("aria-label", "글로 말하기");
    var send = el("button", null, "보내기"); send.type = "submit"; form.appendChild(input); form.appendChild(send);
    if (senior) form.hidden = true;
    [mic, note, yesno, log, form].forEach(function (x) { box.appendChild(x); });

    var cfg = null, ws = null, rec = null, chunks = [], audioQ = [], playing = false;

    function show(msg) { note.textContent = msg; note.hidden = !msg; }
    function line(text, who) { var b = el("div", who, text); log.appendChild(b); log.scrollTop = log.scrollHeight; }
    function headers() { var h = { "Accept": "application/json" }; if (slot) h["X-BM-Slot"] = slot; return h; }

    function playNext() {
      if (playing || !audioQ.length) return;
      playing = true;
      var a = new Audio("data:audio/mpeg;base64," + audioQ.shift());
      a.onended = a.onerror = function () { playing = false; playNext(); };
      a.play().catch(function () { playing = false; playNext(); });
    }

    function onMessage(ev) {
      var m; try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.type === "say") { line(m.text, "bot"); yesno.hidden = m.expects !== "yes_no"; }
      else if (m.type === "heard") { if (m.text) line(m.text, "me"); }
      else if (m.type === "audio") { audioQ.push(m.data); playNext(); }
      else if (m.type === "thinking") { show("생각하고 있어요…"); }
      else if (m.type === "listen" || m.type === "done") { show(""); if (m.type === "done") yesno.hidden = true; }
      else if (m.type === "busy") { show("앞의 말을 처리하고 있어요. 잠시만요"); }
      else if (m.type === "error") { show(m.message || UNAVAILABLE); yesno.hidden = true; }
      else if (m.type === "changed") { window.dispatchEvent(new CustomEvent("bm:changed", { detail: { what: m.what } })); }
      else if (m.type === "ui") { window.dispatchEvent(new CustomEvent("bm:ui", { detail: m })); }
    }

    function connect() {
      return new Promise(function (resolve, reject) {
        if (ws && ws.readyState === 1) return resolve(ws);
        var url = (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/voice" + (slot ? "?slot=" + encodeURIComponent(slot) : "");
        ws = new WebSocket(url);
        ws.onmessage = onMessage;
        ws.onopen = function () { ws.send(JSON.stringify({ type: "start" })); resolve(ws); };
        ws.onclose = function (e) {
          if (e.code === 4401) show("로그인이 필요해요");
          else if (e.code === 4403) show(UNAVAILABLE);
          ws = null; reject(e);
        };
      });
    }

    function sendText(text) {
      text = (text || "").trim(); if (!text) return;
      connect().then(function (s) { s.send(JSON.stringify({ type: "text", text: text })); }).catch(function () {});
    }

    function ready() {
      if (!cfg || !cfg.available) { show((cfg && cfg.message) || UNAVAILABLE); return false; }
      if (cfg.needs_consent) { show(CONSENT); return false; }
      return true;
    }

    function startRec() {
      if (!navigator.mediaDevices || !window.MediaRecorder) { show(senior ? "이 기기에서는 녹음을 할 수 없어요. 화면을 눌러 골라 주세요" : "이 기기에서는 녹음을 할 수 없어요. 글로 말해 주세요"); return; }
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
        chunks = []; rec = new MediaRecorder(stream);
        rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        rec.onstop = function () {
          stream.getTracks().forEach(function (t) { t.stop(); });
          var blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
          var fr = new FileReader();
          fr.onload = function () {
            var b64 = String(fr.result).split(",")[1] || "";
            connect().then(function (s) { s.send(JSON.stringify({ type: "audio", data: b64, mime: blob.type })); }).catch(function () {});
          };
          fr.readAsDataURL(blob);
        };
        rec.start(); mic.setAttribute("aria-pressed", "true"); mic.lastChild.textContent = "다 말했어요";
      }).catch(function () { show(senior ? "마이크를 쓸 수 없어요. 화면을 눌러 골라 주세요" : "마이크를 쓸 수 없어요. 글로 말해 주세요"); });
    }

    mic.addEventListener("click", function () {
      if (!ready()) return;
      if (rec && rec.state === "recording") { rec.stop(); mic.setAttribute("aria-pressed", "false"); mic.lastChild.textContent = "말로 하기"; return; }
      connect().catch(function () {}); startRec();
    });
    yes.addEventListener("click", function () { yesno.hidden = true; sendText("네"); });
    no.addEventListener("click", function () { yesno.hidden = true; sendText("아니요"); });
    form.addEventListener("submit", function (e) { e.preventDefault(); if (!ready()) return; sendText(input.value); input.value = ""; });

    fetch("/api/voice/config", { headers: headers(), credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (c) { cfg = c; if (!c || !c.available) show((c && c.message) || UNAVAILABLE); else if (c.needs_consent) show(CONSENT); })
      .catch(function () { show(UNAVAILABLE); });

    return { senior: senior, send: sendText, close: function () { if (ws) ws.close(); } };
  }

  window.BMVoice = { mount: mount };
})();
