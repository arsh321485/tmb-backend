import datetime

import mongoengine as me


class ThreatItem(me.Document):
    """One deduplicated record from one upstream feed (ransomware.live,
    HaveIBeenPwned, CISA KEV). Stored in Mongo instead of a local JSON
    file (the Node version's approach) so it survives Render restarts/
    redeploys and works across multiple instances -- same reasoning as
    every other piece of this app's real data.

    Ransomware victim names are never stored, only sector/country/group
    -- matches the site's "name withheld" wording.
    """

    item_id = me.StringField(primary_key=True)
    type = me.StringField(required=True)
    title = me.StringField(required=True)
    # Named meta_text, not meta -- "meta" is MongoEngine's own reserved
    # class attribute for a Document's collection/indexes config, so a
    # field with that exact name collides with it. Still serialized as
    # "meta" in the actual API JSON (see views.py), matching the site's
    # existing item shape.
    meta_text = me.StringField(default="")
    d = me.DateTimeField(required=True)
    url = me.StringField(required=False)
    c = me.StringField(required=False)
    s = me.StringField(required=False)
    n = me.IntField(required=False)
    rw = me.BooleanField(default=False)
    src = me.StringField(required=False)
    src_url = me.StringField(required=False)
    first_seen = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "live_threat_items", "indexes": ["type", "-d", "c"]}


class SourceStatus(me.Document):
    """Per-source health, read by /api/sources and /api/health, and used
    to decide when each source is next due to be refreshed."""

    key = me.StringField(primary_key=True)
    last_attempt = me.DateTimeField(required=False)
    last_success = me.DateTimeField(required=False)
    last_error = me.StringField(required=False)
    failures = me.IntField(default=0)
    fetched = me.IntField(default=0)

    meta = {"collection": "live_threat_source_status"}
