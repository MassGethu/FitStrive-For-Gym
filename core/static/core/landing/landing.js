// The landing page. Everything follows the scroll, both ways. For stills: ?p=0..1 freezes the opening, ?still=1 shows the page with no motion.
// The opening: scroll position p (0 to 1) decides where the runner is, his pose, and how much has burned away.
const q = new URLSearchParams(location.search), still = q.has('still'), $ = s => document.querySelector(s);
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const live = !still && !calm; document.documentElement.classList.toggle('live', live);
if (still) document.documentElement.classList.add('still');
const lerp = (a, b, t) => a + (b - a) * t, part = (p, a, b) => Math.min(1, Math.max(0, (p - a) / (b - a))), ease = t => t * t * (3 - 2 * t);
const fit = c => { const d = Math.min(2, devicePixelRatio), w = Math.round(c.clientWidth * d), h = Math.round(c.clientHeight * d); if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } };
const fields = [...document.querySelectorAll('.field')].map(c => [c, makeRunner(c)]), runC = $('.run'), run = makeRunner(runC), ghC = $('.ghosts'), gh = makeRunner(ghC), laC = $('.last'), la = makeRunner(laC);

// No graphics for the opening, or the phone took them back to save memory: go straight to the headline.
const flat = () => document.documentElement.classList.add('flat'); if (run.none) flat(); runC.addEventListener('webglcontextlost', flat);

/* ---- timing: how the scroll is shared out. The heights that go with it are in landing.css ("the pace"). ----
   warp(points)(p) bends the scroll: each [scroll, story] pair says how far the story is at that point of the scroll.
   A flat stretch, like [.8, 1], [1, 1], is a hold: the finished picture stays put while the page keeps moving. */
const warp = pts => p => { let i = 1; while (i < pts.length - 1 && p > pts[i][0]) i++; const [a, s] = pts[i - 1], [b, e] = pts[i]; return lerp(s, e, part(p, a, b)); };
const pace = {
  intro: warp([[0, 0], [.26, .03], [.8, 1], [1, 1]]), // time to read the words, the run, then the headline holds
  plates: warp([[0, 0], [.64, 1], [1, 1]]), register: warp([[0, 0], [.7, 1], [1, 1]]), cards: warp([[0, 0], [.64, 1], [1, 1]]),
  climb: warp([[0, 0], [.17, .15], [.27, .29], [.45, .43], [.54, .57], [.72, .71], [.82, .89], [.9, 1], [1, 1]]), // slower while there's text to read, quicker between
  ghost: warp([[0, 0], [.6, 1], [1, 1]]),
};
const LEAD = .4; // films start while their section is still sliding in, this much of a screen early
// Where a swipe comes to rest on a touch screen: 0 is where the section arrives, 1 is where it leaves.
const stops = {intro: [.88], 'r-plates': [.74], 'r-register': [.83], 'r-why': [.125, .375, .625, .875], 'r-cards': [.74], 'r-climb': [.07, .36, .63, .92], 'r-ghost': [.8], lanes: [0], vals: [0], end: [0]};

