'use strict';
// Local stand-in for the upstream feeds, used by the tests.
const http = require('http');
const iso = h => new Date(Date.now() - h * 36e5).toISOString().replace('T', ' ').slice(0, 19);
const day = d => new Date(Date.now() - d * 864e5).toISOString().slice(0, 10);
const routes = {
  '/victims': () => [
    { victim: 'acme-hospital.com', group: 'akira', activity: 'Healthcare', country: 'US', discovered: iso(1) },
    { victim: 'widgets-gmbh.de', group: 'qilin', activity: 'Manufacturing', country: 'DE', discovered: iso(5) },
    { victim: 'unknown.example', group: 'play', activity: 'Not Found', country: 'GB', discovered: iso(30) }
  ],
  '/attacks': () => [
    { title: 'City council systems offline after cyberattack', url: 'https://news.example.com/a1', country: 'GB', date: iso(3) },
    { title: '<script>alert(1)</script> Port hit', url: 'javascript:alert(1)', country: 'NL', date: iso(10) }
  ],
  '/breaches': () => [
    { Name: 'ShopCo', Title: 'ShopCo', AddedDate: new Date(Date.now() - 2 * 864e5).toISOString(), PwnCount: 1200000, DataClasses: ['Email addresses', 'Passwords'], IsSpamList: false },
    { Name: 'Spammy', Title: 'Spammy', AddedDate: new Date().toISOString(), PwnCount: 5, DataClasses: [], IsSpamList: true }
  ],
  '/kev': () => ({ vulnerabilities: [
    { cveID: 'CVE-2026-0001', vendorProject: 'Acme', product: 'VPN', vulnerabilityName: 'Acme VPN Auth Bypass', dateAdded: day(1), knownRansomwareCampaignUse: 'Known' },
    { cveID: 'CVE-2020-0001', vendorProject: 'Old', product: 'Thing', vulnerabilityName: 'Old bug', dateAdded: '2020-01-01', knownRansomwareCampaignUse: 'Unknown' }
  ] })
};
let fail = new Set();
const srv = http.createServer((req, res) => {
  const k = req.url.split('?')[0];
  if (fail.has(k)) { res.writeHead(500); return res.end('boom'); }
  if (!routes[k]) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(routes[k]()));
});
module.exports = { srv, setFail: s => { fail = new Set(s); } };
