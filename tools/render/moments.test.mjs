// Timeline checks for moments.mjs: npm test (node --test) in tools/render
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { HOME, MOMENT_TICKS, momentAt, momentTicks, trotX } from './moments.mjs';
import { ROOT, SCENES, LO, STEP } from './layout.mjs';

const GAME = fs.readFileSync(path.join(ROOT, 'reference/game.js'), 'utf8');
const BIRD = JSON.parse(GAME.match(/^const BIRD1 = (\[.*\]);$/m)[1]);
const flatRoof = () => HOME.y + 9;  // a roof whose top is under Lyra's feet everywhere
const lyraOf = (cmds) => cmds.find(c => c.what === 'lyra');
const shown = (cmd) => Object.fromEntries(Object.entries(cmd).filter(([, v]) => v !== false));

test('every phase has a dry and a wet moment set, each with known moments', () => {
  const want = ['dawn', 'day', 'dusk', 'night'].flatMap(p => [p, `${p}_wet`]);
  assert.deepEqual(Object.keys(SCENES.moment_sets).sort(), want.sort());
  for (const [set, { moments }] of Object.entries(SCENES.moment_sets)) {
    assert.ok(moments.length > 0, `${set} is empty`);
    for (const m of moments) assert.ok(m in MOMENT_TICKS, `${set}: unknown moment ${m}`);
  }
});

for (const [set, { rest, umbrella, moments }] of Object.entries(SCENES.moment_sets)) {
  for (const m of moments) {
    test(`m_${set}_${m}: first and last frames are the ${rest ?? 'standing'} idle's first frame at HOME`, () => {
      const len = momentTicks(m, rest), o = { phase: SCENES.moment_sets[set].phase, rest, umbrella };
      const seams = [0, STEP - 1, len - STEP, len - 1];
      for (const t of seams) {
        const cmds = momentAt(m, t, o, flatRoof);
        const mew = cmds.find(c => c.what === 'mew'), bird = cmds.find(c => c.what === 'bird');
        if (mew) assert.deepEqual(mew, { what: 'mew', x: HOME.x + 2, y: HOME.y - 1, meowT: 0, pawT: 0 }, `t=${t}`);
        else assert.deepEqual(shown(lyraOf(cmds)), { what: 'lyra', x: HOME.x, y: HOME.y, ...(rest ? { pose: rest } : {}) }, `t=${t}`);
        if (bird) assert.ok(bird.x >= LO, `t=${t}: bird on screen at x ${bird.x}`);
      }
    });
  }
}

test('the trot leaves and returns to HOME.x without a jump on screen', () => {
  const len = MOMENT_TICKS.trot;
  assert.equal(trotX(0), HOME.x);
  assert.equal(trotX(len - 1), HOME.x);
  let wraps = 0;
  for (let t = 1; t < len; t++) {
    const step = Math.round(trotX(t)) - Math.round(trotX(t - 1));
    if (Math.abs(step) > 1) { wraps++; assert.ok(trotX(t - 1) > LO && trotX(t) < 0, `t=${t}: jumps ${step} on screen`); }
  }
  assert.equal(wraps, 1);
  const drawn = Array.from({ length: len }, (_, t) => lyraOf(momentAt('trot', t, {}, flatRoof)).x);
  assert.ok(drawn.some(x => x > LO), 'she never leaves the scene');
});

test('the bird never enters LYRA_BOX before the pounce', () => {
  const [bx, by, bw, bh] = SCENES.boxes.idle;
  const pounce = Array.from({ length: MOMENT_TICKS.bird }, (_, t) => t)
    .find(t => lyraOf(momentAt('bird', t, {}, flatRoof)).spr === 'jump');
  assert.ok(pounce > 0);
  for (let t = 0; t < pounce; t++) {
    const { x, y } = momentAt('bird', t, {}, flatRoof).find(c => c.what === 'bird');
    const apart = x >= bx + bw || x + BIRD[0].length <= bx || y >= by + bh || y + BIRD.length <= by;
    assert.ok(apart, `t=${t}: bird at ${x},${y} inside ${SCENES.boxes.idle}`);
  }
});
