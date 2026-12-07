'use strict';
// Patches a TestMyPlan website export so it uses this backend:
//   - live threats feed library (all pages)  -> backend /api/threats first
//   - regulatory pop-up (pages that have it) -> backend /api/geo + full regulator dataset
// Usage: node tools/patch.js "/path/to/TestMyPlan Website.html" public/index.html
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const d = __dirname;
const [, , inFile, outFile] = process.argv;
if (!inFile || !outFile) { console.error('usage: node tools/patch.js <export.html> <out.html>'); process.exit(1); }

const feedOrig = fs.readFileSync(path.join(d, 'feed.orig.js'), 'utf8');
const la = feedOrig.indexOf('async function loadAll(){'), lb = feedOrig.indexOf('\n', la);
const feedNew = feedOrig.slice(0, la) + fs.readFileSync(path.join(d, 'loadall.new.js'), 'utf8').trimEnd() + feedOrig.slice(lb);
const popupOrig = fs.readFileSync(path.join(d, 'popup.orig.js'), 'utf8');
const popupNew = require('./build-popup')();
const SWAPS = [['live threats feed', feedOrig, feedNew], ['regulatory pop-up', popupOrig, popupNew]];

let outer = fs.readFileSync(inFile, 'utf8');
const code = outer.match(/<script>([\s\S]*)<\/script>\s*<\/body>/)[1];
const P = {};
const re = /^P\["([^"]+)"\]=/mg; const idx = []; let r;
while ((r = re.exec(code))) idx.push(r.index);
for (let i = 0; i < idx.length; i++) {
  const seg = code.slice(idx[i], i + 1 < idx.length ? idx[i + 1] : code.length);
  try { eval(seg); } catch (e) { eval(seg.slice(0, seg.indexOf('";\n') + 2)); }
}
const count = {};
for (const page in P) {
  const s = P[page];
  const ma = s.indexOf('<script type="__bundler/manifest">'); if (ma < 0) continue;
  const man = JSON.parse(s.slice(s.indexOf('>', ma) + 1, s.indexOf('</script>', ma)));
  for (const k in man) {
    const e = man[k]; if (!/javascript/.test(e.mime)) continue;
    let buf = Buffer.from(e.data, 'base64'); if (e.compressed) buf = zlib.gunzipSync(buf);
    const txt = buf.toString();
    for (const [label, from, to] of SWAPS) {
      if (txt !== from) continue;
      let nb = Buffer.from(to); if (e.compressed) nb = zlib.gzipSync(nb, { level: 9 });
      const nd = nb.toString('base64');
      if (outer.includes(e.data)) outer = outer.split(e.data).join(nd);
      else if (!outer.includes(nd)) throw new Error(`${label}: data for ${page} not found`);
      count[label] = (count[label] || 0) + 1;
      console.log(`patched ${label} in ${page}`);
    }
  }
}
if (!count['live threats feed']) throw new Error('feed library not found: the export changed, update tools/feed.orig.js');
if (!outer.includes('window.TMP_API_BASE'))
  outer = outer.replace('<body><iframe id="v"', '<body>\n<!-- Backend API. Leave empty to use this site\'s own origin (/api/...), or set e.g. "https://api.testmyplan.com". -->\n<script>window.TMP_API_BASE=window.TMP_API_BASE||"";</script>\n<iframe id="v"');
fs.writeFileSync(outFile, outer);
console.log('done', count);
