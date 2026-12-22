// EarnWatch: Diagramm-Infos beim Zeigen (Maus) oder Antippen (Handy) – für jeden Tag/Balken mit Info.
// Nimmt die <title>-Texte der SVG-Diagramme und zeigt sie sofort in einer Blase statt verzögert/gar nicht.
(function () {
  "use strict";
  var tip = null, cur = null;

  function prep(root) {
    var ts = (root || document).querySelectorAll("svg title");
    for (var i = 0; i < ts.length; i++) {
      var t = ts[i], el = t.parentNode;
      if (!el || el.nodeName.toLowerCase() === "svg") continue;
      el.setAttribute("data-tip", t.textContent);
      el.setAttribute("aria-label", t.textContent.replace(/\n/g, " · "));
      el.removeChild(t);
    }
  }
  function box() {
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "ctip";
      tip.setAttribute("role", "tooltip");
      tip.hidden = true;
      document.body.appendChild(tip);
    }
    return tip;
  }
  function fill(text) {
    var b = box(), lines = String(text).split("\n");
    b.textContent = "";
    for (var i = 0; i < lines.length; i++) {
      var d = document.createElement(i === 0 && lines.length > 1 ? "b" : "div");
      d.textContent = lines[i];
      if (i === 0 && lines.length > 1) d.style.display = "block";
      b.appendChild(d);
    }
  }
  // Vergrößerung der ganzen Seite (4K-Bildschirm, siehe style.css): Maus-Koordinaten sind Bildschirm-Pixel,
  // left/top der Blase werden aber noch mit der Vergrößerung multipliziert.
  function zoom() {
    var r = document.documentElement, w = r.offsetWidth;
    var z = w ? r.getBoundingClientRect().width / w : 1;
    return z > 0.25 && z < 4 ? z : 1;
  }
  function place(x, y) {
    var b = box(), z = zoom(), w = b.offsetWidth * z, h = b.offsetHeight * z, vw = window.innerWidth, vh = window.innerHeight;
    var left = x + 14, top = y - h - 12;
    if (left + w > vw - 8) left = x - w - 14;
    if (left < 8) left = Math.max(8, Math.min(vw - w - 8, x - w / 2));
    if (top < 8) top = y + 18;
    if (top + h > vh - 8) top = vh - h - 8;
    b.style.left = left / z + "px";
    b.style.top = top / z + "px";
  }
  function show(el, x, y) {
    if (cur !== el) {
      if (cur) cur.classList.remove("on");
      cur = el;
      el.classList.add("on");
      fill(el.getAttribute("data-tip"));
    }
    box().hidden = false;
    place(x, y);
  }
  function hide() {
    if (cur) cur.classList.remove("on");
    cur = null;
    if (tip) tip.hidden = true;
  }
  function target(e) {
    var t = e.target;
    return t && t.closest ? t.closest("svg [data-tip]") : null;
  }

  document.addEventListener("pointermove", function (e) {
    var el = target(e);
    if (el) show(el, e.clientX, e.clientY);
    else if (e.pointerType === "mouse") hide();
  }, { passive: true });
  document.addEventListener("pointerdown", function (e) {
    var el = target(e);
    if (el) show(el, e.clientX, e.clientY);
    else hide();
  }, { passive: true });
  // Ein Tipp auf einen Balken, der verlinkt ist, soll am Handy zuerst nur die Info zeigen
  document.addEventListener("click", function (e) {
    var el = target(e);
    if (el && e.pointerType !== "mouse" && el.closest("a") && !el.classList.contains("tapped")) {
      e.preventDefault();
      var old = document.querySelector("svg .tapped");
      if (old) old.classList.remove("tapped");
      el.classList.add("tapped");
    }
  });
  document.addEventListener("pointerleave", function (e) { if (e.pointerType === "mouse") hide(); });
  window.addEventListener("scroll", function () { if (tip && !tip.hidden) hide(); }, { passive: true });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });

  document.addEventListener("ew:page", function () { hide(); prep(); });   // neue Seite, siehe nav.js
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { prep(); });
  else prep();
})();
