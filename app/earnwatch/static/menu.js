// EarnWatch: Die Markierung im Menü geht mit – beim Klick auf „Plattformen“ oder „Auszahlungen“ und beim Scrollen dorthin.
// Links in der Seitenleiste gleitet sie als eigene Fläche von Eintrag zu Eintrag, im Dock wandert der Punkt.
(function () {
  "use strict";
  var IDS = ["plattformen", "auszahlungen"], calm = window.matchMedia("(prefers-reduced-motion:reduce)");
  var now = null, held = null, heldAt = 0, waiting = false, spot = null;

  function home() { return location.pathname === "/"; }
  function hrefOf(id) { return id ? "/#" + id : "/"; }

  // Welcher Abschnitt ist dran? Der letzte, dessen Überschrift schon im oberen Drittel steht – am Seitenende der letzte sichtbare.
  function section() {
    var h = window.innerHeight, end = window.scrollY + h >= document.documentElement.scrollHeight - 4, found = "";
    IDS.forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      var r = el.getBoundingClientRect(), z = el.offsetHeight ? r.height / el.offsetHeight : 1;
      if (r.top <= h * .34 * z || end && r.top < h - 60) found = id;
    });
    return found;
  }
  function mark(id) {
    now = id;
    document.querySelectorAll(".side .nav a, .floatnav a, .mb-menu a").forEach(function (a) {
      if (a.getAttribute("href") === hrefOf(id)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    document.querySelectorAll(".dock a.dk:not(.dk-pf)").forEach(function (a) {
      var h = a.getAttribute("href");
      a.classList.toggle("on", h === hrefOf(id) || h === "/" && id === "plattformen");   // „Plattformen“ hat kein eigenes Symbol
    });
    slide(true);
  }
  function look() {
    waiting = false;
    if (!home()) return;
    if (held !== null && Math.abs(window.scrollY - heldAt) < 60) return;   // gerade angeklickt: bleibt, bis man selbst scrollt
    held = null;
    var id = section();
    if (id !== now) mark(id);
  }
  function hold(id) {
    held = id;
    mark(id);
    setTimeout(function () { heldAt = window.scrollY; }, 60);
    heldAt = window.scrollY;
  }

  // Die gleitende Fläche: sieht genau aus wie der markierte Eintrag im gewählten Stil und legt sich unter ihn
  function slide(animate) {
    var nav = document.querySelector(".side .nav"), a = nav && nav.querySelector("a[aria-current=page]");
    if (!nav || !nav.offsetParent && getComputedStyle(nav).position !== "fixed") return;
    var pill = nav.querySelector(".navpill");
    if (!pill) {
      pill = document.createElement("span");
      pill.className = "navpill";
      pill.setAttribute("aria-hidden", "true");
      nav.insertBefore(pill, nav.firstChild);
      if (spot) set(pill, spot);   // nach einem Seitenwechsel dort weitermachen, wo sie vorher war
      else animate = false;
    }
    if (!a) { nav.classList.remove("slides"); pill.hidden = true; spot = null; return; }
    if (pill.hidden) animate = false;
    pill.hidden = false;
    nav.classList.remove("slides");
    a.style.transition = "none";
    var c = getComputedStyle(a), as = { background: c.backgroundImage === "none" ? c.backgroundColor : c.background, border: c.border, borderRadius: c.borderRadius, boxShadow: c.boxShadow };
    a.style.transition = "";
    nav.classList.add("slides");
    Object.keys(as).forEach(function (k) { pill.style[k] = as[k]; });
    spot = { x: a.offsetLeft, y: a.offsetTop, w: a.offsetWidth, h: a.offsetHeight };
    if (!animate || calm.matches) pill.style.transition = "none"; else { pill.style.transition = ""; void pill.offsetWidth; }
    set(pill, spot);
    if (pill.style.transition === "none") { void pill.offsetWidth; pill.style.transition = ""; }
  }
  function set(pill, s) {
    pill.style.width = s.w + "px";
    pill.style.height = s.h + "px";
    pill.style.transform = "translate(" + s.x + "px," + s.y + "px)";
  }

  function start() {
    held = null;
    if (!home()) { now = null; slide(true); return; }
    var id = decodeURIComponent(location.hash.slice(1));
    if (IDS.indexOf(id) >= 0) setTimeout(function () { hold(id); }, 0);   // erst nach dem Sprung dorthin
    else { now = section(); mark(now); }
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest(".side .nav a, .floatnav a, .mb-menu a, .dock a.dk");
    if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !home()) return;
    var h = a.getAttribute("href"), id = h === "/" ? "" : h.indexOf("/#") === 0 ? h.slice(2) : null;
    if (id) hold(id);
  });
  window.addEventListener("scroll", function () { if (!waiting) { waiting = true; requestAnimationFrame(look); } }, { passive: true });
  window.addEventListener("resize", function () { slide(false); if (!waiting) { waiting = true; requestAnimationFrame(look); } });
  window.addEventListener("hashchange", start);
  window.addEventListener("load", function () { slide(false); });   // Schrift ist da, Breiten stimmen
  window.matchMedia("(prefers-color-scheme:dark)").addEventListener("change", function () { slide(false); });
  document.addEventListener("ew:page", start);   // neue Seite, siehe nav.js
  document.addEventListener("ew:menu", function () { if (home()) mark(now); else slide(false); });
  start();
})();
