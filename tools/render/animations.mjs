// Animations: Lyra's idle loops, her moments (moments.mjs) and the weather loops. Each scene function
// draws one tick t into lo (and may queue game text/thoughts); frames are written to out/frames/<name>/
// as PNG + meta.json for make_webp.py (loop: play forever, else once per trigger).

import fs from 'node:fs';
import path from 'node:path';
import * as WX from './weather_art.mjs';
import { momentTicks } from './moments.mjs';
import { save } from './game_page.mjs';
import { FRAMES, SCENES, HOME, LYRA_BOX, TICK_MS, STEP, pxBox } from './layout.mjs';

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

const evenTicks = (total) => Array.from({ length: Math.ceil(total / STEP) }, (_, i) => [i * STEP, STEP * TICK_MS]);

// A moment's `o` = { phase, rest, umbrella, moment }: the phase (and umbrella) pick what the moment
// repaints over Lyra's idle spot; the rest is moments.mjs's.
const addScenes = (page) => page.evaluate(({ HOME, LYRA_BOX, idles }) => {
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
  // moments.mjs commands: drawn into lo, then (after the blit) the game's text and thought bubbles,
  // which it draws on its output canvas.
  const intoLo = {
    lyra: ({ what, x, y, spr, ...pose }) => __lyra(x, y, spr ? { ...pose, spr: G.CAT[spr] } : pose),
    bird: ({ spr, x, y, flip }) => G.drawSprite(G[spr], G.BIRD_PAL, x, y, flip),
    mew: ({ x, y, meowT, pawT }) => {
      G.state = 'play'; G.S = S_SCENE; G.frame = 1;
      const p = G.newPlayer(); p.x = x; p.y = y; p.meowT = meowT; p.pawT = pawT;
      G.player = p; G.drawCat();
    },
  };
  const onOut = {
    mew: () => { const d = G.dctx; d.setTransform(1, 0, 0, 1, L.OFF, L.OFF); G.flushText(); d.setTransform(1, 0, 0, 1, 0, 0); },
    // The bubble over Lyra's head, drawn as the game draws it at its own scale TS.
    thought: ({ text, t, dur }) => {
      const TS = 2.5, head = (HOME.x + 13) * S_SCENE, top = (HOME.y - 1) * S_SCENE, dy = 18;
      G.state = 'play'; G.S = TS;
      const p = G.newPlayer(); p.x = head / TS - 10; p.y = (top - dy) / TS + 3 + 3; G.player = p;
      G.thoughts = [{ text, t, dur }];
      G.cvs = { width: 352, height: 426 };
      const d = G.dctx; d.setTransform(1, 0, 0, 1, 0, dy); G.drawThought(); d.setTransform(1, 0, 0, 1, 0, 0);
      G.cvs = G.realCvs;
    },
  };
  window.__scene = {
    // Idle loops: tick value is an index into the idle's pose list.
    idle(i, o) { __clearLo(); __lyra(HOME.x, HOME.y, idles[o.idle][i]); __blit(); },

    moment(t, o) {
      const cmds = MOMENTS.momentAt(o.moment, t, o, __roofTop);
      for (const { what } of cmds) if (!intoLo[what] && !onOut[what]) throw new Error('unhandled moment command: ' + what);
      __clearLo(); homePatch(o);
      for (const cmd of cmds) intoLo[cmd.what]?.(cmd);
      __blit();
      for (const cmd of cmds) onOut[cmd.what]?.(cmd);
    },

    // Weather loops (weather_art.mjs), full width down to the roofline, or the lightning bolt's box.
    precip(f, o) { __clearLo(); WX.drawPrecip(G.ctx, o.kind, f); __blit(); },
    bolt(on) { __clearLo(); if (on) WX.drawBolt(G.ctx); __blit(); },
  };
}, { HOME, LYRA_BOX, idles: Object.fromEntries(Object.entries(IDLES).map(([k, v]) => [k, v.map(p => p[0])])) });

async function animation(page, name, fn, o, ticks, crop, loop) {
  const dir = path.join(FRAMES, name);
  fs.mkdirSync(dir, { recursive: true });
  const durations = [];
  let n = 0;
  for (const [t, ms] of ticks) {
    const b64 = await page.evaluate(([fn, t, o, crop]) => { __scene[fn](t, o); return __png(crop); }, [fn, t, o, crop]);
    save(path.join(dir, String(n++).padStart(4, '0') + '.png'), b64);
    durations.push(Math.round(ms));
  }
  fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ durations, box: crop, loop }));
}

export async function renderAnimations(page) {
  await addScenes(page);
  for (const [name, list] of Object.entries(IDLES))
    await animation(page, name, 'idle', { idle: name }, list.map((p, i) => [i, p[1]]), pxBox(LYRA_BOX), true);

  // Moments: one set per phase sky, and a wet set per phase under the umbrella (which their patch
  // repaints), starting from her loaf, or asleep at night. The sets are scenes.json's moment_sets
  // (make_scenes.py says which shows when); names are m_<set>_<moment>.
  for (const [set, { phase, rest, umbrella, moments }] of Object.entries(SCENES.moment_sets)) {
    for (const m of moments)
      await animation(page, `m_${set}_${m}`, 'moment', { phase, rest, umbrella, moment: m }, evenTicks(momentTicks(m, rest)), null, false);
  }

  // Weather loops: precipitation is cropped to the sky above the roofline; the bolt flashes twice
  // every ~5 s in its own small box.
  for (const [kind, { frames, ms }] of Object.entries(WX.PRECIP))
    await animation(page, `wx_${kind}`, 'precip', { kind }, Array.from({ length: frames }, (_, f) => [f, ms]), pxBox(SCENES.boxes.precip), true);
  await animation(page, 'wx_bolt', 'bolt', {}, [[false, 3600], [true, 70], [false, 90], [true, 70], [false, 1200]], pxBox(SCENES.boxes.bolt), true);
}
