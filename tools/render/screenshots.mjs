// Screenshots: the face composited in WFF draw order from the real layer PNGs and animation frames (bg,
// sky, clouds, umbrella, idle Lyra, moment, weather, time, date), clipped to the round screen (or, with
// square, unclipped and scaled up by an integer factor, for the Play listing, which wants square Wear OS
// screenshots without the round mask). Time 10:08, Thu 22 Oct 2026. Which layers a phase x weather scene
// uses is scenes.json, read the way make_scenes.py's reference model reads it.

import fs from 'node:fs';
import path from 'node:path';
import { save } from './game_page.mjs';
import { HERE, RES, FRAMES, SHOTS, SCENES, TIME, DATE, TEMP, AMB, STEP, pxBox } from './layout.mjs';

const resPng = (name) => fs.readFileSync(path.join(RES, name + '.png')).toString('base64');
const frame = (name, i) => {
  const meta = JSON.parse(fs.readFileSync(path.join(FRAMES, name, 'meta.json'), 'utf8'));
  return { b64: fs.readFileSync(path.join(FRAMES, name, String(i).padStart(4, '0') + '.png')).toString('base64'), at: meta.box ? meta.box.slice(0, 2) : [0, 0] };
};

function sceneLayers({ phase = 'night', weather = 'none', moment = null, t = 0, idleFrame = 0 }) {
  const set = SCENES.wet.includes(weather) ? `${phase}_wet` : phase, ms = SCENES.moment_sets[set];
  const L = [{ b64: resPng(`bg_${phase}`), at: [0, 0] }];
  if (SCENES.sky_visible.includes(weather)) L.push({ b64: resPng(`sky_${phase}`), at: [0, 0] });
  const cloud = SCENES.clouds[weather];
  if (cloud) L.push({ b64: resPng(`cloud_${cloud}_${phase}`), at: [0, 0] });
  if (ms.umbrella) L.push({ b64: resPng('umbrella'), at: pxBox(SCENES.boxes.umbrella).slice(0, 2) });
  L.push(frame(`lyra_${ms.rest ?? 'idle'}`, idleFrame));
  if (moment) L.push(frame(`m_${set}_${moment}`, Math.round(t / STEP)));
  for (const r of SCENES.precip[weather] || []) L.push(frame(r, r === 'wx_bolt' ? 1 : 2));
  if (SCENES.fog.includes(weather)) L.push({ b64: resPng(`fog_${phase}`), at: [0, 0] });
  return L;
}

// Screenshots show a sample temperature whenever the scene has weather (the watch hides it otherwise).
export async function shot(page, file, { ambient = false, square = 0, ...scene } = {}) {
  const temp = ambient || (scene.weather && scene.weather !== 'none') ? TEMP : null;
  const layers = ambient ? [{ b64: resPng('scene_ambient'), at: [0, 0] }] : sceneLayers(scene);
  save(file, await page.evaluate(async ({ ambient, layers, TIME, DATE, AMB, square, temp }) => {
    const o = document.createElement('canvas'); o.width = L.PX; o.height = L.PX;
    const g = o.getContext('2d'); g.imageSmoothingEnabled = false;
    g.fillStyle = '#000'; g.fillRect(0, 0, L.PX, L.PX);
    for (const l of layers) g.drawImage(await __loadImage(l.b64), l.at[0], l.at[1]);
    // Centred in the box b.
    const text = (str, set, b) => __textRow(g, str, set, b[0] + (b[2] - 8 * set.k * str.length) / 2, b[1]);
    text('10:08', { k: TIME.k, col: ambient ? AMB.time : TIME.col, shadow: !ambient }, TIME.box);
    text('THU 22 OCT', { k: DATE.k, col: ambient ? AMB.date : DATE.col, shadow: !ambient }, DATE.box);
    if (temp) text(temp.sample, { k: DATE.k, col: ambient ? AMB.date : DATE.col, shadow: !ambient }, temp.box);
    if (square) {
      const u = document.createElement('canvas'); u.width = u.height = L.PX * square;
      const ug = u.getContext('2d'); ug.imageSmoothingEnabled = false; ug.drawImage(o, 0, 0, u.width, u.height);
      return __pngOf(u);
    }
    g.globalCompositeOperation = 'destination-in'; g.beginPath(); g.arc(L.PX / 2, L.PX / 2, L.PX / 2, 0, Math.PI * 2); g.fill();
    g.globalCompositeOperation = 'destination-over'; g.fillStyle = '#000'; g.fillRect(0, 0, L.PX, L.PX);
    return __pngOf(o);
  }, { ambient, layers, TIME, DATE, AMB, square, temp }));
}

// A row of scenes for the PR / docs (one 426 px tall image, one face per scene).
async function sheet(page, file, scenes) {
  const shots = [];
  const tmp = path.join(HERE, 'out', 'sheet_tmp.png');
  for (const s of scenes) { await shot(page, tmp, s); shots.push(fs.readFileSync(tmp).toString('base64')); }
  fs.rmSync(tmp);
  save(file, await page.evaluate(async (shots) => {
    const o = document.createElement('canvas'); o.width = L.PX * shots.length; o.height = L.PX;
    const g = o.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, o.width, o.height);
    for (const [i, b] of shots.entries()) g.drawImage(await __loadImage(b), i * L.PX, 0);
    return __pngOf(o);
  }, shots));
}

const SHEET_PHASES = ['dawn', 'day', 'dusk', 'night'];
const MOMENT_T = { trot: 40, bird: 136, mew: 30, thought: 90, stretch: 60, loaf: 40 };

export async function renderScreenshots(page) {
  await shot(page, path.join(RES, 'preview.png'), { phase: 'day', weather: 'clear' });  // PREVIEW_TIME is 10:08
  await shot(page, path.join(SHOTS, 'active.png'), { phase: 'day', weather: 'clear' });
  await shot(page, path.join(SHOTS, 'ambient.png'), { ambient: true });
  for (const w of SCENES.weathers) await sheet(page, path.join(SHOTS, 'scenes', `${w}.png`), SHEET_PHASES.map(phase => ({ phase, weather: w })));
  for (const [m, t] of Object.entries(MOMENT_T)) await shot(page, path.join(SHOTS, `moment_${m}.png`), { phase: 'day', weather: 'clear', moment: m, t });
  await sheet(page, path.join(SHOTS, 'scenes', 'moments_day.png'), Object.entries(MOMENT_T).map(([m, t]) => ({ phase: 'day', weather: 'partly', moment: m, t })));
  await sheet(page, path.join(SHOTS, 'scenes', 'moments_rain.png'), [['mew', 42], ['thought', 90], ['stretch', 72]].map(([m, t]) => ({ phase: 'dusk', weather: 'rain', moment: m, t })));
  await sheet(page, path.join(SHOTS, 'scenes', 'moments_rain_night.png'), [['mew', 42], ['thought', 90], ['stretch', 72]].map(([m, t]) => ({ phase: 'night', weather: 'heavyrain', moment: m, t })));
}
