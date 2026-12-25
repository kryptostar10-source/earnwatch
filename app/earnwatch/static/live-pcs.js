// EarnWatch: Live-Werte der Rechner jede Sekunde nachladen (nur eigene Daten, nur angemeldet).
(function () {
  "use strict";
  if (!window.fetch) return;
  var busy = false, fails = 0;
  function set(el, key, val) {
    var t = el.querySelectorAll('[data-k="' + key + '"]');
    for (var i = 0; i < t.length; i++) t[i].textContent = val;
  }
  function bar(el, key, pct) {
    var t = el.querySelectorAll('[data-k="' + key + '"]');
    for (var i = 0; i < t.length; i++) {
      t[i].className = "";                                   // feste Breiten-Klasse ablösen
      t[i].style.width = (pct == null ? 0 : Math.max(0, Math.min(100, pct))) + "%";
    }
  }
  function apply(list) {
    for (var i = 0; i < list.length; i++) {
      var pc = list[i];
      var els = document.querySelectorAll('[data-pc="' + pc.id + '"]');
      for (var j = 0; j < els.length; j++) {
        var el = els[j];
        el.classList.toggle("off", !pc.online);
        set(el, "cpu", pc.cpu == null ? "–" : Math.round(pc.cpu) + " %");
        set(el, "mem", pc.mem == null ? "–" : Math.round(pc.mem) + " %");
        set(el, "memtxt", pc.mem_txt);
        set(el, "down", pc.down);
        set(el, "up", pc.up);
        if (pc.watt !== undefined) set(el, "watt", pc.watt);
        if (pc.wpct !== undefined) bar(el, "wattbar", pc.wpct);
        bar(el, "cpubar", pc.cpu);
        bar(el, "membar", pc.mem);
      }
    }
  }
  function sum(list) {   // Strom-Widget: alle Rechner zusammen
    var t = document.querySelectorAll("[data-wsum]"), w = 0, on = 0, i;
    if (!t.length) return;
    list.forEach(function (pc) { if (pc.online) { on++; w += pc.w || 0; } });
    for (i = 0; i < t.length; i++) t[i].textContent = on ? (w < 10 ? w.toFixed(1).replace(".", ",") : Math.round(w)) + " W" : "–";
    t = document.querySelectorAll("[data-won]");
    for (i = 0; i < t.length; i++) t[i].textContent = on;
  }
  function show(sel, on) {
    var t = document.querySelector(sel);
    if (t) t.hidden = !on;
    return t;
  }
  function applyDetail(d) {
    if (!d.outdated && document.getElementById("update")) return location.reload();   // neues Mess-Programm läuft: Hinweis weg
    apply([d]);
    var st = document.querySelector('[data-k="status"]');
    if (st) { st.textContent = d.online ? "online" : "offline"; st.classList.toggle("ok", !!d.online); }
    // Strom: gemessen oder geschätzt, und wie sich die Watt aufteilen
    var measured = d.wmode !== "est", pill = document.querySelector('[data-k="wlabel"]');
    if (pill) { pill.textContent = d.wlabel; pill.classList.toggle("ok", measured); }
    set(document, "wkind", measured ? "gemessen" : "geschätzt");
    set(document, "wcpu", d.wcpu);
    set(document, "wtotal", d.wtotal);
    if (d.wgpu) set(document, "wgpu", d.wgpu);
    set(document, "wname", d.wmode === "meter" ? "davon Prozessor" : "Prozessor");
    show("[data-wparts]", measured && d.online && d.wcpu !== "–");
    show("[data-wgpu]", !!d.wgpu);
    show("[data-wrest]", d.wmode === "cpu");
    show("[data-whow]", !measured && d.online);
    // Verdienst-Apps: nur was gerade läuft
    var any = false;
    for (var i = 0; i < d.apps.length; i++) {
      var a = d.apps[i], row = document.querySelector('[data-app="' + a.k + '"]');
      if (!row) continue;
      row.hidden = !a.running;
      if (!a.running) continue;
      any = true;
      set(row, "cpu", a.cpu == null ? "–" : a.cpu.toFixed(1) + " %");
      set(row, "mem", a.mem);
      set(row, "io", a.io);
      bar(row, "cpubar", a.bar);
    }
    show("[data-apps]", any);
    var none = show("[data-noapps]", !any);
    if (none) none.textContent = d.online ? "Gerade läuft hier keine Verdienst-App. Sobald eine startet, erscheint sie von selbst." : "Der Rechner ist offline.";
  }
  function tick() {
    if (busy || document.hidden || !document.querySelector("[data-pc]")) return;
    busy = true;
    var detail = document.querySelector("[data-pcdetail]"), detailId = detail && detail.getAttribute("data-pcdetail");
    var url = detailId && /^[a-f0-9]{12}$/.test(detailId) ? "/api/pcs/" + detailId : "/api/pcs";
    fetch(url, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(function (d) { fails = 0; if (Array.isArray(d)) { apply(d); sum(d); } else applyDetail(d); })
      .catch(function () { fails++; })
      .then(function () { busy = false; });
  }
  setInterval(function () { if (fails < 30) tick(); }, 1000);
})();
