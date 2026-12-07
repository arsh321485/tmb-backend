'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { srv, setFail } = require('./fixtures');

test('collector + API end to end', async t => {
  await new Promise(r => srv.listen(0, r));
  const up = `http://127.0.0.1:${srv.address().port}`;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tmp-'));
  Object.assign(process.env, {
    TMP_RANSOMWARE_URL: up + '/victims', TMP_ATTACK_URL: up + '/attacks', TMP_BREACH_URL: up + '/breaches', TMP_KEV_URL: up + '/kev',
    TMP_DATA_FILE: path.join(dir, 'threats.json'), TMP_ADMIN_TOKEN: 'secret-token',
    TMP_GEO_DB_FILE: path.join(__dirname, 'geo-fixture.csv')
  });
  const { server, collector } = require('../src/server');
  await new Promise(r => server.listen(0, r));
  const api = `http://127.0.0.1:${server.address().port}`;
  t.after(() => { server.close(); srv.close(); collector.stop(); });

  let r = await fetch(api + '/api/health');
  assert.strictEqual(r.status, 503, 'unhealthy before first collection');

  r = await fetch(api + '/api/refresh', { method: 'POST' });
  assert.strictEqual(r.status, 401);
  r = await fetch(api + '/api/refresh', { method: 'POST', headers: { Authorization: 'Bearer secret-token' } });
  assert.strictEqual(r.status, 200);

  const j = await (await fetch(api + '/api/threats')).json();
  const by = t => j.items.filter(x => x.type === t);
  assert.strictEqual(by('ransomware').length, 3);
  assert.ok(!JSON.stringify(j).includes('acme-hospital'), 'victim names never stored or served');
  assert.strictEqual(by('ransomware')[0].title, 'Healthcare · United States');
  assert.strictEqual(by('breach').length, 1, 'spam lists dropped');
  assert.strictEqual(by('kev').length, 1, 'KEV older than 90 days filtered by default window');
  assert.strictEqual(by('attack').find(x => x.title.includes('Port')).url, '', 'non-http urls stripped');
  assert.ok(Object.values(j.status).every(s => s.live), 'all sources live');
  assert.ok(j.items.every((x, i, a) => !i || a[i - 1].d >= x.d), 'sorted newest first');

  const all = await (await fetch(api + '/api/threats?days=3650&type=kev')).json();
  assert.strictEqual(all.items.length, 1, 'KEV older than retention (365 d) pruned from store');
  const lim = await (await fetch(api + '/api/threats?limit=2')).json();
  assert.strictEqual(lim.items.length, 2);
  const q = await (await fetch(api + '/api/threats?q=council')).json();
  assert.strictEqual(q.items.length, 1);

  const s = await (await fetch(api + '/api/stats')).json();
  assert.strictEqual(s.stats.ransomware24h, 2);
  assert.strictEqual(s.stats.accounts30d, 1200000);
  assert.strictEqual(s.stats.kevRansomware30d, 1);

  // Upstream failure keeps last good data
  setFail(['/victims']);
  await collector.refresh('ransomware');
  const j2 = await (await fetch(api + '/api/threats?type=ransomware')).json();
  assert.strictEqual(j2.items.length, 3);
  assert.match(j2.status.ransomware.lastError, /HTTP 500/);

  // Persistence
  const saved = JSON.parse(fs.readFileSync(process.env.TMP_DATA_FILE, 'utf8'));
  assert.ok(saved.items.length >= 7);

  // ETag / 304, gzip, CORS
  r = await fetch(api + '/api/threats');
  const et = r.headers.get('etag');
  assert.strictEqual(r.headers.get('access-control-allow-origin'), '*');
  r = await fetch(api + '/api/threats', { headers: { 'If-None-Match': et } });
  assert.strictEqual(r.status, 304);

  // Geolocation: query override, IP database, CDN header, aliases, unknown
  const g = async (qs, headers) => (await fetch(api + '/api/geo' + qs, { headers })).json();
  let geo = await g('?ip=49.44.1.1');
  assert.strictEqual(geo.country, 'IN'); assert.strictEqual(geo.source, 'ip-database'); assert.strictEqual(geo.regulators.n, 'India');
  assert.ok(geo.attribution.includes('DB-IP'));
  geo = await g('?ip=41.203.70.1'); assert.strictEqual(geo.key, 'NG');
  geo = await g('?ip=196.200.1.1'); assert.strictEqual(geo.regulators.n, 'Kenya');
  geo = await g('?ip=2a00:1450:4001::1'); assert.strictEqual(geo.key, 'IE'); assert.match(geo.regulators.r[0][2], /72 hours/);
  geo = await g('?ip=66.50.1.1'); assert.strictEqual(geo.country, 'PR'); assert.strictEqual(geo.key, 'US'); assert.strictEqual(geo.via, 'US');
  geo = await g('', { 'X-Forwarded-For': '81.2.69.142' }); assert.strictEqual(geo.key, 'GB');
  geo = await g('', { 'CF-IPCountry': 'BR' }); assert.strictEqual(geo.key, 'BR'); assert.strictEqual(geo.source, 'cdn:cf-ipcountry');
  geo = await g('?ip=10.0.0.1'); assert.strictEqual(geo.country, null); assert.strictEqual(geo.key, 'ZZ');
  geo = await g('?country=gl'); assert.strictEqual(geo.key, 'DK', 'Greenland follows Denmark, not Global');

  // Regulator catalogue covers every country
  const regs = await (await fetch(api + '/api/regulators')).json();
  assert.ok(regs.countries.length >= 210);
  const dn = new Intl.DisplayNames(['en'], { type: 'region' });
  for (const c of ['FR', 'DE', 'JP', 'ZA', 'MX', 'NZ', 'EG', 'VN', 'TT', 'FJ']) {
    const e = await (await fetch(api + '/api/regulators/' + c)).json();
    assert.strictEqual(e.key, c, c); assert.ok(e.r.length >= 3, c); assert.ok(e.n.length, dn.of(c));
  }

  // Static site + traversal guard
  r = await fetch(api + '/');
  assert.strictEqual(r.status, 200);
  r = await fetch(api + '/..%2fpackage.json');
  assert.ok([403, 404].includes(r.status));
});
