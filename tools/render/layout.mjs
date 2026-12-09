// Face layout (see DECISIONS.md) and where the renderer writes its outputs, shared by every render step.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { HOME } from './moments.mjs';  // Lyra's idle sprite origin, where every moment starts and ends

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(HERE, '../..');
export const RES = path.join(ROOT, 'watchface/src/main/res/drawable-nodpi');
export const FRAMES = path.join(HERE, 'out/frames');
export const SHOTS = path.join(ROOT, 'docs/screenshots');
export const STORE = path.join(HERE, 'out/store');

// Which layers each phase x weather scene shows, the moment sets and the lo-pixel boxes, shared with
// make_scenes.py (which writes the same table into the watch face's conditions).
export const SCENES = JSON.parse(fs.readFileSync(path.join(HERE, 'scenes.json'), 'utf8'));

// The face is 426x426 units = Pixel Watch 5 pixels, 1:1.
// The scene is a 71x71 window of game pixels scaled x6 (exactly 426 px).
export const PX = 426, K = SCENES.K, LO = 71, OFF = 0;
export const SKY = { tx: -224, ty: -19 };          // moon (game 248..270, 20..42) lands at lo 24..46, 1..23
export const ROOF = { tx: 0, ty: -64, off: 50 };   // roof [70,128,60] at lo 10..70, top at lo 64; chimney at 20..26
export { HOME };
export const LYRA_BOX = SCENES.boxes.idle;         // lo box covering every idle frame (tail, breathing, blink)
export const TIME = { k: 7, box: [33, 146, 360, 56], col: '#f0a040' };  // CATSCAPE title orange
export const DATE = { k: 3, box: [33, 212, 360, 24], col: '#f1e7da' };  // game text cream
// Temperature: the date's glyphs on their own line under it, ending above the umbrella's apex (y 264).
export const TEMP = { box: [33, 240, 360, 24], sample: '12°' };
export const AMB = { time: '#8a8a8a', date: '#6a6a6a', lyra: '#7a5a34' };
export const TICK_MS = 1000 / 60, STEP = 4;        // game ticks are 60 Hz; frames sampled every 4 ticks (15 fps)

// Game-pixel box -> output pixel box
export const pxBox = (b) => [b[0] * K + OFF, b[1] * K + OFF, b[2] * K, b[3] * K];
