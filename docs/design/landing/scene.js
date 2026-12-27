import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
const q = new URLSearchParams(location.search), kind = q.get('s'), FILM = /^film/.test(q.get('f')), F = FILM ? (q.get('f') == 'filmp' ? 'phone' : 'hero') : q.get('f') || 'hero', PASSES = +(q.get('n') || 160);
const W = innerWidth, H = innerHeight, tall = H > W;
await Promise.all(['800 40px BarlowC', '700 40px BarlowC', '40px Kalam', '900 40px Archivo', '700 40px Anek'].map(f => document.fonts.load(f)));
const R = new T.WebGLRenderer({antialias: false, preserveDrawingBuffer: true});
R.setPixelRatio(devicePixelRatio); R.setSize(W, H); document.body.append(R.domElement);
R.shadowMap.enabled = true; R.shadowMap.type = T.PCFShadowMap; R.toneMapping = T.ACESFilmicToneMapping;
const S = new T.Scene(), cam = new T.PerspectiveCamera(35, W / H, .1, 1000);
const env = new T.PMREMGenerator(R).fromScene(new RoomEnvironment(), .04).texture;
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const mesh = (g, m, p = [0,0,0], r = [0,0,0], parent = S) => { const o = new T.Mesh(g, m); o.position.set(...p); o.rotation.set(...r); o.castShadow = o.receiveShadow = true; parent.add(o); return o; };
const std = (color, roughness = .6, metalness = 0, more = {}) => new T.MeshPhysicalMaterial({color, roughness, metalness, ...more});
function canvas(w, h, draw, srgb = true) { const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h); const t = new T.CanvasTexture(c); if (srgb) t.colorSpace = T.SRGBColorSpace; t.anisotropy = 16; return t; }
const load = u => new T.TextureLoader().loadAsync(u).then(t => { t.colorSpace = T.SRGBColorSpace; t.anisotropy = 16; return t; });
function light(color, power, span) { const l = new T.DirectionalLight(color, power); l.castShadow = true; l.shadow.mapSize.set(2048, 2048); Object.assign(l.shadow.camera, {left: -span, right: span, top: span, bottom: -span, near: .5, far: 80}); l.shadow.bias = -.0006; l.shadow.normalBias = .02; S.add(l, l.target); return l; }
let step = () => {};           // moves the lights a little each pass: that is what makes shadows soft
let look = new T.Vector3(), shift = [0, 0];
// Films: pose(t) puts the scene where it should be at t (0 to 1). The page picks the frame from the scroll.
let pose = null;
const clamp = x => Math.min(1, Math.max(0, x)), part = (t, a, b) => clamp((t - a) / (b - a)), ease = x => x * x * (3 - 2 * x), out3 = x => 1 - (1 - x) ** 3, mix = (a, b, k) => a + (b - a) * k;
const jitter = s => (Math.random() - .5) * s;
function dome(l, c, power) { const a = Math.random() * 6.283, y = Math.sqrt(Math.random()), r = Math.sqrt(1 - y * y); l.position.set(c.x + r * Math.cos(a) * 30, c.y + y * 30 + 1, c.z + r * Math.sin(a) * 30); l.target.position.copy(c); l.intensity = power; }
async function phone(shot) {
  const g = new T.Group(), w = 1.56, h = 3.36;
  mesh(new RoundedBoxGeometry(w, h, .17, 8, .08), std(0x14161d, .3, .8), [0,0,0], [0,0,0], g);
  const s = new T.Shape(), a = w / 2 - .055, b = h / 2 - .055, r = .17;
  s.moveTo(-a + r, -b); s.lineTo(a - r, -b); s.quadraticCurveTo(a, -b, a, -b + r); s.lineTo(a, b - r); s.quadraticCurveTo(a, b, a - r, b); s.lineTo(-a + r, b); s.quadraticCurveTo(-a, b, -a, b - r); s.lineTo(-a, -b + r); s.quadraticCurveTo(-a, -b, -a + r, -b);
  const geo = new T.ShapeGeometry(s, 12), p = geo.attributes.position, uv = geo.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, (p.getX(i) + a) / (2 * a), (p.getY(i) + b) / (2 * b));
  const t = await load(shot), m = new T.MeshBasicMaterial({map: t, toneMapped: false}); const scr = mesh(geo, m, [0, 0, .0875], [0,0,0], g); scr.castShadow = scr.receiveShadow = false;
  S.add(g); return g;
}

