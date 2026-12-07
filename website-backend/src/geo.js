'use strict';
// Country-level IP geolocation with no external service calls at request time.
//
// Order of evidence for a request:
//   1. A country header set by your CDN / proxy (Cloudflare, CloudFront, Vercel, Fastly, Azure, App Engine, nginx GeoIP).
//   2. A local IP-to-country database (DB-IP "IP to Country Lite", CC BY 4.0), downloaded
//      on first start and refreshed monthly. Any CSV of "start_ip,end_ip,CC" rows works.
//   3. Nothing: the website then falls back to the browser's time zone.

const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const net = require('net');

const CDN_HEADERS = ['cf-ipcountry', 'cloudfront-viewer-country', 'x-vercel-ip-country', 'fastly-geo-country', 'x-appengine-country',
  'x-azure-clientip-country', 'x-country-code', 'x-geo-country', 'x-geoip-country'];

function ipv4ToInt(ip) {
  const p = ip.split('.');
  if (p.length !== 4) return null;
  let n = 0;
  for (const s of p) { const v = +s; if (!/^\d{1,3}$/.test(s) || v > 255) return null; n = n * 256 + v; }
  return n >>> 0;
}

// Top 64 bits of an IPv6 address as BigInt (country data is never finer than /64).
function ipv6Hi64(ip) {
  if (!net.isIPv6(ip)) return null;
  let s = ip.split('%')[0];
  if (s.includes('.')) {   // embedded IPv4 tail
    const i = s.lastIndexOf(':'); const v4 = ipv4ToInt(s.slice(i + 1)); if (v4 == null) return null;
    s = s.slice(0, i + 1) + ((v4 >>> 16).toString(16)) + ':' + ((v4 & 0xffff).toString(16));
  }
  let [head, tail] = s.split('::');
  const h = head ? head.split(':') : [];
  const t = tail !== undefined ? (tail ? tail.split(':') : []) : [];
  const groups = tail !== undefined ? [...h, ...Array(8 - h.length - t.length).fill('0'), ...t] : h;
  if (groups.length !== 8) return null;
  let v = 0n;
  for (let i = 0; i < 4; i++) v = (v << 16n) | BigInt(parseInt(groups[i] || '0', 16));
  return v;
}

const isPrivate4 = n => (n >>> 24) === 10 || (n >>> 24) === 127 || (n >>> 20) === 0xac1 || (n >>> 16) === 0xc0a8 || (n >>> 16) === 0xa9fe || (n >>> 22) === 0x191 || n === 0;

class GeoDB {
  constructor() { this.v4s = null; this.ready = false; this.rows = 0; this.loadedAt = null; this.file = null; }

  load(file) {
    let buf = fs.readFileSync(file);
    if (buf[0] === 0x1f && buf[1] === 0x8b) buf = zlib.gunzipSync(buf);
    const text = buf.toString('utf8');
    const codes = []; const codeIdx = new Map();
    const ci = c => { let i = codeIdx.get(c); if (i === undefined) { i = codes.length; codes.push(c); codeIdx.set(c, i); } return i; };
    const v4 = []; const v6 = [];
    let start = 0;
    while (start < text.length) {
      let end = text.indexOf('\n', start); if (end < 0) end = text.length;
      const line = text.slice(start, end).trim(); start = end + 1;
      if (!line || line[0] === '#') continue;
      const [a, b, c] = line.split(',').map(s => s.replace(/"/g, '').trim());
      const cc = (c || '').toUpperCase();
      if (!/^[A-Z]{2}$/.test(cc) || cc === 'ZZ') continue;
      if (/^\d+$/.test(a) && /^\d+$/.test(b)) {               // numeric format
        const x = BigInt(a), y = BigInt(b);
        if (y <= 0xffffffffn) v4.push([Number(x), Number(y), ci(cc)]); else v6.push([x >> 64n, y >> 64n, ci(cc)]);
      } else if (a.includes(':')) {
        const x = ipv6Hi64(a), y = ipv6Hi64(b); if (x != null && y != null) v6.push([x, y, ci(cc)]);
      } else {
        const x = ipv4ToInt(a), y = ipv4ToInt(b); if (x != null && y != null) v4.push([x, y, ci(cc)]);
      }
    }
    v4.sort((p, q) => p[0] - q[0]);
    v6.sort((p, q) => (p[0] < q[0] ? -1 : p[0] > q[0] ? 1 : 0));
    this.v4s = Uint32Array.from(v4, r => r[0]); this.v4e = Uint32Array.from(v4, r => r[1]); this.v4c = Uint16Array.from(v4, r => r[2]);
    this.v6s = BigUint64Array.from(v6, r => r[0]); this.v6e = BigUint64Array.from(v6, r => r[1]); this.v6c = Uint16Array.from(v6, r => r[2]);
    this.codes = codes; this.rows = v4.length + v6.length; this.ready = this.rows > 0;
    this.loadedAt = new Date().toISOString(); this.file = file;
    return this.rows;
  }

  _find(starts, ends, cs, x) {
    let lo = 0, hi = starts.length - 1, best = -1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (starts[mid] <= x) { best = mid; lo = mid + 1; } else hi = mid - 1; }
    return best >= 0 && x <= ends[best] ? this.codes[cs[best]] : null;
  }

  lookup(ip) {
    if (!this.ready || !ip) return null;
    ip = String(ip).trim().replace(/^\[|\]$/g, '');
    const m = ip.match(/^::ffff:(\d+\.\d+\.\d+\.\d+)$/i); if (m) ip = m[1];
    if (net.isIPv4(ip)) { const n = ipv4ToInt(ip); return isPrivate4(n) ? null : this._find(this.v4s, this.v4e, this.v4c, n); }
    const h = ipv6Hi64(ip); return h == null ? null : this._find(this.v6s, this.v6e, this.v6c, h);
  }
}

// --- download / refresh of the DB-IP Lite file ---
async function downloadDbip(dest, log = console) {
  const months = [0, 1, 2].map(k => { const d = new Date(); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() - k); return d.toISOString().slice(0, 7); });
  const custom = process.env.TMP_GEO_DB_URL;
  const urls = custom ? [custom] : months.map(m => `https://download.db-ip.com/free/dbip-country-lite-${m}.csv.gz`);
  let lastErr;
  for (const u of urls) {
    try {
      const r = await fetch(u, { headers: { 'User-Agent': process.env.TMP_USER_AGENT || 'TestMyPlan-ThreatFeed/1.0' } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const buf = Buffer.from(await r.arrayBuffer());
      if (buf.length < 100000) throw new Error('file too small');
      fs.mkdirSync(path.dirname(dest), { recursive: true });
      fs.writeFileSync(dest + '.tmp', buf); fs.renameSync(dest + '.tmp', dest);
      log.info(`[geo] downloaded ${u} (${(buf.length / 1e6).toFixed(1)} MB)`);
      return dest;
    } catch (e) { lastErr = e; log.warn(`[geo] ${u}: ${e.message}${e.cause && e.cause.code ? ' (' + e.cause.code + ')' : ''}`); }
  }
  throw lastErr;
}

function countryFromHeaders(headers) {
  for (const h of CDN_HEADERS) {
    const v = String(headers[h] || '').trim().toUpperCase();
    if (/^[A-Z]{2}$/.test(v) && !['XX', 'T1', 'ZZ', 'A1', 'A2', 'O1', 'EU', 'AP'].includes(v)) return { country: v, source: 'cdn:' + h };
  }
  return null;
}

module.exports = { GeoDB, downloadDbip, countryFromHeaders, ipv4ToInt, ipv6Hi64 };
