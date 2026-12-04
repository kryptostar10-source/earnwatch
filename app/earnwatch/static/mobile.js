// EarnWatch: kleine Hilfen fürs Handy (nur eigene Datei, kein Inline-Skript).
// Einstellungen: Plattform-Karten zugeklappt – Tippen auf den Kopf klappt auf.
(function () {
  "use strict";
  if (!window.matchMedia || !window.matchMedia("(max-width:760px)").matches) return;
  var cards = document.querySelectorAll("section.setcard[id] > header");
  var open = (location.hash || "").slice(1);
  for (var i = 0; i < cards.length; i++) {
    var head = cards[i], card = head.parentNode;
    if (!card.querySelector("form")) continue;
    var fold = card.id !== open && !card.querySelector(".flash");
    card.classList.add("foldable");
    card.classList.toggle("folded", fold);
    head.setAttribute("role", "button");
    head.setAttribute("tabindex", "0");
    head.setAttribute("aria-expanded", fold ? "false" : "true");
    var toggle = (function (c, h) {
      return function (e) {
        if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
        if (e.target.closest("a,button,input")) return;
        e.preventDefault();
        var f = c.classList.toggle("folded");
        h.setAttribute("aria-expanded", f ? "false" : "true");
      };
    })(card, head);
    head.addEventListener("click", toggle);
    head.addEventListener("keydown", toggle);
  }
})();