const words = [...document.querySelectorAll('.words span')].flatMap(l => { l.innerHTML = l.textContent.split(' ').map(t => `<i>${t}</i>`).join(' '); return [...l.children]; });
function opening(p) {
  fit(runC); const W = runC.clientWidth, H = runC.clientHeight, tall = H > W;
  const go = part(p, 0, .72), size = tall ? lerp(.30, .36, ease(go)) * H : lerp(.50, .81, ease(go)) * H, m = size / 1.72;
  const x = lerp(-.04, tall ? .60 : .74, go) * W, y = tall ? lerp(.80, .785, go) * H : lerp(.88, .965, go) * H;
  const open = part(p, .66, .96), burn = lerp(-1.25, (W - x) / m + 3, open * open);
  run.draw({x, y, size, phase: .27 + go * 3 , lean: lerp(17, 24, go), time: p * 7 + 2, fire: 1, burn: open >= 1 ? -99 : burn, rimAmt: 1 - .75 * open});
  // v1 showed this line word by word. Here each word flares as he reaches it, and burns up as he passes.
  words.forEach(s => { const r = s.getBoundingClientRect(), d = (r.left + r.width / 2 - x) / m - (tall ? .15 : .8); s.style.opacity = ease(part(d, 0, .3)) * (1 - open) ** 5; s.style.color = d < .75 ? '#ffa92f' : ''; }); $('.cue').style.opacity = p < .03 ? 1 : 0;
}
// Today's runner ahead, the runners you used to be behind. s: how far apart they've got.
function ghosts(s) {
  fit(ghC); const W = ghC.clientWidth, H = ghC.clientHeight, tall = H > W, size = tall ? H * .43 : H * .72, n = tall ? 4 : 6, gap = size * (tall ? .30 : .37) * s, x0 = W * lerp(tall ? .3 : .69, tall ? .70 : .80, s), y = H * .955, step = (s - 1) * 2.5;
  gh.draw({x: -9999, y, size, fire: 0}); // clears the canvas
  for (let i = n; i > 0; i--) { const k = 1 - i / (n + 1); gh.draw({x: x0 - i * gap, y, size, phase: .27 - i * .13 * s + step + 9, lean: 20, fire: 0, rimAmt: 0, clear: false, body: [lerp(.055, .52, k * k), lerp(.012, .055, k * k), lerp(.022, .04, k * k)]}); }
  gh.draw({x: x0, y, size, phase: .27 + step + 9, lean: 21, fire: 0, rimAmt: 0, clear: false, body: [1, .60, .16]});
}
function finish(p) { // he runs in as the last screen arrives
  fit(laC); const W = laC.clientWidth, H = laC.clientHeight, tall = H > W; la.draw({x: W * lerp(-.3, tall ? .62 : .76, p), y: H - (tall ? 118 : 98 * scale), size: tall ? H * .46 : H * .72, phase: .75 + (p - 1) * 2.5, lean: 22, time: 5 + p * 5, fire: 1, rimAmt: .25});
}
const tallQ = matchMedia('(max-width:700px),(max-aspect-ratio:1/1)'); let scale = 1;
function rest() { // sizes, and the parts that don't follow the scroll
  // The layout is drawn for 1440x900 and 390x800. Other screens get it scaled, so nothing collides on a short laptop.
  const w = innerWidth, h = document.documentElement.clientHeight; scale = !live ? 1 : tallQ.matches ? Math.min(w / 390, h / 800) : Math.min(w / 1440, h / 900);
  document.documentElement.style.setProperty('--k', scale);
  fields.forEach(([c, r], i) => { fit(c); r.draw({mode: 2, time: 1 + i * 5}); });
  if (!live) { ghosts(1); finish(1); }
}