/* ------------------------------------------------ 1. The climb */
// The film's camera: four shots, one for each heading, with a move between them. Shots 2 and 3 travel with the climber.
const climbCam = (() => {
  const up = (a, n) => [a[0], a[1] + n * .62, a[2] - n * 1.05], p = F == 'phone';
  const h = p ? [[1.5, 1.2, 9.4], [.1, 5.2, -9], 50, [0, -.17]] : [[2.6, 1.9, 7.6], [.3, 5.4, -9], 40, [-.27, -.035]];
  const one = n => [up([-3.4, 1.5, 3.6], n), up([.9, 1.5, -3.5], n), p ? 58 : 40, p ? [.02, -.2] : [.15, 0]], two = n => [up([-4.3, 7.4, 1.5], n), up([.7, 4.6, -8.5], n), p ? 58 : 42, p ? [0, -.2] : [-.17, 0]];
  const top = (z, y) => [[0, 8.3 + y, -5.2 + z], [0, 11.6, -19], p ? 66 : 52, [0, p ? -.2 : -.13]];
  const keys = [[0, h], [.12, [up(h[0], .5), up(h[1], .3), h[2], h[3]]], [.29, one(3.9)], [.43, one(4.8)], [.57, two(2.3)], [.71, two(3.2)], [.88, top(.6, 0)], [1, top(-.5, .15)]];
  const at = t => { let i = 0; while (i < keys.length - 2 && t > keys[i + 1][0]) i++; const [a, A] = keys[i], [b, B] = keys[i + 1], k = ease(part(t, a, b)), v = j => A[j].map((x, n) => mix(x, B[j][n], k)); return [v(0), v(1), mix(A[2], B[2], k), v(3)]; };
  const pts = Array.from({length: 60}, (_, i) => at(i / 59)[0]);
  return {at, near: (x, z) => pts.some(q => Math.hypot(q[0] - x, q[2] - z) < 1.7)};
})();
async function climb() {
  const at = {hero: 6, phone: 5, 1: 2, 2: 7, 3: 13, m1: 2, m1p: 2, m2: 7, m2p: 7, m3: 13, m3p: 13}[F], N = 15, rise = .62, run = 1.05, wide = 6.4;
  S.environment = env; S.environmentIntensity = .16; S.fog = new T.FogExp2(0x0a0a16, .02);
  const top = new T.Vector3(0, N * rise, -N * run);
  const stone = std(0x232c5c, .5, .25), nums = [], strips = [];
  for (let i = 0; i < N; i++) {
    const y = i * rise, z = -i * run, last = i === N - 1;
    mesh(new RoundedBoxGeometry(wide, rise + 1.2, last ? 9 : run + .5, 3, .035), stone, [0, y - .6 - rise / 2 + .0, z - (last ? 4 : .25)]);
    const done = i <= at;
    const strip = mesh(new T.BoxGeometry(wide - .1, .035, .035), new T.MeshBasicMaterial({color: done ? new T.Color(1.5, .52, .03) : new T.Color(.05, .065, .13), fog: false}), [0, y + .0, z + run / 2 + .01]); strip.castShadow = false; strips.push(strip);
    const kg = String(30 + i * 2.5);
    const tx = canvas(1024, 220, (c, w, h) => { c.font = '800 200px BarlowC'; c.textBaseline = 'middle'; c.fillStyle = '#fff'; c.fillText(kg, 6, h / 2 + 12); const n = c.measureText(kg).width; c.font = '700 90px BarlowC'; c.fillText('KG', n + 24, h / 2 + 44); });
    const o = mesh(new T.PlaneGeometry(2.05, .44), new T.MeshBasicMaterial({map: tx, transparent: true, color: done ? 0xdfe4f2 : 0x46507e}), [-wide / 2 + (F == 'phone' ? 2.7 : 1.35), y - rise / 2 - .02, z + run / 2 + .012]); o.castShadow = false; nums.push(o);
  }
  // Crystals from the logo's shield: a stretched octahedron, flat facets.
  const shard = (x, y, z, h, w, tilt, c) => { const g = new T.OctahedronGeometry(1, 0); g.scale(w, h, w * .62); mesh(g, std(c, .34, .5, {flatShading: true, envMapIntensity: 5}), [x, y, z], [0, rnd() * 1.2 - .6, tilt]); };
  const cols = [0x2c4474, 0x283a6c, 0x5f86ae, 0x1d2850];
  for (let i = 0; i < 26; i++) { const s = i % 2 ? 1 : -1, k = Math.floor(i / 2) / 12; if (F == 'hero' && s < 0 && i < 9) { rnd(); continue; } const sx = s * (wide / 2 + .9 + rnd() * 2.6), sz = -k * N * run + .8; if (FILM && climbCam.near(sx, sz)) continue; shard(sx, k * N * rise - .9 + rnd() * .6, sz, 1.3 + rnd() * 1.7 + k * 1.6, .38 + rnd() * .38, -s * (.12 + rnd() * .3), cols[i % 4]); }
  shard(0, top.y + 3.7, top.z - 5, 5.6, 1.9, 0, 0x33457f); shard(-3.5, top.y + 2.4, top.z - 4.6, 4.1, 1.15, .38, 0x5f86ae); shard(3.5, top.y + 2.4, top.z - 4.6, 4.1, 1.15, -.38, 0x5f86ae);
  S.background = new T.Color(.004, .007, .024);
  // Sky: night at the edges, the red of the F behind the summit.
  const sky = new T.Mesh(new T.PlaneGeometry(150, 100), new T.ShaderMaterial({depthWrite: false, fog: false, vertexShader: 'varying vec2 v;void main(){v=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: `varying vec2 v;
    float h(vec2 p){return fract(sin(dot(p,vec2(12.9,78.2)))*43758.5);}
    void main(){vec2 p=(v-vec2(.5,.5))*vec2(1.5,1.);float d=length(p*vec2(1.,1.25));vec3 c=mix(vec3(.004,.007,.024),vec3(.012,.013,.045),smoothstep(.55,.12,d));
    c+=vec3(.85,.16,.02)*exp(-d*d*120.)*1.1+vec3(.42,.035,.012)*exp(-d*d*26.)*.42;c+=vec3(1.,.62,.2)*exp(-d*d*420.)*1.1;
    gl_FragColor=vec4(c,1.);}`}));
  sky.position.set(0, top.y + 4, top.z - 26); S.add(sky);
  // The climber, posed like the one inside the S.
  const man = new T.Group(), skin = new T.MeshBasicMaterial({color: new T.Color(.78, .84, .98), fog: false});
  const limb = (a, b, r) => { const A = new T.Vector3(...a), B = new T.Vector3(...b), d = B.clone().sub(A), o = mesh(new T.CapsuleGeometry(r, d.length(), 8, 20), skin, A.clone().add(B).multiplyScalar(.5).toArray(), [0,0,0], man); o.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize()); };
  mesh(new T.SphereGeometry(.125, 28, 20), skin, [0, 1.68, -.2], [0,0,0], man);
  limb([0, 1.02, -.02], [0, 1.36, -.12], .155); limb([-.13, 1.4, -.14], [.13, 1.4, -.14], .085); limb([0,1.45,-.14],[0,1.56,-.18],.055);
  limb([-.09, .93, 0], [-.1, .5, .12], .088); limb([-.1, .5, .12], [-.1, .07, .36], .062); limb([-.1, .05, .36], [-.1, .05, .22], .05);
  limb([.09, .95, -.02], [.12, .98, -.46], .09); limb([.12, .98, -.46], [.12, .69, -.42], .064); limb([.12, .67, -.42], [.12, .67, -.58], .05);
  limb([-.22, 1.38, -.14], [-.3, 1.12, -.3], .05); limb([-.3, 1.12, -.3], [-.27, 1.27, -.54], .042);
  limb([.22, 1.38, -.12], [.31, 1.12, .04], .05); limb([.31, 1.12, .04], [.33, .92, -.1], .042);
  man.scale.setScalar(1.12); man.position.set(tall && F == 'phone' ? .7 : 1.15, at * rise + .02, -at * run + (at == 13 ? -.4 : -.02)); S.add(man);
  const key = light(0xff9a3c, 4.2, 16), fill = light(0x8fa4ff, 1, 18), c = new T.Vector3(0, 4, -7);
  step = () => { key.position.set(top.x + jitter(5), top.y + 9 + jitter(4), top.z - 14); key.target.position.set(0, 2, -4); dome(fill, c, 2.6); };
  const front = new T.PointLight(0x9db2ff, 26, 14); front.position.set(-3.5, at * rise + 2.6, -at * run + 5); S.add(front);
  if (FILM) pose = t => {
    // Which step he is on. Whole numbers are the moments a foot lands.
    const K = [[0, 3], [.12, 4], [.29, 6], [.43, 7], [.57, 9.4], [.71, 10.4], [.88, 14], [1, 14]]; let i = 0; while (i < K.length - 2 && t > K[i + 1][0]) i++;
    const s = mix(K[i][1], K[i + 1][1], part(t, K[i][0], K[i + 1][0])), n = Math.floor(s + 1e-6), f = Math.max(0, s - n), stand = ease(part(t, .88, .925)), cheer = ease(part(t, .915, .975));
    man.children.slice().forEach(o => { man.remove(o); o.geometry.dispose(); }); man.scale.setScalar(1); man.position.set(tall ? .7 : 1.15, 0, 0);
    const v = (...a) => new T.Vector3(...a), side = n % 2 ? 1 : -1, floor = k => k * rise + .09, deep = k => -k * run + .08;
    const hip = v(0, n * rise + mix(.46, 1.03, ease(part(f, 0, .62))), -n * run + mix(.5, -.5, f)); hip.lerp(v(0, n * rise + 1.04, -n * run - .3), stand);
    const lean = mix(mix(.5, .16, ease(part(f, 0, .6))), .02, stand), spine = d => hip.clone().add(v(0, Math.cos(lean) * d, -Math.sin(lean) * d));
    const leg = (sd, foot) => { const H = hip.clone().add(v(sd * .1, 0, 0)), d = foot.clone().sub(H), L = .5, len = Math.min(d.length(), L * 2 - .012); d.normalize(); const A = H.clone().addScaledVector(d, len), fwd = v(0, .25, -1); fwd.addScaledVector(d, -fwd.dot(d)).normalize(); const knee = H.clone().addScaledVector(d, len / 2).addScaledVector(fwd, Math.sqrt(L * L - len * len / 4));
      limb(H.toArray(), knee.toArray(), .1); limb(knee.toArray(), A.toArray(), .07); limb(A.toArray(), [A.x, A.y - .02, A.z - .17], .056); };
    const u = part(f, .22, .97), still = v(side * .12, floor(n), mix(deep(n), deep(n) - .38, stand)), swing = v(-side * .12, mix(floor(n - 1), floor(n + 1), ease(clamp(u * 1.35))) + Math.sin(u * Math.PI) * .16, mix(deep(n - 1), deep(n + 1), ease(u)));
    leg(side, still); leg(-side, swing.lerp(v(-side * .12, floor(n), deep(n) - .38), stand));
    limb(spine(.06).toArray(), spine(.46).toArray(), .172); const sh = spine(.52); limb([-.15, sh.y, sh.z], [.15, sh.y, sh.z], .095); limb(spine(.55).toArray(), spine(.68).toArray(), .062); mesh(new T.SphereGeometry(.14, 28, 20), skin, spine(.83).toArray(), [0,0,0], man);
    for (const sd of [-1, 1]) { const a = -sd * -Math.cos(s * Math.PI) * .75 * (1 - stand), S0 = v(sd * .25, sh.y, sh.z), dn = v(sd * .22, -Math.cos(a), -Math.sin(a)).normalize(), el = dn.clone().multiplyScalar(.31), fo = v(-sd * .05, -Math.cos(a + 1.5), -Math.sin(a + 1.5)).normalize().multiplyScalar(.3);
      el.lerp(v(sd * .2, .25, 0), cheer); fo.lerp(v(sd * .1, .3, 0), cheer).setLength(.3); const E = S0.clone().add(el), Hd = E.clone().add(fo); limb(S0.toArray(), E.toArray(), .056); limb(E.toArray(), Hd.toArray(), .047); }
    strips.forEach((o, k) => { const on = ease(clamp(s - k + .55)); o.material.color.setRGB(mix(.05, 1.5, on), mix(.065, .52, on), mix(.13, .03, on)); nums[k].material.color.set(0x46507e).lerp(new T.Color(0xdfe4f2), on); });
    front.position.set(-3.5, s * rise + 2.6, -s * run + 5);
    const [p, l, fov, sf] = climbCam.at(t); cam.position.set(...p); look.set(...l); cam.fov = fov; shift = sf;
  };
  const V = {hero: [[2.6, 1.9, 7.6], [.3, 5.4, -9], 40, [-.27, -.035]], phone: [[1.5, 1.2, 9.4], [.1, 5.2, -9], 50, [0, -.17]],
    1: [[-3.4, 1.5, 3.6], [.9, 1.5, -3.5], 38, [0, 0]], 2: [[-4.3, 7.4, 1.5], [.7, 4.6, -8.5], 40, [0, 0]], 3: [[0, 8.3, -5.2], [0, 11.6, -19], 48, [0, 0]],
    m1: [[-3.4, 1.5, 3.6], [.9, 1.5, -3.5], 40, [.1, 0]], m1p: [[-3.4, 1.5, 3.6], [.9, 1.5, -3.5], 58, [.02, -.2]], m2: [[-4.3, 7.4, 1.5], [.7, 4.6, -8.5], 42, [-.17, 0]], m2p: [[-4.3, 7.4, 1.5], [.7, 4.6, -8.5], 58, [0, -.2]],
    m3: [[0, 8.3, -5.2], [0, 11.6, -19], 52, [0, -.13]], m3p: [[0, 8.3, -5.2], [0, 11.6, -19], 66, [0, -.2]]}[F];
  cam.position.set(...V[0]); look.set(...V[1]); cam.fov = V[2]; shift = V[3]; R.toneMappingExposure = 1.25;
}

/* ------------------------------------------------ 2. The register */
const INK = '#23398f';
const rows = [['41','Asha Menon','Quarterly','₹3,500','14 Mar'],['42','Bina Kapoor','Monthly','₹700','25 Dec'],['43','Chirag Shah','Monthly','₹1,400','17 Dec'],['44','Dev Iyer','Half-yearly','₹6,000','2 May'],['45','Farah Khan','Monthly','₹1,400','4 Jan'],['46','Gopal Rao','Quarterly','₹3,500','19 Feb'],['47','Hina Patel','Monthly','—','29 Dec'],['48','Ishaan Das','Yearly','₹11,000','8 Aug'],['49','Jaya Nair','Monthly','₹1,400','31 Dec'],['50','Karthik S','Monthly','₹1,400','11 Jan'],['51','Leela Bose','Quarterly','₹2,000','23 Jan'],['52','Manav Jain','Monthly','₹1,400','3 Jan']];
const COL = [.035, .125, .43, .64, .845];
function paper(c, w, h) { c.fillStyle = '#edf0e6'; c.fillRect(0, 0, w, h); for (let i = 0; i < 9000; i++) { c.fillStyle = `rgba(90,100,70,${Math.random() * .05})`; c.fillRect(Math.random() * w, Math.random() * h, 3, 2); } }
function rowText(c, r, w, y, size) { let q = +r[0]; const wob = () => (q = (q * 16807 + 11) % 2147483647) / 2147483647; // same hand every time a row is drawn
  c.font = `${size}px Kalam`; c.fillStyle = INK; r.forEach((t, k) => c.fillText(t, COL[k] * w, y + (wob() - .5) * size * .12)); }
function page(offset, gone) { return canvas(1500, 2000, (c, w, h) => {
  paper(c, w, h); const topY = 250, dy = 136;
  c.fillStyle = '#b3202a'; c.font = '700 44px Anek'; ['No.', 'Name', 'Plan', 'Paid', 'Ends'].forEach((t, k) => c.fillText(t, COL[k] * w, 215));
  c.font = '58px Kalam'; c.fillStyle = INK; c.fillText(offset ? 'December, page 2' : 'December', 55, 110);
  c.strokeStyle = '#8fb0cf'; c.lineWidth = 3; for (let y = topY; y < h; y += dy) { c.beginPath(); c.moveTo(0, y); c.lineTo(w, y); c.stroke(); }
  c.strokeStyle = '#d4636b'; c.lineWidth = 4; [.108, .412, .625, .83].forEach(x => { c.beginPath(); c.moveTo(x * w, 150); c.lineTo(x * w, h); c.stroke(); });
  for (let i = 0; i < 12; i++) { const y = topY + dy * i, r = rows[(i + offset) % 12];
    if (gone.includes(i)) { c.fillStyle = 'rgba(120,20,28,.16)'; c.fillRect(0, y + 3, w, dy - 6); continue; }
    if (!offset && i === 11) continue;
    rowText(c, r, w, y + 92, 62); }
  if (!offset) { c.strokeStyle = '#c4202b'; c.lineWidth = 7; if (!FILM || !gone.includes(6)) { c.beginPath(); c.ellipse(.91 * w, topY + dy * 6.55, 125, 56, -.05, 0, 7); c.stroke(); } if (!FILM || !gone.includes(9)) { c.beginPath(); c.moveTo(.42 * w, topY + dy * 9.5); c.lineTo(.8 * w, topY + dy * 9.45); c.stroke(); } c.fillStyle = '#c4202b'; c.font = '54px Kalam'; c.fillText('who paid?? ask Ravi', .14 * w, topY + dy * 11.7); }
}); }
async function register() {
  S.environment = env; S.environmentIntensity = .32; S.background = new T.Color(0x86080f);
  const weave = canvas(512, 512, (c, w, h) => { for (let y = 0; y < h; y += 4) for (let x = 0; x < w; x += 4) { const v = ((x + y) / 4 % 2 ? 150 : 95) + Math.random() * 50; c.fillStyle = `rgb(${v},${v},${v})`; c.fillRect(x, y, 4, 4); } }, false); weave.wrapS = weave.wrapT = T.RepeatWrapping;
  const cloth = (col, n) => { const t = weave.clone(); t.repeat.set(n, n); t.needsUpdate = true; return std(col, .92, 0, {bumpMap: t, bumpScale: 1.1, sheen: .15, sheenColor: new T.Color(0xff5058), sheenRoughness: .5}); };
  const table = mesh(new T.PlaneGeometry(300, 300), cloth(0x9d0812, 225), [0, -.02, 0], [-Math.PI / 2, 0, 0]);
  const PW = 4.6, PH = 6.13, book = new T.Group(); S.add(book);
  const cover = cloth(0x4d040a, 6);
  mesh(new RoundedBoxGeometry(PW * 2 + .5, .1, PH + .4, 4, .05), cover, [0, .06, 0], [0,0,0], book);
  const thread = std(0xf6efdc, .8); // white stitching round the cover, as on a bahi-khata
  for (let x = -PW - .1; x < PW + .1; x += .3) for (const z of [-1, 1]) mesh(new T.CapsuleGeometry(.017, .15, 4, 8), thread, [x, .115, z * (PH / 2 + .13)], [0, 0, Math.PI / 2], book);
  for (let z = -PH / 2; z < PH / 2 + .1; z += .3) for (const x of [-1, 1]) mesh(new T.CapsuleGeometry(.017, .15, 4, 8), thread, [x * (PW + .18), .115, z], [Math.PI / 2, 0, 0], book);
  const lift = u => .13 + .36 * Math.pow(Math.sin(Math.min(1, u * 1.55) * Math.PI * .5), .55) * (1 - .55 * u); // page height from the spine out
  const order = [6, 4, 9, 1, 2, 3, 8, 10, 5, 0, 7]; let left;
  const gone = FILM ? [] : {hero: [1, 2, 4, 6], phone: [1, 2, 4], 1: [], 2: [1, 2, 4, 6, 8, 10], 3: rows.map((_, i) => i)}[F];
  for (const side of [-1, 1]) { const g = new T.PlaneGeometry(PW, PH, 60, 2); g.rotateX(-Math.PI / 2); const p = g.attributes.position; for (let i = 0; i < p.count; i++) { const x = p.getX(i) + PW / 2; p.setX(i, side > 0 ? x : x - PW); p.setY(i, lift(side > 0 ? x / PW : 1 - x / PW)); } g.computeVertexNormals();
    mesh(g, std(0xffffff, .85, 0, {map: page(side > 0 ? 5 : 0, side < 0 ? gone : []), side: T.DoubleSide}), [0, 0, 0], [0,0,0], book); if (side < 0) left = book.children.at(-1);
    for (let k = 1; k < 9; k++) mesh(g, std(k % 2 ? 0xd8dccf : 0xf4f6ee, .9), [side * .012 * k, -.022 * k, 0], [0,0,0], book); }
  book.rotation.y = .1;
  const ph = await phone('img/app-expiring.png');
  const place = {hero: [[2.5, 1.9, 1.75], [-.98, -.1, -.06]], phone: [[.1, 2.6, 2.5], [-.98, -.06, -.05]], 1: [[30, 0, 0], [0,0,0]], 2: [[2.7, 2.4, .4], [-.98, -.1, -.06]], 3: [[0, 2.75, .9], [-.4, 0, 0]]}[F];
  ph.position.set(...place[0]); ph.rotation.set(...place[1]); ph.scale.setScalar(F == 'phone' ? 1.2 : F == 3 ? 1.5 : F == 'hero' ? 1.3 : 1.45);
  // The rows that have come off the page: strips of paper on an arc to the phone.
  const strip = (r, k, from, to) => { const g = new T.PlaneGeometry(PW, .416, 50, 1), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const u = p.getX(i) / PW + .5; p.setZ(i, Math.sin(u * 3.4 + k * 2) * .16 * Math.sin(k * 3.14 + .3) + u * u * .35); } g.computeVertexNormals();
    const o = mesh(g, std(0xffffff, .8, 0, {side: T.DoubleSide, map: canvas(1500, 136, (c, w, h) => { paper(c, w, h); c.strokeStyle = '#8fb0cf'; c.lineWidth = 4; c.strokeRect(-9, 2, w + 20, h - 4); rowText(c, r, w, 92, 62); })}));
    // Early strips lie almost on the page; later ones have turned up to face the phone's tilt.
    o.position.set(T.MathUtils.lerp(from[0], to[0], k), .62 + k * 2.3, T.MathUtils.lerp(from[2], to[2], k)); o.rotation.set(-Math.PI / 2 + k * .62, -.06 - k * .12, .1 - k * .1); o.scale.setScalar(1 - k * .3); };
  const rowZ = i => -PH / 2 + (250 + 136 * (i + .5)) / 2000 * PH, dest = [place[0][0] - 1.9, 0, place[0][2] - .1];
  if (F != 1 && F != 3) gone.forEach((i, n) => strip(rows[i], (F == 'phone' ? [.8, .42, .1] : F == 2 ? [.95, .78, .6, .42, .24, .07] : [.92, .6, .32, .07])[n], [-PW / 2, 0, rowZ(i)], dest));
  if (FILM) {
    const pages = order.map((_, n) => page(0, order.slice(0, n + 1))); pages.unshift(left.material.map);
    // The Expiring list starts empty: Bina and Chirag appear in it when their rows land.
    const shot = await load('img/app-expiring.png'), lists = [0, 1, 2].map(n => canvas(1170, 2532, c => { c.drawImage(shot.image, 0, 0, 1170, 2532); const bg = c.getImageData(585, 1160, 1, 1).data; c.fillStyle = `rgb(${bg[0]},${bg[1]},${bg[2]})`; if (n < 1) c.fillRect(0, 870, 1170, 285); if (n < 2) c.fillRect(0, 1160, 1170, 290); }));
    const screen = ph.children[1], goal = book.worldToLocal(new T.Vector3(...place[0]).add(new T.Vector3(0, .5, .34)));
    const fly = order.map(i => { const o = mesh(new T.PlaneGeometry(PW, .416, 50, 1), std(0xffffff, .82, 0, {side: T.DoubleSide, map: canvas(1500, 136, (c, w, h) => { paper(c, w, h); c.strokeStyle = '#8fb0cf'; c.lineWidth = 4; c.strokeRect(-9, 2, w + 20, h - 4); rowText(c, rows[i], w, 92, 62); })}), [0,0,0], [0,0,0], book); o.visible = false; return o; });
    pose = t => {
      const inn = out3(part(t, 0, .14)); ph.position.set(place[0][0] + (1 - inn) * (tall ? 4 : 7), place[0][1], place[0][2] + (1 - inn) * 2);
      let off = 0, landed = 0;
      order.forEach((i, n) => { const a = .1 + n * .057, k = part(t, a, a + .27), o = fly[n]; o.visible = k > 0 && k < 1; if (k > 0) off = n + 1; if (k > .97 && (i == 1 || i == 2)) landed++; if (!o.visible) return;
        const e = ease(k), loose = ease(clamp(k * 3)), z0 = rowZ(i), p = o.geometry.attributes.position, small = mix(1, .33 * (tall ? .92 : 1), ease(part(k, .15, 1)));
        for (let j = 0; j < p.count; j++) { const u = p.getX(j) / PW + .5; p.setZ(j, mix(lift(1 - u) + .012, Math.sin(u * 3.6 + k * 7) * .22 * (1 - k) ** 1.4, loose)); } p.needsUpdate = true; o.geometry.computeVertexNormals();
        o.position.set(mix(-PW / 2, goal.x, e), mix(0, goal.y, e) + Math.sin(k * Math.PI) * (tall ? 2.8 : 1.75) * (1 + .35 * k) + .3 * loose * (1 - k), mix(z0, goal.z, e)); o.rotation.set(-Math.PI / 2 + e * .6, -.35 * Math.sin(k * Math.PI), -.12 * Math.sin(k * Math.PI)); o.scale.set(small, small * (1 - part(k, .9, 1) * .9), small); });
      left.material.map = pages[off]; screen.material.map = lists[landed];
    };
  }
  const key = light(0xfff1dd, 3.6, 9), fill = light(0xffd9d2, 1, 11), c = new T.Vector3(0, 0, 0);
  step = () => { key.position.set(-9 + jitter(3), 12 + jitter(2), -7 + jitter(3)); dome(fill, c, 1.5); };
  const V = {hero: [[-.4, 10.6, 8.4], [.1, .4, .1], 36, [-.15, -.15]], phone: [[-1.2, 12.5, 9.2], [-.9, .4, .4], 40, [0, -.225]], 1: [[-2.7, 6.6, 6.6], [-2, .1, .35], 38, [0, 0]], 2: [[-.8, 8.8, 9.6], [.3, 1.1, .1], 39, [0, 0]], 3: [[0, 7.8, 9.8], [0, 1.95, .2], 38, [0, 0]]}[F];
  cam.position.set(...V[0]); look.set(...V[1]); cam.fov = V[2]; shift = V[3]; R.toneMappingExposure = .95;
}

/* ------------------------------------------------ 3. The bar */
async function plates() {
  const bg = new T.Color(.9, .905, .89); S.background = bg; S.environment = env; S.environmentIntensity = .45; R.toneMapping = T.NeutralToneMapping;
  const steel = std(0xc9ccd1, .22, 1), R0 = 2.25;
  const floor = mesh(new T.PlaneGeometry(120, 120), std(0xe9eae7, .95), [0, -R0, 0], [-Math.PI / 2, 0, 0]);
  const plate = (color, kg, role, ink, x, thick, spin = 0, y = 0) => { const g = new T.Group(), t = thick / 2, r = R0;
    const prof = [[.27, -t], [.62, -t], [.66, -t * .72], [1.0, -t * .62], [r - .5, -t * .62], [r - .42, -t], [r - .09, -t], [r, -t + .09], [r, t - .09], [r - .09, t], [r - .42, t], [r - .5, t * .62], [1.0, t * .62], [.66, t * .72], [.62, t], [.27, t]].map(a => new T.Vector2(...a));
    const geo = new T.LatheGeometry(prof, 160); geo.rotateZ(-Math.PI / 2); mesh(geo, std(color, .52, 0, {clearcoat: .25, clearcoatRoughness: .5, side: T.DoubleSide}), [0,0,0], [0,0,0], g);
    const hub = new T.LatheGeometry([[.262, -t - .02], [.55, -t - .02], [.55, t + .02], [.262, t + .02]].map(a => new T.Vector2(...a)), 96); hub.rotateZ(-Math.PI / 2); mesh(hub, steel, [0,0,0], [0,0,0], g);
    const ring = canvas(2048, 2048, (c, w) => { c.translate(w / 2, w / 2); c.fillStyle = ink; c.textAlign = 'center'; c.textBaseline = 'middle';
      const arc = (txt, rad, mid, size, st, flip) => { c.font = `900 ${size}px Archivo`; c.fontStretch = st; const ws = [...txt].map(ch => c.measureText(ch).width + size * .06), tot = ws.reduce((a, b) => a + b, 0); let a = mid - (flip ? -1 : 1) * tot / rad / 2; [...txt].forEach((ch, i) => { const d = ws[i] / rad / 2 * (flip ? -1 : 1); a += d; c.save(); c.rotate(a); c.translate(0, flip ? rad : -rad); c.fillText(ch, 0, 0); c.restore(); a += d; }); };
      arc(role, 600, 0, 250, 'expanded', false); arc(kg + ' KG', 600, 0, 250, 'expanded', true); });
    const face = mesh(new T.CircleGeometry(r - .48, 128), new T.MeshPhysicalMaterial({map: ring, transparent: true, roughness: .55}), [t * .62 + .006, 0, 0], [0, Math.PI / 2, 0], g); face.castShadow = false;
    g.position.set(x, y, 0); g.rotation.x = spin; S.add(g); return g; };
  const rod = (r, a, b, m = steel) => { const g = new T.CylinderGeometry(r, r, b - a, 64); mesh(g, m, [(a + b) / 2, 0, 0], [0, 0, Math.PI / 2]); };
  rod(.15, -30, -1.2); rod(.42, -1.45, -1.2); rod(.25, -1.2, F == 3 ? 3.1 : 5.6); mesh(new T.CylinderGeometry(.2, .2, .03, 48), std(0x33363c, .4, .8), [F == 3 ? 3.1 : 5.6, 0, 0], [0, 0, Math.PI / 2]);
  const red = 0xc80f1e, blue = 0x0b3fb5, yel = 0xffb700, X = {hero: [-.75, .85, 2.75], phone: [-.8, .55, 2.05], 1: [-.8, 3.6, 99], 2: [-.8, -.2, 3.9], 3: [-.82, -.24, .29]}[F];
  const on = [plate(red, '25', 'OWNER', '#fff', X[0], .62, .12), plate(blue, '20', 'TRAINER', '#fff', X[1], .56, -.1), plate(yel, '15', 'MEMBER', '#15171c', X[2], .48, .06)];
  // Loaded one at a time from the open end of the bar, each turning a little as it slides home.
  if (FILM) pose = t => on.forEach((g, i) => { const k = part(t, .02 + i * .29, .34 + i * .29), e = 1 - (1 - k) ** 2.6; g.visible = k > 0; g.position.x = X[i] + (1 - e) * (12.6 - X[i]); g.rotation.x = [.12, -.1, .06][i] - (1 - e) * 2.2; });
  if (F == 3) { const m = std(0x15171c, .5, .3); rod(.46, .56, .86, m); }
  const key = light(0xffffff, 3.1, 10), fill = light(0xffffff, 1, 12), c = new T.Vector3(1, -.5, 0);
  step = () => { key.position.set(9 + jitter(4), 13 + jitter(3), 7 + jitter(4)); dome(fill, c, 1.9); };
  const V = {hero: [[13.5, 3.1, 8.6], [.8, -.25, 0], 26, [-.225, -.165]], phone: [[13, 4.4, 8.6], [.55, -.4, 0], 37, [.06, -.245]], 1: [[12, 2.4, 9], [1.3, -.1, 0], 29, [0, 0]], 2: [[12, 2.8, 9], [1.3, -.1, 0], 29, [0, 0]], 3: [[12.5, 2, 6], [-.3, 0, 0], 26, [0, 0]]}[F];
  if (F == 3) floor.position.y = -R0 - 1.6; // off the floor: this is the lift
  cam.position.set(...V[0]); look.set(...V[1]); cam.fov = V[2]; shift = V[3]; R.toneMappingExposure = 1.02; S.fog = new T.Fog(bg, 17, 42);
}

/* ------------------------------------------------ 4. One plan, many copies */
async function cards() {
  S.environment = env; S.environmentIntensity = .4; R.toneMapping = T.NeutralToneMapping;
  const people = [['Asha', ['46 kg', '20 kg', '80 kg']], ['Bina', ['25 kg', '10 kg', '45 kg']], ['Chirag', ['70 kg', '26 kg', '120 kg']], ['Farah', ['32.5 kg', '12 kg', '60 kg']], ['Gopal', ['55 kg', '22 kg', '95 kg']], ['Hina', ['27.5 kg', '10 kg', '50 kg']]];
  const lifts = [['Back squat', '3 × 5'], ['Dumbbell RDL', '3 × 8'], ['Leg press', '3 × 10']];
  const sheet = (name, kg, master, pen = 1) => canvas(1000, 1240, (c, w, h) => { c.fillStyle = master ? '#ffffff' : '#f4f6fb'; c.fillRect(0, 0, w, h); c.fillStyle = '#0b3fb5'; c.fillRect(0, 0, w, 210); c.fillStyle = '#fff'; c.font = '800 118px BarlowC'; c.fillText(master ? 'Leg day' : name, 60, 146); c.font = '700 54px BarlowC'; c.textAlign = 'right'; c.fillText(master ? 'Template' : 'Leg day', w - 60, 140); c.textAlign = 'left';
    lifts.forEach(([n, r], i) => { const y = 250 + i * 320; c.fillStyle = '#111317'; c.font = '800 82px BarlowC'; c.fillText(n, 60, y + 92); c.fillStyle = '#5b6272'; c.font = '700 60px BarlowC'; c.fillText(r, 60, y + 180); const ink = clamp(pen * 3 - i); if (kg && ink > 0) { c.save(); c.beginPath(); c.rect(w - 400, y + 60, 400 * ink, 220); c.clip(); c.fillStyle = '#0b3fb5'; c.font = '92px Kalam'; c.textAlign = 'right'; c.fillText(kg[i], w - 64, y + 200); c.restore(); } else { c.strokeStyle = '#b9c0d0'; c.lineWidth = 5; c.setLineDash([16, 14]); c.strokeRect(w - 330, y + 110, 266, 104); c.setLineDash([]); } c.fillStyle = '#d5dae6'; c.fillRect(60, y + 262, w - 120, 4); }); });
  S.background = new T.Color(0x1546cc); S.fog = new T.Fog(0x1546cc, 13, 24); mesh(new T.PlaneGeometry(200, 200), std(0x0a3aa8, .9), [0, 0, 0], [-Math.PI / 2, 0, 0]);
  const card = (t, p, r, k = 1) => { const g = new T.Group(); mesh(new RoundedBoxGeometry(2, 2.48, .035, 4, .016), std(0xe4e8f2, .7), [0,0,0], [0,0,0], g); mesh(new T.PlaneGeometry(1.97, 2.45), std(0xffffff, .62, 0, {map: t}), [0, 0, .0185], [0,0,0], g); g.position.set(...p); g.rotation.set(...r); g.scale.setScalar(k); S.add(g); copies.push(g); };
  const n = {hero: 6, phone: 4}[F], copies = [];
  if (tall) { card(sheet('', null, true), [-.45, 1.75, 1.3], [-.1, .16, -.03], 1.12); for (let i = 0; i < n; i++) card(sheet(...people[i]), [.35 + i * .42, 1.9 + i * .42, -.6 - i * 1.15], [-.08, -.2, .03]); }
  else { card(sheet('', null, true), [-2.35, 1.6, 1.5], [-.1, .3, 0], 1.18); for (let i = n - 1; i >= 0; i--) card(sheet(...people[i]), [.05 + i * 1.12, 1.42 + i * .2, .9 - i * .95], [-.08, -.3, 0]); }
  if (FILM) { const master = copies.shift(), who = tall ? copies : copies.reverse(), home = who.map(g => [g.position.clone(), g.rotation.clone()]), was = who.map(() => -1);
    // Each copy slides out from behind the template, then gets its own weights.
    pose = t => who.forEach((g, i) => { const j = n - 1 - i, a = .03 + j * (tall ? .13 : .095), k = part(t, a, a + .26), e = ease(k), [p, r] = home[i]; g.visible = k > 0; g.position.lerpVectors(master.position.clone().add(new T.Vector3(.02, 0, -.12)), p, e); g.position.y += Math.sin(k * Math.PI) * .55; g.rotation.set(mix(master.rotation.x, r.x, e), mix(master.rotation.y, r.y, e), mix(master.rotation.z, r.z, e));
      const pen = Math.round(part(t, a + .2, a + .4) * 24) / 24; if (pen !== was[i]) { was[i] = pen; const m = g.children[1].material; m.map?.dispose(); m.map = sheet(...people[i], false, pen); } }); }
  const key = light(0xffffff, 3, 10), fill = light(0xdfe8ff, 1, 12), c = new T.Vector3(0, 1, 0);
  step = () => { key.position.set(-6 + jitter(4), 12 + jitter(3), 9 + jitter(3)); dome(fill, c, 1.9); };
  const V = {hero: [[-.3, 3.5, 10.4], [.55, 1.45, 0], 36, [.0, -.14]], phone: [[-.3, 3.4, 9.6], [.35, 1.95, 0], 46, [-.13, -.2]]}[F];
  cam.position.set(...V[0]); look.set(...V[1]); cam.fov = V[2]; shift = V[3]; R.toneMappingExposure = 1;
}

await {climb, register, plates, cards}[kind]();
// Average many slightly different passes: smooth edges, soft shadows, natural shading in the corners.
const pw = W * devicePixelRatio, ph_ = H * devicePixelRatio, opt = {type: T.FloatType, minFilter: T.NearestFilter, magFilter: T.NearestFilter};
const one = new T.WebGLRenderTarget(pw, ph_, {type: T.HalfFloatType}), sum = new T.WebGLRenderTarget(pw, ph_, {...opt, depthBuffer: false});
const quadCam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1), V2 = 'varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}';
const add = new T.ShaderMaterial({uniforms: {t: {value: one.texture}, k: {value: 1 / PASSES}}, vertexShader: V2, fragmentShader: 'uniform sampler2D t;uniform float k;varying vec2 v;void main(){gl_FragColor=vec4(min(texture2D(t,v).rgb,vec3(12.))*k,1.);}', blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, depthTest: false, depthWrite: false, toneMapped: false});
const out = new T.ShaderMaterial({uniforms: {t: {value: sum.texture}}, vertexShader: V2, fragmentShader: `uniform sampler2D t;varying vec2 v;void main(){vec3 c=texture2D(t,v).rgb;gl_FragColor=vec4(c,1.);\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n gl_FragColor.rgb+=(fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-.5)/${FILM ? '300.' : '160.'};}`, depthTest: false});
const Q = new T.Scene(), qm = new T.Mesh(new T.PlaneGeometry(2, 2), add); qm.frustumCulled = false; Q.add(qm);
function shoot() {
  cam.lookAt(look); cam.updateProjectionMatrix(); qm.material = add; R.setRenderTarget(sum); R.setClearColor(0, 1); R.autoClear = true; R.clear();
  for (let i = 0; i < PASSES; i++) { step(i); cam.setViewOffset(W, H, shift[0] * W + jitter(1), shift[1] * H + jitter(1), W, H); R.autoClear = true; R.setRenderTarget(one); R.render(S, cam); R.autoClear = false; R.setRenderTarget(sum); R.render(Q, quadCam); }
  qm.material = out; R.setRenderTarget(null); R.render(Q, quadCam);
}
if (FILM) { // every frame uses the same random light positions, or the shading would flicker
  const N = +q.get('frames'), only = q.get('only')?.split(',').map(Number) || Array.from({length: N}, (_, i) => i);
  for (const i of only) { let z = 99; Math.random = () => (z = (z * 16807) % 2147483647) / 2147483647; pose(N > 1 ? i / (N - 1) : 0); shoot();
    const blob = await new Promise(ok => R.domElement.toBlob(ok, 'image/webp', +(q.get('q') || .74))); await fetch(`/save/${kind}${F == 'phone' ? '-p' : ''}/${String(i).padStart(3, '0')}.webp`, {method: 'POST', body: blob}); }
} else shoot();
document.title = 'done';
