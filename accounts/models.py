import datetime

import mongoengine as me


class SlackAccount(me.EmbeddedDocument):
    slack_user_id = me.StringField(required=True)
    team_id = me.StringField(required=True)
    team_name = me.StringField()
    access_token = me.StringField(required=True)
    linked_at = me.DateTimeField(default=datetime.datetime.utcnow)


class User(me.Document):
    """
    A user of the app. Created the first time someone signs up via Slack
    (or, later, email). Matched by email when we have it; Slack installs
    where the `users:read.email` scope isn't available fall back to
    matching by Slack user id + team id instead (see accounts/views.py).
    """

    # Optional + sparse: a Slack-only user created without an email must
    # not collide with (or block) other such users under a single unique
    # null value.
    email = me.EmailField(required=False, unique=True, sparse=True)
    name = me.StringField(max_length=255)
    avatar_url = me.URLField(required=False)

    slack_account = me.EmbeddedDocumentField(SlackAccount, required=False)

    created_at = me.DateTimeField(default=datetime.datetime.utcnow)
    updated_at = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "users"}

    def save(self, *args, **kwargs):
        self.updated_at = datetime.datetime.utcnow()
        return super().save(*args, **kwargs)
