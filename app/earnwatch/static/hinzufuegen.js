// EarnWatch: Seite „Plattform hinzufügen“ – Gruppen, Suche und Häkchen ohne Neuladen.
// Ohne dieses Skript geht alles auch: Gruppen und Suche sind normale Links und Formulare, jedes Häkchen ist ein Knopf.
(function () {
  "use strict";
  var toastTimer = 0, menuTimer = 0;

  function start() {
    var list = document.querySelector(".addlist");
    if (!list || list.dataset.ready) return;
    list.dataset.ready = "1";
    var box = document.getElementById("addq"), form = box.form, groups = document.querySelector(".addgroups"),
      none = document.querySelector(".addnone"), toast = document.querySelector(".addtoast"),
      cards = [].slice.call(list.children), current = groups.querySelector("[aria-current]");
    var group = current ? current.dataset.g : groups.querySelector("a").dataset.g;

    function filter() {
      var words = box.value.toLowerCase().split(/\s+/).filter(Boolean), found = 0;
      cards.forEach(function (c) {
        var ok = words.length ? words.every(function (w) { return c.dataset.s.indexOf(w) >= 0; }) : c.dataset.g === group;
        c.hidden = !ok;
        if (ok) found++;
      });
      none.hidden = found > 0;
      groups.querySelectorAll("a").forEach(function (a) {   // eine Suche geht durch alle Gruppen
        if (!words.length && a.dataset.g === group) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
      });
      history.replaceState(history.state, "", "/hinzufuegen" + (words.length ? "?q=" + encodeURIComponent(box.value.trim()) : "?g=" + group));
    }
    box.addEventListener("input", filter);
    form.addEventListener("submit", function (e) { e.preventDefault(); box.blur(); });
    groups.addEventListener("click", function (e) {
      var a = e.target.closest("a");
      if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      group = a.dataset.g;
      box.value = "";
      filter();
    });

    function show(card, on) {
      card.classList.toggle("on", on);
      card.querySelector(".tick").setAttribute("aria-checked", on ? "true" : "false");
      card.querySelector("[name=on]").value = on ? "0" : "1";
      groups.querySelectorAll("a").forEach(function (a) {
        a.querySelector("[data-on]").textContent = cards.filter(function (c) { return c.dataset.g === a.dataset.g && c.classList.contains("on"); }).length;
      });
      document.querySelectorAll("[data-shown]").forEach(function (n) { n.textContent = list.querySelectorAll(".addcard.on").length; });
    }
    function say(text, card, bad) {
      clearTimeout(toastTimer);
      toast.textContent = text;
      toast.classList.toggle("bad", !!bad);
      if (card && card.classList.contains("on")) {
        var a = document.createElement("a");
        a.href = card.querySelector(".addopen").getAttribute("href");
        a.textContent = "Seite öffnen";
        toast.appendChild(a);
      }
      toast.hidden = false;
      toastTimer = setTimeout(function () { toast.hidden = true; }, 6000);
    }
    list.addEventListener("submit", function (e) {
      var f = e.target, card = f.closest(".addcard"), on = !card.classList.contains("on"), body = new URLSearchParams(new FormData(f));
      e.preventDefault();
      if (f.dataset.sent) return;   // Doppelklick
      f.dataset.sent = "1";
      show(card, on);
      fetch(f.getAttribute("action"), { method: "POST", body: body, credentials: "same-origin", headers: { "X-EW-Add": "1" } })
        .then(function (r) {
          if (!r.ok || r.redirected || !/json/.test(r.headers.get("content-type") || "")) throw r.status;
          return r.json();
        })
        .then(function (d) { say(d.msg, card); menus(); })
        .catch(function () {
          show(card, !on);
          say("Das hat nicht geklappt. Lade die Seite neu und versuch es noch einmal.", null, true);
        })
        .then(function () { delete f.dataset.sent; });
    });
  }

  // Dock und Seitenleiste kennen die neue Plattform sofort: aus der frisch geholten Seite übernehmen
  function menus() {
    clearTimeout(menuTimer);
    menuTimer = setTimeout(function () {
      fetch("/hinzufuegen", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.ok ? r.text() : ""; }).then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        ["body > .dock", ".side .addbox", ".side .nav", ".mb-menu"].forEach(function (k) {
          var a = document.querySelector(k), b = doc.querySelector(k);
          if (a && b && a.innerHTML !== b.innerHTML) a.replaceWith(b);
        });
        document.dispatchEvent(new Event("ew:menu"));
      }).catch(function () {});
    }, 500);
  }

  start();
  document.addEventListener("ew:page", start);   // neue Seite, siehe nav.js
})();
