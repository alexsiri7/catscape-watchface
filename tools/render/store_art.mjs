// Play listing art (out/store/, flattened to opaque RGB into fastlane/ by make_store.py). Reads the
// active screenshot, so it runs after renderScreenshots.

import fs from 'node:fs';
import path from 'node:path';
import { save } from './game_page.mjs';
import { shot } from './screenshots.mjs';
import { SHOTS, STORE, TIME, DATE } from './layout.mjs';

// Icon (512) and feature graphic (1024x500): the same game scene (drawNightSky, drawRooftops, Lyra,
// BIRD), drawn at 1x into lo and scaled by an integer factor with smoothing off, into window.__store.
const storeScene = (page, o) => page.evaluate((o) => {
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

export async function renderStoreArt(page) {
  // Wear OS screenshots: the face as rendered for docs/screenshots, square (no round mask), x2
  // nearest-neighbour (852 px).
  await shot(page, path.join(STORE, 'wear_1_night.png'), { phase: 'night', weather: 'clear', square: 2 });
  await shot(page, path.join(STORE, 'wear_2_sunny_bird.png'), { phase: 'day', weather: 'clear', moment: 'bird', t: 136, square: 2 });
  await shot(page, path.join(STORE, 'wear_3_rainy_night.png'), { phase: 'night', weather: 'rain', moment: 'thought', t: 90, square: 2 });
  await shot(page, path.join(STORE, 'wear_4_snowy_dusk.png'), { phase: 'dusk', weather: 'snow', moment: 'stretch', t: 60, square: 2 });
  await shot(page, path.join(STORE, 'wear_5_ambient.png'), { ambient: true, square: 2 });

  // Icon: x16, a 32x32 window. Lyra on the roof under the edge of the moon.
  await storeScene(page, { w: 32, h: 32, k: 16, sky: [-232, -24], roof: [-80, -102], lyra: [8, 17] });
  save(path.join(STORE, 'icon.png'), await page.evaluate(() => __pngOf(__store)));
  // Feature graphic: x4, a 256x125 window, with the title in the game's font (Press Start 2P glyphs,
  // as on the face) and the round face itself on the right.
  await storeScene(page, { w: 256, h: 125, k: 4, sky: [-60, -8], roof: [-10, -34], lyra: [24, 97], bird: [52, 89] });
  save(path.join(STORE, 'feature_graphic.png'), await page.evaluate(async ({ TIME, DATE, active }) => {
    const g = __store.getContext('2d'); g.imageSmoothingEnabled = false;
    __textRow(g, 'CATSCAPE', { col: TIME.col, k: 6, shadow: true }, 40, 96);
    __textRow(g, 'WATCH FACE', { col: DATE.col, k: 3, shadow: true }, 40, 160);
    const face = await __loadImage(active);
    // The scene's moon sits behind the face. A dark bezel ring, then the face clipped to its circle.
    const cx = 1024 - 37 - 213, cy = 250;
    g.fillStyle = '#05060f'; g.beginPath(); g.arc(cx, cy, 213 + 8, 0, Math.PI * 2); g.fill();
    g.save(); g.beginPath(); g.arc(cx, cy, 213, 0, Math.PI * 2); g.clip(); g.drawImage(face, cx - 213, cy - 213); g.restore();
    return __pngOf(__store);
  }, { TIME, DATE, active: fs.readFileSync(path.join(SHOTS, 'active.png')).toString('base64') }));
}
