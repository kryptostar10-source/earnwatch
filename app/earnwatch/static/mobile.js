// EarnWatch: Ein-/Ausklappen in den Einstellungen (eigene Datei, kein Inline-Skript).
// Jeder Bereich klappt per Klick auf die Überschrift. Was offen ist, merkt sich der Browser.
// Offen bleibt immer: der Bereich aus dem Link (#rechner …) und Bereiche mit einer Meldung.
function ewFold() {
  "use strict";
  window.onhashchange = null;   // gehört zu einer früheren Seite
  var KEY = "ew_settings_open";
  var heads = [];
  document.querySelectorAll("section.setcard[id] > header, section.foldcard[id] > .cardhead").forEach(function (h) {
    heads.push({ head: h, box: h.parentNode, id: h.parentNode.id, kind: "card" });
  });
  document.querySelectorAll(".cathead[id]").forEach(function (h) {
    var grid = h.nextElementSibling;
    if (grid && grid.classList.contains("grid3")) heads.push({ head: h, box: grid, id: h.id, kind: "cat", label: h });
  });
  if (!heads.length) return;
  var saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { saved = null; }
  var open = {};
  (Array.isArray(saved) ? saved : []).forEach(function (id) { open[id] = true; });
  var hash = decodeURIComponent((location.hash || "").slice(1));

  function store() {
    var ids = heads.filter(function (x) { return !x.folded; }).map(function (x) { return x.id; });
    try { localStorage.setItem(KEY, JSON.stringify(ids)); } catch (e) { /* privates Fenster */ }
  }
  function set(x, folded) {
    x.folded = folded;
    if (x.kind === "card") x.box.classList.toggle("folded", folded);
    else { x.box.hidden = folded; x.head.classList.toggle("folded", folded); }
    x.head.setAttribute("aria-expanded", folded ? "false" : "true");
  }
  heads.forEach(function (x) {
    var important = x.box.querySelector && x.box.querySelector(".flash");
    var inside = hash && (x.id === hash || (x.kind === "cat" && x.box.querySelector("#" + CSS.escape(hash))));
    x.head.classList.add("foldhead");
    if (x.kind === "card") x.box.classList.add("foldable");
    x.head.setAttribute("role", "button");
    x.head.setAttribute("tabindex", "0");
    set(x, !(open[x.id] || important || inside));
    function toggle(e) {
      if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest("a,button,input,select,textarea,label")) return;
      e.preventDefault();
      set(x, !x.folded);
      store();
    }
    x.head.addEventListener("click", toggle);
    x.head.addEventListener("keydown", toggle);
  });
  var bar = document.querySelector(".foldall");
  if (bar) {
    bar.hidden = false;
    bar.addEventListener("click", function (e) {
      var b = e.target.closest("[data-fold]");
      if (!b) return;
      heads.forEach(function (x) { set(x, b.getAttribute("data-fold") === "close"); });
      store();
    });
  }
  function reveal(id, scroll) {
    if (!id) return;
    var t = document.getElementById(id);
    if (!t) return;
    heads.forEach(function (x) {
      if (x.id === id || (x.kind === "cat" && x.box.contains(t))) set(x, false);
    });
    if (scroll) setTimeout(function () { t.scrollIntoView({ block: "start" }); }, 30);
  }
  reveal(hash, true);
  // Meldung (z. B. Fehler beim Hinzufügen eines Rechners) auch direkt im geöffneten Bereich zeigen –
  // die Seite springt dorthin, die Meldung oben würde man sonst nicht sehen
  var top = document.querySelector(".content > .flash:not(.busy)");
  var target = hash && document.getElementById(hash);
  if (top && target && target.classList.contains("setcard")) {
    var copy = top.cloneNode(true);
    copy.classList.add("inline");
    var head = target.querySelector(":scope > header");
    if (head && head.nextSibling) target.insertBefore(copy, head.nextSibling); else target.appendChild(copy);
  }
  window.onhashchange = function () { reveal(decodeURIComponent(location.hash.slice(1)), true); };
}

// Foto-Vorschläge: Vorschaubild ausblenden, falls es (noch) nicht geladen werden konnte
function ewThumbs() {
  "use strict";
  function hide(i) { i.style.visibility = "hidden"; }
  document.querySelectorAll("img.pthumb").forEach(function (i) {
    if (i.complete && i.naturalWidth === 0) hide(i);
    else i.addEventListener("error", function () { hide(i); });
  });
}

// „ew:page“ meldet nav.js, wenn es eine neue Seite eingesetzt hat
[ewFold, ewThumbs].forEach(function (f) { f(); document.addEventListener("ew:page", f); });

// Animierter Hintergrund: nur auf großen Bildschirmen und ohne „Bewegung reduzieren“; pausiert im Hintergrund-Tab.
// „ew:wall“ meldet galerie.js, wenn ein anderer Hintergrund gewählt wurde.
(function () {
  "use strict";
  var still = window.matchMedia("(max-width:760px), (prefers-reduced-motion:reduce)");
  function apply() {
    document.querySelectorAll("video.wallvid").forEach(function (v) {
      if (still.matches) { if (v.getAttribute("src")) { v.pause(); v.removeAttribute("src"); v.load(); } return; }
      if (!v.getAttribute("src")) { v.setAttribute("src", v.dataset.src); }
      if (document.hidden) v.pause();
      else { var p = v.play(); if (p && p.catch) p.catch(function () {}); }
    });
  }
  // Eigenes Foto: aus dem Bild ablesen, ob Text darauf hell sein muss (bei den mitgelieferten steht das fest)
  function tone() {
    var img = document.querySelector('.wallbox[data-kind="eigen"] img');
    if (!img || !img.naturalWidth) return;
    var c = document.createElement("canvas"), x = c.getContext("2d", { willReadFrequently: true }), sum = 0;
    c.width = 32; c.height = 20;
    x.drawImage(img, 0, 0, 32, 20);
    var d = x.getImageData(0, 0, 32, 6).data;   // oberer Bereich, dort stehen die Überschriften
    for (var i = 0; i < d.length; i += 4) sum += d[i] * .2126 + d[i + 1] * .7152 + d[i + 2] * .0722;
    if (sum / (d.length / 4) < 150) document.documentElement.dataset.tone = "dark";
    else delete document.documentElement.dataset.tone;
  }
  function start() {
    apply();
    var img = document.querySelector('.wallbox[data-kind="eigen"] img');
    if (img) { if (img.complete) tone(); else img.addEventListener("load", tone); }
  }
  document.addEventListener("visibilitychange", apply);
  document.addEventListener("ew:wall", start);
  if (still.addEventListener) still.addEventListener("change", apply);
  start();
})();
