// Renders every Catscape watch face bitmap from the game's own drawing code.
//
// reference/index.html + reference/game.js are a verbatim copy of alexsiri7/catscape (commit in
// DECISIONS.md). The page is loaded in headless Chromium with the game's test-hook flag set, so the
// game parses all its sprites and functions but never starts its loop. game.js is served with two
// harness-only edits (see patchGame below): `cvs` becomes `let`, and one line before the test hook
// hands the drawing functions to this script. Nothing is redrawn by hand: Lyra, the bird, the night
// sky, the rooftops, the "mew" bubble and the thought bubble are the game's drawSprite / CAT / BIRD* /
// drawNightSky / drawRooftops / drawCat / drawThought, drawn at 1x into the game's own 320x192 `lo`
// canvas and scaled up by an integer factor with smoothing off, exactly as the game's render() does.
//
// Output:
//   watchface/src/main/res/drawable-nodpi/*.png    static layers, glyphs, preview
//   tools/render/out/frames/<name>/NNNN.png + meta  animation frames (packed by make_webp.py)
//   docs/screenshots/*.png                         composited renders of the face
//   tools/render/out/store/*.png                   Play listing art (flattened into fastlane/ by make_store.py)
//
// Usage: (cd tools/render && npm install && node render.mjs && python3 make_webp.py && python3 make_store.py)

import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { LYRA_POSES } from './lyra_poses.mjs';  // new art (not from the game), see that file
import * as WX from './weather_art.mjs';         // new art: time-of-day skies and weather (issue #5)

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '../..');
const REFDIR = path.join(ROOT, 'reference');
const RES = path.join(ROOT, 'watchface/src/main/res/drawable-nodpi');
const FRAMES = path.join(HERE, 'out/frames');
const SHOTS = path.join(ROOT, 'docs/screenshots');
const STORE = path.join(HERE, 'out/store');
fs.rmSync(FRAMES, { recursive: true, force: true });
for (const d of [RES, FRAMES, SHOTS, STORE, path.join(SHOTS, 'scenes')]) fs.mkdirSync(d, { recursive: true });

// ---- Layout (see DECISIONS.md). The face is 426x426 units = Pixel Watch 5 pixels, 1:1.
// The scene is a 71x71 window of game pixels scaled x6 (exactly 426 px).
const PX = 426, K = 6, LO = 71, OFF = 0;
const SKY = { tx: -224, ty: -19 };          // moon (game 248..270, 20..42) lands at lo 24..46, 1..23
const ROOF = { tx: 0, ty: -64, off: 50 };   // roof [70,128,60] at lo 10..70, top at lo 64; chimney at 20..26
const HOME = { x: 28, y: 55 };              // Lyra's idle sprite origin (lo), standing on that roof
const LYRA_BOX = [23, 47, 26, 18];          // lo box covering every idle frame (tail, breathing, blink)
const TIME = { k: 7, box: [33, 146, 360, 56], col: '#f0a040' };  // CATSCAPE title orange
const DATE = { k: 3, box: [33, 212, 360, 24], col: '#f1e7da' };  // game text cream
// Temperature: the date's glyphs on their own line under it, ending above the umbrella's apex (y 264).
const TEMP = { box: [33, 240, 360, 24], sample: '12\u00b0' };
const AMB = { time: '#8a8a8a', date: '#6a6a6a', lyra: '#7a5a34' };
const TICK_MS = 1000 / 60, STEP = 4;        // game ticks are 60 Hz; frames sampled every 4 ticks (15 fps)

const FONTS = {
  ps2p: fs.readFileSync(path.join(HERE, 'fonts/PressStart2P-Regular.ttf')).toString('base64'),
  vt: fs.readFileSync(path.join(HERE, 'fonts/VT323-Regular.ttf')).toString('base64'),
};
const FONT_CSS = `@font-face{font-family:"Press Start 2P";src:url(data:font/ttf;base64,${FONTS.ps2p}) format("truetype");}
@font-face{font-family:"VT323";src:url(data:font/ttf;base64,${FONTS.vt}) format("truetype");}`;

function patchGame(src) {
  const hook = '// Test hook';
  if (!src.includes('const cvs = document.getElementById') || !src.includes(hook)) throw new Error('game.js layout changed');
  const expose = `window.__G = { lo, get ctx(){return ctx;}, get dctx(){return dctx;}, drawSprite, CAT, CAT_TOP, CAT_PAL,
    drawNightSky, drawRooftops, roofYAt, BIRD1, BIRD2, BIRD3, BIRD_PAL, drawCat, drawThought, flushText, newPlayer,
    set frame(v){frame=v;}, set S(v){S=v;}, set player(v){player=v;}, set thoughts(v){thoughts=v;}, set state(v){state=v;},
    set cvs(v){cvs=v;}, get realCvs(){return document.getElementById('game');} };\n`;
  return src.replace('const cvs = document.getElementById', 'let cvs = document.getElementById').replace(hook, expose + hook);
}

async function launch() {
  if (process.env.CHROME_PATH) return await chromium.launch({ executablePath: process.env.CHROME_PATH });
  try { return await chromium.launch(); } catch { return await chromium.launch({ channel: 'chrome' }); }
}
const browser = await launch();
const page = await browser.newPage({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 });
await page.route('https://fonts.googleapis.com/**', r => r.fulfill({ contentType: 'text/css', body: FONT_CSS }));
await page.route('**/game.js', r => r.fulfill({ contentType: 'text/javascript', body: patchGame(fs.readFileSync(path.join(REFDIR, 'game.js'), 'utf8')) }));
await page.route('**/style.css', r => r.fulfill({ contentType: 'text/css', body: '' }));
// Test-hook flag (the game defines everything, then returns before its loop). The game's fit() resizes
// its canvas from a ResizeObserver, which could fire between two of our draw calls, so it is stubbed.
await page.addInitScript(() => { globalThis.__CATSCAPE_TEST__ = {}; window.ResizeObserver = class { observe() {} disconnect() {} }; });
await page.goto(pathToFileURL(path.join(REFDIR, 'index.html')).href);
await page.evaluate(async () => { await document.fonts.load('8px "Press Start 2P"'); await document.fonts.load('10px VT323'); });
if (!await page.evaluate(() => document.fonts.check('8px "Press Start 2P"') && document.fonts.check('10px VT323') && !!window.__G))
  throw new Error('fonts or game hook missing');

