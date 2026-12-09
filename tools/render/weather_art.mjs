// NEW ART, not drawn by the game. Catscape only has a night sky, so the watch face's time-of-day skies
// and weather (issue #5) are drawn here, in the game's own way: flat colour bands and 1x fillRect
// pixels into the game's 320x192 `lo` canvas, scaled x6 with smoothing off by render.mjs, exactly like
// drawNightSky / drawRooftops. No gradients, no anti-aliasing: every colour below is a flat fill.
//
// All coordinates are lo pixels of the face's 71x71 window (see render.mjs "Layout"). Nothing here
// may touch LYRA_BOX (lo x 23..48, y 47..64) except the sky band and roof that render.mjs's moment
// patch repaints, because the moments repaint only band + roof over Lyra's idle spot. The one
// exception is the rain umbrella, which the wet moment sets' patch repaints as well (see UMBRELLA).

// ---- Time-of-day phases. `bands` are the visible sky bands, top to bottom, at the game's band
// height (22 px, offset so the boundaries fall at lo y 3, 25, 47, 69 like the night sky's).
// bands[3] is the flat colour behind Lyra. `roof` = [body, top edge]; night is the game's own.
export const PHASES = {
  night: { bands: ['#0b1030', '#101741', '#161f52', '#1d2862', '#243272'], roof: ['#0a0a18', '#1c1c34'] },
  dawn:  { bands: ['#26244e', '#3c3468', '#5e4680', '#a0688a', '#e0a08a'], roof: ['#140f26', '#3a2a50'] },
  day:   { bands: ['#1d4a8f', '#2758a0', '#3366ae', '#4176bb', '#5084c4'], roof: ['#1a1e34', '#3a4064'] },
  dusk:  { bands: ['#141238', '#2a1c50', '#4c2458', '#7a3050', '#c8582e'], roof: ['#120a1a', '#3a1a30'] },
};
// Band k covers lo rows 22k-19 .. 22k+2 (the night sky is drawn translated by ty = -19).
export function drawBands(c, phase) {
  PHASES[phase].bands.forEach((col, k) => { c.fillStyle = col; c.fillRect(0, 22 * k - 19, 71, 22); });
}

// ---- Cloud palettes per phase: [light, base, dark]. `deck` is the overcast / rain / snow sky,
// `storm` the thunderstorm one. Kept dark enough that the orange clock stays readable on them.
export const CLOUDS = {
  night: { deck: ['#2a3044', '#1e2232', '#141724'], storm: ['#1c2028', '#121419', '#08090c'] },
  dawn:  { deck: ['#7a6480', '#5a4a68', '#40344e'], storm: ['#443a50', '#2e2638', '#1e1826'] },
  day:   { deck: ['#6e788c', '#566074', '#444c5e'], storm: ['#454c5c', '#323846', '#22262f'] },
  dusk:  { deck: ['#6a4460', '#4a3048', '#30202e'], storm: ['#3e2638', '#2a1a28', '#1a1018'] },
};

// A cloud blob: one [x0, x1) span per row, relative to (x, y). Flat-shaded like the game's sprites:
// base colour, a light edge where a row is exposed from above, a dark edge where it is exposed below.
function blob(c, spans, x, y, [light, base, dark]) {
  spans.forEach(([a, b], r) => {
    c.fillStyle = base; c.fillRect(x + a, y + r, b - a, 1);
    const up = spans[r - 1], dn = spans[r + 1];
    for (let i = a; i < b; i++) {
      if (!up || i < up[0] || i >= up[1]) { c.fillStyle = light; c.fillRect(x + i, y + r, 1, 1); }
      else if (!dn || i < dn[0] || i >= dn[1]) { c.fillStyle = dark; c.fillRect(x + i, y + r, 1, 1); }
    }
  });
}
const PUFF = [[6, 10], [4, 12], [3, 13], [1, 16], [0, 18], [0, 18], [1, 17]];
const PUFF_S = [[4, 8], [2, 10], [1, 11], [0, 13], [0, 13], [1, 12]];
const puff = (c, x, y, pal, small = false) => blob(c, small ? PUFF_S : PUFF, x, y, pal);

