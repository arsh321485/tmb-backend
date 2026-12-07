'use strict';
// TestMyPlan live threats backend: collector + JSON API + static website host.
// Zero dependencies; needs Node 18+ (built-in fetch).

const http = require('http');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const crypto = require('crypto');
const { Collector } = require('./collector');
const { SOURCES } = require('./sources');
const { GeoDB, downloadDbip, countryFromHeaders } = require('./geo');
const REGS = require('./regulators.json');

const ROOT = path.resolve(__dirname, '..');
const PORT = +(process.env.PORT || 8787);
const HOST = process.env.HOST || '0.0.0.0';
const DATA_FILE = process.env.TMP_DATA_FILE || path.join(ROOT, 'data', 'threats.json');
const PUBLIC_DIR = process.env.TMP_PUBLIC_DIR || path.join(ROOT, 'public');
const ORIGINS = (process.env.TMP_ALLOWED_ORIGINS || '*').split(',').map(s => s.trim()).filter(Boolean);
const ADMIN_TOKEN = process.env.TMP_ADMIN_TOKEN || '';
const DEFAULT_DAYS = +(process.env.TMP_DEFAULT_DAYS || 90);
const MAX_LIMIT = 2000;
const RATE_PER_MIN = +(process.env.TMP_RATE_PER_MIN || 120);
const TRUST_PROXY = process.env.TMP_TRUST_PROXY !== '0';
const GEO_FILE = process.env.TMP_GEO_DB_FILE || path.join(ROOT, 'data', 'geo', 'dbip-country-lite.csv.gz');
const GEO_DOWNLOAD = process.env.TMP_GEO_DOWNLOAD !== '0';

const log = {
  info: (...a) => console.log(new Date().toISOString(), ...a),
  warn: (...a) => console.warn(new Date().toISOString(), ...a)
};

const collector = new Collector({ dataFile: DATA_FILE, log });

// ---------- geolocation + regulators ----------
const geo = new GeoDB();
function loadGeo() {
  try { const n = geo.load(GEO_FILE); log.info(`[geo] loaded ${n} ranges from ${GEO_FILE}`); return true; }
  catch (e) { if (e.code !== 'ENOENT') log.warn('[geo] load failed:', e.message); return false; }
}
async function refreshGeo(force) {
  let age = Infinity;
  try { age = Date.now() - fs.statSync(GEO_FILE).mtimeMs; } catch (e) { /* missing */ }
  if (!force && age < 32 * 864e5) return;
  if (!GEO_DOWNLOAD || process.env.TMP_GEO_DB_FILE) return;
  try { await downloadDbip(GEO_FILE, log); loadGeo(); } catch (e) { log.warn('[geo] download failed; using CDN headers / browser time zone only'); }
}
loadGeo();

function regulatorsFor(code) {
  code = String(code || '').toUpperCase();
  const via = REGS.alias[code];
  const key = REGS.countries[code] ? code : (via && REGS.countries[via] ? via : REGS.global);
  return { key, via: via && key === via ? via : null, entry: REGS.countries[key] };
}
let regionNames; try { regionNames = new Intl.DisplayNames(['en'], { type: 'region' }); } catch (e) { /* no ICU */ }
const nameOf = c => { const e = REGS.countries[c]; if (e && !e.region) return e.n; try { return regionNames ? regionNames.of(c) : c; } catch (e2) { return c; } };

function clientIp(req) {
  if (TRUST_PROXY) { const f = (req.headers['x-forwarded-for'] || '').split(',')[0].trim(); if (f) return f; if (req.headers['x-real-ip']) return String(req.headers['x-real-ip']).trim(); }
  return req.socket.remoteAddress;
}