// ---- weather_art.mjs, loaded into the page as window.WX (it draws with the same lo canvas context).
await page.addScriptTag({ content: 'window.WX = (() => {' + fs.readFileSync(path.join(HERE, 'weather_art.mjs'), 'utf8').replace(/^export /gm, '') +
  '\nreturn { PHASES, CLOUDS, drawBands, drawPartlyClouds, drawDeck, drawSun, UMBRELLA, drawUmbrella, PRECIP, drawPrecip, BOLT_BOX, drawBolt, drawFog }; })();' });

// ---- In-page helpers
await page.evaluate((L) => {
  const G = window.__G;
  Object.assign(window, { L });
  const out = G.realCvs; out.width = L.PX; out.height = L.PX;
  window.__out = out;
  // Lyra's idle poses: the game's CAT.idle, plus small derived tail edits (the game has no tail
  // animation; see DECISIONS.md). Breathing redraws the game's CAT_TOP one game pixel lower.
  const setc = (rows, r, c, ch) => { rows[r] = rows[r].slice(0, c) + ch + rows[r].slice(c + 1); };
  const tailA = G.CAT_TOP.slice(); setc(tailA, 2, 0, '.'); setc(tailA, 2, 1, 'd');
  const tailB = G.CAT_TOP.slice(); setc(tailB, 2, 0, '.'); setc(tailB, 3, 0, '.'); setc(tailB, 3, 1, 'd'); setc(tailB, 2, 2, 'd');
  const legs = G.CAT.idle.slice(7);
  window.__POSES = L.POSES;
  window.__lyra = (x, y, pose = {}) => {
    const top = pose.tail === 'A' ? tailA : pose.tail === 'B' ? tailB : G.CAT_TOP;
    const ov = pose.blink ? { k: 'o' } : null, flip = !!pose.flip;
    if (pose.pose) {
      const spr = window.__POSES[pose.pose];
      G.drawSprite(spr, G.CAT_PAL, x, y, flip, 1, ov);
      // Breathing in: the pose's back (every row above its bottom three) one game pixel higher, like the
      // standing idle's CAT_TOP dip, so the body is one pixel taller.
      if (pose.breath) G.drawSprite(spr.slice(0, spr.length - 3), G.CAT_PAL, x, y - 1, flip, 1, ov);
      return;
    }
    if (pose.spr) { G.drawSprite(pose.spr, G.CAT_PAL, x, y, flip, 1, ov); return; }
    G.drawSprite(legs, G.CAT_PAL, x, y + 7, flip, 1, ov);
    G.drawSprite(top, G.CAT_PAL, x, y + (pose.dip ? 1 : 0), flip, 1, ov);
  };
  window.__clearLo = () => { const c = G.ctx; c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, 320, 192); c.globalAlpha = 1; };
  window.__sky = (frame) => {
    const c = G.ctx; G.frame = frame;
    c.fillStyle = '#0b1030'; c.fillRect(0, 0, L.LO, L.LO);
    c.setTransform(1, 0, 0, 1, L.SKY.tx, L.SKY.ty); G.drawNightSky(); c.setTransform(1, 0, 0, 1, 0, 0);
  };
  window.__roofs = () => { const c = G.ctx; c.setTransform(1, 0, 0, 1, L.ROOF.tx, L.ROOF.ty); G.drawRooftops(L.ROOF.off); c.setTransform(1, 0, 0, 1, 0, 0); };
  window.__roofTop = (x) => G.roofYAt(x - L.ROOF.tx, L.ROOF.off) + L.ROOF.ty;
  // Time-of-day versions (weather_art.mjs): flat sky bands, and the game's drawRooftops with its two
  // roof colours swapped for the phase's (night keeps the game's own).
  window.__bands = (phase) => { const c = G.ctx; c.setTransform(1, 0, 0, 1, 0, 0); WX.drawBands(c, phase); };
  window.__roofsP = (phase) => {
    const c = G.ctx, [body, edge] = WX.PHASES[phase].roof, fr = c.fillRect;
    c.fillRect = function (...a) {
      const f = this.fillStyle;
      if (f === '#0a0a18') this.fillStyle = body; else if (f === '#1c1c34') this.fillStyle = edge;
      fr.apply(this, a);
    };
    __roofs(); c.fillRect = fr;
  };
  // Night: the game's drawNightSky (stars and moon) without its bands; stars only above lo y 46 so
  // nothing in this layer is ever behind Lyra's idle spot.
  window.__nightSky = (frame) => {
    const c = G.ctx, fr = c.fillRect, bands = new Set(['#0b1030', '#101741', '#161f52', '#1d2862', '#243272', '#2c3b80']);
    G.frame = frame;
    c.fillRect = function (...a) { if (!bands.has(this.fillStyle)) fr.apply(this, a); };
    c.setTransform(1, 0, 0, 1, L.SKY.tx, L.SKY.ty); G.drawNightSky(); c.setTransform(1, 0, 0, 1, 0, 0);
    c.fillRect = fr; c.clearRect(0, 46, L.LO, L.LO - 46);
  };
  // lo -> output canvas, like the game's render(): integer upscale, smoothing off.
  window.__blit = () => {
    // The game's fit() resizes its canvas with the page; pin it to the face size on every frame.
    if (__out.width !== L.PX || __out.height !== L.PX) { __out.width = L.PX; __out.height = L.PX; }
    const d = G.dctx; d.setTransform(1, 0, 0, 1, 0, 0); d.clearRect(0, 0, L.PX, L.PX); d.globalAlpha = 1;
    d.imageSmoothingEnabled = false; d.drawImage(G.lo, 0, 0, L.LO, L.LO, L.OFF, L.OFF, L.LO * L.K, L.LO * L.K);
  };
  window.__png = (box) => {
    if (!box) return __out.toDataURL('image/png').split(',')[1];
    const c = document.createElement('canvas'); c.width = box[2]; c.height = box[3];
    c.getContext('2d').drawImage(__out, -box[0], -box[1]); return c.toDataURL('image/png').split(',')[1];
  };
  window.__snap = () => { const c = document.createElement('canvas'); c.width = L.PX; c.height = L.PX; c.getContext('2d').drawImage(__out, 0, 0); return c; };
  // Game-pixel box -> output pixel box
  window.__pxBox = (b) => [b[0] * L.K + L.OFF, b[1] * L.K + L.OFF, b[2] * L.K, b[3] * L.K];

  // ---- Bitmap font glyphs: Press Start 2P at its native 8 px, alpha thresholded, with the game's
  // text shadow (rgba(0,0,0,.6) one font pixel down-right), scaled by an integer k with no smoothing.
  window.__glyph = (ch, col, k, shadow) => {
    const s = document.createElement('canvas'); s.width = 8; s.height = 8;
    const g = s.getContext('2d'); g.font = '8px "Press Start 2P"'; g.textBaseline = 'alphabetic'; g.fillStyle = '#fff';
    g.fillText(ch, 0, 8);  // Press Start 2P ink sits 8..2 px above the baseline
    const src = g.getImageData(0, 0, 8, 8).data;
    const o = document.createElement('canvas'); o.width = 8 * k; o.height = 8 * k;
    const og = o.getContext('2d');
    const on = (x, y) => x >= 0 && y >= 0 && x < 8 && y < 8 && src[(y * 8 + x) * 4 + 3] >= 128;
    for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) {
      if (on(x, y)) { og.fillStyle = col; og.fillRect(x * k, y * k, k, k); }
      else if (shadow && on(x - 1, y - 1)) { og.fillStyle = 'rgba(0,0,0,.6)'; og.fillRect(x * k, y * k, k, k); }
    }
    return o;
  };
}, { PX, K, LO, OFF, SKY, ROOF, HOME, LYRA_BOX, TIME, DATE, AMB, POSES: LYRA_POSES });

