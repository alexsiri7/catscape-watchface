// The game page in headless Chromium, and the in-page helpers every render step draws with.
//
// reference/index.html + reference/game.js are loaded with the game's test-hook flag set, so the game
// parses all its sprites and functions but never starts its loop. game.js is served with two
// harness-only edits (see patchGame below): `cvs` becomes `let`, and one line before the test hook
// hands the drawing functions to the page as window.__G.

import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { LYRA_POSES } from './lyra_poses.mjs';  // new art (not from the game), see that file
import { HERE, ROOT, PX, K, LO, OFF, SKY, ROOF } from './layout.mjs';

const REFDIR = path.join(ROOT, 'reference');

export const save = (file, b64) => fs.writeFileSync(file, Buffer.from(b64, 'base64'));

function fontCss() {
  const b64 = (file) => fs.readFileSync(path.join(HERE, 'fonts', file)).toString('base64');
  return `@font-face{font-family:"Press Start 2P";src:url(data:font/ttf;base64,${b64('PressStart2P-Regular.ttf')}) format("truetype");}
@font-face{font-family:"VT323";src:url(data:font/ttf;base64,${b64('VT323-Regular.ttf')}) format("truetype");}`;
}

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

// A plain module (no DOM, no imports) loaded into the page as window[name], with the given exports.
const addModule = (page, file, name, exports) => page.addScriptTag({
  content: `window.${name} = (() => {` + fs.readFileSync(path.join(HERE, file), 'utf8').replace(/^export /gm, '') +
    `\nreturn { ${exports.join(', ')} }; })();`,
});

export async function openGamePage() {
  const browser = await launch();
  const page = await browser.newPage({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 });
  const css = fontCss();
  await page.route('https://fonts.googleapis.com/**', r => r.fulfill({ contentType: 'text/css', body: css }));
  await page.route('**/game.js', r => r.fulfill({ contentType: 'text/javascript', body: patchGame(fs.readFileSync(path.join(REFDIR, 'game.js'), 'utf8')) }));
  await page.route('**/style.css', r => r.fulfill({ contentType: 'text/css', body: '' }));
  // Test-hook flag (the game defines everything, then returns before its loop). The game's fit() resizes
  // its canvas from a ResizeObserver, which could fire between two of our draw calls, so it is stubbed.
  await page.addInitScript(() => { globalThis.__CATSCAPE_TEST__ = {}; window.ResizeObserver = class { observe() {} disconnect() {} }; });
  await page.goto(pathToFileURL(path.join(REFDIR, 'index.html')).href);
  await page.evaluate(async () => { await document.fonts.load('8px "Press Start 2P"'); await document.fonts.load('10px VT323'); });
  if (!await page.evaluate(() => document.fonts.check('8px "Press Start 2P"') && document.fonts.check('10px VT323') && !!window.__G))
    throw new Error('fonts or game hook missing');

  // Both draw with the same lo canvas context as the game.
  await addModule(page, 'weather_art.mjs', 'WX', ['PHASES', 'CLOUDS', 'drawBands', 'drawPartlyClouds', 'drawDeck', 'drawSun',
    'UMBRELLA', 'drawUmbrella', 'PRECIP', 'drawPrecip', 'drawBolt', 'drawFog']);
  await addModule(page, 'moments.mjs', 'MOMENTS', ['momentAt']);
  await addHelpers(page);
  return { browser, page };
}

const addHelpers = (page) => page.evaluate((L) => {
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
  window.__pngOf = (canvas) => canvas.toDataURL('image/png').split(',')[1];
  window.__loadImage = (b64) => new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = 'data:image/png;base64,' + b64; });
  // The output canvas as PNG base64, or only an output-pixel box of it.
  window.__png = (box) => {
    if (!box) return __pngOf(__out);
    const c = document.createElement('canvas'); c.width = box[2]; c.height = box[3];
    c.getContext('2d').drawImage(__out, -box[0], -box[1]); return __pngOf(c);
  };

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
  // A row of glyphs drawn into the 2D context g, its top left at (x, y).
  window.__textRow = (g, str, { col, k, shadow }, x, y) =>
    [...str].forEach((ch, i) => g.drawImage(__glyph(ch, col, k, shadow), x + i * 8 * k, y));
}, { PX, K, LO, OFF, SKY, ROOF, POSES: LYRA_POSES });
