// EarnWatch: Seite erneuern, ohne dass der Hintergrund neu anfängt.
// Sonst lädt jeder Klick alles neu – auch das Hintergrundbild oder -Video, das dann wieder von vorne beginnt. Gibt es
// so einen Hintergrund, holt dieses Skript die neue Seite selbst und tauscht alles andere aus. Passt etwas nicht
// zusammen (anderes Aussehen, neue Version, abgemeldet, Fehler), lädt der Browser die Seite ganz normal.
// Ohne Hintergrundbild macht es nur eins: die Seite erneuern, solange ein Abruf läuft (siehe done).
(function () {
  "use strict";
  var PAGES = /^\/(p\/[\w-]+|pc\/[a-f0-9]+|settings|erfolge|ausgeblendet|hinzufuegen|hintergrund)?$/;
  var FORMS = /^\/(collect|duco\/reset|settings\/\w+)$/;
  // laden immer normal: neues Aussehen, Downloads, Passwort und Seiten mit einmalig gezeigtem Schlüssel
  var NORMAL = /^\/settings\/(general|wallpaper|backup|password|widget|agent_add|mirror_\w+)$/;
  var OWN_CSS = 'link[rel="stylesheet"]:not([href^="/static/"])';   // gehört nur zu einer Seite, siehe css()
  var wide = window.matchMedia("(min-width:761px)");
  var shown = location.pathname + location.search, job = null, timer = 0, noting = 0, scripts = {};
  document.querySelectorAll("script[src]").forEach(function (s) { scripts[s.getAttribute("src")] = true; });

  // nur auf großen Bildschirmen und nur mit Hintergrundbild
  function playing() { return wide.matches && !!document.querySelector("body > .wallbox"); }
  function wait(on) { document.documentElement.classList.toggle("ew-busy", on); }
  function note() { history.replaceState({ y: window.scrollY }, ""); }   // Stelle für „Zurück“ und „Vor“ merken
  function look(d) {   // Aussehen und Version
    var r = d.documentElement.dataset, css = d.querySelector('link[rel="stylesheet"]');
    return [r.theme, r.style, r.desktop, r.wall, css && css.getAttribute("href")].join();
  }
  function load(url) {   // normal laden
    if (url.href.split("#")[0] !== location.href.split("#")[0]) { location.href = url.href; return; }
    if (url.hash) location.hash = url.hash;
    location.reload();
  }
  // Der mitlaufende Geldzähler der Übersicht hat eine eigene Stildatei mit dem Stand von gerade eben. Sie wird vor dem
  // Austausch frisch geladen – sonst liefe der Zähler mit dem alten Guthaben weiter.
  function css(doc) {
    var old = document.querySelectorAll(OWN_CSS);
    return Promise.all([].map.call(doc.querySelectorAll(OWN_CSS), function (l) {
      return new Promise(function (ok) {
        var s = document.createElement("link");
        s.rel = "stylesheet";
        s.onload = s.onerror = ok;
        s.href = l.getAttribute("href") + "?" + Date.now();
        document.head.appendChild(s);
      });
    })).then(function () { return old; });
  }
  // Menüleiste und Dock: nur ändern, was anders ist – ein ausgetauschtes Symbol würde unter der Maus kurz zucken
  function fit(a, b) {
    if (a.isEqualNode(b)) return;
    if (a.nodeName !== b.nodeName || a.childNodes.length !== b.childNodes.length) { a.replaceWith(b); return; }
    if (a.nodeType !== 1) { a.nodeValue = b.nodeValue; return; }
    a.getAttributeNames().forEach(function (n) { if (!b.hasAttribute(n)) a.removeAttribute(n); });
    b.getAttributeNames().forEach(function (n) { if (a.getAttribute(n) !== b.getAttribute(n)) a.setAttribute(n, b.getAttribute(n)); });
    var kids = [].slice.call(b.childNodes);
    [].slice.call(a.childNodes).forEach(function (k, i) { fit(k, kids[i]); });
  }
  function show(doc) {
    var link = document.activeElement, fresh = [];
    function key(a) { return a.getAttribute("href") + " " + a.textContent; }
    doc.querySelectorAll("script").forEach(function (s) {
      var src = s.getAttribute("src");
      if (src && !scripts[src]) { scripts[src] = true; fresh.push(src); }
      s.remove();
    });
    document.title = doc.title;
    document.body.classList.remove("has-intro");
    [".menubar", ".dock", ".shell"].forEach(function (k) {
      var a = document.querySelector("body > " + k), b = doc.querySelector("body > " + k);
      if (!a || !b) return;
      if (k === ".shell") a.replaceWith(b); else fit(a, b);
    });
    fresh.forEach(function (src) {
      var s = document.createElement("script");
      s.src = src;
      document.head.appendChild(s);
    });
    if (link && link.matches("a[href]") && !link.isConnected) {   // mit der Tastatur auf demselben Knopf bleiben
      var same = [].filter.call(document.querySelectorAll("a[href]"), function (a) { return key(a) === key(link); })[0];
      if (same) same.focus({ preventScroll: true });
    }
    document.dispatchEvent(new Event("ew:page"));   // die anderen Skripte richten die neue Seite ein
  }
  function start() {   // neuer Auftrag, ein älterer zählt nicht mehr
    clearTimeout(timer);
    if (job) job.abort();
    return (job = new AbortController());
  }
  // to: Stelle auf der neuen Seite – eine Zahl, "goal" (die #Stelle, sonst oben) oder nichts (stehen bleiben)
  function visit(url, push, to) {
    var me = start(), doc;
    fetch(url.href.split("#")[0], { credentials: "same-origin", cache: "no-store", signal: me.signal })
      .then(function (r) {
        if (!r.ok || !PAGES.test(new URL(r.url).pathname)) throw r.status;
        if (r.redirected) url = new URL(r.url);
        return r.text();
      })
      .then(function (html) {
        doc = new DOMParser().parseFromString(html, "text/html");
        var second = doc.querySelector(".wallbox");   // mit einem Video darin behält Chrome sonst jede geholte Seite im Speicher
        if (second) second.remove();
        if (look(doc) !== look(document)) throw "look";
        return css(doc);
      })
      .then(function (old) {
        if (me !== job) return;
        if (push) {
          note();
          history.scrollRestoration = "manual";   // macht popstate unten, sonst springt noch die alte Seite
          history.pushState(null, "", url.href);
        }
        shown = url.pathname + url.search;
        old.forEach(function (l) { l.remove(); });
        show(doc);
        var goal = to === "goal" && url.hash && document.getElementById(decodeURIComponent(url.hash.slice(1)));
        if (goal) goal.scrollIntoView();
        else if (to != null) window.scrollTo(0, +to || 0);
        done();
      })
      .catch(function () { if (me === job) load(url); });
  }
  // Steht im Formular, in dem man gerade ist, schon etwas Eingetipptes?
  function typing() {
    var f = document.activeElement && document.activeElement.form;
    return !!f && [].some.call(f.elements, function (e) {
      return /^(text|search|email|password|number|url|tel|textarea)$/.test(e.type) && e.value !== e.defaultValue;
    });
  }
  function done() {
    job = null;
    wait(false);
    // Läuft gerade ein Abruf, erneuert sich die Seite alle 4 Sekunden, bis er fertig ist – aber nicht mitten beim Eintippen
    clearTimeout(timer);
    if (document.querySelector(".flash.busy")) {
      timer = setTimeout(function () {
        if (typing()) done(); else if (playing()) visit(new URL(location.href)); else location.reload();
      }, 4000);
    }
  }

  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !playing()) return;
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.hasAttribute("target") || a.hasAttribute("download")) return;
    var url = new URL(a.getAttribute("href"), location.href);
    if (url.origin !== location.origin || !PAGES.test(url.pathname)) return;
    if (url.hash && url.pathname + url.search === shown) return;   // nur eine Stelle auf dieser Seite
    e.preventDefault();
    wait(true);
    // Knöpfe auf derselben Seite (Zeitraum, Ansicht): an Ort und Stelle bleiben – sonst oben anfangen
    visit(url, url.href !== location.href, url.search && url.pathname === location.pathname ? null : "goal");
  });

  document.addEventListener("submit", function (e) {
    var f = e.target, b = e.submitter, to = (b && b.getAttribute("formaction")) || f.getAttribute("action") || "";
    if (e.defaultPrevented || !("submitter" in e) || !playing() || !FORMS.test(to) || NORMAL.test(to)) return;
    e.preventDefault();
    if (f.dataset.sent) return;   // Doppelklick
    f.dataset.sent = "1";
    var data = new URLSearchParams(new FormData(f)), me = start();
    if (b && b.name) data.append(b.name, b.value);
    wait(true);
    fetch(to, { method: "POST", body: data, credentials: "same-origin", headers: { "X-EW-Nav": "1" }, signal: me.signal })
      .then(function (r) {
        var goal = r.headers.get("X-EW-Location"), url = new URL(goal || r.url, location.href);
        if (me !== job) return;
        if (!r.ok || !goal && !r.redirected) throw r.status;
        if (url.origin === location.origin && PAGES.test(url.pathname)) visit(url, url.href !== location.href, "goal");
        else load(url);
      })
      .catch(function () { if (me === job) location.reload(); });
  });

  window.addEventListener("popstate", function (e) {
    if (location.pathname + location.search === shown) return;   // nur eine Stelle auf dieser Seite
    if (playing()) visit(new URL(location.href), false, e.state ? e.state.y : "goal");
    else location.reload();
  });
  window.addEventListener("scroll", function () {
    clearTimeout(noting);
    noting = setTimeout(function () { if (!job && playing()) note(); }, 250);
  }, { passive: true });

  window.addEventListener("pagehide", function () { clearTimeout(timer); job = null; history.scrollRestoration = "auto"; });
  window.addEventListener("pageshow", function (e) { if (e.persisted) done(); });

  done();
})();
