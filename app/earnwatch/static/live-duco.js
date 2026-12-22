// EarnWatch: Duino-Coin-Shares jede Sekunde nachladen (nur eigene Daten, nur angemeldet).
// Der Server fragt Duino-Coin höchstens alle 5 s – mehr lässt der Duino-Server nicht zu.
(function () {
  "use strict";
  if (!window.fetch) return;
  var boxes = [], busy = false, fails = 0;
  function each(key, fn) {
    for (var b = 0; b < boxes.length; b++) {
      var t = boxes[b].querySelectorAll('[data-d="' + key + '"]');
      for (var i = 0; i < t.length; i++) fn(t[i]);
    }
  }
  function set(key, val) {
    each(key, function (el) {
      if (el.textContent !== String(val)) {
        el.textContent = val;
        el.classList.remove("tick"); void el.offsetWidth; el.classList.add("tick");   // kurz aufleuchten
      }
    });
  }
  function td(text, cls) {
    var c = document.createElement("td");
    if (cls) c.className = cls;
    c.textContent = text;
    return c;
  }
  function rigs(list) {
    each("rigs", function (tb) {
      var rows = document.createDocumentFragment();
      for (var i = 0; i < list.length; i++) {
        var r = list[i], tr = document.createElement("tr"), n = td(r.name);
        if (r.threads > 1) {
          var s = document.createElement("span");
          s.className = "muted small";
          s.textContent = " · " + r.threads + " Threads";
          n.appendChild(s);
        }
        var c = document.createElement("span");
        c.className = "conn";
        c.textContent = r.acc + " seit Verbindung";
        n.appendChild(c);
        tr.appendChild(n);
        tr.appendChild(td(r.hr, "mono"));
        tr.appendChild(td(r.today, "mono"));
        var t = td("", "mono"), bt = document.createElement("b");
        bt.textContent = r.total;
        t.appendChild(bt);
        tr.appendChild(t);
        tr.appendChild(td(r.rej, "mono " + (r.bad ? "bad" : "muted")));
        rows.appendChild(tr);
      }
      tb.replaceChildren ? tb.replaceChildren(rows) : (tb.textContent = "", tb.appendChild(rows));
    });
  }
  function apply(d) {
    set("today", d.today); set("week", d.week); set("total", d.total);
    set("hr", d.hr); set("acc", d.acc); set("rtoday", d.rtoday); set("rtotal", d.rtotal); set("rej", d.rej); set("miner", d.miner);
    each("rej", function (el) { el.classList.toggle("bad", !!d.rej_bad); el.classList.toggle("muted", !d.rej_bad); });
    each("ratepill", function (el) {
      el.hidden = d.rate == null;
      el.classList.toggle("ok", !!d.rate_ok); el.classList.toggle("err", !d.rate_ok);
    });
    if (d.rate != null) set("rate", d.rate);
    if (d.rigs && d.rigs.length) rigs(d.rigs);
  }
  function tick() {
    boxes = document.querySelectorAll("[data-duco]");
    if (busy || document.hidden || !boxes.length) return;
    busy = true;
    fetch("/api/duco", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(function (d) { fails = 0; apply(d); document.documentElement.classList.remove("duco-off"); })
      .catch(function () { if (++fails > 3) document.documentElement.classList.add("duco-off"); })
      .then(function () { busy = false; });
  }
  setInterval(tick, 1000);
  tick();
})();
