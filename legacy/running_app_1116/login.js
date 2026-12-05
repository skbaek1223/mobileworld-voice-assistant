/* 밥마중 로그인 화면 (v4 L, screens.md 11-5). 모의 인증: 서버 없이 이 기기 브라우저 저장소만 쓴다.
 * 시작 화면(splash) → LG-0 역할 선택 → LG-G 보호자 아이디·비밀번호 / LG-P 어르신 가족 번호 키패드.
 * 성공하면 바로 child.html / parent.html 로 간다(지연 없음). */
(function () {
  "use strict";
  const A = window.NeulbapAPI;
  const U = window.NeulbapUI;
  const $ = function (id) { return document.getElementById(id); };
  const D = A.DEMO_ACCOUNTS;
  const SV = window.NeulbapServer; // server_sync.js (file:// 에서는 isHinted() 가 false → 아래 이 기기 방식 그대로)
  let STRICT_CODE = false;
  try { STRICT_CODE = new URLSearchParams(window.location.search).get("start") === "parent"; } catch (e) { STRICT_CODE = false; }
  let current = "lg-0";
  let code = "";

  function show(id, back) {
    ["lg-0", "lg-g", "lg-p"].forEach(function (s) { $(s).hidden = s !== id; });
    $("login-topbar").hidden = id === "lg-0";
    if (current !== id || back) U.enter($(id), back);
    current = id;
    window.scrollTo(0, 0);
  }

  /* 연습용 계정 안내: 값은 DEMO_ACCOUNTS 에서 */
  $("demo-id").textContent = D.guardian.id;
  $("demo-pw").textContent = D.guardian.password;
  $("demo-id-2").textContent = D.guardian.id;
  $("demo-pw-2").textContent = D.guardian.password;
  $("demo-code").textContent = A.familyCodeText(D.parent.familyCode);
  $("demo-code-2").textContent = A.familyCodeText(D.parent.familyCode);

  /* 시작 화면: 탭에서 처음 열 때만, 최대 0.7초. 끝나면 display:none 으로 지운다 */
  function endSplash() {
    $("splash").hidden = true;
    $("login-root").hidden = false;
  }
  let seen = true;
  try { seen = sessionStorage.getItem("neulbab_splash_seen") === "1"; sessionStorage.setItem("neulbab_splash_seen", "1"); } catch (e) { seen = true; }
  if (!seen) {
    $("splash").hidden = false;
    $("login-root").hidden = true;
    $("splash").addEventListener("click", endSplash);
    setTimeout(endSplash, 700);
  }

  /* ---------- LG-0 ---------- */
  $("login-role-guardian").addEventListener("click", function () {
    $("guardian-error").hidden = true;
    show("lg-g");
    $("input-login-id").focus();
  });
  $("login-role-parent").addEventListener("click", function () {
    code = "";
    renderCode();
    $("parent-error").hidden = true;
    show("lg-p");
  });
  $("btn-nav-back").addEventListener("click", function () { show("lg-0", true); });

  /* ---------- LG-G 보호자 ---------- */
  $("form-guardian").addEventListener("submit", function (ev) {
    ev.preventDefault(); // Enter 키 = [로그인]
    const id = $("input-login-id").value;
    const pw = $("input-login-password").value;
    if (SV && SV.isHinted()) { // (v5 BE) 서버가 앱을 서빙할 때만: 서버 계정으로 확인 (server_sync.js)
      SV.loginGuardian(id, pw).then(function (r) { if (r.ok) window.location.href = "child.html"; else guardianFail(r.error); });
      return;
    }
    const r = A.checkGuardianLogin(id, pw, A.loadAccounts(), D);
    if (!r.ok) { guardianFail(r.error); return; }
    A.loginGuardian(r.account, Date.now());
    window.location.href = "child.html";
  });
  function guardianFail(error) {
    $("guardian-error").textContent = A.LOGIN_TEXT[error] || A.LOGIN_TEXT.mismatch;
    $("guardian-error").hidden = false;
    $("input-login-password").value = ""; // 아이디는 남기고 비밀번호만 비운다
  }

  /* ---------- LG-P 어르신 가족 번호 ---------- */
  function renderCode() {
    const slots = $("code-display").querySelectorAll(".code-slot");
    slots.forEach(function (s, i) {
      s.textContent = code[i] || "";
      s.classList.toggle("is-next", i === code.length);
    });
  }
  $("keypad").addEventListener("click", function (ev) {
    const b = ev.target.closest(".key");
    if (!b) return;
    const k = b.dataset.key;
    if (k === "del") code = code.slice(0, -1);
    else if (code.length < 6) code += k;      // 7번째 숫자는 무시. 6자리가 차도 저절로 들어가지 않는다
    $("parent-error").hidden = true;
    renderCode();
  });
  $("btn-login-parent").addEventListener("click", function () {
    if (SV && SV.isHinted()) { // (v5 BE) 서버 모드: 가족 코드를 서버에서 확인
      SV.loginParent(code).then(function (r) { if (r.ok) window.location.href = "parent.html"; else parentFail(r.error); });
      return;
    }
    if (STRICT_CODE) { // 나란히 보기: 보호자가 가입해서 받은 번호만 받는다 (연습용 번호 안 됨)
      if (code.length < 6) { parentFail("short"); return; }
      const has = A.loadAccounts().some(function (a) { return String(a.familyCode) === code; });
      if (!has) { parentFail("mismatch"); return; }
      A.loginParent(code, Date.now());
      window.location.href = "parent.html";
      return;
    }
    const r = A.checkFamilyCode(code, A.loadAccounts(), D);
    if (!r.ok) { parentFail(r.error); return; }
    A.loginParent(r.familyCode, Date.now());
    window.location.href = "parent.html";
  });
  function parentFail(error) {
    $("parent-error").textContent = error === "short" ? A.LOGIN_TEXT.codeShort : A.LOGIN_TEXT.codeMismatch;
    $("parent-error").hidden = false;
  }

  renderCode();

  /* 나란히 보기(split.html)의 왼쪽 화면: ?start=parent 로 열리면 바로 번호 키패드를 보여 주고,
     연습용 번호 안내는 숨긴다. 오른쪽에서 보호자가 가입해 받은 번호를 눌러야 시작된다 */
  if (STRICT_CODE) {
    endSplash();
    document.querySelectorAll("#lg-p .note, #lg-p [data-testid=demo-guide]").forEach(function (n) { n.hidden = true; });
    $("btn-nav-back").hidden = true;
    code = "";
    renderCode();
    show("lg-p");
  }
})();