function geoPayload(req, params) {
  let country = null, source = 'none';
  const forced = (params.get('country') || '').toUpperCase();
  const ip = params.get('ip') || clientIp(req);
  if (/^[A-Z]{2}$/.test(forced)) { country = forced; source = 'query'; }
  else {
    const h = TRUST_PROXY && !params.get('ip') ? countryFromHeaders(req.headers) : null;
    if (h) { country = h.country; source = h.source; }
    else { const c = geo.lookup(ip); if (c) { country = c; source = 'ip-database'; } }
  }
  const r = regulatorsFor(country);
  return {
    country, name: country ? nameOf(country) : null, source,
    key: r.key, via: r.via, regulators: r.entry,
    attribution: source === 'ip-database' ? 'IP geolocation by DB-IP (https://db-ip.com), CC BY 4.0' : undefined
  };
}

// --- tiny per-IP rate limiter (fixed 1-minute window) ---
const hits = new Map();
setInterval(() => hits.clear(), 6e4).unref();
function limited(ip) { const n = (hits.get(ip) || 0) + 1; hits.set(ip, n); return n > RATE_PER_MIN; }

function cors(req, res) {
  const o = req.headers.origin;
  if (ORIGINS.includes('*')) res.setHeader('Access-Control-Allow-Origin', '*');
  else if (o && ORIGINS.includes(o)) { res.setHeader('Access-Control-Allow-Origin', o); res.setHeader('Vary', 'Origin'); }
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');
}

function send(req, res, code, body, type = 'application/json; charset=utf-8', extra = {}) {
  let buf = Buffer.isBuffer(body) ? body : Buffer.from(typeof body === 'string' ? body : JSON.stringify(body));
  const etag = '"' + crypto.createHash('sha1').update(buf).digest('base64url').slice(0, 20) + '"';
  const headers = { 'Content-Type': type, ETag: etag, 'X-Content-Type-Options': 'nosniff', ...extra };
  if (req.headers['if-none-match'] === etag) { res.writeHead(304, headers); return res.end(); }
  if (buf.length > 1024 && /\bgzip\b/.test(req.headers['accept-encoding'] || '') && /json|html|javascript|css|svg|text/.test(type)) {
    buf = zlib.gzipSync(buf); headers['Content-Encoding'] = 'gzip'; headers.Vary = (headers.Vary ? headers.Vary + ', ' : '') + 'Accept-Encoding';
  }
  headers['Content-Length'] = buf.length;
  res.writeHead(code, headers);
  res.end(req.method === 'HEAD' ? undefined : buf);
}

const int = (v, d, max) => { const n = parseInt(v, 10); return isNaN(n) || n < 0 ? d : Math.min(n, max); };

