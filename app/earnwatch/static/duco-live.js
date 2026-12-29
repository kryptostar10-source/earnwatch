// EarnWatch: die Duino-Coin-Seite lebt. Jeder angenommene Share lässt die Lampe am Miner aufleuchten und läuft als Lichtpunkt
// über die Leiterbahn zum Guthaben, dort dreht sich das Zählwerk weiter. Die Zahlen holt live-duco.js (Ereignis „duco“).
// Neue Werte kommen etwa alle 5 Sekunden – was seitdem dazukam, verteilt sich auf die nächsten 5 Sekunden.
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg", SPAN = 5000, MOST = 8, ALL = 60;
  var calm = window.matchMedia("(prefers-reduced-motion:reduce)");
  var lp = null, acc = {}, shown = null, goal = null, timers = [], seen = 0, seenAt = 0, hitAt = 0, live = false, loading = false, loadedAt = 0;

  function all(sel, root) { return [].slice.call((root || document).querySelectorAll(sel)); }
  function text(el, v) { if (el.textContent !== v) el.textContent = v; }
  function put(key, v) { all('.duco [data-b="' + key + '"]').forEach(function (el) { text(el, v); }); }
  function whole(v) { return String(Math.floor(v)).replace(/\B(?=(\d{3})+(?!\d))/g, "."); }
  function de(v, n) { var p = v.toFixed(n).split("."); return whole(p[0]) + "," + p[1]; }
  function moving() { return !calm.matches && !document.hidden && !!Element.prototype.animate; }
  function board() {   // die Platine, die man gerade sieht (breit oder schmal)
    return all(".lp-svg", lp).filter(function (s) { return s.getBoundingClientRect().width > 0; })[0] || null;
  }

  // --- Zählwerk -------------------------------------------------------------------------------------------------------
  function roll(svg, value, smooth) {
    var from = Math.round(+svg.dataset.v * 1e4), to = Math.round(value * 1e4), digits = all(".lp-digit", svg);
    if (from === to) return true;
    if (Math.max(5, String(to).length) !== digits.length) return false;   // eine Stelle mehr oder weniger: die Platine neu holen
    svg.dataset.v = value;
    digits.forEach(function (g) {
      if (g.ewDone) g.ewDone();
      var p = Math.pow(10, +g.dataset.p), a = Math.floor(from / p), b = Math.floor(to / p), n = b - a, first = g.firstElementChild;
      if (!n) return;
      if (n < 0 || !smooth) { first.textContent = b % 10; return; }
      if (n > 9) n = (((b - a) % 10) + 10) % 10 + 10;
      var h = +g.dataset.h, y = +first.getAttribute("y"), start = ((b - n) % 10 + 10) % 10, extra = [];
      first.textContent = start;
      for (var k = 1; k <= n; k++) {
        var t = first.cloneNode(false);
        t.textContent = (start + k) % 10;
        t.setAttribute("y", y + k * h);
        extra.push(g.appendChild(t));
      }
      var run = g.animate([{ transform: "translateY(0px)" }, { transform: "translateY(" + -n * h + "px)" }], { duration: 420, easing: "cubic-bezier(.35,.05,.25,1)" });
      g.ewDone = function () {
        g.ewDone = null;
        run.onfinish = null;
        run.cancel();
        first.textContent = b % 10;
        extra.forEach(function (t) { t.remove(); });
      };
      run.onfinish = g.ewDone;
      if (g.classList.contains("small")) {
        g.classList.add("hot");
        clearTimeout(g.ewHot);
        g.ewHot = setTimeout(function () { g.classList.remove("hot"); }, 450);
      }
    });
    return true;
  }
  function display(v) {
    var now = board(), ok = true;
    shown = v;
    if (v.bal != null) all(".lp-svg", lp).forEach(function (s) { ok = roll(s, v.bal, s === now && moving()) && ok; });
    if (v.heute != null) {
      put("heute", de(v.heute, 4) + " DUCO");
      put("heutechip", "heute +" + de(v.heute, 4));
    }
    put("sh", whole(v.sh));
    if (!ok) refresh(false);
  }

  // --- Ein Share ------------------------------------------------------------------------------------------------------
  function flash(key, arrived) {
    var svg = board(), q = '[data-k="' + key + '"]';
    hitAt = Date.now();
    all('.du-dot[data-keys~="' + key + '"]').forEach(function (d) {
      d.classList.add("hit");
      setTimeout(function () { d.classList.remove("hit"); }, 160);
    });
    var path = svg && svg.querySelector(".lp-t" + q), box = svg && svg.querySelector(".lp-pulses");
    if (!path || !moving()) { arrived(); return; }
    var mod = svg.querySelector(".lp-mod" + q);
    all(".lp-glow,.lp-floor", mod).forEach(function (g) {
      g.animate([{ opacity: 1 }, { opacity: 1, offset: .1 }, { opacity: .3 }], { duration: 1100, easing: "ease-out" });
    });
    all(".lp-lamp", mod).forEach(function (l) { l.animate([{ color: "#d6ffee" }, { color: "#d6ffee", offset: .15 }, { color: "#58d9a0" }], { duration: 900 }); });
    var len = +path.dataset.l || 300, slim = svg.classList.contains("eng"), dash = slim ? 20 : 26;
    var time = { duration: 550 + len / .9, easing: "cubic-bezier(.45,.05,.4,1)", fill: "both" }, g = document.createElementNS(NS, "g");
    [["p3", 10], ["p2", 4], ["p1", 0]].forEach(function (x) {
      var p = document.createElementNS(NS, "path"), n = dash + x[1];
      p.setAttribute("class", x[0]);
      p.setAttribute("d", path.getAttribute("d"));
      p.setAttribute("stroke-dasharray", n + " 99999");
      g.appendChild(p);
      p.animate([{ strokeDashoffset: n / 2 + "px" }, { strokeDashoffset: n / 2 - len + "px" }], time);
    });
    box.appendChild(g);
    var fade = g.animate([{ opacity: 0 }, { opacity: 1, offset: .07 }, { opacity: 1, offset: .93 }, { opacity: 0 }], { duration: time.duration, fill: "both" });
    fade.onfinish = function () { g.remove(); arrived(); };
  }
  function drop() { timers.forEach(clearTimeout); timers = []; }

  // --- Neue Zahlen ----------------------------------------------------------------------------------------------------
  function update(b) {
    var hits = [], from = shown, to = { bal: b.bal, heute: b.heute, sh: b.sh };
    b.dev.forEach(function (d) {
      var old = acc[d[0]], n = old == null ? 0 : d[1] >= old ? d[1] - old : d[1];
      acc[d[0]] = d[1];
      all('[data-h="' + d[0] + '"]', lp).forEach(function (t) { text(t, d[2]); });
      for (var k = 0; k < Math.min(n, MOST); k++) hits.push(d[0]);
    });
    put("rate", b.rate); put("hr", b.hr); put("geld", b.geld); put("week", b.week); put("total", b.total); put("rej", b.rej);
    all(".du-row").forEach(function (r) {
      var v = b.rows[r.dataset.n];
      if (v) all("[data-c]", r).forEach(function (el) { text(el, v[+el.dataset.c]); });
    });
    drop();
    goal = to;
    hits = hits.sort(function () { return Math.random() - .5; }).slice(0, ALL);
    // Kein Share, zum ersten Mal hier oder das Guthaben ist gesunken (überwiesen, festgelegt): gleich auf den neuen Stand
    if (!hits.length || !from || from.bal == null || to.bal == null || to.bal < from.bal || to.sh < from.sh) { display(to); if (!hits.length) return; from = to; }
    var here = 0;
    hits.forEach(function (key, i) {
      timers.push(setTimeout(function () {
        flash(key, function () {
          if (goal !== to) return;   // inzwischen gibt es neuere Zahlen
          var f = ++here / hits.length;
          display(f === 1 ? to : { bal: from.bal + (to.bal - from.bal) * f, heute: from.heute + (to.heute - from.heute) * f, sh: from.sh + Math.round((to.sh - from.sh) * f) });
        });
      }, (i + Math.random() * .8) / hits.length * SPAN));
    });
  }
  function start(section) {   // neue Seite oder neu gezeichnete Platine
    drop();
    lp = section;
    var svg = lp.querySelector(".lp-svg");
    shown = goal = null;                        // Lichtpunkte, die noch unterwegs sind, zählen nicht mehr
    if (Date.now() - seenAt > 8000) acc = {};   // länger weg gewesen: nicht alles nachholen, was inzwischen war
    if (svg) {
      var sh = lp.querySelector('[data-b="sh"]'), he = lp.querySelector('[data-b="heute"]');
      shown = { bal: +svg.dataset.v, heute: he ? parseFloat(he.textContent.replace(/\./g, "").replace(",", ".")) : 0, sh: sh ? +sh.textContent.replace(/\./g, "") : 0 };
    }
  }
  document.addEventListener("duco", function (e) {
    var section = document.getElementById("platine"), b = e.detail.b;
    if (!section || !b) return;
    if (section !== lp) { start(section); seen = 0; }
    live = b.bal != null;
    if (!live) return;                       // Spiegel oder noch kein Live-Abruf: Die Seite zeigt den letzten Stand
    if (e.detail.ts !== seen) {
      seen = e.detail.ts;
      seenAt = Date.now();
      update(b);
    }
    if (b.sig !== lp.dataset.sig) refresh(false);
    else if (b.snap && b.snap !== lp.dataset.snap) refresh(true);
  });

  // „letzter Share vor 3 Sekunden“
  setInterval(function () {
    if (!lp || !lp.isConnected || !live) return;
    var s = Math.round((Date.now() - hitAt) / 1000), t;
    if (document.documentElement.classList.contains("duco-off")) t = "gerade keine Verbindung zu EarnWatch";
    else if (Date.now() - seenAt > 45000) t = "Duino-Coin antwortet gerade nicht";
    else if (!hitAt) t = "wartet auf den nächsten Share";
    else t = "letzter Share " + (s < 1 ? "gerade eben" : s < 2 ? "vor 1 Sekunde" : s < 90 ? "vor " + s + " Sekunden" : "vor " + Math.round(s / 60) + " Minuten");
    put("letzter", t);
  }, 500);

  // --- Teile der Seite neu holen --------------------------------------------------------------------------------------
  function page(url) {
    return fetch(url, { credentials: "same-origin", cache: "no-store" }).then(function (r) {
      if (!r.ok || r.redirected) throw r.status;
      return r.text();
    }).then(function (html) { return new DOMParser().parseFromString(html, "text/html"); });
  }
  function swap(doc, pick) {
    var open = all(".du-row[open]").map(function (r) { return r.dataset.n; }), mine = all(".duco > section"), next = all(".duco > section", doc);
    if (!next.length || mine.length !== next.length) { location.reload(); return; }
    mine.forEach(function (s, i) { if (pick(s)) s.replaceWith(document.adoptNode(next[i])); });
    all(".du-row").forEach(function (r) { if (open.indexOf(r.dataset.n) >= 0) r.open = true; });
    var section = document.getElementById("platine");
    if (section !== lp) start(section);
  }
  // everything: neue Messung oder neuer Tag, sonst hat sich nur etwas an den Minern geändert
  function refresh(everything) {
    if (loading || document.hidden || Date.now() - loadedAt < 8000) return;
    loading = true;
    loadedAt = Date.now();
    page(location.href.split("#")[0]).then(function (doc) {
      swap(doc, function (s) { return everything || s.id === "platine" || s.id === "miner"; });
    }).catch(function () { /* beim nächsten Mal */ }).then(function () { loading = false; });
  }
  // Tage, Wochen, Monate, Jahre: nur dieses Diagramm tauschen (ohne Skript lädt der Link die Seite)
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-view]");
    if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    var url = a.href.split("#")[0];
    page(url).then(function (doc) {
      swap(doc, function (s) { return s.id === "verdienst"; });
      history.replaceState(history.state, "", url);
    }).catch(function () { location.href = a.href; });
  }, true);
})();
