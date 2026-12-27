/*
  The running silhouette from v1 (fire_runner.png), as a live drawing.
  The body is a set of tapered limbs driven by a running cycle, drawn in one WebGL
  shader, so it can follow the scroll: same scroll position, same pose, both ways.

  const r = makeRunner(canvas);
  r.draw({x, y, size, phase, lean, fire, burn, time, ...})  // x, y = hips' ground point, in CSS px
*/
window.makeRunner = function (canvas) {
  const gl = canvas.getContext('webgl2', {alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: false});
  if (!gl) return {draw() {}, none: true}; // an old phone, or too many canvases open: no runner, but the page still works
  const N = 26;
  const frag = `#version 300 es
precision highp float; out vec4 o;
uniform vec2 res; uniform vec4 A[${N}]; uniform vec4 B[${N}]; // A = ends, B = radii, blend group, softness
uniform vec4 box; uniform float px, time, fire, burn, mode, ground; uniform vec3 body, rim; uniform float rimAmt, alpha;
float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*noise(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
float cone(vec2 p,vec2 a,vec2 b,float r1,float r2){vec2 ba=b-a,pa=p-a;float l=max(length(ba),1e-4);vec2 d=ba/l;vec2 q=vec2(abs(pa.x*d.y-pa.y*d.x),dot(pa,d));float k=(r1-r2)/l,c=sqrt(max(1.-k*k,0.)),m=dot(q,vec2(-k,c));if(m<0.)return length(q)-r1;if(m>c*l)return length(q-vec2(0,l))-r2;return dot(q,vec2(c,k))-r1;}
float smin(float a,float b,float k){float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}
float man(vec2 p){float d=1e3,g=1e3,cur=0.;for(int i=0;i<${N};i++){if(B[i].x<=0.)continue;if(B[i].z!=cur){d=min(d,g);g=1e3;cur=B[i].z;}g=smin(g,cone(p,A[i].xy,A[i].zw,B[i].x,B[i].y),B[i].w);}return min(d,g);}
float rough(vec2 p){return min(min(cone(p,A[0].xy,A[2].zw,.17,.14),cone(p,A[10].xy,A[10].zw,.1,.05)),min(cone(p,A[4].xy,A[4].zw,.1,.07),cone(p,A[10].zw,A[12].zw,.07,.05)));}
vec3 band(float h,float e){vec3 c=vec3(.70,.075,.07);c=mix(c,vec3(.905,.135,.085),smoothstep(.20-e,.20+e,h));c=mix(c,vec3(1.,.36,.06),smoothstep(.46-e,.46+e,h));c=mix(c,vec3(1.,.66,.18),smoothstep(.74-e,.74+e,h));return c;}
void main(){
  vec2 f=vec2(gl_FragCoord.x,gl_FragCoord.y); vec2 p=(f-box.xy)/box.z; // metres, feet at y=0
  vec4 c=vec4(0.);
  if(mode>1.5){ // a wall of flat flame, for the hero ground
    vec2 q=f/res.y; float w=fbm(vec2(q.x*1.5-time*.25,q.y*1.1-time*.5)); vec2 r=vec2(q.x*1.5+q.y*.65+w*.8,q.y*.62-w*.55);
    float n=fbm(r*1.75+3.7); float h=clamp(n*1.75-.42+(.42-q.y)*.35,0.,1.); vec3 k=mix(vec3(.93,.17,.09),vec3(.955,.20,.09),smoothstep(.09,.10,h)); k=mix(k,vec3(.965,.235,.07),smoothstep(.34,.345,h)); k=mix(k,vec3(1.,.36,.06),smoothstep(.55,.555,h));
    o=vec4(k,1.);return; }
  if(burn>-90.){ // black screen that burns away behind the runner
    float x=p.x-burn, n=fbm(vec2(p.x*1.1+time*1.1,p.y*1.5-time*.8)), n2=fbm(vec2(p.x*2.6+time*1.6,p.y*2.2-time*1.2)+n);
    float e=x+(n-.5)*1.15+(n2-.5)*.6-(p.y-.9)*.32; float a=1.5*px;
    float keep=smoothstep(-a,a,e); vec3 night=vec3(.012,.014,.028);
    float glow=exp(-max(e-.5,0.)*1.5)*.30; vec3 k=night+vec3(.75,.07,.04)*glow;
    k=mix(vec3(1.,.66,.18),k,smoothstep(.10-a,.10+a,e)); k=mix(k,vec3(1.,.36,.06),smoothstep(.10-a,.10+a,e)*(1.-smoothstep(.27-a,.27+a,e))); k=mix(k,vec3(.905,.135,.085),smoothstep(.27-a,.27+a,e)*(1.-smoothstep(.52-a,.52+a,e)));
    c=vec4(k,1.)*keep; }
  float d=man(p);
  if(fire>0.&&d>-.02){ // flames: the body's own shape, dragged back and up, eaten by noise
    // Squeeze space behind the back, so the body's shape smears into a long tail that rises and curls.
    float u=max(.10-p.x,0.), L=2.9*fire; float w1=noise(vec2(p.x*1.05+time*1.5,p.y*.75-time*.5))-.5, w2=noise(vec2(p.x*2.3+time*2.6,p.y*1.7-time*1.2))-.5, w3=noise(vec2(p.x*5.2+time*4.,p.y*3.6-time*2.))-.5;
    float y=p.y-u*u*.17/fire-u*.10+(w1*1.15+w2*.75)*min(u*.75,1.)+w3*.16*min(u,1.); vec2 q=vec2(.10-u*.30/fire+max(p.x-.10,0.),y);
    float r=rough(q); float h=1.-u/L-smoothstep(-.12,.16,r)*1.05+w2*.55*min(u,1.)+w3*.3*min(u*1.4,1.); h*=smoothstep(.22,-.08,p.x-(p.y-.9)*.18); h=clamp(h*1.05,0.,1.); float e=1.6*px+.004;
    float a=smoothstep(.10-e,.10+e,h); vec3 k=band(h,e); c=mix(c,vec4(k,1.),a);
    float hz=exp(-max(rough(p+vec2(.25,0.)),0.)*2.3)*.42*min(fire,1.); c.rgb+=vec3(.75,.07,.04)*hz*(1.-a)*step(.5,c.a);
    vec2 g=vec2(p.x+time*2.2,p.y-p.x*.35-time*.5)*vec2(2.6,6.); vec2 id=floor(g); vec2 uv=fract(g)-.5; float s=hash(id+7.); // embers, long slivers like v1's
    if(s>.93&&p.y>.05){ float l=abs(uv.y+(uv.x*uv.x)*.7)-(.17*(1.-4.*uv.x*uv.x)*fract(s*57.)); float m=smoothstep(.04,-.0,l)*smoothstep(4.4,.4,-p.x+.7)*smoothstep(.75,.1,p.x)*smoothstep(2.9,1.2,p.y); c=mix(c,vec4(mix(vec3(.905,.135,.085),vec3(1.,.42,.1),fract(s*91.)),1.),m*min(fire,1.)); } }
  float inb=smoothstep(px*.8,-px*.8,d); vec3 bc=body; 
  if(rimAmt>0.){ vec2 e=vec2(.006,0.); vec2 nn=normalize(vec2(man(p+e.xy)-man(p-e.xy),man(p+e.yx)-man(p-e.yx))+1e-5); float back=smoothstep(-.1,.9,dot(nn,normalize(vec2(-.75,.65)))); bc+=rim*rimAmt*back*smoothstep(-.021,-.004,d); }
  c=mix(c,vec4(bc,1.),inb);
  if(ground>0.){ float sh=exp(-pow(p.x*1.5,2.))*smoothstep(-.05,-.005,p.y)*smoothstep(.012,0.,p.y); c=mix(c,vec4(0,0,0,1),sh*ground*(1.-inb)); }
  o=c*alpha; }`;
  const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(x)); return x; };
  const P = gl.createProgram(); gl.attachShader(P, sh(gl.VERTEX_SHADER, '#version 300 es\nvoid main(){vec2 v=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(v*2.-1.,0,1);}')); gl.attachShader(P, sh(gl.FRAGMENT_SHADER, frag)); gl.linkProgram(P); gl.useProgram(P);
  const U = n => gl.getUniformLocation(P, n), rad = Math.PI / 180;
  // One stride: [moment, thigh angle (forward +), knee bend]. Read off a sprinter: strike, stand, push, fold, drive.
  const LEG = [[0, 32, 18], [.14, 6, 30], [.30, -27, 12], [.44, -22, 78], [.58, 14, 122], [.74, 66, 104], [.88, 58, 46]];
  const cyc = (tab, k, t) => { t = ((t % 1) + 1) % 1; const n = tab.length; let i = 0; while (i < n - 1 && tab[i + 1][0] <= t) i++; const at = j => { const m = ((j % n) + n) % n; return [tab[m][0] + Math.floor(j / n), tab[m][k]]; };
    const [p0, p1, p2, p3] = [at(i - 1), at(i), at(i + 1), at(i + 2)], u = (t - p1[0]) / (p2[0] - p1[0]), m1 = (p2[1] - p0[1]) / (p2[0] - p0[0]) * (p2[0] - p1[0]), m2 = (p3[1] - p1[1]) / (p3[0] - p1[0]) * (p2[0] - p1[0]);
    return (2 * u ** 3 - 3 * u * u + 1) * p1[1] + (u ** 3 - 2 * u * u + u) * m1 + (3 * u * u - 2 * u ** 3) * p2[1] + (u ** 3 - u * u) * m2; };
  function pose(phase, leanDeg) {
    const parts = [], add = (a, b, r1, r2, g, k) => parts.push([a, b, r1, r2, g, k]), go = (p, ang, l) => [p[0] + Math.sin(ang) * l, p[1] - Math.cos(ang) * l], mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const hip = [0, 0], lean = leanDeg * rad, up = (p, l, dx = 0) => [p[0] + Math.sin(lean) * l + Math.cos(lean) * dx, p[1] + Math.cos(lean) * l - Math.sin(lean) * dx];
    const legs = [0, .5].map(o => { const th = cyc(LEG, 1, phase + o) * rad + lean * .15, kn = cyc(LEG, 2, phase + o) * rad, knee = go(hip, th, .45), ank = go(knee, th - kn, .43), s = ((phase + o) % 1 + 1) % 1; const toe = s < .3 ? -35 * Math.max(0, (s - .1) / .2) : -48 * (1 - Math.min(1, (s - .3) / .55)); const fa = th - kn * (s < .3 ? .55 : 1) + Math.PI / 2 + toe * rad * .8; return {th, kn, knee, ank, toe: go(ank, fa, .17), heel: go(ank, fa + Math.PI, .055), fa}; });
    // Torso and head. Group 1.
    const chest = up(hip, .40, .015), neck = up(hip, .555, .02), hl = lean * .35, H = (l, dx) => [neck[0] + Math.sin(hl) * l + Math.cos(hl) * dx, neck[1] + Math.cos(hl) * l - Math.sin(hl) * dx];
    add(up(hip, .0, -.012), up(hip, .20, .0), .118, .094, 1, .07); add(up(hip, .20, 0), chest, .094, .140, 1, .07); add(chest, up(hip, .49, -.005), .138, .088, 1, .05);
    add(neck, H(.11, .02), .056, .05, 1, .05); add(H(.185, .005), H(.215, .022), .096, .092, 2, .03); add(H(.115, .055), H(.13, .082), .040, .026, 2, .035); add(H(.165, .108), H(.178, .100), .010, .020, 2, .02); add(H(.245, -.018), H(.262, .058), .070, .040, 2, .02); add(H(.285, .05), H(.300, .098), .030, .010, 2, .02);
    const shoulder = up(hip, .475, .005);
    [1, 0].forEach((i, n) => { const L = legs[i], g = 3 + n * 2, k = .05;
      const calf = go(mix(L.knee, L.ank, .27), L.th - L.kn - Math.PI / 2, .018);
      add(hip, L.knee, .108, .060, g, k); add(mix(hip, L.knee, .15), mix(hip, L.knee, .62), .104, .092, g, .03); add(L.knee, L.ank, .056, .034, g, k); add(calf, mix(L.knee, L.ank, .62), .060, .038, g, .04); add(L.heel, L.toe, .042, .026, g, .035);
      const a = cyc(LEG, 1, phase + (i ? 0 : .5)), sw = (a - 20) * 1.12 * rad + lean * .5, el = (96 + (a - 20) * .32) * rad, elb = go(shoulder, sw, .29), wr = go(elb, sw + el, .245), G = n ? 7 : 6;
      add(shoulder, elb, .067, .043, G, .04); add(elb, wr, .047, .030, G, .035); add(go(elb, sw + el, .245), go(elb, sw + el + .10, .305), .040, .038, G, .02); });
    parts.sort((a, b) => a[4] - b[4]);
    // Stand him on the ground: lowest foot, with a little float between steps.
    const low = Math.min(...legs.flatMap(L => [L.toe[1] - .026, L.heel[1] - .042])), fl = .05 * Math.max(0, Math.sin((phase * 2 - .62) * 2 * Math.PI)), dy = -low + fl;
    return parts.map(([a, b, ...r]) => [[a[0], a[1] + dy], [b[0], b[1] + dy], ...r]);
  }
  function draw(q) {
    const s = Object.assign({x: 0, y: 0, size: 400, phase: 0, lean: 15, fire: 1, burn: -99, time: 0, mode: 1, body: [.004, .005, .012], rim: [.95, .17, .1], rimAmt: 1, alpha: 1, ground: 0, clear: true}, q), d = canvas.width / canvas.clientWidth;
    gl.viewport(0, 0, canvas.width, canvas.height); if (s.clear) { gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); } gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const m = s.size / 1.72 * d, parts = pose(s.phase, s.lean), A = new Float32Array(N * 4), B = new Float32Array(N * 4); parts.forEach(([a, b, r1, r2, g, k], i) => { A.set([...a, ...b], i * 4); B.set([r1, r2, g, k], i * 4); });
    gl.uniform2f(U('res'), canvas.width, canvas.height); gl.uniform4fv(U('A'), A); gl.uniform4fv(U('B'), B); gl.uniform4f(U('box'), s.x * d, canvas.height - s.y * d, m, 0);
    for (const [k, v] of Object.entries({px: 1 / m, time: s.time, fire: s.fire, burn: s.burn, mode: s.mode, ground: s.ground, rimAmt: s.rimAmt, alpha: s.alpha})) gl.uniform1f(U(k), v);
    gl.uniform3f(U('body'), ...s.body); gl.uniform3f(U('rim'), ...s.rim); gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  return {draw};
};