const save = (file, b64) => fs.writeFileSync(file, Buffer.from(b64, 'base64'));
const box = await page.evaluate((b) => __pxBox(b), LYRA_BOX);

// ---- Static scene layers per time-of-day phase (see make_scenes.py for which one shows when):
//   bg_<phase>            sky bands + rooftops (opaque; the only layer behind Lyra's idle spot)
//   sky_<phase>           sun, or the game's moon and stars (hidden by clouds, fog and precipitation)
//   cloud_{partly,deck,storm}_<phase>, fog_<phase>   weather (weather_art.mjs)
const PHASE_NAMES = ['night', 'dawn', 'day', 'dusk'];
const BG_FRAME = 30;
const layer = async (file, draw) => {
  await page.evaluate(draw);
  save(path.join(RES, file + '.png'), await page.evaluate(() => __png()));
};
for (const p of PHASE_NAMES) {
  await page.evaluate(([p]) => { window.__P = p; }, [p]);
  await layer(`bg_${p}`, () => { __clearLo(); __bands(__P); __roofsP(__P); __blit(); });
  await layer(`sky_${p}`, () => { __clearLo(); if (__P === 'night') __nightSky(30); else WX.drawSun(window.__G.ctx, __P); __blit(); });
  await layer(`cloud_partly_${p}`, () => { __clearLo(); WX.drawPartlyClouds(window.__G.ctx, __P); __blit(); });
  await layer(`cloud_deck_${p}`, () => { __clearLo(); WX.drawDeck(window.__G.ctx, __P, false); __blit(); });
  await layer(`cloud_storm_${p}`, () => { __clearLo(); WX.drawDeck(window.__G.ctx, __P, true); __blit(); });
  await layer(`fog_${p}`, () => { __clearLo(); WX.drawFog(window.__G.ctx, __P); __blit(); });
}
// The umbrella (rain-type weather, every phase): one small layer cropped to its own box, shared by all
// four phases, drawn behind Lyra (between the clouds and idle Lyra).
const UMB_BOX = [WX.UMBRELLA.x, WX.UMBRELLA.y, WX.UMBRELLA.rows[0].length, WX.UMBRELLA.rows.length];
await page.evaluate(() => { __clearLo(); WX.drawUmbrella(window.__G.ctx); __blit(); });
save(path.join(RES, 'umbrella.png'), await page.evaluate((b) => __png(__pxBox(b)), UMB_BOX));

