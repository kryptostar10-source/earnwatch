// EarnWatch-Webseite: Sprache, Reiter, Kopieren-Knöpfe, sanftes Einblenden. Keine Cookies, keine fremden Anfragen.
(function () {
  "use strict";
  var I = window.EW_I18N || {}, L = window.EW_LANGS || {};
  var HTML_KEYS = { "d.note": 1 };     // nur diese (eigenen, festen) Texte enthalten <code>
  var cur = "de";

  function pick() {
    var q = new URLSearchParams(location.search).get("lang");
    if (q && I[q]) return q;
    try { var s = localStorage.getItem("ew_lang"); if (s && I[s]) return s; } catch (e) {}
    var nav = (navigator.languages || [navigator.language || "de"]);
    for (var i = 0; i < nav.length; i++) { var k = String(nav[i]).slice(0, 2).toLowerCase(); if (I[k]) return k; }
    return "de";
  }
  function t(key) { return (I[cur] && I[cur][key]) || I.de[key] || ""; }
  function apply(lang) {
    cur = I[lang] ? lang : "de";
    document.documentElement.lang = cur;
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      var k = el.getAttribute("data-i18n"), v = t(k);
      if (!v) return;
      if (HTML_KEYS[k]) el.innerHTML = v; else el.textContent = v;
    });
    document.querySelectorAll("[data-i18n-alt]").forEach(function (el) { el.alt = t(el.getAttribute("data-i18n-alt")); });
    document.title = t("meta.title");
    document.querySelectorAll(".copy").forEach(function (b) { if (!b.classList.contains("ok")) b.textContent = t("copy"); });
    var sel = document.getElementById("lang");
    if (sel) { sel.value = cur; sel.setAttribute("aria-label", t("lang.label")); }
  }

  // Sprachwahl
  var sel = document.getElementById("lang");
  Object.keys(L).forEach(function (k) {
    var o = document.createElement("option"); o.value = k; o.textContent = L[k]; sel.appendChild(o);
  });
  sel.addEventListener("change", function () {
    try { localStorage.setItem("ew_lang", sel.value); } catch (e) {}
    apply(sel.value);
  });

  // Kopieren-Knöpfe an jedem Befehl
  document.querySelectorAll("pre.code").forEach(function (pre) {
    var b = document.createElement("button");
    b.type = "button"; b.className = "copy";
    b.addEventListener("click", function () {
      var txt = pre.querySelector("code").textContent;
      var done = function () {
        b.textContent = t("copied"); b.classList.add("ok");
        setTimeout(function () { b.classList.remove("ok"); b.textContent = t("copy"); }, 1600);
      };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(txt).then(done, function () {});
      else { var r = document.createRange(); r.selectNodeContents(pre.querySelector("code")); var s = getSelection(); s.removeAllRanges(); s.addRange(r); try { document.execCommand("copy"); done(); } catch (e) {} s.removeAllRanges(); }
    });
    pre.appendChild(b);
  });

  // Reiter bei „Installieren“
  var tabs = document.querySelectorAll("[data-tab]");
  tabs.forEach(function (tb) {
    tb.addEventListener("click", function () {
      tabs.forEach(function (x) { x.setAttribute("aria-selected", String(x === tb)); });
      document.querySelectorAll("[data-panel]").forEach(function (p) { p.hidden = p.getAttribute("data-panel") !== tb.getAttribute("data-tab"); });
    });
  });

  // Sanft einblenden beim Scrollen
  if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll(".card, .cat, .steps > li, .checks li, details, .phones").forEach(function (el) { el.classList.add("reveal"); io.observe(el); });
  }

  apply(pick());
})();
