/* 밥마중 서버 모드 연결 (v5 BE, T66). mock_api.js 바로 뒤에 불러온다.
 *
 * - file:// 이나 보통 정적 서버에서는 아무것도 하지 않는다 → 지금처럼 localStorage 모드 그대로(e2e 계약 유지).
 * - product/server/server.py 가 앱을 같이 서빙하면 정적 응답에 힌트 쿠키(bapmajung_server)가 붙는다.
 *   쿠키가 있을 때만 같은 출처의 /api/health 를 물어보고, {"service":"bapmajung"} 이 오면 서버 모드가 된다.
 *   (쿠키 없이 늘 물어보면 e2e 의 정적 서버에서 404 오류 기록이 생기므로 힌트를 먼저 본다)
 * - 서버 모드에서:
 *   로그인·가입·가족 코드 확인 → API (login.js·signup.html 이 NeulbapServer 를 부른다)
 *   주문·설정·취소·도착 확인 → 지금처럼 이 기기 저장소에 먼저 쓰고(화면이 바로 반응), 순서대로 API 로 보낸 뒤 서버 값으로 맞춘다
 *   2초마다 서버의 설정·주문을 neulbab_settings·neulbab_orders 로 가져온다 → parent.js·child.js 는 바뀌지 않고
 *   1초마다 같은 저장소를 다시 읽으므로, 다른 기기(다른 브라우저)에서 한 주문도 새로고침 없이 보인다.
 * - fetch 는 앱 전체에서 이 파일에만 있고, 같은 출처 "/api/..." 만 부른다(외부 주소 없음).
 *   run_tests.py AC-4·AC-53 이 이 파일만 예외로 두고 그 조건을 확인한다. 이유는 company/artifacts/product/dev_notes_v5.md.
 * - 연습용이다. 실제 결제·주문·배달앱 호출·개인정보 없음.
 */