// ---- Ambient: only the roofs' 1-px top edges (#1c1c34, the game's own roof highlight) on black,
// then Lyra curled up asleep (new 'sleep' pose, lyra_poses.mjs) as a dim outline.
await page.evaluate(({ col, home }) => {
  const G = window.__G, c = G.ctx;
  __clearLo();
  const fr = c.fillRect;
  c.fillRect = function (...a) { if (this.fillStyle === '#1c1c34') fr.apply(this, a); };
  __roofs(); c.fillRect = fr;
  // Lyra outline: draw her on a scratch area of lo, keep only pixels with an empty 4-neighbour.
  const sx = 200, sy = 100; c.clearRect(sx - 2, sy - 2, 24, 14);
  __lyra(sx, sy, { pose: 'sleep' });
  const d = c.getImageData(sx - 1, sy - 1, 18, 11).data, a = (x, y) => d[(y * 18 + x) * 4 + 3] > 0;
  c.clearRect(sx - 2, sy - 2, 24, 14);
  c.fillStyle = col;
  for (let y = 1; y < 10; y++) for (let x = 1; x < 17; x++)
    if (a(x, y) && (!a(x - 1, y) || !a(x + 1, y) || !a(x, y - 1) || !a(x, y + 1))) c.fillRect(home.x + x - 1, home.y + y - 1, 1, 1);
  __blit();
}, { col: AMB.lyra, home: HOME });
save(path.join(RES, 'scene_ambient.png'), await page.evaluate(() => __png()));

// ---- Glyphs
const TIME_CHARS = '0123456789:';
const DATE_CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ -\u00b0';  // '-' and '\u00b0' for the temperature
const glyphName = (ch) => ch === ':' ? 'colon' : ch === ' ' ? 'space' : ch === '-' ? 'minus' : ch === '\u00b0' ? 'deg'
  : /[0-9]/.test(ch) ? 'n' + ch : ch.toLowerCase();
const fontSets = [
  { prefix: 'gt_', chars: TIME_CHARS, col: TIME.col, k: TIME.k, shadow: true },
  { prefix: 'gd_', chars: DATE_CHARS, col: DATE.col, k: DATE.k, shadow: true },
  { prefix: 'at_', chars: TIME_CHARS, col: AMB.time, k: TIME.k, shadow: false },
  { prefix: 'ad_', chars: DATE_CHARS, col: AMB.date, k: DATE.k, shadow: false },
];
for (const f of fontSets) for (const ch of f.chars) {
  save(path.join(RES, f.prefix + glyphName(ch) + '.png'), await page.evaluate(({ ch, col, k, shadow }) =>
    __glyph(ch, col, k, shadow).toDataURL('image/png').split(',')[1], { ch, col: f.col, k: f.k, shadow: f.shadow }));
}

// ---- Animations. Each scene function draws one tick t into lo (and may queue game text/thoughts);
// frames are written as PNG + meta.json for make_webp.py. `o` = { phase, rest }: the phase picks the
// sky the moment repaints over Lyra's idle spot; rest is the idle pose she wakes from and returns to
// ('sleep' at night, 'loaf' in the rain), or null when she idles standing.
async function animation(name, fn, o, ticks, crop, holds) {
  const dir = path.join(FRAMES, name);
  fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
  const durations = [];
  let n = 0;
  for (const [t, ms] of ticks) {
    const b64 = await page.evaluate(([fn, t, o, crop]) => { __scene[fn](t, o); return __png(crop); }, [fn, t, o, crop]);
    save(path.join(dir, String(n++).padStart(4, '0') + '.png'), b64);
    durations.push(Math.round(ms));
  }
  fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ durations, box: crop, holds }));
}
const evenTicks = (total) => Array.from({ length: Math.ceil(total / STEP) }, (_, i) => [i * STEP, STEP * TICK_MS]);

