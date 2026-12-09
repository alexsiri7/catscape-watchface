// Lyra's moments as timelines: what is drawn at game tick t, as a list of draw commands. Plain module, no
// DOM: game_page.mjs loads it into the page as window.MOMENTS (like weather_art.mjs), animations.mjs's
// __scene.moment draws the commands with the game's own functions, and moments.test.mjs checks the
// timelines with node --test.
//
// Commands, drawn in order into the scene (lo pixels):
//   { what: 'lyra', x, y, pose?, spr?, blink?, flip? }  __lyra; spr names a game CAT sprite ('jump', 'run1'...)
//   { what: 'bird', spr, x, y, flip }                   drawSprite of the game's BIRD1/2/3 with BIRD_PAL
//   { what: 'mew', x, y, meowT, pawT }                  the game's drawCat() with its meow bubble and paw swipe
//   { what: 'thought', text, t, dur }                   the game's drawThought() bubble
// `o` = { phase, rest, umbrella }: rest is the idle pose Lyra wakes from and returns to ('sleep' at night,
// 'loaf' in the rain), or null when she idles standing. roofTop(x) is the roofline's top y at lo x (the game's
// roofYAt, as placed on the face).

// Lyra's idle sprite origin (lo), standing on the roof: every moment starts and ends here.
export const HOME = { x: 28, y: 55 };

// Length of each standing moment in game ticks (60 Hz).
export const MOMENT_TICKS = { trot: 176, bird: 240, mew: 120, thought: 180, stretch: 144, loaf: 180 };
// Ticks a moment that starts from a resting idle spends in the rest pose before and after it.
export const REST = 12;

const lerp = (a, b, k) => a + (b - a) * Math.max(0, Math.min(1, k));
const birdSpr = (t) => ((t >> 2) & 1) ? 'BIRD2' : 'BIRD3';
const runSpr = (t) => (t >> 3) % 2 ? 'run1' : 'run2';
const lyra = (x, y, pose = {}) => ({ what: 'lyra', x, y, ...pose });

// Trot: Lyra trots off along the rooftops to the right and comes back round from the left.
const TROT = { speed: 0.6, start: 10, lap: 71 + 16 + 4 };
const trotting = (u) => u >= TROT.start && u < TROT.start + TROT.lap / TROT.speed;
export const trotX = (u) => {
  if (!trotting(u)) return HOME.x;
  const x = HOME.x + (u - TROT.start) * TROT.speed;
  return x > 71 + 2 ? x - TROT.lap : x;
};

const MOMENTS = {
  // She follows the roofline with the game's drawWin() easing (fast fall, quick hop up), replayed from
  // tick 0 so any tick can be rendered on its own.
  trot(t, o, roofTop) {
    const moving = trotting(t);
    let y = HOME.y, target = y;
    for (let u = 0; u <= t; u++) { target = roofTop(trotX(u) + 8) - 9; y += (target - y) * (target < y ? 0.35 : 0.5); }
    const settled = Math.abs(y - target) < 1;
    const bob = moving && settled ? -Math.round(Math.abs(Math.sin(t / 6))) : 0;
    const spr = !moving ? null : !settled ? 'jump' : runSpr(t);
    return [lyra(Math.round(trotX(t)), Math.round(moving ? y : HOME.y) + bob, spr ? { spr } : {})];
  },

  // Bird: a bird flies in and perches on the roof; Lyra wiggles, pounces, the bird takes off the way it
  // leaves the bedroom sill (the game's birdPos), Lyra lands and trots back home.
  bird(t, o, roofTop) {
    const perch = { x: 52, y: roofTop(54) - 5 }, land = 40;
    let bird;
    if (t < 64) { const k = t / 64; bird = { spr: birdSpr(t), x: lerp(76, perch.x, k), y: lerp(8, perch.y, k) - Math.sin(k * Math.PI) * 6, flip: true }; }
    else if (t < 128) bird = { spr: 'BIRD1', x: perch.x + ((t >> 6) % 3 === 2 ? 1 : 0), y: perch.y + ((t >> 4) % 4 === 0 ? -1 : 0), flip: ((t - 64) >> 5) % 2 === 1 };
    else { const k = t - 128; bird = { spr: birdSpr(k), x: perch.x + k * 0.9, y: perch.y - k * 0.8 - Math.sin(k / 3) * 1.5, flip: false }; }
    let cat;
    if (t < 124) cat = lyra(HOME.x + (t >= 96 ? ((t >> 2) & 1) : 0), HOME.y, { blink: t >= 70 && t < 76 });
    else if (t < 154) { const k = (t - 124) / 30; cat = lyra(Math.round(lerp(HOME.x, land, k)), Math.round(HOME.y - Math.sin(k * Math.PI) * 12), { spr: 'jump' }); }
    else if (t < 186) cat = lyra(land, HOME.y, { blink: t >= 172 && t < 178 });
    else if (t < 221) cat = lyra(Math.round(lerp(land, HOME.x, (t - 186) / 35)), HOME.y, { spr: runSpr(t), flip: true });
    else cat = lyra(HOME.x, HOME.y, { flip: t < 232 });
    return [{ what: 'bird', ...bird }, cat];
  },

  // Mew: the game's meow bubble ("mew") and two paw swipes.
  mew(t, o, roofTop) {
    return [{
      what: 'mew', x: HOME.x + 2, y: HOME.y - 1,
      meowT: t >= 8 && t < 53 ? 53 - t : 0,
      pawT: t >= 62 && t < 74 ? 74 - t : t >= 82 && t < 94 ? 94 - t : 0,
    }];
  },

  // Stretch: idle -> play-bow stretch (new pose) with a blink -> idle.
  stretch(t, o, roofTop) {
    return [lyra(HOME.x, HOME.y, t >= 12 && t < 118 ? { pose: 'stretch', blink: t >= 70 && t < 76 } : {})];
  },

  // Loaf: idle -> loaf (new pose) with two slow blinks -> idle.
  loaf(t, o, roofTop) {
    const slow = (t >= 56 && t < 84) || (t >= 112 && t < 140);
    return [lyra(HOME.x, HOME.y, t >= 12 && t < 168 ? { pose: 'loaf', blink: slow } : {})];
  },

  // Thought: one of Lyra's own lines in the game's thought bubble. At night she stays asleep (she is
  // dreaming it); in the rain she stays in her loaf.
  thought(t, o, roofTop) {
    const blink = t >= 120 && t < 126;
    const pose = o.rest === 'sleep' ? { pose: 'sleep' } : o.rest ? { pose: o.rest, blink } : { blink };
    return [lyra(HOME.x, HOME.y, pose), { what: 'thought', text: 'Oopsie. Not sorry.', t, dur: MOMENT_TICKS.thought }];
  },
};

// A moment from a resting idle (except the thought, which she has in her rest pose): REST ticks of the rest
// pose, then she gets up and the standing moment plays, then REST ticks back in the rest pose. So every
// moment's first and last frame matches its idle's first frame.
const wrapped = (m, rest) => !!rest && m !== 'thought';

export function momentTicks(m, rest) {
  return MOMENT_TICKS[m] + (wrapped(m, rest) ? 2 * REST : 0);
}

export function momentAt(m, t, o, roofTop) {
  if (!wrapped(m, o.rest)) return MOMENTS[m](t, o, roofTop);
  if (t < REST || t >= REST + MOMENT_TICKS[m]) return [lyra(HOME.x, HOME.y, { pose: o.rest })];
  return MOMENTS[m](t - REST, o, roofTop);
}
