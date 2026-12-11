"""
Persistent backup for rendered card-image PNGs, keyed by filename.

Every card image is cached on local disk (cards/static_assets/generated/)
for fast same-process reuse -- but Render's filesystem is ephemeral and
gets wiped on every deploy/restart. Any image URL already posted to a
Slack message before that happens would otherwise 404 forever, since
nothing else knows how to regenerate that exact file from just its
hashed filename. This collection is the fallback MongoDB already gives
us for free: cards/views.py's serve_static_asset restores the file from
here (and re-writes it to local disk) whenever the local copy is missing.
"""

import datetime

import mongoengine as me


class GeneratedAsset(me.Document):
    filename = me.StringField(required=True, unique=True)
    data = me.FileField(required=True)
    created_at = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "generated_assets"}


def store_generated_asset(filename: str, data: bytes) -> None:
    if GeneratedAsset.objects(filename=filename).first():
        return
    asset = GeneratedAsset(filename=filename)
    asset.data.put(data, content_type="image/png")
    asset.save()


def restore_generated_asset(filename: str) -> bytes | None:
    asset = GeneratedAsset.objects(filename=filename).first()
    if not asset or not asset.data:
        return None
    return asset.data.read()


def cleanup_old_generated_assets(max_age_days: int = 365) -> int:
    """
    Unbounded growth safety net, not smart cleanup -- this has no way to
    tell a still-in-use card image from an abandoned one (no team_id is
    stored per asset), so it only removes genuinely old entries past a
    generous age, on the assumption that anything this old was from a
    workspace that's long since moved on or been reset. Returns how many
    were deleted, so the caller can log it.
    """
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=max_age_days)
    old = GeneratedAsset.objects(created_at__lt=cutoff)
    count = old.count()
    if count:
        old.delete()
    return count
