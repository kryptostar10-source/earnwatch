// Einrichtungsseite der Desktop-App: Adresse prüfen, speichern, EarnWatch öffnen.
(function () {
  "use strict";
  var T = window.__TAURI__ && window.__TAURI__.core;
  var f = document.getElementById("f"), inp = document.getElementById("url"), msg = document.getElementById("msg");
  var go = document.getElementById("go"), cancel = document.getElementById("cancel");
  var change = /[?&]change=1/.test(location.search);
  var current = null;

  function show(text, info) {
    msg.textContent = text;
    msg.className = info ? "msg info" : "msg";
    msg.hidden = !text;
  }
  function normalize(v) {
    v = v.trim();
    if (v && v.indexOf("://") < 0) v = "http://" + v;
    return v;
  }
  // Ist unter der Adresse überhaupt etwas erreichbar? (Antwort selbst ist für uns nicht lesbar – muss sie auch nicht.)
  function reachable(url) {
    var ctl = new AbortController();
    var t = setTimeout(function () { ctl.abort(); }, 6000);
    return fetch(url, { mode: "no-cors", cache: "no-store", signal: ctl.signal })
      .then(function () { return true; }, function () { return false; })
      .then(function (ok) { clearTimeout(t); return ok; });
  }

  if (T) {
    T.invoke("get_server").then(function (s) {
      current = s || null;
      if (current) inp.value = current;
      if (change && current) cancel.hidden = false;
    });
  }
  cancel.addEventListener("click", function () { if (current) location.href = current; });

  f.addEventListener("submit", function (e) {
    e.preventDefault();
    var url = normalize(inp.value);
    if (!url) { show("Bitte eine Adresse eingeben."); return; }
    if (!/^https?:\/\/[^\/\s]+/i.test(url)) { show("Die Adresse muss mit http:// oder https:// beginnen."); return; }
    go.disabled = true; go.textContent = "Verbinde …"; show("");
    reachable(url).then(function (ok) {
      if (!ok) {
        go.disabled = false; go.textContent = "Verbinden";
        show("Unter dieser Adresse antwortet nichts. Stimmt die Adresse, läuft EarnWatch, und bist du im selben Netz bzw. in Tailscale angemeldet?");
        return;
      }
      if (!T) { show("Diese Seite läuft nur in der EarnWatch-App."); go.disabled = false; go.textContent = "Verbinden"; return; }
      show("Verbunden – EarnWatch wird geöffnet …", true);
      T.invoke("set_server", { url: url }).catch(function (err) {
        go.disabled = false; go.textContent = "Verbinden";
        show(String(err || "Unbekannter Fehler"));
      });
    });
  });
  inp.focus();
})();