// Partly cloudy: a few puffs, one across the edge of the moon / sun, all above lo y 44.
export function drawPartlyClouds(c, phase) {
  const pal = CLOUDS[phase].deck;
  puff(c, 40, 10, pal);
  puff(c, 4, 4, pal, true);
  puff(c, 54, 30, pal, true);
  puff(c, 6, 34, pal);
}

// Overcast deck: a solid cloud layer over the top of the sky with a scalloped, shaded underside.
// It ends above lo y 44, so the band behind Lyra (the horizon under the clouds) keeps its colour.
export function drawDeck(c, phase, storm = false) {
  const pal = storm ? CLOUDS[phase].storm : CLOUDS[phase].deck, [light, base, dark] = pal;
  c.fillStyle = base; c.fillRect(0, 0, 71, 33);
  // Lighter and darker flat streaks inside the deck, like the game's band shading.
  c.fillStyle = light;
  for (const [x, y, w] of [[4, 4, 14], [26, 2, 18], [50, 6, 16], [12, 15, 20], [40, 18, 22], [2, 25, 12], [56, 26, 12]]) c.fillRect(x, y, w, 1);
  c.fillStyle = dark;
  for (const [x, y, w] of [[8, 9, 10], [34, 11, 12], [58, 13, 10], [20, 21, 14], [46, 23, 10]]) c.fillRect(x, y, w, 1);
  // Scalloped underside: a row of rounded lobes hanging down to lo y 41.
  for (let i = 0; i < 7; i++) {
    const d = [6, 8, 7, 8, 6, 8, 7][i];
    const spans = Array.from({ length: d }, (_, r) => { const ins = [0, 0, 0, 0, 0, 0, 1, 3].slice(8 - d)[r] ?? 0; return [ins, 12 - ins]; });
    blob(c, [[0, 12], ...spans], i * 11 - 4, 32, [base, base, dark]);
  }
}

// ---- Sun. Day: in the moon's place at the top centre, the moon's own shape (drawNightSky's three
// rects) in sun colours with four short rays. Dawn / dusk: a low sun half sunk behind the roofs on
// the right (lo x 52..66), clear of Lyra's spot.
export function drawSun(c, phase) {
  if (phase === 'day') {
    const x = 24, y = 1;  // the moon's lo position
    c.fillStyle = '#ffd040';
    c.fillRect(x + 2, y + 2, 18, 18); c.fillRect(x, y + 6, 22, 10); c.fillRect(x + 6, y, 10, 22);
    c.fillStyle = '#ffe98a'; c.fillRect(x + 6, y + 4, 10, 4); c.fillRect(x + 4, y + 6, 4, 6);
    c.fillStyle = '#ffd040';
    c.fillRect(x + 10, y - 3, 2, 2); c.fillRect(x + 10, y + 23, 2, 2); c.fillRect(x - 3, y + 10, 2, 2); c.fillRect(x + 23, y + 10, 2, 2);
    c.fillRect(x - 1, y - 1, 2, 2); c.fillRect(x + 21, y - 1, 2, 2); c.fillRect(x - 1, y + 21, 2, 2); c.fillRect(x + 21, y + 21, 2, 2);
    return;
  }
  const [rim, core] = phase === 'dawn' ? ['#ffb880', '#ffe0a8'] : ['#ff7a30', '#ffb050'];
  const cx = 59, top = 55;  // a 14-wide disc whose lower half is behind the roof (roof top lo 64)
  const rows = [[4, 10], [2, 12], [1, 13], [1, 13], [0, 14], [0, 14], [0, 14], [0, 14], [0, 14]];
  rows.forEach(([a, b], r) => { c.fillStyle = rim; c.fillRect(cx - 7 + a, top + r, b - a, 1); });
  c.fillStyle = core; c.fillRect(cx - 4, top + 2, 6, 2); c.fillRect(cx - 5, top + 4, 3, 2);
  // A few long flat glow streaks across the band, like the game's horizon bands.
  c.fillStyle = rim; c.fillRect(48, 52, 8, 1); c.fillRect(63, 50, 8, 1); c.fillRect(50, 47, 4, 1);
}

