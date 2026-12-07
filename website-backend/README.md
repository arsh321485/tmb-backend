# TestMyPlan backend: live threats + country detection

> **Superseded, not deployed.** Sir's call: one backend, not two separate
> Render services. This Node version's logic now lives inside the main
> Django backend as the `livethreats` app (`../livethreats/`), reachable
> at the same `tmb-backend.onrender.com` URL under `/api/threats`,
> `/api/geo`, `/api/regulators`, etc. Kept here only as a reference for
> the regulator dataset's build tooling (`tools/build-regulators.js`)
> and `regulators/countries.js`'s source-of-truth entries -- don't run
> or deploy this folder's `src/server.js`.

1. **Live threats**: collects threat intelligence on a schedule, stores it, and serves it to the website's **Live threats** page and the "Live threats" ticker on every page.
2. **Country detection and regulators**: identifies a visitor's country from their IP address and returns the regulators and mandates for that country, which the **Regulatory requirements** pop-up shows. The dataset covers 212 countries and regions plus 41 territories mapped to the country whose rules they follow.

No dependencies. Node 18 or newer.

## What it collects

| Feed on the site | Upstream source | Polled every | Kept for |
|---|---|---|---|
| Ransomware | ransomware.live `/v2/recentvictims` | 10 min | 60 days |
| Cyberattack | ransomware.live `/v2/recentcyberattacks` (press reports) | 15 min | 90 days |
| Data breach | Have I Been Pwned `/api/v3/breaches` (spam and fabricated lists dropped) | 3 h | 365 days |
| Exploited vuln | CISA KEV catalog (cisa.gov, GitHub mirror as fallback) | 1 h | 365 days |

Records are deduplicated, persisted to `data/threats.json` (atomic writes), and survive restarts. Ransomware victim names are never stored or served; only sector, country and group are kept, matching the site's "name withheld" wording. A failing source keeps serving its last good data, retries after 1, 2, 4… minutes, and is shown as not live once its data is older than three polling intervals.

## Run it

```bash
cp .env.example .env      # optional, edit as needed
npm start                 # http://localhost:8787
npm test                  # end-to-end test against local fixture feeds
```

Or with Docker:

```bash
docker compose up -d --build
```

`public/index.html` is the TestMyPlan website, already wired to the API, so the backend also hosts the site: open `http://localhost:8787/`.

## API

| Endpoint | What it returns |
|---|---|
| `GET /api/threats` | `{ generatedAt, count, status, items[] }`, newest first. Query: `type=ransomware,kev`, `days=90`, `limit=100`, `q=healthcare`, `since=<ISO time>` (only items first seen after it) |
| `GET /api/stats` | KPI counts the page shows (ransomware in 24 h, attacks in 7 d, breached accounts in 30 d, KEVs in 30 d…) |
| `GET /api/sources` | Health of each source: live, count, lastSuccess, lastError |
| `GET /api/health` | 200 when at least one source is live, else 503 (for load balancers / uptime checks) |
| `GET /api/geo` | Visitor's country and its regulators: `{ country, name, source, key, via, regulators: { n, r[] } }`. `source` is `cdn:<header>`, `ip-database`, `query` or `none`. Testing: `?ip=8.8.8.8` or `?country=KE` |
| `GET /api/regulators` | Country list for the pop-up's dropdown, module names, and the territory aliases |
| `GET /api/regulators/KE` | Regulator rows for one country (territories resolve to their parent, unknown codes to Global) |
| `POST /api/refresh?source=kev` | Force a refresh now. Needs `Authorization: Bearer $TMP_ADMIN_TOKEN` |

Item shape: `{ id, type, title, meta, d, url?, c?, s?, n?, rw? }` where `d` is an ISO date, `c` an ISO country code, `s` the sector, `n` breached accounts, `rw` "used in ransomware".

