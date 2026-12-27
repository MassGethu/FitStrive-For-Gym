/*
  The barbell (PRD M18): draws the plates for a weight, and slides them on and
  off when it changes. Used on Today, on the logging screen and after Finish.
  Plain JavaScript, no libraries. The drawing is decoration (aria-hidden): the
  weight is always written in words next to it.

  In a template: <svg class="barbell" data-barbell="42.5" viewBox="0 0 340 92" aria-hidden="true"></svg>
  data-lift="heavier", "done" or "light" also moves the whole bar, after Finish.
*/
window.FitBar = (function () {
  "use strict";

  var BAR_KG = 20; // the same bar as BAR_KG in workouts/coaching.py
  var PLATES = [[20, 17, 90, "20"], [15, 16, 84, "15"], [10, 15, 76, "10"], [5, 13, 62, "5"], [2.5, 11, 48, "2"], [1.25, 9, 36, "1"]];
  var SLEEVE = 66; // room for plates on each side
  var NS = "http://www.w3.org/2000/svg";
  var OUT = "cubic-bezier(.16,1,.3,1)";
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function calm() { return reduced.matches || !Element.prototype.animate; }

  // Returns the animation, or null when nothing should move.
  function move(node, frames, options) { return calm() ? null : node.animate(frames, options); }

  function platesFor(kg) {
    var side = (kg - BAR_KG) / 2, out = [];
    PLATES.forEach(function (plate) {
      while (side >= plate[0]) { out.push(plate); side -= plate[0]; }
    });
    return out;
  }

  function frame(svg) {
    svg.innerHTML =
      '<rect class="steel" x="92" y="43" width="156" height="6"/>' +
      '<rect class="sleeve" x="16" y="41" width="72" height="10"/><rect class="sleeve" x="252" y="41" width="72" height="10"/>' +
      '<rect class="steel" x="84" y="35" width="8" height="22"/><rect class="steel" x="248" y="35" width="8" height="22"/><g></g>';
  }

  // `still` puts the plates on without sliding them.
  function load(svg, kg, still) {
    if (!svg.firstElementChild) frame(svg);
    var group = svg.querySelector("g");
    // Tapped again half-way: drop what was leaving and start from what's on the bar.
    group.querySelectorAll(".going").forEach(function (node) { node.remove(); });
    var want = platesFor(kg), have = Array.from(group.children);
    // A very heavy bar gets thinner plates instead of running off the drawing.
    var total = want.reduce(function (sum, p) { return sum + p[1] + 2; }, 0), thin = Math.min(1, SLEEVE / total);
    if (String(thin) !== group.dataset.thin) { group.replaceChildren(); have = []; }
    group.dataset.thin = thin;

    [-1, 1].forEach(function (side) {
      var mine = have.filter(function (n) { return Number(n.dataset.side) === side; }), same = 0;
      while (same < mine.length && same < want.length && Number(mine[same].dataset.kg) === want[same][0]) same++;
      mine.slice(same).forEach(function (node) {
        node.classList.add("going");
        var leaving = still ? null : move(node, [{ transform: "none", opacity: 1 }, { transform: "translateX(" + side * 60 + "px)", opacity: 0 }],
          { duration: 200, easing: "cubic-bezier(.7,0,.84,0)", fill: "forwards" });
        if (leaving) leaving.onfinish = function () { node.remove(); };
        else node.remove();
      });
      var x = 86;
      want.forEach(function (plate, i) {
        var width = plate[1] * thin, height = plate[2], cut = Math.min(4, width / 3);
        if (i >= same) {
          var left = 170 + side * x - (side < 0 ? width : 0), node = document.createElementNS(NS, "g");
          node.dataset.kg = plate[0];
          node.dataset.side = side;
          node.innerHTML =
            '<path class="plate-' + plate[3] + '" d="M' + (left + cut) + " " + (46 - height / 2) + "h" + (width - cut) + "v" + (height - cut) +
            "l" + -cut + " " + cut + "h" + (cut - width) + "v" + (cut - height) + 'z"/>' +
            (plate[0] >= 5 && width > 11 ? '<text class="on-' + plate[3] + '" x="' + (left + width / 2) + '" y="50">' + plate[0] + "</text>" : "");
          group.appendChild(node);
          // Slides on, meets the plate before it, and settles.
          if (!still) {
            move(node, [
              { transform: "translateX(" + side * 90 + "px)", opacity: 0 },
              { transform: "translateX(" + side * -3 + "px)", opacity: 1, offset: 0.72 },
              { transform: "none", opacity: 1 },
            ], { duration: 420, delay: (i - same) * 80, easing: OUT, fill: "backwards" });
          }
        }
        x += width + 2;
      });
    });
  }

  // M22: the bar stripped after the last set, one plate at a time, outside first.
  // The plates are marked as going, so load() can put them straight back.
  function strip(svg) {
    [-1, 1].forEach(function (side) {
      var plates = Array.from(svg.querySelectorAll("g > g:not(.going)")).filter(function (n) { return Number(n.dataset.side) === side; });
      plates.reverse().forEach(function (plate, i) {
        plate.classList.add("going");
        var off = move(plate, [
          { transform: "none", opacity: 1 },
          { transform: "translateX(" + side * 4 + "px)", opacity: 1, offset: 0.2 },
          { transform: "translateX(" + side * 84 + "px)", opacity: 0 },
        ], { duration: 420, delay: 180 + i * 170, easing: "cubic-bezier(.5,0,.75,0)", fill: "forwards" });
        if (off) off.onfinish = function () { plate.remove(); };
        else plate.remove();
      });
    });
  }

  // Counts a number from one value to another, in half kilos unless told otherwise.
  function count(from, to, show, ms, step) {
    ms = ms || 320;
    step = step || 0.5;
    var stopped = false;
    if (calm() || from === to) { show(to); return function () {}; }
    var began = performance.now();
    (function tick(now) {
      if (stopped) return;
      var k = Math.min(1, Math.max(0, (now - began) / ms));
      show(k === 1 ? to : Math.round((from + (to - from) * (1 - Math.pow(1 - k, 3))) / step) * step);
      if (k < 1) requestAnimationFrame(tick);
    })(began);
    // A browser saving battery can hold frames back. The real number must not wait for them.
    var late = setTimeout(function () { stopped = true; show(to); }, ms + 130);
    return function () { stopped = true; clearTimeout(late); };
  }

  // Small facets, the same shape as the tick, thrown out from the middle of an element.
  function sparks(target, howMany, reach) {
    if (calm()) return;
    var box = target.getBoundingClientRect();
    for (var i = 0; i < howMany; i++) {
      (function (i) {
        var bit = document.createElement("i"), angle = (i / howMany) * Math.PI * 2 + 0.4, far = reach * (0.7 + (i % 3) * 0.2);
        bit.className = "spark spark--" + (i % 3);
        bit.style.left = box.left + box.width / 2 + "px";
        bit.style.top = box.top + box.height / 2 + "px";
        document.body.appendChild(bit);
        bit.animate([
          { transform: "rotate(45deg)", opacity: 1 },
          { transform: "translate(" + Math.cos(angle) * far + "px," + Math.sin(angle) * far + "px) rotate(160deg) scale(.3)", opacity: 0 },
        ], { duration: 620, easing: OUT, fill: "forwards" }).onfinish = function () { bit.remove(); };
      })(i);
    }
  }

  // After Finish: a dip and a lift, or, on a light day, set down gently.
  function lift(svg, kind) {
    if (kind === "light") {
      move(svg, [{ transform: "translateY(-40px)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 900, easing: OUT });
      return;
    }
    var up = move(svg, [
      { transform: "translateY(90px)", easing: "ease-in-out" },
      { transform: "translateY(100px)", offset: 0.16, easing: OUT },
      { transform: "translateY(-10px)", offset: 0.74, easing: "ease-in-out" },
      { transform: "none" },
    ], { duration: 780 });
    if (up && kind === "heavier") setTimeout(function () { sparks(svg, 18, 150); }, 480);
  }

  document.querySelectorAll("[data-barbell]").forEach(function (svg) {
    var kind = svg.dataset.lift;
    load(svg, Number(svg.dataset.barbell), !!kind);
    if (kind) lift(svg, kind);
  });

  // Today: the bar shows what each feeling loads, before (mouse, keyboard) or as you tap.
  document.querySelectorAll("[data-feel-kg]").forEach(function (button) {
    var svg = document.getElementById("today-bar"), label = document.getElementById("today-kg");
    function preview() {
      var to = Number(button.dataset.feelKg), from = Number(svg.dataset.barbell);
      if (to === from) return;
      svg.dataset.barbell = to;
      load(svg, to);
      if (svg.stopCount) svg.stopCount();
      svg.stopCount = count(from, to, function (kg) { label.textContent = kg + " kg"; });
    }
    ["pointerenter", "pointerdown", "focus"].forEach(function (type) { button.addEventListener(type, preview); });
    // The name that lets the bar travel into the workout (travel.css). Only these
    // buttons give it: another day's workout starts with another exercise.
    button.addEventListener("click", function () {
      svg.style.viewTransitionName = "bar";
      // What's on the bar as it leaves, so log.js can change the plates on the way.
      try { sessionStorage.setItem("fitstrive.bar", button.dataset.feelKg); } catch (e) { /* storage is off: it arrives loaded */ }
    });
  });
  // Back on Today: the browser may show the page just as it was left, name and all.
  window.addEventListener("pageshow", function () {
    var svg = document.getElementById("today-bar");
    if (svg) svg.style.viewTransitionName = "";
  });

  // A personal best: the gold edge, and the number climbing from the old best.
  document.querySelectorAll(".pb").forEach(function (card) {
    var path = card.querySelector("path"), number = card.querySelector("[data-from]");
    function edge() {
      var w = card.offsetWidth, h = card.offsetHeight, cut = 10; // --cut in app.css
      path.setAttribute("d", "M" + cut + " 0H" + w + "V" + (h - cut) + "L" + (w - cut) + " " + h + "H0V" + cut + "Z");
    }
    edge();
    if (window.ResizeObserver) new ResizeObserver(edge).observe(card);
    if (!card.classList.contains("pb--fresh") || calm()) return;
    var from = Number(number.dataset.from), to = Number(number.textContent);
    number.textContent = from; // the card is still invisible (workout.css)
    setTimeout(function () {
      count(from, to, function (n) { number.textContent = n; }, 480, Number(number.dataset.step));
    }, 1000);
  });

  return { load: load, strip: strip, move: move, count: count, sparks: sparks, drawable: function (kg) { return kg != null && kg >= BAR_KG; } };
})();