/* ---- films: numbered frames, picked by the scroll ---- */
const thrifty = navigator.connection?.saveData || /2g|3g/.test(navigator.connection?.effectiveType || '');
class Film {
  constructor(reel) { this.reel = reel; this.c = reel.querySelector('canvas'); this.g = this.c.getContext('2d', {alpha: false}); this.reset(); }
  reset() { const t = tallQ.matches, d = this.reel.dataset; if (this.tall === t) return; this.tall = t; this.n = +(t ? d.framesTall : d.frames); this.parts = +(t ? d.partsTall : d.parts); this.url = `${document.documentElement.dataset.static}film/${d.film}${t ? '-p' : ''}-`; this.f = []; this.shown = -1; this.busy = null; }
  load() { if (this.busy === this.f) return; const f = this.busy = this.f; this.stream(f).catch(() => setTimeout(() => { if (this.f === f) this.busy = null; }, 4000)); } // lost connection: try again
  // The frames come packed in a few files (docs/design/landing/pack.py): number, length, picture, and so on.
  // Every 8th frame is first, so there is something to play while the rest arrives.
  async stream(f) {
    let got = 0;
    for (let p = 0; p < this.parts; p++) {
      const res = await fetch(`${this.url}${p}.bin`); if (!res.ok) throw new Error(res.status);
      const reader = res.body.getReader(); let buf = new Uint8Array(0);
      for (;;) {
        const {done, value} = await reader.read(); if (done) break;
        const all = new Uint8Array(buf.length + value.length); all.set(buf); all.set(value, buf.length); buf = all;
        while (buf.length >= 6) { const v = new DataView(buf.buffer, buf.byteOffset), i = v.getUint16(0), n = v.getUint32(2); if (buf.length < 6 + n) break; this.add(f, i, buf.slice(6, 6 + n)); buf = buf.subarray(6 + n); got++; }
        if (f !== this.f || thrifty && got > this.n / 2) return reader.cancel();
      }
    }
  }
  add(f, i, bytes) { const m = new Image(), url = URL.createObjectURL(new Blob([bytes], {type: 'image/webp'})); m.onload = () => { URL.revokeObjectURL(url); f[i] = m; if (Math.abs(i - this.want) < 9) this.shown = -1; }; m.src = url; }
  // Between two frames, draw both: the next one fades in over the last, so slow scrolling doesn't step.
  show(t) { this.x = t * (this.n - 1); this.want = Math.round(this.x); this.draw(); }
  // Standing still: finish the fade, so the picture that stays on screen is one sharp frame.
  settle(k) { if (!(this.mix > 0 && this.mix < 1)) return; this.x = lerp(this.x, this.mix < .5 ? this.a : this.b, k); this.draw(); }
  draw() {
    let a = Math.floor(this.x), b = Math.ceil(this.x); while (a >= 0 && !this.f[a]) a--; while (b < this.n && !this.f[b]) b++;
    if (a < 0 && b >= this.n) return; if (a < 0) a = b; if (b >= this.n) b = a;
    if (b - a > 2) a = b = this.x - a < b - this.x ? a : b; // still loading: too far apart to blend
    const mix = b > a ? ease(part((this.x - a) / (b - a), .15, .85)) : 0, key = a + mix * (b - a); this.a = a; this.b = b; this.mix = mix;
    if (Math.abs(key - this.shown) < .01) return; this.shown = key;
    const m = this.f[a]; if (this.c.width !== m.naturalWidth) { this.c.width = m.naturalWidth; this.c.height = m.naturalHeight; }
    if (mix < 1) this.g.drawImage(m, 0, 0); if (mix > 0) { this.g.globalAlpha = mix; this.g.drawImage(this.f[b], 0, 0); this.g.globalAlpha = 1; }
  }
}
const set = (e, k, v) => e.style.setProperty(k, v.toFixed(3));
// What each reel does at p (0 to 1 through its scroll).
const beats = [...document.querySelectorAll('.r-climb section')], when = [[-1, -.9, .15, .19], [.24, .29, .43, .47], [.52, .57, .71, .75], [.84, .89, 2, 3]];
const acts = {
  'r-plates': (r, p) => { const t = pace.plates(p); r.film.show(t); r.items.forEach((li, i) => li.classList.toggle('on', t > .25 + i * .29)); },
  'r-register': (r, p) => r.film.show(pace.register(p)),
  'r-cards': (r, p) => { const t = pace.cards(p); r.film.show(t); set(r.el, '--line', ease(part(t, .06, .34))); },
  'r-climb': (r, p) => { const t = pace.climb(p); r.film.show(t); beats.forEach((s, i) => { const [a, b, c, d] = when[i]; set(s, '--a', out(part(t, a, b))); set(s, '--z', part(t, c, d) ** 2); }); },
  'r-why': (r, p) => { const i = Math.min(3, Math.floor(p * 4)); if (r.i === i) return; r.i = i; r.items.forEach((li, k) => { li.classList.toggle('on', k === i); li.classList.toggle('gone', k < i); }); r.pics.forEach((m, k) => m.classList.toggle('on', k <= i)); },
  'r-ghost': (r, p) => ghosts(ease(pace.ghost(p))),
};
const out = t => 1 - (1 - t) ** 3;
const reels = !live ? [] : [...document.querySelectorAll('.reel')].map(el => ({el, at: -1, act: acts[[...el.classList].find(c => acts[c])], lead: el.dataset.film && !el.matches('.r-climb') ? LEAD : 0, film: el.dataset.film && new Film(el), items: [...el.querySelectorAll('li')], pics: [...el.querySelectorAll('.ph img')]}));
const endS = $('.end'), lanes = $('.lanes'); let endAt = -1;
function play(k) { // k: how much of the remaining distance to cover this frame, so quick flicks still look smooth
  const h = innerHeight;
  for (const r of reels) { const b = r.el.getBoundingClientRect(); if (r.film && b.top < h * 2.5 && b.bottom > -h) r.film.load(); if (b.top > h || b.bottom < 0) { r.at = -1; continue; }
    const want = part(-b.top, -r.lead * h, b.height - h); r.at = r.at < 0 || Math.abs(want - r.at) < .0004 ? want : lerp(r.at, want, k); if (r.at !== r.was || r.film && r.film.shown < 0) { r.was = r.at; r.act(r, r.at); } else r.film?.settle(k); }
  const l = lanes.getBoundingClientRect(); if (l.top < h && l.bottom > 0) set(lanes, '--zoom', 1 + .16 * part(l.top, 0, h));
  const e = part(-endS.getBoundingClientRect().top, -h, 0); if (e > 0 && e !== endAt) { endAt = endAt < 0 || Math.abs(e - endAt) < .001 ? e : lerp(endAt, e, k); finish(ease(endAt)); }
}
if (live) { const io = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && e.target.classList.add('in')), {threshold: .6}); document.querySelectorAll('.vals li').forEach(li => io.observe(li)); }