// ---- Umbrella (issue #8): in rain, heavy rain, storms and sleet Lyra shelters under a small umbrella
// planted in the roof, loafing under it by day and asleep under it at night. One sprite in the game's
// drawSprite format (rows of palette letters, '.' transparent), drawn 1x at lo (UMBRELLA.x, .y): a
// scalloped dome in the game's teal (its #6cc4bc / #4aa39c / #2f6f6b), light on the upper left, dark
// ribs and rim, the game's #20121e for the tip and its brown #5a3a2a for the shaft, which goes down
// behind Lyra into the roof. The canopy spans lo x 25..47 over her idle spot; its rim points stop at
// lo y 53, above standing Lyra's ears (y 55), so every moment fits under it. Its position and size
// are scenes.json boxes.umbrella too (the watch face places the layer there); render.mjs checks they agree.
export const UMBRELLA = {
  x: 25, y: 44,
  pal: { l: '#6cc4bc', b: '#4aa39c', d: '#2f6f6b', k: '#20121e', s: '#5a3a2a' },
  rows: [
    '...........k...........',
    '........llbbbbd........',
    '......llbbbbbbbbd......',
    '....llbbbbbbbbbbbbd....',
    '...llbbbbbbbbbbbbbbd...',
    '..llbbbbbdbdbdbbbbbbd..',
    '.llbbbbbdbbdbbdbbbbbbd.',
    'llbbbbbdbbbdbbbdbbbbbbd',
    'dd...ddd..ddd..ddd...dd',
    'd.....d....d....d.....d',
    ...Array(10).fill('...........s...........'),  // shaft, lo y 54..63, down to the roof
  ],
};
export function drawUmbrella(c) {
  const { x, y, pal, rows } = UMBRELLA;
  rows.forEach((row, r) => [...row].forEach((ch, i) => { if (ch !== '.') { c.fillStyle = pal[ch]; c.fillRect(x + i, y + r, 1, 1); } }));
}
// The canopy's top surface: for each lo column it covers, the first row of the sprite there. Rain
// stops on it (nothing falls through the umbrella onto Lyra) and splashes back up off it.
const CANOPY_TOP = new Map();
UMBRELLA.rows.forEach((row, r) => [...row].forEach((ch, i) => { if (ch !== '.' && !CANOPY_TOP.has(UMBRELLA.x + i)) CANOPY_TOP.set(UMBRELLA.x + i, UMBRELLA.y + r); }));