function threatsPayload(params) {
  const types = params.get('type') || '';
  const valid = types.split(',').filter(t => SOURCES[t]).join(',');
  const items = collector.query({
    type: valid || undefined,
    days: int(params.get('days'), DEFAULT_DAYS, 3650),
    limit: int(params.get('limit'), 0, MAX_LIMIT),
    q: (params.get('q') || '').slice(0, 100) || undefined,
    since: params.get('since') || undefined
  }).map(({ firstSeen, ...x }) => x);
  return { generatedAt: collector.updatedAt, count: items.length, status: collector.sourceStatus(), items };
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.json': 'application/json', '.woff2': 'font/woff2', '.txt': 'text/plain' };

function serveStatic(req, res, pathname) {
  let rel = decodeURIComponent(pathname);
  if (rel.endsWith('/')) rel += 'index.html';
  const file = path.resolve(PUBLIC_DIR, '.' + rel);
  if (!file.startsWith(PUBLIC_DIR + path.sep) && file !== PUBLIC_DIR) return send(req, res, 403, { error: 'forbidden' });
  fs.readFile(file, (err, buf) => {
    if (err) return send(req, res, 404, { error: 'not found' });
    send(req, res, 200, buf, MIME[path.extname(file).toLowerCase()] || 'application/octet-stream', { 'Cache-Control': 'public, max-age=300' });
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  const p = url.pathname.replace(/\/+$/, '') || '/';
  const ip = clientIp(req);
  cors(req, res);
  if (req.method === 'OPTIONS') { res.writeHead(204); return res.end(); }

  if (p.startsWith('/api/')) {
    if (limited(ip)) return send(req, res, 429, { error: 'rate limited' }, undefined, { 'Retry-After': '60' });
    const api = { 'Cache-Control': 'public, max-age=60' };
    try {
      if (p === '/api/threats' && /GET|HEAD/.test(req.method)) return send(req, res, 200, threatsPayload(url.searchParams), undefined, api);
      if (p === '/api/stats' && /GET|HEAD/.test(req.method)) return send(req, res, 200, { generatedAt: collector.updatedAt, stats: collector.stats(), status: collector.sourceStatus() }, undefined, api);
      if (p === '/api/sources' && /GET|HEAD/.test(req.method)) return send(req, res, 200, collector.sourceStatus(), undefined, api);
      if (p === '/api/geo' && /GET|HEAD/.test(req.method)) return send(req, res, 200, geoPayload(req, url.searchParams), undefined, { 'Cache-Control': 'private, no-store' });
      if (p === '/api/regulators' && /GET|HEAD/.test(req.method)) {
        const list = Object.entries(REGS.countries).map(([code, e]) => ({ code, name: e.n, region: !!e.region })).sort((a, b) => a.name.localeCompare(b.name));
        return send(req, res, 200, { version: REGS.version, modules: REGS.modules, iso: REGS.iso, global: REGS.global, countries: list, alias: REGS.alias }, undefined, { 'Cache-Control': 'public, max-age=3600' });
      }
      const rm = p.match(/^\/api\/regulators\/([A-Za-z]{2})$/);
      if (rm && /GET|HEAD/.test(req.method)) { const r = regulatorsFor(rm[1]); return send(req, res, 200, { code: rm[1].toUpperCase(), key: r.key, via: r.via, iso: REGS.iso, modules: REGS.modules, ...r.entry }, undefined, { 'Cache-Control': 'public, max-age=3600' }); }
      if (p === '/api/health') {
        const st = collector.sourceStatus();
        const live = Object.values(st).filter(s => s.live).length;
        return send(req, res, live ? 200 : 503, { ok: live > 0, liveSources: live, totalSources: Object.keys(st).length, items: collector.items.size, geo: { ready: geo.ready, ranges: geo.rows, loadedAt: geo.loadedAt }, uptimeSec: Math.round(process.uptime()) }, undefined, { 'Cache-Control': 'no-store' });
      }
      if (p === '/api/refresh' && req.method === 'POST') {
        const auth = req.headers.authorization || '';
        if (!ADMIN_TOKEN || auth.length !== ADMIN_TOKEN.length + 7 ||
          !crypto.timingSafeEqual(Buffer.from(auth), Buffer.from('Bearer ' + ADMIN_TOKEN))) return send(req, res, 401, { error: 'unauthorized' });
        const only = url.searchParams.get('source');
        const keys = only ? [only].filter(k => SOURCES[k]) : Object.keys(SOURCES);
        await Promise.all(keys.map(k => collector.refresh(k)));
        return send(req, res, 200, { refreshed: keys, status: collector.sourceStatus() }, undefined, { 'Cache-Control': 'no-store' });
      }
      return send(req, res, 404, { error: 'unknown endpoint' });
    } catch (e) {
      log.warn('[api] error', e);
      return send(req, res, 500, { error: 'internal error' });
    }
  }
  if (!/GET|HEAD/.test(req.method)) return send(req, res, 405, { error: 'method not allowed' });
  serveStatic(req, res, p === '/' ? '/index.html' : url.pathname);
});

if (require.main === module) {
  server.listen(PORT, HOST, () => {
    log.info(`TestMyPlan threats backend on http://${HOST}:${PORT}  (data: ${DATA_FILE})`);
    collector.start();
    refreshGeo(false);
    setInterval(() => refreshGeo(false), 864e5).unref();
  });
  const stop = () => { log.info('shutting down'); collector.stop(); server.close(() => process.exit(0)); setTimeout(() => process.exit(0), 3000).unref(); };
  process.on('SIGTERM', stop);
  process.on('SIGINT', stop);
}

module.exports = { server, collector, geo };
