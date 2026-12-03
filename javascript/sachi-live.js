/* Sachi "live" animation.
 *
 * Eight painted depth layers (images/sachi-live/atlas.png) are drawn as
 * deforming meshes. Every motion is a closed-form function of the loop time,
 * so any moment of the 20 second loop can be rendered directly (seeking,
 * GIF export) and the loop closes exactly.
 *
 * Coordinates are ART pixels: the 708 x 970 crop of the illustration.
 * "Left" and "right" always mean screen left/right.
 */
(function (scope, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else scope.SachiLive = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  const DURATION = 20;
  const PADDING = 64;              // transparent border around the art, for hair that swings past it
  const DEFAULTS = { hair: 1, face: 1, shirt: 1, wind: 1, speed: 1, fps: 60 };
  const TAU = Math.PI * 2;
  const TABLE = 1024;              // samples per loop in the spring response tables
  const HARMONICS = 64;            // 3.2 Hz: more than hair or cloth can follow

  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const phase = time => ((time % DURATION) + DURATION) % DURATION;
  const smooth = u => u * u * (3 - 2 * u);
  const smoother = u => u * u * u * (u * (u * 6 - 15) + 10);
  const sstep = (a, b, v) => smooth(clamp((v - a) / (b - a), 0, 1));
  const ramp = (a, b, v, power) => Math.pow(clamp((v - a) / (b - a), 0, 1), power);
  // Two strengths that multiply (how hard the wind blows x how much the hair
  // gives). Past 100 % the product grows at a third of the rate, so both
  // sliders at their maximum mean a storm, not hair leaving the picture.
  const drive = (a, b) => { const g = a * b; return g <= 1 ? g : 1 + (g - 1) * .36; };
  // A sine that is zero at the loop seam, so the loop starts from the rest pose.
  const wave = (time, cycles, shift) => Math.sin(TAU * cycles * time / DURATION + shift) - Math.sin(shift);

  function options(values = {}, base = DEFAULTS) {
    const result = { ...base };
    for (const key of Object.keys(DEFAULTS)) {
      if (typeof values[key] !== 'number' || !Number.isFinite(values[key])) continue;
      const min = key === 'speed' ? .1 : key === 'fps' ? 1 : 0;
      const max = key === 'fps' ? 120 : key === 'speed' ? 2 : 1.5;
      result[key] = clamp(values[key], min, max);
    }
    return result;
  }

  /* ---------------------------------------------------------------- timing */

  // [start, closing, held shut, opening] in seconds. The first, fifth and
  // seventh are flinches as a gust arrives; the pair near seven seconds is a
  // double blink whose second beat is quicker.
  const BLINKS = [[1, .07, .05, .2], [3.6, .085, .035, .17], [6.9, .08, .03, .15], [7.27, .07, .02, .14], [8.86, .075, .04, .18], [11.8, .09, .04, .18], [14.6, .075, .035, .17], [18.7, .08, .03, .16]];
  function blinkAt(time) {
    const t = phase(time);
    for (const [start, close, hold, open] of BLINKS) {
      const d = t - start;
      if (d < 0 || d > close + hold + open) continue;
      if (d < close) { const u = d / close; return u * u * (2 - u); }      // the lid accelerates as it falls
      if (d < close + hold) return 1;
      const u = (d - close - hold) / open;
      return 1 - smooth(u) * (2 - smooth(u));                              // and eases back open
    }
    return 0;
  }

  // Five breaths per loop; inhaling takes 42 % of each. Depths differ a
  // little so the rhythm does not read as mechanical.
  const BREATH_DEPTH = [1, .9, 1.06, .93, 1];
  function breathAt(time) {
    const t = phase(time), length = DURATION / BREATH_DEPTH.length;
    const index = Math.min(BREATH_DEPTH.length - 1, Math.floor(t / length)), u = t / length - index;
    return BREATH_DEPTH[index] * (u < .42 ? smoother(u / .42) : 1 - smoother((u - .42) / .58));
  }

  // Gusts blow toward screen left: [start, rise, hold, fall, strength]. Each
  // arrives abruptly, blows hard for a moment and dies away slowly.
  const GUSTS = [[.8, .4, 1.7, 2, 1], [8.6, .55, 1, 1.9, .85], [14.4, .4, .6, 1.5, .62]];
  const SURGE = [.15, 4.4];
  function gustAt(time) {
    const t = phase(time);
    let gust = 0;
    for (const [start, rise, hold, fall, strength] of GUSTS) {
      const d = t - start;
      if (d < 0 || d >= rise + hold + fall) continue;
      gust += strength * (d < rise ? smoother(d / rise) : d < rise + hold ? 1 : 1 - smoother((d - rise - hold) / fall));
    }
    // Wind is never steady while it blows: it surges at about the pace the
    // long hair swings at, with quicker buffets on top.
    return gust * (1 + SURGE[0] * Math.sin(TAU * 13 * t / DURATION + SURGE[1]) + .09 * Math.sin(TAU * 17 * t / DURATION + .4) + .1 * Math.sin(TAU * 29 * t / DURATION + 2.1));
  }
  // She narrows her eyes while a gust blows in her face: quickly as it
  // arrives, a little less once she is used to it, and relaxing as it eases.
  // 0..1 of SQUINT.
  const SQUINT = .3;
  function squintAt(time) {
    const t = phase(time);
    let squint = 0;
    for (const [start, rise, hold, , strength] of GUSTS) {
      const d = t - start - .1, held = rise + hold - .15;
      if (d < 0 || d >= .28 + held + .7) continue;
      squint = Math.max(squint, strength * (d < .28 ? smooth(d / .28)
        : d < .28 + held ? 1 - .35 * smooth((d - .28) / held) : .65 * (1 - smooth((d - .28 - held) / .7))));
    }
    return squint;
  }
  // The air is never quite still either. Between gusts it drifts, and now and
  // then a light puff lifts the hair for a moment: [start, rise, fall, strength].
  const PUFFS = [[5.7, .45, 1.3, 2.2], [12.5, .4, 1.1, 1.8], [17.3, .4, 1, 1.5]];
  function idleAt(time) {
    const t = phase(time);
    let air = .5 * wave(t, 2, .4) + .3 * wave(t, 3, 2.2) + .25 * wave(t, 5, 1) + .3 * wave(t, 7, 3.3) + .2 * wave(t, 11, 5.1);
    for (const [start, rise, fall, strength] of PUFFS) {
      const d = t - start;
      if (d > 0 && d < rise + fall) air += strength * (d < rise ? smoother(d / rise) : 1 - smoother((d - rise) / fall));
    }
    return air;
  }
  const BREEZE = .45;   // how much the hair keeps swaying in that air, as a share of its flutter in a gust
  const WHIP = 1.3;     // the wave a gust sends down a strand, against its quick trembling
  // Moments that between them show everything the loop shows: rest, each
  // gust at full strength, the eyes shut, and the calm in between. (Used to
  // pick the colours of an exported GIF.)
  const KEY_TIMES = [0, 5, 13, 17,
    ...GUSTS.map(([start, rise, hold]) => start + rise + hold / 2),
    ...BLINKS.filter((_, index) => index % 2 === 0).map(([start, close, hold]) => start + close + hold / 2)].sort((a, b) => a - b);

  /* ------------------------------------------------- spring-filtered wind */

  // Hair does not copy the wind, it answers it: late, with overshoot, and it
  // settles. Each strand is a damped spring driven by the wind signal. For a
  // periodic drive the answer is exact in the frequency domain, which keeps
  // the motion a pure function of time (no simulation state to lose on seek).
  const SPRINGS = {
    lock: [.62, .3], far: [.52, .3], wisp: [.95, .36], bang: [1.25, .42], bob: [.8, .38], cloth: [1.1, .55], envelope: [1.3, 1],
    head: [.75, .6], lean: [.5, .75],
  };
  let tables = null;
  function responseTables() {
    if (tables) return tables;
    const cos = new Float64Array(TABLE), sin = new Float64Array(TABLE);
    for (let n = 0; n < TABLE; n++) { cos[n] = Math.cos(TAU * n / TABLE); sin[n] = Math.sin(TAU * n / TABLE); }
    const spectrum = signal => {
      const re = new Float64Array(HARMONICS + 1), im = new Float64Array(HARMONICS + 1);
      for (let k = 0; k <= HARMONICS; k++) {
        let a = 0, b = 0;
        for (let n = 0; n < TABLE; n++) { const i = (k * n) % TABLE; a += signal[n] * cos[i]; b -= signal[n] * sin[i]; }
        re[k] = a / TABLE; im[k] = b / TABLE;
      }
      return { re, im };
    };
    const respond = (spec, [frequency, damping]) => {
      const out = new Float32Array(TABLE + 1), raw = new Float64Array(TABLE);
      for (let k = 0; k <= HARMONICS; k++) {
        const w = k / DURATION / frequency, real = 1 - w * w, imaginary = 2 * damping * w, size = real * real + imaginary * imaginary;
        const hr = real / size, hi = -imaginary / size;
        const cr = (spec.re[k] * hr - spec.im[k] * hi) * (k ? 2 : 1), ci = (spec.re[k] * hi + spec.im[k] * hr) * (k ? 2 : 1);
        for (let n = 0; n < TABLE; n++) { const i = (k * n) % TABLE; raw[n] += cr * cos[i] - ci * sin[i]; }
      }
      // Start the loop from rest; the residue is far below a tenth of a pixel.
      for (let n = 0; n < TABLE; n++) out[n] = raw[n] - raw[0];
      out[TABLE] = out[0];
      return out;
    };
    const sampleSignal = fn => Float64Array.from({ length: TABLE }, (_, n) => fn(n * DURATION / TABLE));
    const gust = spectrum(sampleSignal(gustAt)), idle = spectrum(sampleSignal(idleAt));
    tables = {};
    for (const [name, spring] of Object.entries(SPRINGS)) tables[name] = { gust: respond(gust, spring), idle: respond(idle, spring) };
    return tables;
  }
  function lookup(table, time) {
    const position = phase(time) * TABLE / DURATION, index = Math.floor(position), fraction = position - index;
    return table[index] + (table[index + 1] - table[index]) * fraction;
  }

  /* ------------------------------------------------------------------ rig */

  const HEAD_PIVOT = [322, 628];   // where the skull sits on the neck
  // Strands: which spring answers the wind, and the direction it pushes.
  const STRANDS = [
    { name: 'lockR', spring: 'lock', dir: [-1, 0], lift: .1, idle: .14 },
    { name: 'lockL', spring: 'far', dir: [-1, 0], lift: .09, idle: .14 },
    { name: 'wisp', spring: 'wisp', dir: [-1, 0], lift: .08, idle: .16 },
    { name: 'bang', spring: 'bang', dir: [-1, 0], lift: .16, idle: .22 },
    { name: 'bob', spring: 'bob', dir: [-1, 0], lift: .1, idle: .16 },
  ];
  const STRAND = Object.fromEntries(STRANDS.map((strand, index) => [strand.name, index]));
  const lockRSwing = y => 40 * ramp(215, 705, y, 2);
  const lockRLag = y => .05 + .22 * ramp(215, 705, y, 1);
  // How much the features slide over the skull when the head turns a little:
  // full in the middle of the face, nothing at its outline.
  function parallax(x, y) {
    const dx = (x - 255) / 152, dy = (y - 425) / 205, d = dx * dx + dy * dy;
    return d >= 1 ? 0 : 1 - d * d;
  }
  // Per-vertex weights. Fields: head (follows the skull), body (follows the
  // breathing torso), par (feature parallax), up to two strand influences
  // [strand, pixels, delay in seconds], flutter [pixels, phase], cloth
  // [pixels, phase] for the ripples that run through the fabric. Flutter is
  // the part of a strand's motion that travels along it: the phase grows
  // toward the tip, so a wave runs down the hair instead of the whole strand
  // swinging as one piece.
  const BIND = {
    back(x, y) { const s = ramp(380, 615, y, 1); return { head: 1, a: [STRAND.bob, 14 * Math.pow(s, 1.6), .1 + .16 * s], flutter: [2 * s * s, 4 * s + 3.4] }; },
    // The far lock is the last thing the wind reaches.
    lockL(x, y) { const s = ramp(300, 740, y, 1); return { head: 1, a: [STRAND.lockL, 36 * Math.pow(s, 1.8), .16 + .22 * s], flutter: [3.2 * ramp(340, 740, y, 1.7), 5 * s + 1.9] }; },
    neck(x, y) { const head = 1 - sstep(600, 700, y); return { head, body: 1 - head }; },
    face(x, y) { return { head: 1, par: parallax(x, y) }; },
    wisp(x, y) { const s = ramp(428, 636, y, 1); return { head: 1, a: [STRAND.wisp, 24 * Math.pow(s, 1.5), .1 + .12 * s], b: [STRAND.lockR, lockRSwing(428), lockRLag(428)], flutter: [1.8 * s * s, 4 * s] }; },
    lockR(x, y) { const s = ramp(215, 705, y, 1); return { head: 1, a: [STRAND.lockR, lockRSwing(y), lockRLag(y)], flutter: [3.4 * ramp(300, 705, y, 1.7), 5 * s] }; },
    top(x, y) {
      // Fringe tips over the forehead, and the longer strands on the far side.
      const side = 1 - sstep(130, 170, x), reach = 8 + 6 * side;
      const s = ramp(190 + 15 * side, 300 + 35 * side, y, 1) * (1 - sstep(430, 475, x));
      return { head: 1, a: [STRAND.bang, reach * Math.pow(s, 1.5), .02 + .28 * (1 - x / 708) + .05 * s], flutter: [1.8 * s * s, 3 * s + x / 45] };
    },
    // Fabric is pinned along the lower edge of the artwork and free at the hood.
    body(x, y) { return { body: 1, cloth: [2.4 * sstep(960, 790, y) * (.65 + .35 * sstep(708, 150, x)), (708 - x) * .03 + y * .014] }; },
  };
  const STRIDE = 15;   // x, y, head, body, par, strandA, pxA, lagA, strandB, pxB, lagB, flutterPx, flutterPhase, clothPx, clothPhase

  /* --------------------------------------------------------------- meshes */

  // Build a mesh for one sprite: vertices on the atlas' global cell grid
  // (clamped to the sprite's rectangle), two triangles per painted cell.
  function buildMesh(box, cells, cell, bind, step = 1) {
    const size = cell * step, ids = new Map(), points = [], uv = [], quads = [], triangles = [];
    const vertex = (col, row) => {
      const key = col + ',' + row;
      let id = ids.get(key);
      if (id === undefined) {
        const x = clamp(col * size, box[0], box[2]), y = clamp(row * size, box[1], box[3]);
        id = points.length / 2; ids.set(key, id); points.push(x, y); uv.push(x - box[0], y - box[1]);
      }
      return id;
    };
    const filled = new Set();
    cells.runs.forEach((runs, index) => {
      for (let i = 0; i < runs.length; i += 2) for (let col = runs[i]; col < runs[i + 1]; col++) filled.add(Math.floor(col / step) + ',' + Math.floor((cells.row + index) / step));
    });
    for (const key of filled) {
      const [col, row] = key.split(',').map(Number);
      const a = vertex(col, row), b = vertex(col + 1, row), c = vertex(col, row + 1), d = vertex(col + 1, row + 1);
      quads.push(a, b, c, d); triangles.push(a, b, c, b, d, c);
    }
    const count = points.length / 2, rig = new Float32Array(count * STRIDE);
    for (let i = 0; i < count; i++) {
      const x = points[i * 2], y = points[i * 2 + 1], w = bind(x, y), o = i * STRIDE;
      rig[o] = x; rig[o + 1] = y; rig[o + 2] = w.head || 0; rig[o + 3] = w.body || 0; rig[o + 4] = w.par || 0;
      if (w.a) { rig[o + 5] = w.a[0]; rig[o + 6] = w.a[1]; rig[o + 7] = w.a[2]; }
      if (w.b) { rig[o + 8] = w.b[0]; rig[o + 9] = w.b[1]; rig[o + 10] = w.b[2]; }
      if (w.flutter) { rig[o + 11] = w.flutter[0]; rig[o + 12] = w.flutter[1]; }
      if (w.cloth) { rig[o + 13] = w.cloth[0]; rig[o + 14] = w.cloth[1]; }
    }
    return { count, rig, uv: new Float32Array(uv), quads: new Uint16Array(quads), triangles: new Uint16Array(triangles), positions: new Float32Array(count * 2) };
  }
  function buildMeshes(atlas, step = 1) {
    const meshes = [];
    for (const layer of atlas.layers) {
      meshes.push({ name: layer.name, origin: layer.at, ...buildMesh(layer.box, layer.cells, atlas.cell, BIND[layer.name], step) });
      if (layer.name !== 'face') continue;
      for (const side of ['left', 'right']) {
        // Blink frames ride on the face: same weights, their own small mesh.
        const eye = atlas.eyes[side], box = eye.box, cell = atlas.cell;
        const runs = [];
        for (let row = Math.floor(box[1] / cell); row < Math.ceil(box[3] / cell); row++) runs.push([Math.floor(box[0] / cell), Math.ceil(box[2] / cell)]);
        meshes.push({ name: 'eye-' + side, eye: side, frames: eye.frames, origin: eye.frames[0], ...buildMesh(box, { row: Math.floor(box[1] / cell), runs }, cell, BIND.face, step) });
      }
    }
    return meshes;
  }

  /* --------------------------------------------------------------- motion */

  // Everything that depends on time alone.
  function sample(time, settings = DEFAULTS, rest = false) {
    const config = options(settings), t = phase(time);
    if (rest) return { time: t, rest: true, active: false, blink: 0, breath: 0, headBreath: 0, angle: 0, headX: 0, headY: 0, yaw: 0, pitch: 0, lean: 0, cloth: 0, settle: 0, breeze: 0, config };
    const face = config.face, shirt = config.shirt, table = responseTables();
    // A gust leans on her: the head gives way a little and she turns from it,
    // the shoulders sway, and the fabric starts to ripple.
    const push = lookup(table.head.gust, t) * drive(config.wind, face);
    return {
      time: t, rest: false, config,
      active: config.hair + face + shirt > 0,
      blink: face > 0 ? Math.max(blinkAt(t), SQUINT * squintAt(t) * Math.min(1.2, config.wind)) : 0,
      breath: breathAt(t) * shirt,
      headBreath: breathAt(t - .12) * shirt,           // the head follows the shoulders a moment later
      // (the slow terms are a drift; the quicker ones are the small movements of someone standing still)
      angle: ((.3 * wave(t, 1, .6) + .16 * wave(t, 2, 2.1) + .05 * wave(t, 3, 4) + .24 * wave(t, 4, 3.14) + .12 * wave(t, 7, 0)) * face - .85 * push) * Math.PI / 180,
      headX: (.7 * wave(t, 1, 1.9) + .3 * wave(t, 3, .7) + .45 * wave(t, 5, 0)) * face - 1.6 * push,
      headY: (.45 * wave(t, 2, .4) + .2 * wave(t, 3, 2.6) + .25 * wave(t, 6, 3.14)) * face + .5 * push,
      yaw: (.9 * wave(t, 1, 3.4) + .5 * wave(t, 2, 5.2) + .5 * wave(t, 4, 3.14) + .3 * wave(t, 6, 0)) * face - 1.2 * push,
      pitch: (.5 * wave(t, 2, 1.1) + .25 * wave(t, 3, 3.9) + .3 * wave(t, 5, 3.14)) * face + .6 * push,
      // She shifts her weight a little all the time; a gust leans on her.
      lean: (.4 * Math.sin(TAU * 5 * t / DURATION) - .7 * Math.sin(TAU * 3 * t / DURATION)) * shirt - 2.6 * lookup(table.lean.gust, t) * drive(config.wind, shirt),
      cloth: Math.max(0, lookup(table.envelope.gust, t)) * drive(config.wind, shirt),
      // Hair further down a strand answers later, so at the seam of the loop
      // it is still a fraction of a pixel away from where it hangs at rest:
      // it settles over the last moments and sets off again from the artwork.
      settle: smooth(Math.min(1, Math.min(t, DURATION - t) / .6)),
      // The sway of the hair in the breeze comes and goes too.
      breeze: BREEZE * config.hair * smooth(Math.min(1, Math.min(t, DURATION - t) / 1.2)) * (1 + .4 * Math.sin(TAU * 3 * t / DURATION + 1)),
    };
  }

  // Write deformed vertex positions (art pixels) into mesh.positions.
  function deform(mesh, state) {
    const { rig, positions, count } = mesh;
    if (state.rest) { for (let i = 0; i < count; i++) { positions[i * 2] = rig[i * STRIDE]; positions[i * 2 + 1] = rig[i * STRIDE + 1]; } return positions; }
    const config = state.config, t = state.time, table = responseTables();
    const hair = config.hair, blown = drive(config.wind, hair);
    const cos = Math.cos(state.angle), sin = Math.sin(state.angle), [px, py] = HEAD_PIVOT;
    const headY = state.headY - 1.05 * state.headBreath;
    for (let i = 0; i < count; i++) {
      const o = i * STRIDE, x = rig[o], y = rig[o + 1];
      let lx = x, ly = y;
      // Strand swing, in the head's own frame.
      for (let slot = 5; slot <= 8; slot += 3) {
        const reach = rig[o + slot + 1];
        if (!reach) continue;
        const strand = STRANDS[rig[o + slot]], response = table[strand.spring];
        const at = t - rig[o + slot + 2];
        const swing = state.settle * reach * (blown * lookup(response.gust, at) + hair * strand.idle * lookup(response.idle, at));
        lx += strand.dir[0] * swing; ly += strand.dir[1] * swing - strand.lift * Math.abs(swing);
      }
      const flutter = rig[o + 11];
      if (flutter) {
        // In a gust: quick trembling, and a slower wave that runs down the
        // strand. In the breeze between gusts: a slight, slow sway.
        const at = t - rig[o + 7], env = Math.max(0, lookup(table.envelope.gust, at)) * blown, shift = rig[o + 12], w = TAU * at / DURATION;
        lx += flutter * (env * (.6 * (Math.sin(47 * w - shift) + .5 * Math.sin(71 * w - 1.7 * shift + 1))
          + WHIP * (Math.sin(27 * w - .8 * shift + 2.2) + .6 * Math.sin(35 * w - 1.2 * shift + .3)))
          + state.breeze * (Math.sin(11 * w - .6 * shift + 1) + .7 * Math.sin(17 * w - .9 * shift + 4)));
      }
      const par = rig[o + 4];
      if (par) { lx += 1.5 * par * state.yaw; ly += .8 * par * state.pitch; }
      // Fabric: ripples that travel downwind while a gust blows, on top of being pressed that way.
      const cloth = rig[o + 13];
      if (cloth && state.cloth) {
        const shift = rig[o + 14], a = TAU * 37 * t / DURATION - shift, b = TAU * 59 * t / DURATION - 1.7 * shift + 1.1;
        lx -= cloth * state.cloth * (.5 + .8 * Math.sin(a) + .45 * Math.sin(b));
        ly += cloth * state.cloth * (.45 * Math.cos(a) + .25 * Math.cos(b + .6));
      }
      // Head: a small roll about the neck plus a drift; body: breathing and
      // a sway with the wind that the head rides on.
      const head = rig[o + 2], body = rig[o + 3];
      let ox = lx, oy = ly;
      if (head) {
        const rx = lx - px, ry = ly - py;
        ox += head * (px + rx * cos - ry * sin + state.headX + state.lean - lx);
        oy += head * (py + rx * sin + ry * cos + headY - ly);
      }
      if (body) {
        const free = sstep(970, 720, y), lift = free * state.breath;   // nothing moves at the bottom edge of the art
        ox += body * (.0035 * (x - 420) * lift + state.lean * free); oy -= body * 1.9 * lift;
      }
      positions[i * 2] = ox; positions[i * 2 + 1] = oy;
    }
    return positions;
  }
  // Blink frame for a closure in 0..1: 0 = the face layer itself.
  const blinkFrame = (closure, frames) => Math.round(clamp(closure, 0, 1) * frames);

  /* ------------------------------------------------------------ renderers */

  const VERTEX = 'attribute vec2 aPosition;attribute vec2 aUv;uniform vec2 uView;uniform vec2 uOffset;uniform vec2 uOrigin;varying vec2 vUv;' +
    'void main(){vUv=aUv+uOrigin;vec2 p=(aPosition+uOffset)/uView*2.0-1.0;gl_Position=vec4(p.x,-p.y,0.0,1.0);}';
  // Catmull-Rom reconstruction (nine bilinear taps). Plain bilinear filtering
  // softens the drawing whenever a layer sits between two pixels, so slow
  // motion would make the line art pulse between sharp and soft.
  const FRAGMENT = 'precision highp float;uniform sampler2D uTexture;uniform vec2 uSize;varying vec2 vUv;' +
    'void main(){vec2 c=floor(vUv-0.5)+0.5;vec2 f=vUv-c;' +
    'vec2 w0=f*(-0.5+f*(1.0-0.5*f));vec2 w1=1.0+f*f*(-2.5+1.5*f);vec2 w2=f*(0.5+f*(2.0-1.5*f));vec2 w3=f*f*(-0.5+0.5*f);' +
    'vec2 w12=w1+w2;vec2 t0=(c-1.0)/uSize;vec2 t3=(c+2.0)/uSize;vec2 t12=(c+w2/w12)/uSize;' +
    'vec4 s=texture2D(uTexture,vec2(t0.x,t0.y))*w0.x*w0.y+texture2D(uTexture,vec2(t12.x,t0.y))*w12.x*w0.y+texture2D(uTexture,vec2(t3.x,t0.y))*w3.x*w0.y' +
    '+texture2D(uTexture,vec2(t0.x,t12.y))*w0.x*w12.y+texture2D(uTexture,vec2(t12.x,t12.y))*w12.x*w12.y+texture2D(uTexture,vec2(t3.x,t12.y))*w3.x*w12.y' +
    '+texture2D(uTexture,vec2(t0.x,t3.y))*w0.x*w3.y+texture2D(uTexture,vec2(t12.x,t3.y))*w12.x*w3.y+texture2D(uTexture,vec2(t3.x,t3.y))*w3.x*w3.y;' +
    // The filter overshoots beside a hard edge. Where coverage comes out above
    // one, scale the colour back with it: clamping coverage alone would
    // leave the colour a few percent too bright and draw a pale line along
    // every edge where two layers of the same colour overlap.
    's/=max(s.a,1.0);s=clamp(s,0.0,1.0);s.rgb=min(s.rgb,vec3(s.a));gl_FragColor=s;}';

  class GLRenderer {
    constructor(canvas, image, atlas, meshes) {
      const attributes = { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: false };
      const gl = canvas.getContext('webgl', attributes) || canvas.getContext('experimental-webgl', attributes);
      if (!gl) throw new Error('WebGL is unavailable.');
      if (gl.getParameter(gl.MAX_TEXTURE_SIZE) < Math.max(...atlas.size)) throw new Error('The layer atlas is larger than this GPU allows.');
      Object.assign(this, { gl, canvas, image, atlas, meshes, lost: false });
      this.setup();
    }
    setup() {
      const gl = this.gl;
      const compile = (type, source) => {
        const shader = gl.createShader(type); gl.shaderSource(shader, source); gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) || 'Shader failed to compile.');
        return shader;
      };
      const program = gl.createProgram();
      gl.attachShader(program, compile(gl.VERTEX_SHADER, VERTEX)); gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAGMENT)); gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || 'Shader failed to link.');
      gl.useProgram(program);
      this.locations = { position: gl.getAttribLocation(program, 'aPosition'), uv: gl.getAttribLocation(program, 'aUv') };
      for (const name of ['uView', 'uOffset', 'uOrigin', 'uSize', 'uTexture']) this.locations[name] = gl.getUniformLocation(program, name);
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, this.image);
      for (const [key, value] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, key, value);
      gl.uniform1i(this.locations.uTexture, 0);
      gl.uniform2f(this.locations.uSize, this.atlas.size[0], this.atlas.size[1]);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.disable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE);
      gl.enableVertexAttribArray(this.locations.position); gl.enableVertexAttribArray(this.locations.uv);
      this.buffers = this.meshes.map(mesh => {
        const position = gl.createBuffer(), uv = gl.createBuffer(), index = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, position); gl.bufferData(gl.ARRAY_BUFFER, mesh.positions, gl.DYNAMIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, uv); gl.bufferData(gl.ARRAY_BUFFER, mesh.uv, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, index); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.triangles, gl.STATIC_DRAW);
        return { position, uv, index };
      });
    }
    // view: [width, height] of the canvas in art pixels; offset: where the art starts in it.
    draw(list, view, offset) {
      const gl = this.gl;
      if (this.lost) return;
      gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(this.locations.uView, view[0], view[1]); gl.uniform2f(this.locations.uOffset, offset[0], offset[1]);
      for (const { index, origin } of list) {
        const mesh = this.meshes[index], buffer = this.buffers[index];
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer.position); gl.bufferSubData(gl.ARRAY_BUFFER, 0, mesh.positions);
        gl.vertexAttribPointer(this.locations.position, 2, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer.uv); gl.vertexAttribPointer(this.locations.uv, 2, gl.FLOAT, false, 0, 0);
        gl.uniform2f(this.locations.uOrigin, origin[0], origin[1]);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffer.index);
        gl.drawElements(gl.TRIANGLES, mesh.triangles.length, gl.UNSIGNED_SHORT, 0);
      }
    }
    destroy() { const lose = this.gl.getExtension('WEBGL_lose_context'); if (lose && !this.lost) lose.loseContext(); }
  }

  // Without WebGL every mesh cell is drawn as one affine tile. Coarser and
  // softer than the GPU path, but the same motion.
  class CanvasRenderer {
    constructor(canvas, image, atlas, meshes) {
      const context = canvas.getContext('2d');
      if (!context) throw new Error('Canvas rendering is unavailable.');
      Object.assign(this, { context, canvas, image, atlas, meshes });
    }
    draw(list, view, offset) {
      const ctx = this.context, scale = this.canvas.width / view[0], image = this.image, grow = .6;
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
      ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
      for (const { index, origin } of list) {
        const { positions: p, uv, quads } = this.meshes[index];
        for (let q = 0; q < quads.length; q += 4) {
          const a = quads[q] * 2, b = quads[q + 1] * 2, c = quads[q + 2] * 2, d = quads[q + 3] * 2;
          const w = uv[b] - uv[a], h = uv[c + 1] - uv[a + 1];
          if (w <= 0 || h <= 0) continue;
          // Average the opposite edges: the best single affine map for the cell.
          const ax = (p[b] - p[a] + p[d] - p[c]) / (2 * w), ay = (p[b + 1] - p[a + 1] + p[d + 1] - p[c + 1]) / (2 * w);
          const bx = (p[c] - p[a] + p[d] - p[b]) / (2 * h), by = (p[c + 1] - p[a + 1] + p[d + 1] - p[b + 1]) / (2 * h);
          const cx = (p[a] + p[b] + p[c] + p[d]) / 4 - ax * w / 2 - bx * h / 2, cy = (p[a + 1] + p[b + 1] + p[c + 1] + p[d + 1]) / 4 - ay * w / 2 - by * h / 2;
          ctx.setTransform(ax * scale, ay * scale, bx * scale, by * scale, (cx + offset[0]) * scale, (cy + offset[1]) * scale);
          ctx.drawImage(image, origin[0] + uv[a] - grow, origin[1] + uv[a + 1] - grow, w + 2 * grow, h + 2 * grow, -grow, -grow, w + 2 * grow, h + 2 * grow);
        }
      }
      ctx.setTransform(1, 0, 0, 1, 0, 0);
    }
    destroy() {}
  }

  /* --------------------------------------------------------------- player */

  class Player {
    // settings: hair, face, shirt, wind, speed, fps, plus
    //   framing 'art' (default) or 'wallpaper' (the full 1920 x 1080 frame),
    //   padding (transparent border, art pixels), resolution (backing-store
    //   scale, 1 = one canvas pixel per art pixel), renderer 'canvas' to skip
    //   WebGL, imageUrl to override the atlas image.
    constructor(canvas, atlas, settings = {}) {
      this.canvas = canvas; this.atlas = atlas;
      this.settings = options(settings); this.time = 0; this.playing = false; this.ready = false; this.atRest = true;
      this.reasons = new Set(); this.handle = 0; this.last = null; this.lastPaint = null; this.destroyed = false;
      this.framing = settings.framing === 'wallpaper' ? 'wallpaper' : 'art';
      this.padding = Number.isFinite(settings.padding) ? clamp(settings.padding, 0, 160) : PADDING;
      this.resolution = Number.isFinite(settings.resolution) ? clamp(settings.resolution, .25, 3) : 1;
      this.preferCanvas = settings.renderer === 'canvas';
      const size = this.framing === 'wallpaper' ? atlas.canvas : atlas.artBounds.slice(2);
      this.view = [size[0] + 2 * this.padding, size[1] + 2 * this.padding];
      this.offset = [this.padding, this.padding];
      if (this.framing === 'wallpaper') { this.offset[0] += atlas.artBounds[0]; this.offset[1] += atlas.artBounds[1]; }
      canvas.width = Math.round(this.view[0] * this.resolution); canvas.height = Math.round(this.view[1] * this.resolution);
      this.visibility = () => this.suspend('document', document.hidden);
      document.addEventListener('visibilitychange', this.visibility);
      this.visibility();
      this.contextLost = event => { event.preventDefault(); if (this.renderer) this.renderer.lost = true; this.cancel(); };
      this.contextRestored = () => { try { this.renderer.lost = false; this.renderer.setup(); this.render(this.atRest); this.schedule(); } catch (error) { console.warn('Could not restore the Sachi animation.', error); } };
      canvas.addEventListener('webglcontextlost', this.contextLost); canvas.addEventListener('webglcontextrestored', this.contextRestored);
      this.image = new Image();
      this.loaded = new Promise((resolve, reject) => {
        this.image.onload = () => {
          if (this.destroyed) return;
          try { this.start(); this.ready = true; this.render(true); this.schedule(); resolve(this); }
          catch (error) { this.ready = false; reject(error); }
        };
        this.image.onerror = () => reject(new Error('Could not load the Sachi layer atlas.'));
      });
      this.image.src = settings.imageUrl || atlas.image;
    }
    start() {
      if (!this.preferCanvas) {
        try { this.meshes = buildMeshes(this.atlas); this.renderer = new GLRenderer(this.canvas, this.image, this.atlas, this.meshes); this.mode = 'webgl'; }
        catch (error) { this.renderer = null; }
      }
      if (!this.renderer) { this.meshes = buildMeshes(this.atlas, 2); this.renderer = new CanvasRenderer(this.canvas, this.image, this.atlas, this.meshes); this.mode = 'canvas'; }
      responseTables();
    }
    // Change the backing-store scale (for a resized or denser display).
    setResolution(value) {
      const resolution = Number.isFinite(value) ? clamp(value, .25, 3) : 1;
      if (resolution === this.resolution) return this;
      this.resolution = resolution;
      this.canvas.width = Math.round(this.view[0] * resolution); this.canvas.height = Math.round(this.view[1] * resolution);
      if (this.ready) this.render(this.atRest);
      return this;
    }
    setOptions(values) { this.settings = options(values, this.settings); if (this.ready && !this.playing) this.render(this.atRest); return this; }
    play() { this.playing = true; this.atRest = false; this.last = null; this.lastPaint = null; this.schedule(); return this; }
    pause() { this.playing = false; this.cancel(); return this; }
    stop() { this.pause(); this.time = 0; this.render(true); return this; }
    seek(time) { if (!Number.isFinite(time)) return this; this.time = phase(time); this.last = null; this.render(false); return this; }
    suspend(reason, value) { if (value) this.reasons.add(reason); else this.reasons.delete(reason); if (this.reasons.size) this.cancel(); else this.schedule(); }
    cancel() { if (this.handle) cancelAnimationFrame(this.handle); this.handle = 0; this.last = null; this.lastPaint = null; }
    schedule() {
      if (!this.ready || !this.playing || this.reasons.size || this.destroyed || this.handle) return;
      this.handle = requestAnimationFrame(now => this.tick(now));
    }
    tick(now) {
      this.handle = 0;
      if (!this.playing || this.reasons.size || this.destroyed) return;
      if (this.last !== null) this.time = phase(this.time + Math.min(.1, (now - this.last) / 1000) * this.settings.speed);
      this.last = now;
      if (this.lastPaint === null || now - this.lastPaint >= 1000 / this.settings.fps - .5) { this.render(false); this.lastPaint = now; }
      this.schedule();
    }
    render(rest = false) {
      if (!this.ready || this.destroyed) return;
      this.atRest = rest;
      const state = sample(this.time, this.settings, rest), list = [];
      this.meshes.forEach((mesh, index) => {
        let origin = mesh.origin;
        if (mesh.eye) {
          const frame = blinkFrame(state.blink, mesh.frames.length);
          if (!frame) return;
          origin = mesh.frames[frame - 1];
        }
        deform(mesh, state); list.push({ index, origin });
      });
      this.renderer.draw(list, this.view, this.offset);
      if (this.onframe) this.onframe(state);
    }
    destroy() {
      this.pause(); this.destroyed = true;
      document.removeEventListener('visibilitychange', this.visibility);
      this.canvas.removeEventListener('webglcontextlost', this.contextLost); this.canvas.removeEventListener('webglcontextrestored', this.contextRestored);
      if (this.renderer) this.renderer.destroy();
      this.image.onload = null; this.image.onerror = null;
    }
  }

  Player.KEY_TIMES = KEY_TIMES;

  return { DURATION, PADDING, DEFAULTS, BLINKS, GUSTS, PUFFS, KEY_TIMES, SQUINT, STRIDE, options, blinkAt, squintAt, breathAt, gustAt, idleAt, blinkFrame, sample, buildMeshes, deform, responseTables, lookup, Player };
});
