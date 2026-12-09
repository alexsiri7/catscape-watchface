// The time and date glyph sets (active and ambient) into res/, drawn by the page's __glyph.

import path from 'node:path';
import { save } from './game_page.mjs';
import { RES, TIME, DATE, AMB } from './layout.mjs';

const TIME_CHARS = '0123456789:';
const DATE_CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ -°';  // '-' and '°' for the temperature
const glyphName = (ch) => ch === ':' ? 'colon' : ch === ' ' ? 'space' : ch === '-' ? 'minus' : ch === '°' ? 'deg'
  : /[0-9]/.test(ch) ? 'n' + ch : ch.toLowerCase();
const FONT_SETS = [
  { prefix: 'gt_', chars: TIME_CHARS, col: TIME.col, k: TIME.k, shadow: true },
  { prefix: 'gd_', chars: DATE_CHARS, col: DATE.col, k: DATE.k, shadow: true },
  { prefix: 'at_', chars: TIME_CHARS, col: AMB.time, k: TIME.k, shadow: false },
  { prefix: 'ad_', chars: DATE_CHARS, col: AMB.date, k: DATE.k, shadow: false },
];

export async function renderGlyphs(page) {
  for (const f of FONT_SETS) for (const ch of f.chars) {
    save(path.join(RES, f.prefix + glyphName(ch) + '.png'), await page.evaluate(({ ch, col, k, shadow }) =>
      __pngOf(__glyph(ch, col, k, shadow)), { ch, col: f.col, k: f.k, shadow: f.shadow }));
  }
}
