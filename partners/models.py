import datetime

import mongoengine as me


class PartnerApplication(me.Document):
    """One submission from the public Partners page form."""

    full_name = me.StringField(required=True)
    work_email = me.StringField(required=True)
    company = me.StringField(required=True)
    country = me.StringField(required=True)
    partner_type = me.StringField(required=True)
    notes = me.StringField(default="")
    created_at = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "partner_applications", "indexes": ["-created_at"]}
