/* 밥마중 화면 공통 DOM 도우미 (parent.js, child.js 가 함께 쓴다). 로직은 mock_api.js 에 있다. */
(function () {
  "use strict";

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function pic(src, alt, cls, size) {
    const img = el("img", cls);
    img.src = src;
    img.alt = alt;
    img.setAttribute("width", size);
    img.setAttribute("height", size);
    return img;
  }

  /* 메뉴 카드: 카드 전체가 <button> 하나. 그림 + (종류 라벨) + 메뉴명 + 가격 (태그·설명 없음).
   * c.categoryText 가 있으면 "다른 메뉴" 화면용 세로 카드(카테고리는 라벨로만, U1) */
  function menuCard(c, onClick) {
    if (c.big) return bigCard(c, onClick);
    const tall = !!c.categoryText;
    const b = el("button", tall ? "choice menu-card menu-card-tall" : "choice menu-card");
    b.type = "button";
    b.dataset.testid = "menu-card";
    b.dataset.menuId = c.id;
    b.appendChild(pic(c.pic, c.name + " 그림", "menu-pic", tall ? 88 : 96));
    const text = el("span", "menu-text");
    if (tall) {
      const cat = el("span", "menu-category", c.categoryText);
      cat.dataset.testid = "menu-category";
      text.appendChild(cat);
    }
    const name = el("span", "menu-name", c.name);
    name.dataset.testid = "menu-name";
    text.appendChild(name);
    text.appendChild(el("span", "menu-price", c.priceText));
    b.appendChild(text);
    b.addEventListener("click", function () { onClick(c.id); });
    return b;
  }

  /* (v4 B안) 큰 카드 한 장: 그림 + 메뉴명 + 가격 + 카드 안 띠 "이걸로 할게요" (띠는 글자, 따로 된 버튼이 아님 — U2) */
  function bigCard(c, onClick) {
    const b = el("button", "choice menu-card b-card");
    b.type = "button";
    b.dataset.testid = "menu-card";
    b.dataset.menuId = c.id;
    b.appendChild(pic(c.pic, c.name + " 그림", "menu-pic", c.small ? 150 : 180));
    const name = el("span", "menu-name", c.name);
    name.dataset.testid = "menu-name";
    b.appendChild(name);
    b.appendChild(el("span", "menu-price", c.priceText));
    const pick = el("span", "pick-label", "이걸로 할게요");
    pick.dataset.testid = "pick-label";
    b.appendChild(pick);
    b.addEventListener("click", function () { onClick(c.id); });
    return b;
  }

  /* 화면 전환 (v4 L F57): 들어오는 화면만 짧게 밀려 들어온다. 타이머로 늦게 보이게 하지 않는다 */
  function enter(section, back) {
    section.classList.remove("l-enter", "l-enter-back");
    void section.offsetWidth; // 애니메이션 다시 시작
    section.classList.add(back ? "l-enter-back" : "l-enter");
  }

  function fillCards(box, cards, onClick) {
    box.textContent = "";
    cards.forEach(function (c) { box.appendChild(menuCard(c, onClick)); });
  }

  /* 글자 줄 여러 개: [{label, value}] 또는 ["줄", ...] 를 줄마다 하나씩 (기호로 잇지 않음, U7) */
  function fillLines(box, lines) {
    box.textContent = "";
    lines.forEach(function (ln) {
      if (typeof ln === "string") { box.appendChild(el("span", "line", ln)); return; }
      box.appendChild(el("span", "line line-label", ln.label));
      box.appendChild(el("span", "line", ln.value));
    });
  }

  /* 타임라인 4칸: HTML 에 미리 있는 li 의 상태 class 와 "끝"/"지금" 글자만 바꾼다 */
  function renderSteps(ol, steps) {
    ol.hidden = steps.length === 0;
    steps.forEach(function (st) {
      const li = ol.querySelector('[data-step="' + st.key + '"]');
      li.className = "step step-" + st.state;
      const mark = li.querySelector(".step-mark");
      mark.textContent = st.mark || "";
      mark.hidden = !st.mark;
      if (st.state === "current") li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
  }

  function setPic(img, src, alt) {
    if (img.getAttribute("src") !== src) img.src = src;
    img.alt = alt;
  }

  window.NeulbapUI = { el: el, pic: pic, menuCard: menuCard, bigCard: bigCard, fillCards: fillCards, fillLines: fillLines,
    renderSteps: renderSteps, setPic: setPic, enter: enter };
})();
