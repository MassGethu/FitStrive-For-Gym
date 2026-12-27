/*
  The trainer's reaction (PRD T10), sent without leaving the page. Without this
  file the buttons still work: they're an ordinary form.
*/
(function () {
  "use strict";
  var form = document.querySelector("[data-react]");
  if (!form || !window.fetch) return;
  var buttons = Array.from(form.querySelectorAll("button"));
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  var sending = Promise.resolve(); // one at a time, so quick taps arrive in order

  form.addEventListener("submit", function (event) {
    var tapped = event.submitter;
    if (!tapped) return; // an older browser: send the form the ordinary way
    event.preventDefault();
    var kind = tapped.value, data = new FormData(form);
    data.set("kind", kind);

    buttons.forEach(function (b) {
      var on = b.dataset.kind === kind;
      b.setAttribute("aria-pressed", on);
      b.value = on ? "" : b.dataset.kind; // what the next tap should ask for
    });
    if (kind && !calm.matches && tapped.animate) {
      tapped.firstElementChild.animate([
        { transform: "none" }, { transform: "scale(.82)", offset: 0.18 }, { transform: "scale(1.35) rotate(-10deg)", offset: 0.5 },
        { transform: "rotate(5deg)", offset: 0.78 }, { transform: "none" },
      ], { duration: 460, easing: "ease-out" });
    }

    sending = sending.then(function () {
      return fetch(form.action, { method: "POST", body: data, credentials: "same-origin", headers: { Accept: "application/json" } });
    }).then(function (response) {
      // Logged out sends us to the login page, which answers 200, so check for that too.
      if (!response.ok || response.redirected) throw new Error("not saved");
    }).catch(function () {
      // Not saved: show what the server has, rather than a reaction the member won't get.
      alert("Couldn't save the reaction. Check your connection and try again.");
      window.location.reload();
    });
  });
})();
