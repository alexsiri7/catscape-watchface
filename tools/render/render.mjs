// Renders every Catscape watch face bitmap from the game's own drawing code.
//
// reference/index.html + reference/game.js are a verbatim copy of alexsiri7/catscape (commit in
// DECISIONS.md), loaded in headless Chromium by game_page.mjs. Nothing is redrawn by hand: Lyra, the
// bird, the night sky, the rooftops, the "mew" bubble and the thought bubble are the game's drawSprite /
// CAT / BIRD* / drawNightSky / drawRooftops / drawCat / drawThought, drawn at 1x into the game's own
// 320x192 `lo` canvas and scaled up by an integer factor with smoothing off, exactly as the game's
// render() does. This file only sequences the steps; each lives in its own module.
//
// Output:
//   watchface/src/main/res/drawable-nodpi/*.png    static layers, glyphs, preview
//   tools/render/out/frames/<name>/NNNN.png + meta  animation frames (packed by make_webp.py)
//   docs/screenshots/*.png                         composited renders of the face
//   tools/render/out/store/*.png                   Play listing art (flattened into fastlane/ by make_store.py)
//
// Usage: (cd tools/render && npm install && node render.mjs && python3 make_webp.py && python3 make_store.py)

import fs from 'node:fs';
import path from 'node:path';
import { openGamePage } from './game_page.mjs';
import { renderLayers } from './layers.mjs';
import { renderGlyphs } from './glyphs.mjs';
import { renderAnimations } from './animations.mjs';
import { renderScreenshots } from './screenshots.mjs';
import { renderStoreArt } from './store_art.mjs';
import { HERE, RES, FRAMES, SHOTS, STORE, PX, K, LO, OFF, HOME, LYRA_BOX, TIME, DATE, pxBox } from './layout.mjs';

// Outputs that may not be written again (a renamed moment or store screenshot) must not linger.
fs.rmSync(FRAMES, { recursive: true, force: true });
for (const d of [RES, FRAMES, SHOTS, STORE, path.join(SHOTS, 'scenes')]) fs.mkdirSync(d, { recursive: true });
for (const f of fs.readdirSync(SHOTS)) if (/^moment_.*\.png$/.test(f)) fs.rmSync(path.join(SHOTS, f));
for (const f of fs.readdirSync(STORE)) if (/^wear_.*\.png$/.test(f)) fs.rmSync(path.join(STORE, f));

const { browser, page } = await openGamePage();
await renderLayers(page);
await renderGlyphs(page);
await renderAnimations(page);
await renderScreenshots(page);
await renderStoreArt(page);
await browser.close();

const box = pxBox(LYRA_BOX);
fs.writeFileSync(path.join(HERE, 'out/layout.json'), JSON.stringify({ PX, K, LO, OFF, HOME, LYRA_BOX_PX: box, TIME, DATE }, null, 2));
console.log('rendered; lyra box px', box);