Responses are gzipped, carry ETags (304 on repeat), `Cache-Control: max-age=60`, CORS (`TMP_ALLOWED_ORIGINS`), and are rate-limited per IP.

## Country detection

For each `/api/geo` request the backend uses, in order:

1. a country header from your CDN or proxy (Cloudflare `CF-IPCountry`, CloudFront, Vercel, Fastly, App Engine, Azure, or a generic `X-Country-Code`),
2. a local IP-to-country database, so no visitor IP is ever sent to a third party. On first start the server downloads DB-IP's free "IP to Country Lite" file (about 4 MB, CC BY 4.0, IPv4 and IPv6) into `data/geo/` and refreshes it monthly. The pop-up shows the "Location by DB-IP" credit that the licence requires. To use another file, set `TMP_GEO_DB_FILE` to any CSV of `start_ip,end_ip,country` rows (gzipped is fine),
3. otherwise it returns `country: null`, and the pop-up falls back to the browser's time zone, which now maps every IANA zone to its country.

Behind a reverse proxy keep `TMP_TRUST_PROXY=1` (default) so `X-Forwarded-For` and CDN headers are used. Set it to `0` if the server faces the internet directly.

## Regulator dataset

`regulators/countries.js` holds one entry per country: the data protection authority and breach rule, the national cyber agency or CERT and its incident reporting law, and the central bank or financial supervisor's resilience rules. EU/EEA states list their own DPA, NIS2 authority and DORA supervisor. Where a country has no data protection law in force, the entry says so and still names the responsible body. The original hand-written entries (India, Singapore, UAE, Saudi Arabia, UK, US, Australia, Canada, Malaysia, Indonesia, Hong Kong, Philippines, EU, Global) are kept unchanged in `regulators/original-popup.json`.

Deadlines are given only where a law sets a clear one. Laws change: review the file yearly, then run:

```bash
node tools/build-regulators.js     # rebuild src/regulators.json and check every ISO country is covered
node tools/patch.js "/path/to/TestMyPlan Website.html" public/index.html   # re-embed it in the site
```

The pop-up embeds the full dataset so it works even without the backend, and takes the backend's copy when it can reach it.

## How the website uses it

The feed library inside each page now calls `<api>/api/threats?days=90` first. For each feed:

1. If the backend has data for it, that data is shown and marked live.
2. If the backend is reachable but has nothing for that feed yet, the page shows its built-in sample rows (marked SAMPLE).
3. If the backend can't be reached at all, the page falls back to its old behaviour (direct browser fetch, then samples).

Where `<api>` comes from, in order:

- `window.TMP_API_BASE`, set near the top of `public/index.html` (empty by default),
- a `<meta name="tmp-api" content="https://…">` tag,
- otherwise the site's own origin (so hosting site and backend together needs no config),
- or `http://localhost:8787` when the HTML is opened straight from disk.

If the site is hosted somewhere else (Netlify, S3, WordPress…), set `window.TMP_API_BASE = "https://threats.yourdomain.com"` in `index.html` and add the site's origin to `TMP_ALLOWED_ORIGINS`.

## Re-applying the website patch

If the site is re-exported from the design tool, re-run the patch against the new export:

```bash
node tools/patch.js "/path/to/TestMyPlan Website.html" public/index.html
```

It swaps the feed library in every page, swaps the regulatory pop-up (Landing, How It Works, Live Threats pages) for the version with geolocation and the full dataset, and adds the `TMP_API_BASE` hook. It fails loudly if the feed library has changed upstream.

## Production notes

- Put it behind HTTPS (Caddy, nginx, a cloud load balancer). Set `X-Forwarded-For` so rate limiting sees real client IPs.
- Mount `data/` on a persistent volume.
- Have I Been Pwned's breach list is free and needs only a User-Agent. ransomware.live's v2 API is free and keyless but rate-limited; a free Pro key (`RANSOMWARE_LIVE_API_KEY`) is supported. Check each source's terms before commercial use.