if (live) for (const [name, list] of Object.entries(stops)) document.querySelectorAll('.' + name).forEach(el => list.forEach(t => { const i = document.createElement('i'); i.className = 'stop'; i.style.top = `calc(${t} * (100% - 100svh))`; el.append(i); }));
// The stop you're resting on lets go when you touch the screen. Otherwise a small, slow drag is pulled back to it every time.
if (live) { const all = [...document.querySelectorAll('.stop')]; addEventListener('touchstart', () => all.map(i => [i, Math.abs(i.getBoundingClientRect().top) < innerHeight * .4]).forEach(([i, near]) => { i.style.scrollSnapAlign = near ? 'none' : ''; }), {passive: true}); }

let want = still || calm ? 1 : 0, at = -1, last = 0;
const read = () => { if (q.has('p')) want = +q.get('p'); else if (live) want = part(scrollY, 0, $('.intro').offsetHeight - innerHeight); };
addEventListener('scroll', read, {passive: true});
let size = ''; addEventListener('resize', () => { const s = innerWidth + (innerWidth < 700 ? '' : 'x' + innerHeight); if (s === size) return; size = s; at = endAt = -1; reels.forEach(r => { r.film?.reset(); r.was = -1; }); rest(); }); // a phone hiding its address bar isn't a new size
(function loop(now = 0) { const k = 1 - Math.exp(-Math.min(60, now - last) / 120); last = now; const next = at < 0 || q.has('p') ? want : lerp(at, want, k); if (Math.abs(next - at) > .0004) { at = next; if (at < 1 || want < 1 || !opening.done) opening(pace.intro(at)); opening.done = at >= 1; } if (live) play(k); requestAnimationFrame(loop); })();
const start = () => { read(); rest(); at = -1; document.documentElement.dataset.ready = 1; };
start(); // straight away, then again once the font is in and lines have their real width; a slow font can't hold the page up
document.fonts.ready.then(start);

// Tabbing to a link that the opening still hides: skip the opening.
if (live) $('.pin').addEventListener('focusin', e => { if (want < .95 && e.target.matches(':focus-visible')) scrollTo(0, $('.intro').offsetHeight - innerHeight); });
document.querySelectorAll('.sheet a').forEach(a => a.addEventListener('click', () => a.closest('.sheet').hidePopover()));