await page.evaluate(({ HOME, LYRA_BOX }) => {
  const G = window.__G, c = () => G.ctx;
  const S_SCENE = 6;
  // Background patch over Lyra's idle spot so the idle layer underneath never shows during a moment:
  // the phase's flat sky band and its roof, which is all bg_<phase> has there (no layer above the
  // background reaches into LYRA_BOX, see weather_art.mjs).
  // In rain-type weather (o.umbrella) the umbrella layer reaches into that box too, so the wet moment
  // sets repaint the umbrella's part of it as well, inside the same clip (it costs no extra frame area).
  const homePatch = (o) => {
    c().save(); c().beginPath(); c().rect(...LYRA_BOX); c().clip();
    __bands(o.phase); __roofsP(o.phase); if (o.umbrella) WX.drawUmbrella(c());
    c().restore();
  };
  const begin = (o) => { __clearLo(); homePatch(o); };
  const birdSpr = (t) => ((t >> 2) & 1) ? G.BIRD2 : G.BIRD3;
  const lerp = (a, b, k) => a + (b - a) * Math.max(0, Math.min(1, k));
  window.__scene = {
    // Idle loops: tick value is an index into the pose list (see below).
    idle(i, o) { __clearLo(); __lyra(HOME.x, HOME.y, window.__IDLES[o.idle][i]); __blit(); },

    // Trot: Lyra trots off along the rooftops to the right and comes back round from the left,
    // following the roofline with the game's drawWin() easing (fast fall, quick hop up).
    moment_trot(t, o) {
      begin(o);
      const speed = 0.6, start = 10, lap = 71 + 16 + 4;
      let x = HOME.x, moving = t >= start && t < start + lap / speed;
      if (moving) { x = HOME.x + (t - start) * speed; if (x > 71 + 2) x -= lap; }
      // Replay the easing from tick 0 so any tick can be rendered on its own.
      const posAt = (u) => { let px = HOME.x; if (u >= start && u < start + lap / speed) { px = HOME.x + (u - start) * speed; if (px > 71 + 2) px -= lap; } return px; };
      let y = HOME.y, target = y;
      for (let u = 0; u <= t; u++) { target = __roofTop(posAt(u) + 8) - 9; y += (target - y) * (target < y ? 0.35 : 0.5); }
      const st = { y };
      const settled = Math.abs(st.y - target) < 1;
      const bob = moving && settled ? -Math.round(Math.abs(Math.sin(t / 6))) : 0;
      const spr = !moving ? null : !settled ? G.CAT.jump : ((t >> 3) % 2 ? G.CAT.run1 : G.CAT.run2);
      __lyra(Math.round(x), Math.round(moving ? st.y : HOME.y) + bob, spr ? { spr } : {});
      __blit();
    },

    // Bird: a bird (the game's BIRD sprites and palette) flies in and perches on the roof; Lyra
    // wiggles, pounces, the bird takes off the way it leaves the bedroom sill (birdPos), Lyra
    // lands and trots back home.
    moment_bird(t, o) {
      begin(o);
      const perch = { x: 52, y: __roofTop(54) - 5 };
      if (t < 64) { const k = t / 64; G.drawSprite(birdSpr(t), G.BIRD_PAL, lerp(76, perch.x, k), lerp(8, perch.y, k) - Math.sin(k * Math.PI) * 6, true); }
      else if (t < 128) G.drawSprite(G.BIRD1, G.BIRD_PAL, perch.x + ((t >> 6) % 3 === 2 ? 1 : 0), perch.y + ((t >> 4) % 4 === 0 ? -1 : 0), ((t - 64) >> 5) % 2 === 1);
      else { const k = t - 128; G.drawSprite(birdSpr(k), G.BIRD_PAL, perch.x + k * 0.9, perch.y - k * 0.8 - Math.sin(k / 3) * 1.5); }
      const land = 40;
      if (t < 124) __lyra(HOME.x + (t >= 96 ? ((t >> 2) & 1) : 0), HOME.y, { blink: t >= 70 && t < 76 });
      else if (t < 154) { const k = (t - 124) / 30; __lyra(Math.round(lerp(HOME.x, land, k)), Math.round(HOME.y - Math.sin(k * Math.PI) * 12), { spr: G.CAT.jump }); }
      else if (t < 186) __lyra(land, HOME.y, { blink: t >= 172 && t < 178 });
      else if (t < 221) __lyra(Math.round(lerp(land, HOME.x, (t - 186) / 35)), HOME.y, { spr: (t >> 3) % 2 ? G.CAT.run1 : G.CAT.run2, flip: true });
      else __lyra(HOME.x, HOME.y, { flip: t < 232 });
      __blit();
    },

    // Mew: the game's own drawCat() meow bubble ("mew") and two paw swipes.
    moment_mew(t, o) {
      begin(o);
      G.state = 'play'; G.S = S_SCENE; G.frame = 1;
      const p = G.newPlayer(); p.x = HOME.x + 2; p.y = HOME.y - 1;
      p.meowT = t >= 8 && t < 53 ? 53 - t : 0;
      p.pawT = t >= 62 && t < 74 ? 74 - t : t >= 82 && t < 94 ? 94 - t : 0;
      G.player = p; G.drawCat();
      __blit();
      const d = G.dctx; d.setTransform(1, 0, 0, 1, L.OFF, L.OFF); G.flushText(); d.setTransform(1, 0, 0, 1, 0, 0);
    },

    // Stretch: idle -> play-bow stretch (new pose) with a blink -> idle.
    moment_stretch(t, o) {
      begin(o);
      __lyra(HOME.x, HOME.y, t >= 12 && t < 118 ? { pose: 'stretch', blink: t >= 70 && t < 76 } : {});
      __blit();
    },

    // Loaf: idle -> loaf (new pose) with two slow blinks -> idle.
    moment_loaf(t, o) {
      begin(o);
      const slow = (t >= 56 && t < 84) || (t >= 112 && t < 140);
      __lyra(HOME.x, HOME.y, t >= 12 && t < 168 ? { pose: 'loaf', blink: slow } : {});
      __blit();
    },

    // Thought: the game's drawThought() bubble with one of Lyra's own lines. At night she stays asleep
    // (she is dreaming it); in the rain she stays in her loaf.
    moment_thought(t, o) {
      begin(o);
      __lyra(HOME.x, HOME.y, o.rest === 'sleep' ? { pose: 'sleep' } : o.rest ? { pose: o.rest, blink: t >= 120 && t < 126 } : { blink: t >= 120 && t < 126 });
      __blit();
      const TS = 2.5, head = 246, top = 324, dy = 18;
      G.state = 'play'; G.S = TS;
      const p = G.newPlayer(); p.x = head / TS - 10; p.y = (top - dy) / TS + 3 + 3; G.player = p;
      G.thoughts = [{ text: 'Oopsie. Not sorry.', t, dur: 180 }];
      G.cvs = { width: 352, height: 426 };
      const d = G.dctx; d.setTransform(1, 0, 0, 1, 0, dy); G.drawThought(); d.setTransform(1, 0, 0, 1, 0, 0);
      G.cvs = G.realCvs;
    },

    // A moment that starts from a resting idle (asleep at night, loaf in the rain): REST ticks of the
    // rest pose, then she gets up and the standing moment plays, then REST ticks back in the rest pose.
    // So every frame-0 and last frame matches that idle's first frame, as the standing moments do.
    wrapped(t, o) {
      const REST = 12;
      if (t < REST || t >= REST + o.len) { begin(o); __lyra(HOME.x, HOME.y, { pose: o.rest }); __blit(); return; }
      __scene[o.inner](t - REST, o);
    },

    // Weather loops (weather_art.mjs), full width down to the roofline, or the lightning bolt's box.
    precip(f, o) { __clearLo(); WX.drawPrecip(G.ctx, o.kind, f); __blit(); },
    bolt(f) { __clearLo(); if (f === 1 || f === 3) WX.drawBolt(G.ctx); __blit(); },
  };
}, { HOME, LYRA_BOX });

