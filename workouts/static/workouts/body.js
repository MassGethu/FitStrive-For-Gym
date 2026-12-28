/*
  "Muscles trained" (M23): tap a muscle, on the body or in the list, to see which
  exercises trained it. Without JavaScript the list still shows every number.
*/
(function () {
  "use strict";
  var detail = document.getElementById("muscle-detail");
  if (!detail) return;
  var card = detail.closest(".muscles"), bodies = card.querySelector(".bodies");
  var hint = detail.textContent, buttons = card.querySelectorAll("button[data-muscle]"), picked = null;

  function pick(key) {
    picked = picked === key ? null : key; // a second tap lets go
    bodies.classList.toggle("bodies--picking", picked !== null);
    bodies.querySelectorAll(".m").forEach(function (part) {
      part.classList.toggle("m--picked", part.dataset.muscle === picked);
    });
    detail.textContent = picked ? "" : hint;
    buttons.forEach(function (button) {
      var on = button.dataset.muscle === picked;
      button.setAttribute("aria-pressed", String(on));
      if (!on) return;
      var name = document.createElement("strong");
      name.textContent = button.querySelector("span").textContent;
      detail.append(name, document.createElement("br"), button.dataset.detail);
    });
  }

  card.querySelectorAll("[data-muscle]").forEach(function (el) {
    el.addEventListener("click", function () { pick(el.dataset.muscle); });
  });
  bodies.classList.add("bodies--tap");
  detail.hidden = false;
})();
