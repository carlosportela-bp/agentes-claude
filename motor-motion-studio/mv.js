/* MV: tiny motion kit injected into every Reel page by the engine (own code, proprietary).
   Everything is a pure function of time t (seconds), so every frame renders the same way every time.
   Uses Web Animations (el.animate) for transforms/opacity/filters/clip-paths: the renderer pauses every
   animation and sets currentTime, so delays are absolute times from the start of the video. */
(() => {
  const ticks = [];
  const offsets = new Map();   // el -> {x, y, r} summed every frame (drift + shake add up)
  const off = (e) => { let o = offsets.get(e); if (!o) { o = {x: 0, y: 0, r: 0}; offsets.set(e, o); } return o; };
  const MV = {};
  const css = (strings, ...v) => strings.reduce((a, s, i) => a + s + (i < v.length ? v[i] : ""), "");

  /* ---------- easing ---------- */
  // CSS linear() approximation of a damped spring: overshoot and settle. damping 8 = bouncy, 20 = calm.
  const springX = (damping, stiffness) => {
    const w0 = Math.sqrt(stiffness), zeta = damping / (2 * Math.sqrt(stiffness));
    const wd = w0 * Math.sqrt(Math.max(1e-6, 1 - zeta * zeta));
    return t => zeta < 1 ? 1 - Math.exp(-zeta * w0 * t) * (Math.cos(wd * t) + (zeta * w0 / wd) * Math.sin(wd * t))
                         : 1 - Math.exp(-w0 * t) * (1 + w0 * t);
  };
  // seconds the spring needs to settle (use it as the animation duration)
  MV.springDur = (damping = 14, stiffness = 170) => {
    const x = springX(damping, stiffness);
    let T = 0.1; while (T < 3 && !(Math.abs(1 - x(T)) < 0.003 && Math.abs(1 - x(T + 0.08)) < 0.003)) T += 0.02;
    return T;
  };
  // CSS linear() easing of a damped spring: overshoot and settle. damping 8 = bouncy, 14 = lively, 24 = calm.
  MV.spring = (damping = 14, stiffness = 170, samples = 48) => {
    const x = springX(damping, stiffness), T = MV.springDur(damping, stiffness);
    const pts = []; for (let i = 0; i <= samples; i++) pts.push(x(T * i / samples).toFixed(4));
    return "linear(" + pts.join(",") + ")";
  };
  MV.ease = {
    out: "cubic-bezier(.2,0,0,1)", outBack: "cubic-bezier(.34,1.56,.64,1)", in: "cubic-bezier(.4,0,1,1)",
    inOut: "cubic-bezier(.65,0,.35,1)", expo: "cubic-bezier(.16,1,.3,1)", snap: "cubic-bezier(.7,0,.2,1)",
  };

  /* ---------- core: animate an element at an absolute time ---------- */
  // MV.at(el, t, keyframes, {dur, ease}) ; keyframes like [{transform:"translateY(80px)",opacity:0},{transform:"none",opacity:1}]
  MV.at = (el, t, keyframes, o = {}) => {
    const els = typeof el === "string" ? document.querySelectorAll(el) : (el.length !== undefined ? el : [el]);
    const easing = o.ease || MV.ease.out;
    const dur = o.dur || 0.45;
    [...els].forEach((e, i) => e.animate(keyframes, {delay: (t + (o.stagger || 0) * i) * 1000, duration: dur * 1000,
      easing, fill: o.fill || "both", iterations: o.loop || 1, direction: o.dir || "normal", composite: o.composite || "replace"}));
    return MV;
  };
  // presets
  const P = {
    up: [{transform: "translateY(110%)"}, {transform: "none"}],
    down: [{transform: "translateY(-110%)"}, {transform: "none"}],
    pop: [{transform: "scale(.6)", opacity: 0}, {transform: "none", opacity: 1}],
    fade: [{opacity: 0}, {opacity: 1}],
    blur: [{filter: "blur(24px)", opacity: 0, transform: "scale(1.08)"}, {filter: "blur(0)", opacity: 1, transform: "none"}],
    left: [{transform: "translateX(-120%)"}, {transform: "none"}],
    right: [{transform: "translateX(120%)"}, {transform: "none"}],
    wipe: [{clipPath: "inset(0 100% 0 0)"}, {clipPath: "inset(0 0% 0 0)"}],
    wipeUp: [{clipPath: "inset(100% 0 0 0)"}, {clipPath: "inset(0% 0 0 0)"}],
    tilt: [{transform: "translateY(120%) rotate(9deg)"}, {transform: "none"}],
    stamp: [{transform: "scale(2.4) rotate(-8deg)", opacity: 0}, {transform: "none", opacity: 1}],
  };
  MV.in = (el, t, kind = "up", o = {}) => MV.at(el, t, P[kind] || kind, {ease: MV.spring(o.damping || 14, o.stiffness || 170), dur: MV.springDur(o.damping || 14, o.stiffness || 170), ...o});
  MV.out = (el, t, kind = "fade", o = {}) => MV.at(el, t, [...(P[kind] || kind)].reverse(), {ease: MV.ease.in, dur: o.dur || 0.22, fill: "forwards", ...o});

  /* ---------- scenes: show an element only between t0 and t1 (hard cut by default) ---------- */
  MV.scene = (el, t0, t1) => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    e.style.visibility = "hidden";
    ticks.push(t => { e.style.visibility = (t >= t0 && t < t1) ? "visible" : "hidden"; });
    return e;
  };

  /* ---------- text ---------- */
  // wraps words (or chars) in masked spans: <span class="mv-w"><span>word</span></span>
  MV.split = (el, by = "words") => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    const parts = by === "chars" ? [...e.textContent] : e.textContent.split(/(\s+)/);
    e.innerHTML = parts.map(p => /^\s+$/.test(p) ? p : `<span class="mv-w" style="display:inline-block;overflow:hidden;vertical-align:top;padding:.18em .02em .08em;margin-top:-.18em"><span style="display:inline-block">${p}</span></span>`).join("");
    return [...e.querySelectorAll(".mv-w > span")];
  };
  // reveal words one by one; times = array of seconds (e.g. word starts from WORDS) or a start + stagger
  MV.words = (el, t0, o = {}) => {
    const w = MV.split(el, o.by || "words");
    w.forEach((s, i) => MV.in(s, Array.isArray(o.times) ? o.times[i] : t0 + i * (o.stagger ?? 0.07), o.kind || "up", o));
    return w;
  };
  MV.type = (el, t0, cps = 22) => {   // typewriter with caret
    const e = typeof el === "string" ? document.querySelector(el) : el;
    const full = e.textContent; e.textContent = "";
    ticks.push(t => { const n = Math.max(0, Math.min(full.length, Math.floor((t - t0) * cps)));
      e.textContent = full.slice(0, n) + ((t >= t0 && Math.floor(t * 2.5) % 2 === 0) ? "▍" : ""); });
  };
  MV.counter = (el, t0, dur, from, to, o = {}) => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    const dec = o.decimals ?? 0, sep = o.decimal || ",", pre = o.prefix || "", suf = o.suffix || "";
    ticks.push(t => { const p = Math.max(0, Math.min(1, (t - t0) / dur)), k = 1 - Math.pow(1 - p, 4);
      e.textContent = pre + (from + (to - from) * k).toFixed(dec).replace(".", sep) + suf; });
  };

  /* ---------- camera: move the whole stage ---------- */
  // MV.camera("#stage", [[0,{scale:1}],[2.5,{scale:1.12,x:-40}],[2.6,{scale:1,x:0}]]) ; values interpolate with ease inOut
  MV.camera = (el, keys, ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2) => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    ticks.push(t => {
      let a = keys[0], b = keys[keys.length - 1];
      for (let i = 0; i < keys.length - 1; i++) if (t >= keys[i][0] && t <= keys[i + 1][0]) { a = keys[i]; b = keys[i + 1]; break; }
      const p = b[0] === a[0] ? 1 : ease(Math.max(0, Math.min(1, (t - a[0]) / (b[0] - a[0]))));
      const v = k => (a[1][k] ?? (k === "scale" ? 1 : 0)) + ((b[1][k] ?? (k === "scale" ? 1 : 0)) - (a[1][k] ?? (k === "scale" ? 1 : 0))) * p;
      e.style.transform = `translate(${v("x")}px,${v("y")}px) scale(${v("scale")}) rotate(${v("rot")}deg)`;
    });
  };
  // a small handheld drift (alive, never static). amp in px.
  MV.drift = (el, amp = 6, speed = 0.6) => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    ticks.push(t => { const o = off(e); o.x += Math.sin(t * speed * 2.1) * amp; o.y += Math.cos(t * speed * 1.7) * amp; });
  };
  // shake for a punch moment
  MV.shake = (el, t0, dur = 0.25, amp = 14) => {
    const e = typeof el === "string" ? document.querySelector(el) : el;
    ticks.push(t => { const p = (t - t0) / dur; if (p < 0 || p > 1) return;
      const k = (1 - p) * amp, o = off(e); o.r += Math.sin(p * 40) * k * 0.08; o.x += Math.sin(p * 53) * k; o.y += Math.cos(p * 47) * k; });
  };
  // beat pulse that ADDS to whatever transform the element already has (safe on top of an entrance)
  MV.pulse = (el, t0, t1, beat = 0.5, amount = 0.05) => {
    const els = typeof el === "string" ? document.querySelectorAll(el) : (el.length !== undefined ? el : [el]);
    [...els].forEach(e => e.animate([{transform: "scale(1)"}, {transform: `scale(${1 + amount})`}, {transform: "scale(1)"}],
      {delay: t0 * 1000, duration: beat * 1000, iterations: Math.max(1, Math.round((t1 - t0) / beat)), easing: "ease-out",
       fill: "none", composite: "add"}));
  };

  /* ---------- texture ---------- */
  // film grain overlay that changes every frame (deterministic). opacity .05 to .12.
  MV.grain = (opacity = 0.08) => {
    const PW = window.WIDTH || 1080, PH = window.HEIGHT || 1920, gw = Math.round(PW / 4), gh = Math.round(PH / 4);
    const c = document.createElement("canvas"); c.width = gw; c.height = gh;
    c.style.cssText = css`position:fixed;inset:0;width:${PW}px;height:${PH}px;pointer-events:none;z-index:9999;opacity:${opacity};mix-blend-mode:overlay;image-rendering:pixelated`;
    document.body.appendChild(c); const g = c.getContext("2d"); const img = g.createImageData(gw, gh);
    ticks.push(t => { let s = Math.floor(t * 30) * 9301 + 49297;
      for (let i = 0; i < img.data.length; i += 4) { s = (s * 1103515245 + 12345) & 0x7fffffff; const v = s >> 23;
        img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 255; }
      g.putImageData(img, 0, 0); });
  };

  /* ---------- springs as pure functions of time ---------- */
  const $1 = el => typeof el === "string" ? document.querySelector(el) : el;
  const hexRgb = h => { h = String(h).replace("#", ""); if (h.length === 3) h = [...h].map(c => c + c).join("");
    return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)); };
  // MV.track([[t, value], ...], {damping, stiffness}) -> f(t). Every change of target adds one closed-form spring
  // (a sum of step responses), so a value that changes target many times is still a pure function of time and never
  // jumps. value: a number or an array of numbers. damping 20+ = smooth settle, 14 = tiny overshoot.
  MV.track = (keys, o = {}) => {
    const x = springX(o.damping ?? 22, o.stiffness ?? 170);
    return t => {
      const first = keys[0][1], arr = Array.isArray(first);
      let v = arr ? [...first] : first;
      for (let i = 1; i < keys.length; i++) {
        const [ti, vi] = keys[i]; if (t < ti) break;
        const p = x(t - ti), prev = keys[i - 1][1];
        if (arr) for (let j = 0; j < v.length; j++) v[j] += (vi[j] - prev[j]) * p; else v += (vi - prev) * p;
      }
      return v;
    };
  };
  // carry each property forward so every key has every value the first key set
  const fill = (keys, props) => { let last = {}; return keys.map(([t, s]) => { last = {...last}; props.forEach(p => { if (s[p] !== undefined) last[p] = s[p]; }); return [t, last]; }); };
  // MV.morph(el, [[t, {w, h, r, x, y, s, rot, bg, fg}], ...], {damping, stiffness})
  // ONE element becomes every state (button -> card -> pill -> dot): size, corner radius, position (center, px),
  // scale, rotation, background and text color all ride springs. Never cut, never crossfade: morph.
  // Swap the content inside with MV.scene / MV.in on its children, with its own exit before entry.
  MV.morph = (el, keys, o = {}) => {
    const e = $1(el), props = ["w", "h", "r", "x", "y", "s", "rot", "bg", "fg"];
    const k = fill(keys, props), f0 = k[0][1], tr = {};
    props.forEach(p => { if (f0[p] === undefined) return;
      tr[p] = MV.track(k.map(([t, s]) => [t, (p === "bg" || p === "fg") ? hexRgb(s[p]) : s[p]]), o); });
    e.style.position = e.style.position || "absolute";
    ticks.push(t => {
      const g = p => tr[p] && tr[p](t);
      if (tr.w) e.style.width = Math.max(0, g("w")) + "px"; if (tr.h) e.style.height = Math.max(0, g("h")) + "px";
      if (tr.r) e.style.borderRadius = Math.max(0, g("r")) + "px";
      if (tr.x || tr.y) { e.style.left = ((tr.x ? g("x") : 0) - (tr.w ? Math.max(0, g("w")) : e.offsetWidth) / 2) + "px";
                          e.style.top = ((tr.y ? g("y") : 0) - (tr.h ? Math.max(0, g("h")) : e.offsetHeight) / 2) + "px"; }
      if (tr.s || tr.rot) e.style.transform = `scale(${tr.s ? g("s") : 1}) rotate(${tr.rot ? g("rot") : 0}deg)`;
      if (tr.bg) e.style.background = `rgb(${g("bg").map(Math.round).join(",")})`;
      if (tr.fg) e.style.color = `rgb(${g("fg").map(Math.round).join(",")})`;
    });
    return e;
  };
  // MV.stretch(el, [[t, {x, w}], ...]) a bar or indicator (tabs, toggle knob, underline, progress) whose leading
  // edge springs faster than the trailing one, so it stretches while it travels and settles to its width.
  MV.stretch = (el, keys, o = {}) => {
    const e = $1(el), fast = springX(o.fastDamping ?? 20, o.fast ?? 320), slow = springX(o.slowDamping ?? 22, o.slow ?? 120);
    e.style.position = e.style.position || "absolute";
    ticks.push(t => {
      let L = keys[0][1].x, R = keys[0][1].x + keys[0][1].w;
      for (let i = 1; i < keys.length; i++) {
        const [ti, s] = keys[i]; if (t < ti) break; const pv = keys[i - 1][1];
        const right = s.x > pv.x, dt = t - ti;
        L += (s.x - pv.x) * (right ? slow(dt) : fast(dt));
        R += (s.x + s.w - pv.x - pv.w) * (right ? fast(dt) : slow(dt));
      }
      e.style.left = L + "px"; e.style.width = Math.max(0, R - L) + "px";
    });
    return e;
  };

  /* ---------- cursor that drives the UI ---------- */
  // MV.cursor([[t, x, y], [t, x, y, {click: true}], [t, x, y, {down: true}], [t, x, y, {up: true}]], {parent, size, travel})
  // At time t the tip is at (x, y). It glides there over the last `travel` seconds (ease in-out), presses on clicks
  // (scale .82 + a soft ring) and adds a "tick" sound on each click. Drag: {down} ... moves ... {up}.
  MV.cursor = (keys, o = {}) => {
    const parent = $1(o.parent || "body"), size = o.size || 64, travel = o.travel ?? 0.55;
    const c = document.createElement("div");
    c.style.cssText = css`position:absolute;left:0;top:0;width:${size}px;height:${size}px;z-index:9000;pointer-events:none;transform-origin:8% 6%`;
    c.innerHTML = `<svg viewBox="0 0 32 32" width="${size}" height="${size}"><path d="M5 3l20 11.5-8.6 2.1 4.9 9.2-3.6 1.9-4.9-9.2L6.6 25z" fill="#111" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>`;
    const ring = document.createElement("div");
    ring.style.cssText = css`position:absolute;width:${size}px;height:${size}px;margin:${-size / 2}px 0 0 ${-size / 2}px;border-radius:50%;border:3px solid rgba(0,0,0,.35);z-index:8999;pointer-events:none;opacity:0`;
    parent.appendChild(ring); parent.appendChild(c);
    const io = p => p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
    const clicks = keys.filter(k => k[3] && k[3].click).map(k => k[0]);
    if (o.sound !== false) clicks.forEach(t => MV.sfx(t, "tick"));
    ticks.push(t => {
      let x = keys[0][1], y = keys[0][2];
      for (let i = 1; i < keys.length; i++) { const [ti, xi, yi] = keys[i], [, xp, yp] = keys[i - 1];
        const d = Math.min(travel, ti - keys[i - 1][0]); const p = d <= 0 ? 1 : io(Math.max(0, Math.min(1, (t - (ti - d)) / d)));
        if (t >= ti - d) { x = xp + (xi - xp) * p; y = yp + (yi - yp) * p; } }
      let held = false; for (const k of keys) { if (k[0] > t) break; if (k[3] && k[3].down) held = true; if (k[3] && k[3].up) held = false; }
      const lc = clicks.filter(tc => tc <= t).pop(), sc = lc !== undefined ? t - lc : 9;
      const press = held ? 0.82 : (sc < 0.22 ? 0.82 + 0.18 * (sc / 0.22) : 1);
      c.style.transform = `translate(${x - size * 0.08}px,${y - size * 0.06}px) scale(${press})`;
      ring.style.left = x + "px"; ring.style.top = y + "px";
      ring.style.opacity = sc < 0.45 ? String(0.9 * (1 - sc / 0.45)) : "0";
      ring.style.transform = `scale(${0.4 + 1.4 * Math.min(1, sc / 0.45)})`;
    });
    return c;
  };

  /* ---------- whip: enter already moving, leave accelerating, blur follows speed ---------- */
  // MV.whip(el, t, {from: "right"|"left"|"up"|"down", dist: 700, dur: .55, blur: 26}) fast expo-out entrance with
  // motion blur that fades as it slows. MV.whipOut(el, t, {...}) accelerates away with growing blur.
  const dirXY = (from, d) => ({right: [d, 0], left: [-d, 0], up: [0, -d], down: [0, d]})[from] || [d, 0];
  MV.whip = (el, t, o = {}) => { const [x, y] = dirXY(o.from || "right", o.dist || 700), b = o.blur ?? 26;
    return MV.at(el, t, [{transform: `translate(${x}px,${y}px)`, filter: `blur(${b}px)`, opacity: 0, offset: 0},
      {opacity: 1, offset: 0.15}, {transform: "none", filter: "blur(0px)", opacity: 1}], {dur: o.dur || 0.55, ease: MV.ease.expo, ...o}); };
  MV.whipOut = (el, t, o = {}) => { const [x, y] = dirXY(o.to || "left", o.dist || 700), b = o.blur ?? 26;
    return MV.at(el, t, [{transform: "none", filter: "blur(0px)", opacity: 1}, {opacity: 1, offset: 0.8},
      {transform: `translate(${x}px,${y}px)`, filter: `blur(${b}px)`, opacity: 0}], {dur: o.dur || 0.4, ease: "cubic-bezier(.6,0,.9,.4)", fill: "forwards", ...o}); };
  // beat grid: MV.beat(n) = time of beat n (120 BPM by default, the engine's own music). MV.beat(8.5) = half beat.
  MV.bpm = 120; MV.beatOffset = 0;
  MV.beat = n => MV.beatOffset + n * 60 / MV.bpm;

  /* ---------- liquid glass and halftone ---------- */
  // class "mv-glass" on any panel, bar or pill: frosted blur of what is behind it, bright rim, top sheen, soft lift.
  // Glass disappears on a flat background: put a photo, a slow color wash or shapes behind it.
  const st = document.createElement("style");
  st.textContent = `.mv-glass{background:linear-gradient(180deg,rgba(255,255,255,.34),rgba(255,255,255,.12));
    backdrop-filter:blur(18px) saturate(1.5);-webkit-backdrop-filter:blur(18px) saturate(1.5);
    border:1.5px solid rgba(255,255,255,.55);box-shadow:inset 0 1.5px 0 rgba(255,255,255,.8),inset 0 -10px 24px rgba(255,255,255,.08),0 24px 60px rgba(0,0,0,.18)}
    .mv-glass.dark{background:linear-gradient(180deg,rgba(255,255,255,.14),rgba(255,255,255,.04));border-color:rgba(255,255,255,.22)}`;
  const addSt = () => (document.head || document.documentElement).appendChild(st);
  if (document.documentElement) addSt(); else document.addEventListener("DOMContentLoaded", addSt);
  // MV.halftone(canvasOrSelector, {cell, color, focus: t => [x, y], radius, min, max, t0, t1})
  // a grid of dots whose size grows near a moving focus point (a dot, a cursor, a product): texture with a reason.
  MV.halftone = (cv, o = {}) => {
    const c = $1(cv), g = c.getContext("2d"), cell = o.cell || 36, R = o.radius || 420, mn = o.min ?? 1, mx = o.max ?? cell * 0.46;
    ticks.push(t => {
      g.clearRect(0, 0, c.width, c.height);
      if ((o.t0 !== undefined && t < o.t0) || (o.t1 !== undefined && t > o.t1)) return;
      const [fx, fy] = o.focus ? o.focus(t) : [c.width / 2, c.height / 2]; g.fillStyle = o.color || "#111";
      for (let y = cell / 2; y < c.height; y += cell) for (let x = cell / 2; x < c.width; x += cell) {
        const d = Math.hypot(x - fx, y - fy), k = Math.max(0, 1 - d / R), r = mn + (mx - mn) * k * k * (3 - 2 * k);
        if (r > 0.3) { g.beginPath(); g.arc(x, y, r, 0, 6.2832); g.fill(); } }
    });
  };

  /* ---------- sound cues (the engine mixes them) ---------- */
  // key: true marks the big moments (the engine's music makes room for them; keep it to 3-8 per video)
  MV.sfx = (t, kind, o = {}) => { (window.SFX = window.SFX || []).push(o.key ? [t, kind, 1] : [t, kind]); return MV; };

  /* ---------- helpers ---------- */
  MV.$ = s => document.querySelector(s); MV.$$ = s => [...document.querySelectorAll(s)];
  MV.onFrame = fn => ticks.push(fn);   // fn(t) every frame
  MV.__tick = t => {
    for (const o of offsets.values()) { o.x = 0; o.y = 0; o.r = 0; }
    for (const f of ticks) { try { f(t); } catch (e) { console.error(e); } }
    for (const [e, o] of offsets) { e.style.translate = (o.x || o.y) ? `${o.x}px ${o.y}px` : ""; e.style.rotate = o.r ? `${o.r}deg` : ""; }
  };
  window.MV = MV;
})();
