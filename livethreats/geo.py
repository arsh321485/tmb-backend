"""
Country-level IP geolocation with no external service calls at request
time. Python port of website-backend/src/geo.js (the Node version of
this same backend).

Order of evidence for a request:
  1. A country header set by a CDN/proxy (Cloudflare, CloudFront, Vercel,
     Fastly, App Engine, Azure, or a generic X-Country-Code).
  2. A local IP-to-country database (DB-IP "IP to Country Lite", CC BY
     4.0), downloaded on first start and refreshed monthly.
  3. Nothing: the frontend then falls back to the browser's time zone.
"""

import bisect
import gzip
import ipaddress
import logging
import os
import time
from pathlib import Path

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

_CDN_HEADERS = [
    "HTTP_CF_IPCOUNTRY", "HTTP_CLOUDFRONT_VIEWER_COUNTRY", "HTTP_X_VERCEL_IP_COUNTRY",
    "HTTP_FASTLY_GEO_COUNTRY", "HTTP_X_APPENGINE_COUNTRY", "HTTP_X_AZURE_CLIENTIP_COUNTRY",
    "HTTP_X_COUNTRY_CODE", "HTTP_X_GEO_COUNTRY", "HTTP_X_GEOIP_COUNTRY",
]
_IGNORED_CODES = {"XX", "T1", "ZZ", "A1", "A2", "O1", "EU", "AP"}


def _geo_file() -> Path:
    configured = getattr(settings, "TMP_GEO_DB_FILE", "")
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / "data" / "geo" / "dbip-country-lite.csv.gz"


class _GeoDB:
    def __init__(self):
        self.ready = False
        self.rows = 0
        self.loaded_at = None
        self._starts: list[int] = []
        self._ends: list[int] = []
        self._codes: list[str] = []

    def load(self, file_path: Path) -> int:
        raw = file_path.read_bytes()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        text = raw.decode("utf-8", errors="ignore")
        rows: list[tuple[int, int, str]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip().strip('"') for p in line.split(",")]
            if len(parts) < 3:
                continue
            a, b, cc = parts[0], parts[1], parts[2].upper()
            if len(cc) != 2 or not cc.isalpha() or cc == "ZZ":
                continue
            try:
                start = int(ipaddress.ip_address(a))
                end = int(ipaddress.ip_address(b))
            except ValueError:
                continue
            rows.append((start, end, cc))
        rows.sort(key=lambda r: r[0])
        self._starts = [r[0] for r in rows]
        self._ends = [r[1] for r in rows]
        self._codes = [r[2] for r in rows]
        self.rows = len(rows)
        self.ready = self.rows > 0
        self.loaded_at = time.time()
        return self.rows

    def lookup(self, ip: str) -> str | None:
        if not self.ready or not ip:
            return None
        try:
            addr = ipaddress.ip_address(ip.split("%")[0])
        except ValueError:
            return None
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
            return None
        value = int(addr)
        idx = bisect.bisect_right(self._starts, value) - 1
        if idx >= 0 and value <= self._ends[idx]:
            return self._codes[idx]
        return None


_geo_db = _GeoDB()


def load_geo_db() -> bool:
    path = _geo_file()
    try:
        n = _geo_db.load(path)
        logger.info("[geo] loaded %d ranges from %s", n, path)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        logger.exception("[geo] load failed")
        return False


def _download_dbip(dest: Path) -> None:
    import datetime

    months = []
    today = datetime.date.today().replace(day=1)
    for k in range(3):
        year = today.year
        month = today.month - k
        while month <= 0:
            month += 12
            year -= 1
        months.append(f"{year:04d}-{month:02d}")
    custom = getattr(settings, "TMP_GEO_DB_URL", "")
    ua = getattr(settings, "LIVE_THREATS_USER_AGENT", "TestMyPlan-ThreatFeed/1.0")
    urls = [custom] if custom else [f"https://download.db-ip.com/free/dbip-country-lite-{m}.csv.gz" for m in months]
    last_error = None
    for url in urls:
        try:
            resp = requests.get(url, headers={"User-Agent": ua}, timeout=60)
            resp.raise_for_status()
            if len(resp.content) < 100_000:
                raise ValueError("file too small")
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            tmp.write_bytes(resp.content)
            tmp.replace(dest)
            logger.info("[geo] downloaded %s (%.1f MB)", url, len(resp.content) / 1e6)
            return
        except Exception as exc:  # noqa: BLE001 -- try the next mirror/month regardless of failure reason
            last_error = exc
            logger.warning("[geo] %s: %s", url, exc)
    raise last_error or RuntimeError("no DB-IP source reachable")


def refresh_geo_db_if_stale(force: bool = False) -> None:
    if getattr(settings, "TMP_GEO_DB_FILE", ""):
        return  # a custom file is in use -- never auto-downloaded over it
    if not getattr(settings, "TMP_GEO_DOWNLOAD", True):
        return
    path = _geo_file()
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        age = float("inf")
    if not force and age < 32 * 86400:
        return
    try:
        _download_dbip(path)
        load_geo_db()
    except Exception:
        logger.warning("[geo] download failed; using CDN headers / browser time zone only")


load_geo_db()


def country_from_headers(meta: dict) -> dict | None:
    for header in _CDN_HEADERS:
        value = str(meta.get(header, "")).strip().upper()
        if len(value) == 2 and value.isalpha() and value not in _IGNORED_CODES:
            return {"country": value, "source": "cdn:" + header}
    return None


def client_ip(request) -> str:
    if getattr(settings, "TMP_TRUST_PROXY", True):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real_ip = request.META.get("HTTP_X_REAL_IP", "")
        if real_ip:
            return real_ip.strip()
    return request.META.get("REMOTE_ADDR", "")


def geo_lookup(ip: str) -> str | None:
    return _geo_db.lookup(ip)


def geo_db_info() -> dict:
    return {"ready": _geo_db.ready, "ranges": _geo_db.rows, "loadedAt": _geo_db.loaded_at}
