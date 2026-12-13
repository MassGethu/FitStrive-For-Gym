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
  function autoCloseIfStale(state) {
    if (state && !state.finishedAt && Date.now() - Date.parse(state.startedAt) > AUTO_CLOSE_MS) {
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

  var state = autoCloseIfStale(load());
  if (!state) {
    var now = new Date().toISOString();
    state = {
      clientId: newId(),
      programDayId: config.day ? config.day.id : null,
      title: config.day ? config.day.name : "Workout",
      startedAt: now,
      updatedAt: now,
      finishedAt: null,
      autoClosed: false,
      exercises: config.exercises,
    };
    save(state);
  } else if (!state.finishedAt && config.day && state.programDayId !== config.day.id) {
    showStatus("You already had “" + state.title + "” open, so it's back. Finish or discard it to start another.");
  }

  document.getElementById("log-title").textContent = state.title;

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

  function setRow(exercise, set, index) {
    var reps = el("input", {
      type: "text", inputmode: "numeric", className: "num", value: String(set.reps),
      "aria-label": exercise.name + " set " + (index + 1) + " reps",
    });
    var weight = el("input", {
      type: "text", inputmode: "decimal", className: "num", value: set.weight == null ? "" : String(set.weight),
      placeholder: "—", "aria-label": exercise.name + " set " + (index + 1) + " kg",
    });
    var done = el("button", {
      type: "button", className: "done" + (set.done ? " done--on" : ""),
      "aria-pressed": set.done ? "true" : "false",
      "aria-label": "Set " + (index + 1) + (set.done ? " done" : " not done"),
      text: "✓",
    });
    var remove = el("button", { type: "button", className: "remove", "aria-label": "Remove set " + (index + 1), text: "×" });

    // Select the whole number on tap, so typing replaces it.
    [reps, weight].forEach(function (input) {
      input.addEventListener("focus", function () { input.select(); });
    });
    reps.addEventListener("input", function () { set.reps = parseReps(reps.value); changed(); });
    weight.addEventListener("input", function () { set.weight = parseWeight(weight.value); changed(); });
    done.addEventListener("click", function () {
      // M2: one tap marks the set done (and a second tap undoes it).
      set.done = !set.done;
      if (set.done) {
        // Make sure what's saved is what's shown, even if a field was half-typed.
        set.reps = parseReps(reps.value);
        set.weight = parseWeight(weight.value);
      }
      changed();
      render();
    });
    remove.addEventListener("click", function () {
      exercise.sets.splice(index, 1);
      changed();
      render();
    });

    return el("li", { className: "set" + (set.done ? " set--done" : "") }, [
      el("span", { className: "set__no", text: String(index + 1) }),
      el("label", { className: "set__field" }, [reps, el("span", { text: "reps" })]),
      el("label", { className: "set__field" }, [weight, el("span", { text: "kg" })]),
      done,
      remove,
    ]);
  }

  function exerciseCard(exercise, position) {
    var target = exercise.target
      ? "Target " + exercise.target.sets + " × " + exercise.target.reps +
        (exercise.target.weight != null ? " · " + exercise.target.weight + " kg" : "")
      : "";
    var addSet = el("button", { type: "button", className: "button button--secondary button--small", text: "+ Add set" });
    addSet.addEventListener("click", function () {
      var last = exercise.sets[exercise.sets.length - 1] || { reps: 10, weight: null };
      exercise.sets.push({ reps: last.reps, weight: last.weight, done: false });
      changed();
      render();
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
    return el("article", { className: "card log-card" }, [
      el("div", { className: "section__head" }, [
        el("h2", { className: "card__title", text: exercise.name }),
        el("span", { className: "muted small", text: target }),
      ]),
      el("ol", { className: "sets" }, exercise.sets.map(function (set, i) { return setRow(exercise, set, i); })),
      el("div", { className: "log-card__foot" }, [addSet, removeEx]),
    ]);
  }

  function render() {
    root.replaceChildren.apply(
      root,
      state.exercises.length
        ? state.exercises.map(exerciseCard)
        : [el("p", { className: "empty", text: "No exercises yet. Add one below." })]
    );
    var done = 0;
    state.exercises.forEach(function (ex) {
      ex.sets.forEach(function (s) { if (s.done) done += 1; });
    });
    document.getElementById("done-count").textContent = done + " set" + (done === 1 ? "" : "s") + " done";
    document.body.classList.toggle("log--finished", !!state.finishedAt);
  }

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
    state.exercises.push({ exerciseId: entry.id, name: entry.name, target: null, sets: sets });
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
    state.finishedAt = new Date().toISOString();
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

  render();
  if (state.finishedAt) {
    sync(); // a finished workout that hadn't reached the server yet
  } else if (!statusEl.textContent) {
    showStatus("Saved on this phone as you go");
  }
})();