// Idle loops. Standing (~9 s): breathing (one game pixel), the game's blink, and a tail flick.
// Asleep (~6 s): slow breathing. Loaf (~7 s): breathing and a couple of slow blinks.
const IDLES = {
  lyra_idle: [
    [{}, 1400], [{ dip: true }, 700], [{}, 1300], [{ blink: true }, 100], [{}, 500], [{ dip: true }, 700],
    [{}, 700], [{ tail: 'A' }, 130], [{ tail: 'B' }, 130], [{ tail: 'A' }, 130], [{}, 160], [{ tail: 'A' }, 130],
    [{}, 1100], [{ dip: true }, 700], [{}, 600], [{ blink: true }, 100], [{}, 400],
  ],
  lyra_sleep: [
    [{ pose: 'sleep' }, 1800], [{ pose: 'sleep', breath: true }, 1300], [{ pose: 'sleep' }, 1700], [{ pose: 'sleep', breath: true }, 1300],
  ],
  lyra_loaf: [
    [{ pose: 'loaf' }, 1500], [{ pose: 'loaf', breath: true }, 900], [{ pose: 'loaf' }, 1200], [{ pose: 'loaf', blink: true }, 300],
    [{ pose: 'loaf' }, 800], [{ pose: 'loaf', breath: true }, 900], [{ pose: 'loaf' }, 1100], [{ pose: 'loaf', blink: true }, 300], [{ pose: 'loaf' }, 400],
  ],
};
await page.evaluate((idles) => { window.__IDLES = idles; }, Object.fromEntries(Object.entries(IDLES).map(([k, v]) => [k, v.map(p => p[0])])));
for (const [name, list] of Object.entries(IDLES)) await animation(name, 'idle', { idle: name }, list.map((p, i) => [i, p[1]]), box, null);

// Moments: one set per phase sky (and a wet set by day, where she starts from her loaf). The sets
// and which shows when are in make_scenes.py (MOMENTS_*); names are m_<set>_<moment>.
const MOMENT_TICKS = { trot: 176, bird: 240, mew: 120, thought: 180, stretch: 144, loaf: 180 };
// The wet sets (rain, heavy rain, storm, sleet) are under the umbrella, which their patch repaints;
// night_wet is the night set in the rain: asleep under the umbrella, and no trot in the rain.
const MOMENT_SETS = {
  night: { phase: 'night', rest: 'sleep', moments: ['trot', 'mew', 'thought', 'stretch'] },
  dawn: { phase: 'dawn', rest: null, moments: ['trot', 'bird', 'mew', 'thought', 'stretch', 'loaf'] },
  day: { phase: 'day', rest: null, moments: ['trot', 'bird', 'mew', 'thought', 'stretch', 'loaf'] },
  dusk: { phase: 'dusk', rest: null, moments: ['trot', 'bird', 'mew', 'thought', 'stretch', 'loaf'] },
  dawn_wet: { phase: 'dawn', rest: 'loaf', umbrella: true, moments: ['mew', 'thought', 'stretch'] },
  day_wet: { phase: 'day', rest: 'loaf', umbrella: true, moments: ['mew', 'thought', 'stretch'] },
  dusk_wet: { phase: 'dusk', rest: 'loaf', umbrella: true, moments: ['mew', 'thought', 'stretch'] },
  night_wet: { phase: 'night', rest: 'sleep', umbrella: true, moments: ['mew', 'thought', 'stretch'] },
};
for (const [set, { phase, rest, umbrella = false, moments }] of Object.entries(MOMENT_SETS)) {
  for (const m of moments) {
    const inner = 'moment_' + m, len = MOMENT_TICKS[m];
    if (!rest || m === 'thought') await animation(`m_${set}_${m}`, inner, { phase, rest, umbrella }, evenTicks(len), null);
    else await animation(`m_${set}_${m}`, 'wrapped', { phase, rest, umbrella, inner, len }, evenTicks(len + 24), null);
  }
}

// Weather loops: precipitation is cropped to the sky above the roofline; the bolt flashes twice
// every ~5 s in its own small box.
const PRECIP_CROP = [0, 0, PX, 64 * K];
for (const [kind, { frames, ms }] of Object.entries(WX.PRECIP))
  await animation(`wx_${kind}`, 'precip', { kind }, Array.from({ length: frames }, (_, f) => [f, ms]), PRECIP_CROP, null);
const boltBox = await page.evaluate((b) => __pxBox(b), WX.BOLT_BOX);
await animation('wx_bolt', 'bolt', {}, [[0, 3600], [1, 70], [2, 90], [3, 70], [4, 1200]], boltBox, null);

