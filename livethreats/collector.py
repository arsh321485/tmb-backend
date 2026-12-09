"""
Polls every source on its own schedule, merges new records into Mongo
(deduplicated by item_id), prunes old ones, and tracks per-source
health. A failing source keeps serving its last good data; it only
shows as "not live" once its data is older than 3 polling intervals.

Python port of website-backend/src/collector.js (the Node version of
this same backend) -- same behavior, Mongo instead of a local JSON
file so data survives Render restarts/redeploys.
"""

import datetime
import logging

from .models import SourceStatus, ThreatItem
from .sources import SOURCES

logger = logging.getLogger(__name__)

_running: set[str] = set()


def _now():
    return datetime.datetime.utcnow()


def _get_status(key: str) -> SourceStatus:
    status = SourceStatus.objects(key=key).first()
    if not status:
        status = SourceStatus(key=key).save()
    return status


def refresh(key: str) -> bool:
    """Returns True if the refresh actually ran (another refresh of the
    same source wasn't already in flight)."""
    source = SOURCES.get(key)
    if not source or key in _running:
        return False
    _running.add(key)
    status = _get_status(key)
    status.last_attempt = _now()
    try:
        fetched = [item for item in source["fetch"]() if item.get("id") and item.get("d") and item.get("title")]
        if not fetched:
            raise RuntimeError("upstream returned no usable records")
        now = _now()
        added = 0
        for item in fetched:
            exists = ThreatItem.objects(item_id=item["id"]).first()
            if not exists:
                added += 1
            ThreatItem.objects(item_id=item["id"]).update_one(
                set__type=item["type"], set__title=item["title"], set__meta_text=item.get("meta", ""),
                set__d=item["d"], set__url=item.get("url") or None, set__c=item.get("c") or None,
                set__s=item.get("s") or None, set__n=item.get("n"), set__rw=bool(item.get("rw")),
                set__src=item.get("src") or None, set__src_url=item.get("srcUrl") or None,
                set_on_insert__first_seen=now, upsert=True,
            )
        _prune(key, source["retain_days"])
        status.last_success = now
        status.last_error = None
        status.failures = 0
        status.fetched = len(fetched)
        status.save()
        logger.info("[%s] ok: %d records, %d new", key, len(fetched), added)
        return True
    except Exception as exc:  # noqa: BLE001 -- any upstream failure is recorded, never raised
        status.failures += 1
        status.last_error = str(exc)[:300]
        status.save()
        logger.warning("[%s] failed (%dx): %s", key, status.failures, status.last_error)
        return True
    finally:
        _running.discard(key)


def _prune(key: str, retain_days: int) -> None:
    cutoff = _now() - datetime.timedelta(days=retain_days)
    ThreatItem.objects(type=key, d__lt=cutoff).delete()


def is_live(key: str) -> bool:
    status = SourceStatus.objects(key=key).first()
    if not status or not status.last_success:
        return False
    every = max(1, SOURCES[key]["interval_min"]()) * 60
    age = (_now() - status.last_success).total_seconds()
    return age < every * 3 + 300


def source_status() -> dict:
    out = {}
    for key, source in SOURCES.items():
        status = SourceStatus.objects(key=key).first()
        out[key] = {
            "name": source["name"], "href": source["href"], "live": is_live(key),
            "count": ThreatItem.objects(type=key).count(),
            "lastSuccess": status.last_success.isoformat() + "Z" if status and status.last_success else None,
            "lastError": status.last_error if status else None,
            "everyMinutes": source["interval_min"](),
        }
    return out


def _due_at(key: str) -> datetime.datetime:
    """Normal cadence after a success; exponential backoff (1, 2, 4…
    minutes, capped at the real interval) after a failure -- same
    retry behavior the Node version documents in its README."""
    status = SourceStatus.objects(key=key).first()
    every_min = max(1, SOURCES[key]["interval_min"]())
    if not status or not status.last_attempt:
        return _now()
    if status.last_success and (not status.last_error or status.failures == 0):
        return status.last_success + datetime.timedelta(minutes=every_min)
    backoff_min = min(every_min, 2 ** max(0, status.failures - 1))
    return status.last_attempt + datetime.timedelta(minutes=backoff_min)


def refresh_due_sources() -> list[str]:
    refreshed = []
    for key in SOURCES:
        if _now() >= _due_at(key):
            if refresh(key):
                refreshed.append(key)
    return refreshed


def query(type_filter: str = "", days: int = 90, limit: int = 0, q: str = "", since=None):
    items = ThreatItem.objects()
    if type_filter:
        types = [t for t in type_filter.split(",") if t in SOURCES]
        if types:
            items = items.filter(type__in=types)
    if days:
        items = items.filter(d__gte=_now() - datetime.timedelta(days=days))
    if since:
        items = items.filter(first_seen__gt=since)
    if q:
        items = items.filter(__raw__={"$or": [
            {"title": {"$regex": q, "$options": "i"}},
            {"meta_text": {"$regex": q, "$options": "i"}},
        ]})
    items = items.order_by("-d")
    if limit:
        items = items.limit(limit)
    return list(items)


def item_to_dict(item: ThreatItem) -> dict:
    out = {
        "id": item.item_id, "type": item.type, "title": item.title, "meta": item.meta_text,
        "d": item.d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{item.d.microsecond // 1000:03d}Z",
    }
    if item.url:
        out["url"] = item.url
    if item.c:
        out["c"] = item.c
    if item.s:
        out["s"] = item.s
    if item.n is not None:
        out["n"] = item.n
    if item.rw:
        out["rw"] = True
    if item.src:
        out["src"] = item.src
    if item.src_url:
        out["srcUrl"] = item.src_url
    return out


def stats() -> dict:
    now = _now()

    def window(type_: str, delta: datetime.timedelta):
        return ThreatItem.objects(type=type_, d__gte=now - delta)

    breaches_30d = window("breach", datetime.timedelta(days=30))
    kev_30d = window("kev", datetime.timedelta(days=30))
    return {
        "ransomware24h": window("ransomware", datetime.timedelta(days=1)).count(),
        "ransomwareTotal": ThreatItem.objects(type="ransomware").count(),
        "attacks7d": window("attack", datetime.timedelta(days=7)).count(),
        "breaches30d": breaches_30d.count(),
        "accounts30d": sum(i.n or 0 for i in breaches_30d),
        "kev30d": kev_30d.count(),
        "kevRansomware30d": kev_30d.filter(rw=True).count(),
        "countries": len({i.c for i in ThreatItem.objects(c__ne=None).only("c") if i.c}),
    }


def latest_generated_at() -> str:
    latest = ThreatItem.objects().order_by("-first_seen").first()
    now = _now()
    base = latest.first_seen if latest else now
    return base.strftime("%Y-%m-%dT%H:%M:%S.") + f"{base.microsecond // 1000:03d}Z"
