/*
  FitStrive logging screen (PRD M2-M4). Plain JavaScript, no libraries.

  The whole in-progress workout lives in one localStorage entry, written
  after every change (M3). Closing the browser and coming back resumes it.
  Nothing goes to the server until Finish; then the workout is sent once.
  If that fails, it stays on the phone, marked finished, and is retried
  until it gets through. Only then is the local copy removed.

  The page runs in one of two modes, from the page config's `mode`:
  - "today":   only shows a "Resume / not yet synced" banner if needed.
  - "workout": the logging screen itself.
*/
(function () {
  "use strict";

  var AUTO_CLOSE_MS = 12 * 60 * 60 * 1000; // M4: 12 hours
  var RETRY_DELAYS = [5000, 15000, 30000, 60000]; // then every minute

  var configEl = document.getElementById("log-config");
  if (!configEl) return;
  var config = JSON.parse(configEl.textContent);
  var mode = config.mode;

  // --- Storage -------------------------------------------------------------------------

  function load() {
    try {
      return JSON.parse(localStorage.getItem(config.storageKey));
    } catch (e) {
      return null;
    }
  }

  function save(state) {
    state.updatedAt = new Date().toISOString();
    localStorage.setItem(config.storageKey, JSON.stringify(state));
  }

  function clear() {
    localStorage.removeItem(config.storageKey);
  }

  function newId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    // Older phones: a random v4 UUID by hand.
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  // M4: a workout left open for 12 hours is closed, keeping what was logged.
  // Its end time is the last change, not "now", so it doesn't look 12 hours long.
  // A missed day being filled in (M19) is long over already, so it just waits.
  function autoCloseIfStale(state) {
    if (state && !state.past && !state.finishedAt && Date.now() - Date.parse(state.startedAt) > AUTO_CLOSE_MS) {
      state.finishedAt = state.updatedAt || state.startedAt;
      state.autoClosed = true;
      localStorage.setItem(config.storageKey, JSON.stringify(state));
    }
    return state;
  }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === "text") node.textContent = attrs[key];
      else if (key === "className") node.className = attrs[key];
      else node.setAttribute(key, attrs[key]);
    });
    (children || []).forEach(function (child) {
      if (child) node.appendChild(child);
    });
    return node;
  }

  function timeOf(iso) {
    return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  // --- Today screen: just the banner --------------------------------------------------------

  if (mode === "today") {
    var state = autoCloseIfStale(load());
    var banner = document.getElementById("resume");
    if (!state || !banner) return;
    banner.hidden = false;
    banner.querySelector("[data-title]").textContent = state.title;
    banner.querySelector("[data-detail]").textContent = state.finishedAt
      ? "Saved on this phone, not yet synced."
      : state.past ? "For " + state.past.label + ". Pick up where you left off."
      : "Started at " + timeOf(state.startedAt) + ". Pick up where you left off.";
    banner.querySelector("[data-action]").textContent = state.finishedAt ? "Sync now" : "Resume workout";
    var discard = banner.querySelector("[data-discard]");
    discard.hidden = !!state.finishedAt; // never throw away a finished, unsynced workout here
    discard.addEventListener("click", function () {
      if (confirm("Discard this workout? Sets logged in it will be lost.")) {
        clear();
        banner.hidden = true;
        document.getElementById("start-options").hidden = false;
      }
    });
    // While a workout is open, starting another would replace it; hide those buttons.
    document.getElementById("start-options").hidden = true;
    return;
  }

  // --- Logging screen ---------------------------------------------------------------------------

  var root = document.getElementById("log");
  var statusEl = document.getElementById("log-status");
  var finishBtn = document.getElementById("finish");
  var retryTimer = null;
  var retryCount = 0;
  // One drawing per exercise, kept while the cards are redrawn, so a plate
  // only slides when the weight really changes.
  var bars = new WeakMap();

  var state = autoCloseIfStale(load());
  if (!state) {
    var now = new Date().toISOString();
    state = {
      clientId: newId(),
      programDayId: config.day ? config.day.id : null,
      title: config.day ? config.day.name : "Workout",
      startedAt: config.past ? config.past.startedAt : now,
      past: config.past, // M19: the day being filled in, or null for a workout happening now
      updatedAt: now,
      finishedAt: null,
      autoClosed: false,
      exercises: config.exercises,
      light: config.light, // M16: the lighter version of the day
      warmUp: config.warmUp,
    };
    save(state);
  } else if (!state.finishedAt && (config.day || config.past) &&
      (state.programDayId !== (config.day ? config.day.id : null) || dateOf(state.past) !== dateOf(config.past))) {
    showStatus("You already had “" + state.title + "” open, so it's back. Finish or discard it to start another.");
  }

  document.getElementById("log-title").textContent = state.title;
  if (state.past) {
    var pastEl = document.getElementById("log-past");
    pastEl.textContent = state.past.label;
    pastEl.hidden = false;
  }

  function dateOf(past) { return past ? past.label : ""; }

  function showStatus(text, kind) {
    statusEl.textContent = text;
    statusEl.className = "log-status" + (kind ? " log-status--" + kind : "");
  }

  function changed() {
    save(state);
    showStatus("Saved on this phone");
  }

  // Numbers typed by hand: keep what parses, ignore the rest.
  function parseReps(value) {
    var n = parseInt(value, 10);
    return isNaN(n) || n < 0 ? 0 : Math.min(n, 1000);
  }
  function parseWeight(value) {
    if (String(value).trim() === "") return null;
    var n = parseFloat(String(value).replace(",", "."));
    return isNaN(n) || n < 0 ? null : Math.min(Math.round(n * 100) / 100, 1000);
  }

  // What a set is called. Ordinary sets are numbered; a drop set (M20) belongs to
  // the one before it, so it has no number of its own.
  function nameOf(exercise, set) {
    var no = 0;
    exercise.sets.slice(0, exercise.sets.indexOf(set) + 1).forEach(function (s) { if (!s.drop) no += 1; });
    return set.drop
      ? { mark: "Drop", short: "Drop set after set " + no, long: exercise.name + " drop set after set " + no }
      : { mark: String(no), short: "Set " + no, long: exercise.name + " set " + no };
  }

  // Reads the names again, because sets above this one may have come or gone.
  function nameRow(row, exercise, set) {
    var name = nameOf(exercise, set), nums = row.querySelectorAll(".num");
    row.classList.toggle("set--drop", !!set.drop);
    row.querySelector(".set__no").textContent = name.mark;
    nums[0].setAttribute("aria-label", name.long + " reps");
    nums[1].setAttribute("aria-label", name.long + " kg");
    row.querySelector(".done").setAttribute("aria-label", name.short + (set.done ? " done" : " not done"));
    row.querySelector(".remove").setAttribute("aria-label", "Remove " + name.short.toLowerCase());
  }

  function setRow(exercise, set) {
    var reps = el("input", {
      type: "text", inputmode: "numeric", className: "num", value: String(set.reps),
    });
    var weight = el("input", {
      type: "text", inputmode: "decimal", className: "num", value: set.weight == null ? "" : String(set.weight),
      placeholder: "—",
    });
    var done = el("button", {
      type: "button", className: "done" + (set.done ? " done--on" : ""),
      "aria-pressed": set.done ? "true" : "false",
      text: "✓",
    });
    var remove = el("button", { type: "button", className: "remove", text: "×" });

    // Select the whole number on tap, so typing replaces it.
    [reps, weight].forEach(function (input) {
      input.addEventListener("focus", function () { input.select(); });
    });
    reps.addEventListener("input", function () { set.reps = parseReps(reps.value); changed(); });
    weight.addEventListener("input", function () { set.weight = parseWeight(weight.value); changed(); drawBar(exercise); });
    done.addEventListener("click", function () {
      // M2: one tap marks the set done (and a second tap undoes it).
      if (weight.settle) weight.settle(); // the number may still be climbing (M17)
      set.done = !set.done;
      if (set.done) {
        // Make sure what's saved is what's shown, even if a field was half-typed.
        set.reps = parseReps(reps.value);
        set.weight = parseWeight(weight.value);
        reps.value = String(set.reps);
        weight.value = set.weight == null ? "" : String(set.weight);
      }
      changed();
      // Only this row changes. Redrawing every card here would make the most
      // common tap the slowest, and cut its animation short.
      done.classList.toggle("done--on", set.done);
      done.classList.toggle("done--pop", set.done);
      done.setAttribute("aria-pressed", set.done ? "true" : "false");
      done.closest(".set").classList.toggle("set--done", set.done);
      if (set.done && allDone(exercise)) FitBar.sparks(done, 9, 60);
      setsChanged(exercise, done.closest(".log-card"));
    });
    remove.addEventListener("click", function () {
      var at = exercise.sets.indexOf(set), row = remove.closest(".set"), card = row.closest(".log-card");
      if (at === -1) return; // tapped twice
      exercise.sets.splice(at, 1);
      if (exercise.suggest && exercise.suggest.before) exercise.suggest.before.splice(at, 1); // so Undo still lines up
      if (exercise.sets.length) exercise.sets[0].drop = false; // nothing left above it to drop from
      changed();
      foldAway(row);
      setsChanged(exercise, card);
    });

    var row = el("li", { className: "set" + (set.done ? " set--done" : "") }, [
      el("span", { className: "set__no" }),
      el("label", { className: "set__field" }, [reps, el("span", { text: "reps" })]),
      el("label", { className: "set__field" }, [weight, el("span", { text: "kg" })]),
      done,
      remove,
    ]);
    nameRow(row, exercise, set);
    return row;
  }

  // M20: about 20% lighter, on real plates. The same rule as coaching.drop_weight.
  function dropWeight(kg, bar) {
    if (!kg) return kg;
    var less = Math.floor(kg * 0.8 / 2.5) * 2.5 || kg;
    return bar && kg >= 20 ? Math.max(less, 20) : less;
  }

  // Put a new set in at `at`, and open its row.
  function insertSet(exercise, set, at, card) {
    var rows = card.querySelectorAll(".set:not([inert])"), row;
    exercise.sets.splice(at, 0, set);
    if (exercise.suggest && exercise.suggest.before) exercise.suggest.before.splice(at, 0, set.weight); // as in remove
    changed();
    row = setRow(exercise, set);
    card.querySelector(".sets").insertBefore(row, rows[at] || null);
    unfold(row);
    setsChanged(exercise, card);
  }

  // After a set is ticked, added or removed: everything on the card that depends on it.
  function setsChanged(exercise, card) {
    var place = 0;
    card.querySelectorAll(".set:not([inert])").forEach(function (row) {
      nameRow(row, exercise, exercise.sets[place]);
      place += 1;
    });
    card.querySelector(".log-card__done").hidden = !allDone(exercise);
    drawBar(exercise);
    showProgress();
  }

  // Sets open and close instead of jumping. The workout is already saved by now;
  // this is only the drawing catching up, so it never holds up the next tap.
  // Height is slower to animate than transform, but it's a few rows, once in a while.
  var CLOSED = { height: 0, marginTop: "-0.5rem", opacity: 0 }; // -0.5rem: the gap between rows (.sets)

  function unfold(row) {
    var opening = FitBar.move(row, [
      Object.assign({ transform: "translateY(-10px)" }, CLOSED),
      { height: row.offsetHeight + "px", marginTop: 0, opacity: 1, transform: "none" },
    ], { duration: 260, easing: "cubic-bezier(.16,1,.3,1)" });
    if (!opening) return;
    row.style.overflow = "hidden";
    opening.onfinish = function () { row.style.overflow = ""; };
  }

  function foldAway(row) {
    row.inert = true; // no more taps, and setsChanged no longer counts it
    var now = getComputedStyle(row), from = { height: now.height, marginTop: now.marginTop, opacity: now.opacity, transform: "none" };
    if (row.getAnimations) row.getAnimations().forEach(function (a) { a.cancel(); }); // it may still be opening
    row.style.overflow = "hidden";
    var closing = FitBar.move(row, [
      from,
      { opacity: 0, transform: "translateX(-28px)", offset: 0.5 },
      Object.assign({ transform: "translateX(-28px)" }, CLOSED),
    ], { duration: 240, easing: "ease-out", fill: "forwards" });
    if (!closing) { row.remove(); return; }
    closing.onfinish = function () { row.remove(); };
  }

  function allDone(exercise) {
    return exercise.sets.length > 0 && exercise.sets.every(function (s) { return s.done; });
  }

  // M18: the plates for the next set, or for the last one when all are done.
  function drawBar(exercise) {
    if (!exercise.bar) return null;
    var next = exercise.sets.find(function (s) { return !s.done; }) || exercise.sets[exercise.sets.length - 1];
    var kg = next ? next.weight : null; // every set can be removed
    var svg = bars.get(exercise);
    if (!svg) {
      svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "barbell");
      svg.setAttribute("viewBox", "0 0 340 92");
      svg.setAttribute("aria-hidden", "true");
      bars.set(exercise, svg);
    }
    svg.toggleAttribute("hidden", !FitBar.drawable(kg));
    if (FitBar.drawable(kg)) FitBar.load(svg, kg);
    return svg;
  }

  // M17: "Try 42.5 kg today". One tap changes the sets not done yet, another puts them back.
  function suggestion(exercise) {
    var offer = exercise.suggest;
    if (!offer || state.finishedAt) return null;
    var use = el("button", { type: "button", className: "link-button", text: offer.used ? "Undo" : "Use it",
      "aria-label": (offer.used ? "Undo " : "Use ") + offer.weight + " kg for " + exercise.name });
    use.addEventListener("click", function () {
      var from = exercise.sets.map(function (s) { return s.weight; });
      if (!offer.used) offer.before = from; // kept with the workout, so Undo works after a reload
      exercise.sets.forEach(function (s, i) {
        if (s.done || s.drop) return; // a drop set is lighter on purpose
        // Undo: a set added since then goes back to what the last one had.
        if (offer.used) s.weight = offer.before.length ? offer.before[Math.min(i, offer.before.length - 1)] : s.weight;
        else s.weight = offer.weight;
      });
      offer.used = !offer.used;
      changed();
      render();
      var card = root.children[state.exercises.indexOf(exercise)];
      card.querySelector(".nudge").classList.add("pulse");
      card.querySelector(".nudge button").focus({ preventScroll: true });
      card.querySelectorAll(".set").forEach(function (row, i) {
        var input = row.querySelectorAll(".num")[1], set = exercise.sets[i];
        if (set.done || set.drop || from[i] == null || set.weight == null) return;
        // The number shown climbs; what's saved is already right. Typing in the box stops it.
        var stop = FitBar.count(from[i], set.weight, function (kg) { input.value = String(kg); });
        input.settle = function () {
          stop();
          input.value = set.weight == null ? "" : String(set.weight);
          input.settle = null;
        };
        input.addEventListener("focus", function () { if (input.settle) { input.settle(); input.select(); } }, { once: true });
        input.addEventListener("input", function () { stop(); input.settle = null; }, { once: true });
      });
    });
    return el("div", { className: "nudge" }, [
      // The reason stays when it's in use: on a strong day it's filled in from the start.
      el("p", {}, [
        el("strong", { text: offer.used ? "Using " + offer.weight + " kg" : "Try " + offer.weight + " kg today" }),
        el("br"), el("span", { className: "small", text: offer.why }),
      ]),
      use,
    ]);
  }

  function exerciseCard(exercise, position) {
    var target = exercise.target
      ? "Target " + exercise.target.sets + " × " + exercise.target.reps +
        (exercise.target.weight != null ? " · " + exercise.target.weight + " kg" : "")
      : "";
    var addSet = el("button", { type: "button", className: "button button--secondary button--small", text: "+ Add set" });
    addSet.addEventListener("click", function () {
      var usual = exercise.sets.filter(function (s) { return !s.drop; });
      var last = usual[usual.length - 1] || { reps: 10, weight: null };
      insertSet(exercise, { reps: last.reps, weight: last.weight, done: false }, exercise.sets.length, addSet.closest(".log-card"));
    });
    // M20: goes under the last set ticked, because it's done straight after one. Before any is ticked, at the end.
    var addDrop = el("button", { type: "button", className: "button button--secondary button--small", text: "+ Drop set" });
    addDrop.addEventListener("click", function () {
      var at = exercise.sets.length;
      while (at > 0 && !exercise.sets[at - 1].done) at -= 1;
      if (at === 0) at = exercise.sets.length;
      // Planned already and not ticked yet: the new one goes after those.
      while (at < exercise.sets.length && exercise.sets[at].drop) at += 1;
      var from = exercise.sets[at - 1] || { reps: 10, weight: null };
      insertSet(exercise, { reps: from.reps, weight: dropWeight(from.weight, exercise.bar), drop: at > 0, done: false },
        at, addDrop.closest(".log-card"));
    });
    var removeEx = el("button", { type: "button", className: "link-button link-button--quiet", text: "Remove exercise" });
    removeEx.addEventListener("click", function () {
      var logged = exercise.sets.some(function (s) { return s.done; });
      if (!logged || confirm("Remove " + exercise.name + " and its logged sets?")) {
        state.exercises.splice(position, 1);
        changed();
        render();
      }
    });
    var finished = el("span", { className: "log-card__done", text: "Done" });
    finished.hidden = !allDone(exercise);
    return el("article", { className: "card log-card" }, [
      el("div", { className: "section__head" }, [
        el("h2", { className: "card__title", text: exercise.name }),
        el("span", { className: "muted small", text: target }),
        finished,
      ]),
      drawBar(exercise),
      suggestion(exercise),
      el("ol", { className: "sets" }, exercise.sets.map(function (set) { return setRow(exercise, set); })),
      el("div", { className: "log-card__foot" }, [addSet, addDrop, removeEx]),
    ]);
  }

  function render() {
    root.replaceChildren.apply(
      root,
      state.exercises.length
        ? state.exercises.map(exerciseCard)
        : [el("p", { className: "empty", text: "No exercises yet. Add one below." })]
    );
    showProgress();
    document.body.classList.toggle("log--finished", !!state.finishedAt);
  }

  // The count, the line that fills towards Finish, and the two notes at the top.
  function showProgress() {
    var done = 0, all = 0;
    state.exercises.forEach(function (ex) {
      ex.sets.forEach(function (s) { all += 1; if (s.done) done += 1; });
    });
    document.getElementById("done-count").textContent = done + " set" + (done === 1 ? "" : "s") + " done";
    document.querySelector(".finish-bar").style.setProperty("--done", all ? done / all : 0);
    var warmUp = document.getElementById("warm-up");
    warmUp.querySelector("[data-text]").textContent = state.warmUp || "";
    document.getElementById("tap-hint").hidden = done > 0 || !all || !!state.finishedAt;
    warmUp.hidden = !state.warmUp || done > 0 || !!state.finishedAt;
    document.getElementById("easy-day").hidden = !state.light || !!state.finishedAt;
  }

  // M16: back to the usual workout. Sets already done stay as they were logged.
  document.querySelector("#easy-day button").addEventListener("click", function () {
    state.light = false;
    state.exercises.forEach(function (ex) {
      if (!ex.usual) return; // added during the workout
      var kept = ex.sets.filter(function (s) { return s.done; });
      // Drop sets are extras, so they don't use up one of the usual sets.
      ex.sets = kept.concat(ex.usual.slice(kept.filter(function (s) { return !s.drop; }).length));
      delete ex.usual;
    });
    changed();
    render();
  });

  // --- Adding an exercise mid-session (M2) ------------------------------------------------

  var dialog = document.getElementById("add-dialog");
  var search = document.getElementById("add-search");
  var results = document.getElementById("add-results");

  function showResults() {
    var q = search.value.trim().toLowerCase();
    var matches = config.catalog.filter(function (e) {
      return !q || e.name.toLowerCase().indexOf(q) !== -1 || e.muscle.toLowerCase().indexOf(q) !== -1;
    }).slice(0, 40);
    results.replaceChildren.apply(results, matches.map(function (e) {
      var pick = el("button", { type: "button", className: "pick" }, [
        el("span", { text: e.name }),
        el("span", { className: "muted", text: e.muscle }),
      ]);
      pick.addEventListener("click", function () { addExercise(e); });
      return el("li", {}, [pick]);
    }));
  }

  function addExercise(entry) {
    // Last time's sets if there are any; otherwise three sets of 10 to edit.
    var history = config.history[entry.id] || [];
    var sets = history.length
      ? history.map(function (s) { return { reps: s.reps, weight: s.weight, done: false }; })
      : [0, 1, 2].map(function () { return { reps: 10, weight: null, done: false }; });
    state.exercises.push({ exerciseId: entry.id, name: entry.name, bar: entry.bar, target: null, sets: sets });
    changed();
    dialog.close();
    render();
    root.lastElementChild.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  document.getElementById("add-exercise").addEventListener("click", function () {
    search.value = "";
    showResults();
    dialog.showModal();
    search.focus();
  });
  document.getElementById("add-close").addEventListener("click", function () { dialog.close(); });
  search.addEventListener("input", showResults);

  // --- Finish and sync (M3, M4) ------------------------------------------------------------

  function payload() {
    return JSON.stringify({
      clientId: state.clientId,
      programDayId: state.programDayId,
      startedAt: state.startedAt,
      endedAt: state.finishedAt,
      autoClosed: !!state.autoClosed,
      light: !!state.light,
      addedLater: !!state.past,
      exercises: state.exercises.map(function (ex) {
        return { exerciseId: ex.exerciseId, sets: ex.sets };
      }),
    });
  }

  function csrfToken() {
    var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : document.querySelector("[name=csrfmiddlewaretoken]").value;
  }

  function scheduleRetry() {
    clearTimeout(retryTimer);
    var delay = RETRY_DELAYS[Math.min(retryCount, RETRY_DELAYS.length - 1)];
    retryCount += 1;
    retryTimer = setTimeout(sync, delay);
  }

  function notSynced(extra) {
    showStatus("Saved on this phone, not yet synced." + (extra ? " " + extra : " Retrying…"), "warn");
    document.getElementById("retry").hidden = false;
  }

  function sync() {
    clearTimeout(retryTimer);
    finishBtn.disabled = true;
    showStatus("Sending…");
    fetch(config.syncUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
      body: payload(),
    })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (body) {
          return { status: response.status, body: body };
        });
      })
      .then(function (result) {
        if ((result.status === 200 || result.status === 201) && result.body.url) {
          clear(); // only now: the server has it
          window.location.assign(result.body.url + "?done=1");
        } else if (result.status === 401 || result.status === 403) {
          // Logged out on this phone, or the security token went stale. The
          // workout is safe; logging in again brings them back here to send it.
          notSynced("Log in again to send it.");
          var login = document.getElementById("login-again");
          login.href = config.loginUrl;
          login.hidden = false;
        } else if (result.status === 400) {
          // The server refused the data itself; retrying won't help.
          showStatus("Couldn't save: " + (result.body.error || "unexpected data") + " Your sets are still on this phone.", "warn");
          document.getElementById("discard").hidden = false;
        } else {
          notSynced();
          scheduleRetry();
        }
      })
      .catch(function () {
        // No network at all.
        notSynced();
        scheduleRetry();
      });
  }

  finishBtn.addEventListener("click", function () {
    var anyDone = state.exercises.some(function (ex) {
      return ex.sets.some(function (s) { return s.done; });
    });
    if (!anyDone && !confirm("No sets are marked done. Finish anyway?")) return;
    state.finishedAt = state.past ? state.past.endedAt : new Date().toISOString();
    save(state);
    render();
    sync();
  });

  document.getElementById("retry").addEventListener("click", function () {
    retryCount = 0;
    sync();
  });
  document.getElementById("discard").addEventListener("click", function () {
    if (confirm("Discard this workout? Sets logged in it will be lost.")) {
      clear();
      window.location.assign(config.todayUrl);
    }
  });
  // Back online: try at once rather than waiting for the next retry.
  window.addEventListener("online", function () {
    if (state.finishedAt) { retryCount = 0; sync(); }
  });

  // The bar arriving from Today (travel.css). "pagereveal" comes just before the
  // page is first shown; older browsers never send it.
  window.addEventListener("pagereveal", function (event) {
    var left = null;
    try {
      left = sessionStorage.getItem("fitstrive.bar"); // the kg on Today's bar, set by barbell.js
      sessionStorage.removeItem("fitstrive.bar");
    } catch (e) { /* storage is off */ }
    if (!event.viewTransition) return;
    var bar = root.querySelector(".barbell:not([hidden])");
    // Off screen there's nowhere to land, so the old bar just fades.
    if (bar && left && bar.getBoundingClientRect().bottom < window.innerHeight) {
      bar.style.viewTransitionName = "bar";
      // It sets off with Today's plates on, and changes to this workout's on the way.
      var exercise = state.exercises.find(function (ex) { return bars.get(ex) === bar; });
      FitBar.load(bar, Number(left), true);
      drawBar(exercise);
    }
    // The browser ignores taps on the page during the journey, so a tap ends it.
    function skip() { event.viewTransition.skipTransition(); }
    window.addEventListener("pointerdown", skip, { once: true });
    function landed() {
      if (bar) bar.style.viewTransitionName = "";
      window.removeEventListener("pointerdown", skip);
    }
    event.viewTransition.finished.then(landed, landed); // the browser may also call it off
  });

  render();
  if (state.finishedAt) {
    sync(); // a finished workout that hadn't reached the server yet
  } else if (!statusEl.textContent) {
    showStatus("Saved on this phone as you go");
  }
})();