// ---- Screenshots: the face composited in WFF draw order from the real layer PNGs and animation
// frames (bg, sky, clouds, umbrella, idle Lyra, moment, weather, time, date), clipped to the round screen (or,
// with square, unclipped and scaled up by an integer factor, for the Play listing, which wants square
// Wear OS screenshots without the round mask). Time 10:08, Thu 22 Oct 2026. Which layers a phase x
// weather scene uses is make_scenes.py's table, mirrored here.
const SKY_VISIBLE = new Set(['none', 'clear', 'partly']);
const DECK = new Set(['cloudy', 'rain', 'heavyrain', 'snow', 'heavysnow', 'sleet']);
const WET = new Set(['rain', 'heavyrain', 'storm', 'sleet']);
const PRECIP_RES = { rain: ['wx_rain'], heavyrain: ['wx_heavyrain'], storm: ['wx_heavyrain', 'wx_bolt'], snow: ['wx_snow'], heavysnow: ['wx_heavysnow'], sleet: ['wx_sleet'] };
const umbAt = (await page.evaluate((b) => __pxBox(b), UMB_BOX)).slice(0, 2);
const resPng = (name) => fs.readFileSync(path.join(RES, name + '.png')).toString('base64');
const frame = (name, i) => {
  const meta = JSON.parse(fs.readFileSync(path.join(FRAMES, name, 'meta.json'), 'utf8'));
  return { b64: fs.readFileSync(path.join(FRAMES, name, String(i).padStart(4, '0') + '.png')).toString('base64'), at: meta.box ? meta.box.slice(0, 2) : [0, 0] };
};
function sceneLayers({ phase = 'night', weather = 'none', moment = null, t = 0, idleFrame = 0 }) {
  const L = [{ b64: resPng(`bg_${phase}`), at: [0, 0] }];
  if (SKY_VISIBLE.has(weather)) L.push({ b64: resPng(`sky_${phase}`), at: [0, 0] });
  const cloud = weather === 'partly' ? 'partly' : DECK.has(weather) ? 'deck' : weather === 'storm' ? 'storm' : null;
  if (cloud) L.push({ b64: resPng(`cloud_${cloud}_${phase}`), at: [0, 0] });
  if (WET.has(weather)) L.push({ b64: resPng('umbrella'), at: umbAt });
  const idle = phase === 'night' ? 'lyra_sleep' : WET.has(weather) ? 'lyra_loaf' : 'lyra_idle';
  L.push(frame(idle, idleFrame));
  if (moment) {
    const set = WET.has(weather) ? `${phase}_wet` : phase;
    L.push(frame(`m_${set}_${moment}`, Math.round(t / STEP)));
  }
  for (const r of PRECIP_RES[weather] || []) L.push(frame(r, r === 'wx_bolt' ? 1 : 2));
  if (weather === 'fog') L.push({ b64: resPng(`fog_${phase}`), at: [0, 0] });
  return L;
}
// Screenshots show a sample temperature whenever the scene has weather (the watch hides it otherwise).
async function shot(file, { ambient = false, square = 0, ...scene } = {}) {
  const temp = ambient || (scene.weather && scene.weather !== 'none') ? TEMP : null;
  const layers = ambient ? [{ b64: resPng('scene_ambient'), at: [0, 0] }] : sceneLayers(scene);
  const b64 = await page.evaluate(({ ambient, layers, TIME, DATE, AMB, square, temp }) => {
    const o = document.createElement('canvas'); o.width = L.PX; o.height = L.PX;
    const g = o.getContext('2d'); g.imageSmoothingEnabled = false;
    g.fillStyle = '#000'; g.fillRect(0, 0, L.PX, L.PX);
    const img = (src) => new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = src; });
    return (async () => {
      for (const l of layers) g.drawImage(await img('data:image/png;base64,' + l.b64), l.at[0], l.at[1]);
      const text = (str, set, b) => {
        const k = set.k, w = 8 * k * str.length, x = b[0] + (b[2] - w) / 2;
        [...str].forEach((ch, i) => g.drawImage(__glyph(ch, set.col, k, set.shadow), x + i * 8 * k, b[1]));
      };
      text('10:08', { k: TIME.k, col: ambient ? AMB.time : TIME.col, shadow: !ambient }, TIME.box);
      text('THU 22 OCT', { k: DATE.k, col: ambient ? AMB.date : DATE.col, shadow: !ambient }, DATE.box);
      if (temp) text(temp.sample, { k: DATE.k, col: ambient ? AMB.date : DATE.col, shadow: !ambient }, temp.box);
      if (square) {
        const u = document.createElement('canvas'); u.width = u.height = L.PX * square;
        const ug = u.getContext('2d'); ug.imageSmoothingEnabled = false; ug.drawImage(o, 0, 0, u.width, u.height);
        return u.toDataURL('image/png').split(',')[1];
      }
      g.globalCompositeOperation = 'destination-in'; g.beginPath(); g.arc(L.PX / 2, L.PX / 2, L.PX / 2, 0, Math.PI * 2); g.fill();
      g.globalCompositeOperation = 'destination-over'; g.fillStyle = '#000'; g.fillRect(0, 0, L.PX, L.PX);
      return o.toDataURL('image/png').split(',')[1];
    })();
  }, { ambient, layers, TIME, DATE, AMB, square, temp });
  save(file, b64);
}
// A row of the four phases for one weather, for the PR / docs (one 1704x426 image per weather).
async function sheet(file, scenes) {
  const shots = [];
  for (const s of scenes) { const tmp = path.join(HERE, 'out', 'sheet_tmp.png'); await shot(tmp, s); shots.push(fs.readFileSync(tmp).toString('base64')); }
  fs.rmSync(path.join(HERE, 'out', 'sheet_tmp.png'));
  save(file, await page.evaluate(async (shots) => {
    const o = document.createElement('canvas'); o.width = L.PX * shots.length; o.height = L.PX;
    const g = o.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, o.width, o.height);
    for (const [i, b] of shots.entries()) g.drawImage(await new Promise(r => { const im = new Image(); im.onload = () => r(im); im.src = 'data:image/png;base64,' + b; }), i * L.PX, 0);
    return o.toDataURL('image/png').split(',')[1];
  }, shots));
}
for (const f of fs.readdirSync(SHOTS)) if (/^moment_.*\.png$/.test(f)) fs.rmSync(path.join(SHOTS, f));
const WEATHERS = ['none', 'clear', 'partly', 'cloudy', 'fog', 'rain', 'heavyrain', 'storm', 'snow', 'heavysnow', 'sleet'];
const SHEET_PHASES = ['dawn', 'day', 'dusk', 'night'];
await shot(path.join(RES, 'preview.png'), { phase: 'day', weather: 'clear' });  // PREVIEW_TIME is 10:08
await shot(path.join(SHOTS, 'active.png'), { phase: 'day', weather: 'clear' });
await shot(path.join(SHOTS, 'ambient.png'), { ambient: true });
for (const w of WEATHERS) await sheet(path.join(SHOTS, 'scenes', `${w}.png`), SHEET_PHASES.map(phase => ({ phase, weather: w })));
const MOMENT_T = { trot: 40, bird: 136, mew: 30, thought: 90, stretch: 60, loaf: 40 };
for (const [m, t] of Object.entries(MOMENT_T)) await shot(path.join(SHOTS, `moment_${m}.png`), { phase: 'day', weather: 'clear', moment: m, t });
await sheet(path.join(SHOTS, 'scenes', 'moments_day.png'), [['trot', 40], ['bird', 136], ['mew', 30], ['thought', 90], ['stretch', 60], ['loaf', 40]].map(([m, t]) => ({ phase: 'day', weather: 'partly', moment: m, t })));
await sheet(path.join(SHOTS, 'scenes', 'moments_rain.png'), [['mew', 42], ['thought', 90], ['stretch', 72]].map(([m, t]) => ({ phase: 'dusk', weather: 'rain', moment: m, t })));
await sheet(path.join(SHOTS, 'scenes', 'moments_rain_night.png'), [['mew', 42], ['thought', 90], ['stretch', 72]].map(([m, t]) => ({ phase: 'night', weather: 'heavyrain', moment: m, t })));

