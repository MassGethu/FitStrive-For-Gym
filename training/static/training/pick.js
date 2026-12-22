/*
  The member's exercise picker (PRD M10): search and a count.

  Every exercise is already on the page as a checkbox, so searching only hides
  rows. That keeps ticks from being lost, which a search that reloads the page
  would do. Without JavaScript the search box stays hidden and the form works.
*/
(function () {
  const form = document.getElementById("pick");
  if (!form) return;
  const box = form.querySelector("[data-search]");
  const input = box.querySelector("input");
  const more = form.querySelector("[data-more]");
  const none = form.querySelector("[data-none]");
  const missing = form.querySelector("[data-missing]");
  const newName = form.querySelector("[name='new-name']");
  const count = form.querySelector("[data-count]");
  let moreWasOpen = false;
  let searching = false;

  box.hidden = false;

  function search() {
    const words = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (more) {
      // Matches may be in the closed part: open it while searching, then put it back.
      if (words.length && !searching) moreWasOpen = more.open;
      more.open = words.length ? true : searching ? moreWasOpen : more.open;
    }
    searching = words.length > 0;
    let shown = 0;
    form.querySelectorAll("[data-group]").forEach((group) => {
      let inGroup = 0;
      group.querySelectorAll("[data-name]").forEach((row) => {
        const hit = words.every((w) => row.dataset.name.includes(w));
        row.hidden = !hit;
        if (hit) inGroup += 1;
      });
      group.hidden = inGroup === 0;
      shown += inGroup;
    });
    if (more) more.hidden = searching && !more.querySelector("[data-group]:not([hidden])");
    none.hidden = shown > 0;
  }

  function tally() {
    const n = form.querySelectorAll("[name='exercise']:checked:not(:disabled)").length;
    count.textContent = n ? n + " ticked" : "";
  }

  input.addEventListener("input", search);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault(); // "Search" on the phone keyboard closes it; it doesn't submit the form
      input.blur();
    }
  });
  missing.addEventListener("toggle", () => {
    // Opening: what they searched for is most likely the name to add.
    // Closing means "never mind", so don't add an exercise nobody can see.
    newName.value = missing.open ? newName.value || input.value.trim() : "";
  });
  form.addEventListener("change", tally);
  tally();
})();
