import datetime
import hmac
import time

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import collector
from .geo import client_ip, country_from_headers, geo_db_info, geo_lookup
from .regulators import country_name, full_dataset, regulators_for
from .sources import SOURCES

_MAX_LIMIT = 2000
_hits: dict[str, tuple[int, int]] = {}  # ip -> (window_start_minute, count)


def _rate_limited(ip: str) -> bool:
    limit = getattr(settings, "TMP_RATE_PER_MIN", 120)
    minute = int(time.time() // 60)
    window, count = _hits.get(ip, (minute, 0))
    if window != minute:
        window, count = minute, 0
    count += 1
    _hits[ip] = (window, count)
    return count > limit


def _int_param(request, name: str, default: int, max_value: int) -> int:
    try:
        value = int(request.GET.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(0, min(value, max_value))


def _parse_since(value: str | None):
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


@require_GET
def threats(request):
    if _rate_limited(client_ip(request)):
        return JsonResponse({"error": "rate limited"}, status=429)
    type_filter = request.GET.get("type", "")
    days = _int_param(request, "days", getattr(settings, "TMP_DEFAULT_DAYS", 90), 3650)
    limit = _int_param(request, "limit", 0, _MAX_LIMIT)
    q = request.GET.get("q", "")[:100]
    since = _parse_since(request.GET.get("since"))
    items = collector.query(type_filter=type_filter, days=days, limit=limit, q=q, since=since)
    payload = {
        "generatedAt": collector.latest_generated_at(),
        "count": len(items),
        "status": collector.source_status(),
        "items": [collector.item_to_dict(item) for item in items],
    }
    response = JsonResponse(payload)
    response["Cache-Control"] = "public, max-age=60"
    return response


@require_GET
def stats(request):
    if _rate_limited(client_ip(request)):
        return JsonResponse({"error": "rate limited"}, status=429)
    payload = {"generatedAt": collector.latest_generated_at(), "stats": collector.stats(), "status": collector.source_status()}
    response = JsonResponse(payload)
    response["Cache-Control"] = "public, max-age=60"
    return response


@require_GET
def sources(request):
    if _rate_limited(client_ip(request)):
        return JsonResponse({"error": "rate limited"}, status=429)
    response = JsonResponse(collector.source_status())
    response["Cache-Control"] = "public, max-age=60"
    return response


@require_GET
def health(request):
    status = collector.source_status()
    live = sum(1 for s in status.values() if s["live"])
    payload = {
        "ok": live > 0, "liveSources": live, "totalSources": len(status),
        "geo": geo_db_info(),
    }
    response = JsonResponse(payload, status=200 if live else 503)
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def geo(request):
    forced = request.GET.get("country", "").upper()
    ip_param = request.GET.get("ip", "")
    country = None
    source = "none"
    if len(forced) == 2 and forced.isalpha():
        country, source = forced, "query"
    else:
        header_hit = None
        if getattr(settings, "TMP_TRUST_PROXY", True) and not ip_param:
            header_hit = country_from_headers(request.META)
        if header_hit:
            country, source = header_hit["country"], header_hit["source"]
        else:
            ip = ip_param or client_ip(request)
            looked_up = geo_lookup(ip)
            if looked_up:
                country, source = looked_up, "ip-database"
    resolved = regulators_for(country) if country else {"key": None, "via": None, "entry": None}
    payload = {
        "country": country, "name": country_name(country) if country else None, "source": source,
        "key": resolved["key"], "via": resolved["via"], "regulators": resolved["entry"],
    }
    if source == "ip-database":
        payload["attribution"] = "IP geolocation by DB-IP (https://db-ip.com), CC BY 4.0"
    response = JsonResponse(payload)
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def regulators_list(request):
    data = full_dataset()
    countries = sorted(
        ({"code": code, "name": entry["n"], "region": bool(entry.get("region"))} for code, entry in data["countries"].items()),
        key=lambda c: c["name"],
    )
    payload = {
        "version": data["version"], "modules": data["modules"], "iso": data["iso"],
        "global": data["global"], "countries": countries, "alias": data["alias"],
    }
    response = JsonResponse(payload)
    response["Cache-Control"] = "public, max-age=3600"
    return response


@require_GET
def regulators_detail(request, code: str):
    resolved = regulators_for(code)
    data = full_dataset()
    payload = {
        "code": code.upper(), "key": resolved["key"], "via": resolved["via"],
        "iso": data["iso"], "modules": data["modules"], **(resolved["entry"] or {}),
    }
    response = JsonResponse(payload)
    response["Cache-Control"] = "public, max-age=3600"
    return response


@csrf_exempt
@require_POST
def refresh(request):
    token = getattr(settings, "TMP_ADMIN_TOKEN", "")
    auth = request.META.get("HTTP_AUTHORIZATION", "")
    expected = f"Bearer {token}"
    if not token or not hmac.compare_digest(auth, expected):
        return JsonResponse({"error": "unauthorized"}, status=401)
    only = request.GET.get("source", "")
    keys = [only] if only in SOURCES else list(SOURCES.keys())
    for key in keys:
        collector.refresh(key)
    response = JsonResponse({"refreshed": keys, "status": collector.source_status()})
    response["Cache-Control"] = "no-store"
    return response
