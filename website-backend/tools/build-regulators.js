'use strict';
// Merges the original pop-up entries with regulators/countries.js into src/regulators.json.
// Usage: node tools/build-regulators.js
const fs = require('fs');
const path = require('path');
const root = path.resolve(__dirname, '..');
const orig = JSON.parse(fs.readFileSync(path.join(root, 'regulators', 'original-popup.json'), 'utf8'));
const { COUNTRIES, ALIAS } = require(path.join(root, 'regulators', 'countries.js'));
const countries = {};
for (const [k, v] of Object.entries(orig.R)) countries[k === 'GL' ? 'ZZ' : k] = v;   // GL (Global) -> ZZ, GL is Greenland
for (const [k, v] of Object.entries(COUNTRIES)) { if (!countries[k]) countries[k] = v; }   // hand-tuned originals win
countries.EU.region = true; countries.ZZ.region = true;
for (const [k, v] of Object.entries(ALIAS)) if (!countries[v]) throw new Error(`alias ${k} -> ${v} missing`);
for (const [k, v] of Object.entries(countries)) {
  if (!v.n || !Array.isArray(v.r) || !v.r.length) throw new Error('bad entry ' + k);
  for (const r of v.r) if (r.length !== 4 || !/^[copbt](,[copbt])*$/.test(r[3])) throw new Error('bad row ' + k + ' ' + JSON.stringify(r));
}
const out = { version: new Date().toISOString().slice(0, 10), modules: orig.M, iso: orig.ISO, global: 'ZZ', countries, alias: ALIAS };
fs.writeFileSync(path.join(root, 'src', 'regulators.json'), JSON.stringify(out));
// Coverage report against every ISO 3166-1 region the runtime knows.
const dn = new Intl.DisplayNames(['en'], { type: 'region' });
const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'; const missing = [];
for (const a of A) for (const b of A) { const c = a + b; let n; try { n = dn.of(c); } catch (e) { continue; } if (!n || n === c || /^(EU|EZ|UN|QO|XA|XB|ZZ|AC|CP|CQ|DG|EA|IC|TA|AN|BU|CS|DD|DY|FX|HV|NH|RH|SU|TP|VD|YD|YU|ZR)$/.test(c)) continue; if (!countries[c] && !ALIAS[c]) missing.push(c + ' ' + n); }
console.log(`entries: ${Object.keys(countries).length}, aliases: ${Object.keys(ALIAS).length}, missing: ${missing.length}`);
if (missing.length) console.log(missing.join('\n'));
