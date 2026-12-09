"""
Threat sources: each fetches its upstream feed and normalises every
record into the same shape the website's feed library already renders:
  { id, type, title, meta, d (ISO date), url?, c (ISO country)?, s (sector)?,
    n (accounts)?, rw (bool)? }

Python port of website-backend/src/sources.js (the Node version of this
same backend) -- kept functionally identical so the frontend needs no
changes beyond pointing at this app's own /api/threats instead.
"""

import datetime
import hashlib
import re
import urllib.parse

import requests
from django.conf import settings

from .regulators import country_name

_UA = getattr(settings, "LIVE_THREATS_USER_AGENT", "TestMyPlan-ThreatFeed/1.0 (+https://testmyplan.com)")
_TIMEOUT = 25


def _cap(value: str) -> str:
    if not value:
        return ""
    return re.sub(r"\b\w", lambda m: m.group().upper(), re.sub(r"[_-]+", " ", str(value))).strip()


def _hash(value: str) -> str:
    return hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:16]


def _clip(value: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _safe_url(value: str) -> str:
    if not value:
        return ""
    if re.match(r"^https?://", str(value)):
        return value
    return ""


def _iso2(value) -> str:
    value = str(value or "").strip().upper()
    return value if re.match(r"^[A-Z]{2}$", value) else ""


_NON_LATIN_SCRIPT = re.compile(
    r"[぀-ヿ㐀-鿿가-힯֐-׿؀-ۿЀ-ӿ฀-๿]"
)


def _is_english_title(title: str) -> bool:
    """The attack feed aggregates global press reports, including
    non-English outlets (Japanese, Korean, Arabic, Cyrillic, Thai…).
    This is an English-language site, so skip titles in another
    script entirely rather than show untranslated text."""
    return not _NON_LATIN_SCRIPT.search(title or "")


def parse_date(value):
    """Upstream feeds use several date formats -- return a datetime or
    None. Clamps obviously future-dated records (bad upstream clocks)
    to now, same as the Node version."""
    if not value:
        return None
    text = str(value).strip()
    try:
        if re.match(r"^\d{4}-\d\d-\d\d$", text):
            dt = datetime.datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
        else:
            if re.match(r"^\d{4}-\d\d-\d\d \d", text):
                text = text.replace(" ", "T", 1)
            if "T" in text and not re.search(r"[zZ]|[+-]\d\d:?\d\d$", text):
                text += "Z"
            dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
    except (ValueError, TypeError):
        return None
    now = datetime.datetime.now(datetime.timezone.utc)
    return min(dt, now)


def _get_json(url: str, headers: dict | None = None, timeout: int = _TIMEOUT):
    resp = requests.get(url, headers={"User-Agent": _UA, "Accept": "application/json", **(headers or {})}, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def _env(name: str, default):
    return getattr(settings, name, default)


def _fetch_ransomware() -> list[dict]:
    key = _env("RANSOMWARE_LIVE_API_KEY", "")
    url = _env("TMP_RANSOMWARE_URL", "https://api.ransomware.live/v2/recentvictims")
    data = _get_json(url, headers={"X-API-KEY": key} if key else None)
    rows = data if isinstance(data, list) else (data.get("victims") or data.get("data") or [])
    items = []
    for v in rows:
        sector = _cap(v.get("activity") or v.get("sector") or "")
        code = _iso2(v.get("country"))
        group = _cap(v.get("group") or v.get("group_name") or "")
        known = bool(sector) and not re.search(r"not found|unknown", sector, re.I)
        date = parse_date(v.get("discovered") or v.get("published") or v.get("attackdate"))
        if not date:
            continue
        title = (sector if known else "Organisation") + (f" · {country_name(code)}" if code else "")
        meta = "Ransomware claim" + (f" by {group}" if group else "") + " · name withheld"
        item_id = "rw-" + _hash(
            (v.get("group") or v.get("group_name") or "")
            + "|" + (v.get("victim") or v.get("post_title") or v.get("website") or "")
            + "|" + (v.get("discovered") or v.get("attackdate") or "")
        )
        group_raw = v.get("group") or v.get("group_name") or ""
        src_url = (
            "https://www.ransomware.live/group/" + urllib.parse.quote(group_raw.lower())
            if group_raw else "https://www.ransomware.live/recentvictims"
        )
        items.append({
            "id": item_id, "type": "ransomware", "title": title, "meta": meta, "d": date, "c": code, "s": sector,
            "src": "ransomware.live", "srcUrl": src_url,
        })
    return items


def _fetch_attack() -> list[dict]:
    key = _env("RANSOMWARE_LIVE_API_KEY", "")
    url = _env("TMP_ATTACK_URL", "https://api.ransomware.live/v2/recentcyberattacks")
    data = _get_json(url, headers={"X-API-KEY": key} if key else None)
    rows = data if isinstance(data, list) else (data.get("data") or data.get("attacks") or [])
    items = []
    for v in rows:
        code = _iso2(v.get("country"))
        url_ = _safe_url(v.get("url") or v.get("link"))
        host = ""
        if url_:
            m = re.match(r"^https?://(?:www\.)?([^/]+)", url_)
            host = m.group(1) if m else ""
        title = _clip(v.get("title") or v.get("victim") or "", 220)
        if not _is_english_title(title):
            continue
        date = parse_date(v.get("date") or v.get("added") or v.get("published"))
        if not date:
            continue
        meta = country_name(code) or "Press report"
        items.append({
            "id": "at-" + _hash(url_ or title), "type": "attack", "title": title or "Reported cyberattack",
            "meta": meta, "d": date, "url": url_, "c": code,
            "src": host or "ransomware.live press tracker", "srcUrl": url_ or "https://www.ransomware.live",
        })
    return items


def _fetch_breach() -> list[dict]:
    url = _env("TMP_BREACH_URL", "https://haveibeenpwned.com/api/v3/breaches")
    data = _get_json(url)
    items = []
    for v in data or []:
        if v.get("IsSpamList") or v.get("IsFabricated") or v.get("IsRetired"):
            continue
        date = parse_date(v.get("AddedDate"))
        if not date:
            continue
        count = v.get("PwnCount") or 0
        classes = (v.get("DataClasses") or [])[:3]
        meta = f"{count:,} accounts" + (" · " + ", ".join(classes) if classes else "")
        breach_url = "https://haveibeenpwned.com/PwnedWebsites#" + urllib.parse.quote(str(v.get("Name", "")))
        items.append({
            "id": "br-" + _hash(v.get("Name", "")), "type": "breach", "title": _clip(v.get("Title", ""), 160) + " data breach",
            "meta": meta, "d": date, "n": count, "url": breach_url,
            "src": "Have I Been Pwned", "srcUrl": breach_url,
        })
    return items


def _fetch_kev() -> list[dict]:
    urls = [
        _env("TMP_KEV_URL", "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"),
        "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",
    ]
    data = None
    last_error = None
    for url in urls:
        try:
            data = _get_json(url, timeout=30)
            break
        except requests.RequestException as exc:
            last_error = exc
    if data is None:
        raise last_error or RuntimeError("no KEV source reachable")
    items = []
    for v in data.get("vulnerabilities") or []:
        date = parse_date(v.get("dateAdded"))
        if not date:
            continue
        cve = v.get("cveID", "")
        used_in_rw = v.get("knownRansomwareCampaignUse") == "Known"
        items.append({
            "id": "kev-" + cve, "type": "kev",
            "title": f"{cve} · {v.get('vendorProject', '')} {v.get('product', '')}",
            "meta": v.get("vulnerabilityName", "") + (" · used in ransomware" if used_in_rw else ""),
            "d": date, "url": "https://nvd.nist.gov/vuln/detail/" + cve, "rw": used_in_rw,
            "src": "CISA KEV",
            "srcUrl": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog?search_api_fulltext=" + urllib.parse.quote(cve),
        })
    return items


def _interval(name: str, default: int) -> int:
    return int(_env(name, default))


SOURCES = {
    "ransomware": {
        "name": "ransomware.live", "href": "https://www.ransomware.live",
        "interval_min": lambda: _interval("TMP_RANSOMWARE_EVERY_MIN", 10), "retain_days": 60, "fetch": _fetch_ransomware,
    },
    "attack": {
        "name": "ransomware.live press tracker", "href": "https://www.ransomware.live",
        "interval_min": lambda: _interval("TMP_ATTACK_EVERY_MIN", 15), "retain_days": 90, "fetch": _fetch_attack,
    },
    "breach": {
        "name": "Have I Been Pwned", "href": "https://haveibeenpwned.com/PwnedWebsites",
        "interval_min": lambda: _interval("TMP_BREACH_EVERY_MIN", 180), "retain_days": 365, "fetch": _fetch_breach,
    },
    "kev": {
        "name": "CISA Known Exploited Vulnerabilities", "href": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
        "interval_min": lambda: _interval("TMP_KEV_EVERY_MIN", 60), "retain_days": 365, "fetch": _fetch_kev,
    },
}
