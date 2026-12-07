'use strict';
// Threat sources. Each source fetches its upstream feed and normalises every
// record into the shape the website's feed library (TMPFeed) already renders:
//   { id, type, title, meta, d (ISO date), url?, c (ISO country)?, s (sector)?, n (accounts)?, rw (bool)? }
// Ransomware victim names are deliberately never stored: the site shows
// "name withheld", so the backend keeps only sector, country and group.

const crypto = require('crypto');

const UA = process.env.TMP_USER_AGENT || 'TestMyPlan-ThreatFeed/1.0 (+https://testmyplan.com)';

const cap = s => (s ? String(s).replace(/[_-]+/g, ' ').replace(/\b\w/g, c => c.toUpperCase()).trim() : '');
const hash = s => crypto.createHash('sha1').update(String(s)).digest('hex').slice(0, 16);
const clip = (s, n) => { s = String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
const safeUrl = u => { try { const x = new URL(u); return /^https?:$/.test(x.protocol) ? x.href : ''; } catch (e) { return ''; } };

let regionNames;
try { regionNames = new Intl.DisplayNames(['en'], { type: 'region' }); } catch (e) { /* no ICU */ }
const countryName = c => { if (!c) return ''; try { return regionNames ? regionNames.of(String(c).toUpperCase()) : c; } catch (e) { return c; } };
const iso2 = c => { c = String(c || '').trim().toUpperCase(); return /^[A-Z]{2}$/.test(c) ? c : ''; };

// Upstream feeds use several date formats; return ISO string or null.
function parseDate(s) {
  if (!s) return null;
  let t = String(s).trim();
  if (/^\d{4}-\d\d-\d\d$/.test(t)) t += 'T12:00:00Z';
  else {
    if (/^\d{4}-\d\d-\d\d \d/.test(t)) t = t.replace(' ', 'T');
    if (t.includes('T') && !/[zZ]|[+-]\d\d:?\d\d$/.test(t)) t += 'Z';
  }
  const d = new Date(t);
  if (isNaN(d)) return null;
  // Clamp obviously future-dated records (bad upstream clocks) to now.
  return new Date(Math.min(d.getTime(), Date.now())).toISOString();
}

async function getJSON(url, { timeoutMs = 20000, headers = {} } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetch(url, { signal: ctl.signal, headers: { 'User-Agent': UA, Accept: 'application/json', ...headers } });
    if (!r.ok) { const e = new Error(`HTTP ${r.status} from ${new URL(url).host}`); e.status = r.status; throw e; }
    return await r.json();
  } finally { clearTimeout(timer); }
}

const env = (k, d) => process.env[k] || d;

const SOURCES = {
  ransomware: {
    name: 'ransomware.live',
    href: 'https://www.ransomware.live',
    intervalMin: +env('TMP_RANSOMWARE_EVERY_MIN', 10),
    retainDays: 60,
    async fetch() {
      const key = process.env.RANSOMWARE_LIVE_API_KEY;
      const j = await getJSON(env('TMP_RANSOMWARE_URL', 'https://api.ransomware.live/v2/recentvictims'),
        key ? { headers: { 'X-API-KEY': key } } : {});
      const a = Array.isArray(j) ? j : (j.victims || j.data || []);
      return a.map(v => {
        const s = cap(v.activity || v.sector || '');
        const c = iso2(v.country);
        const group = cap(v.group || v.group_name || '');
        const known = s && !/not found|unknown/i.test(s);
        return {
          id: 'rw-' + hash((v.group || v.group_name || '') + '|' + (v.victim || v.post_title || v.website || '') + '|' + (v.discovered || v.attackdate || '')),
          type: 'ransomware',
          title: (known ? s : 'Organisation') + (c ? ' · ' + countryName(c) : ''),
          meta: 'Ransomware claim' + (group ? ' by ' + group : '') + ' · name withheld',
          d: parseDate(v.discovered || v.published || v.attackdate),
          c, s
        };
      });
    }
  },

  attack: {
    name: 'ransomware.live press tracker',
    href: 'https://www.ransomware.live',
    intervalMin: +env('TMP_ATTACK_EVERY_MIN', 15),
    retainDays: 90,
    async fetch() {
      const key = process.env.RANSOMWARE_LIVE_API_KEY;
      const j = await getJSON(env('TMP_ATTACK_URL', 'https://api.ransomware.live/v2/recentcyberattacks'),
        key ? { headers: { 'X-API-KEY': key } } : {});
      const a = Array.isArray(j) ? j : (j.data || j.attacks || []);
      return a.map(v => {
        const c = iso2(v.country);
        const url = safeUrl(v.url || v.link);
        let host = '';
        try { host = new URL(url).hostname.replace(/^www\./, ''); } catch (e) { /* none */ }
        const title = clip(v.title || v.victim || '', 220);
        return {
          id: 'at-' + hash(url || title),
          type: 'attack',
          title: title || 'Reported cyberattack',
          meta: [countryName(c), host ? 'via ' + host : ''].filter(Boolean).join(' · ') || 'Press report',
          d: parseDate(v.date || v.added || v.published),
          url, c
        };
      });
    }
  },

  breach: {
    name: 'Have I Been Pwned',
    href: 'https://haveibeenpwned.com/PwnedWebsites',
    intervalMin: +env('TMP_BREACH_EVERY_MIN', 180),
    retainDays: 365,
    async fetch() {
      const a = await getJSON(env('TMP_BREACH_URL', 'https://haveibeenpwned.com/api/v3/breaches'));
      return a.filter(v => !v.IsSpamList && !v.IsFabricated && !v.IsRetired).map(v => ({
        id: 'br-' + hash(v.Name),
        type: 'breach',
        title: clip(v.Title, 160) + ' data breach',
        meta: (v.PwnCount || 0).toLocaleString('en-US') + ' accounts' +
          (v.DataClasses && v.DataClasses.length ? ' · ' + v.DataClasses.slice(0, 3).join(', ') : ''),
        d: parseDate(v.AddedDate),
        n: v.PwnCount || 0,
        url: 'https://haveibeenpwned.com/PwnedWebsites#' + encodeURIComponent(v.Name)
      }));
    }
  },

  kev: {
    name: 'CISA Known Exploited Vulnerabilities',
    href: 'https://www.cisa.gov/known-exploited-vulnerabilities-catalog',
    intervalMin: +env('TMP_KEV_EVERY_MIN', 60),
    retainDays: 365,
    async fetch() {
      const urls = [
        env('TMP_KEV_URL', 'https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json'),
        'https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json'
      ];
      let j, err;
      for (const u of urls) { try { j = await getJSON(u, { timeoutMs: 30000 }); break; } catch (e) { err = e; } }
      if (!j) throw err;
      return (j.vulnerabilities || []).map(v => ({
        id: 'kev-' + v.cveID,
        type: 'kev',
        title: v.cveID + ' · ' + v.vendorProject + ' ' + v.product,
        meta: v.vulnerabilityName + (v.knownRansomwareCampaignUse === 'Known' ? ' · used in ransomware' : ''),
        d: parseDate(v.dateAdded),
        url: 'https://nvd.nist.gov/vuln/detail/' + encodeURIComponent(v.cveID),
        rw: v.knownRansomwareCampaignUse === 'Known'
      }));
    }
  }
};

module.exports = { SOURCES, parseDate, countryName };