// ---- Play listing art (out/store/, flattened to opaque RGB into fastlane/ by make_store.py).
// Wear OS screenshots: the face as rendered above, square (no round mask), x2 nearest-neighbour (852 px).
for (const f of fs.readdirSync(STORE)) if (/^wear_.*\.png$/.test(f)) fs.rmSync(path.join(STORE, f));
await shot(path.join(STORE, 'wear_1_night.png'), { phase: 'night', weather: 'clear', square: 2 });
await shot(path.join(STORE, 'wear_2_sunny_bird.png'), { phase: 'day', weather: 'clear', moment: 'bird', t: 136, square: 2 });
await shot(path.join(STORE, 'wear_3_rainy_night.png'), { phase: 'night', weather: 'rain', moment: 'thought', t: 90, square: 2 });
await shot(path.join(STORE, 'wear_4_snowy_dusk.png'), { phase: 'dusk', weather: 'snow', moment: 'stretch', t: 60, square: 2 });
await shot(path.join(STORE, 'wear_5_ambient.png'), { ambient: true, square: 2 });

// Icon (512) and feature graphic (1024x500): the same game scene (drawNightSky, drawRooftops, Lyra,
// BIRD), drawn at 1x into lo and scaled by an integer factor with smoothing off.
const storeScene = (o) => page.evaluate((o) => {
  const G = window.__G, c = G.ctx;
  __clearLo(); G.frame = 30;
  c.fillStyle = '#0b1030'; c.fillRect(0, 0, o.w, o.h);
  c.setTransform(1, 0, 0, 1, o.sky[0], o.sky[1]); G.drawNightSky();
  c.setTransform(1, 0, 0, 1, o.roof[0], o.roof[1]); G.drawRooftops(0); c.setTransform(1, 0, 0, 1, 0, 0);
  if (o.bird) G.drawSprite(G.BIRD1, G.BIRD_PAL, o.bird[0], o.bird[1], true);
  __lyra(o.lyra[0], o.lyra[1]);
  const out = document.createElement('canvas'); out.width = o.w * o.k; out.height = o.h * o.k;
  const g = out.getContext('2d'); g.imageSmoothingEnabled = false;
  g.drawImage(G.lo, 0, 0, o.w, o.h, 0, 0, out.width, out.height);
  window.__store = out;
}, o);
// Icon: x16, a 32x32 window. Lyra on the roof under the edge of the moon.
await storeScene({ w: 32, h: 32, k: 16, sky: [-232, -24], roof: [-80, -102], lyra: [8, 17] });
save(path.join(STORE, 'icon.png'), await page.evaluate(() => __store.toDataURL('image/png').split(',')[1]));
// Feature graphic: x4, a 256x125 window, with the title in the game's font (Press Start 2P glyphs,
// as on the face) and the round face itself on the right.
await storeScene({ w: 256, h: 125, k: 4, sky: [-60, -8], roof: [-10, -34], lyra: [24, 97], bird: [52, 89] });
save(path.join(STORE, 'feature_graphic.png'), await page.evaluate(async ({ TIME, DATE, active }) => {
  const g = __store.getContext('2d'); g.imageSmoothingEnabled = false;
  const text = (str, col, k, x, y) => [...str].forEach((ch, i) => g.drawImage(__glyph(ch, col, k, true), x + i * 8 * k, y));
  text('CATSCAPE', TIME.col, 6, 40, 96);
  text('WATCH FACE', DATE.col, 3, 40, 160);
  const face = await new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = 'data:image/png;base64,' + active; });
  // The scene's moon sits behind the face. A dark bezel ring, then the face clipped to its circle.
  const cx = 1024 - 37 - 213, cy = 250;
  g.fillStyle = '#05060f'; g.beginPath(); g.arc(cx, cy, 213 + 8, 0, Math.PI * 2); g.fill();
  g.save(); g.beginPath(); g.arc(cx, cy, 213, 0, Math.PI * 2); g.clip(); g.drawImage(face, cx - 213, cy - 213); g.restore();
  return __store.toDataURL('image/png').split(',')[1];
}, { TIME, DATE, active: fs.readFileSync(path.join(SHOTS, 'active.png')).toString('base64') }));

fs.writeFileSync(path.join(HERE, 'out/layout.json'), JSON.stringify({ PX, K, LO, OFF, HOME, LYRA_BOX_PX: box, TIME, DATE }, null, 2));
await browser.close();
console.log('rendered; lyra box px', box);
