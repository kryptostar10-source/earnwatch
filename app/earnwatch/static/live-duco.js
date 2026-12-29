// EarnWatch: Duino-Coin jede Sekunde nachladen (nur eigene Daten, nur angemeldet).
// Der Server fragt Duino-Coin höchstens alle 5 s – mehr lässt der Duino-Server nicht zu.
// Hier laufen die Zahlen im Banner auf der Übersicht mit. Die eigene Seite zeichnet duco-live.js, es bekommt jede
// Antwort über das Ereignis „duco“.
(function () {
  "use strict";
  if (!window.fetch) return;
  var boxes = [], busy = false, fails = 0;
  function set(key, val) {
    for (var b = 0; b < boxes.length; b++) {
      var t = boxes[b].querySelectorAll('[data-d="' + key + '"]');
      for (var i = 0; i < t.length; i++) {
        if (t[i].textContent === String(val)) continue;
        t[i].textContent = val;
        t[i].classList.remove("duconeu"); void t[i].offsetWidth; t[i].classList.add("duconeu");   // kurz aufleuchten
      }
    }
  }
  function apply(d) {
    set("today", d.today); set("total", d.total); set("hr", d.hr); set("miner", d.miner);
    document.dispatchEvent(new CustomEvent("duco", { detail: d }));
  }
  function tick() {
    boxes = document.querySelectorAll("[data-duco]");
    if (busy || document.hidden || !boxes.length) return;
    busy = true;
    fetch("/api/duco", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(function (d) { fails = 0; document.documentElement.classList.remove("duco-off"); apply(d); })
      .catch(function () { if (++fails > 3) document.documentElement.classList.add("duco-off"); })
      .then(function () { busy = false; });
  }
  setInterval(tick, 1000);
  tick();
})();