(function () {
  "use strict";
  var A = window.NeulbapAPI;
  if (!A) return;

  var HINT_COOKIE = "bapmajung_server";          // product/server/server.py HINT_COOKIE 와 같은 이름
  var TOKENS_KEY = "bapmajung_server_tokens";    // neulbab_ 접두어가 아니어서 '처음 상태로 되돌리기'(resetAll)가 지우지 않는다
  var PULL_MS = 2000;
  var ORDER_FIELDS = ["id", "menuId", "menuName", "category", "price", "address", "payment", "orderedBy", "platform",
    "platformOrderId", "createdAt", "cancelled", "cancelledAt", "acknowledgedAt"];

  var file = window.location.pathname.split("/").pop() || "index.html";
  var page = file.replace(/\.html$/, "") || "index";
  var hinted = false;
  try {
    hinted = /^https?:$/.test(window.location.protocol) && typeof window.fetch === "function" &&
      document.cookie.split(";").some(function (c) { return c.trim().indexOf(HINT_COOKIE + "=") === 0; });
  } catch (e) { hinted = false; }

  var S = { on: false, page: page, busy: 0, gen: 0, lastError: null, pulls: 0 };
  S.isHinted = function () { return hinted; };
  window.NeulbapServer = S;

  /* ---------- 저장소·토큰 ---------- */
  function tokens() {
    try { return JSON.parse(localStorage.getItem(TOKENS_KEY) || "{}") || {}; } catch (e) { return {}; }
  }
  function setToken(role, t) {
    var x = tokens();
    if (t) x[role] = t; else delete x[role];
    try { localStorage.setItem(TOKENS_KEY, JSON.stringify(x)); } catch (e) { /* 저장 못 하면 다음 로그인 때 다시 */ }
  }
  function notify(key) {
    try { window.dispatchEvent(new StorageEvent("storage", { key: key })); } catch (e) { /* 오래된 브라우저: 1초 갱신이 대신한다 */ }
  }
  function localOrder(o) {
    var x = {};
    ORDER_FIELDS.forEach(function (k) { x[k] = o[k] === undefined ? null : o[k]; });
    x.platformOrderId = x.platformOrderId === null ? "" : String(x.platformOrderId);
    x.cancelled = !!x.cancelled;
    return x;
  }
  function readOrders() {
    try { var o = JSON.parse(localStorage.getItem(A.KEYS.orders) || "[]"); return Array.isArray(o) ? o : []; } catch (e) { return []; }
  }
  function writeOrders(orders) {
    localStorage.setItem(A.KEYS.orders, JSON.stringify(orders));
    notify(A.KEYS.orders);
  }
  function pageRole() {
    if (page === "parent") return "parent";
    if (page === "child") return "guardian";
    var t = tokens();
    return t.guardian ? "guardian" : (t.parent ? "parent" : null);
  }

  /* ---------- API ---------- */
  function api(method, path, body, role, keepalive) {
    var h = { "Content-Type": "application/json" };
    var t = role ? tokens()[role] : null;
    if (t) h.Authorization = "Bearer " + t;
    return fetch(path, { method: method, headers: h, body: body ? JSON.stringify(body) : undefined,
      cache: "no-store", credentials: "same-origin", keepalive: !!keepalive })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, body: j || {} }; });
      })
      .catch(function (e) { return { ok: false, status: 0, body: { error: { code: "network", message: String(e) } } }; });
  }
  function errCode(r) { return (r.body && r.body.error && r.body.error.code) || "unknown"; }

  S.ready = hinted
    ? fetch("/api/health", { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { return !!(j && j.ok && j.service === "bapmajung"); })
      .catch(function () { return false; })
      .then(function (on) { S.on = on; return on; })
    : Promise.resolve(false);

  /* ---------- 보내는 일은 한 줄로 (주문 → 취소 순서가 바뀌지 않게) ---------- */
  var queue = Promise.resolve();
  function enqueue(fn) {
    S.busy++;
    S.gen++;
    queue = queue.then(fn).catch(function (e) { S.lastError = String(e); }).then(function () { S.busy--; S.gen++; });
    return queue;
  }

  /* ---------- 서버 → 이 기기 저장소 ---------- */
  function pull(role) {
    role = role || pageRole();
    if (!S.on || !role || !tokens()[role] || S.busy) return Promise.resolve(false);
    var gen = S.gen;
    return Promise.all([api("GET", "/api/settings", null, role), api("GET", "/api/orders", null, role)]).then(function (rs) {
      if (rs[0].status === 401 || rs[1].status === 401) { setToken(role, null); return ensureRole(role).then(function () { return false; }); }
      if (!rs[0].ok || !rs[1].ok || S.busy || gen !== S.gen) return false;
      S.pulls++;
      var changed = false;
      var nextS = rs[0].body.settings ? JSON.stringify(rs[0].body.settings) : null;
      if (nextS !== localStorage.getItem(A.KEYS.settings)) {
        if (nextS) localStorage.setItem(A.KEYS.settings, nextS); else localStorage.removeItem(A.KEYS.settings);
        notify(A.KEYS.settings);
        changed = true;
      }
      var nextO = JSON.stringify((rs[1].body.orders || []).slice().reverse().map(localOrder)); // 서버는 최신이 앞, 앱은 최신이 뒤
      if (nextO !== (localStorage.getItem(A.KEYS.orders) || "[]")) {
        localStorage.setItem(A.KEYS.orders, nextO);
        notify(A.KEYS.orders);
        changed = true;
      }
      return changed;
    });
  }
  S.pull = pull;

  /* 서버 토큰이 없으면 다시 얻는다: 어르신은 가족 코드가 곧 로그인 수단, 보호자는 연습용 데모 계정만 자동. 아니면 로그인 화면으로 */
  function ensureRole(role) {
    if (tokens()[role]) return Promise.resolve(true);
    var sess = A.getSession(), D = A.DEMO_ACCOUNTS;
    var p = null;
    if (role === "parent" && sess.parent) p = api("POST", "/api/auth/parent-login", { familyCode: String(sess.parent.familyCode) });
    else if (role === "guardian" && sess.guardian && String(sess.guardian.id).toLowerCase() === String(D.guardian.id).toLowerCase()) {
      p = api("POST", "/api/auth/login", { id: D.guardian.id, password: D.guardian.password });
    }
    if (!p) return Promise.resolve(giveUp(role));
    return p.then(function (r) {
      if (r.ok && r.body.token) { setToken(role, r.body.token); return true; }
      return giveUp(role);
    });
  }
  function giveUp(role) {
    orig.logout.call(A, role);
    if (page === "parent" || page === "child") window.location.replace("login.html");
    return false;
  }

  /* ---------- 화면이 부르는 함수 감싸기 (file:// 에서는 원래 함수 그대로) ---------- */
  var orig = { createOrder: A.createOrder, saveSettings: A.saveSettings, cancelOrder: A.cancelOrder,
    acknowledgeOrder: A.acknowledgeOrder, logout: A.logout };

  function replaceOrder(localId, next) {
    var orders = readOrders();
    var i = orders.findIndex(function (o) { return o.id === localId; });
    if (i < 0) return;
    if (next) orders[i] = next; else orders.splice(i, 1);
    writeOrders(orders);
  }

  A.createOrder = function (menu, settings, now, orderedBy) {
    var order = orig.createOrder.apply(A, arguments);
    if (S.on) {
      var localId = order.id;
      enqueue(function () {
        return api("POST", "/api/orders", { menuId: order.menuId, orderedBy: order.orderedBy }, order.orderedBy).then(function (r) {
          if (r.ok && r.body.order) { replaceOrder(localId, localOrder(r.body.order)); return; }
          S.lastError = errCode(r);
          replaceOrder(localId, null); // 서버가 받지 않은 주문은 이 기기에서도 지운다 (다음 가져오기로 서버 상태와 같아짐)
        });
      });
    }
    return order;
  };

  A.saveSettings = function (s, now) {
    var result = orig.saveSettings.apply(A, arguments);
    if (S.on && result.ok) {
      var body = JSON.parse(JSON.stringify(result.settings));
      enqueue(function () {
        return api("PUT", "/api/settings", body, "guardian").then(function (r) { if (!r.ok) S.lastError = errCode(r); });
      });
    }
    return result;
  };

  function sendForLatest(action) {
    enqueue(function () {
      var orders = readOrders();
      var last = orders[orders.length - 1];
      if (!last) return null;
      return api("POST", "/api/orders/" + encodeURIComponent(last.id) + "/" + action, null, pageRole()).then(function (r) {
        if (!r.ok) S.lastError = errCode(r);
      });
    });
  }
  A.cancelOrder = function (now) {
    var ok = orig.cancelOrder.apply(A, arguments);
    if (S.on && ok) sendForLatest("cancel");
    return ok;
  };
  A.acknowledgeOrder = function (now) {
    var ok = orig.acknowledgeOrder.apply(A, arguments);
    if (S.on && ok) sendForLatest("ack");
    return ok;
  };

  A.logout = function (role) {
    if (hinted) {
      (role === "guardian" || role === "parent" ? [role] : ["guardian", "parent"]).forEach(function (r) {
        if (tokens()[r]) { api("POST", "/api/auth/logout", null, r, true); setToken(r, null); }
      });
    }
    return orig.logout.apply(A, arguments);
  };

  /* ---------- 로그인·가입 (login.js·signup.html 이 힌트가 있을 때만 부른다. 서버가 없으면 이 기기 방식으로) ---------- */
  function rememberAccount(acc) {
    /* 이 기기 계정 목록에 서버 계정을 표시용으로 남긴다(비밀번호 해시 없음 → 이 기기 방식 로그인에는 쓰이지 않음) */
    var list = A.loadAccounts().filter(function (a) { return a.id !== acc.id; });
    var a = { id: acc.id, name: acc.name, parentName: acc.parentName, familyCode: String(acc.familyCode), createdAt: Date.now(), server: true };
    if (acc.id !== String(A.DEMO_ACCOUNTS.guardian.id).toLowerCase()) {
      list.push(a);
      localStorage.setItem(A.KEYS.accounts, JSON.stringify(list));
    }
    return a;
  }
  function dropTokensWithoutSession() {
    var sess = A.getSession();
    if (!sess.guardian) setToken("guardian", null);
    if (!sess.parent) setToken("parent", null);
  }
  function guardianSignedIn(r) {
    setToken("guardian", r.body.token);
    var famP = r.body.family ? Promise.resolve(r.body.family)
      : api("POST", "/api/family", { parentName: "어머니" }, "guardian").then(function (x) { return x.ok ? x.body.family : null; });
    return famP.then(function (fam) {
      if (!fam) return { ok: false, error: "mismatch" };
      var acc = rememberAccount({ id: r.body.guardian.id, name: r.body.guardian.name, parentName: fam.parentName, familyCode: fam.familyCode });
      A.loginGuardian(acc, Date.now());
      dropTokensWithoutSession();
      return pull("guardian").then(function () { return { ok: true, account: acc }; });
    });
  }

  S.loginGuardian = function (id, pw) {
    return S.ready.then(function (on) {
      if (!on) {
        var lr = A.checkGuardianLogin(id, pw, A.loadAccounts(), A.DEMO_ACCOUNTS);
        if (lr.ok) A.loginGuardian(lr.account, Date.now());
        return lr;
      }
      return api("POST", "/api/auth/login", { id: id, password: pw }).then(function (r) {
        if (!r.ok) return { ok: false, error: errCode(r) === "empty" ? "empty" : "mismatch" };
        return guardianSignedIn(r);
      });
    });
  };

  S.loginParent = function (code) {
    return S.ready.then(function (on) {
      if (!on) {
        var lr = A.checkFamilyCode(code, A.loadAccounts(), A.DEMO_ACCOUNTS);
        if (lr.ok) A.loginParent(lr.familyCode, Date.now());
        return lr;
      }
      return api("POST", "/api/auth/parent-login", { familyCode: String(code) }).then(function (r) {
        if (!r.ok) return { ok: false, error: errCode(r) === "short" ? "short" : "mismatch" };
        setToken("parent", r.body.token);
        A.loginParent(r.body.family.familyCode, Date.now());
        dropTokensWithoutSession();
        return pull("parent").then(function () { return { ok: true, familyCode: r.body.family.familyCode }; });
      });
    });
  };

  S.register = function (form, parentName) {
    return S.ready.then(function (on) {
      if (!on) return A.registerAccount(form, parentName, Date.now());
      return api("POST", "/api/auth/signup", { name: form.name, id: form.id, password: form.password, parentName: parentName })
        .then(function (r) {
          if (!r.ok) {
            var errs = (r.body.error && r.body.error.errors) || { id: (r.body.error && r.body.error.message) || A.SIGNUP_TEXT.idTaken };
            return { ok: false, errors: errs };
          }
          return guardianSignedIn(r).then(function (x) { return x.ok ? x : { ok: false, errors: { id: A.SIGNUP_TEXT.idTaken } }; });
        });
    });
  };

  /* ---------- 화면을 열 때: 토큰 확인 → 바로 한 번 가져오고 2초마다 ---------- */
  if (hinted) {
    S.ready.then(function (on) {
      if (!on) return;
      var roles = page === "parent" ? ["parent"] : (page === "child" ? ["guardian"] : []);
      roles.reduce(function (p, r) { return p.then(function (ok) { return ok && ensureRole(r); }); }, Promise.resolve(true))
        .then(function (ok) {
          if (!ok || !roles.length) return;
          pull();
          setInterval(function () { pull(); }, PULL_MS);
          window.addEventListener("focus", function () { pull(); });
        });
    });
  }
})();
