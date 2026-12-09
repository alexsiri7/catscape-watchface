// Static scene layers per time-of-day phase (see make_scenes.py for which one shows when), into res/:
//   bg_<phase>            sky bands + rooftops (opaque; the only layer behind Lyra's idle spot)
//   sky_<phase>           sun, or the game's moon and stars (hidden by clouds, fog and precipitation)
//   cloud_{partly,deck,storm}_<phase>, fog_<phase>   weather (weather_art.mjs)
//   umbrella              rain-type weather, every phase
//   scene_ambient         the ambient scene

import path from 'node:path';
import * as WX from './weather_art.mjs';
import { save } from './game_page.mjs';
import { RES, SCENES, HOME, AMB, pxBox } from './layout.mjs';

const PHASE_NAMES = ['night', 'dawn', 'day', 'dusk'];

export async function renderLayers(page) {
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

  // The umbrella: one small layer cropped to its own box, shared by all four phases, drawn behind Lyra
  // (between the clouds and idle Lyra).
  const umbBox = SCENES.boxes.umbrella;
  if (String(umbBox) !== String([WX.UMBRELLA.x, WX.UMBRELLA.y, WX.UMBRELLA.rows[0].length, WX.UMBRELLA.rows.length]))
    throw new Error('weather_art.mjs UMBRELLA no longer fills scenes.json boxes.umbrella');
  await page.evaluate(() => { __clearLo(); WX.drawUmbrella(window.__G.ctx); __blit(); });
  save(path.join(RES, 'umbrella.png'), await page.evaluate((b) => __png(b), pxBox(umbBox)));

  // Ambient: only the roofs' 1-px top edges (#1c1c34, the game's own roof highlight) on black,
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
}
