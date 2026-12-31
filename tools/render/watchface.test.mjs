// Checks on the parts of watchface.xml that make_scenes.py doesn't generate: npm test in tools/render
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, RES } from './layout.mjs';

const XML = fs.readFileSync(path.join(ROOT, 'watchface/src/main/res/raw/watchface.xml'), 'utf8');
const END = '<!-- END generated scenes -->';
const HAND = XML.slice(XML.indexOf(END));

test('every image and bitmap font the face names exists', () => {
  const drawables = new Set(fs.readdirSync(RES).map(f => path.parse(f).name));
  const used = [...XML.matchAll(/\bresource="([^"]+)"/g)].map(m => m[1]);
  assert.ok(used.length > 0);
  assert.deepEqual([...new Set(used)].filter(r => !drawables.has(r)), []);
  const fonts = new Set([...XML.matchAll(/<BitmapFont name="([^"]+)"/g)].map(m => m[1]));
  const families = [...XML.matchAll(/<BitmapFont family="([^"]+)"/g)].map(m => m[1]);
  assert.ok(families.length > 0);
  assert.deepEqual(families.filter(f => !fonts.has(f)), []);
});

test('ambient shows the same time, date and temperature as active, and temperature only with weather', () => {
  assert.ok(XML.includes(END));
  for (const re of [/<DigitalClock[\s\S]*?<\/DigitalClock>/g, /<PartText name="date[\s\S]*?<\/PartText>/g,
    /<Condition>[\s\S]*?<\/Condition>/g]) {
    const found = HAND.match(re) ?? [];
    assert.equal(found.length, 2, String(re));
    assert.equal(found[1].replaceAll('_ambient', ''), found[0]);
  }
  const guarded = HAND.match(/<Condition>[\s\S]*?<\/Condition>/g);
  for (const c of guarded) {
    assert.ok(c.includes('<Expression name="hasTemp"><![CDATA[[WEATHER.IS_AVAILABLE] && !([WEATHER.IS_ERROR])]]></Expression>'));
    assert.match(c, /<Compare expression="hasTemp">[\s\S]*\[WEATHER\.TEMPERATURE\][\s\S]*<\/Compare>/);
    assert.ok(!c.includes('<Default>'));
  }
  const unguarded = guarded.reduce((xml, c) => xml.replace(c, ''), XML);
  assert.ok(!unguarded.includes('[WEATHER.TEMPERATURE]'));
});
