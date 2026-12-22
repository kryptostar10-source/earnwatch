// EarnWatch: Hintergrund aussuchen. Klick oder Pfeiltasten blenden das neue Bild sofort ein, gespeichert wird nebenbei.
// Ohne dieses Skript funktioniert die Seite auch, dann lädt jeder Klick neu.
var ewGalEnde = null;   // räumt auf, wenn die Seite verlassen wird – sonst behielte der Browser sie im Speicher
function ewGalerie() {
  "use strict";
  if (ewGalEnde) ewGalEnde();
  ewGalEnde = null;
  var form = document.getElementById("galerie");
  if (!form) return;
  var strip = form.querySelector(".galstrip"), label = form.querySelector(".galname"), root = document.documentElement;
  var all = [].slice.call(form.querySelectorAll(".gt")), groups = [].slice.call(form.querySelectorAll(".galgroup"));
  var tabs = [].slice.call(form.querySelectorAll(".galtabs a")), calm = window.matchMedia("(prefers-reduced-motion:reduce)");
  var job = null, timer = 0;

  function now() { return form.querySelector('.gt[aria-pressed="true"]'); }
  function center(b, smooth) {
    strip.scrollTo({ left: b.offsetLeft - (strip.clientWidth - b.offsetWidth) / 2, behavior: smooth && !calm.matches ? "smooth" : "auto" });
  }
  function title(b) {
    var h = label.querySelector("h1"), p = label.querySelector("p"), a;
    h.textContent = b.querySelector("b").textContent;
    p.textContent = b.dataset.credit + " ";
    if (b.dataset.lic) {
      a = document.createElement("a");
      a.href = b.dataset.lic; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = b.dataset.licname;
      p.appendChild(a);
    }
    label.classList.remove("neu");
    void label.offsetWidth;   // Einblenden neu starten
    label.classList.add("neu");
  }
  // Neues Bild über das alte legen und einblenden, danach das alte entfernen
  function fade(box) {
    var old = [].slice.call(document.querySelectorAll("body > .wallbox"));
    function clear() { old.forEach(function (o) { o.remove(); }); }
    if (!box) {   // „Standard“ hat kein Bild: das alte ausblenden
      old.forEach(function (o) { o.classList.add("in"); });
      setTimeout(clear, 900);
      return;
    }
    box.classList.add("in");
    document.body.insertBefore(box, old.length ? old[old.length - 1].nextSibling : document.body.firstChild);
    void box.offsetWidth;
    box.classList.remove("in");
    setTimeout(clear, box.classList.contains("vorab") ? 500 : 1000);
  }
  function ready(box) {   // warten, bis das große Bild da ist (höchstens 6 Sekunden)
    var img = box.querySelector("img");
    if (!img || !img.decode) return Promise.resolve();
    return Promise.race([img.decode().catch(function () {}), new Promise(function (ok) { setTimeout(ok, 6000); })]);
  }
  function load(b) {
    if (job) job.abort();
    var me = job = new AbortController();
    fetch(form.getAttribute("action"), { method: "POST", credentials: "same-origin", headers: { "X-EW-Wall": "1" }, signal: me.signal,
      body: new URLSearchParams({ csrf: form.elements.csrf.value, wall: b.value }) })
      .then(function (r) { if (!r.ok || r.redirected) throw r.status; return r.text(); })
      .then(function (html) {
        var t = document.createElement("div");
        t.innerHTML = html;
        var box = t.querySelector(".wallbox");
        return (box ? ready(box) : Promise.resolve()).then(function () {
          if (me !== job) return;
          job = null;
          if (box) root.dataset.wall = box.dataset.wall; else delete root.dataset.wall;
          if (box && box.dataset.tone) root.dataset.tone = box.dataset.tone; else delete root.dataset.tone;
          fade(box);
          document.dispatchEvent(new Event("ew:wall"));   // startet das Video, siehe mobile.js
        });
      })
      .catch(function () { if (me === job) location.reload(); });
  }
  function choose(b) {
    if (b === now()) return;
    all.forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    title(b);
    center(b, true);
    var pic = b.querySelector("img, .gsw");   // bis das große Bild da ist: die Vorschau, unscharf
    if (pic && b.value !== "std") {
      var box = document.createElement("div");
      box.className = "wallbox vorab";
      pic = pic.cloneNode(false);
      pic.removeAttribute("loading");
      box.appendChild(pic);
      fade(box);
    }
    clearTimeout(timer);
    timer = setTimeout(load, 140, b);   // Pfeiltaste gedrückt halten: nur das letzte Bild wirklich laden
  }

  form.addEventListener("click", function (e) {
    var b = e.target.closest(".gt");
    if (!b) return;
    e.preventDefault();
    choose(b);
  });
  form.addEventListener("keydown", function (e) {
    var d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0, b;
    if (!d) return;
    e.preventDefault();
    b = all[(all.indexOf(now()) + d + all.length) % all.length];
    b.focus({ preventScroll: true });
    choose(b);
  });
  strip.addEventListener("wheel", function (e) {   // Mausrad blättert seitwärts
    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX) || e.ctrlKey) return;
    strip.scrollLeft += e.deltaMode ? e.deltaY * 32 : e.deltaY;
    e.preventDefault();
  }, { passive: false });
  function mark() {
    var x = strip.scrollLeft + strip.clientWidth / 2, i = 0;
    groups.forEach(function (g, k) { if (g.offsetLeft <= x) i = k; });
    if (strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 4) i = groups.length - 1;
    if (tabs[i].hasAttribute("aria-current")) return;
    tabs.forEach(function (t, k) { if (k === i) t.setAttribute("aria-current", "true"); else t.removeAttribute("aria-current"); });
    var nav = tabs[i].parentNode;
    nav.scrollTo({ left: tabs[i].offsetLeft - nav.offsetLeft - (nav.clientWidth - tabs[i].offsetWidth) / 2, behavior: calm.matches ? "auto" : "smooth" });
  }
  strip.addEventListener("scroll", mark, { passive: true });
  tabs.forEach(function (t, k) {
    t.addEventListener("click", function (e) {
      e.preventDefault();
      strip.scrollTo({ left: groups[k].offsetLeft - 22, behavior: calm.matches ? "auto" : "smooth" });
    });
  });
  var rnd = document.querySelector('[data-gal="zufall"]');
  if (rnd) {
    rnd.hidden = false;
    rnd.addEventListener("click", function () {
      var rest = all.filter(function (b) { return b !== now(); });
      choose(rest[Math.floor(Math.random() * rest.length)]);
    });
  }
  // Animierte Vorschauen laufen, solange sie zu sehen sind. Die Videos entstehen erst hier: Stünden sie schon in der
  // Seite, behielte Chrome jede von nav.js geholte Seite im Speicher.
  if (window.IntersectionObserver && !calm.matches) {
    var vids = [], eye = new IntersectionObserver(function (list) {
      list.forEach(function (x) {
        var b = x.target, v = b.querySelector("video"), p;
        if (!x.isIntersecting) { if (v) v.pause(); return; }
        if (!v) {
          v = document.createElement("video");
          v.muted = v.loop = v.playsInline = true;
          v.tabIndex = -1;
          v.setAttribute("aria-hidden", "true");
          v.setAttribute("disablepictureinpicture", "");
          v.setAttribute("disableremoteplayback", "");
          v.src = b.dataset.video;
          b.insertBefore(v, b.querySelector(".gplay"));
          vids.push(v);
        }
        p = v.play(); if (p && p.catch) p.catch(function () {});
      });
    }, { root: strip });
    form.querySelectorAll(".gt[data-video]").forEach(function (b) { eye.observe(b); });
    ewGalEnde = function () {
      eye.disconnect();
      vids.forEach(function (v) { v.pause(); v.removeAttribute("src"); v.load(); });
    };
  }
  if (now()) center(now(), false);
  mark();
}
ewGalerie();
document.addEventListener("ew:page", ewGalerie);   // neue Seite, siehe nav.js
document.addEventListener("keydown", function (e) {
  var done = document.querySelector(".galdone");
  if (e.key === "Escape" && done) done.click();
});