// ---- Precipitation. Patterns repeat every PERIOD lo rows; frame f is the pattern shifted down by
// f * PERIOD / frames, so the loop is seamless. Seeded, so renders are reproducible.
const PERIOD = 72;
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
function drops(seed, n) { const r = rng(seed); return Array.from({ length: n }, () => [Math.floor(r() * 71), Math.floor(r() * PERIOD)]); }
const BOTTOM = 64;  // the roofline: nothing falls past it
function fall(c, list, shift, draw) {
  for (const [x, y0] of list) for (const y of [y0 + shift - PERIOD, y0 + shift]) {
    const yy = ((y % PERIOD) + PERIOD) % PERIOD - 4;
    draw(x, yy);
  }
}
const RAIN = { light: drops(11, 22), heavy: drops(23, 48) };
const SNOW = { light: drops(37, 26), heavy: drops(41, 52) };
// Rain, heavy rain and sleet are only ever shown with the umbrella (make_scenes.py checks this), so
// they are `sheltered`: drops stop on the canopy's top surface, splash back up off it for two frames
// (a pixel either side, then two pixels further out and higher), and water drips off the two outer rim
// points to the roof. Under the canopy, over Lyra, nothing falls. Snow is never sheltered.
export const PRECIP = {
  rain:      { frames: 8, ms: 70, sheltered: true },
  heavyrain: { frames: 8, ms: 60, sheltered: true },
  snow:      { frames: 12, ms: 160 },
  heavysnow: { frames: 12, ms: 130 },
  sleet:     { frames: 8, ms: 90, sheltered: true },
};
const DRIP = [[54, 1], [54, 2], [55, 2], [57, 2], [60, 2], [63, 1], null, null];  // (y, h) per 1/8 of the loop
export function drawPrecip(c, kind, f) {
  const { frames, sheltered } = PRECIP[kind], step = PERIOD / frames;
  const floor = (x) => (sheltered && CANOPY_TOP.has(x) ? CANOPY_TOP.get(x) : BOTTOM);
  const clip = (x, y, w, h) => { const y0 = Math.max(0, y), y1 = Math.min(floor(x), y + h); if (y1 > y0) c.fillRect(x, y0, w, y1 - y0); };
  // A drop whose top has passed the canopy surface within the last one or two frames splashes.
  const splash = (x, y) => {
    if (!sheltered || !CANOPY_TOP.has(x)) return;
    const since = (((y - CANOPY_TOP.get(x)) % PERIOD) + PERIOD) % PERIOD, s = since < step ? 1 : since < 2 * step ? 2 : 0;
    // Off the canopy's edge, the splash stays at the height of the drop's own column (never the roof).
    for (const dx of s ? [-s, s] : []) c.fillRect(x + dx, (CANOPY_TOP.get(x + dx) ?? CANOPY_TOP.get(x)) - s, 1, 1);
  };
  const streaks = (list, len, col) => { c.fillStyle = col; fall(c, list, f * step, (x, y) => { clip(x, y, 1, len); splash(x, y); }); };
  const flakes = (list, col, drift) => {
    c.fillStyle = col;
    fall(c, list, f * step, (x, y) => clip((x + Math.round(Math.sin((y + x) / 6) * drift) + 71) % 71, y, 1, 1));
  };
  if (kind === 'rain') streaks(RAIN.light, 3, '#9fb4d8');
  if (kind === 'heavyrain') { streaks(RAIN.light, 4, '#9fb4d8'); streaks(RAIN.heavy, 4, '#7f94bc'); }
  if (kind === 'snow') flakes(SNOW.light, '#f4f4ff', 1);
  if (kind === 'heavysnow') { flakes(SNOW.light, '#f4f4ff', 1); flakes(SNOW.heavy, '#d8dcf0', 2); }
  if (kind === 'sleet') { streaks(RAIN.light, 2, '#9fb4d8'); flakes(SNOW.light.slice(0, 14), '#f4f4ff', 0); }
  if (sheltered) {
    c.fillStyle = '#9fb4d8';
    const n = DRIP.length, i = Math.floor(f * n / frames);
    for (const [x, off] of [[UMBRELLA.x, 0], [UMBRELLA.x + UMBRELLA.rows[0].length - 1, n / 2]]) {
      const d = DRIP[(i + off) % n];
      if (d) c.fillRect(x, d[0], 1, Math.min(d[1], BOTTOM - d[0]));
    }
  }
}

// ---- Lightning: a zig-zag bolt out of the storm deck on the right, below the clock and date and
// clear of Lyra's spot (lo x 56..63, y 40..55), inside scenes.json boxes.bolt (lo x 55..64, y 38..55).
export function drawBolt(c) {
  const seg = [[61, 40, 2, 4], [59, 44, 3, 2], [58, 46, 2, 3], [56, 49, 4, 2], [57, 51, 2, 2], [56, 53, 2, 2]];
  c.fillStyle = '#fff6b0'; for (const [x, y, w, h] of seg) c.fillRect(x, y, w, h);
  c.fillStyle = '#ffffff'; c.fillRect(61, 40, 1, 4); c.fillRect(58, 46, 1, 3);
}

// ---- Fog / mist: flat, translucent wisps with stepped pixel ends (one flat colour per wisp, never a
// gradient), across the lower sky and the rooftops, in front of everything but the clock.
export function drawFog(c, phase) {
  const rgb = phase === 'night' ? '120,130,160' : phase === 'day' ? '200,210,222' : '190,170,200';
  const wisp = (y, h, x0, x1, a) => {
    c.fillStyle = `rgba(${rgb},${a})`;
    for (let r = 0; r < h; r++) {
      const step = r === 0 || r === h - 1 ? 3 : 0;  // shorter top and bottom rows: rounded pixel ends
      c.fillRect(x0 + step, y + r, x1 - x0 - 2 * step, 1);
    }
  };
  wisp(9, 3, 2, 30, 0.35);
  wisp(17, 3, 38, 72, 0.35);
  wisp(39, 5, -4, 75, 0.4);
  wisp(48, 4, 6, 64, 0.35);
  wisp(56, 8, -4, 75, 0.45);
}
